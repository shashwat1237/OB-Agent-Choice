"""Tests for pure-Python statistical engine (bootstrap CI, McNemar, kappa, Pareto)."""

from __future__ import annotations

from judge.stats import (
    bootstrap_ci,
    cohens_kappa,
    compute_mcnemar_tiers,
    compute_pareto_frontier,
    mcnemar_exact,
    percentile,
)


def test_bootstrap_ci_deterministic():
    vals = [1] * 80 + [0] * 20
    mean, lo, hi = bootstrap_ci(vals, n_boot=5000, seed=42)
    assert abs(mean - 0.80) < 1e-6
    assert 0.70 <= lo < mean < hi <= 0.90
    # Deterministic across calls
    assert bootstrap_ci(vals, n_boot=5000, seed=42) == (mean, lo, hi)


def test_mcnemar_exact_small_and_large():
    # Small discordant sample (b01=1, b10=11 -> n_disc=12 < 25 -> exact binomial)
    a = [True] * 20 + [False] * 10
    b = [True] * 9 + [False] * 11 + [True] * 1 + [False] * 9
    res_small = mcnemar_exact(a, b)
    assert res_small["b01"] == 1
    assert res_small["b10"] == 11
    assert res_small["p_value"] < 0.01
    assert res_small["significant_01"] is True

    # Identical vectors -> p=1.0
    res_eq = mcnemar_exact(a, a)
    assert res_eq["p_value"] == 1.0
    assert res_eq["significant_05"] is False

    # Large discordant sample (b01=5, b10=25 -> n_disc=30 >= 25 -> chi2)
    a_big = [True] * 25 + [False] * 5
    b_big = [False] * 25 + [True] * 5
    res_big = mcnemar_exact(a_big, b_big)
    assert res_big["b01"] + res_big["b10"] == 30
    assert res_big["p_value"] < 0.001


def test_mcnemar_tiers_clustering():
    outcomes = {
        "m_best": [True] * 38 + [False] * 2,
        "m_tied": [True] * 36 + [False] * 4,
        "m_weak": [True] * 20 + [False] * 20,
    }
    tiers = compute_mcnemar_tiers(outcomes)
    assert tiers["m_best"] == 1
    assert tiers["m_tied"] == 1
    assert tiers["m_weak"] == 2


def test_cohens_kappa_and_pareto():
    y1 = ["a", "a", "b", "b", "c", "c"]
    y2 = ["a", "a", "b", "b", "c", "a"]
    k = cohens_kappa(y1, y2)
    assert 0.65 < k < 0.85
    assert cohens_kappa(y1, y1) == 1.0

    pts = [
        {"tool_id": "cheap_good", "cost": 1.0, "acc": 0.85},
        {"tool_id": "pricey_best", "cost": 5.0, "acc": 0.95},
        {"tool_id": "dominated", "cost": 3.0, "acc": 0.80},
    ]
    frontier = compute_pareto_frontier(pts, x_key="cost", y_key="acc")
    assert frontier == ["cheap_good", "pricey_best"]
    assert percentile([10.0, 20.0, 30.0, 40.0], 50.0) == 25.0
