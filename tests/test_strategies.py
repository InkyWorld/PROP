"""Тести порядку обслуговування та передавання задач між працівниками."""

import numpy as np

from taskdist.model import Task, TaskSpec, WorkerState
from taskdist.simulator import Simulator
from taskdist.strategies.base import QueueSelection
from taskdist.strategies.policies import JSQ, PROP, PROPNoHRRN


def make_task(task_id: int, arrival_time: float, estimate: float = 1.0) -> Task:
    """Створює коротку задачу для тестів стратегій."""
    return Task(
        task_id=task_id,
        arrival_time=arrival_time,
        class_id=1,
        estimated_cost=estimate,
        deadline=12.0,
    )


def test_hrrn_selects_task_with_highest_response_ratio() -> None:
    workers = [WorkerState(speed=1.0)]
    workers[0].add_task(make_task(1, arrival_time=0.0, estimate=10.0))
    workers[0].add_task(make_task(2, arrival_time=8.0, estimate=1.0))
    strategy = PROP()

    selection = strategy.on_worker_free(
        0,
        [worker.view(10.0, include_queued_tasks=True) for worker in workers],
        now=10.0,
        rng=np.random.default_rng(1),
    )

    assert selection == QueueSelection(0, 1)
    selected = workers[selection.worker_id].take_queued_task(selection.queue_index)
    assert selected.task_id == 2


def test_dispatch_view_uses_estimates_and_decisions_ignore_true_cost() -> None:
    class ObservingPROP(PROP):
        def __init__(self) -> None:
            super().__init__(sample_size=2, stealing=False)
            self.observed: list[tuple[tuple[float, float], ...]] = []

        def on_arrival(self, task, workers, now, rng):
            if now == 2.0:
                self.observed.append(
                    tuple(
                        (
                            worker.remaining_time_estimate,
                            worker.expected_work(now),
                        )
                        for worker in workers
                    )
                )
            return super().on_arrival(task, workers, now, rng)

    incoming = TaskSpec(1, 2.0, 1, actual_cost=1.0, deadline=12.0)
    workload_a = [TaskSpec(0, 0.0, 1, 8.0, 12.0), incoming]
    workload_b = [TaskSpec(0, 0.0, 1, 80.0, 12.0), incoming]
    observers = [ObservingPROP(), ObservingPROP()]
    results = [
        Simulator(
            [1.0, 1.0],
            observer,
            {1: 1.0},
            seed=5,
        ).run(workload)
        for observer, workload in zip(observers, (workload_a, workload_b), strict=True)
    ]

    assert observers[0].observed == observers[1].observed
    assert results[0].tasks[1].worker_id == results[1].tasks[1].worker_id
    assert observers[0].observed == [((0.0, 0.0), (0.0, 0.0))]

    internal_worker = WorkerState(speed=1.0)
    internal_worker.start_task(make_task(8, 0.0, estimate=1.0), 0.0)
    internal_worker.add_task(make_task(9, 1.0, estimate=4.0))
    view = internal_worker.view(5.0)
    assert view.remaining_time_estimate == 0.0
    assert view.queued_estimated_cost == 4.0
    assert view.expected_work(5.0) == 4.0
    assert not hasattr(view, "completion_time")
    assert not hasattr(view, "actual_cost")
    assert not hasattr(internal_worker.current_task, "actual_cost")


def test_oracle_control_is_separate_from_default_prediction() -> None:
    class ObservingPROP(PROP):
        def __init__(self) -> None:
            super().__init__(sample_size=1, stealing=False)
            self.remaining: list[float] = []

        def on_arrival(self, task, workers, now, rng):
            if now == 2.0:
                self.remaining.append(workers[0].remaining_time_estimate)
            return super().on_arrival(task, workers, now, rng)

    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=8.0, deadline=12.0),
        TaskSpec(1, 2.0, 1, actual_cost=1.0, deadline=12.0),
    ]
    predicted = ObservingPROP()
    oracle = ObservingPROP()
    Simulator([1.0], predicted, {1: 1.0}, seed=2).run(workload)
    Simulator(
        [1.0],
        oracle,
        {1: 1.0},
        seed=2,
        oracle_remaining=True,
    ).run(workload)

    assert predicted.remaining == [0.0]
    assert oracle.remaining == [6.0]


def test_fifo_strategy_eventually_serves_every_waiting_task() -> None:
    workers = [WorkerState(speed=1.0)]
    for task_id in range(5):
        workers[0].add_task(make_task(task_id, arrival_time=float(task_id)))
    strategy = PROPNoHRRN()

    served_ids = []
    for _ in range(5):
        selection = strategy.on_worker_free(
            0,
            [workers[0].view(10.0)],
            now=10.0,
            rng=np.random.default_rng(1),
        )
        assert selection is not None
        served_ids.append(
            workers[selection.worker_id].take_queued_task(selection.queue_index).task_id
        )

    assert served_ids == [0, 1, 2, 3, 4]
    assert not workers[0].queue


def test_stealing_takes_oldest_task_only_when_thief_is_faster() -> None:
    workers = [WorkerState(speed=2.0), WorkerState(speed=1.0)]
    workers[1].start_task(make_task(10, arrival_time=0.0, estimate=8.0), 0.0)
    workers[1].add_task(make_task(1, arrival_time=0.5, estimate=2.0))
    workers[1].add_task(make_task(2, arrival_time=1.0, estimate=2.0))
    strategy = PROP()

    selection = strategy.on_worker_free(
        0,
        [
            worker.view(0.0, include_queued_tasks=True, include_queue_head=True)
            for worker in workers
        ],
        now=0.0,
        rng=np.random.default_rng(4),
    )

    assert selection == QueueSelection(1, 0)
    selected = workers[selection.worker_id].take_queued_task(selection.queue_index)
    assert selected.task_id == 1
    assert [task.task_id for task in workers[1].queue] == [2]

def test_stealing_is_forbidden_when_thief_is_busy() -> None:
    workers = [WorkerState(speed=2.0), WorkerState(speed=1.0)]
    workers[0].start_task(make_task(10, 0.0, 1.0), 0.0)
    workers[1].add_task(make_task(1, 0.5, 2.0))

    selection = PROP().on_worker_free(
        0,
        [
            worker.view(0.0, include_queued_tasks=True, include_queue_head=True)
            for worker in workers
        ],
        0.0,
        np.random.default_rng(4),
    )

    assert selection is None
    assert [task.task_id for task in workers[1].queue] == [1]


def test_stealing_is_not_attempted_before_a_nonempty_local_queue() -> None:
    workers = [WorkerState(speed=2.0), WorkerState(speed=1.0)]
    workers[0].add_task(make_task(0, 0.0, 1.0))
    workers[1].add_task(make_task(1, 0.1, 8.0))

    selection = PROP().on_worker_free(
        0,
        [
            worker.view(
                0.0,
                include_queued_tasks=worker_id == 0,
                include_queue_head=worker_id != 0,
            )
            for worker_id, worker in enumerate(workers)
        ],
        0.0,
        np.random.default_rng(4),
    )

    assert selection == QueueSelection(0, 0)
    assert [task.task_id for task in workers[1].queue] == [1]


def test_stealing_does_not_move_task_when_thief_would_not_be_faster() -> None:
    workers = [WorkerState(speed=0.5), WorkerState(speed=1.0)]
    workers[1].start_task(make_task(10, arrival_time=0.0, estimate=1.0), 0.0)
    workers[1].add_task(make_task(1, arrival_time=0.5, estimate=2.0))
    strategy = PROP()

    selected = strategy.on_worker_free(
        0,
        [
            worker.view(0.0, include_queued_tasks=True, include_queue_head=True)
            for worker in workers
        ],
        now=0.0,
        rng=np.random.default_rng(4),
    )

    assert selected is None
    assert [task.task_id for task in workers[1].queue] == [1]


def test_stealing_victim_load_variants_measure_distinct_views() -> None:
    workers = [WorkerState(speed=2.0), WorkerState(speed=1.0), WorkerState(speed=1.0)]
    workers[1].start_task(make_task(10, 0.0, estimate=8.0), 0.0)
    workers[1].add_task(make_task(11, 0.0, estimate=1.0))
    workers[1].add_task(make_task(12, 0.0, estimate=1.0))
    workers[2].add_task(make_task(20, 0.0, estimate=4.0))
    views = [
        worker.view(0.0, include_queue_head=True)
        for worker in workers
    ]

    choices = {}
    for criterion in (
        "max_expected_work",
        "max_estimated_queue_work",
        "max_queue_length",
    ):
        strategy = PROP(victim_selection=criterion)
        selection = strategy.on_worker_free(
            0,
            views,
            0.0,
            np.random.default_rng(7),
        )
        assert selection is not None
        choices[criterion] = selection.worker_id

    assert choices == {
        "max_expected_work": 1,
        "max_estimated_queue_work": 2,
        "max_queue_length": 1,
    }


def test_lowest_index_tie_breaking_is_deterministic_for_dispatch_and_hrrn() -> None:
    tied_workers = [
        WorkerState(speed=1.0).view(0.0),
        WorkerState(speed=1.0).view(0.0),
    ]
    dispatch = PROP(
        sample_size=2,
        stealing=False,
        tie_breaking="lowest_index",
    ).on_arrival(
        make_task(100, 0.0),
        tied_workers,
        0.0,
        np.random.default_rng(9),
    )
    assert dispatch == 0

    worker = WorkerState(speed=1.0)
    worker.add_task(make_task(1, 0.0, estimate=2.0))
    worker.add_task(make_task(2, 0.0, estimate=2.0))
    selection = PROP(tie_breaking="lowest_index").on_worker_free(
        0,
        [worker.view(5.0, include_queued_tasks=True)],
        5.0,
        np.random.default_rng(9),
    )
    assert selection == QueueSelection(0, 0)


def test_prop_serves_long_waiting_task_during_constant_short_arrivals() -> None:
    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=2.0, deadline=12.0),
        TaskSpec(1, 0.1, 2, actual_cost=30.0, deadline=150.0),
    ]
    workload.extend(
        TaskSpec(index + 2, 0.2 + index * 1.1, 1, 1.0, 12.0)
        for index in range(300)
    )
    result = Simulator(
        [1.0],
        PROP(sample_size=1),
        {1: 1.0, 2: 30.0},
        seed=9,
    ).run(workload)
    long_task = next(task for task in result.tasks if task.task_id == 1)
    service_start = long_task.completion_time - long_task.actual_cost

    assert service_start - long_task.arrival_time < 100.0
