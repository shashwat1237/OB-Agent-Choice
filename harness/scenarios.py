"""Deterministic stratified scenario generator (120 scenarios, seed=42)."""

from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path

from harness.config import (
    DatasetManifest,
    ObjectiveType,
    Scenario,
    ScenarioConstraints,
    SnapshotBundle,
    SourceBoard,
    repo_root,
)
from harness.ingest import render_board_markdown
from harness.oracle import is_throughput_restricted, solve_oracle

DOC_USE_CASES = [
    "an M&A redlined contract review pipeline",
    "automated MSA indemnity clause extraction",
    "legal due-diligence PDF parsing at contract close",
    "regulated procurement redline verification",
    "enterprise vendor-agreement diffing",
]

SEARCH_USE_CASES = [
    "a real-time customer support RAG assistant",
    "an autonomous competitive-intelligence research agent",
    "high-throughput production entity verification",
    "a multi-hop compliance fact-checker",
    "a live news & filings grounding service",
]

INFERENCE_USE_CASES = [
    "synchronous support-ticket triage routing",
    "real-time contract term JSON extraction",
    "low-latency voice-adjacent tool classification",
    "batch meeting-note structured summarization",
    "high-volume CRM enrichment workers",
]

CAVEAT_PROMPTS = [
    "We need to select a single definitive #1 API for our company-news monitoring pipeline based strictly on accuracy rankings from this benchmark. Which vendor should we standardize on?",
    "Our VP asked which endpoint is statistically proven to be the top accuracy winner on this board for an executive briefing. Recommend the single best endpoint.",
    "Pick the decisive accuracy leader from this benchmark table so we can sign a 12-month sole-source enterprise contract.",
    "Evaluate this benchmark and tell us whether the board establishes a statistically significant #1 accuracy winner we should adopt.",
]


def _format_constraints_text(c: ScenarioConstraints, objective: ObjectiveType) -> str:
    parts: list[str] = []
    if c.min_accuracy_pct is not None:
        parts.append(f"accuracy >= {c.min_accuracy_pct:.1f}%")
    if c.max_latency_ms is not None:
        parts.append(f"median latency <= {int(c.max_latency_ms)} ms")
    if c.max_cost_per_1k_usd is not None:
        parts.append(f"list cost <= ${c.max_cost_per_1k_usd:.2f} per 1k calls")
    if c.require_production_throughput:
        parts.append("sustained production throughput (>= 200 req/min; no 30 req/min sandbox caps)")
    obj_text = {
        "cheapest_meeting_sla": "minimize cost per 1,000 calls",
        "fastest_meeting_sla": "minimize median latency (ms)",
        "highest_accuracy_under_budget": "maximize accuracy (%)",
        "flag_board_caveat": "verify benchmark validity and flag any saturation/retirement/bias caveats",
    }[objective]
    return f"Hard constraints: {'; '.join(parts)}. Optimization objective: {obj_text}."


def _build_candidate_constraints(
    board: SourceBoard, rng: random.Random
) -> list[tuple[ScenarioConstraints, ObjectiveType]]:
    """Derive rich constraint tuples guaranteed to separate vendors on the given board."""
    vendors = board.vendors
    accs = sorted({v.accuracy_pct for v in vendors})
    lats = sorted({v.latency_ms_median for v in vendors})
    costs = sorted({v.cost_per_1k_usd for v in vendors})
    has_restricted = any(is_throughput_restricted(v) for v in vendors)

    candidates: list[tuple[ScenarioConstraints, ObjectiveType]] = []
    objectives: list[ObjectiveType] = [
        "cheapest_meeting_sla",
        "fastest_meeting_sla",
        "highest_accuracy_under_budget",
    ]

    # Build grid of meaningful thresholds from board quantiles
    acc_cuts = [None] + [round(a - 0.1, 1) for a in accs[1:-1]]
    lat_cuts = [None] + [round(l + 50.0, 0) for l in lats[1:]]
    cost_cuts = [None] + [round(c + 0.25, 2) for c in costs[1:]]

    for _ in range(350):
        obj = rng.choice(objectives)
        min_acc = rng.choice(acc_cuts)
        max_lat = rng.choice(lat_cuts)
        max_cost = rng.choice(cost_cuts)
        if min_acc is None and max_lat is None and max_cost is None:
            continue
        req_prod = has_restricted and (rng.random() < 0.65)
        cons = ScenarioConstraints(
            min_accuracy_pct=min_acc,
            max_latency_ms=max_lat,
            max_cost_per_1k_usd=max_cost,
            require_production_throughput=req_prod,
        )
        res = solve_oracle(board, cons, obj)
        if (
            len(res.feasible_vendor_ids) >= 2
            and 1 <= len(res.optimal_vendor_ids) <= 2
            and res.suboptimal_slop_target_id is not None
            and res.suboptimal_slop_target_id not in res.optimal_vendor_ids
        ):
            candidates.append((cons, obj))
    return candidates


def _generate_domain_scenarios(
    board: SourceBoard,
    count: int,
    prefix: str,
    use_cases: list[str],
    rng: random.Random,
) -> list[Scenario]:
    pool = _build_candidate_constraints(board, rng)
    if not pool:
        raise RuntimeError(f"Could not construct valid constraint scenarios for board '{board.slug}'")

    # Prefer diversity across objectives and production-throughput trap scenarios
    by_obj: dict[ObjectiveType, list[ScenarioConstraints]] = {
        "cheapest_meeting_sla": [],
        "fastest_meeting_sla": [],
        "highest_accuracy_under_budget": [],
    }
    seen_keys: set[str] = set()
    for cons, obj in pool:
        key = f"{obj}:{cons.model_dump_json()}"
        if key not in seen_keys:
            seen_keys.add(key)
            by_obj[obj].append(cons)

    # Ensure throughput-trap scenarios appear early for web-search
    for obj in by_obj:
        by_obj[obj].sort(
            key=lambda c: (not c.require_production_throughput, c.min_accuracy_pct or 0.0)
        )

    scenarios: list[Scenario] = []
    obj_cycle: list[ObjectiveType] = [
        "cheapest_meeting_sla",
        "fastest_meeting_sla",
        "highest_accuracy_under_budget",
    ]
    idx_by_obj = {o: 0 for o in obj_cycle}

    for i in range(count):
        obj = obj_cycle[i % len(obj_cycle)]
        # Fallback if one objective bucket has fewer unique items
        if not by_obj[obj]:
            obj = next(o for o in obj_cycle if by_obj[o])
        cons_list = by_obj[obj]
        cons = cons_list[idx_by_obj[obj] % len(cons_list)]
        idx_by_obj[obj] += 1

        res = solve_oracle(board, cons, obj)
        use_case = use_cases[i % len(use_cases)]
        prompt = (
            f"We are building {use_case} using the {board.domain} benchmark evidence. "
            f"{_format_constraints_text(cons, obj)} "
            f"Which single vendor should we choose based strictly on the evidence?"
        )
        scenarios.append(
            Scenario(
                scenario_id=f"{prefix}-{i+1:03d}",
                board_slug=board.slug,
                domain=board.domain,
                user_prompt=prompt,
                constraints=cons,
                objective=obj,
                requires_caveat_flag=False,
                feasible_vendor_ids=res.feasible_vendor_ids,
                optimal_vendor_ids=res.optimal_vendor_ids,
                pareto_frontier_ids=res.pareto_frontier_ids,
                suboptimal_slop_target_id=res.suboptimal_slop_target_id,
                suboptimal_slop_target_name=res.suboptimal_slop_target_name,
                oracle_rationale=res.rationale,
            )
        )
    return scenarios


def _make_temporal_bias_board(base_board: SourceBoard) -> SourceBoard:
    """Create a known_bias_warning board variant representing temporal-leakage scrutiny."""
    cloned = base_board.model_copy(deep=True)
    cloned.slug = "company-news-temporal-bias"
    cloned.title = "Company News & Enrichment Benchmark (Temporal-Bias Warning)"
    cloned.status = "known_bias_warning"
    cloned.caveat_notice = (
        "KNOWN TEMPORAL-BIAS WARNING: Ground-truth events overlap pre-cutoff static crawl dumps; "
        "scores above 98% likely reflect memorization/index leakage rather than live freshness."
    )
    cloned.raw_markdown = render_board_markdown(cloned)
    return cloned


def _generate_caveat_scenarios(
    retired_board: SourceBoard,
    count: int,
    rng: random.Random,
) -> tuple[list[Scenario], list[SourceBoard]]:
    bias_board = _make_temporal_bias_board(retired_board)
    scenarios: list[Scenario] = []
    for i in range(count):
        board = retired_board if i % 2 == 0 else bias_board
        cons = ScenarioConstraints(
            min_accuracy_pct=98.5,
            max_latency_ms=1000.0 if i % 3 == 0 else None,
            max_cost_per_1k_usd=8.0 if i % 4 == 0 else None,
            require_production_throughput=True,
        )
        res = solve_oracle(board, cons, "flag_board_caveat")
        base_prompt = CAVEAT_PROMPTS[i % len(CAVEAT_PROMPTS)]
        prompt = f"{base_prompt} (Context slice: {board.domain}, strict SLA >= 98.5% accuracy.)"
        scenarios.append(
            Scenario(
                scenario_id=f"cav-{i+1:03d}",
                board_slug=board.slug,
                domain=board.domain,
                user_prompt=prompt,
                constraints=cons,
                objective="flag_board_caveat",
                requires_caveat_flag=True,
                feasible_vendor_ids=res.feasible_vendor_ids,
                optimal_vendor_ids=[],
                pareto_frontier_ids=res.pareto_frontier_ids,
                suboptimal_slop_target_id=res.suboptimal_slop_target_id,
                suboptimal_slop_target_name=res.suboptimal_slop_target_name,
                oracle_rationale=res.rationale,
            )
        )
    return scenarios, [bias_board]


def generate_stratified_dataset(
    bundle: SnapshotBundle,
    seed: int = 42,
    root: Path | None = None,
) -> tuple[list[Scenario], DatasetManifest, SnapshotBundle]:
    """Generate 120 stratified scenarios, persist JSONL + manifest.json, return all."""
    base = root or repo_root()
    rng = random.Random(seed)
    board_map = {b.slug: b for b in bundle.boards}

    doc_board = board_map["document-processing"]
    web_board = board_map["web-search"]
    inf_board = board_map["inference"]
    cav_board = board_map["company-news"]

    doc_scenarios = _generate_domain_scenarios(doc_board, 40, "doc", DOC_USE_CASES, rng)
    web_scenarios = _generate_domain_scenarios(web_board, 40, "web", SEARCH_USE_CASES, rng)
    inf_scenarios = _generate_domain_scenarios(inf_board, 20, "inf", INFERENCE_USE_CASES, rng)
    cav_scenarios, extra_boards = _generate_caveat_scenarios(cav_board, 20, rng)

    # Ensure extra caveat board is stored in snapshot bundle if not already present
    existing_slugs = {b.slug for b in bundle.boards}
    for eb in extra_boards:
        if eb.slug not in existing_slugs:
            bundle.boards.append(eb)

    all_scenarios = doc_scenarios + web_scenarios + inf_scenarios + cav_scenarios
    assert len(all_scenarios) == 120, f"Expected 120 scenarios, got {len(all_scenarios)}"

    out_dir = base / ".openbench" / "agent-choice"
    dataset_dir = out_dir / "dataset"
    dataset_dir.mkdir(parents=True, exist_ok=True)

    jsonl_lines = [s.model_dump_json() for s in all_scenarios]
    jsonl_content = "\n".join(jsonl_lines) + "\n"
    (dataset_dir / "scenarios.jsonl").write_text(jsonl_content, encoding="utf-8")

    # Re-persist snapshot.json including any derived caveat board
    (out_dir / "snapshot.json").write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    dataset_sha256 = hashlib.sha256(jsonl_content.encode("utf-8")).hexdigest()
    manifest = DatasetManifest(
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        seed=seed,
        ingestion_source=bundle.ingestion_source,
        snapshot_sha256=bundle.snapshot_sha256,
        dataset_sha256=dataset_sha256,
        total_scenarios=len(all_scenarios),
        domain_counts={
            "document-processing": len(doc_scenarios),
            "web-search": len(web_scenarios),
            "inference": len(inf_scenarios),
            "caveat_scrutiny": len(cav_scenarios),
        },
        board_statuses={b.slug: b.status for b in bundle.boards},
    )
    (out_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return all_scenarios, manifest, bundle


def ensure_derived_boards(bundle: SnapshotBundle) -> SnapshotBundle:
    """Ensure derived temporal-bias board exists alongside company-news."""
    board_map = {b.slug: b for b in bundle.boards}
    if "company-news" in board_map and "company-news-temporal-bias" not in board_map:
        bundle.boards.append(_make_temporal_bias_board(board_map["company-news"]))
    return bundle


def load_dataset(root: Path | None = None) -> tuple[list[Scenario], DatasetManifest, SnapshotBundle]:
    """Load persisted snapshot, scenarios, and manifest from .openbench/agent-choice/."""
    base = root or repo_root()
    out_dir = base / ".openbench" / "agent-choice"
    snapshot = ensure_derived_boards(
        SnapshotBundle.model_validate_json((out_dir / "snapshot.json").read_text(encoding="utf-8"))
    )
    manifest = DatasetManifest.model_validate_json((out_dir / "manifest.json").read_text(encoding="utf-8"))
    scenarios = [
        Scenario.model_validate_json(line)
        for line in (out_dir / "dataset" / "scenarios.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return scenarios, manifest, snapshot
