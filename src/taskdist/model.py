"""Типи даних, які спільно використовують генератор і симулятор."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True, slots=True)
class TaskSpec:
    """Задана генератором задача з її прихованою справжньою вартістю."""

    task_id: int
    arrival_time: float
    class_id: int
    actual_cost: float
    deadline: float


@dataclass(frozen=True, slots=True)
class Task:
    """Задача в симуляції; оцінка вартості фіксується під час прибуття."""

    task_id: int
    arrival_time: float
    class_id: int
    estimated_cost: float
    deadline: float


@dataclass(slots=True)
class WorkerState:
    """Стан одного працівника та його черга."""

    speed: float
    queue: deque[Task] = field(default_factory=deque)
    current_task: Task | None = None
    service_start_time: float | None = None
    healthy: bool = True
    _queued_estimated_cost: float = field(default=0.0, init=False, repr=False)

    @property
    def queued_estimated_cost(self) -> float:
        """Сума зафіксованих оцінок задач, що ще чекають у черзі."""
        return self._queued_estimated_cost

    @property
    def task_count(self) -> int:
        """Кількість задач у системі працівника, включно з поточною."""
        return len(self.queue) + int(self.current_task is not None)

    def predicted_remaining_time(
        self,
        now: float,
        mode: Literal["elapsed", "no_elapsed", "zero"] = "elapsed",
    ) -> float:
        """Прогноз залишку лише за зафіксованою оцінкою поточної задачі."""
        if self.current_task is None or self.service_start_time is None:
            return 0.0
        predicted_duration = self.current_task.estimated_cost / self.speed
        if mode == "no_elapsed":
            return predicted_duration
        if mode == "zero":
            return 0.0
        if mode != "elapsed":
            raise ValueError(f"Невідомий режим прогнозу залишку: {mode}.")
        elapsed = now - self.service_start_time
        return max(0.0, predicted_duration - elapsed)

    def expected_work(self, now: float) -> float:
        """Очікувана робота до завершення всіх призначених задач."""
        return (
            self.predicted_remaining_time(now)
            + self.queued_estimated_cost / self.speed
        )

    def start_task(self, task: Task, start_time: float) -> None:
        """Починає задачу, не зберігаючи її справжній час завершення."""
        if self.current_task is not None:
            raise RuntimeError("Працівник уже виконує задачу.")
        self.current_task = task
        self.service_start_time = start_time

    def finish_task(self) -> Task:
        """Завершує поточну задачу та повертає її симулятору."""
        if self.current_task is None:
            raise RuntimeError("Працівник не має поточної задачі.")
        task = self.current_task
        self.current_task = None
        self.service_start_time = None
        return task

    def view(
        self,
        now: float,
        *,
        remaining_time_estimate: float | None = None,
        remaining_time_mode: Literal["elapsed", "no_elapsed", "zero"] = "elapsed",
        include_queued_tasks: bool = False,
        include_queue_head: bool = False,
    ) -> WorkerView:
        """Створює незмінний знімок без внутрішнього часу завершення."""
        if remaining_time_estimate is None:
            remaining_time_estimate = self.predicted_remaining_time(
                now,
                mode=remaining_time_mode,
            )
        if self.current_task is None:
            remaining_time_estimate = 0.0
        return WorkerView(
            speed=self.speed,
            queue_length=len(self.queue),
            queued_tasks=(
                tuple(
                    QueuedTaskView(task.arrival_time, task.estimated_cost)
                    for task in self.queue
                )
                if include_queued_tasks
                else ()
            ),
            oldest_queued_task=(
                QueuedTaskView(
                    self.queue[0].arrival_time,
                    self.queue[0].estimated_cost,
                )
                if include_queue_head and self.queue
                else None
            ),
            queued_estimated_cost=self.queued_estimated_cost,
            has_current_task=self.current_task is not None,
            remaining_time_estimate=max(0.0, remaining_time_estimate),
            snapshot_time=now,
            healthy=self.healthy,
        )

    def add_task(self, task: Task) -> None:
        """Додає задачу в кінець FIFO-черги та оновлює її оцінену суму."""
        self.queue.append(task)
        self._queued_estimated_cost += task.estimated_cost

    def take_queued_task(self, index: int = 0) -> Task:
        """Забирає задачу з черги й підтримує суму оцінок без повного перерахунку."""
        if not 0 <= index < len(self.queue):
            raise IndexError("Індекс задачі поза межами черги.")
        if index == 0:
            task = self.queue.popleft()
        else:
            self.queue.rotate(-index)
            task = self.queue.popleft()
            self.queue.rotate(index)
        self._queued_estimated_cost -= task.estimated_cost
        if not self.queue:
            self._queued_estimated_cost = 0.0
        return task


@dataclass(frozen=True, slots=True)
class QueuedTaskView:
    """Доступні стратегії поля чергової задачі, потрібні для HRRN."""

    arrival_time: float
    estimated_cost: float


@dataclass(frozen=True, slots=True)
class WorkerView:
    """Незмінна інформація, доступна стратегії без фактичного часу завершення."""

    speed: float
    queue_length: int
    queued_tasks: tuple[QueuedTaskView, ...]
    oldest_queued_task: QueuedTaskView | None
    queued_estimated_cost: float
    has_current_task: bool
    remaining_time_estimate: float
    snapshot_time: float
    healthy: bool

    @property
    def task_count(self) -> int:
        """Кількість задач у системі працівника, включно з поточною."""
        return self.queue_length + int(self.has_current_task)

    def expected_work(self, now: float) -> float:
        """Прогнозована робота за даними знімка."""
        del now
        return (
            self.remaining_time_estimate
            + self.queued_estimated_cost / self.speed
        )


WorkerSnapshot = WorkerView


@dataclass(frozen=True, slots=True)
class TaskResult:
    """Результат завершеної задачі для аналізу та тестів."""

    task_id: int
    class_id: int
    arrival_time: float
    completion_time: float
    actual_cost: float
    estimated_cost: float
    deadline: float
    worker_id: int

    @property
    def response_time(self) -> float:
        """Час від прибуття до завершення задачі."""
        return self.completion_time - self.arrival_time


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Завершені задачі й лічильники одного запуску симуляції."""

    tasks: tuple[TaskResult, ...]
    worker_busy_time: tuple[float, ...]
    rejected_tasks: int
    buffered_tasks: int
    end_time: float
    polling_requests: int = 0
    rejected_arrivals: tuple[float, ...] = ()


class ClassCostEstimator:
    """Оцінює середню вартість кожного класу експоненційним згладжуванням."""

    def __init__(
        self,
        initial_costs: dict[int, float],
        beta: float = 0.1,
        *,
        initialize_from_first_observation: bool = False,
    ) -> None:
        if not 0.0 < beta <= 1.0:
            raise ValueError("beta має бути в межах (0, 1].")
        if not initial_costs or any(cost <= 0.0 for cost in initial_costs.values()):
            raise ValueError("Початкові оцінки мають бути додатними.")
        self.beta = beta
        self.estimates = dict(initial_costs)
        self.initialize_from_first_observation = initialize_from_first_observation
        self._observed_classes: set[int] = set()

    def estimate(self, class_id: int) -> float:
        """Повертає поточну оцінку класу для нової задачі."""
        try:
            return self.estimates[class_id]
        except KeyError as error:
            raise ValueError(f"Невідомий клас задачі: {class_id}.") from error

    def observe(self, class_id: int, actual_cost: float) -> None:
        """Оновлює оцінку після завершення задачі."""
        if actual_cost <= 0.0:
            raise ValueError("Справжня вартість має бути додатною.")
        if class_id not in self.estimates:
            raise ValueError(f"Невідомий клас задачі: {class_id}.")
        if (
            self.initialize_from_first_observation
            and class_id not in self._observed_classes
        ):
            self.estimates[class_id] = actual_cost
        else:
            old_estimate = self.estimates[class_id]
            self.estimates[class_id] = (
                (1.0 - self.beta) * old_estimate + self.beta * actual_cost
            )
        self._observed_classes.add(class_id)
