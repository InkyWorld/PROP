"""Збереження raw-результатів, зведення, таблиці та графіки."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

from taskdist.experiment_jobs import (
    BETA_VALUES,
    D_VALUES,
    HOMO_STRATEGIES,
    SENSITIVITY_RHOS,
    SimulationJob,
)
from taskdist.metrics import summarize_runs
from taskdist.plots import plot_results, plot_sensitivity
from taskdist.validation import check_structural_results, compare_to_references


def raw_path(output_dir: Path, job: SimulationJob) -> Path:
    return output_dir / "raw" / job.file_name


def read_resumable_job(
    path: Path,
    job: SimulationJob,
) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as result_file:
        contents = json.load(result_file)
    if (
        contents.get("job_key") == job.job_key
        and contents.get("signature") == job.signature
    ):
        return contents
    return None


def write_job_result(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as result_file:
        json.dump(row, result_file, sort_keys=True, separators=(",", ":"), allow_nan=True)
        result_file.write("\n")
        result_file.flush()
        os.fsync(result_file.fileno())
    os.replace(temporary_path, path)


def record_progress(output_dir: Path, message: str) -> None:
    print(message, flush=True)
    progress_path = output_dir / "progress.log"
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    with progress_path.open("a", encoding="utf-8", newline="\n") as progress_file:
        progress_file.write(message + "\n")
        progress_file.flush()


def format_duration(seconds: float) -> str:
    minutes, remaining_seconds = divmod(max(0, int(seconds)), 60)
    return f"{minutes:02d}:{remaining_seconds:02d}"


def _load_raw_rows(output_dir: Path) -> list[dict[str, Any]]:
    raw_dir = output_dir / "raw"
    if not raw_dir.exists():
        raise FileNotFoundError(f"Каталог raw-результатів не знайдено: {raw_dir}")
    rows = []
    for path in sorted(raw_dir.glob("*.json")):
        with path.open("r", encoding="utf-8") as result_file:
            rows.append(json.load(result_file))
    if not rows:
        raise ValueError(f"У каталозі немає raw-результатів: {raw_dir}")
    return rows


def _write_wide_table(
    output_dir: Path,
    filename: str,
    summary: pd.DataFrame,
    *,
    rho_values: tuple[float, ...],
    strategies: tuple[str, ...],
    metric: str,
    include_uncertainty: bool = False,
) -> None:
    rows: list[dict[str, Any]] = []
    for strategy in strategies:
        row: dict[str, Any] = {"strategy": strategy}
        for rho in rho_values:
            selected = summary[
                (summary["strategy"] == strategy)
                & (summary["rho"] == rho)
            ]
            if selected.empty:
                row[f"rho_{rho:g}"] = float("nan")
                continue
            values = selected.iloc[0]
            row[f"rho_{rho:g}"] = values[metric]
            if include_uncertainty:
                row[f"rho_{rho:g}_std"] = values[f"{metric}_std"]
                row[f"rho_{rho:g}_ci95_low"] = values[f"{metric}_ci95_low"]
                row[f"rho_{rho:g}_ci95_high"] = values[f"{metric}_ci95_high"]
        rows.append(row)
    pd.DataFrame(rows).to_csv(output_dir / filename, index=False)


def _write_thesis_tables(
    output_dir: Path,
    hetero_summary: pd.DataFrame,
    homo_summary: pd.DataFrame,
    sensitivity: pd.DataFrame,
) -> None:
    tables_dir = output_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    full_metrics = (
        "mean_response_time",
        "p95_response_time",
        "p99_response_time",
        "mean_slowdown",
        "deadline_miss_share",
    )
    for rho, table_number in ((0.85, "2.2"), (0.95, "2.3")):
        subset = hetero_summary[
            (hetero_summary["rho"] == rho)
            & hetero_summary["strategy"].isin(
                ["RR", "RND", "JSQ", "P2C", "LL-est", "PROP"]
            )
        ]
        columns = ["strategy"]
        for metric in full_metrics:
            columns.extend(
                [
                    metric,
                    f"{metric}_std",
                    f"{metric}_ci95_low",
                    f"{metric}_ci95_high",
                ]
            )
        subset[columns].sort_values("strategy").to_csv(
            tables_dir / f"table_{table_number}.csv",
            index=False,
        )

    _write_wide_table(
        tables_dir,
        "table_2.4.csv",
        hetero_summary,
        rho_values=(0.5, 0.7, 0.85, 0.95),
        strategies=("JSQ", "P2C", "LL-est", "PROP"),
        metric="mean_response_time",
        include_uncertainty=True,
    )
    _write_wide_table(
        tables_dir,
        "table_2.5.csv",
        hetero_summary,
        rho_values=(0.5, 0.7, 0.85, 0.95),
        strategies=("JSQ", "P2C", "LL-est", "PROP"),
        metric="class_1_p95_response_time",
        include_uncertainty=True,
    )
    for rho, table_number in ((0.85, "2.6"), (0.95, "2.7")):
        subset = hetero_summary[
            (hetero_summary["rho"] == rho)
            & hetero_summary["strategy"].isin(
                ["PROP", "PROP_no_HRRN", "PROP_no_steal"]
            )
        ]
        columns = ["strategy"]
        for metric in full_metrics:
            columns.extend(
                [
                    metric,
                    f"{metric}_std",
                    f"{metric}_ci95_low",
                    f"{metric}_ci95_high",
                ]
            )
        subset[columns].sort_values("strategy").to_csv(
            tables_dir / f"table_{table_number}.csv",
            index=False,
        )

    if not sensitivity.empty:
        for parameter, values, table_number, metrics in (
            (
                "sample_size",
                D_VALUES,
                "2.8",
                ("mean_response_time", "deadline_miss_share"),
            ),
            (
                "beta",
                BETA_VALUES,
                "2.9",
                ("mean_response_time", "p99_response_time"),
            ),
        ):
            subset = sensitivity[sensitivity["parameter"] == parameter]
            rows: list[dict[str, Any]] = []
            for value in values:
                row: dict[str, Any] = {parameter: value}
                selector_column = parameter
                for rho in SENSITIVITY_RHOS:
                    for metric in metrics:
                        selected = subset[
                            (subset[selector_column] == value)
                            & (subset["rho"] == rho)
                        ]
                        label = f"{metric}_rho_{rho:g}"
                        if selected.empty:
                            row[label] = float("nan")
                            continue
                        result = selected.iloc[0]
                        row[label] = result[metric]
                        row[f"{label}_std"] = result[f"{metric}_std"]
                        row[f"{label}_ci95_low"] = result[f"{metric}_ci95_low"]
                        row[f"{label}_ci95_high"] = result[f"{metric}_ci95_high"]
                rows.append(row)
            pd.DataFrame(rows).to_csv(
                tables_dir / f"table_{table_number}.csv",
                index=False,
            )

    _write_wide_table(
        tables_dir,
        "table_2.10_mean.csv",
        homo_summary,
        rho_values=(0.7, 0.85, 0.95),
        strategies=HOMO_STRATEGIES,
        metric="mean_response_time",
        include_uncertainty=True,
    )
    _write_wide_table(
        tables_dir,
        "table_2.10_deadline_miss.csv",
        homo_summary[homo_summary["rho"] == 0.95],
        rho_values=(0.95,),
        strategies=HOMO_STRATEGIES,
        metric="deadline_miss_share",
        include_uncertainty=True,
    )


def _write_markdown_tables(tables_dir: Path) -> None:
    """Створює читабельні Markdown-копії CSV-таблиць без сторонніх пакетів."""
    for csv_path in sorted(tables_dir.glob("table_*.csv")):
        frame = pd.read_csv(csv_path)
        headers = [str(column) for column in frame.columns]
        rows = [
            [
                "" if pd.isna(value) else str(value).replace("|", "\\|")
                for value in row
            ]
            for row in frame.itertuples(index=False, name=None)
        ]
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        lines.extend("| " + " | ".join(row) + " |" for row in rows)
        csv_path.with_suffix(".md").write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8",
        )


def aggregate_results(output_dir: Path) -> dict[str, pd.DataFrame]:
    """Будує CSV-таблиці, verdict-и та графіки виключно з raw JSON-файлів."""
    rows = _load_raw_rows(output_dir)
    raw = pd.DataFrame(rows)
    raw.to_csv(output_dir / "runs.csv", index=False)
    main_rows = raw[raw["job_kind"] == "main"].to_dict(orient="records")
    if not main_rows:
        raise ValueError("Raw-файли не містять запусків основної серії.")
    summaries = []
    for cluster, group in raw[raw["job_kind"] == "main"].groupby("cluster"):
        summaries.append(
            summarize_runs(
                group.to_dict(orient="records"),
                group_columns=["cluster", "strategy", "rho", "task_count"],
            )
        )
    main_summary = pd.concat(summaries, ignore_index=True)
    main_summary.to_csv(output_dir / "summary.csv", index=False)
    hetero_summary = main_summary[main_summary["cluster"] == "hetero"].copy()
    homo_summary = main_summary[main_summary["cluster"] == "homo"].copy()

    sensitivity_rows = raw[raw["job_kind"].isin(["sample_size", "beta"])]
    if sensitivity_rows.empty:
        sensitivity_summary = pd.DataFrame()
    else:
        sensitivity_summary = summarize_runs(
            sensitivity_rows.to_dict(orient="records"),
            group_columns=[
                "cluster",
                "job_kind",
                "rho",
                "task_count",
                "sample_size",
                "beta",
            ],
        )
        sensitivity_summary = sensitivity_summary.rename(
            columns={"job_kind": "parameter_kind"}
        )
        sensitivity_summary["parameter"] = sensitivity_summary[
            "parameter_kind"
        ].map({"sample_size": "sample_size", "beta": "beta"})
        sensitivity_summary.to_csv(output_dir / "sensitivity.csv", index=False)

    _write_thesis_tables(
        output_dir,
        hetero_summary,
        homo_summary,
        sensitivity_summary,
    )
    _write_markdown_tables(output_dir / "tables")

    validations = []
    for cluster, summary in (
        ("hetero", hetero_summary),
        ("homo", homo_summary),
    ):
        cluster_sensitivity = (
            sensitivity_summary[sensitivity_summary["cluster"] == cluster]
            if not sensitivity_summary.empty
            else pd.DataFrame()
        )
        validations.append(
            compare_to_references(
                summary,
                cluster_sensitivity,
                cluster,
                int(raw["task_count"].max()),
            )
        )
    validation = pd.concat(validations, ignore_index=True)
    validation.to_csv(output_dir / "validation.csv", index=False)

    structural_rows = []
    for cluster, summary in (
        ("hetero", hetero_summary),
        ("homo", homo_summary),
    ):
        cluster_sensitivity = (
            sensitivity_summary[
                (sensitivity_summary["cluster"] == cluster)
                & (sensitivity_summary["parameter_kind"] == "sample_size")
            ].copy()
            if not sensitivity_summary.empty
            else pd.DataFrame()
        )
        if not cluster_sensitivity.empty:
            cluster_sensitivity["parameter"] = "sample_size"
        structural_rows.append(
            check_structural_results(summary, cluster_sensitivity, cluster)
        )
    structural = pd.concat(structural_rows, ignore_index=True)
    structural.to_csv(output_dir / "structural_checks.csv", index=False)

    plots_dir = output_dir / "plots"
    if not hetero_summary.empty:
        plot_results(hetero_summary, plots_dir / "hetero")
    if not homo_summary.empty:
        plot_results(homo_summary, plots_dir / "homo")
    if not sensitivity_summary.empty:
        plot_sensitivity(sensitivity_summary, plots_dir / "hetero")
    return {
        "runs": raw,
        "summary": main_summary,
        "sensitivity": sensitivity_summary,
        "validation": validation,
        "structural_checks": structural,
    }
