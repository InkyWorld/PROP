"""Асинхронний запуск тих самих стратегій у реальному часі."""

from __future__ import annotations

import asyncio
import argparse
from collections import deque
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import yaml

from taskdist.model import (
    ClassCostEstimator,
    SimulationResult,
    Task,
    TaskResult,
    TaskSpec,
    WorkerView,
    WorkerState,
)
from taskdist.strategies.base import Strategy
from taskdist.strategies.policies import PROP
from taskdist.workload import ClassDistribution, generate_workload


async def run_live(
    workload: Sequence[TaskSpec],
    speeds: Sequence[float],
    strategy: Strategy,
    initial_class_costs: dict[int, float],
    *,
    beta: float = 0.1,
    seed: int = 0,
    time_scale: float = 0.01,
) -> SimulationResult:
    """Запускає працівників як asyncio-задачі з масштабованим часом виконання.

    Значення time_scale=0.01 означає, що одна одиниця модельного часу триває
    приблизно 10 мілісекунд реального часу.
    """
    if time_scale <= 0.0:
        raise ValueError("Масштаб часу має бути додатним.")
    if not speeds or any(speed <= 0.0 for speed in speeds):
        raise ValueError("Швидкості працівників мають бути додатними.")

    workers = [WorkerState(speed=float(speed)) for speed in speeds]
    actual_costs = {
        task_spec.task_id: task_spec.actual_cost for task_spec in workload
    }
    estimator = ClassCostEstimator(initial_class_costs, beta)
    strategy.polling_requests = 0
    rng = np.random.default_rng(seed)
    worker_events = [asyncio.Event() for _ in workers]
    state_lock = asyncio.Lock()
    stop_event = asyncio.Event()
    central_buffer: deque[Task] = deque()
    completed: list[TaskResult] = []
    busy_times = [0.0 for _ in workers]
    service_start_times: list[float | None] = [None for _ in workers]
    rejected_tasks = 0
    rejected_arrivals: list[float] = []
    buffered_tasks = 0
    arrivals_done = False
    loop = asyncio.get_running_loop()
    real_start = loop.time()

    def model_time() -> float:
        """Перетворює монотонний годинник asyncio на одиниці моделі."""
        return (loop.time() - real_start) / time_scale

    def worker_views(
        now: float,
        *,
        queue_owner_id: int | None = None,
    ) -> list[WorkerView]:
        return [
            worker.view(
                now,
                include_queued_tasks=(
                    worker_id == queue_owner_id
                    and bool(getattr(strategy, "hrrn", False))
                ),
                include_queue_head=(
                    worker_id != queue_owner_id
                    and bool(getattr(strategy, "stealing", False))
                ),
            )
            for worker_id, worker in enumerate(workers)
        ]

    def all_work_finished() -> bool:
        return (
            arrivals_done
            and not central_buffer
            and all(
                worker.current_task is None and not worker.queue
                for worker in workers
            )
        )

    def wake_idle_workers() -> None:
        for worker_id, worker in enumerate(workers):
            if worker.current_task is None:
                worker_events[worker_id].set()

    async def worker_loop(worker_id: int) -> None:
        worker = workers[worker_id]
        event = worker_events[worker_id]
        while True:
            async with state_lock:
                if stop_event.is_set():
                    return

                if worker.current_task is None:
                    event.clear()
                    now = model_time()
                    selection = strategy.on_worker_free(
                        worker_id,
                        worker_views(now, queue_owner_id=worker_id),
                        now,
                        rng,
                    )
                    task = (
                        workers[selection.worker_id].take_queued_task(
                            selection.queue_index
                        )
                        if selection is not None
                        else None
                    )
                    if task is None and central_buffer:
                        task = central_buffer.popleft()

                    if task is not None:
                        worker.start_task(task, now)
                        duration = actual_costs[task.task_id] / worker.speed
                        service_start_times[worker_id] = now
                    elif all_work_finished():
                        stop_event.set()
                        wake_idle_workers()
                        return

                task = worker.current_task
                if task is None:
                    should_wait = True
                    duration = 0.0
                else:
                    should_wait = False
                    duration = actual_costs[task.task_id] / worker.speed

            if should_wait:
                await event.wait()
                continue

            await asyncio.sleep(duration * time_scale)
            async with state_lock:
                now = model_time()
                task = worker.current_task
                if task is None:
                    raise RuntimeError("Працівник втратив поточну задачу.")
                service_start = service_start_times[worker_id]
                if service_start is None:
                    raise RuntimeError("Для задачі не записано час початку.")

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
                busy_times[worker_id] += now - service_start
                estimator.observe(task.class_id, actual_costs[task.task_id])
                worker.finish_task()
                service_start_times[worker_id] = None

                if all_work_finished():
                    stop_event.set()
                    wake_idle_workers()

    async def arrival_loop() -> None:
        nonlocal arrivals_done, rejected_tasks, buffered_tasks
        previous_arrival = 0.0
        for task_spec in workload:
            if task_spec.arrival_time < previous_arrival:
                raise ValueError("Задачі мають бути впорядковані за часом прибуття.")
            delay = task_spec.arrival_time - previous_arrival
            await asyncio.sleep(delay * time_scale)
            previous_arrival = task_spec.arrival_time

            async with state_lock:
                actual_arrival = model_time()
                task = Task(
                    task_id=task_spec.task_id,
                    arrival_time=actual_arrival,
                    class_id=task_spec.class_id,
                    estimated_cost=estimator.estimate(task_spec.class_id),
                    deadline=task_spec.deadline,
                )
                worker_id = strategy.on_arrival(
                    task,
                    worker_views(actual_arrival),
                    actual_arrival,
                    rng,
                )
                if worker_id is None:
                    if strategy.overflow_policy == "buffer":
                        central_buffer.append(task)
                        buffered_tasks += 1
                    else:
                        rejected_tasks += 1
                        rejected_arrivals.append(actual_arrival)
                else:
                    workers[worker_id].add_task(task)
                    if workers[worker_id].current_task is None:
                        worker_events[worker_id].set()

        async with state_lock:
            arrivals_done = True
            if all_work_finished():
                stop_event.set()
            wake_idle_workers()

    async with asyncio.TaskGroup() as task_group:
        for worker_id in range(len(workers)):
            task_group.create_task(worker_loop(worker_id))
        task_group.create_task(arrival_loop())

    return SimulationResult(
        tasks=tuple(sorted(completed, key=lambda task: task.task_id)),
        worker_busy_time=tuple(busy_times),
        rejected_tasks=rejected_tasks,
        buffered_tasks=buffered_tasks,
        end_time=model_time(),
        polling_requests=strategy.polling_requests,
        rejected_arrivals=tuple(rejected_arrivals),
    )


async def main() -> None:
    """Запускає коротку демонстрацію live-режиму з YAML-конфігурації."""
    parser = argparse.ArgumentParser(description="Live asyncio-симуляція PROP.")
    parser.add_argument("--config", type=Path, default=Path("configs/hetero.yaml"))
    parser.add_argument("--tasks", type=int, default=20)
    parser.add_argument("--rho", type=float, default=0.5)
    parser.add_argument("--time-scale", type=float, default=0.01)
    arguments = parser.parse_args()

    with arguments.config.open("r", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    speeds = [float(speed) for speed in config["cluster"]["speeds"]]
    classes = [
        ClassDistribution(
            class_id=int(item["class_id"]),
            share=float(item["share"]),
            mean_cost=float(item["mean_cost"]),
            log_sigma=float(item["log_sigma"]),
            deadline_coefficient=float(item["deadline_coefficient"]),
        )
        for item in config["workload"]["classes"]
    ]
    mean_cost = float(config["workload"]["mean_cost"])
    arrival_rate = arguments.rho * sum(speeds) / mean_cost
    workload = generate_workload(
        arguments.tasks,
        arrival_rate,
        classes,
        seed=int(config["simulation"]["seed"]),
        mean_cost_drift=float(config["workload"].get("mean_cost_drift", 0.0)),
    )
    initial_costs = {item.class_id: item.mean_cost for item in classes}
    result = await run_live(
        workload,
        speeds,
        PROP(sample_size=int(config["simulation"]["sample_size"])),
        initial_costs,
        beta=float(config["simulation"]["beta"]),
        seed=int(config["simulation"]["seed"]) + 1,
        time_scale=arguments.time_scale,
    )
    print(
        f"Завершено {len(result.tasks)} задач; "
        f"відхилено {result.rejected_tasks}; "
        f"модельний час {result.end_time:.3f}."
    )


if __name__ == "__main__":
    asyncio.run(main())
