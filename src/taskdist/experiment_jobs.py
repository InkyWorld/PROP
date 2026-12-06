"""Параметри, побудова та оцінювання експериментальних jobs."""

from __future__ import annotations

import hashlib
import json
import math
import re
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from taskdist.experiments import (
    STRATEGY_NAMES,
    _class_distributions,
    _read_config,
)
from taskdist.workload import ClassDistribution


THESIS_HETERO_RHOS = (0.5, 0.7, 0.85, 0.95)
THESIS_HOMO_RHOS = (0.7, 0.85, 0.95)
SENSITIVITY_RHOS = (0.85, 0.95)
THESIS_STRATEGIES = STRATEGY_NAMES
HOMO_STRATEGIES = ("RR", "RND", "JSQ", "P2C", "LL-est", "PROP")
D_VALUES = (1, 2, 3, 5, 8)
BETA_VALUES = (0.02, 0.1, 0.3, 0.7)
TASK_COUNT = 30000
WARMUP_FRACTION = 0.1
RUN_COUNT = 5

_TIMINGS_BEFORE_OPTIMIZATION = {
    0.85: {
        "RR": 0.420,
        "RND": 0.863,
        "JSQ": 5.066,
        "P2C": 2.311,
        "LL-est": 5.326,
        "PROP": 4.754,
        "PROP_no_HRRN": 3.569,
        "PROP_no_steal": 4.844,
    },
    0.95: {
        "RR": 0.435,
        "RND": 0.907,
        "JSQ": 5.346,
        "P2C": 2.444,
        "LL-est": 5.564,
        "PROP": 6.360,
        "PROP_no_HRRN": 3.437,
        "PROP_no_steal": 6.547,
    },
}
_TIMINGS_BEFORE_A3_FIX = {
    0.85: {
        "RR": 0.55,
        "RND": 1.05,
        "JSQ": 1.11,
        "P2C": 1.29,
        "LL-est": 1.13,
        "PROP": 1.90,
        "PROP_no_HRRN": 1.44,
        "PROP_no_steal": 1.82,
    },
    0.95: {
        "RR": 0.53,
        "RND": 1.03,
        "JSQ": 1.08,
        "P2C": 1.25,
        "LL-est": 1.23,
        "PROP": 1.88,
        "PROP_no_HRRN": 1.59,
        "PROP_no_steal": 2.16,
    },
}
_TIMINGS_AFTER_A3_FIX = {
    0.85: {
        "RR": 1.821,
        "RND": 2.376,
        "JSQ": 2.650,
        "P2C": 2.654,
        "LL-est": 2.602,
        "PROP": 3.724,
        "PROP_no_HRRN": 3.322,
        "PROP_no_steal": 3.582,
    },
    0.95: {
        "RR": 1.810,
        "RND": 2.470,
        "JSQ": 2.541,
        "P2C": 2.660,
        "LL-est": 2.517,
        "PROP": 3.841,
        "PROP_no_HRRN": 3.183,
        "PROP_no_steal": 3.571,
    },
}
_WORKLOAD_GENERATION_ESTIMATE = 0.25


@dataclass(frozen=True, slots=True)
class SimulationJob:
    """Усі дані, потрібні одному незалежному процесу для одного запуску."""

    job_key: str
    signature: str
    cluster: str
    speeds: tuple[float, ...]
    classes: tuple[ClassDistribution, ...]
    strategy: str
    result_strategy: str
    job_kind: str
    rho: float
    run: int
    task_count: int
    warmup_count: int
    beta: float
    sample_size: int
    workload_seed: int
    strategy_seed: int
    bmax: float | None = None
    queue_limit: int | None = None
    oracle_remaining: bool = False
    initial_estimate_mode: Literal[
        "class_mean",
        "overall_mean",
        "first_observed",
    ] = "class_mean"
    remaining_time_mode: Literal["elapsed", "no_elapsed", "zero"] = "elapsed"
    victim_selection: Literal[
        "max_expected_work",
        "max_estimated_queue_work",
        "max_queue_length",
    ] = "max_expected_work"
    tie_breaking: Literal["random", "lowest_index"] = "random"
    sensitivity_variant: str = "default"

    @property
    def file_name(self) -> str:
        """Безпечне ім'я raw-файлу, унікальне для параметрів чутливості."""
        safe_strategy = re.sub(r"[^A-Za-z0-9_.=-]+", "_", self.result_strategy)
        return f"{self.cluster}_{self.rho:.2f}_{self.run}_{safe_strategy}.json"


def _job_seed(base_seed: int, cluster: str, rho: float, run: int) -> int:
    """Створює спільний seed навантаження для стратегій одного rho та run."""
    cluster_code = 0 if cluster == "hetero" else 7_000_001
    return (
        base_seed
        + cluster_code
        + run * 1_000_003
        + int(round(rho * 1000)) * 10_007
    )


def _job_signature(
    cluster: str,
    speeds: tuple[float, ...],
    classes: tuple[ClassDistribution, ...],
    rho: float,
    run: int,
    task_count: int,
    warmup_count: int,
    strategy: str,
    result_strategy: str,
    job_kind: str,
    beta: float,
    sample_size: int,
    base_seed: int,
    oracle_remaining: bool = False,
    initial_estimate_mode: str = "class_mean",
    remaining_time_mode: str = "elapsed",
    victim_selection: str = "max_expected_work",
    tie_breaking: str = "random",
    sensitivity_variant: str = "default",
) -> str:
    """Хешує всі параметри, що впливають на числовий результат задачі."""
    contents = {
        "cluster": cluster,
        "speeds": speeds,
        "classes": [asdict(item) for item in classes],
        "rho": rho,
        "run": run,
        "task_count": task_count,
        "warmup_count": warmup_count,
        "strategy": strategy,
        "result_strategy": result_strategy,
        "job_kind": job_kind,
        "beta": beta,
        "sample_size": sample_size,
        "base_seed": base_seed,
        "queue_limit": None,
        "bmax": None,
        "oracle_remaining": oracle_remaining,
    }
    if job_kind == "choice_sensitivity":
        contents.update(
            {
                "initial_estimate_mode": initial_estimate_mode,
                "remaining_time_mode": remaining_time_mode,
                "victim_selection": victim_selection,
                "tie_breaking": tie_breaking,
                "sensitivity_variant": sensitivity_variant,
            }
        )
    encoded = json.dumps(contents, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _make_job(
    *,
    cluster: str,
    speeds: tuple[float, ...],
    classes: tuple[ClassDistribution, ...],
    rho: float,
    run: int,
    task_count: int,
    warmup_count: int,
    base_seed: int,
    strategy: str,
    result_strategy: str,
    job_kind: str = "main",
    beta: float = 0.1,
    sample_size: int = 3,
    oracle_remaining: bool = False,
    initial_estimate_mode: Literal[
        "class_mean",
        "overall_mean",
        "first_observed",
    ] = "class_mean",
    remaining_time_mode: Literal["elapsed", "no_elapsed", "zero"] = "elapsed",
    victim_selection: Literal[
        "max_expected_work",
        "max_estimated_queue_work",
        "max_queue_length",
    ] = "max_expected_work",
    tie_breaking: Literal["random", "lowest_index"] = "random",
    sensitivity_variant: str = "default",
    seed_label: str | None = None,
) -> SimulationJob:
    workload_seed = _job_seed(base_seed, cluster, rho, run)
    strategy_hash = zlib.crc32((seed_label or result_strategy).encode("utf-8"))
    strategy_seed = workload_seed + strategy_hash
    signature = _job_signature(
        cluster,
        speeds,
        classes,
        rho,
        run,
        task_count,
        warmup_count,
        strategy,
        result_strategy,
        job_kind,
        beta,
        sample_size,
        base_seed,
        oracle_remaining,
        initial_estimate_mode,
        remaining_time_mode,
        victim_selection,
        tie_breaking,
        sensitivity_variant,
    )
    job_key = f"{cluster}:{rho:.2f}:{run}:{job_kind}:{result_strategy}"
    return SimulationJob(
        job_key=job_key,
        signature=signature,
        cluster=cluster,
        speeds=speeds,
        classes=classes,
        strategy=strategy,
        result_strategy=result_strategy,
        job_kind=job_kind,
        rho=rho,
        run=run,
        task_count=task_count,
        warmup_count=warmup_count,
        beta=beta,
        sample_size=sample_size,
        workload_seed=workload_seed,
        strategy_seed=strategy_seed,
        oracle_remaining=oracle_remaining,
        initial_estimate_mode=initial_estimate_mode,
        remaining_time_mode=remaining_time_mode,
        victim_selection=victim_selection,
        tie_breaking=tie_breaking,
        sensitivity_variant=sensitivity_variant,
    )


def _build_jobs(
    preset: str,
    task_count: int,
    run_count: int,
    base_seed: int,
) -> list[SimulationJob]:
    """Розгортає preset у повний список незалежних DES-запусків."""
    classes = (
        ClassDistribution(1, 0.60, 1.0, 0.5, 12.0),
        ClassDistribution(2, 0.30, 6.0, 0.7, 8.0),
        ClassDistribution(3, 0.10, 30.0, 0.9, 5.0),
    )
    warmup_count = int(round(task_count * WARMUP_FRACTION))
    if preset == "thesis":
        runs = range(run_count)
        hetero_rhos = THESIS_HETERO_RHOS
        homo_rhos = THESIS_HOMO_RHOS
        include_sensitivity = True
    elif preset == "quick":
        runs = range(run_count)
        hetero_rhos = (0.85, 0.95)
        homo_rhos = (0.85, 0.95)
        include_sensitivity = False
    else:
        raise ValueError(f"Невідомий preset: {preset}.")

    jobs: list[SimulationJob] = []
    clusters = (
        (
            "hetero",
            (2.0, 2.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.5),
            hetero_rhos,
            THESIS_STRATEGIES,
        ),
        ("homo", (1.0,) * 8, homo_rhos, HOMO_STRATEGIES),
    )
    for cluster, speeds, rho_values, strategies in clusters:
        for rho in rho_values:
            for run in runs:
                for strategy in strategies:
                    jobs.append(
                        _make_job(
                            cluster=cluster,
                            speeds=speeds,
                            classes=classes,
                            rho=rho,
                            run=run,
                            task_count=task_count,
                            warmup_count=warmup_count,
                            base_seed=base_seed,
                            strategy=strategy,
                            result_strategy=strategy,
                            beta=0.1,
                        )
                    )

    if include_sensitivity:
        speeds = (2.0, 2.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.5)
        for rho in SENSITIVITY_RHOS:
            for run in runs:
                for sample_size in D_VALUES:
                    label = f"d={sample_size}"
                    jobs.append(
                        _make_job(
                            cluster="hetero",
                            speeds=speeds,
                            classes=classes,
                            rho=rho,
                            run=run,
                            task_count=task_count,
                            warmup_count=warmup_count,
                            base_seed=base_seed,
                            strategy="PROP",
                            result_strategy=label,
                            job_kind="sample_size",
                            sample_size=sample_size,
                            beta=0.1,
                        )
                    )
                for beta in BETA_VALUES:
                    label = f"beta={beta:g}"
                    jobs.append(
                        _make_job(
                            cluster="hetero",
                            speeds=speeds,
                            classes=classes,
                            rho=rho,
                            run=run,
                            task_count=task_count,
                            warmup_count=warmup_count,
                            base_seed=base_seed,
                            strategy="PROP",
                            result_strategy=label,
                            job_kind="beta",
                            sample_size=3,
                            beta=beta,
                        )
                    )
    return jobs


def _estimated_duration(job: SimulationJob) -> float:
    """Оцінює тривалість за замірами 30 тис. задач і класом запуску."""
    timing_rho = min(
        _TIMINGS_AFTER_A3_FIX,
        key=lambda value: abs(value - job.rho),
    )
    if job.job_kind == "main":
        estimate = _TIMINGS_AFTER_A3_FIX[timing_rho][job.strategy]
    else:
        estimate = max(
            _TIMINGS_AFTER_A3_FIX[timing_rho]["PROP"],
            _TIMINGS_AFTER_A3_FIX[timing_rho]["PROP_no_steal"],
        )
    if job.cluster == "homo":
        estimate *= 1.15
    if job.rho not in _TIMINGS_AFTER_A3_FIX:
        estimate *= 1.15
    scale = job.task_count / TASK_COUNT
    return estimate * scale + _WORKLOAD_GENERATION_ESTIMATE * scale


def estimate_wall_time(jobs: list[SimulationJob], workers: int) -> tuple[float, float]:
    """Повертає оцінку сумарного CPU-часу та стінного часу виконання."""
    durations = [_estimated_duration(job) for job in jobs]
    serial_seconds = sum(durations)
    if workers == 1:
        parallel_seconds = serial_seconds
    else:
        parallel_seconds = serial_seconds / max(1, workers) * 3.2
    if durations and workers > 1:
        parallel_seconds += max(durations)
    if workers > 1:
        parallel_seconds += 10.0
    return serial_seconds, parallel_seconds


def print_timing_table() -> None:
    """Друкує контрольні заміри одного DES-запуску на 30 тис. задач."""
    print("Контрольний час симуляції (30 000 задач, секунди):", flush=True)
    print("rho   strategy          до оптимізації   перед A3   після A3", flush=True)
    for rho in (0.85, 0.95):
        for strategy in THESIS_STRATEGIES:
            before = _TIMINGS_BEFORE_OPTIMIZATION[rho][strategy]
            before_a3 = _TIMINGS_BEFORE_A3_FIX[rho][strategy]
            after_a3 = _TIMINGS_AFTER_A3_FIX[rho][strategy]
            print(
                f"{rho:.2f}  {strategy:<16} {before:>8.3f}  "
                f"{before_a3:>8.3f}  {after_a3:>8.3f}",
                flush=True,
            )


def jobs_for_preset(
    config_path: Path,
    preset: str,
    task_count: int,
) -> list[SimulationJob]:
    config = _read_config(config_path)
    classes = tuple(_class_distributions(config))
    if tuple(item.mean_cost for item in classes) != (1.0, 6.0, 30.0):
        raise ValueError("Тезовий preset потребує точних середніх 1, 6 та 30.")
    if tuple(item.log_sigma for item in classes) != (0.5, 0.7, 0.9):
        raise ValueError("Тезовий preset потребує sigma 0.5, 0.7 та 0.9.")
    if tuple(item.share for item in classes) != (0.6, 0.3, 0.1):
        raise ValueError("Тезовий preset потребує часток 0.60, 0.30 та 0.10.")
    settings = config["simulation"]
    if float(settings["beta"]) != 0.1 or int(settings["sample_size"]) != 3:
        raise ValueError("Тезовий preset потребує beta=0.1 і d=3.")
    if settings.get("bmax") is not None or settings.get("queue_limit") is not None:
        raise ValueError("У тезовому baseline backpressure і ліміт черги вимкнені.")
    if int(settings["runs"]) != RUN_COUNT and preset == "thesis":
        raise ValueError("Тезовий preset потребує п'ять незалежних повторів.")
    base_seed = int(settings["seed"])
    run_count = RUN_COUNT if preset == "thesis" else 2
    return _build_jobs(preset, task_count, run_count, base_seed)


def build_large_diagnostic_jobs(
    config_path: Path,
    *,
    task_count: int,
) -> list[SimulationJob]:
    """Формує одноразову N=300 000 перевірку трьох стратегій при двох rho."""
    jobs = jobs_for_preset(config_path, "thesis", task_count)
    return [
        job
        for job in jobs
        if job.cluster == "hetero"
        and job.rho in SENSITIVITY_RHOS
        and job.run == 0
        and job.strategy in ("JSQ", "LL-est", "PROP")
        and job.job_kind == "main"
    ]


def build_oracle_control_jobs(
    config_path: Path,
    *,
    oracle_remaining: bool,
) -> list[SimulationJob]:
    """Створює контрольні jobs з оракульним або прогнозним залишком."""
    jobs_for_preset(config_path, "quick", TASK_COUNT)
    config = _read_config(config_path)
    templates = _build_jobs(
        "quick",
        TASK_COUNT,
        RUN_COUNT,
        int(config["simulation"]["seed"]),
    )
    selected = [
        job
        for job in templates
        if job.cluster == "hetero"
        and job.rho in SENSITIVITY_RHOS
        and job.strategy in ("JSQ", "LL-est", "PROP")
        and job.job_kind == "main"
    ]
    return [
        _make_job(
            cluster=job.cluster,
            speeds=job.speeds,
            classes=job.classes,
            rho=job.rho,
            run=job.run,
            task_count=job.task_count,
            warmup_count=job.warmup_count,
            base_seed=int(config["simulation"]["seed"]),
            strategy=job.strategy,
            result_strategy=job.result_strategy,
            job_kind="main",
            beta=job.beta,
            sample_size=job.sample_size,
            oracle_remaining=oracle_remaining,
        )
        for job in selected
    ]


def build_little_law_jobs(config_path: Path) -> list[SimulationJob]:
    """Формує одноразову серію перевірки закону Літтла при rho=0.85."""
    jobs_for_preset(config_path, "quick", TASK_COUNT)
    config = _read_config(config_path)
    jobs = _build_jobs(
        "quick",
        300_000,
        1,
        int(config["simulation"]["seed"]),
    )
    return [
        job
        for job in jobs
        if job.cluster == "hetero"
        and job.rho == 0.85
        and job.job_kind == "main"
    ]


def build_implementation_sensitivity_jobs(
    config_path: Path,
) -> list[SimulationJob]:
    """Створює парні jobs для непараметричних варіантів реалізації PROP."""
    config = _read_config(config_path)
    classes = tuple(_class_distributions(config))
    speeds = (2.0, 2.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.5)
    settings = config["simulation"]
    if (
        int(settings["tasks_per_run"]) != TASK_COUNT
        or int(settings["runs"]) != RUN_COUNT
    ):
        raise ValueError(
            "Sensitivity потребує 30 000 задач і п'ять повторів."
        )
    base_seed = int(settings["seed"])
    task_count = int(settings["tasks_per_run"])
    base_warmup = int(round(task_count * WARMUP_FRACTION))
    overall_mean = sum(item.share * item.mean_cost for item in classes)
    jobs: list[SimulationJob] = []

    def add_job(
        rho: float,
        run: int,
        strategy: str,
        variant: str,
        *,
        warmup_count: int = base_warmup,
        initial_estimate_mode: Literal[
            "class_mean",
            "overall_mean",
            "first_observed",
        ] = "class_mean",
        remaining_time_mode: Literal[
            "elapsed",
            "no_elapsed",
            "zero",
        ] = "elapsed",
        victim_selection: Literal[
            "max_expected_work",
            "max_estimated_queue_work",
            "max_queue_length",
        ] = "max_expected_work",
        tie_breaking: Literal["random", "lowest_index"] = "random",
    ) -> None:
        jobs.append(
            _make_job(
                cluster="hetero",
                speeds=speeds,
                classes=classes,
                rho=rho,
                run=run,
                task_count=task_count,
                warmup_count=warmup_count,
                base_seed=base_seed,
                strategy=strategy,
                result_strategy=f"{strategy}__{variant}",
                job_kind="choice_sensitivity",
                beta=float(settings["beta"]),
                sample_size=int(settings["sample_size"]),
                initial_estimate_mode=initial_estimate_mode,
                remaining_time_mode=remaining_time_mode,
                victim_selection=victim_selection,
                tie_breaking=tie_breaking,
                sensitivity_variant=variant,
                seed_label=strategy,
            )
        )

    for rho in (0.5, 0.85, 0.95):
        for run in range(RUN_COUNT):
            add_job(rho, run, "PROP", "default")
            add_job(
                rho,
                run,
                "PROP",
                "initial_overall_mean",
                initial_estimate_mode="overall_mean",
            )
            add_job(
                rho,
                run,
                "PROP",
                "initial_first_observed",
                initial_estimate_mode="first_observed",
            )
            add_job(
                rho,
                run,
                "PROP",
                "remaining_no_elapsed",
                remaining_time_mode="no_elapsed",
            )
            add_job(
                rho,
                run,
                "PROP",
                "remaining_zero",
                remaining_time_mode="zero",
            )
            add_job(
                rho,
                run,
                "PROP",
                "victim_max_E_over_s",
                victim_selection="max_estimated_queue_work",
            )
            add_job(
                rho,
                run,
                "PROP",
                "victim_max_queue_length",
                victim_selection="max_queue_length",
            )
            add_job(rho, run, "PROP", "victim_max_B")
            add_job(
                rho,
                run,
                "PROP",
                "tie_lowest_index",
                tie_breaking="lowest_index",
            )
            add_job(
                rho,
                run,
                "PROP",
                "warmup_20_percent",
                warmup_count=int(round(task_count * 0.2)),
            )

            add_job(rho, run, "LL-est", "default")
            add_job(
                rho,
                run,
                "LL-est",
                "remaining_no_elapsed",
                remaining_time_mode="no_elapsed",
            )
            add_job(
                rho,
                run,
                "LL-est",
                "remaining_zero",
                remaining_time_mode="zero",
            )
    if len(jobs) != 195:
        raise AssertionError(f"Некоректний розмір sensitivity grid: {len(jobs)}.")
    if not math.isclose(overall_mean, 5.4, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("Суміш класів має мати середнє 5.4.")
    return jobs
