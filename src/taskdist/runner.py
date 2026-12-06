"""Запуск тезових preset-ів, прогрес виконання та командний інтерфейс."""

from __future__ import annotations

import argparse
import hashlib
import os
import struct
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pandas as pd

from taskdist.experiment_jobs import (
    TASK_COUNT,
    SimulationJob,
    _build_jobs,
    build_large_diagnostic_jobs,
    build_little_law_jobs,
    build_oracle_control_jobs,
    estimate_wall_time,
    jobs_for_preset,
    print_timing_table,
)
from taskdist.experiment_reporting import (
    aggregate_results,
    format_duration,
    raw_path,
    read_resumable_job,
    record_progress,
    write_job_result,
)
from taskdist.experiments import _read_config, create_strategy
from taskdist.metrics import calculate_metrics
from taskdist.model import SimulationResult, TaskSpec
from taskdist.simulator import Simulator
from taskdist.workload import generate_workload


def _workload_checksum(workload: Sequence[TaskSpec]) -> str:
    """Хешує прибуття, класи, справжні вартості та дедлайни навантаження."""
    digest = hashlib.sha256()
    for task in workload:
        digest.update(
            struct.pack(
                "<qdqdd",
                task.task_id,
                task.arrival_time,
                task.class_id,
                task.actual_cost,
                task.deadline,
            )
        )
    return digest.hexdigest()


def _execute_job(job: SimulationJob) -> dict[str, Any]:
    """Будує однакове для відповідної пари rho/run навантаження й запускає DES."""
    average_cost = sum(item.share * item.mean_cost for item in job.classes)
    arrival_rate = job.rho * sum(job.speeds) / average_cost
    workload = generate_workload(
        job.task_count,
        arrival_rate,
        job.classes,
        seed=job.workload_seed,
    )
    if job.warmup_count >= len(workload):
        raise ValueError("Warm-up має бути меншим за кількість задач.")
    measure_start = workload[job.warmup_count].arrival_time
    measure_end = workload[-1].arrival_time
    if job.initial_estimate_mode == "overall_mean":
        initial_estimate = average_cost
        initial_costs = {
            item.class_id: initial_estimate for item in job.classes
        }
    else:
        initial_costs = {item.class_id: item.mean_cost for item in job.classes}
    strategy = create_strategy(
        job.strategy,
        sample_size=job.sample_size,
        bmax=job.bmax,
        queue_limit=job.queue_limit,
        victim_selection=job.victim_selection,
        tie_breaking=job.tie_breaking,
    )
    result: SimulationResult = Simulator(
        job.speeds,
        strategy,
        initial_costs,
        beta=job.beta,
        seed=job.strategy_seed,
        oracle_remaining=job.oracle_remaining,
        remaining_time_mode=job.remaining_time_mode,
        initialize_estimator_from_first_observation=(
            job.initial_estimate_mode == "first_observed"
        ),
    ).run(workload)
    metrics = calculate_metrics(
        result,
        job.speeds,
        arrival_rate,
        measure_start=measure_start,
        measure_end=measure_end,
    )
    row: dict[str, Any] = {
        "job_key": job.job_key,
        "signature": job.signature,
        "cluster": job.cluster,
        "strategy": job.result_strategy,
        "policy": job.strategy,
        "job_kind": job.job_kind,
        "rho": job.rho,
        "run": job.run,
        "task_count": job.task_count,
        "warmup_count": job.warmup_count,
        "workload_seed": job.workload_seed,
        "workload_checksum": _workload_checksum(workload),
        "strategy_seed": job.strategy_seed,
        "oracle_remaining": job.oracle_remaining,
        "initial_estimate_mode": job.initial_estimate_mode,
        "remaining_time_mode": job.remaining_time_mode,
        "victim_selection": job.victim_selection,
        "tie_breaking": job.tie_breaking,
        "sensitivity_variant": job.sensitivity_variant,
        "sample_size": job.sample_size if job.job_kind == "sample_size" else None,
        "beta": job.beta if job.job_kind == "beta" else None,
    }
    row.update(metrics.as_dict())
    return row


def _execute_timed_job(job: SimulationJob) -> tuple[dict[str, Any], float]:
    """Виконує роботу та повертає wall time лише для progress.log."""
    started = time.perf_counter()
    result = _execute_job(job)
    return result, time.perf_counter() - started


def run_preset(
    config_path: Path,
    output_dir: Path,
    *,
    preset: str,
    task_count: int = TASK_COUNT,
    worker_count: int | None = None,
    resume: bool = False,
    aggregate_only: bool = False,
    jobs_override: list[SimulationJob] | None = None,
) -> dict[str, pd.DataFrame] | None:
    """Запускає preset із оцінкою часу, progress log та відновленням."""
    if aggregate_only:
        return aggregate_results(output_dir)
    if jobs_override is None and task_count != TASK_COUNT:
        raise ValueError(
            "Preset thesis/quick зафіксований на 30 000 задачах; "
            "для окремого великого N використовуйте --large-diagnostic."
        )
    cores = os.cpu_count() or 1
    workers = max(1, cores - 1) if worker_count is None else worker_count
    if workers < 1:
        raise ValueError("Кількість процесів має бути додатною.")
    jobs = (
        jobs_for_preset(config_path, preset, task_count)
        if jobs_override is None
        else jobs_override
    )
    print_timing_table()
    serial_estimate, wall_estimate = estimate_wall_time(jobs, workers)
    print(
        f"Preset={preset}; jobs={len(jobs)}; cores={cores}; workers={workers}; "
        f"оцінка serial={serial_estimate / 60:.2f} хв; "
        f"очікуваний wall-clock={wall_estimate / 60:.2f} хв",
        flush=True,
    )
    if wall_estimate > 600.0:
        print(
            "STOP: оцінка перевищує 10 хвилин. Не запускаю симуляції; "
            "скоригуйте склад сітки (наприклад, точки чутливості), не зменшуючи N.",
            flush=True,
        )
        return None

    (output_dir / "raw").mkdir(parents=True, exist_ok=True)
    pending: list[SimulationJob] = []
    done = 0
    for job in jobs:
        saved = read_resumable_job(raw_path(output_dir, job), job)
        if resume and saved is not None:
            done += 1
        else:
            pending.append(job)
    started = time.perf_counter()
    finished_this_run = 0
    if resume:
        record_progress(
            output_dir,
            f"resume: придатних raw-файлів {done}/{len(jobs)}, "
            f"до виконання {len(pending)}",
        )

    def report_finished(job: SimulationJob, row: dict[str, Any], took: float) -> None:
        nonlocal done, finished_this_run
        write_job_result(raw_path(output_dir, job), row)
        done += 1
        finished_this_run += 1
        elapsed = time.perf_counter() - started
        remaining = max(0, len(jobs) - done)
        eta = (
            elapsed / finished_this_run * remaining
            if finished_this_run
            else 0.0
        )
        percentage = 100.0 * done / len(jobs)
        message = (
            f"[{done}/{len(jobs)}  {percentage:5.1f}%  "
            f"elapsed {format_duration(elapsed)} ETA {format_duration(eta)}] "
            f"{job.cluster} rho={job.rho:.2f} run={job.run + 1} "
            f"{job.result_strategy} took={took:.2f}s"
        )
        record_progress(output_dir, message)
        if done % 10 == 0:
            record_progress(
                output_dir,
                f"[summary {done}/{len(jobs)}  "
                f"elapsed {format_duration(elapsed)}  ETA {format_duration(eta)}]",
            )

    if workers == 1:
        for job in pending:
            row, took = _execute_timed_job(job)
            report_finished(job, row, took)
    elif pending:
        with ProcessPoolExecutor(max_workers=workers) as executor:
            future_jobs = {
                executor.submit(_execute_timed_job, job): job for job in pending
            }
            for future in as_completed(future_jobs):
                job = future_jobs[future]
                try:
                    row, took = future.result()
                except Exception as error:
                    record_progress(
                        output_dir,
                        f"[error] rho={job.rho:.2f} run={job.run + 1} "
                        f"strategy={job.result_strategy}: {error}",
                    )
                    for pending_future in future_jobs:
                        pending_future.cancel()
                    raise
                report_finished(job, row, took)

    aggregate_results(output_dir)
    elapsed = time.perf_counter() - started
    record_progress(
        output_dir,
        f"[complete] jobs={len(jobs)} wall-clock={format_duration(elapsed)}",
    )
    return None


def _write_oracle_comparison(output_dir: Path) -> None:
    """Зводить два окремі oracle-запуски в одну таблицю порівняння."""
    predicted = pd.read_csv(output_dir / "predicted" / "summary.csv")
    oracle = pd.read_csv(output_dir / "oracle" / "summary.csv")
    metrics = (
        "mean_response_time",
        "deadline_miss_share",
        "p95_response_time",
        "p99_response_time",
    )
    keys = ["cluster", "strategy", "rho"]
    predicted = predicted[keys + list(metrics)].rename(
        columns={metric: f"{metric}_predicted" for metric in metrics}
    )
    oracle = oracle[keys + list(metrics)].rename(
        columns={metric: f"{metric}_oracle" for metric in metrics}
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    predicted.merge(oracle, on=keys, validate="one_to_one").to_csv(
        output_dir / "oracle_comparison.csv",
        index=False,
    )


def main() -> None:
    """Командний інтерфейс для preset-ів і повторної агрегації."""
    parser = argparse.ArgumentParser(
        description="Паралельні тези-експерименти з відновленням після збою."
    )
    parser.add_argument("--config", type=Path, default=Path("configs/hetero.yaml"))
    parser.add_argument(
        "--extension",
        choices=("backpressure", "scalability"),
        default=None,
        help="Запустити окремий розширювальний експеримент замість preset-у.",
    )
    parser.add_argument(
        "--preset",
        choices=("thesis", "quick"),
        default="thesis",
        help="Повний експеримент або швидкий перевірочний набір.",
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Пропускати raw-файли з відповідним підписом параметрів.",
    )
    parser.add_argument(
        "--aggregate-only",
        action="store_true",
        help="Побудувати таблиці й графіки з наявних raw JSON без DES.",
    )
    parser.add_argument(
        "--serial",
        action="store_true",
        help="Послідовне виконання для перевірки bit-identical результатів.",
    )
    parser.add_argument(
        "--large-diagnostic",
        action="store_true",
        help="Окремий N=300 000 запуск JSQ/LL-est/PROP при rho=0.85/0.95.",
    )
    parser.add_argument(
        "--oracle-control",
        action="store_true",
        help="Окреме порівняння фактичного та прогнозного залишку часу.",
    )
    parser.add_argument(
        "--little-law-control",
        action="store_true",
        help="Окрема N=300 000 перевірка закону Літтла для всіх hetero-стратегій.",
    )
    parser.add_argument("--extension-tasks", type=int, default=1000)
    arguments = parser.parse_args()
    _read_config(arguments.config)
    output_dir = arguments.output or (
        Path("results") / "oracle_control"
        if arguments.oracle_control
        else Path("results") / "little_law_300000"
        if arguments.little_law_control
        else Path("results") / arguments.preset
    )
    if arguments.extension is not None and (
        arguments.oracle_control
        or arguments.little_law_control
        or arguments.large_diagnostic
    ):
        parser.error("Розширення запускаються окремо від контрольних серій.")
    if arguments.extension is not None:
        from taskdist.experiments import (
            run_backpressure_experiments,
            run_scalability_experiments,
        )

        if arguments.extension == "backpressure":
            run_backpressure_experiments(
                arguments.config,
                output_dir,
                tasks_per_run=arguments.extension_tasks,
            )
        else:
            run_scalability_experiments(
                arguments.config,
                output_dir,
                task_count=arguments.extension_tasks,
            )
        return

    worker_count = 1 if arguments.serial else arguments.workers
    if arguments.little_law_control:
        if arguments.large_diagnostic or arguments.oracle_control:
            parser.error("--little-law-control запускається окремо.")
        if arguments.aggregate_only:
            aggregate_results(output_dir)
            return
        run_preset(
            arguments.config,
            output_dir,
            preset="quick",
            task_count=300_000,
            worker_count=worker_count,
            resume=arguments.resume,
            jobs_override=build_little_law_jobs(arguments.config),
        )
        return
    if arguments.oracle_control:
        if arguments.large_diagnostic:
            parser.error("--oracle-control не поєднується з іншими режимами.")
        if arguments.aggregate_only:
            aggregate_results(output_dir / "predicted")
            aggregate_results(output_dir / "oracle")
        else:
            for name, oracle_remaining in (("predicted", False), ("oracle", True)):
                jobs = build_oracle_control_jobs(
                    arguments.config,
                    oracle_remaining=oracle_remaining,
                )
                run_preset(
                    arguments.config,
                    output_dir / name,
                    preset="thesis",
                    worker_count=worker_count,
                    resume=arguments.resume,
                    jobs_override=jobs,
                )
                if not (output_dir / name / "summary.csv").exists():
                    return
        _write_oracle_comparison(output_dir)
        return

    if arguments.large_diagnostic:
        large_output = arguments.output or Path("results") / "large_n_300000"
        if arguments.aggregate_only:
            aggregate_results(large_output)
            return
        if arguments.preset != "thesis":
            parser.error("--large-diagnostic доступний лише з --preset thesis.")
        large_jobs = build_large_diagnostic_jobs(
            arguments.config,
            task_count=300_000,
        )
        run_preset(
            arguments.config,
            large_output,
            preset="thesis",
            task_count=300_000,
            worker_count=worker_count,
            resume=arguments.resume,
            jobs_override=large_jobs,
        )
        return

    run_preset(
        arguments.config,
        output_dir,
        preset=arguments.preset,
        task_count=TASK_COUNT,
        worker_count=worker_count,
        resume=arguments.resume,
        aggregate_only=arguments.aggregate_only,
    )


if __name__ == "__main__":
    main()
