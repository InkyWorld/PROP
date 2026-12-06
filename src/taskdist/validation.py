"""Порівняння результатів симуляції з таблицями дисертації."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import pandas as pd


_REFERENCES: list[dict[str, Any]] = []


def _add_reference(
    table: str,
    cluster: str,
    rho: float,
    strategy: str,
    values: dict[str, float],
) -> None:
    for metric, value in values.items():
        _REFERENCES.append(
            {
                "reference_table": table,
                "cluster": cluster,
                "rho": rho,
                "strategy": strategy,
                "metric": metric,
                "reference": value,
            }
        )


_FULL_METRICS = (
    "mean_response_time",
    "p95_response_time",
    "p99_response_time",
    "mean_slowdown",
    "deadline_miss_share",
)

_HETERO_TABLES = {
    0.85: {
        "RR": (2809.8, 15629.6, 18602.0, 2414.3, 70.8),
        "RND": (2932.8, 16169.0, 19270.4, 2510.1, 71.7),
        "JSQ": (17.7, 77.1, 177.3, 11.7, 17.7),
        "P2C": (48.1, 181.3, 354.4, 38.0, 44.9),
        "LL-est": (14.3, 57.6, 104.8, 8.4, 15.0),
        "PROP": (14.9, 57.0, 126.1, 8.9, 15.0),
    },
    0.95: {
        "RR": (3486.0, 17434.4, 20704.8, 2996.6, 78.0),
        "RND": (3603.3, 17969.2, 21332.5, 3087.8, 78.3),
        "JSQ": (54.8, 204.8, 371.9, 43.9, 48.4),
        "P2C": (134.0, 417.1, 690.4, 111.9, 74.1),
        "LL-est": (50.1, 160.6, 226.4, 39.0, 49.9),
        "PROP": (30.8, 117.2, 233.2, 16.8, 35.2),
    },
}

for rho, strategy_values in _HETERO_TABLES.items():
    table = "2.2" if rho == 0.85 else "2.3"
    for strategy, values in strategy_values.items():
        metrics = dict(zip(_FULL_METRICS, values, strict=True))
        metrics["deadline_miss_share"] /= 100.0
        _add_reference(table, "hetero", rho, strategy, metrics)

_MEAN_BY_LOAD = {
    "JSQ": (6.4, 9.3, 17.7, 54.8),
    "P2C": (12.8, 22.9, 48.1, 134.0),
    "LL-est": (5.2, 7.1, 14.3, 50.1),
    "PROP": (6.1, 9.1, 14.9, 30.8),
}
_CLASS_1_P95 = {
    "JSQ": (3.7, 23.2, 63.9, 198.6),
    "P2C": (41.4, 87.0, 171.7, 409.8),
    "LL-est": (3.6, 10.1, 44.0, 152.0),
    "PROP": (9.9, 23.6, 38.9, 57.2),
}
for strategy, values in _MEAN_BY_LOAD.items():
    for rho, value in zip((0.5, 0.7, 0.85, 0.95), values, strict=True):
        _add_reference("2.4", "hetero", rho, strategy, {"mean_response_time": value})
for strategy, values in _CLASS_1_P95.items():
    for rho, value in zip((0.5, 0.7, 0.85, 0.95), values, strict=True):
        _add_reference(
            "2.5", "hetero", rho, strategy, {"class_1_p95_response_time": value}
        )

_ABLATIONS = {
    0.85: {
        "PROP": (14.9, 57.0, 126.1, 8.9, 15.0),
        "PROP_no_HRRN": (17.5, 66.6, 130.2, 12.2, 21.0),
        "PROP_no_steal": (16.0, 63.6, 130.6, 8.8, 16.0),
    },
    0.95: {
        "PROP": (30.8, 117.2, 233.2, 16.8, 35.2),
        "PROP_no_HRRN": (53.0, 172.5, 259.7, 42.5, 52.2),
        "PROP_no_steal": (32.8, 125.2, 240.2, 17.3, 37.0),
    },
}
for rho, strategy_values in _ABLATIONS.items():
    table = "2.6" if rho == 0.85 else "2.7"
    for strategy, values in strategy_values.items():
        metrics = dict(zip(_FULL_METRICS, values, strict=True))
        metrics["deadline_miss_share"] /= 100.0
        _add_reference(table, "hetero", rho, strategy, metrics)

_SENSITIVITY_D = {
    0.85: {
        1: (19.0, 22.0),
        2: (17.0, 19.0),
        3: (14.9, 15.0),
        5: (13.1, 12.0),
        8: (12.2, 11.0),
    },
    0.95: {
        1: (33.3, 38.0),
        2: (32.0, 36.0),
        3: (30.8, 35.2),
        5: (30.9, 37.0),
        8: (31.3, 38.0),
    },
}
for rho, settings in _SENSITIVITY_D.items():
    for sample_size, values in settings.items():
        _add_reference(
            "2.8",
            "hetero",
            rho,
            f"d={sample_size}",
            {
                "mean_response_time": values[0],
                "deadline_miss_share": values[1] / 100.0,
            },
        )

_SENSITIVITY_BETA = {
    0.85: {0.02: (14.8, 119.0), 0.1: (14.9, 126.1), 0.3: (14.9, 123.3), 0.7: (15.2, 123.4)},
    0.95: {0.02: (30.9, 234.1), 0.1: (30.8, 233.2), 0.3: (31.2, 243.5), 0.7: (32.2, 266.2)},
}
for rho, settings in _SENSITIVITY_BETA.items():
    for beta, values in settings.items():
        _add_reference(
            "2.9",
            "hetero",
            rho,
            f"beta={beta:g}",
            {"mean_response_time": values[0], "p99_response_time": values[1]},
        )

_HOMO_MEANS = {
    "RR": (47.6, 114.5, 301.2, 83.0),
    "RND": (53.2, 123.7, 317.9, 84.0),
    "JSQ": (9.0, 17.9, 57.6, 51.0),
    "P2C": (16.6, 30.2, 75.4, 63.0),
    "LL-est": (9.4, 17.7, 56.8, 52.0),
    "PROP": (10.5, 16.7, 33.2, 38.0),
}
for strategy, values in _HOMO_MEANS.items():
    for rho, value in zip((0.7, 0.85, 0.95), values[:3], strict=True):
        _add_reference(
            "2.10",
            "homo",
            rho,
            strategy,
            {"mean_response_time": value},
        )
    _add_reference(
        "2.10",
        "homo",
        0.95,
        strategy,
        {"deadline_miss_share": values[3] / 100.0},
    )

_UTILIZATION_STD = {
    "hetero": {
        0.95: {"PROP": 0.020, "JSQ": 0.021, "LL-est": 0.059, "P2C": 0.049},
        0.5: {"PROP": 0.161, "JSQ": 0.108},
    }
}
for cluster, loads in _UTILIZATION_STD.items():
    for rho, strategies in loads.items():
        for strategy, value in strategies.items():
            _add_reference(
                "utilization",
                cluster,
                rho,
                strategy,
                {"worker_utilization_std": value},
            )


def compare_to_references(
    summary: pd.DataFrame,
    sensitivity: pd.DataFrame,
    cluster: str,
    task_count: int,
) -> pd.DataFrame:
    """Додає verdict до кожного доступного рядка з таблиць дисертації."""
    references = [
        item for item in _REFERENCES if item["cluster"] == cluster
    ]
    comparisons: list[dict[str, Any]] = []

    for reference in references:
        if reference["reference_table"] in {"2.8", "2.9"}:
            if sensitivity.empty:
                continue
            if reference["reference_table"] == "2.8":
                parameter = "sample_size"
                parameter_value = int(reference["strategy"].split("=")[1])
                observed_rows = sensitivity[
                    (sensitivity["parameter"] == parameter)
                    & (sensitivity["sample_size"] == parameter_value)
                    & (sensitivity["rho"] == reference["rho"])
                    & (sensitivity["task_count"] == task_count)
                ]
            else:
                parameter = "beta"
                parameter_value = float(reference["strategy"].split("=")[1])
                observed_rows = sensitivity[
                    (sensitivity["parameter"] == parameter)
                    & (sensitivity["beta"] == parameter_value)
                    & (sensitivity["rho"] == reference["rho"])
                    & (sensitivity["task_count"] == task_count)
                ]
            observed = (
                float(observed_rows.iloc[0][reference["metric"]])
                if (
                    not observed_rows.empty
                    and reference["metric"] in observed_rows.columns
                )
                else float("nan")
            )
        else:
            observed_rows = summary[
                (summary["strategy"] == reference["strategy"])
                & (summary["rho"] == reference["rho"])
                & (summary["task_count"] == task_count)
            ]
            observed = (
                float(observed_rows.iloc[0][reference["metric"]])
                if (
                    not observed_rows.empty
                    and reference["metric"] in observed_rows.columns
                )
                else float("nan")
            )

        reference_value = float(reference["reference"])
        relative_error = (
            abs(observed - reference_value) / abs(reference_value)
            if pd.notna(observed) and reference_value != 0.0
            else float("nan")
        )
        tolerance = 0.15
        if reference["metric"] == "p99_response_time":
            tolerance = 0.20
        if reference["rho"] == 0.95 and task_count <= 30000:
            tolerance = 0.25
        comparisons.append(
            {
                "reference_table": reference["reference_table"],
                "cluster": cluster,
                "task_count": task_count,
                "rho": reference["rho"],
                "strategy": reference["strategy"],
                "metric": reference["metric"],
                "reference": reference_value,
                "observed": observed,
                "relative_error": relative_error,
                "tolerance": tolerance,
                "verdict": (
                    "reproduced"
                    if pd.notna(relative_error) and relative_error <= tolerance
                    else "not reproduced"
                ),
            }
        )

    result = pd.DataFrame(comparisons)
    if result.empty:
        return result

    rank_groups: dict[tuple[str, float, str], list[int]] = defaultdict(list)
    for index, row in result.iterrows():
        rank_groups[
            (row["reference_table"], row["rho"], row["metric"])
        ].append(index)

    for indexes in rank_groups.values():
        group = result.loc[indexes]
        if len(group) < 2 or group["observed"].isna().any():
            continue
        expected_ranks = group["reference"].rank(method="average")
        observed_ranks = group["observed"].rank(method="average")
        for index in indexes:
            if (
                result.at[index, "verdict"] == "not reproduced"
                and expected_ranks.loc[index] == observed_ranks.loc[index]
            ):
                result.at[index, "verdict"] = "qualitatively reproduced"

    return result.sort_values(
        ["reference_table", "rho", "metric", "strategy"]
    ).reset_index(drop=True)


def check_structural_results(
    summary: pd.DataFrame,
    sensitivity: pd.DataFrame,
    cluster: str,
) -> pd.DataFrame:
    """Перевіряє ключові якісні ефекти зі списку критеріїв дисертації."""
    checks: list[dict[str, Any]] = []

    def add_check(
        check_id: str,
        rho: float,
        observed: float,
        expected: str,
        reproduced: bool,
        direction_matches: bool,
    ) -> None:
        checks.append(
            {
                "check_id": check_id,
                "cluster": cluster,
                "rho": rho,
                "observed": observed,
                "expected": expected,
                "verdict": (
                    "reproduced"
                    if reproduced
                    else "qualitatively reproduced"
                    if direction_matches
                    else "not reproduced"
                ),
            }
        )

    if cluster == "hetero":
        if (
            0.85 in set(summary["rho"])
            and "little_law_relative_error" in summary.columns
        ):
            stable_rows = summary[
                (summary["rho"] == 0.85)
                & summary["strategy"].isin(("JSQ", "P2C", "LL-est", "PROP"))
            ]
            if not stable_rows.empty:
                max_error = float(
                    stable_rows["little_law_relative_error"].max()
                )
                add_check(
                    "little_law_at_0.85",
                    0.85,
                    max_error,
                    "середня відносна похибка для стійких стратегій < 0.1%",
                    max_error < 0.001,
                    max_error < 0.01,
                )

        for rho in sorted(summary["rho"].unique()):
            at_load = summary[summary["rho"] == rho].set_index("strategy")
            for strategy in ("RR", "RND"):
                if strategy not in at_load.index:
                    continue
                mean_response = float(
                    at_load.loc[strategy, "mean_response_time"]
                )
                add_check(
                    f"heterogeneous_{strategy}_unstable",
                    float(rho),
                    mean_response,
                    "середній час відповіді — тисячі",
                    mean_response >= 1000.0,
                    mean_response > 100.0,
                )

        if 0.95 in set(summary["rho"]):
            high_load = summary[summary["rho"] == 0.95].set_index("strategy")
            if {"PROP", "JSQ", "LL-est"}.issubset(high_load.index):
                prop_mean = float(high_load.loc["PROP", "mean_response_time"])
                jsq_mean = float(high_load.loc["JSQ", "mean_response_time"])
                ll_mean = float(high_load.loc["LL-est", "mean_response_time"])
                largest_ratio = max(prop_mean / jsq_mean, prop_mean / ll_mean)
                add_check(
                    "prop_advantage_at_095",
                    0.95,
                    largest_ratio,
                    "PROP має бути приблизно на 40% швидшим за JSQ і LL-est",
                    largest_ratio <= 0.62,
                    largest_ratio < 1.0,
                )

            if {"PROP", "PROP_no_HRRN", "PROP_no_steal"}.issubset(high_load.index):
                prop = float(high_load.loc["PROP", "mean_response_time"])
                no_hrrn_ratio = (
                    float(high_load.loc["PROP_no_HRRN", "mean_response_time"]) / prop
                )
                no_steal_ratio = (
                    float(high_load.loc["PROP_no_steal", "mean_response_time"]) / prop
                )
                add_check(
                    "hrrn_ablation_at_095",
                    0.95,
                    no_hrrn_ratio,
                    "без HRRN час відповіді приблизно у 1.7 раза більший",
                    no_hrrn_ratio >= 1.7,
                    no_hrrn_ratio > 1.0,
                )
                add_check(
                    "stealing_ablation_at_095",
                    0.95,
                    no_steal_ratio,
                    "без stealing час відповіді приблизно на 6% більший",
                    1.04 <= no_steal_ratio <= 1.10,
                    no_steal_ratio > 1.0,
                )

            if {"PROP", "JSQ"}.issubset(high_load.index):
                short_task_ratio = (
                    float(high_load.loc["JSQ", "class_1_p95_response_time"])
                    / float(high_load.loc["PROP", "class_1_p95_response_time"])
                )
                add_check(
                    "short_task_p95_at_095",
                    0.95,
                    short_task_ratio,
                    "p95 коротких задач у PROP приблизно у 3.5 раза нижчий за JSQ",
                    3.0 <= short_task_ratio <= 4.0,
                    short_task_ratio > 1.0,
                )

        for rho in (0.5, 0.7):
            if rho not in set(summary["rho"]):
                continue
            at_load = summary[summary["rho"] == rho].set_index("strategy")
            if not {"LL-est", "PROP", "JSQ"}.issubset(at_load.index):
                continue
            ll_mean = float(at_load.loc["LL-est", "mean_response_time"])
            prop_mean = float(at_load.loc["PROP", "mean_response_time"])
            jsq_mean = float(at_load.loc["JSQ", "mean_response_time"])
            prop_jsq_difference = abs(prop_mean - jsq_mean) / max(
                prop_mean, jsq_mean
            )
            add_check(
                f"low_load_order_at_{rho:g}",
                rho,
                prop_mean / ll_mean,
                "LL-est найкращий, PROP близький до JSQ",
                ll_mean < prop_mean and ll_mean < jsq_mean
                and prop_jsq_difference <= 0.20,
                ll_mean < prop_mean and ll_mean < jsq_mean,
            )

        if not sensitivity.empty and 0.85 in set(sensitivity["rho"]):
            d_values = sensitivity[
                (sensitivity["parameter"] == "sample_size")
                & (sensitivity["rho"] == 0.85)
            ].sort_values("sample_size")
            means = d_values["mean_response_time"].to_list()
            monotonic = all(left > right for left, right in zip(means, means[1:]))
            mostly_improves = means[-1] < means[0]
            add_check(
                "sample_size_effect_at_085",
                0.85,
                float(means[-1] / means[0]),
                "середній час монотонно спадає зі збільшенням d",
                monotonic,
                mostly_improves,
            )

        if not sensitivity.empty and 0.95 in set(sensitivity["rho"]):
            d_values = sensitivity[
                (sensitivity["parameter"] == "sample_size")
                & (sensitivity["rho"] == 0.95)
            ]
            best_d = int(
                d_values.loc[d_values["mean_response_time"].idxmin(), "sample_size"]
            )
            add_check(
                "sample_size_optimum_at_095",
                0.95,
                float(best_d),
                "мінімум має бути поблизу d=3",
                best_d == 3,
                best_d in (2, 3, 5),
            )

        if not sensitivity.empty:
            beta_values = sensitivity[
                (sensitivity["parameter"] == "beta")
                & (sensitivity["rho"].isin([0.85, 0.95]))
                & (sensitivity["beta"] <= 0.3)
            ]
            for rho, group in beta_values.groupby("rho"):
                mean_range = (
                    group["mean_response_time"].max()
                    - group["mean_response_time"].min()
                ) / group["mean_response_time"].mean()
                add_check(
                    f"beta_sensitivity_at_{rho:g}",
                    float(rho),
                    float(mean_range),
                    "зміна середнього при beta<=0.3 незначна",
                    mean_range <= 0.05,
                    mean_range <= 0.15,
                )

    elif cluster == "homo":
        for strategy in ("RR", "RND"):
            for rho in sorted(summary["rho"].unique()):
                at_load = summary[
                    (summary["rho"] == rho) & (summary["strategy"] == strategy)
                ]
                if at_load.empty:
                    continue
                mean_response = float(at_load.iloc[0]["mean_response_time"])
                add_check(
                    f"homogeneous_{strategy}_stable",
                    float(rho),
                    mean_response,
                    "середній час відповіді не досягає тисяч",
                    mean_response < 1000.0,
                    mean_response < 1000.0,
                )

    return pd.DataFrame(checks)
