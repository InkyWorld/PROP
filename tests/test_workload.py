"""Тести відтворюваності генератора задач."""

from math import exp

import numpy as np

from taskdist.workload import ClassDistribution, generate_workload


def test_thesis_class_parameters_have_exact_means_and_mixture_cv() -> None:
    classes = [
        ClassDistribution(1, 0.60, 1.0, 0.5, 12.0),
        ClassDistribution(2, 0.30, 6.0, 0.7, 8.0),
        ClassDistribution(3, 0.10, 30.0, 0.9, 5.0),
    ]

    for distribution in classes:
        mu, sigma = distribution.lognormal_parameters
        assert np.isclose(exp(mu + sigma**2 / 2.0), distribution.mean_cost)

    mean = sum(item.share * item.mean_cost for item in classes)
    second_moment = sum(
        item.share * item.mean_cost**2 * exp(item.log_sigma**2)
        for item in classes
    )
    mixture_cv_squared = second_moment / mean**2 - 1.0

    assert np.isclose(mean, 5.4)
    assert np.isclose(mixture_cv_squared, 6.57, atol=0.02)


def test_workload_generation_is_reproducible_and_sets_deadlines_by_class() -> None:
    classes = [
        ClassDistribution(1, 0.6, 1.0, 0.5, 12.0),
        ClassDistribution(2, 0.4, 12.0, 0.7, 3.0),
    ]

    first = generate_workload(50, 0.8, classes, seed=23)
    second = generate_workload(50, 0.8, classes, seed=23)

    assert first == second
    assert all(
        task.deadline == (12.0 if task.class_id == 1 else 36.0)
        for task in first
    )
    assert all(
        first[index].arrival_time < first[index + 1].arrival_time
        for index in range(len(first) - 1)
    )
