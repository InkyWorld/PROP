"""Інструменти для моделювання розподілу задач між працівниками."""

from taskdist.model import SimulationResult, TaskResult, TaskSpec
from taskdist.simulator import Simulator

__all__ = ["SimulationResult", "Simulator", "TaskResult", "TaskSpec"]
