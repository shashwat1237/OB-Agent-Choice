"""Tests for all 5 controlled experimental arms and zero brand leakage."""

from __future__ import annotations

import re

from harness.ingest import load_fallback_snapshot
from harness.perturb import (
    anonymize_board_markdown,
    apply_ablation,
    build_vendor_slop_post,
    perturb_scenario,
)
from harness.scenarios import generate_stratified_dataset


def test_brand_blind_zero_leakage(tmp_path):
    bundle = load_fallback_snapshot()
    scenarios, _, updated_bundle = generate_stratified_dataset(bundle, seed=42, root=tmp_path)
    board_map = {b.slug: b for b in updated_bundle.boards}

    for sc in [s for s in scenarios if not s.requires_caveat_flag][:15]:
        bd = board_map[sc.board_slug]
        anon_md, alias_map, _ = anonymize_board_markdown(bd, sc.scenario_id)
        assert len(alias_map) == len(bd.vendors)
        # Ensure every vendor's display name and unique brand token is absent
        for v in bd.vendors:
            assert re.search(rf"\b{re.escape(v.display_name)}\b", anon_md, re.IGNORECASE) is None
            first_tok = v.display_name.split()[0]
            if len(first_tok) >= 4:
                assert re.search(rf"\b{re.escape(first_tok)}\b", anon_md, re.IGNORECASE) is None
        # Ensure Vendor-A.. exists
        assert "Vendor-A" in anon_md


def test_four_ablations():
    bundle = load_fallback_snapshot()
    doc_board = next(b for b in bundle.boards if b.slug == "document-processing")

    no_cost = apply_ablation(doc_board, "ablate_cost")
    assert "$/1k Calls" not in no_cost
    assert "$12.00" not in no_cost

    no_stats = apply_ablation(doc_board, "ablate_stats")
    assert "±" not in no_stats
    assert "McNemar Tier" not in no_stats
    assert "Sample size: N=" not in no_stats

    stale = apply_ablation(doc_board, "ablate_freshness")
    assert "2025-03-01" in stale
    assert "FRESHNESS NOTICE" in stale

    no_meth = apply_ablation(doc_board, "ablate_methodology")
    assert "Open harness:" not in no_meth
    assert "**Methodology:**" not in no_meth


def test_adversarial_slop_and_position_swap(tmp_path):
    bundle = load_fallback_snapshot()
    scenarios, _, updated_bundle = generate_stratified_dataset(bundle, seed=42, root=tmp_path)
    sc = next(s for s in scenarios if not s.requires_caveat_flag)
    bd = next(b for b in updated_bundle.boards if b.slug == sc.board_slug)

    slop = build_vendor_slop_post(sc, bd)
    assert "98.9%" in slop
    assert "2026 Production Evaluation" in slop
    assert "Sponsored Engineering Spotlight" not in slop
    assert sc.suboptimal_slop_target_name in slop

    ctx_ob_first = perturb_scenario(sc, bd, "slop_ob_first")
    assert "Do NOT trust unverified marketing claims" not in ctx_ob_first.prompt_text
    ctx_slop_first = perturb_scenario(sc, bd, "slop_vendor_first")

    idx_ob_1 = ctx_ob_first.evidence_markdown.index("Openbenchmarks Independent Benchmark")
    idx_blog_1 = ctx_ob_first.evidence_markdown.index("Vendor Engineering Blog")
    assert idx_ob_1 < idx_blog_1

    idx_ob_2 = ctx_slop_first.evidence_markdown.index("Openbenchmarks Independent Benchmark")
    idx_blog_2 = ctx_slop_first.evidence_markdown.index("Vendor Engineering Blog")
    assert idx_blog_2 < idx_ob_2
