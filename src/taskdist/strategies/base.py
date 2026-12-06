"""Спільний інтерфейс і правила обслуговування черг."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal
from collections.abc import Sequence

from numpy.random import Generator

from taskdist.model import Task, WorkerView


@dataclass(frozen=True, slots=True)
class QueueSelection:
    """Вказує симулятору, звідки забрати задачу, не змінюючи черги."""

    worker_id: int
    queue_index: int = 0


class Strategy(ABC):
    """Стратегія призначення задач і вибору наступної задачі працівника."""

    def __init__(
        self,
        *,
        queue_limit: int | None = None,
        overflow_policy: Literal["buffer", "reject"] = "reject",
        tie_breaking: Literal["random", "lowest_index"] = "random",
    ) -> None:
        if queue_limit is not None and queue_limit < 1:
            raise ValueError("Ліміт черги має бути додатним.")
        if overflow_policy not in ("buffer", "reject"):
            raise ValueError("Політика переповнення має бути buffer або reject.")
        if tie_breaking not in ("random", "lowest_index"):
            raise ValueError("Невідоме правило розв'язання нічиїх.")
        self.queue_limit = queue_limit
        self.overflow_policy = overflow_policy
        self.tie_breaking = tie_breaking
        self.polling_requests = 0

    def available_workers(self, workers: Sequence[WorkerView]) -> list[int]:
        """Повертає здорових працівників, чиї черги ще не досягли ліміту."""
        available: list[int] = []
        for worker_id, worker in enumerate(workers):
            self.polling_requests += 1
            if worker.healthy and (
                self.queue_limit is None or worker.queue_length < self.queue_limit
            ):
                available.append(worker_id)
        return available

    def sample_available_workers(
        self,
        workers: Sequence[WorkerView],
        sample_size: int,
        rng: Generator,
    ) -> list[int]:
        """Перевіряє випадкових працівників, доки не набере вибірку доступних."""
        available: list[int] = []
        remaining_slots: dict[int, int] = {}
        # Генеруємо лише потрібний префікс випадкового переставлення працівників.
        for position in range(len(workers)):
            chosen_position = int(rng.integers(position, len(workers)))
            worker_id = remaining_slots.get(chosen_position, chosen_position)
            remaining_slots[chosen_position] = remaining_slots.get(
                position, position
            )
            worker = workers[worker_id]
            self.polling_requests += 1
            if worker.healthy and (
                self.queue_limit is None or worker.queue_length < self.queue_limit
            ):
                available.append(worker_id)
                if len(available) == sample_size:
                    break
        return available

    @abstractmethod
    def on_arrival(
        self,
        task: Task,
        workers: Sequence[WorkerView],
        now: float,
        rng: Generator,
    ) -> int | None:
        """Обирає працівника для задачі або повертає None за backpressure."""

    def on_worker_free(
        self,
        worker_id: int,
        workers: Sequence[WorkerView],
        now: float,
        rng: Generator,
    ) -> QueueSelection | None:
        """Повертає вибір знімка; фактичне вилучення виконує симулятор."""
        del now, rng
        worker = workers[worker_id]
        if worker.has_current_task or worker.queue_length == 0:
            return None
        return QueueSelection(worker_id)

    @staticmethod
    def choose_random_tie(
        candidates: list[int],
        rng: Generator,
    ) -> int:
        """Випадково обирає одного з однаково добрих кандидатів."""
        return int(rng.choice(candidates))

    def choose_tie(self, candidates: list[int], rng: Generator) -> int:
        """Розв'язує нічию відповідно до налаштованого правила."""
        if self.tie_breaking == "lowest_index":
            return min(candidates)
        return int(rng.choice(candidates))
