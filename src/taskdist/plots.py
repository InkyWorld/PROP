"""Побудова графіків із результатів експериментів."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd


def plot_results(results: pd.DataFrame, output_dir: Path) -> None:
    """Зберігає графіки затримки, абляцій і чутливості методу PROP."""
    output_dir.mkdir(parents=True, exist_ok=True)

    metrics = [
        ("mean_response_time", "Середній час відповіді"),
        ("p95_response_time", "95-й перцентиль часу відповіді"),
        ("p99_response_time", "99-й перцентиль часу відповіді"),
    ]
    figure, axes = plt.subplots(1, 3, figsize=(16, 5), constrained_layout=True)
    for axis, (column, title) in zip(axes, metrics, strict=True):
        for strategy, group in results.groupby("strategy"):
            group = group.sort_values("rho")
            axis.plot(group["rho"], group[column], marker="o", label=strategy)
        axis.set_title(title)
        axis.set_xlabel("Навантаження rho")
        axis.set_ylabel("Час")
        axis.grid(True, alpha=0.3)
    axes[-1].legend(fontsize="small")
    figure.savefig(output_dir / "latency_vs_rho.png", dpi=160)
    plt.close(figure)

    ablation = results[results["strategy"].isin(["PROP", "PROP_no_HRRN", "PROP_no_steal"])]
    figure, axes = plt.subplots(1, 3, figsize=(16, 5), constrained_layout=True)
    for axis, (column, title) in zip(axes, metrics, strict=True):
        for strategy, group in ablation.groupby("strategy"):
            group = group.sort_values("rho")
            axis.plot(group["rho"], group[column], marker="o", label=strategy)
        axis.set_title(title)
        axis.set_xlabel("Навантаження rho")
        axis.set_ylabel("Час")
        axis.grid(True, alpha=0.3)
    axes[-1].legend(fontsize="small")
    figure.savefig(output_dir / "prop_ablation.png", dpi=160)
    plt.close(figure)


def plot_sensitivity(sensitivity: pd.DataFrame, output_dir: Path) -> None:
    """Малює залежність часу відповіді від d та beta."""
    if sensitivity.empty:
        return
    output_dir.mkdir(parents=True, exist_ok=True)

    for parameter, filename, x_label in (
        ("sample_size", "sensitivity_d.png", "Кількість кандидатів d"),
        ("beta", "sensitivity_beta.png", "Коефіцієнт згладжування beta"),
    ):
        subset = sensitivity[sensitivity[parameter].notna()]
        if subset.empty:
            continue
        figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
        for column, label in (
            ("mean_response_time", "Середній час відповіді"),
            ("p95_response_time", "95-й перцентиль"),
        ):
            axis.plot(subset[parameter], subset[column], marker="o", label=label)
        axis.set_xlabel(x_label)
        axis.set_ylabel("Час")
        axis.grid(True, alpha=0.3)
        axis.legend()
        figure.savefig(output_dir / filename, dpi=160)
        plt.close(figure)


def plot_backpressure_tradeoff(results: pd.DataFrame, output_dir: Path) -> None:
    """Показує компроміс між часткою відмов і часом відповіді."""
    if results.empty:
        return
    figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
    for rho, group in results.groupby("rho"):
        group = group.sort_values("rejection_rate")
        axis.plot(
            group["rejection_rate"],
            group["mean_response_time"],
            marker="o",
            label=f"rho={rho:g}",
        )
    axis.set_xlabel("Частка відхилених задач")
    axis.set_ylabel("Середній час відповіді")
    axis.grid(True, alpha=0.3)
    axis.legend()
    figure.savefig(output_dir / "backpressure_tradeoff.png", dpi=160)
    plt.close(figure)
