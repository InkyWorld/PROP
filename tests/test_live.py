"""Перевірка завершення короткого запуску asyncio."""

import asyncio

from taskdist.live import run_live
from taskdist.model import TaskSpec
from taskdist.strategies.policies import PROP


def test_live_mode_completes_the_arrival_sequence() -> None:
    workload = [
        TaskSpec(0, 0.0, 1, actual_cost=0.01, deadline=1.0),
        TaskSpec(1, 0.001, 1, actual_cost=0.01, deadline=1.0),
        TaskSpec(2, 0.002, 1, actual_cost=0.01, deadline=1.0),
    ]

    result = asyncio.run(
        run_live(
            workload,
            [1.0, 1.0],
            PROP(sample_size=2),
            {1: 0.01},
            seed=3,
            time_scale=0.001,
        )
    )

    assert len(result.tasks) == 3
    assert result.rejected_tasks == 0
    assert all(task.response_time > 0.0 for task in result.tasks)
