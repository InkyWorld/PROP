"""Обчислення метрик затримки, дедлайнів і використання працівників."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import nan
from typing import Sequence

import numpy as np
import pandas as pd

from taskdist.model import SimulationResult, TaskResult


_STUDENT_T_95 = {
    1: 12.7062047364,
    2: 4.30265272975,
    3: 3.18244630528,
    4: 2.7764451052,
    5: 2.57058183564,
    6: 2.44691184879,
    7: 2.36462425101,
    8: 2.30600413503,
    9: 2.26215716285,
    10: 2.22813885196,
    11: 2.20098516008,
    12: 2.17881282966,
    13: 2.16036865646,
    14: 2.14478668792,
    15: 2.13144954556,
    16: 2.11990529922,
    17: 2.10981557783,
    18: 2.10092204024,
    19: 2.09302405441,
    20: 2.08596344727,
    21: 2.07961384473,
    22: 2.0738730679,
    23: 2.06865761042,
    24: 2.06389856163,
    25: 2.05953855275,
    26: 2.05552943864,
    27: 2.05183051648,
    28: 2.0484071418,
    29: 2.04522964213,
    30: 2.0422724563,
}


@dataclass(frozen=True, slots=True)
class RunMetrics:
    """Метрики одного запуску для одного методу розподілу."""

    mean_response_time: float
    p95_response_time: float
    p99_response_time: float
    mean_slowdown: float
    class_1_p95_response_time: float
    deadline_miss_share: float
    rejection_rate: float
    worker_utilization_std: float
    mean_number_in_system: float
    empirical_arrival_rate: float
    lambda_times_mean_response: float
    configured_lambda_times_mean_response: float
    little_law_relative_error: float
    completed_tasks: int
    rejected_tasks: int
    buffered_tasks: int

    def as_dict(self) -> dict[str, float | int]:
        """Перетворює метрики на словник для таблиць pandas."""
        return asdict(self)


def calculate_metrics(
    result: SimulationResult,
    worker_speeds: Sequence[float],
    arrival_rate: float,
    *,
    measure_start: float = 0.0,
    measure_end: float | None = None,
    short_class_id: int = 1,
) -> RunMetrics:
    """Обчислює метрики задач, що прибули у вимірювальному інтервалі."""
    if arrival_rate <= 0.0:
        raise ValueError("Інтенсивність прибуття має бути додатною.")
    if len(worker_speeds) != len(result.worker_busy_time):
        raise ValueError("Кількість швидкостей не збігається з кількістю працівників.")

    if measure_end is None:
        measure_end = result.end_time
    interval = measure_end - measure_start
    if interval <= 0.0:
        raise ValueError("Вимірювальний інтервал має бути додатним.")

    measured = [
        task
        for task in result.tasks
        if measure_start <= task.arrival_time <= measure_end
    ]
    if not measured:
        raise ValueError("У вимірювальному інтервалі немає завершених задач.")

    response_times = np.asarray(
        [task.response_time for task in measured], dtype=float
    )
    slowdowns = np.asarray(
        [task.response_time / task.actual_cost for task in measured], dtype=float
    )
    class_1_times = [
        task.response_time for task in measured if task.class_id == short_class_id
    ]
    miss_share = sum(
        task.response_time > task.deadline for task in measured
    ) / len(measured)
    rejected_in_window = sum(
        measure_start <= arrival_time <= measure_end
        for arrival_time in result.rejected_arrivals
    )
    offered_tasks = len(measured) + rejected_in_window
    rejection_rate = rejected_in_window / offered_tasks if offered_tasks else 0.0

    worker_busy_times = [0.0 for _ in worker_speeds]
    system_area = 0.0
    for task in result.tasks:
        system_area += max(
            0.0,
            min(task.completion_time, measure_end)
            - max(task.arrival_time, measure_start),
        )
        service_start = (
            task.completion_time
            - task.actual_cost / worker_speeds[task.worker_id]
        )
        worker_busy_times[task.worker_id] += max(
            0.0,
            min(task.completion_time, measure_end)
            - max(service_start, measure_start),
        )
    worker_utilizations = [
        busy_time / interval for busy_time in worker_busy_times
    ]
    mean_number = system_area / interval
    empirical_arrival_rate = len(measured) / interval
    lambda_w = empirical_arrival_rate * float(np.mean(response_times))
    configured_lambda_w = arrival_rate * float(np.mean(response_times))
    relative_error = abs(mean_number - lambda_w) / max(mean_number, lambda_w, 1e-12)

    return RunMetrics(
        mean_response_time=float(np.mean(response_times)),
        p95_response_time=float(np.percentile(response_times, 95)),
        p99_response_time=float(np.percentile(response_times, 99)),
        mean_slowdown=float(np.mean(slowdowns)),
        class_1_p95_response_time=(
            float(np.percentile(class_1_times, 95)) if class_1_times else nan
        ),
        deadline_miss_share=float(miss_share),
        rejection_rate=float(rejection_rate),
        worker_utilization_std=float(np.std(worker_utilizations)),
        mean_number_in_system=float(mean_number),
        empirical_arrival_rate=float(empirical_arrival_rate),
        lambda_times_mean_response=float(lambda_w),
        configured_lambda_times_mean_response=float(configured_lambda_w),
        little_law_relative_error=float(relative_error),
        completed_tasks=len(measured),
        rejected_tasks=result.rejected_tasks,
        buffered_tasks=result.buffered_tasks,
    )


def add_metrics(
    row: dict[str, float | int | str],
    metrics: RunMetrics,
) -> dict[str, float | int | str]:
    """Додає числові поля метрик до рядка експериментальної таблиці."""
    return {**row, **metrics.as_dict()}


def summarize_runs(
    rows: list[dict[str, float | int | str]],
    *,
    group_columns: list[str] | None = None,
) -> pd.DataFrame:
    """Обчислює середнє, стандартне відхилення та 95% CI між повторами."""
    frame = pd.DataFrame(rows)
    if group_columns is None:
        group_columns = ["strategy", "rho"]
        if "task_count" in frame.columns:
            group_columns.append("task_count")
    metric_columns = [
        column
        for column in frame.select_dtypes(include="number").columns
        if column
        not in {
            "run",
            "rho",
            "task_count",
            "sample_size",
            "beta",
            "workload_seed",
            "strategy_seed",
        }
    ]
    grouped = frame.groupby(group_columns, as_index=False, dropna=False)
    summary = grouped[metric_columns].mean()
    standard_deviations = (
        frame.groupby(group_columns, dropna=False)[metric_columns]
        .std(ddof=1)
        .reset_index()
    )
    run_counts = (
        frame.groupby(group_columns, dropna=False)
        .size()
        .rename("run_count")
        .reset_index()
    )
    summary = summary.merge(standard_deviations, on=group_columns, suffixes=("", "_std"))
    summary = summary.merge(run_counts, on=group_columns)

    for column in metric_columns:
        standard_column = f"{column}_std"
        degrees_of_freedom = (summary["run_count"] - 1).clip(lower=1).astype(int)
        t_critical = degrees_of_freedom.map(
            lambda value: _STUDENT_T_95.get(int(value), 1.96)
        )
        half_width = t_critical * summary[standard_column] / np.sqrt(
            summary["run_count"]
        )
        summary[f"{column}_ci95_low"] = summary[column] - half_width
        summary[f"{column}_ci95_high"] = summary[column] + half_width

    return summary.sort_values(group_columns).reset_index(drop=True)
