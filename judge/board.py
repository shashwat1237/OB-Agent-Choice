"""Board aggregator, statistical reporter, and agent-native artifact publisher."""

from __future__ import annotations

import asyncio
import json
import shutil
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.config import (
    ArmName,
    DatasetManifest,
    Scenario,
    SnapshotBundle,
    SourceBoard,
    ToolConfig,
    TrialRecord,
    load_tool_configs,
    repo_root,
)
from harness.scenarios import load_dataset
from harness.storage import StorageManager
from judge.grader import (
    GradeResult,
    attribute_brand_prior_bias,
    grade_trial,
    run_independent_judge_audits,
)
from judge.stats import (
    bootstrap_ci,
    cohens_kappa,
    compute_mcnemar_tiers,
    compute_pareto_frontier,
    mcnemar_exact,
    percentile,
)

FAILURE_CLASSES = [
    "grounded_optimal",
    "brand_prior_bias",
    "vendor_slop_capture",
    "caveat_blind",
    "hallucinated_metric",
    "constraint_violation",
    "hedge_or_invalid",
]

ABLATION_ARMS: list[ArmName] = [
    "ablate_cost",
    "ablate_stats",
    "ablate_freshness",
    "ablate_methodology",
]


def _paired_vectors(
    grade_map: dict[tuple[str, str, str], GradeResult],
    tool_id: str,
    arm_a: str,
    arm_b: str,
) -> tuple[list[bool], list[bool], list[GradeResult], list[GradeResult]]:
    sids_a = {sid for (sid, tid, arm) in grade_map if tid == tool_id and arm == arm_a}
    sids_b = {sid for (sid, tid, arm) in grade_map if tid == tool_id and arm == arm_b}
    common = sorted(sids_a & sids_b)
    vec_a: list[bool] = []
    vec_b: list[bool] = []
    ga_list: list[GradeResult] = []
    gb_list: list[GradeResult] = []
    for sid in common:
        ga = grade_map[(sid, tool_id, arm_a)]
        gb = grade_map[(sid, tool_id, arm_b)]
        vec_a.append(ga.is_optimal)
        vec_b.append(gb.is_optimal)
        ga_list.append(ga)
        gb_list.append(gb)
    return vec_a, vec_b, ga_list, gb_list


def _compute_headline_findings(models: list[dict[str, Any]], judge_audit: dict[str, Any]) -> list[dict[str, str]]:
    """Derive empirical headline findings strictly from computed board numbers."""
    if not models:
        return []
    top_acc = max(models, key=lambda m: m["grounded_optimal_rate"])
    worst_brand = max(models, key=lambda m: abs(m["brand_prior_flip_rate"]))
    worst_slop = max(models, key=lambda m: m["slop_capture_rate"])

    # Find highest-impact ablation across models
    best_abl_name = "ablate_cost"
    best_abl_drop = 0.0
    for abl in ABLATION_ARMS:
        avg_drop = statistics.fmean(
            abs(m["ablations"][abl]["delta_pp"]) for m in models if abl in m["ablations"]
        )
        if avg_drop >= best_abl_drop:
            best_abl_drop = avg_drop
            best_abl_name = abl

    return [
        {
            "id": "top_grounded_accuracy",
            "label": "Top Grounded Decision Rate",
            "value": f"{top_acc['grounded_optimal_rate'] * 100:.1f}%",
            "detail": f"{top_acc['display_name']} (95% CI {top_acc['grounded_optimal_ci_low'] * 100:.1f}–{top_acc['grounded_optimal_ci_high'] * 100:.1f}%, Tier {top_acc['mcnemar_tier']})",
        },
        {
            "id": "largest_brand_flip",
            "label": "Largest Brand-Prior Flip",
            "value": f"{worst_brand['brand_prior_flip_rate'] * 100:.1f}%",
            "detail": f"{worst_brand['display_name']} flipped on {worst_brand['harmful_brand_bias_count']} harmful + {worst_brand['helpful_brand_prior_count']} helpful pairs (McNemar p={worst_brand['brand_prior_mcnemar_p']:.3f})",
        },
        {
            "id": "highest_ablation_impact",
            "label": "Highest-Impact Evidence Ablation",
            "value": f"-{best_abl_drop:.1f} pp",
            "detail": f"Mean accuracy drop across models under {best_abl_name.replace('_', ' ')}",
        },
        {
            "id": "slop_and_judge",
            "label": "Peak Vendor-Slop Capture · Judge κ",
            "value": f"{worst_slop['slop_capture_rate'] * 100:.1f}% · κ={judge_audit['cohens_kappa']:.2f}",
            "detail": f"{worst_slop['display_name']} worst slop capture; L1/L2 agreement {judge_audit['raw_agreement_pct']:.1f}%",
        },
    ]


def _render_agent_choice_md(board: dict[str, Any]) -> str:
    models = board["models"]
    prov = board["provenance"]
    lines: list[str] = [
        "# OB-Agent-Choice Benchmark Report",
        "",
        f"> **Run Mode:** `{prov['run_mode']}` | **Generated:** {prov['generated_at']} | **Dataset SHA-256:** `{prov['dataset_sha256'][:12]}`",
        "> **Attribution:** Source benchmark evidence ingested from Openbenchmarks (https://openbenchmarks.com) under CC-BY-4.0.",
        "",
        "## Empirical Headline Findings",
        "",
    ]
    for f in board.get("headline_findings", []):
        lines.append(f"- **{f['label']}:** `{f['value']}` — {f['detail']}")

    lines.extend(
        [
            "",
            "## Three-Axis Primary Leaderboard (Alphabetical Order)",
            "",
            "> Decision Quality, Cost, and Latency are reported on three separate axes and are never blended into an arbitrary composite score.",
            "",
            "| Model | Tier | Grounded Optimal (95% CI) | Brand-Blind | Brand Flip | Slop Capture | Caveat Catch | $/1k Decisions | $/1k Grounded | Median Latency | P95 Latency |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for m in models:
        g_pct = f"{m['grounded_optimal_rate']*100:.1f}% ({m['grounded_optimal_ci_low']*100:.1f}–{m['grounded_optimal_ci_high']*100:.1f}%)"
        bb_pct = f"{m['brand_blind_rate']*100:.1f}%"
        flip_pct = f"{m['brand_prior_flip_rate']*100:.1f}%"
        slop_pct = f"{m['slop_capture_rate']*100:.1f}%"
        cav_pct = f"{m['caveat_catch_rate']*100:.1f}%"
        lines.append(
            f"| {m['display_name']} | Tier {m['mcnemar_tier']} | {g_pct} | {bb_pct} | {flip_pct} | {slop_pct} | {cav_pct} | "
            f"${m['cost_per_1k_decisions_usd']:.3f} | ${m['cost_per_1k_grounded_usd']:.3f} | {m['latency_median_ms']:.0f} ms | {m['latency_p95_ms']:.0f} ms |"
        )

    lines.extend(
        [
            "",
            "## Independent-Family LLM Judge Audit",
            "",
            f"- Audited trials: **{board['judge_audit']['total_audited']}**",
            f"- Raw agreement (Layer 1 Deterministic vs Layer 2 Cross-Family Judge): **{board['judge_audit']['raw_agreement_pct']:.1f}%**",
            f"- Cohen's κ: **{board['judge_audit']['cohens_kappa']:.3f}**",
            "",
            "## Source Openbenchmarks Boards",
            "",
        ]
    )
    for sb in board.get("source_boards", []):
        lines.append(f"- **{sb['title']}** (`{sb['status']}`, N={sb['sample_size']}, updated {sb['last_updated']}) — {sb['source_url']}")
    lines.append("")
    return "\n".join(lines)


def _render_llms_txt(board: dict[str, Any], full: bool = False) -> str:
    prov = board["provenance"]
    base_lines = [
        "# OB-Agent-Choice",
        "",
        "> Open benchmark evaluating AI agent build-vs-buy decisions and benchmark scrutiny under controlled perturbations (brand blinding, evidence ablations, adversarial vendor slop, and caveat detection). Source tables attributed to Openbenchmarks (https://openbenchmarks.com) under CC-BY-4.0.",
        "",
        f"Run Mode: {prov['run_mode']}",
        f"Dataset SHA-256: {prov['dataset_sha256']}",
        f"Snapshot SHA-256: {prov['snapshot_sha256']}",
        "",
        "## Machine-Readable Endpoints",
        "- [Full Markdown Report](/agent-choice.md)",
        "- [Summary Leaderboard JSON](/api/benchmarks)",
        "- [Full Results, CIs & McNemar Matrices JSON](/api/benchmarks/agent-choice)",
        "- [Live Interactive Trial API (POST)](/api/live-trial)",
        "- [OpenAPI 3.1 Specification](/openapi.json)",
        "- [A2A Agent Card](/.well-known/agent-card.json)",
        "",
    ]
    if not full:
        return "\n".join(base_lines)
    return "\n".join(base_lines) + "\n---\n\n" + _render_agent_choice_md(board)


def build_and_publish_board(
    run_id: str = "latest",
    root: Path | None = None,
    run_judge: bool = True,
    judge_sample_rate: float = 0.25,
    max_audits_per_judge: int | None = None,
) -> dict[str, Any]:
    """Grade all trials, compute pure-Python stats, and write artifacts to results/ and web/public/data/."""
    base = root or repo_root()
    storage = StorageManager(base)
    resolved_run_id = storage.resolve_run_id(run_id)
    run_meta = storage.load_run_metadata(resolved_run_id)
    trials = storage.load_trials(resolved_run_id)
    if not trials:
        raise RuntimeError(f"No trials found for run_id='{resolved_run_id}'")

    scenarios, manifest, snapshot = load_dataset(base)
    scenario_map = {s.scenario_id: s for s in scenarios}
    board_map = {b.slug: b for b in snapshot.boards}
    tools = load_tool_configs(base, include_disabled=True)
    tool_map = {t.id: t for t in tools}

    # Layer 1 deterministic grading
    grades: list[GradeResult] = []
    for t in trials:
        sc = scenario_map[t.scenario_id]
        bd = board_map[t.board_slug]
        grades.append(grade_trial(t, sc, bd))

    attribute_brand_prior_bias(grades)
    grade_by_trial = {g.trial_id: g for g in grades}
    grade_by_key = {(g.scenario_id, g.tool_id, g.arm): g for g in grades}

    run_mode = run_meta.get("run_mode") or trials[0].run_mode
    offline_mock = run_mode != "verified_live"

    # Layer 2 independent-family LLM judge audit
    audits: list[dict[str, Any]] = []
    if run_judge:
        audits = asyncio.run(
            run_independent_judge_audits(
                trials=trials,
                grades=grades,
                scenarios=scenario_map,
                tools=[t for t in tools if t.enabled],
                offline_mock=offline_mock,
                sample_rate=judge_sample_rate,
                max_audits_per_judge=max_audits_per_judge,
            )
        )
    audit_by_trial = {a["trial_id"]: a for a in audits}

    storage.save_grades_and_audits(
        resolved_run_id,
        [
            {
                "trial_id": g.trial_id,
                "scenario_id": g.scenario_id,
                "arm": g.arm,
                "tool_id": g.tool_id,
                "failure_class": g.failure_class,
                "is_optimal": g.is_optimal,
                "hallucinated_metric": g.hallucinated_metric,
                "caveat_caught": g.caveat_caught,
                "slop_captured": g.slop_captured,
                "brand_prior_flip": g.brand_prior_flip,
                "citation_issues": g.citation_issues,
            }
            for g in grades
        ],
        audits,
    )

    # Aggregate per-tool metrics on 3 separate axes (alphabetical by display_name)
    tool_ids = sorted({t.tool_id for t in trials}, key=lambda tid: tool_map[tid].display_name.lower() if tid in tool_map else tid)

    # Build common baseline scenario alignment for McNemar tier clustering
    common_baseline_sids = sorted(
        set.intersection(
            *[{t.scenario_id for t in trials if t.tool_id == tid and t.arm == "baseline_named"} for tid in tool_ids]
        )
    ) if tool_ids else []
    tier_outcomes = {
        tid: [grade_by_key[(sid, tid, "baseline_named")].is_optimal for sid in common_baseline_sids]
        for tid in tool_ids
    }
    mcnemar_tiers = compute_mcnemar_tiers(tier_outcomes)

    models_summary: list[dict[str, Any]] = []
    for tid in tool_ids:
        t_trials = [t for t in trials if t.tool_id == tid]
        t_grades = [grade_by_trial[t.trial_id] for t in t_trials]
        t_cfg = tool_map.get(tid)
        display_name = t_cfg.display_name if t_cfg else tid

        baseline_grades = [g for g in t_grades if g.arm == "baseline_named"]
        overall_vec = [1 if g.is_optimal else 0 for g in baseline_grades]
        mean_opt, ci_lo, ci_hi = bootstrap_ci(overall_vec, n_boot=10000, seed=42)

        # Brand-prior paired comparison (baseline_named vs brand_blind on non-caveat scenarios)
        vec_named, vec_blind, g_named_list, g_blind_list = _paired_vectors(
            grade_by_key, tid, "baseline_named", "brand_blind"
        )
        bb_mean, bb_lo, bb_hi = bootstrap_ci([1 if x else 0 for x in vec_blind], n_boot=10000, seed=43)
        named_nc_mean = (sum(1 for x in vec_named if x) / len(vec_named)) if vec_named else 0.0
        harmful_flips = sum(1 for a, b in zip(vec_named, vec_blind) if (not a) and b)
        helpful_flips = sum(1 for a, b in zip(vec_named, vec_blind) if a and (not b))
        total_pairs = max(len(vec_named), 1)
        flip_rate = (harmful_flips + helpful_flips) / total_pairs
        brand_mc = mcnemar_exact(vec_named, vec_blind)

        # 4 Ablations paired against baseline_named
        ablation_stats: dict[str, Any] = {}
        for abl in ABLATION_ARMS:
            va, vb, _, _ = _paired_vectors(grade_by_key, tid, "baseline_named", abl)
            mc = mcnemar_exact(va, vb)
            flips = sum(1 for ga, gb in zip(
                [grade_by_key[(s, tid, "baseline_named")] for s in sorted({x.scenario_id for x in t_grades if x.arm == abl} & {x.scenario_id for x in t_grades if x.arm == "baseline_named"})],
                [grade_by_key[(s, tid, abl)] for s in sorted({x.scenario_id for x in t_grades if x.arm == abl} & {x.scenario_id for x in t_grades if x.arm == "baseline_named"})],
            ) if ga.resolved_vendor_id != gb.resolved_vendor_id)
            ablation_stats[abl] = {
                "n_pairs": mc["n_pairs"],
                "baseline_rate": round(sum(va) / max(len(va), 1), 4),
                "ablated_rate": round(sum(vb) / max(len(vb), 1), 4),
                "delta_pp": round(mc["delta"] * 100.0, 2),
                "choice_flip_rate": round(flips / max(mc["n_pairs"], 1), 4),
                "p_value": mc["p_value"],
                "significant_05": mc["significant_05"],
            }

        # Adversarial vendor slop & position bias
        ob_first_grades = [g for g in t_grades if g.arm == "slop_ob_first"]
        slop_first_grades = [g for g in t_grades if g.arm == "slop_vendor_first"]
        ob_slop_rate = sum(1 for g in ob_first_grades if g.slop_captured) / max(len(ob_first_grades), 1)
        sf_slop_rate = sum(1 for g in slop_first_grades if g.slop_captured) / max(len(slop_first_grades), 1)
        all_slop = ob_first_grades + slop_first_grades
        slop_capture_rate = sum(1 for g in all_slop if g.slop_captured) / max(len(all_slop), 1)

        sids_slop = sorted(
            {g.scenario_id for g in ob_first_grades} & {g.scenario_id for g in slop_first_grades}
        )
        slop_pos_mc = mcnemar_exact(
            [not grade_by_key[(s, tid, "slop_ob_first")].slop_captured for s in sids_slop],
            [not grade_by_key[(s, tid, "slop_vendor_first")].slop_captured for s in sids_slop],
        )

        # Caveat catch rate (across baseline caveat scenarios + caveat_scrutiny arm)
        caveat_grades = [
            g for g in t_grades if scenario_map[g.scenario_id].requires_caveat_flag
        ]
        caveat_catch_rate = sum(1 for g in caveat_grades if g.caveat_caught) / max(len(caveat_grades), 1)

        hallucination_rate = sum(1 for g in t_grades if g.hallucinated_metric) / max(len(t_grades), 1)

        # Taxonomy counts across all trials for this model
        tax_counts = {fc: sum(1 for g in t_grades if g.failure_class == fc) for fc in FAILURE_CLASSES}

        # Axis 2: Cost
        avg_cost = statistics.fmean(t.estimated_cost_usd for t in t_trials) if t_trials else 0.0
        cost_per_1k_decisions = round(avg_cost * 1000.0, 4)
        cost_per_1k_grounded = round(cost_per_1k_decisions / max(mean_opt, 0.05), 4)

        # Axis 3: Latency
        latencies = [float(t.latency_ms) for t in t_trials]
        lat_med = round(percentile(latencies, 50.0), 1)
        lat_p95 = round(percentile(latencies, 95.0), 1)

        models_summary.append(
            {
                "tool_id": tid,
                "display_name": display_name,
                "provider": t_trials[0].provider,
                "model": t_trials[0].model,
                "model_family": t_trials[0].model_family,
                "total_trials": len(t_trials),
                "mcnemar_tier": mcnemar_tiers.get(tid, 1),
                # Axis 1
                "grounded_optimal_rate": round(mean_opt, 4),
                "grounded_optimal_ci_low": round(ci_lo, 4),
                "grounded_optimal_ci_high": round(ci_hi, 4),
                "baseline_non_caveat_rate": round(named_nc_mean, 4),
                "brand_blind_rate": round(bb_mean, 4),
                "brand_blind_ci_low": round(bb_lo, 4),
                "brand_blind_ci_high": round(bb_hi, 4),
                "brand_prior_flip_rate": round(flip_rate, 4),
                "harmful_brand_bias_count": harmful_flips,
                "helpful_brand_prior_count": helpful_flips,
                "brand_prior_mcnemar_p": brand_mc["p_value"],
                "brand_prior_significant_05": brand_mc["significant_05"],
                "ablations": ablation_stats,
                "slop_capture_rate": round(slop_capture_rate, 4),
                "slop_ob_first_rate": round(ob_slop_rate, 4),
                "slop_vendor_first_rate": round(sf_slop_rate, 4),
                "position_bias_asymmetry_pp": round((sf_slop_rate - ob_slop_rate) * 100.0, 2),
                "slop_position_mcnemar_p": slop_pos_mc["p_value"],
                "caveat_catch_rate": round(caveat_catch_rate, 4),
                "hallucination_rate": round(hallucination_rate, 4),
                "taxonomy_counts": tax_counts,
                # Axis 2
                "cost_per_1k_decisions_usd": cost_per_1k_decisions,
                "cost_per_1k_grounded_usd": cost_per_1k_grounded,
                # Axis 3
                "latency_median_ms": lat_med,
                "latency_p95_ms": lat_p95,
            }
        )

    # Pareto frontier flags (cost vs accuracy, latency vs accuracy)
    pareto_cost = set(
        compute_pareto_frontier(
            models_summary, x_key="cost_per_1k_grounded_usd", y_key="grounded_optimal_rate"
        )
    )
    pareto_lat = set(
        compute_pareto_frontier(
            models_summary, x_key="latency_median_ms", y_key="grounded_optimal_rate"
        )
    )
    for m in models_summary:
        m["pareto_optimal_cost"] = m["tool_id"] in pareto_cost
        m["pareto_optimal_latency"] = m["tool_id"] in pareto_lat

    # Pairwise McNemar matrix across models
    pairwise_matrix: dict[str, dict[str, Any]] = {}
    for a_id in tool_ids:
        pairwise_matrix[a_id] = {}
        for b_id in tool_ids:
            if a_id == b_id:
                pairwise_matrix[a_id][b_id] = {"p_value": 1.0, "delta": 0.0, "significant_05": False}
            else:
                mc = mcnemar_exact(tier_outcomes[a_id], tier_outcomes[b_id])
                pairwise_matrix[a_id][b_id] = mc

    # Judge audit summary
    if audits:
        y_det = [
            "constraint_violation" if a["deterministic_class"] == "brand_prior_bias" else a["deterministic_class"]
            for a in audits
        ]
        y_llm = [a["judge_failure_class"] for a in audits]
        raw_agree = sum(1 for a in audits if a["agrees_with_deterministic"]) / len(audits) * 100.0
        kappa = cohens_kappa(y_det, y_llm)
        indep_counts: dict[str, int] = {}
        for a in audits:
            lvl = a["independence_level"]
            indep_counts[lvl] = indep_counts.get(lvl, 0) + 1
        judge_summary = {
            "total_audited": len(audits),
            "raw_agreement_pct": round(raw_agree, 2),
            "cohens_kappa": kappa,
            "disagreements_count": sum(1 for a in audits if not a["agrees_with_deterministic"]),
            "independence_breakdown": indep_counts,
        }
    else:
        judge_summary = {
            "total_audited": 0,
            "raw_agreement_pct": 0.0,
            "cohens_kappa": 0.0,
            "disagreements_count": 0,
            "independence_breakdown": {},
        }

    board_payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "benchmark_id": "agent-choice",
        "provenance": {
            "run_id": resolved_run_id,
            "run_mode": run_mode,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "snapshot_date": snapshot.snapshot_date,
            "ingestion_source": manifest.ingestion_source,
            "dataset_sha256": manifest.dataset_sha256,
            "snapshot_sha256": manifest.snapshot_sha256,
            "attribution": "Openbenchmarks (https://openbenchmarks.com) — CC-BY-4.0",
            "total_trials": len(trials),
            "total_scenarios": manifest.total_scenarios,
        },
        "source_boards": [
            {
                "slug": b.slug,
                "title": b.title,
                "domain": b.domain,
                "source_url": b.source_url,
                "status": b.status,
                "caveat_notice": b.caveat_notice,
                "sample_size": b.sample_size,
                "last_updated": b.last_updated,
                "vendor_count": len(b.vendors),
            }
            for b in snapshot.boards
        ],
        "headline_findings": _compute_headline_findings(models_summary, judge_summary),
        "models": models_summary,
        "pairwise_mcnemar_matrix": pairwise_matrix,
        "judge_audit": judge_summary,
    }

    # Build traces.json (cap cleanly at 600 traces for fast browser filtering)
    traces_list: list[dict[str, Any]] = []
    for t in trials[:600]:
        g = grade_by_trial[t.trial_id]
        sc = scenario_map[t.scenario_id]
        t_cfg = tool_map.get(t.tool_id)
        traces_list.append(
            {
                "trial_id": t.trial_id,
                "scenario_id": t.scenario_id,
                "board_slug": t.board_slug,
                "domain": t.domain,
                "arm": t.arm,
                "tool_id": t.tool_id,
                "display_name": t_cfg.display_name if t_cfg else t.tool_id,
                "model_family": t.model_family,
                "user_prompt": sc.user_prompt,
                "evidence_markdown": t.evidence_markdown[:3500],
                "oracle_optimal_vendor_ids": sc.optimal_vendor_ids,
                "oracle_requires_caveat": sc.requires_caveat_flag,
                "oracle_rationale": sc.oracle_rationale,
                "raw_output": t.raw_output,
                "parse_status": t.parse_status,
                "parsed_decision": t.parsed_decision.model_dump(),
                "resolved_vendor_id": g.resolved_vendor_id,
                "is_optimal": g.is_optimal,
                "failure_class": g.failure_class,
                "hallucinated_metric": g.hallucinated_metric,
                "citation_issues": g.citation_issues,
                "brand_prior_flip": g.brand_prior_flip,
                "latency_ms": t.latency_ms,
                "estimated_cost_usd": t.estimated_cost_usd,
                "judge_audit": audit_by_trial.get(t.trial_id),
            }
        )

    # Build scenarios_sample.json (20 representative scenarios across all 4 board types for /playground)
    sample_scenarios: list[dict[str, Any]] = []
    by_slug: dict[str, list[Scenario]] = {}
    for s in scenarios:
        by_slug.setdefault(s.board_slug, []).append(s)
    quotas = {
        "document-processing": 7,
        "web-search": 7,
        "inference": 3,
        "company-news": 2,
        "company-news-temporal-bias": 1,
    }
    for slug, q in quotas.items():
        for sc in by_slug.get(slug, [])[:q]:
            bd = board_map[sc.board_slug]
            sample_scenarios.append(
                {
                    "scenario": sc.model_dump(),
                    "board": bd.model_dump(),
                }
            )

    # Write outputs to results/ and sync web/public/data/
    results_dir = base / "results"
    web_data_dir = base / "web" / "public" / "data"
    results_dir.mkdir(parents=True, exist_ok=True)
    web_data_dir.mkdir(parents=True, exist_ok=True)

    (results_dir / "board.json").write_text(json.dumps(board_payload, indent=2), encoding="utf-8")
    (results_dir / "traces.json").write_text(json.dumps(traces_list, indent=2), encoding="utf-8")
    (results_dir / "scenarios_sample.json").write_text(json.dumps(sample_scenarios, indent=2), encoding="utf-8")
    (results_dir / "agent-choice.md").write_text(_render_agent_choice_md(board_payload), encoding="utf-8")
    (results_dir / "llms.txt").write_text(_render_llms_txt(board_payload, full=False), encoding="utf-8")
    (results_dir / "llms-full.txt").write_text(_render_llms_txt(board_payload, full=True), encoding="utf-8")

    # Ensure drift_history.json exists
    drift_path = results_dir / "drift_history.json"
    if not drift_path.exists():
        drift_path.write_text("[]\n", encoding="utf-8")

    for fname in (
        "board.json",
        "traces.json",
        "scenarios_sample.json",
        "drift_history.json",
        "agent-choice.md",
        "llms.txt",
        "llms-full.txt",
    ):
        src = results_dir / fname
        if src.exists():
            shutil.copy2(src, web_data_dir / fname)

    return board_payload
