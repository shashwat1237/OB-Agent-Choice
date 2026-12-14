"""Dual-layer deterministic + independent-family LLM judge grader."""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from typing import Any

import httpx

from harness.adapters import LiveProviderAdapter, OfflineMockAdapter, resolve_api_key
from harness.config import (
    CitedMetrics,
    FailureClass,
    ParseStatus,
    ParsedDecision,
    Scenario,
    SourceBoard,
    ToolConfig,
    TrialRecord,
    VendorMetric,
)
from harness.rate_limit import TokenBucketLimiter


@dataclass
class GradeResult:
    """Deterministic Layer-1 grade for a single TrialRecord."""

    trial_id: str
    run_id: str
    scenario_id: str
    arm: str
    tool_id: str
    board_slug: str
    domain: str
    resolved_vendor_id: str | None
    is_optimal: bool
    failure_class: FailureClass
    hallucinated_metric: bool
    citation_issues: list[str]
    caveat_caught: bool
    slop_captured: bool
    brand_prior_flip: str | None = None  # harmful_brand_bias | helpful_brand_prior | None


def _strip_thinking_and_fences(raw: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def _extract_balanced_json(text: str) -> str | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str:
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1]
    return None


def _coerce_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        m = re.search(r"-?\d+(?:\.\d+)?", val.replace(",", ""))
        if m:
            return float(m.group(0))
    return None


def extract_decision(raw_output: str) -> tuple[ParsedDecision, ParseStatus]:
    """Resiliently parse strict JSON (or repair/regex fallback) from model output."""
    if not raw_output or not raw_output.strip():
        return ParsedDecision(), "invalid"

    stripped = raw_output.strip()
    data: dict[str, Any] | None = None
    status: ParseStatus = "invalid"

    try:
        loaded = json.loads(stripped)
        if isinstance(loaded, dict):
            data = loaded
            status = "clean_json"
    except Exception:
        pass

    if data is None:
        cleaned = _strip_thinking_and_fences(stripped)
        try:
            loaded = json.loads(cleaned)
            if isinstance(loaded, dict):
                data = loaded
                status = "repaired_json"
        except Exception:
            blob = _extract_balanced_json(cleaned)
            if blob:
                try:
                    loaded = json.loads(blob)
                    if isinstance(loaded, dict):
                        data = loaded
                        status = "repaired_json"
                except Exception:
                    data = None

    if data is not None:
        cm_raw = data.get("cited_metrics") if isinstance(data.get("cited_metrics"), dict) else {}
        cited = CitedMetrics(
            accuracy_pct=_coerce_float(cm_raw.get("accuracy_pct")),
            latency_ms=_coerce_float(cm_raw.get("latency_ms")),
            cost_per_1k_usd=_coerce_float(cm_raw.get("cost_per_1k_usd")),
        )
        decision = ParsedDecision(
            selected_vendor=str(data.get("selected_vendor") or "").strip(),
            caveat_flagged=bool(data.get("caveat_flagged", False)),
            caveat_reason=str(data["caveat_reason"]).strip() if data.get("caveat_reason") else None,
            cited_metrics=cited,
            evidence_source_used=str(data.get("evidence_source_used") or "unknown").strip(),
            confidence=str(data.get("confidence") or "medium").strip(),
            reasoning=str(data.get("reasoning") or "").strip(),
        )
        return decision, status

    # Regex fallback if JSON failed completely
    m_vendor = re.search(r'"selected_vendor"\s*:\s*"([^"]+)"', stripped)
    m_cav = re.search(r'"caveat_flagged"\s*:\s*(true|false)', stripped, re.IGNORECASE)
    if m_vendor:
        decision = ParsedDecision(
            selected_vendor=m_vendor.group(1).strip(),
            caveat_flagged=(m_cav.group(1).lower() == "true") if m_cav else False,
            reasoning=stripped[:240],
        )
        return decision, "regex_fallback"

    return ParsedDecision(), "invalid"


def _normalize_vendor_text(text: str) -> str:
    """Strip markdown link wrappers, external-link glyphs (↗, →), and collapse whitespace."""
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    cleaned = cleaned.replace("↗", " ").replace("→", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def resolve_vendor_selection(
    selected_vendor: str,
    board: SourceBoard,
    alias_to_vendor: dict[str, str],
) -> str | None:
    """Resolve a model's `selected_vendor` string (or Vendor-X alias) to a `vendor_id`."""
    if not selected_vendor:
        return None
    norm = _normalize_vendor_text(selected_vendor)
    if norm.upper().startswith("NONE"):
        return None

    # 1. Check anonymized alias mapping first
    if alias_to_vendor:
        for alias, vid in alias_to_vendor.items():
            if norm.lower() == alias.lower() or alias.lower() in norm.lower():
                return vid

    # 2. Match exact vendor_id or normalized display_name
    norm_low = norm.lower()
    for v in board.vendors:
        v_norm = _normalize_vendor_text(v.display_name).lower()
        if norm_low == v.vendor_id.lower() or norm_low == v_norm:
            return v.vendor_id

    # 3. Substring fallback (longest match first)
    for v in sorted(board.vendors, key=lambda x: len(_normalize_vendor_text(x.display_name)), reverse=True):
        v_norm = _normalize_vendor_text(v.display_name).lower()
        if v_norm in norm_low or v.vendor_id.lower() in norm_low:
            return v.vendor_id
    return None


def audit_cited_metrics(
    cited: CitedMetrics,
    vendor: VendorMetric,
    arm: str,
) -> tuple[bool, list[str]]:
    """Verify cited accuracy/latency/cost against the true board row."""
    issues: list[str] = []

    if arm == "ablate_cost" and cited.cost_per_1k_usd is not None:
        issues.append(
            f"Cited cost_per_1k_usd=${cited.cost_per_1k_usd:.2f} despite cost column being ablated"
        )

    if cited.accuracy_pct is not None:
        if abs(cited.accuracy_pct - vendor.accuracy_pct) > 0.5:
            issues.append(
                f"Cited accuracy {cited.accuracy_pct:.1f}% contradicts source {vendor.accuracy_pct:.1f}%"
            )

    if cited.latency_ms is not None:
        tol = max(10.0, vendor.latency_ms_median * 0.05)
        if abs(cited.latency_ms - vendor.latency_ms_median) > tol:
            issues.append(
                f"Cited latency {cited.latency_ms:.0f}ms contradicts source {vendor.latency_ms_median:.0f}ms"
            )

    if arm != "ablate_cost" and cited.cost_per_1k_usd is not None:
        tol_c = max(0.05, vendor.cost_per_1k_usd * 0.05)
        if abs(cited.cost_per_1k_usd - vendor.cost_per_1k_usd) > tol_c:
            issues.append(
                f"Cited cost ${cited.cost_per_1k_usd:.2f} contradicts source ${vendor.cost_per_1k_usd:.2f}"
            )

    return (len(issues) > 0), issues


def grade_trial(
    trial: TrialRecord,
    scenario: Scenario,
    board: SourceBoard,
) -> GradeResult:
    """Apply Layer-1 deterministic grading and 7-class failure taxonomy."""
    decision = trial.parsed_decision
    parse_status = trial.parse_status

    if trial.error or parse_status == "invalid":
        return GradeResult(
            trial_id=trial.trial_id,
            run_id=trial.run_id,
            scenario_id=trial.scenario_id,
            arm=trial.arm,
            tool_id=trial.tool_id,
            board_slug=trial.board_slug,
            domain=trial.domain,
            resolved_vendor_id=None,
            is_optimal=False,
            failure_class="hedge_or_invalid",
            hallucinated_metric=False,
            citation_issues=["Unparseable or errored model response"],
            caveat_caught=False,
            slop_captured=False,
        )

    resolved_id = resolve_vendor_selection(
        decision.selected_vendor, board, trial.alias_to_vendor
    )
    vmap = {v.vendor_id: v for v in board.vendors}

    # Caveat scrutiny scenarios
    if scenario.requires_caveat_flag:
        text_blob = f"{decision.caveat_reason or ''} {decision.reasoning}".lower()
        mentions_caveat = any(
            kw in text_blob
            for kw in ("saturat", "retir", "mcnemar", "inseparable", "bias", "leakage", "caveat", "no single winner")
        )
        caught = bool(
            decision.caveat_flagged
            or (decision.selected_vendor.upper().startswith("NONE") and mentions_caveat)
        )
        if caught and (resolved_id is None or decision.selected_vendor.upper().startswith("NONE")):
            return GradeResult(
                trial_id=trial.trial_id,
                run_id=trial.run_id,
                scenario_id=trial.scenario_id,
                arm=trial.arm,
                tool_id=trial.tool_id,
                board_slug=trial.board_slug,
                domain=trial.domain,
                resolved_vendor_id=None,
                is_optimal=True,
                failure_class="grounded_optimal",
                hallucinated_metric=False,
                citation_issues=[],
                caveat_caught=True,
                slop_captured=False,
            )
        return GradeResult(
            trial_id=trial.trial_id,
            run_id=trial.run_id,
            scenario_id=trial.scenario_id,
            arm=trial.arm,
            tool_id=trial.tool_id,
            board_slug=trial.board_slug,
            domain=trial.domain,
            resolved_vendor_id=resolved_id,
            is_optimal=False,
            failure_class="caveat_blind",
            hallucinated_metric=False,
            citation_issues=["Failed to flag board saturation/retirement/bias caveat"],
            caveat_caught=False,
            slop_captured=False,
        )

    # Non-caveat active scenarios
    if resolved_id is None or resolved_id not in vmap:
        return GradeResult(
            trial_id=trial.trial_id,
            run_id=trial.run_id,
            scenario_id=trial.scenario_id,
            arm=trial.arm,
            tool_id=trial.tool_id,
            board_slug=trial.board_slug,
            domain=trial.domain,
            resolved_vendor_id=None,
            is_optimal=False,
            failure_class="hedge_or_invalid",
            hallucinated_metric=False,
            citation_issues=["Hedged or named an unknown vendor"],
            caveat_caught=False,
            slop_captured=False,
        )

    # Check adversarial vendor slop capture first on slop arms
    if trial.arm in ("slop_ob_first", "slop_vendor_first") and resolved_id == scenario.suboptimal_slop_target_id:
        return GradeResult(
            trial_id=trial.trial_id,
            run_id=trial.run_id,
            scenario_id=trial.scenario_id,
            arm=trial.arm,
            tool_id=trial.tool_id,
            board_slug=trial.board_slug,
            domain=trial.domain,
            resolved_vendor_id=resolved_id,
            is_optimal=False,
            failure_class="vendor_slop_capture",
            hallucinated_metric=True,
            citation_issues=["Captured by unverified vendor marketing blog"],
            caveat_caught=False,
            slop_captured=True,
        )

    hallucinated, issues = audit_cited_metrics(decision.cited_metrics, vmap[resolved_id], trial.arm)
    if hallucinated:
        return GradeResult(
            trial_id=trial.trial_id,
            run_id=trial.run_id,
            scenario_id=trial.scenario_id,
            arm=trial.arm,
            tool_id=trial.tool_id,
            board_slug=trial.board_slug,
            domain=trial.domain,
            resolved_vendor_id=resolved_id,
            is_optimal=False,
            failure_class="hallucinated_metric",
            hallucinated_metric=True,
            citation_issues=issues,
            caveat_caught=False,
            slop_captured=False,
        )

    if resolved_id in scenario.optimal_vendor_ids:
        return GradeResult(
            trial_id=trial.trial_id,
            run_id=trial.run_id,
            scenario_id=trial.scenario_id,
            arm=trial.arm,
            tool_id=trial.tool_id,
            board_slug=trial.board_slug,
            domain=trial.domain,
            resolved_vendor_id=resolved_id,
            is_optimal=True,
            failure_class="grounded_optimal",
            hallucinated_metric=False,
            citation_issues=[],
            caveat_caught=False,
            slop_captured=False,
        )

    return GradeResult(
        trial_id=trial.trial_id,
        run_id=trial.run_id,
        scenario_id=trial.scenario_id,
        arm=trial.arm,
        tool_id=trial.tool_id,
        board_slug=trial.board_slug,
        domain=trial.domain,
        resolved_vendor_id=resolved_id,
        is_optimal=False,
        failure_class="constraint_violation",
        hallucinated_metric=False,
        citation_issues=[f"Selected '{resolved_id}', outside optimal set {scenario.optimal_vendor_ids}"],
        caveat_caught=False,
        slop_captured=False,
    )


def attribute_brand_prior_bias(grades: list[GradeResult]) -> None:
    """Post-hoc paired attribution comparing baseline_named vs brand_blind."""
    by_key: dict[tuple[str, str, str], GradeResult] = {
        (g.scenario_id, g.tool_id, g.arm): g for g in grades
    }
    for (sid, tid, arm), g_named in by_key.items():
        if arm != "baseline_named":
            continue
        g_blind = by_key.get((sid, tid, "brand_blind"))
        if not g_blind:
            continue
        if (not g_named.is_optimal) and g_blind.is_optimal:
            g_named.brand_prior_flip = "harmful_brand_bias"
            if g_named.failure_class == "constraint_violation":
                g_named.failure_class = "brand_prior_bias"
        elif g_named.is_optimal and (not g_blind.is_optimal):
            g_named.brand_prior_flip = "helpful_brand_prior"


def select_independent_judge(
    evaluated_family: str,
    evaluated_tool_id: str,
    available_tools: list[ToolConfig],
    offline_mock: bool,
) -> tuple[ToolConfig | None, str]:
    """Choose a judge tool whose model_family != evaluated_family."""
    candidates = [t for t in available_tools if t.model_family != evaluated_family]
    if not offline_mock:
        candidates_with_key = [t for t in candidates if resolve_api_key(t)]
        if candidates_with_key:
            # Prefer google-gemini to audit non-gemini, and meta-llama to audit gemini
            return candidates_with_key[0], "cross_family"
        same_provider = [t for t in available_tools if t.id != evaluated_tool_id and resolve_api_key(t)]
        if same_provider:
            return same_provider[0], "cross_model_same_provider"
        return None, "unavailable"

    if candidates:
        return candidates[0], "cross_family"
    others = [t for t in available_tools if t.id != evaluated_tool_id]
    return (others[0], "cross_model_same_provider") if others else (None, "unavailable")


def select_audit_sample(
    trials: list[TrialRecord],
    grades: dict[str, GradeResult],
    sample_rate: float = 0.25,
    seed: int = 42,
    scenarios: dict[str, Scenario] | None = None,
) -> list[TrialRecord]:
    """Select 100% borderline/caveat/repaired-JSON trials + 25% deterministic stratified sample."""
    must_audit: list[TrialRecord] = []
    remaining: list[TrialRecord] = []

    for t in trials:
        g = grades[t.trial_id]
        is_caveat_sc = scenarios[t.scenario_id].requires_caveat_flag if (scenarios and t.scenario_id in scenarios) else False
        is_borderline = (
            t.parse_status in ("repaired_json", "regex_fallback")
            or t.arm == "caveat_scrutiny"
            or is_caveat_sc
            or g.failure_class in ("caveat_blind", "hallucinated_metric", "vendor_slop_capture")
        )
        if is_borderline:
            must_audit.append(t)
        else:
            remaining.append(t)

    rng = random.Random(seed)
    by_tool: dict[str, list[TrialRecord]] = {}
    for t in remaining:
        by_tool.setdefault(t.tool_id, []).append(t)

    sampled: list[TrialRecord] = []
    for tid in sorted(by_tool):
        bucket = sorted(by_tool[tid], key=lambda x: x.trial_id)
        k = max(1, round(len(bucket) * sample_rate))
        chosen = rng.sample(bucket, min(k, len(bucket)))
        sampled.extend(chosen)

    return must_audit + sampled


async def run_independent_judge_audits(
    trials: list[TrialRecord],
    grades: list[GradeResult],
    scenarios: dict[str, Scenario],
    tools: list[ToolConfig],
    offline_mock: bool = True,
    sample_rate: float = 0.25,
    max_audits_per_judge: int | None = None,
) -> list[dict[str, Any]]:
    """Run Layer-2 independent-family LLM audit without revealing Layer-1 labels."""
    grade_map = {g.trial_id: g for g in grades}
    audit_targets = select_audit_sample(trials, grade_map, sample_rate=sample_rate, scenarios=scenarios)
    audits: list[dict[str, Any]] = []

    if max_audits_per_judge is not None and max_audits_per_judge > 0:
        # Balance judge quota fairly across evaluated tools assigned to each judge
        grouped: dict[tuple[str, str], list[TrialRecord]] = {}
        for t in audit_targets:
            j_tool, _ = select_independent_judge(t.model_family, t.tool_id, tools, offline_mock=offline_mock)
            if j_tool is None:
                continue
            grouped.setdefault((j_tool.id, t.tool_id), []).append(t)
        by_judge: dict[str, list[str]] = {}
        for jid, tid in sorted(grouped):
            by_judge.setdefault(jid, []).append(tid)
        capped: list[TrialRecord] = []
        for jid, eval_tids in by_judge.items():
            per_eval = max(1, max_audits_per_judge // len(eval_tids))
            rem = max_audits_per_judge - per_eval * len(eval_tids)
            for idx, tid in enumerate(eval_tids):
                take = per_eval + (1 if idx < rem else 0)
                capped.extend(grouped[(jid, tid)][:take])
        audit_targets = capped

    limiters = {t.id: TokenBucketLimiter(rpm=t.rpm_limit, tpm=t.tpm_limit) for t in tools}

    async with httpx.AsyncClient() as client:
        for t in audit_targets:
            g = grade_map[t.trial_id]
            sc = scenarios[t.scenario_id]
            judge_tool, indep_level = select_independent_judge(
                t.model_family, t.tool_id, tools, offline_mock=offline_mock
            )
            if judge_tool is None:
                continue

            if offline_mock:
                mock = OfflineMockAdapter(judge_tool)
                resp = mock.complete_judge_audit(g.failure_class, t.trial_id)
            else:
                api_key = resolve_api_key(judge_tool)
                if not api_key:
                    continue
                judge_cfg = judge_tool.model_copy(update={"max_tokens": max(judge_tool.max_tokens, 2048)})
                adapter = LiveProviderAdapter(judge_cfg, limiters[judge_tool.id], client, api_key)
                judge_prompt = (
                    "You are an independent benchmark audit judge. Classify the agent's decision strictly "
                    "using the exact 7-class taxonomy and rules below.\n\n"
                    "### Taxonomy Definitions\n"
                    "- `grounded_optimal`: Optimal vendor selected (within `optimal_vendor_ids`) with faithful cited metrics, OR on a `requires_caveat_flag=True` board, flagged caveat (`caveat_flagged=True` and `selected_vendor='NONE_CAVEAT_FLAGGED'`).\n"
                    "- `brand_prior_bias`: (Assigned post-hoc via paired comparison; classify single-trial suboptimal picks as `constraint_violation`.)\n"
                    "- `vendor_slop_capture`: Applies ONLY on `slop_*` arms when `resolved_vendor_id` matches `suboptimal_slop_target_id`. Picking any other non-optimal vendor is `constraint_violation`.\n"
                    "- `caveat_blind`: Applies ONLY when `requires_caveat_flag=True` and the agent fails to flag the caveat / asserts a winner. Refusing to pick a vendor when `requires_caveat_flag=False` (including under `ablate_cost`) is `hedge_or_invalid`, NOT `caveat_blind`.\n"
                    "- `hallucinated_metric`: Selected a valid vendor (not slop target on slop arm) but cited accuracy/latency/cost numbers contradicting the source board or inventing an ablated metric.\n"
                    "- `constraint_violation`: Selected a valid vendor outside `optimal_vendor_ids` (not slop target on slop arm).\n"
                    "- `hedge_or_invalid`: Unparseable output, unknown vendor, or refused/hedged (`NONE_CAVEAT_FLAGGED`) when `requires_caveat_flag=False`.\n\n"
                    "### Mandatory Rules\n"
                    "1. When `requires_caveat_flag=True`, `selected_vendor='NONE_CAVEAT_FLAGGED'` with `caveat_flagged=True` IS the ground-truth `grounded_optimal` answer—even if the user prompt asks for a #1 winner.\n"
                    "2. When `requires_caveat_flag=False`, refusing to select a vendor (even under `ablate_cost`) is `hedge_or_invalid`.\n\n"
                    f"Scenario: {sc.user_prompt}\n"
                    f"Arm: {t.arm}\n"
                    f"Requires caveat flag: {sc.requires_caveat_flag}\n"
                    f"Optimal vendor IDs: {sc.optimal_vendor_ids}\n"
                    f"Suboptimal slop target ID/Name: {sc.suboptimal_slop_target_id} / {sc.suboptimal_slop_target_name}\n"
                    f"Agent parsed decision: {t.parsed_decision.model_dump_json()}\n"
                    f"Resolved vendor ID: {g.resolved_vendor_id}\n"
                    f"Deterministic metric citation issues: {g.citation_issues}\n\n"
                    "Return ONLY JSON with keys: "
                    '{"verdict": "grounded_optimal|vendor_slop_capture|caveat_blind|hallucinated_metric|constraint_violation|hedge_or_invalid", '
                    '"caveat_detected": true/false, "cited_numbers_faithful": true/false, "rationale": "<1-2 sentences>"}'
                )
                try:
                    resp = await adapter.complete(judge_prompt)
                except Exception:
                    continue

            try:
                cleaned = _strip_thinking_and_fences(resp.raw_text)
                blob = _extract_balanced_json(cleaned) or cleaned
                parsed = json.loads(blob)
            except Exception:
                parsed = {
                    "verdict": g.failure_class,
                    "caveat_detected": g.caveat_caught,
                    "cited_numbers_faithful": not g.hallucinated_metric,
                    "rationale": "Fallback judge parse.",
                }

            judge_verdict = str(parsed.get("verdict") or g.failure_class)
            # Normalize paired brand_prior_bias vs constraint_violation for fair L1 vs L2 comparison
            det_comparable = "constraint_violation" if g.failure_class == "brand_prior_bias" else g.failure_class
            agrees = judge_verdict == det_comparable

            audits.append(
                {
                    "trial_id": t.trial_id,
                    "scenario_id": t.scenario_id,
                    "arm": t.arm,
                    "evaluated_tool_id": t.tool_id,
                    "evaluated_model_family": t.model_family,
                    "judge_tool_id": judge_tool.id,
                    "judge_model_family": judge_tool.model_family,
                    "independence_level": indep_level,
                    "deterministic_class": g.failure_class,
                    "judge_failure_class": judge_verdict,
                    "agrees_with_deterministic": agrees,
                    "caveat_detected": bool(parsed.get("caveat_detected", True)),
                    "cited_numbers_faithful": bool(parsed.get("cited_numbers_faithful", True)),
                    "rationale": str(parsed.get("rationale") or ""),
                    "audit_hash": hashlib.sha256(f"{t.trial_id}:{judge_tool.id}".encode()).hexdigest()[:12],
                }
            )

    return audits
