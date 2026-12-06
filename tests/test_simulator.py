"""Тести порядку подій і відтворюваності дискретно-подієвої симуляції."""

import numpy as np

from taskdist.model import Task, TaskSpec, WorkerState
from taskdist.simulator import Simulator
from taskdist.strategies.policies import JSQ, P2C, PROP
from taskdist.workload import ClassDistribution, generate_workload


def test_completion_is_processed_before_simultaneous_arrival() -> None:
    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=2.0, deadline=12.0),
        TaskSpec(1, 2.0, 1, actual_cost=1.0, deadline=12.0),
    ]
    simulator = Simulator([1.0], PROP(sample_size=1), {1: 1.0}, seed=2)

    result = simulator.run(workload)
    second_task = next(task for task in result.tasks if task.task_id == 1)

    assert second_task.estimated_cost == 1.1
    assert second_task.completion_time == 3.0


def test_simulator_exposes_each_estimate_only_remaining_time_mode() -> None:
    class ObservingPROP(PROP):
        def __init__(self) -> None:
            super().__init__(sample_size=1, stealing=False)
            self.remaining: list[float] = []

        def on_arrival(self, task, workers, now, rng):
            if now == 1.0:
                self.remaining.append(workers[0].remaining_time_estimate)
            return super().on_arrival(task, workers, now, rng)

    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=8.0, deadline=12.0),
        TaskSpec(1, 1.0, 1, actual_cost=1.0, deadline=12.0),
    ]
    observed = {}
    for mode in ("elapsed", "no_elapsed", "zero"):
        strategy = ObservingPROP()
        Simulator(
            [2.0],
            strategy,
            {1: 8.0},
            seed=4,
            remaining_time_mode=mode,
        ).run(workload)
        observed[mode] = strategy.remaining

    assert observed == {
        "elapsed": [3.0],
        "no_elapsed": [4.0],
        "zero": [0.0],
    }


def test_same_seed_reproduces_strategy_choices_and_results() -> None:
    workload = [
        TaskSpec(index, index * 0.2, 1, actual_cost=1.0 + index % 3, deadline=12.0)
        for index in range(30)
    ]

    first = Simulator(
        [1.0, 1.0, 0.5], PROP(sample_size=2), {1: 2.0}, seed=17
    ).run(workload)
    second = Simulator(
        [1.0, 1.0, 0.5], PROP(sample_size=2), {1: 2.0}, seed=17
    ).run(workload)

    assert first == second


def test_jsq_polls_every_healthy_worker_and_counts_current_task() -> None:
    strategy = JSQ()
    workload = [TaskSpec(0, 0.0, 1, actual_cost=1.0, deadline=12.0)]

    Simulator(
        [1.0] * 8,
        strategy,
        {1: 1.0},
        seed=3,
    ).run(workload)

    assert strategy.polling_requests == 8


def test_jsq_counts_the_task_in_service_when_comparing_workers() -> None:
    strategy = JSQ()
    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=4.0, deadline=12.0),
        TaskSpec(1, 0.1, 1, actual_cost=1.0, deadline=12.0),
    ]

    result = Simulator(
        [1.0, 1.0],
        strategy,
        {1: 1.0},
        seed=3,
    ).run(workload)
    tasks_by_id = {task.task_id: task for task in result.tasks}

    assert tasks_by_id[1].worker_id != tasks_by_id[0].worker_id


def test_jsq_uses_global_minimum_while_p2c_uses_only_two_workers() -> None:
    workers = []
    for worker_id, queue_size in enumerate((3, 2, 1, 4)):
        worker = WorkerState(speed=1.0)
        for offset in range(queue_size):
            worker.add_task(
                Task(worker_id * 10 + offset, 0.0, 1, 1.0, 12.0)
            )
        workers.append(worker.view(0.0))
    incoming = Task(99, 1.0, 1, 1.0, 12.0)

    global_minimum = JSQ().on_arrival(
        task=incoming,
        workers=workers,
        now=1.0,
        rng=np.random.default_rng(1),
    )
    p2c_choices = {
        P2C().on_arrival(
            incoming,
            workers,
            1.0,
            np.random.default_rng(seed),
        )
        for seed in range(20)
    }

    assert global_minimum == 2
    assert any(choice != global_minimum for choice in p2c_choices)


def test_backpressure_can_reject_or_buffer_overloaded_arrivals() -> None:
    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=2.0, deadline=12.0),
        TaskSpec(1, 0.1, 1, actual_cost=1.0, deadline=12.0),
    ]

    rejected = Simulator(
        [1.0],
        PROP(sample_size=1, bmax=0.0, overflow_policy="reject"),
        {1: 1.0},
        seed=5,
    ).run(workload)
    buffered = Simulator(
        [1.0],
        PROP(sample_size=1, bmax=0.0, overflow_policy="buffer"),
        {1: 1.0},
        seed=5,
    ).run(workload)

    assert rejected.rejected_tasks == 1
    assert rejected.rejected_arrivals == (0.1,)
    assert len(rejected.tasks) == 1
    assert buffered.buffered_tasks == 1
    assert buffered.rejected_tasks == 0
    assert len(buffered.tasks) == 2


def test_debug_invariants_hold_after_every_event_in_random_workload() -> None:
    classes = [
        ClassDistribution(1, 0.6, 1.0, 0.5, 12.0),
        ClassDistribution(2, 0.3, 6.0, 0.7, 8.0),
        ClassDistribution(3, 0.1, 30.0, 0.9, 5.0),
    ]
    workload = generate_workload(
        5000,
        arrival_rate=0.95 * 9.0 / 5.4,
        classes=classes,
        seed=104,
    )

    result = Simulator(
        [2.0, 2.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.5],
        PROP(),
        {1: 1.0, 2: 6.0, 3: 30.0},
        seed=105,
        debug_invariants=True,
    ).run(workload)

    assert len(result.tasks) == len(workload)
