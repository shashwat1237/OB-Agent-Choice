"""Pure-Python statistical engine for OB-Agent-Choice (no scipy/duckdb/torch)."""

from __future__ import annotations

import math
import random
import statistics
from typing import Any


def bootstrap_ci(
    values: list[int | float],
    n_boot: int = 10000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Compute (mean, ci_low, ci_high) using deterministic percentile bootstrap."""
    if not values:
        return (0.0, 0.0, 0.0)
    n = len(values)
    mean_val = float(statistics.fmean(values))
    if n == 1:
        return (mean_val, mean_val, mean_val)
    if all(v == values[0] for v in values):
        return (mean_val, mean_val, mean_val)

    rng = random.Random(seed)
    boot_means: list[float] = []
    # Fast index sampling in pure Python
    for _ in range(n_boot):
        total = 0.0
        for _ in range(n):
            total += float(values[rng.randrange(n)])
        boot_means.append(total / n)
    boot_means.sort()
    low_idx = max(0, min(n_boot - 1, int(math.floor((alpha / 2.0) * (n_boot - 1)))))
    high_idx = max(0, min(n_boot - 1, int(math.ceil((1.0 - alpha / 2.0) * (n_boot - 1)))))
    return (
        round(mean_val, 6),
        round(boot_means[low_idx], 6),
        round(boot_means[high_idx], 6),
    )


def mcnemar_exact(a: list[bool], b: list[bool]) -> dict[str, Any]:
    """Paired McNemar test (exact two-sided binomial for n<25, continuity-corrected chi2 for n>=25)."""
    if len(a) != len(b):
        raise ValueError(f"Paired McNemar requires equal lengths, got {len(a)} vs {len(b)}")
    total_pairs = len(a)
    if total_pairs == 0:
        return {
            "n_pairs": 0,
            "b01": 0,
            "b10": 0,
            "p_value": 1.0,
            "significant_05": False,
            "significant_01": False,
            "delta": 0.0,
        }

    b01 = sum(1 for x, y in zip(a, b) if (not x) and y)
    b10 = sum(1 for x, y in zip(a, b) if x and (not y))
    n_disc = b01 + b10
    rate_a = sum(1 for x in a if x) / total_pairs
    rate_b = sum(1 for y in b if y) / total_pairs
    delta = round(rate_b - rate_a, 6)

    if n_disc == 0:
        p_val = 1.0
    elif n_disc < 25:
        k_min = min(b01, b10)
        tail = sum(math.comb(n_disc, k) for k in range(0, k_min + 1)) / (2**n_disc)
        p_val = min(1.0, 2.0 * tail)
    else:
        chi2 = ((abs(b01 - b10) - 1.0) ** 2) / float(n_disc)
        p_val = min(1.0, max(0.0, math.erfc(math.sqrt(chi2 / 2.0))))

    return {
        "n_pairs": total_pairs,
        "b01": b01,
        "b10": b10,
        "p_value": round(p_val, 6),
        "significant_05": p_val < 0.05,
        "significant_01": p_val < 0.01,
        "delta": delta,
    }


def compute_mcnemar_tiers(model_outcomes: dict[str, list[bool]]) -> dict[str, int]:
    """Cluster models into statistical tiers (Tier 1, Tier 2, ...) via paired McNemar (p < 0.05)."""
    if not model_outcomes:
        return {}
    ranked = sorted(
        model_outcomes.keys(),
        key=lambda m: (sum(1 for x in model_outcomes[m] if x) / max(len(model_outcomes[m]), 1)),
        reverse=True,
    )
    tiers: dict[str, int] = {}
    current_tier = 1
    leader = ranked[0]
    tiers[leader] = current_tier

    for candidate in ranked[1:]:
        a = model_outcomes[leader]
        b = model_outcomes[candidate]
        if len(a) == len(b) and len(a) > 0:
            res = mcnemar_exact(a, b)
            if res["p_value"] < 0.05:
                current_tier += 1
                leader = candidate
        else:
            # Fallback if sample counts differ
            rate_l = sum(a) / max(len(a), 1)
            rate_c = sum(b) / max(len(b), 1)
            if abs(rate_l - rate_c) >= 0.08:
                current_tier += 1
                leader = candidate
        tiers[candidate] = current_tier
    return tiers


def cohens_kappa(y1: list[str], y2: list[str]) -> float:
    """Compute Cohen's kappa inter-rater agreement in pure Python."""
    if len(y1) != len(y2):
        raise ValueError("y1 and y2 must have identical lengths")
    n = len(y1)
    if n == 0:
        return 0.0
    labels = sorted(set(y1) | set(y2))
    p_o = sum(1 for a, b in zip(y1, y2) if a == b) / float(n)
    p_e = sum((y1.count(lbl) / n) * (y2.count(lbl) / n) for lbl in labels)
    if p_o == 1.0:
        return 1.0
    if abs(1.0 - p_e) < 1e-12:
        return 0.0
    return round((p_o - p_e) / (1.0 - p_e), 4)


def compute_pareto_frontier(
    points: list[dict[str, Any]],
    x_key: str,
    y_key: str,
    minimize_x: bool = True,
    maximize_y: bool = True,
    id_key: str = "tool_id",
) -> list[str]:
    """Compute non-dominated 2D Pareto frontier IDs."""
    frontier: list[str] = []
    for p in points:
        px = float(p[x_key])
        py = float(p[y_key])
        dominated = False
        for q in points:
            if q[id_key] == p[id_key]:
                continue
            qx = float(q[x_key])
            qy = float(q[y_key])
            x_no_worse = (qx <= px) if minimize_x else (qx >= px)
            y_no_worse = (qy >= py) if maximize_y else (qy <= py)
            x_better = (qx < px) if minimize_x else (qx > px)
            y_better = (qy > py) if maximize_y else (qy < py)
            if x_no_worse and y_no_worse and (x_better or y_better):
                dominated = True
                break
        if not dominated:
            frontier.append(str(p[id_key]))
    return sorted(frontier)


def percentile(values: list[float], p: float) -> float:
    """Compute linear-interpolated percentile (0 <= p <= 100) in pure Python."""
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(s[int(k)])
    return float(s[f] + (s[c] - s[f]) * (k - f))
