"""Запуск серій експериментів, збереження CSV і побудова графіків."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import pandas as pd
import yaml

from taskdist.metrics import calculate_metrics, summarize_runs
from taskdist.model import SimulationResult
from taskdist.plots import (
    plot_backpressure_tradeoff,
    plot_results,
    plot_sensitivity,
)
from taskdist.simulator import Simulator
from taskdist.strategies import (
    JSQ,
    LLest,
    P2C,
    PROP,
    PROPNoHRRN,
    PROPNoSteal,
    Random,
    RoundRobin,
    Strategy,
)
from taskdist.validation import (
    check_structural_results,
    compare_to_references,
)
from taskdist.workload import ClassDistribution, generate_workload


STRATEGY_NAMES = (
    "RR",
    "RND",
    "JSQ",
    "P2C",
    "LL-est",
    "PROP",
    "PROP_no_HRRN",
    "PROP_no_steal",
)


def create_strategy(
    name: str,
    sample_size: int = 3,
    steal_sample_size: int | None = None,
    bmax: float | None = None,
    queue_limit: int | None = None,
    overflow_policy: Literal["buffer", "reject"] = "reject",
    victim_selection: Literal[
        "max_expected_work",
        "max_estimated_queue_work",
        "max_queue_length",
    ] = "max_expected_work",
    tie_breaking: Literal["random", "lowest_index"] = "random",
) -> Strategy:
    """Створює незалежний екземпляр обраної стратегії."""
    constructors = {
        "RR": RoundRobin,
        "RND": Random,
        "JSQ": JSQ,
        "P2C": P2C,
        "LL-est": LLest,
        "PROP": PROP,
        "PROP_no_HRRN": PROPNoHRRN,
        "PROP_no_steal": PROPNoSteal,
    }
    try:
        constructor = constructors[name]
    except KeyError as error:
        raise ValueError(f"Невідома стратегія: {name}.") from error
    if name.startswith("PROP"):
        return constructor(
            sample_size=sample_size,
            steal_sample_size=steal_sample_size,
            bmax=bmax,
            queue_limit=queue_limit,
            overflow_policy=overflow_policy,
            victim_selection=victim_selection,
            tie_breaking=tie_breaking,
        )
    return constructor(queue_limit=queue_limit, tie_breaking=tie_breaking)


def _read_config(config_path: Path) -> dict[str, Any]:
    with config_path.open("r", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    if not isinstance(config, dict):
        raise ValueError("Файл конфігурації має містити YAML-словник.")
    return config


def _class_distributions(config: dict[str, Any]) -> list[ClassDistribution]:
    return [
        ClassDistribution(
            class_id=int(item["class_id"]),
            share=float(item["share"]),
            mean_cost=float(item["mean_cost"]),
            log_sigma=float(item["log_sigma"]),
            deadline_coefficient=float(item["deadline_coefficient"]),
        )
        for item in config["workload"]["classes"]
    ]


def _measurement_window(
    workload: list[Any],
    warmup_tasks: int,
) -> tuple[float, float]:
    if warmup_tasks < 0 or warmup_tasks >= len(workload):
        raise ValueError("Warm-up має бути меншим за загальну кількість задач.")
    first_measured_index = warmup_tasks
    start = workload[first_measured_index].arrival_time
    end = workload[-1].arrival_time
    if end <= start:
        raise ValueError("Потрібні щонайменше дві задачі у вимірювальному вікні.")
    return start, end


def _warmup_count(
    total_tasks: int,
    config: dict[str, Any],
    warmup_override: int | None,
) -> int:
    if warmup_override is not None:
        return warmup_override
    fraction = float(config["simulation"].get("warmup_fraction", 0.1))
    if not 0.0 <= fraction < 1.0:
        raise ValueError("Частка warm-up має бути в межах [0, 1).")
    return int(round(total_tasks * fraction))


def _initial_costs(
    classes: list[ClassDistribution],
    initial_estimate: str = "class_mean",
) -> dict[int, float]:
    """Використовує середнє класу як задокументовану початкову оцінку."""
    if initial_estimate != "class_mean":
        raise ValueError("Підтримується лише initial_estimate: class_mean.")
    return {item.class_id: item.mean_cost for item in classes}


def _evaluate(
    workload: list[Any],
    speeds: list[float],
    initial_costs: dict[int, float],
    strategy: Strategy,
    *,
    beta: float,
    seed: int,
    arrival_rate: float,
    measure_start: float,
    measure_end: float,
    telemetry_delay: float = 0.0,
) -> tuple[SimulationResult, dict[str, float | int]]:
    result = Simulator(
        speeds,
        strategy,
        initial_costs,
        beta=beta,
        seed=seed,
        telemetry_delay=telemetry_delay,
    ).run(workload)
    metrics = calculate_metrics(
        result,
        speeds,
        arrival_rate,
        measure_start=measure_start,
        measure_end=measure_end,
    )
    return result, metrics.as_dict()


def run_experiments(
    config_path: Path,
    output_dir: Path,
    *,
    tasks_override: int | None = None,
    runs_override: int | None = None,
    warmup_override: int | None = None,
    rho_override: list[float] | None = None,
    strategy_override: list[str] | None = None,
    include_sensitivity: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Виконує базове порівняння та аналіз чутливості за YAML-конфігурацією."""
    config = _read_config(config_path)
    speeds = [float(speed) for speed in config["cluster"]["speeds"]]
    mean_cost = float(config["workload"]["mean_cost"])
    classes = _class_distributions(config)
    initial_costs = _initial_costs(
        classes,
        str(config["workload"].get("initial_estimate", "class_mean")),
    )
    mean_cost_drift = float(config["workload"].get("mean_cost_drift", 0.0))
    settings = config["simulation"]
    total_task_count = int(
        settings["tasks_per_run"] if tasks_override is None else tasks_override
    )
    run_count = int(settings["runs"] if runs_override is None else runs_override)
    warmup_count = _warmup_count(
        total_task_count, config, warmup_override
    )
    beta = float(settings["beta"])
    base_seed = int(settings["seed"])
    rho_values = (
        [float(value) for value in settings["rho_values"]]
        if rho_override is None
        else rho_override
    )
    strategy_names = STRATEGY_NAMES if strategy_override is None else tuple(strategy_override)
    unknown_strategies = set(strategy_names) - set(STRATEGY_NAMES)
    if unknown_strategies:
        raise ValueError(f"Невідомі стратегії: {sorted(unknown_strategies)}.")
    if not strategy_names:
        raise ValueError("Потрібно задати хоча б одну стратегію.")
    if not rho_values or any(value <= 0.0 for value in rho_values):
        raise ValueError("Потрібно задати додатні rho.")
    if total_task_count < 2 or run_count < 1:
        raise ValueError("Потрібні щонайменше дві задачі й один повтор.")
    if warmup_count >= total_task_count:
        raise ValueError("Warm-up має бути меншим за кількість задач у повторі.")

    raw_rows: list[dict[str, float | int | str]] = []
    sensitivity_rows: list[dict[str, float | int | str]] = []
    for run_index in range(run_count):
        workload_seed = base_seed + run_index * 1_000_003 + 991
        for rho in rho_values:
            arrival_rate = rho * sum(speeds) / mean_cost
            workload = generate_workload(
                total_task_count,
                arrival_rate=arrival_rate,
                classes=classes,
                seed=workload_seed,
                mean_cost_drift=mean_cost_drift,
            )
            measure_start, measure_end = _measurement_window(workload, warmup_count)

            for strategy_index, strategy_name in enumerate(strategy_names):
                strategy_seed = (
                    base_seed
                    + run_index * 1_000_003
                    + strategy_index * 10_007
                )
                _, metric_values = _evaluate(
                    workload,
                    speeds,
                    initial_costs,
                    create_strategy(
                        strategy_name,
                        sample_size=int(settings["sample_size"]),
                        steal_sample_size=settings.get("steal_sample_size"),
                        bmax=settings.get("bmax"),
                        queue_limit=settings.get("queue_limit"),
                    ),
                    beta=beta,
                    seed=strategy_seed,
                    arrival_rate=arrival_rate,
                    measure_start=measure_start,
                    measure_end=measure_end,
                    telemetry_delay=float(settings.get("telemetry_delay", 0.0)),
                )
                raw_rows.append(
                    {
                        "strategy": strategy_name,
                        "rho": rho,
                        "run": run_index,
                        "task_count": total_task_count,
                        "workload_seed": workload_seed,
                        "strategy_seed": strategy_seed,
                        **metric_values,
                    }
                )

            if include_sensitivity:
                sensitivity_rhos = {
                    float(value)
                    for value in settings.get(
                        "sensitivity_rhos",
                        [settings.get("sensitivity_rho", 0.85)],
                    )
                }
                if rho not in sensitivity_rhos:
                    continue
                sample_sizes = [
                    int(value)
                    for value in settings.get("sensitivity_sample_sizes", range(1, 9))
                ]
                beta_values = [
                    float(value)
                    for value in settings.get(
                        "sensitivity_betas", [0.02, 0.05, 0.1, 0.2, 0.4, 0.7]
                    )
                ]

                for index, sample_size in enumerate(sample_sizes):
                    _, metric_values = _evaluate(
                        workload,
                        speeds,
                        initial_costs,
                        PROP(
                            sample_size=sample_size,
                            steal_sample_size=settings.get("steal_sample_size"),
                            bmax=settings.get("bmax"),
                            queue_limit=settings.get("queue_limit"),
                        ),
                        beta=beta,
                        seed=base_seed + run_index * 1_000_003 + index * 10_007,
                        arrival_rate=arrival_rate,
                        measure_start=measure_start,
                        measure_end=measure_end,
                        telemetry_delay=float(settings.get("telemetry_delay", 0.0)),
                    )
                    sensitivity_rows.append(
                        {
                            "parameter": "sample_size",
                            "sample_size": sample_size,
                            "beta": float("nan"),
                            "rho": rho,
                            "run": run_index,
                            "task_count": total_task_count,
                            **metric_values,
                        }
                    )

                for index, beta_value in enumerate(beta_values):
                    _, metric_values = _evaluate(
                        workload,
                        speeds,
                        initial_costs,
                        PROP(
                            sample_size=int(settings["sample_size"]),
                            steal_sample_size=settings.get("steal_sample_size"),
                            bmax=settings.get("bmax"),
                            queue_limit=settings.get("queue_limit"),
                        ),
                        beta=beta_value,
                        seed=base_seed + run_index * 1_000_003 + index * 20_011,
                        arrival_rate=arrival_rate,
                        measure_start=measure_start,
                        measure_end=measure_end,
                        telemetry_delay=float(settings.get("telemetry_delay", 0.0)),
                    )
                    sensitivity_rows.append(
                        {
                            "parameter": "beta",
                            "sample_size": float("nan"),
                            "beta": beta_value,
                            "rho": rho,
                            "run": run_index,
                            "task_count": total_task_count,
                            **metric_values,
                        }
                    )

    raw_results = pd.DataFrame(raw_rows)
    summary = summarize_runs(raw_rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_results.to_csv(output_dir / "runs.csv", index=False)
    summary.to_csv(output_dir / "summary.csv", index=False)

    ablation = summary[
        summary["strategy"].isin(["PROP", "PROP_no_HRRN", "PROP_no_steal"])
    ]
    ablation.to_csv(output_dir / "ablation.csv", index=False)
    plot_results(summary, output_dir)

    sensitivity = pd.DataFrame(sensitivity_rows)
    if not sensitivity.empty:
        sensitivity_summary = summarize_runs(
            sensitivity_rows,
            group_columns=[
                "parameter",
                "sample_size",
                "beta",
                "rho",
                "task_count",
            ],
        )
        sensitivity_summary.to_csv(output_dir / "sensitivity.csv", index=False)
        plot_sensitivity(sensitivity_summary, output_dir)
        sensitivity = sensitivity_summary
    validation = compare_to_references(
        summary,
        sensitivity,
        str(config["cluster"]["name"]),
        total_task_count,
    )
    validation.to_csv(output_dir / "validation.csv", index=False)
    structural_checks = check_structural_results(
        summary,
        sensitivity,
        str(config["cluster"]["name"]),
    )
    structural_checks.to_csv(output_dir / "structural_checks.csv", index=False)
    return summary, sensitivity


def run_backpressure_experiments(
    config_path: Path,
    output_dir: Path,
    *,
    tasks_per_run: int = 20000,
    run_count: int | None = None,
    warmup_count: int | None = None,
) -> pd.DataFrame:
    """Порівнює відмови й затримки для заданих порогів Bmax."""
    config = _read_config(config_path)
    speeds = [float(speed) for speed in config["cluster"]["speeds"]]
    mean_cost = float(config["workload"]["mean_cost"])
    classes = _class_distributions(config)
    initial_costs = _initial_costs(
        classes,
        str(config["workload"].get("initial_estimate", "class_mean")),
    )
    settings = config["simulation"]
    warmup_count = _warmup_count(tasks_per_run, config, warmup_count)
    run_count = int(settings["runs"] if run_count is None else run_count)
    base_seed = int(settings["seed"])
    beta = float(settings["beta"])
    drift = float(config["workload"].get("mean_cost_drift", 0.0))
    bmax_values = config.get("backpressure", {}).get(
        "bmax_values", [5.0, 10.0, 20.0, 40.0]
    )
    overflow_policy = config.get("backpressure", {}).get(
        "overflow_policy", "reject"
    )
    if run_count < 1 or tasks_per_run < 2 or warmup_count < 0:
        raise ValueError("Для backpressure потрібні задачі, повтор і коректний warm-up.")
    rows: list[dict[str, float | int | str]] = []

    for run_index in range(run_count):
        workload_seed = base_seed + run_index * 1_000_003 + 991
        for rho in [float(value) for value in settings["rho_values"]]:
            arrival_rate = rho * sum(speeds) / mean_cost
            workload = generate_workload(
                tasks_per_run,
                arrival_rate,
                classes,
                seed=workload_seed,
                mean_cost_drift=drift,
            )
            measure_start, measure_end = _measurement_window(workload, warmup_count)
            for bmax in bmax_values:
                _, metrics = _evaluate(
                    workload,
                    speeds,
                    initial_costs,
                    PROP(
                        bmax=float(bmax),
                        overflow_policy=overflow_policy,
                    ),
                    beta=beta,
                    seed=base_seed + run_index * 1_000_003 + int(float(bmax) * 100),
                    arrival_rate=arrival_rate,
                    measure_start=measure_start,
                    measure_end=measure_end,
                    telemetry_delay=float(settings.get("telemetry_delay", 0.0)),
                )
                rows.append(
                    {
                        "bmax": float(bmax),
                        "rho": rho,
                        "run": run_index,
                        **metrics,
                    }
                )

    frame = pd.DataFrame(rows)
    summary = (
        frame.groupby(["bmax", "rho"], as_index=False)
        .mean(numeric_only=True)
        .sort_values(["rho", "bmax"])
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_dir / "backpressure_runs.csv", index=False)
    summary.to_csv(output_dir / "backpressure.csv", index=False)
    plot_backpressure_tradeoff(summary, output_dir)
    return summary


def run_scalability_experiments(
    config_path: Path,
    output_dir: Path,
    *,
    task_count: int = 1000,
) -> pd.DataFrame:
    """Вимірює polling на кластерах із 8, 100 та 1000 працівників."""
    if task_count < 2:
        raise ValueError("Для тесту масштабування потрібно щонайменше дві задачі.")
    config = _read_config(config_path)
    classes = _class_distributions(config)
    mean_cost = float(config["workload"]["mean_cost"])
    initial_costs = _initial_costs(
        classes,
        str(config["workload"].get("initial_estimate", "class_mean")),
    )
    settings = config["simulation"]
    beta = float(settings["beta"])
    seed = int(settings["seed"])
    rho = float(settings.get("sensitivity_rho", 0.85))
    drift = float(config["workload"].get("mean_cost_drift", 0.0))
    rows: list[dict[str, float | int]] = []

    for worker_count in (8, 100, 1000):
        speeds = [1.0] * worker_count
        arrival_rate = rho * worker_count / mean_cost
        workload = generate_workload(
            task_count,
            arrival_rate,
            classes,
            seed=seed + worker_count,
            mean_cost_drift=drift,
        )
        measure_start, measure_end = _measurement_window(workload, 0)
        strategy = PROP(
            sample_size=min(3, worker_count),
            steal_sample_size=min(3, max(1, worker_count - 1)),
        )
        result, metrics = _evaluate(
            workload,
            speeds,
            initial_costs,
            strategy,
            beta=beta,
            seed=seed + worker_count + 1,
            arrival_rate=arrival_rate,
            measure_start=measure_start,
            measure_end=measure_end,
            telemetry_delay=float(settings.get("telemetry_delay", 0.0)),
        )
        rows.append(
            {
                "worker_count": worker_count,
                "rho": rho,
                "polling_requests": result.polling_requests,
                "polling_requests_per_task": result.polling_requests / task_count,
                **metrics,
            }
        )

    frame = pd.DataFrame(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_dir / "scalability.csv", index=False)
    return frame


def main() -> None:
    """Запускає паралельний preset-раннер."""
    from taskdist.runner import main as runner_main

    runner_main()


if __name__ == "__main__":
    main()
