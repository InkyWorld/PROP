"""Тести числових метрик одного запуску симуляції."""

from math import sqrt

import pandas as pd

from taskdist.metrics import calculate_metrics, summarize_runs
from taskdist.model import SimulationResult, TaskResult
from taskdist.validation import check_structural_results, compare_to_references


def test_metrics_measure_response_deadline_utilization_and_little_law() -> None:
    result = SimulationResult(
        tasks=(
            TaskResult(0, 1, 0.0, 2.0, 2.0, 2.0, 1.0, 0),
            TaskResult(1, 1, 2.0, 3.0, 1.0, 1.0, 2.0, 0),
        ),
        worker_busy_time=(3.0,),
        rejected_tasks=0,
        buffered_tasks=0,
        end_time=3.0,
    )

    metrics = calculate_metrics(
        result,
        [1.0],
        arrival_rate=2.0 / 3.0,
        measure_start=0.0,
        measure_end=3.0,
    )

    assert metrics.mean_response_time == 1.5
    assert metrics.deadline_miss_share == 0.5
    assert metrics.worker_utilization_std == 0.0
    assert metrics.mean_number_in_system == 1.0
    assert metrics.lambda_times_mean_response == 1.0
    assert metrics.little_law_relative_error == 0.0


def test_little_law_structural_check_uses_stable_heterogeneous_strategies() -> None:
    summary = pd.DataFrame(
        [
            {
                "strategy": "JSQ",
                "rho": 0.85,
                "mean_response_time": 10.0,
                "little_law_relative_error": 0.0005,
            }
        ]
    )

    checks = check_structural_results(summary, pd.DataFrame(), "hetero")

    little_law = checks[checks["check_id"] == "little_law_at_0.85"]
    assert little_law.iloc[0]["verdict"] == "reproduced"


def test_rejection_rate_uses_only_arrivals_inside_measurement_window() -> None:
    result = SimulationResult(
        tasks=(TaskResult(0, 1, 0.0, 1.0, 1.0, 1.0, 2.0, 0),),
        worker_busy_time=(1.0,),
        rejected_tasks=2,
        buffered_tasks=0,
        end_time=2.0,
        rejected_arrivals=(1.5, 3.0),
    )

    metrics = calculate_metrics(
        result,
        [1.0],
        arrival_rate=1.0,
        measure_start=0.0,
        measure_end=2.0,
    )

    assert metrics.rejection_rate == 0.5
    assert metrics.lambda_times_mean_response == 0.5


def test_run_summary_reports_sample_std_and_student_t_confidence_interval() -> None:
    rows = [
        {"strategy": "PROP", "rho": 0.85, "task_count": 30000, "run": run, "mean_response_time": value}
        for run, value in enumerate([8.0, 9.0, 10.0, 11.0, 12.0])
    ]

    summary = summarize_runs(rows).iloc[0]

    assert summary["mean_response_time"] == 10.0
    assert abs(summary["mean_response_time_std"] - sqrt(2.5)) < 1e-12
    assert summary["mean_response_time_ci95_low"] < 10.0
    assert summary["mean_response_time_ci95_high"] > 10.0


def test_reference_validation_distinguishes_numeric_and_qualitative_matches() -> None:
    summary = pd.DataFrame(
        [
            {
                "strategy": strategy,
                "rho": 0.5,
                "task_count": 30000,
                "mean_response_time": value,
            }
            for strategy, value in (
                ("LL-est", 50.0),
                ("PROP", 60.0),
                ("JSQ", 65.0),
                ("P2C", 128.0),
            )
        ]
    )

    report = compare_to_references(
        summary,
        pd.DataFrame(),
        cluster="hetero",
        task_count=30000,
    )
    matching_rows = report[
        (report["reference_table"] == "2.4")
        & (report["rho"] == 0.5)
        & (report["metric"] == "mean_response_time")
    ]

    assert set(matching_rows["verdict"]) == {"qualitatively reproduced"}
