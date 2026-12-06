"""Дискретно-подієва симуляція на основі черги heapq."""

from __future__ import annotations

import heapq
import math
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Literal, Sequence

import numpy as np

from taskdist.model import (
    ClassCostEstimator,
    SimulationResult,
    Task,
    TaskResult,
    TaskSpec,
    WorkerView,
    WorkerSnapshot,
    WorkerState,
)
from taskdist.strategies.base import Strategy


class _EventPriority(IntEnum):
    """Завершення обробляються раніше за прибуття в той самий момент часу."""

    COMPLETION = 0
    ARRIVAL = 1


@dataclass(order=True, slots=True)
class _Event:
    """Подія heapq; додаткові поля не впливають на порядок."""

    time: float
    priority: int
    sequence: int
    kind: str = field(compare=False)
    task_spec: TaskSpec | None = field(default=None, compare=False)
    worker_id: int | None = field(default=None, compare=False)


class Simulator:
    """Запускає один потік задач проти однієї стратегії розподілу."""

    def __init__(
        self,
        speeds: Sequence[float],
        strategy: Strategy,
        initial_class_costs: dict[int, float],
        *,
        beta: float = 0.1,
        seed: int = 0,
        telemetry_delay: float = 0.0,
        debug_invariants: bool = False,
        oracle_remaining: bool = False,
        remaining_time_mode: Literal["elapsed", "no_elapsed", "zero"] = "elapsed",
        initialize_estimator_from_first_observation: bool = False,
    ) -> None:
        if not speeds or any(speed <= 0.0 for speed in speeds):
            raise ValueError("Швидкості працівників мають бути додатними.")
        if telemetry_delay < 0.0:
            raise ValueError("Затримка телеметрії не може бути від'ємною.")
        if remaining_time_mode not in ("elapsed", "no_elapsed", "zero"):
            raise ValueError("Невідомий режим прогнозу залишку.")
        self.speeds = tuple(float(speed) for speed in speeds)
        self.strategy = strategy
        self.strategy.polling_requests = 0
        self.estimator = ClassCostEstimator(
            initial_class_costs,
            beta,
            initialize_from_first_observation=(
                initialize_estimator_from_first_observation
            ),
        )
        self.rng = np.random.default_rng(seed)
        self.telemetry_delay = telemetry_delay
        self.debug_invariants = debug_invariants
        self.oracle_remaining = oracle_remaining
        self.remaining_time_mode = remaining_time_mode

    def run(self, workload: Sequence[TaskSpec]) -> SimulationResult:
        """Обробляє всі прибуття й завершує симуляцію після спорожнення системи."""
        workers = [WorkerState(speed=speed) for speed in self.speeds]
        actual_costs = {
            task_spec.task_id: task_spec.actual_cost for task_spec in workload
        }
        if len(actual_costs) != len(workload):
            raise ValueError("Ідентифікатори задач мають бути унікальними.")
        actual_finish_times: list[float | None] = [None for _ in workers]
        events: list[_Event] = []
        sequence = 0
        for task_spec in workload:
            if task_spec.actual_cost <= 0.0 or task_spec.deadline <= 0.0:
                raise ValueError("Вартість і дедлайн задачі мають бути додатними.")
            if task_spec.arrival_time < 0.0:
                raise ValueError("Час прибуття не може бути від'ємним.")
            heapq.heappush(
                events,
                _Event(
                    time=task_spec.arrival_time,
                    priority=_EventPriority.ARRIVAL,
                    sequence=sequence,
                    kind="arrival",
                    task_spec=task_spec,
                ),
            )
            sequence += 1

        completed: list[TaskResult] = []
        busy_times = [0.0 for _ in workers]
        central_buffer: deque[Task] = deque()
        rejected_tasks = 0
        rejected_arrivals: list[float] = []
        rejected_ids: set[int] = set()
        arrived_ids: set[int] = set()
        buffered_tasks = 0
        now = 0.0
        telemetry_times: list[float] = []
        telemetry_history: list[tuple[WorkerView, ...]] = []

        def worker_views(
            time: float,
            *,
            queue_owner_id: int | None = None,
            include_queue_heads: bool = False,
        ) -> list[WorkerView]:
            views = []
            for worker_id, worker in enumerate(workers):
                remaining = None
                if self.oracle_remaining and worker.current_task is not None:
                    finish_time = actual_finish_times[worker_id]
                    if finish_time is None:
                        raise RuntimeError("Для поточної задачі немає часу завершення.")
                    remaining = max(0.0, finish_time - time)
                views.append(
                    worker.view(
                        time,
                        remaining_time_estimate=remaining,
                        remaining_time_mode=self.remaining_time_mode,
                        include_queued_tasks=(
                            worker_id == queue_owner_id
                            and bool(getattr(self.strategy, "hrrn", False))
                        ),
                        include_queue_head=(
                            include_queue_heads and worker_id != queue_owner_id
                        ),
                    )
                )
            return views

        def record_telemetry(time: float) -> None:
            if self.telemetry_delay == 0.0:
                return
            snapshot = tuple(worker_views(time))
            telemetry_times.append(time)
            telemetry_history.append(snapshot)

            cutoff = time - self.telemetry_delay
            keep_from = max(0, bisect_right(telemetry_times, cutoff) - 1)
            if keep_from:
                del telemetry_times[:keep_from]
                del telemetry_history[:keep_from]

        def visible_workers(time: float) -> list[WorkerView]:
            if self.telemetry_delay == 0.0:
                return worker_views(time)
            cutoff = time - self.telemetry_delay
            snapshot_index = bisect_right(telemetry_times, cutoff) - 1
            if snapshot_index < 0:
                snapshot_index = 0
            snapshot = telemetry_history[snapshot_index]
            return [
                WorkerSnapshot(
                    speed=worker.speed,
                    queue_length=worker.queue_length,
                    queued_tasks=worker.queued_tasks,
                    oldest_queued_task=worker.oldest_queued_task,
                    queued_estimated_cost=worker.queued_estimated_cost,
                    has_current_task=worker.has_current_task,
                    remaining_time_estimate=max(
                        0.0,
                        worker.remaining_time_estimate
                        + worker.snapshot_time
                        - cutoff,
                    )
                    if worker.has_current_task
                    else 0.0,
                    snapshot_time=cutoff,
                    healthy=worker.healthy,
                )
                for worker in snapshot
            ]

        record_telemetry(0.0)

        def start_task(worker_id: int, task: Task, start_time: float) -> None:
            nonlocal sequence
            worker = workers[worker_id]
            worker.start_task(task, start_time)
            duration = actual_costs[task.task_id] / worker.speed
            finish_time = start_time + duration
            actual_finish_times[worker_id] = finish_time
            busy_times[worker_id] += duration
            heapq.heappush(
                events,
                _Event(
                    time=finish_time,
                    priority=_EventPriority.COMPLETION,
                    sequence=sequence,
                    kind="completion",
                    worker_id=worker_id,
                ),
            )
            sequence += 1

        def fill_free_worker(worker_id: int, time: float) -> None:
            selection = self.strategy.on_worker_free(
                worker_id,
                worker_views(
                    time,
                    queue_owner_id=worker_id,
                    include_queue_heads=bool(
                        getattr(self.strategy, "stealing", False)
                    ),
                ),
                time,
                self.rng,
            )
            task = None
            if selection is not None:
                source = workers[selection.worker_id]
                task = source.take_queued_task(selection.queue_index)
            if task is None and central_buffer:
                task = central_buffer.popleft()
            if task is not None:
                start_task(worker_id, task, time)

        def check_invariants() -> None:
            if not self.debug_invariants:
                return
            active_ids: list[int] = []
            for worker in workers:
                exact_queue_sum = math.fsum(
                    task.estimated_cost for task in worker.queue
                )
                if not math.isclose(
                    worker.queued_estimated_cost,
                    exact_queue_sum,
                    rel_tol=1e-12,
                    abs_tol=1e-12,
                ):
                    raise AssertionError("Сума оцінок черги не відповідає її задачам.")
                active_ids.extend(task.task_id for task in worker.queue)
                if worker.current_task is not None:
                    active_ids.append(worker.current_task.task_id)
            active_ids.extend(task.task_id for task in central_buffer)
            completed_ids = [task.task_id for task in completed]
            all_ids = active_ids + completed_ids + list(rejected_ids)
            if len(all_ids) != len(set(all_ids)):
                raise AssertionError("Задачу втрачено або продубльовано.")
            if set(all_ids) != arrived_ids:
                raise AssertionError("Стан задач не узгоджується з прибуттями.")

        while events:
            event = heapq.heappop(events)
            now = event.time

            if event.kind == "arrival":
                task_spec = event.task_spec
                if task_spec is None:
                    raise RuntimeError("Подія прибуття не містить задачі.")
                task = Task(
                    task_id=task_spec.task_id,
                    arrival_time=task_spec.arrival_time,
                    class_id=task_spec.class_id,
                    estimated_cost=self.estimator.estimate(task_spec.class_id),
                    deadline=task_spec.deadline,
                )
                arrived_ids.add(task.task_id)
                worker_id = self.strategy.on_arrival(
                    task, visible_workers(now), now, self.rng
                )
                if worker_id is None:
                    if self.strategy.overflow_policy == "buffer":
                        central_buffer.append(task)
                        buffered_tasks += 1
                    else:
                        rejected_tasks += 1
                        rejected_arrivals.append(now)
                        rejected_ids.add(task.task_id)
                    record_telemetry(now)
                    check_invariants()
                    continue
                workers[worker_id].add_task(task)
                if workers[worker_id].current_task is None:
                    fill_free_worker(worker_id, now)
                record_telemetry(now)
                check_invariants()
                continue

            worker_id = event.worker_id
            if worker_id is None:
                raise RuntimeError("Подія завершення не містить індексу працівника.")
            worker = workers[worker_id]
            task = worker.current_task
            if task is None:
                raise RuntimeError("Працівник завершив задачу, якої не виконував.")

            completed.append(
                TaskResult(
                    task_id=task.task_id,
                    class_id=task.class_id,
                    arrival_time=task.arrival_time,
                    completion_time=now,
                    actual_cost=actual_costs[task.task_id],
                    estimated_cost=task.estimated_cost,
                    deadline=task.deadline,
                    worker_id=worker_id,
                )
            )
            self.estimator.observe(task.class_id, actual_costs[task.task_id])
            worker.finish_task()
            actual_finish_times[worker_id] = None
            fill_free_worker(worker_id, now)
            record_telemetry(now)
            check_invariants()

        check_invariants()

        return SimulationResult(
            tasks=tuple(completed),
            worker_busy_time=tuple(busy_times),
            rejected_tasks=rejected_tasks,
            buffered_tasks=buffered_tasks,
            end_time=now,
            polling_requests=self.strategy.polling_requests,
            rejected_arrivals=tuple(rejected_arrivals),
        )
