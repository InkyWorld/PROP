"""Стратегії призначення та вибору задач для працівників."""

from taskdist.strategies.base import Strategy
from taskdist.strategies.policies import (
    LLest,
    P2C,
    PROP,
    PROPNoHRRN,
    PROPNoSteal,
    JSQ,
    Random,
    RoundRobin,
)

__all__ = [
    "JSQ",
    "LLest",
    "P2C",
    "PROP",
    "PROPNoHRRN",
    "PROPNoSteal",
    "Random",
    "RoundRobin",
    "Strategy",
]
