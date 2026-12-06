"""Реалізації базових стратегій і запропонованого методу PROP."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from numpy.random import Generator

from taskdist.model import Task, WorkerView
from taskdist.strategies.base import QueueSelection, Strategy


def _is_close(left: float, right: float) -> bool:
    """Скалярний еквівалент np.isclose для допусків, які використовує стратегія."""
    return abs(left - right) <= 1e-12 + 1e-12 * abs(right)


def _minimum_with_random_ties(
    candidates: list[int],
    values: list[float],
    rng: Generator,
    tie_breaking: Literal["random", "lowest_index"],
) -> int:
    """Обирає мінімум і розв'язує нічию згідно з налаштуванням."""
    smallest = min(values)
    tied = [
        worker_id
        for worker_id, value in zip(candidates, values, strict=True)
        if _is_close(value, smallest)
    ]
    return min(tied) if tie_breaking == "lowest_index" else int(rng.choice(tied))


class RoundRobin(Strategy):
    """Призначає задачі працівникам по черзі."""

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._next_worker = 0

    def on_arrival(
        self, task: Task, workers: Sequence[WorkerView], now: float, rng: Generator
    ) -> int | None:
        del task, now, rng
        for offset in range(len(workers)):
            worker_id = (self._next_worker + offset) % len(workers)
            worker = workers[worker_id]
            self.polling_requests += 1
            if worker.healthy and (
                self.queue_limit is None or worker.queue_length < self.queue_limit
            ):
                self._next_worker = (worker_id + 1) % len(workers)
                return worker_id
        return None


class Random(Strategy):
    """Призначає задачу рівноймовірно одному з доступних працівників."""

    def on_arrival(
        self, task: Task, workers: Sequence[WorkerView], now: float, rng: Generator
    ) -> int | None:
        del task, now
        candidates = self.sample_available_workers(workers, 1, rng)
        return int(rng.choice(candidates)) if candidates else None


class JSQ(Strategy):
    """Обирає працівника з найменшою кількістю задач у системі."""

    def on_arrival(
        self, task: Task, workers: Sequence[WorkerView], now: float, rng: Generator
    ) -> int | None:
        del task, now
        candidates = self.available_workers(workers)
        if not candidates:
            return None
        values = [float(workers[index].task_count) for index in candidates]
        return _minimum_with_random_ties(
            candidates,
            values,
            rng,
            self.tie_breaking,
        )


class P2C(Strategy):
    """Обирає коротшу чергу серед двох випадкових працівників."""

    def on_arrival(
        self, task: Task, workers: Sequence[WorkerView], now: float, rng: Generator
    ) -> int | None:
        del task, now
        sampled = self.sample_available_workers(workers, 2, rng)
        if not sampled:
            return None
        values = [float(workers[index].task_count) for index in sampled]
        return _minimum_with_random_ties(
            sampled,
            values,
            rng,
            self.tie_breaking,
        )


class LLest(Strategy):
    """Обирає найменший прогнозований час завершення з повною інформацією."""

    def on_arrival(
        self, task: Task, workers: Sequence[WorkerView], now: float, rng: Generator
    ) -> int | None:
        candidates = self.available_workers(workers)
        if not candidates:
            return None
        values = [
            workers[index].expected_work(now) + task.estimated_cost / workers[index].speed
            for index in candidates
        ]
        return _minimum_with_random_ties(
            candidates,
            values,
            rng,
            self.tie_breaking,
        )


class PROP(Strategy):
    """PROP: вибір за оцінкою серед трьох працівників і HRRN зі stealing."""

    def __init__(
        self,
        *,
        sample_size: int = 3,
        bmax: float | None = None,
        queue_limit: int | None = None,
        overflow_policy: Literal["buffer", "reject"] = "reject",
        hrrn: bool = True,
        stealing: bool = True,
        steal_sample_size: int | None = None,
        victim_selection: Literal[
            "max_expected_work",
            "max_estimated_queue_work",
            "max_queue_length",
        ] = "max_expected_work",
        tie_breaking: Literal["random", "lowest_index"] = "random",
    ) -> None:
        super().__init__(
            queue_limit=queue_limit,
            overflow_policy=overflow_policy,
            tie_breaking=tie_breaking,
        )
        if sample_size < 1:
            raise ValueError("Розмір вибірки має бути додатним.")
        if bmax is not None and bmax < 0.0:
            raise ValueError("Bmax не може бути від'ємним.")
        if steal_sample_size is not None and steal_sample_size < 1:
            raise ValueError("Розмір вибірки для stealing має бути додатним.")
        if victim_selection not in (
            "max_expected_work",
            "max_estimated_queue_work",
            "max_queue_length",
        ):
            raise ValueError("Невідомий критерій завантаження жертви.")
        self.sample_size = sample_size
        self.bmax = bmax
        self.hrrn = hrrn
        self.stealing = stealing
        self.steal_sample_size = steal_sample_size
        self.victim_selection = victim_selection

    def on_arrival(
        self, task: Task, workers: Sequence[WorkerView], now: float, rng: Generator
    ) -> int | None:
        sampled = self.sample_available_workers(workers, self.sample_size, rng)
        if not sampled:
            return None

        baselines = [
            workers[index].expected_work(now)
            for index in sampled
        ]
        if self.bmax is not None and all(value > self.bmax for value in baselines):
            return None

        completion_estimates = [
            baseline + task.estimated_cost / workers[index].speed
            for index, baseline in zip(sampled, baselines, strict=True)
        ]
        return _minimum_with_random_ties(
            sampled,
            completion_estimates,
            rng,
            self.tie_breaking,
        )

    def on_worker_free(
        self,
        worker_id: int,
        workers: Sequence[WorkerView],
        now: float,
        rng: Generator,
    ) -> QueueSelection | None:
        thief = workers[worker_id]
        if thief.has_current_task:
            return None
        if thief.queue_length > 0:
            if not self.hrrn:
                return QueueSelection(worker_id)
            own_queue = thief.queued_tasks
            if not own_queue:
                raise RuntimeError("У знімку бракує метаданих локальної черги.")
            ratios = [
                (now - task.arrival_time + task.estimated_cost) / task.estimated_cost
                for task in reversed(own_queue)
            ]
            largest_ratio = max(ratios)
            best_indexes = [
                index
                for index, ratio in enumerate(ratios)
                if _is_close(ratio, largest_ratio)
            ]
            queue_indexes = [
                len(own_queue) - 1 - index for index in best_indexes
            ]
            queue_index = (
                min(queue_indexes)
                if self.tie_breaking == "lowest_index"
                else int(rng.choice(queue_indexes))
            )
            return QueueSelection(worker_id, queue_index)

        if not self.stealing:
            return None

        if self.steal_sample_size is None:
            sampled_victims = [
                index for index in range(len(workers)) if index != worker_id
            ]
        else:
            sample_count = min(self.steal_sample_size, len(workers) - 1)
            sampled_victims = []
            if sample_count > 0:
                sampled_positions = rng.choice(
                    len(workers) - 1,
                    sample_count,
                    replace=False,
                )
                for position in sampled_positions:
                    victim_id = int(position)
                    if victim_id >= worker_id:
                        victim_id += 1
                    sampled_victims.append(victim_id)
        self.polling_requests += len(sampled_victims)
        victims = [
            index
            for index in sampled_victims
            if workers[index].healthy and workers[index].queue_length > 0
        ]
        if not victims:
            return None

        if self.victim_selection == "max_queue_length":
            victim_loads = [
                float(workers[index].queue_length) for index in victims
            ]
        elif self.victim_selection == "max_estimated_queue_work":
            victim_loads = [
                workers[index].queued_estimated_cost / workers[index].speed
                for index in victims
            ]
        else:
            victim_loads = [
                workers[index].expected_work(now) for index in victims
            ]
        largest_load = max(victim_loads)
        busiest_workers = [
            index
            for index, load in zip(victims, victim_loads, strict=True)
            if _is_close(load, largest_load)
        ]
        victim_id = (
            min(busiest_workers)
            if self.tie_breaking == "lowest_index"
            else int(rng.choice(busiest_workers))
        )
        victim = workers[victim_id]
        oldest_task = victim.oldest_queued_task
        if oldest_task is None:
            return None
        thief_execution = oldest_task.estimated_cost / thief.speed

        if thief_execution < victim.expected_work(now):
            return QueueSelection(victim_id)
        return None


class PROPNoHRRN(PROP):
    """PROP з FIFO-замість HRRN обслуговуванням локальної черги."""

    def __init__(self, **kwargs: object) -> None:
        kwargs["hrrn"] = False
        super().__init__(**kwargs)


class PROPNoSteal(PROP):
    """PROP без передавання задач між працівниками."""

    def __init__(self, **kwargs: object) -> None:
        kwargs["stealing"] = False
        super().__init__(**kwargs)
