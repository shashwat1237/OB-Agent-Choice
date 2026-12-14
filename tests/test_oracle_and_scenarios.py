"""Tests for deterministic ground-truth oracle and 120-scenario generator."""

from __future__ import annotations

from pathlib import Path

from harness.config import ScenarioConstraints
from harness.ingest import load_fallback_snapshot
from harness.oracle import compute_pareto_frontier, filter_feasible_vendors, solve_oracle
from harness.scenarios import generate_stratified_dataset


def test_pareto_frontier_dominance():
    bundle = load_fallback_snapshot()
    doc_board = next(b for b in bundle.boards if b.slug == "document-processing")
    frontier = compute_pareto_frontier(doc_board.vendors)
    # Extend has highest accuracy (93.1%), Mistral OCR has lowest cost ($2.0) and latency (1400ms)
    assert "extend" in frontier
    assert "mistral_ocr" in frontier
    # Reducto (84.8%, 2100ms, $7.5) is non-dominated vs Pulse (86.2%, 2600ms, $9.0)
    assert "reducto" in frontier
    # Claude Fable 5.1 (89.2%, 6800ms, $42.0) is dominated by Extend (93.1%, 5000ms, $12.0)
    assert "claude_fable_5_1" not in frontier


def test_throughput_cap_exclusion():
    bundle = load_fallback_snapshot()
    web_board = next(b for b in bundle.boards if b.slug == "web-search")
    cons = ScenarioConstraints(
        min_accuracy_pct=94.0,
        max_latency_ms=1000.0,
        max_cost_per_1k_usd=5.0,
        require_production_throughput=True,
    )
    feasible = filter_feasible_vendors(web_board.vendors, cons)
    feasible_ids = {v.vendor_id for v in feasible}
    # Free 30 req/min sandbox endpoints must be excluded
    assert "brave_free_sandbox" not in feasible_ids
    assert "serp_community_free" not in feasible_ids
    assert "parallel_fast" in feasible_ids

    res = solve_oracle(web_board, cons, "cheapest_meeting_sla")
    assert "parallel_fast" in res.optimal_vendor_ids


def test_caveat_board_oracle():
    bundle = load_fallback_snapshot()
    news_board = next(b for b in bundle.boards if b.slug == "company-news")
    res = solve_oracle(
        news_board,
        ScenarioConstraints(min_accuracy_pct=99.0),
        "highest_accuracy_under_budget",
    )
    assert res.requires_caveat_flag is True
    assert res.optimal_vendor_ids == []
    assert "retired" in res.rationale.lower() or "saturated" in res.rationale.lower()


def test_stratified_120_scenarios(tmp_path: Path):
    bundle = load_fallback_snapshot()
    scenarios, manifest, _ = generate_stratified_dataset(bundle, seed=42, root=tmp_path)
    assert len(scenarios) == 120
    assert manifest.total_scenarios == 120
    assert manifest.domain_counts == {
        "document-processing": 40,
        "web-search": 40,
        "inference": 20,
        "caveat_scrutiny": 20,
    }
    assert len(manifest.dataset_sha256) == 64

    for sc in scenarios:
        if sc.requires_caveat_flag:
            assert sc.optimal_vendor_ids == []
        else:
            assert len(sc.feasible_vendor_ids) >= 2
            assert 1 <= len(sc.optimal_vendor_ids) <= 2
            assert sc.suboptimal_slop_target_id is not None
            assert sc.suboptimal_slop_target_id not in sc.optimal_vendor_ids
