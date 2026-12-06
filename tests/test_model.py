"""Тести оцінювача та незмінності оцінок задач у чергах."""

from taskdist.model import ClassCostEstimator, Task, WorkerState


def test_cost_estimator_uses_exponential_smoothing() -> None:
    estimator = ClassCostEstimator({1: 10.0}, beta=0.1)

    estimator.observe(1, 20.0)

    assert estimator.estimate(1) == 11.0


def test_first_observation_initializes_then_uses_exponential_smoothing() -> None:
    estimator = ClassCostEstimator(
        {1: 1.0, 2: 6.0},
        beta=0.1,
        initialize_from_first_observation=True,
    )

    assert estimator.estimate(1) == 1.0
    estimator.observe(1, 8.0)
    assert estimator.estimate(1) == 8.0
    estimator.observe(1, 10.0)
    assert estimator.estimate(1) == 8.2
    estimator.observe(2, 30.0)
    assert estimator.estimate(2) == 30.0


def test_queued_estimates_remain_fixed_after_class_estimate_changes() -> None:
    estimator = ClassCostEstimator({1: 10.0}, beta=0.1)
    worker = WorkerState(speed=2.0)
    queued_task = Task(
        task_id=1,
        arrival_time=0.0,
        class_id=1,
        estimated_cost=estimator.estimate(1),
        deadline=12.0,
    )
    worker.add_task(queued_task)

    estimator.observe(1, 30.0)
    later_task = Task(
        task_id=2,
        arrival_time=1.0,
        class_id=1,
        estimated_cost=estimator.estimate(1),
        deadline=12.0,
    )
    worker.add_task(later_task)

    assert queued_task.estimated_cost == 10.0
    assert later_task.estimated_cost == 12.0
    assert worker.queued_estimated_cost == 22.0
    assert worker.expected_work(0.0) == 11.0


def test_removing_fifo_and_arbitrary_tasks_keeps_estimated_sum_correct() -> None:
    worker = WorkerState(speed=1.0)
    tasks = [
        Task(index, float(index), 1, float(index + 1), 12.0)
        for index in range(4)
    ]
    for task in tasks:
        worker.add_task(task)

    middle = worker.take_queued_task(index=2)
    oldest = worker.take_queued_task()

    assert middle.task_id == 2
    assert oldest.task_id == 0
    assert worker.queued_estimated_cost == 6.0


def test_worker_view_supports_remaining_time_sensitivity_modes() -> None:
    worker = WorkerState(speed=2.0)
    worker.start_task(
        Task(
            task_id=1,
            arrival_time=0.0,
            class_id=1,
            estimated_cost=8.0,
            deadline=12.0,
        ),
        0.0,
    )

    assert worker.view(1.0).remaining_time_estimate == 3.0
    assert (
        worker.view(1.0, remaining_time_mode="no_elapsed").remaining_time_estimate
        == 4.0
    )
    assert worker.view(1.0, remaining_time_mode="zero").remaining_time_estimate == 0.0
