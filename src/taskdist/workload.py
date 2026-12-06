"""Генерація відтворюваного потоку задач і їхніх справжніх вартостей."""

from __future__ import annotations

from dataclasses import dataclass
from math import log
from typing import Sequence

import numpy as np
from numpy.random import Generator

from taskdist.model import TaskSpec


@dataclass(frozen=True, slots=True)
class ClassDistribution:
    """Параметри одного класу для логнормальної моделі вартості."""

    class_id: int
    share: float
    mean_cost: float
    log_sigma: float
    deadline_coefficient: float

    def __post_init__(self) -> None:
        if self.class_id < 1:
            raise ValueError("Номер класу має бути додатним.")
        if self.share <= 0.0 or self.mean_cost <= 0.0:
            raise ValueError("Частка класу й середня вартість мають бути додатними.")
        if self.log_sigma < 0.0:
            raise ValueError("Параметр sigma не може бути від'ємним.")
        if self.deadline_coefficient <= 0.0:
            raise ValueError("Коефіцієнт дедлайну має бути додатним.")

    @property
    def lognormal_parameters(self) -> tuple[float, float]:
        """Параметри mu та sigma для заданого середнього класу."""
        mu = log(self.mean_cost) - self.log_sigma**2 / 2.0
        return mu, self.log_sigma


def generate_workload(
    task_count: int,
    arrival_rate: float,
    classes: Sequence[ClassDistribution],
    seed: int,
    *,
    mean_cost_drift: float = 0.0,
) -> list[TaskSpec]:
    """Генерує пуассонівські прибуття та приховані вартості задач.

    mean_cost_drift — лінійна відносна зміна середньої вартості за одиницю часу.
    """
    if task_count < 0:
        raise ValueError("Кількість задач не може бути від'ємною.")
    if arrival_rate <= 0.0:
        raise ValueError("Інтенсивність прибуття має бути додатною.")
    if not classes:
        raise ValueError("Потрібно задати хоча б один клас.")
    if len({item.class_id for item in classes}) != len(classes):
        raise ValueError("Ідентифікатори класів мають бути унікальними.")

    shares = np.asarray([item.share for item in classes], dtype=float)
    if not np.isclose(shares.sum(), 1.0):
        raise ValueError("Частки класів мають у сумі дорівнювати 1.")

    rng = np.random.default_rng(seed)
    inter_arrivals = rng.exponential(1.0 / arrival_rate, size=task_count)
    arrival_times = np.cumsum(inter_arrivals)
    class_indexes = rng.choice(len(classes), size=task_count, p=shares)

    tasks: list[TaskSpec] = []
    for task_id, (arrival_time, class_index) in enumerate(
        zip(arrival_times, class_indexes, strict=True)
    ):
        distribution = classes[int(class_index)]
        drift_factor = 1.0 + mean_cost_drift * float(arrival_time)
        if drift_factor <= 0.0:
            raise ValueError("Дрейф зробив середню вартість недодатною.")
        current_mean = distribution.mean_cost * drift_factor
        sigma = distribution.log_sigma
        mu = log(current_mean) - sigma**2 / 2.0
        actual_cost = float(rng.lognormal(mu, sigma))
        deadline = current_mean * distribution.deadline_coefficient
        tasks.append(
            TaskSpec(
                task_id=task_id,
                arrival_time=float(arrival_time),
                class_id=distribution.class_id,
                actual_cost=actual_cost,
                deadline=deadline,
            )
        )
    return tasks
