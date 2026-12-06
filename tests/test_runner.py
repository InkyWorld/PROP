from collections import Counter
from pathlib import Path

from taskdist.experiment_jobs import (
    SimulationJob,
    _build_jobs,
    build_implementation_sensitivity_jobs,
    build_large_diagnostic_jobs,
    build_little_law_jobs,
    build_oracle_control_jobs,
)


def test_thesis_and_quick_presets_have_exact_job_grids() -> None:
    thesis_jobs = _build_jobs("thesis", 30_000, 5, 42)
    quick_jobs = _build_jobs("quick", 30_000, 2, 42)

    assert len(thesis_jobs) == 340
    assert Counter((job.cluster, job.job_kind) for job in thesis_jobs) == {
        ("hetero", "main"): 160,
        ("hetero", "sample_size"): 50,
        ("hetero", "beta"): 40,
        ("homo", "main"): 90,
    }
    assert len(quick_jobs) == 56
    assert Counter((job.cluster, job.job_kind) for job in quick_jobs) == {
        ("hetero", "main"): 32,
        ("homo", "main"): 24,
    }


def test_job_raw_filenames_are_unique_across_clusters_and_sensitivity() -> None:
    jobs = _build_jobs("thesis", 30_000, 5, 42)

    assert len({job.file_name for job in jobs}) == len(jobs)


def test_oracle_control_and_large_sample_jobs_are_separate_from_thesis_grid() -> None:
    config_path = Path("configs/hetero.yaml")
    thesis_jobs = _build_jobs("thesis", 30_000, 5, 42)
    predicted = build_oracle_control_jobs(
        config_path,
        oracle_remaining=False,
    )
    oracle = build_oracle_control_jobs(
        config_path,
        oracle_remaining=True,
    )
    large = build_large_diagnostic_jobs(config_path, task_count=300_000)
    little_law = build_little_law_jobs(config_path)

    assert all(not job.oracle_remaining for job in thesis_jobs)
    assert len(predicted) == len(oracle) == 30
    assert all(not job.oracle_remaining for job in predicted)
    assert all(job.oracle_remaining for job in oracle)
    assert all(
        left.signature != right.signature
        for left, right in zip(predicted, oracle, strict=True)
    )
    assert len(large) == 6
    assert {job.strategy for job in large} == {"JSQ", "LL-est", "PROP"}
    assert {job.rho for job in large} == {0.85, 0.95}
    assert all(job.run == 0 and job.task_count == 300_000 for job in large)
    assert len(little_law) == 8
    assert {job.rho for job in little_law} == {0.85}
    assert {job.strategy for job in little_law} == {
        "RR",
        "RND",
        "JSQ",
        "P2C",
        "LL-est",
        "PROP",
        "PROP_no_HRRN",
        "PROP_no_steal",
    }


def test_implementation_sensitivity_grid_pairs_seeds_and_changes_one_choice() -> None:
    jobs = build_implementation_sensitivity_jobs(Path("configs/hetero.yaml"))

    assert len(jobs) == 195
    assert {job.rho for job in jobs} == {0.5, 0.85, 0.95}
    assert all(
        job.task_count == 30_000 and job.warmup_count in {3_000, 6_000}
        for job in jobs
    )
    assert all(job.job_kind == "choice_sensitivity" for job in jobs)
    assert len({job.file_name for job in jobs}) == len(jobs)

    for (strategy, _, _), group in _group_sensitivity_jobs(jobs).items():
        assert len(group) == (10 if strategy == "PROP" else 3)
        assert len({job.workload_seed for job in group}) == 1
        assert len({job.strategy_seed for job in group}) == 1
        baseline_warmups = {
            job.warmup_count
            for job in group
            if job.sensitivity_variant != "warmup_20_percent"
        }
        assert len(baseline_warmups) == 1
        default = next(
            job for job in group if job.sensitivity_variant == "default"
        )
        assert default.initial_estimate_mode == "class_mean"


def _group_sensitivity_jobs(
    jobs: list[SimulationJob],
) -> dict[tuple[str, float, int], list[SimulationJob]]:
    groups: dict[tuple[str, float, int], list[SimulationJob]] = {}
    for job in jobs:
        groups.setdefault((job.strategy, job.rho, job.run), []).append(job)
    return groups
