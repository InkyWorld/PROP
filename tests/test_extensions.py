"""Тести необов'язкових режимів дрейфу, телеметрії та polling."""

import numpy as np
from numpy.random import Generator

from taskdist.model import Task, TaskSpec, WorkerView, WorkerState
from taskdist.simulator import Simulator
from taskdist.strategies.policies import PROP
from taskdist.workload import ClassDistribution, generate_workload


def test_cost_drift_changes_mean_cost_and_deadline_together() -> None:
    distribution = ClassDistribution(1, 1.0, 1.0, 0.0, 2.0)

    workload = generate_workload(
        5,
        1.0,
        [distribution],
        seed=6,
        mean_cost_drift=0.1,
    )

    for task in workload:
        expected_cost = 1.0 + 0.1 * task.arrival_time
        assert np.isclose(task.actual_cost, expected_cost)
        assert np.isclose(task.deadline, expected_cost * 2.0)


def test_delayed_telemetry_and_polling_counter_work_in_simulator() -> None:
    workload = [
        TaskSpec(index, index * 0.1, 1, 0.5, 2.0)
        for index in range(12)
    ]
    strategy = PROP(sample_size=2, stealing=False)

    result = Simulator(
        [1.0] * 8,
        strategy,
        {1: 0.5},
        seed=8,
        telemetry_delay=0.25,
    ).run(workload)

    assert len(result.tasks) == len(workload)
    assert result.polling_requests == 2 * len(workload)


def test_telemetry_snapshot_is_stale_by_configured_delay() -> None:
    observed_workloads: list[float] = []

    class ObservingPROP(PROP):
        def on_arrival(
            self,
            task: Task,
            workers: list[WorkerView],
            now: float,
            rng: Generator,
        ) -> int | None:
            observed_workloads.append(workers[0].expected_work(now))
            return super().on_arrival(task, workers, now, rng)

    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=10.0, deadline=20.0),
        TaskSpec(1, 2.0, 1, actual_cost=1.0, deadline=20.0),
    ]

    Simulator(
        [1.0],
        ObservingPROP(sample_size=1, stealing=False),
        {1: 1.0},
        seed=3,
        telemetry_delay=1.0,
    ).run(workload)

    assert observed_workloads == [0.0, 0.0]


def test_sampled_stealing_polls_only_the_selected_victim_subset() -> None:
    workers = [WorkerState(speed=1.0) for _ in range(20)]
    workers[1].add_task(
        Task(
            task_id=1,
            arrival_time=0.0,
            class_id=1,
            estimated_cost=1.0,
            deadline=2.0,
        )
    )
    strategy = PROP(sample_size=1, steal_sample_size=3)

    strategy.on_worker_free(
        0,
        [worker.view(0.0, include_queued_tasks=True) for worker in workers],
        0.0,
        np.random.default_rng(1),
    )

    assert strategy.polling_requests == 3
