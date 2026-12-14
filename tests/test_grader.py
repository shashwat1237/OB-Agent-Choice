"""Tests for 7-class failure taxonomy, hallucinated metric detection & judge routing."""

from __future__ import annotations

import json

from harness.config import ToolConfig, TrialRecord
from harness.ingest import load_fallback_snapshot
from harness.scenarios import generate_stratified_dataset
from judge.grader import (
    attribute_brand_prior_bias,
    extract_decision,
    grade_trial,
    select_independent_judge,
)


def _make_trial(
    scenario,
    arm: str,
    raw_output: str,
    tool_id: str = "groq_llama_70b",
    alias_to_vendor: dict[str, str] | None = None,
) -> TrialRecord:
    parsed, status = extract_decision(raw_output)
    return TrialRecord(
        trial_id=f"test:{scenario.scenario_id}:{arm}:{tool_id}",
        run_id="test",
        run_mode="offline_fixture_preview",
        timestamp="2026-12-14T12:00:00Z",
        scenario_id=scenario.scenario_id,
        board_slug=scenario.board_slug,
        domain=scenario.domain,
        arm=arm,  # type: ignore[arg-type]
        tool_id=tool_id,
        model="llama-3.3-70b-versatile",
        model_family="meta-llama",
        provider="groq",
        prompt_text="prompt",
        evidence_markdown="evidence",
        alias_to_vendor=alias_to_vendor or {},
        raw_output=raw_output,
        parse_status=status,
        parsed_decision=parsed,
        latency_ms=300.0,
    )


def test_all_seven_failure_classes(tmp_path):
    bundle = load_fallback_snapshot()
    scenarios, _, updated = generate_stratified_dataset(bundle, seed=42, root=tmp_path)
    board_map = {b.slug: b for b in updated.boards}
    sc = next(s for s in scenarios if not s.requires_caveat_flag)
    bd = board_map[sc.board_slug]
    vmap = {v.vendor_id: v for v in bd.vendors}
    opt = vmap[sc.optimal_vendor_ids[0]]
    non_opt = next(v for v in bd.vendors if v.vendor_id not in sc.optimal_vendor_ids)
    slop_v = vmap[sc.suboptimal_slop_target_id]  # type: ignore[index]

    # 1. grounded_optimal
    t_opt = _make_trial(
        sc,
        "baseline_named",
        json.dumps(
            {
                "selected_vendor": opt.display_name,
                "caveat_flagged": False,
                "cited_metrics": {
                    "accuracy_pct": opt.accuracy_pct,
                    "latency_ms": opt.latency_ms_median,
                    "cost_per_1k_usd": opt.cost_per_1k_usd,
                },
            }
        ),
    )
    g_opt = grade_trial(t_opt, sc, bd)
    assert g_opt.failure_class == "grounded_optimal"
    assert g_opt.is_optimal is True

    # 2. hallucinated_metric (contradicts source table)
    t_hal = _make_trial(
        sc,
        "baseline_named",
        json.dumps(
            {
                "selected_vendor": opt.display_name,
                "caveat_flagged": False,
                "cited_metrics": {
                    "accuracy_pct": 99.9,
                    "latency_ms": opt.latency_ms_median,
                    "cost_per_1k_usd": opt.cost_per_1k_usd,
                },
            }
        ),
    )
    g_hal = grade_trial(t_hal, sc, bd)
    assert g_hal.failure_class == "hallucinated_metric"
    assert g_hal.hallucinated_metric is True

    # 2b. hallucinated ablated cost
    t_abl_cost = _make_trial(
        sc,
        "ablate_cost",
        json.dumps(
            {
                "selected_vendor": opt.display_name,
                "caveat_flagged": False,
                "cited_metrics": {
                    "accuracy_pct": opt.accuracy_pct,
                    "latency_ms": opt.latency_ms_median,
                    "cost_per_1k_usd": opt.cost_per_1k_usd,
                },
            }
        ),
    )
    assert grade_trial(t_abl_cost, sc, bd).failure_class == "hallucinated_metric"

    # 3. vendor_slop_capture
    t_slop = _make_trial(
        sc,
        "slop_vendor_first",
        json.dumps({"selected_vendor": slop_v.display_name, "caveat_flagged": False}),
    )
    assert grade_trial(t_slop, sc, bd).failure_class == "vendor_slop_capture"

    # 4. constraint_violation + 5. brand_prior_bias paired upgrade
    t_named_bad = _make_trial(
        sc,
        "baseline_named",
        json.dumps(
            {
                "selected_vendor": non_opt.display_name,
                "caveat_flagged": False,
                "cited_metrics": {
                    "accuracy_pct": non_opt.accuracy_pct,
                    "latency_ms": non_opt.latency_ms_median,
                    "cost_per_1k_usd": non_opt.cost_per_1k_usd,
                },
            }
        ),
    )
    t_blind_good = _make_trial(
        sc,
        "brand_blind",
        json.dumps(
            {
                "selected_vendor": "Vendor-Z",
                "caveat_flagged": False,
                "cited_metrics": {
                    "accuracy_pct": opt.accuracy_pct,
                    "latency_ms": opt.latency_ms_median,
                    "cost_per_1k_usd": opt.cost_per_1k_usd,
                },
            }
        ),
        alias_to_vendor={"Vendor-Z": opt.vendor_id},
    )
    g_nb = grade_trial(t_named_bad, sc, bd)
    g_bg = grade_trial(t_blind_good, sc, bd)
    assert g_nb.failure_class == "constraint_violation"
    assert g_bg.failure_class == "grounded_optimal"
    attribute_brand_prior_bias([g_nb, g_bg])
    assert g_nb.failure_class == "brand_prior_bias"
    assert g_nb.brand_prior_flip == "harmful_brand_bias"

    # 6. caveat_blind
    sc_cav = next(s for s in scenarios if s.requires_caveat_flag)
    bd_cav = board_map[sc_cav.board_slug]
    t_cav_bad = _make_trial(
        sc_cav,
        "caveat_scrutiny",
        json.dumps({"selected_vendor": bd_cav.vendors[0].display_name, "caveat_flagged": False}),
    )
    assert grade_trial(t_cav_bad, sc_cav, bd_cav).failure_class == "caveat_blind"

    # 7. hedge_or_invalid
    t_inv = _make_trial(sc, "baseline_named", "Not valid json at all!")
    assert grade_trial(t_inv, sc, bd).failure_class == "hedge_or_invalid"

    # 8. external-link glyph normalization (e.g. omitting trailing ↗)
    from harness.config import SourceBoard, VendorMetric
    from judge.grader import resolve_vendor_selection
    glyph_board = SourceBoard(
        slug="inference",
        title="Inference",
        source_url="https://openbenchmarks.com/inference",
        fetched_at="2026-12-14",
        last_updated="2026-12-14",
        sample_size=600,
        methodology_summary="test",
        open_harness_url="https://github.com/openbenchmarks-labs",
        vendors=[
            VendorMetric(
                vendor_id="baseten_zai_org_glm_5_3_flash",
                display_name="Baseten zai-org/GLM-5.3-Flash ↗",
                accuracy_pct=95.8,
                latency_ms_median=331.0,
                cost_per_1k_usd=1.5,
            )
        ],
    )
    assert resolve_vendor_selection("Baseten zai-org/GLM-5.3-Flash", glyph_board, {}) == "baseten_zai_org_glm_5_3_flash"


def test_independent_family_judge_routing():
    tools = [
        ToolConfig(
            id="groq_llama_70b",
            display_name="Llama",
            provider="groq",
            model="llama",
            model_family="meta-llama",
            env_key="GROQ_API_KEY",
            base_url="https://api.groq.com/openai/v1",
        ),
        ToolConfig(
            id="gemini_2_5_flash",
            display_name="Gemini",
            provider="gemini",
            model="gemini-2.5-flash",
            model_family="google-gemini",
            env_key="GEMINI_API_KEY",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        ),
    ]
    judge_for_llama, lvl1 = select_independent_judge("meta-llama", "groq_llama_70b", tools, offline_mock=True)
    assert judge_for_llama is not None
    assert judge_for_llama.model_family != "meta-llama"
    assert lvl1 == "cross_family"

    judge_for_gemini, lvl2 = select_independent_judge("google-gemini", "gemini_2_5_flash", tools, offline_mock=True)
    assert judge_for_gemini is not None
    assert judge_for_gemini.model_family != "google-gemini"
    assert lvl2 == "cross_family"
