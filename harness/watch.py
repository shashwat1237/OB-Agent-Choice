"""Autonomous drift monitor: upstream Openbenchmarks snapshot diff + 30-scenario sentinel."""

from __future__ import annotations

import asyncio
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from harness.adapters import LiveProviderAdapter, OfflineMockAdapter, resolve_api_key
from harness.config import Scenario, SnapshotBundle, ToolConfig, TrialRecord, load_tool_configs, repo_root
from harness.ingest import ingest_openbenchmarks
from harness.perturb import _stratified_sample, perturb_scenario
from harness.rate_limit import TokenBucketLimiter
from harness.scenarios import ensure_derived_boards, generate_stratified_dataset, load_dataset
from judge.grader import extract_decision, grade_trial
from judge.stats import bootstrap_ci, mcnemar_exact


async def _execute_sentinel_slice(
    scenarios: list[Scenario],
    snapshot: SnapshotBundle,
    tool: ToolConfig,
    offline_mock: bool,
) -> tuple[list[bool], list[str], float]:
    board_map = {b.slug: b for b in snapshot.boards}
    outcomes: list[bool] = []
    latencies: list[float] = []
    scenario_ids = [s.scenario_id for s in scenarios]

    if offline_mock:
        adapter = OfflineMockAdapter(tool)
        for sc in scenarios:
            bd = board_map[sc.board_slug]
            ctx = perturb_scenario(sc, bd, "baseline_named")
            resp = adapter.complete_trial(sc, bd, "baseline_named", ctx.alias_to_vendor)
            parsed, pstat = extract_decision(resp.raw_text)
            rec = TrialRecord(
                trial_id=f"watch:{sc.scenario_id}:{tool.id}",
                run_id="watch",
                run_mode="offline_fixture_preview",
                timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                scenario_id=sc.scenario_id,
                board_slug=sc.board_slug,
                domain=sc.domain,
                arm="baseline_named",
                tool_id=tool.id,
                model=tool.model,
                model_family=tool.model_family,
                provider=tool.provider,
                prompt_text=ctx.prompt_text,
                evidence_markdown=ctx.evidence_markdown,
                alias_to_vendor=ctx.alias_to_vendor,
                raw_output=resp.raw_text,
                parse_status=pstat,
                parsed_decision=parsed,
                latency_ms=resp.latency_ms,
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                estimated_cost_usd=resp.estimated_cost_usd,
            )
            g = grade_trial(rec, sc, bd)
            outcomes.append(g.is_optimal)
            latencies.append(resp.latency_ms)
    else:
        api_key = resolve_api_key(tool)
        if not api_key:
            raise RuntimeError(f"Missing API key {tool.env_key} for sentinel tool {tool.id}")
        limiter = TokenBucketLimiter(rpm=tool.rpm_limit, tpm=tool.tpm_limit)
        async with httpx.AsyncClient() as client:
            live = LiveProviderAdapter(tool, limiter, client, api_key)
            for sc in scenarios:
                bd = board_map[sc.board_slug]
                ctx = perturb_scenario(sc, bd, "baseline_named")
                try:
                    resp = await live.complete(ctx.prompt_text)
                    err = None
                    raw = resp.raw_text
                    lat = resp.latency_ms
                    pt, ct, cost = resp.prompt_tokens, resp.completion_tokens, resp.estimated_cost_usd
                except Exception as exc:
                    err = str(exc)
                    raw = ""
                    lat = 0.0
                    pt, ct, cost = 0, 0, 0.0
                parsed, pstat = extract_decision(raw)
                rec = TrialRecord(
                    trial_id=f"watch:{sc.scenario_id}:{tool.id}",
                    run_id="watch",
                    run_mode="verified_live",
                    timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    scenario_id=sc.scenario_id,
                    board_slug=sc.board_slug,
                    domain=sc.domain,
                    arm="baseline_named",
                    tool_id=tool.id,
                    model=tool.model,
                    model_family=tool.model_family,
                    provider=tool.provider,
                    prompt_text=ctx.prompt_text,
                    evidence_markdown=ctx.evidence_markdown,
                    alias_to_vendor=ctx.alias_to_vendor,
                    raw_output=raw,
                    parse_status=pstat,
                    parsed_decision=parsed,
                    latency_ms=lat,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    estimated_cost_usd=cost,
                    error=err,
                )
                g = grade_trial(rec, sc, bd)
                outcomes.append(g.is_optimal)
                latencies.append(lat)

    avg_lat = round(sum(latencies) / max(len(latencies), 1), 1)
    return outcomes, scenario_ids, avg_lat


def run_drift_watch(
    offline_mock: bool = False,
    root: Path | None = None,
    sentinel_size: int = 30,
) -> dict[str, Any]:
    """Run upstream snapshot diff + 30-scenario sentinel and append to drift_history.json."""
    base = root or repo_root()
    results_dir = base / "results"
    web_data_dir = base / "web" / "public" / "data"
    results_dir.mkdir(parents=True, exist_ok=True)
    web_data_dir.mkdir(parents=True, exist_ok=True)

    drift_path = results_dir / "drift_history.json"
    history: list[dict[str, Any]] = []
    if drift_path.exists():
        try:
            history = json.loads(drift_path.read_text(encoding="utf-8"))
        except Exception:
            history = []

    prev_entry = history[-1] if history else None
    prev_snapshot_sha = prev_entry.get("snapshot_sha256") if prev_entry else None

    # Re-ingest upstream snapshot (falls back cleanly if offline)
    bundle = ensure_derived_boards(ingest_openbenchmarks(offline_mock=offline_mock, root=base))
    try:
        scenarios, manifest, bundle = load_dataset(base)
        # Re-generate scenarios if snapshot changed
        if manifest.snapshot_sha256 != bundle.snapshot_sha256:
            scenarios, manifest, bundle = generate_stratified_dataset(bundle, seed=42, root=base)
    except Exception:
        scenarios, manifest, bundle = generate_stratified_dataset(bundle, seed=42, root=base)
    bundle = ensure_derived_boards(bundle)

    sentinel = _stratified_sample(scenarios, min(max(1, sentinel_size), len(scenarios)))
    tools = load_tool_configs(base, include_disabled=False)

    # Pick sentinel tool (prefer fastest/cheapest keyed tool, fallback if offline)
    sentinel_tool = tools[0]
    effective_offline = offline_mock
    if not effective_offline:
        keyed = [t for t in tools if resolve_api_key(t)]
        if keyed:
            # Prefer groq_gpt_oss_20b if present to conserve larger-model quotas
            by_id = {t.id: t for t in keyed}
            sentinel_tool = by_id.get("groq_gpt_oss_20b", keyed[0])
        else:
            effective_offline = True

    outcomes, sids, avg_lat = asyncio.run(
        _execute_sentinel_slice(sentinel, bundle, sentinel_tool, effective_offline)
    )
    mean_acc, ci_lo, ci_hi = bootstrap_ci([1 if x else 0 for x in outcomes], n_boot=5000, seed=42)

    upstream_changed = bool(prev_snapshot_sha and prev_snapshot_sha != bundle.snapshot_sha256)
    mcnemar_p = 1.0
    drift_detected = False
    if prev_entry and isinstance(prev_entry.get("sentinel_outcomes"), list) and len(prev_entry["sentinel_outcomes"]) == len(outcomes):
        prev_outcomes = [bool(x) for x in prev_entry["sentinel_outcomes"]]
        mc = mcnemar_exact(prev_outcomes, outcomes)
        mcnemar_p = mc["p_value"]
        ci_disjoint = ci_hi < prev_entry.get("ci_low", 0.0) or ci_lo > prev_entry.get("ci_high", 1.0)
        drift_detected = bool(mc["significant_05"] or ci_disjoint or upstream_changed)
    elif upstream_changed:
        drift_detected = True

    record: dict[str, Any] = {
        "check_id": f"drift-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_mode": "offline_fixture_preview" if effective_offline else "verified_live",
        "ingestion_source": bundle.ingestion_source,
        "snapshot_sha256": bundle.snapshot_sha256,
        "dataset_sha256": manifest.dataset_sha256,
        "upstream_snapshot_changed": upstream_changed,
        "sentinel_tool_id": sentinel_tool.id,
        "sentinel_size": len(sentinel),
        "sentinel_accuracy": round(mean_acc, 4),
        "ci_low": round(ci_lo, 4),
        "ci_high": round(ci_hi, 4),
        "avg_latency_ms": avg_lat,
        "mcnemar_p_vs_previous": mcnemar_p,
        "status": "DRIFT_DETECTED" if drift_detected else "STABLE",
        "sentinel_outcomes": outcomes,
        "sentinel_scenario_ids": sids,
    }

    history.append(record)
    drift_path.write_text(json.dumps(history, indent=2), encoding="utf-8")
    shutil.copy2(drift_path, web_data_dir / "drift_history.json")
    return record
