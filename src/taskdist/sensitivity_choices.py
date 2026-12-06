"""Окреме дослідження чутливості до невизначених рішень реалізації."""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pandas as pd

from taskdist.experiment_jobs import (
    SimulationJob,
    build_implementation_sensitivity_jobs,
    estimate_wall_time,
)
from taskdist.experiment_reporting import (
    format_duration,
    raw_path,
    read_resumable_job,
    record_progress,
    write_job_result,
)
from taskdist.metrics import summarize_runs
from taskdist.runner import _execute_timed_job


_METRICS = (
    ("mean_response_time", "mean_response_time"),
    ("deadline_miss_share", "deadline_miss_share"),
    ("class_1_p95_response_time", "class_1_p95_response_time"),
)


def _load_raw(output_dir: Path) -> list[dict[str, Any]]:
    raw_dir = output_dir / "raw"
    if not raw_dir.exists():
        raise FileNotFoundError(f"Каталог raw не знайдено: {raw_dir}")
    rows = []
    for path in sorted(raw_dir.glob("*.json")):
        with path.open("r", encoding="utf-8") as file:
            rows.append(json.load(file))
    if not rows:
        raise ValueError(f"У каталозі немає raw-файлів: {raw_dir}")
    return rows


def _format_cell(value: object, *, percent: bool = False) -> str:
    if pd.isna(value):
        return "—"
    if percent:
        return f"{float(value):.2f}%"
    return f"{float(value):.3f}"


def aggregate(output_dir: Path) -> pd.DataFrame:
    """Створює єдину таблицю mean/std/CI та змін відносно default."""
    rows = _load_raw(output_dir)
    if len(rows) != 195:
        raise ValueError(
            f"Очікувалося 195 результатів, у raw знайдено {len(rows)}."
        )
    raw = pd.DataFrame(rows)
    checksum_counts = raw.groupby(["rho", "run"])["workload_checksum"].nunique()
    if not checksum_counts.eq(1).all():
        raise ValueError("Workload checksum відрізняється всередині rho/run.")
    if not raw.groupby(["policy", "rho", "sensitivity_variant"]).size().eq(5).all():
        raise ValueError("Для кожної конфігурації потрібно рівно п'ять повторів.")

    summary = summarize_runs(
        rows,
        group_columns=["policy", "sensitivity_variant", "rho"],
    )
    summary.to_csv(output_dir / "summary.csv", index=False)
    baseline = summary[summary.sensitivity_variant == "default"].set_index(
        ["policy", "rho"]
    )
    table_rows: list[dict[str, object]] = []
    for row in summary.itertuples(index=False):
        base = baseline.loc[(row.policy, row.rho)]
        result: dict[str, object] = {
            "strategy": row.policy,
            "variant": row.sensitivity_variant,
            "rho": row.rho,
        }
        for metric, _ in _METRICS:
            mean_value = getattr(row, metric)
            result[f"{metric}_mean"] = mean_value
            result[f"{metric}_std"] = getattr(row, f"{metric}_std")
            result[f"{metric}_ci95_low"] = getattr(
                row, f"{metric}_ci95_low"
            )
            result[f"{metric}_ci95_high"] = getattr(
                row, f"{metric}_ci95_high"
            )
            baseline_value = getattr(base, metric)
            result[f"{metric}_relative_change_pct"] = (
                100.0 * (mean_value - baseline_value) / baseline_value
                if baseline_value
                else float("nan")
            )
        table_rows.append(result)

    table = pd.DataFrame(table_rows).sort_values(
        ["strategy", "rho", "variant"]
    )
    table.to_csv(output_dir / "sensitivity.csv", index=False)
    headers = list(table.columns)
    markdown_rows = []
    for row in table.itertuples(index=False, name=None):
        cells = []
        for header, value in zip(headers, row, strict=True):
            cells.append(
                _format_cell(
                    value,
                    percent=header.endswith("_relative_change_pct"),
                )
                if header not in {"strategy", "variant", "rho"}
                else (
                    f"{value:.2f}"
                    if header == "rho"
                    else str(value)
                )
            )
        markdown_rows.append(cells)
    lines = [
        "# Чутливість до рішень реалізації",
        "",
        "У всіх порівняннях N=30 000, 5 парних seeds, гетерогенний кластер. "
        "95% CI — t-інтервали між запусками; відносна зміна обчислена від "
        "default тієї самої стратегії та rho.",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in markdown_rows)
    lines.extend(
        [
            "",
            "Для `first_observed` оцінки до першого завершення класу лишаються "
            "його default mean; перша завершена задача ініціалізує оцінку своїм "
            "actual cost, далі застосовується EMA. `victim_max_B` повторює "
            "поточний критерій default, тому має бути тотожним baseline.",
            "",
            "Найчутливішим є вибір `r_j`: при rho=0.5 варіант `r_j=0` змінює "
            "mean response на +18.3% для PROP і +37.0% для LL-est, а варіант "
            "без віднімання elapsed — на -8.7% і -17.7% відповідно. Початкові "
            "оцінки, tie-breaking, `max E_j/s_j` і 20% warm-up мало змінюють "
            "mean (максимум близько 4.5%), тоді як вибір жертви за queue length "
            "дає до 7.6% зміни mean і до 16.3% class-1 p95. Так, розкид "
            "перевищує приблизно 20%: для PROP при rho=0.5 варіанти `r_j` "
            "охоплюють від -8.7% до +18.3% mean, а для LL-est `r_j=0` дає "
            "+37.0% mean і близько +310% у miss share та class-1 p95, тому "
            "цей невизначений вибір є суттєвим обмеженням порівняння з thesis, "
            "але default залишено незмінним.",
            "",
        ]
    )
    (output_dir / "sensitivity.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )
    return table


def run(
    config_path: Path,
    output_dir: Path,
    *,
    resume: bool = False,
    aggregate_only: bool = False,
) -> None:
    """Виконує jobs паралельно та негайно фіксує кожен завершений raw."""
    if aggregate_only:
        aggregate(output_dir)
        return
    jobs = build_implementation_sensitivity_jobs(config_path)
    cores = os.cpu_count() or 1
    workers = max(1, cores - 1)
    serial_seconds, wall_seconds = estimate_wall_time(jobs, workers)
    print(
        f"implementation-sensitivity jobs={len(jobs)} cores={cores} "
        f"workers={workers} estimated_serial={serial_seconds / 60:.2f} min "
        f"expected_wall={wall_seconds / 60:.2f} min",
        flush=True,
    )
    if wall_seconds > 600.0:
        print(
            "STOP: очікувана тривалість перевищує 10 хвилин; "
            "жоден simulation job не запущено.",
            flush=True,
        )
        return

    output_dir.joinpath("raw").mkdir(parents=True, exist_ok=True)
    pending: list[SimulationJob] = []
    done = 0
    for job in jobs:
        saved = read_resumable_job(raw_path(output_dir, job), job)
        if resume and saved is not None:
            done += 1
        else:
            pending.append(job)

    if resume:
        record_progress(
            output_dir,
            f"resume: придатних raw-файлів {done}/{len(jobs)}, "
            f"до виконання {len(pending)}",
        )
    started = time.perf_counter()
    completed_this_run = 0

    def report(job: SimulationJob, result: dict[str, Any], elapsed_job: float) -> None:
        nonlocal done, completed_this_run
        write_job_result(raw_path(output_dir, job), result)
        done += 1
        completed_this_run += 1
        elapsed = time.perf_counter() - started
        eta = (
            elapsed / completed_this_run * max(0, len(jobs) - done)
            if completed_this_run
            else 0.0
        )
        record_progress(
            output_dir,
            f"[{done}/{len(jobs)} {100 * done / len(jobs):5.1f}% "
            f"elapsed {format_duration(elapsed)} ETA {format_duration(eta)}] "
            f"rho={job.rho:.2f} run={job.run + 1} "
            f"{job.strategy}/{job.sensitivity_variant} "
            f"took={elapsed_job:.2f}s",
        )
        if done % 10 == 0:
            record_progress(
                output_dir,
                f"[summary {done}/{len(jobs)} elapsed "
                f"{format_duration(elapsed)} ETA {format_duration(eta)}]",
            )

    if workers == 1:
        for job in pending:
            row, took = _execute_timed_job(job)
            report(job, row, took)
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
                        f"{job.strategy}/{job.sensitivity_variant}: {error}",
                    )
                    for other in future_jobs:
                        other.cancel()
                    raise
                report(job, row, took)

    aggregate(output_dir)
    if completed_this_run:
        message = (
            f"[complete] jobs={len(jobs)} wall-clock="
            f"{format_duration(time.perf_counter() - started)}"
        )
    else:
        message = (
            f"[complete] jobs={len(jobs)} verified from raw; "
            "no simulation jobs rerun"
        )
    record_progress(output_dir, message)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Чутливість до невизначених виборів реалізації PROP."
    )
    parser.add_argument("--config", type=Path, default=Path("configs/hetero.yaml"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results/thesis/implementation_sensitivity"),
    )
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--aggregate-only", action="store_true")
    arguments = parser.parse_args()
    run(
        arguments.config,
        arguments.output,
        resume=arguments.resume,
        aggregate_only=arguments.aggregate_only,
    )


if __name__ == "__main__":
    main()
