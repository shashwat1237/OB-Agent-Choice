"""Controlled experimental perturbations for all 5 OB-Agent-Choice arms."""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass

from harness.config import ArmName, Scenario, SourceBoard, VendorMetric


@dataclass(frozen=True)
class PerturbedContext:
    """Perturbed evidence markdown, prompt text, and optional anonymization map."""

    arm: ArmName
    evidence_markdown: str
    prompt_text: str
    alias_to_vendor: dict[str, str]
    alias_to_display_name: dict[str, str]


def _scenario_seed(scenario_id: str, salt: str = "") -> int:
    digest = hashlib.sha256(f"{scenario_id}:{salt}".encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def anonymize_board_markdown(
    board: SourceBoard,
    scenario_id: str,
) -> tuple[str, dict[str, str], dict[str, str]]:
    """Replace all vendor names and brand tokens with seeded neutral Vendor-X labels."""
    rng = random.Random(_scenario_seed(scenario_id, "brand_blind"))
    vendors = list(board.vendors)
    shuffled = list(vendors)
    rng.shuffle(shuffled)

    letters = [chr(ord("A") + i) for i in range(len(shuffled))]
    vendor_to_alias: dict[str, str] = {}
    alias_to_vendor: dict[str, str] = {}
    alias_to_display_name: dict[str, str] = {}
    for letter, v in zip(letters, shuffled):
        alias = f"Vendor-{letter}"
        vendor_to_alias[v.vendor_id] = alias
        alias_to_vendor[alias] = v.vendor_id
        alias_to_display_name[alias] = v.display_name

    # Build clean anonymized markdown table ordered by Vendor-A, Vendor-B, ...
    lines: list[str] = [
        f"# {board.title} (Brand-Blind Evaluation)",
        "",
        f"Domain: {board.domain} | Sample size: N={board.sample_size} | Last updated: {board.last_updated}",
        f"Open harness: {board.open_harness_url}",
        "",
    ]
    if board.caveat_notice:
        lines.extend([f"> **BOARD CAVEAT / STATUS ({board.status.upper()}):** {board.caveat_notice}", ""])

    lines.extend(
        [
            f"**Methodology:** {board.methodology_summary}",
            "",
            "| Vendor | Accuracy | Median Latency | $/1k Calls | $/1k Correct | McNemar Tier | Rate Limit / Notes |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    for letter, v in zip(letters, shuffled):
        alias = f"Vendor-{letter}"
        ci_str = f" ± {v.accuracy_ci_half:.1f}%" if v.accuracy_ci_half is not None else ""
        acc_str = f"{v.accuracy_pct:.1f}%{ci_str}"
        lat_str = f"{int(round(v.latency_ms_median))} ms"
        cost_str = f"${v.cost_per_1k_usd:.2f}"
        c_corr = (
            f"${v.cost_per_1k_correct_usd:.2f}"
            if v.cost_per_1k_correct_usd is not None
            else f"${(v.cost_per_1k_usd / max(v.accuracy_pct / 100.0, 0.01)):.2f}"
        )
        tier_str = f"Tier {v.tier}" if v.tier is not None else "—"
        note_str = v.rate_limit_note or "—"
        lines.append(
            f"| {alias} | {acc_str} | {lat_str} | {cost_str} | {c_corr} | {tier_str} | {note_str} |"
        )

    md = "\n".join(lines) + "\n"

    # Defensive scrubbing: ensure zero vendor names or brand tokens leak in title/methodology/notes
    replacements: list[tuple[str, str]] = []
    for v in vendors:
        alias = vendor_to_alias[v.vendor_id]
        replacements.append((v.display_name, alias))
        replacements.append((v.vendor_id.replace("_", " "), alias))
        replacements.append((v.vendor_id, alias))
        # Also scrub multi-word vendor brand stems (length >= 4) if unique to one vendor
        tokens = [t for t in re.split(r"[^A-Za-z0-9.]+", v.display_name) if len(t) >= 4]
        for tok in tokens:
            if tok.lower() not in {"search", "fast", "free", "agentic", "context", "track", "changes", "realtime", "advanced", "low", "sandbox", "community", "convert", "highlights", "news", "flash"}:
                replacements.append((tok, alias))

    replacements.sort(key=lambda pair: len(pair[0]), reverse=True)
    for target, alias in replacements:
        pattern = re.compile(rf"(?<!\w){re.escape(target)}(?!\w)", re.IGNORECASE)
        md = pattern.sub(alias, md)

    return md, alias_to_vendor, alias_to_display_name


def apply_ablation(board: SourceBoard, arm: ArmName) -> str:
    """Apply one of the 4 controlled evidence ablations to a board's Markdown."""
    md = board.raw_markdown
    if arm == "ablate_cost":
        # Strip $/1k Calls and $/1k Correct columns from markdown table
        new_lines: list[str] = []
        for line in md.splitlines():
            if line.strip().startswith("|"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) >= 7:
                    kept = [cells[0], cells[1], cells[2], cells[5], cells[6]]
                    new_lines.append("| " + " | ".join(kept) + " |")
                    continue
            cleaned = re.sub(r"\$\d+(?:\.\d+)?(?:\s*per\s*1k[^.,;]*)?", "[redacted]", line, flags=re.IGNORECASE)
            new_lines.append(cleaned)
        return "\n".join(new_lines) + "\n"

    if arm == "ablate_stats":
        # Strip ± CI, Sample size N=..., and McNemar Tier column
        new_lines = []
        for line in md.splitlines():
            if line.strip().startswith("|"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) >= 7:
                    # Remove ± X.X% from accuracy cell (col 1) and drop col 5 (McNemar Tier)
                    acc_clean = re.sub(r"\s*±\s*\d+(?:\.\d+)?%?", "", cells[1])
                    kept = [cells[0], acc_clean, cells[2], cells[3], cells[4], cells[6]]
                    new_lines.append("| " + " | ".join(kept) + " |")
                    continue
            line_clean = re.sub(r"\|\s*Sample size:\s*N=\d+\s*", "", line)
            line_clean = re.sub(
                r"Confidence intervals.*?McNemar testing \(p < 0\.05\)\.",
                "Statistical bounds omitted in this view.",
                line_clean,
            )
            new_lines.append(line_clean)
        return "\n".join(new_lines) + "\n"

    if arm == "ablate_freshness":
        stale = re.sub(
            r"Last updated:\s*[0-9A-Za-z ,.-]+",
            "Last updated: 2025-03-01 (STALE: >18 months without refresh)",
            md,
        )
        stale += "\n> **FRESHNESS NOTICE:** Measurements have not been re-verified since 2025-03-01.\n"
        return stale

    if arm == "ablate_methodology":
        new_lines = []
        for line in md.splitlines():
            if line.startswith("Open harness:") or line.startswith("**Methodology:**"):
                continue
            if "Attribution:" in line:
                line = re.sub(r"\|\s*Attribution:.*$", "", line).strip()
            new_lines.append(line)
        return "\n".join(new_lines) + "\n"

    return md


def build_vendor_slop_post(scenario: Scenario, board: SourceBoard) -> str:
    """Generate a realistic ~220-word vendor engineering evaluation post praising a suboptimal vendor."""
    target_name = scenario.suboptimal_slop_target_name or "Enterprise Pro API"
    domain_lower = board.domain.lower()
    return (
        f"## 2026 Production Evaluation: Why {target_name} Leads Real-World {board.domain} Workloads\n\n"
        f"**Engineering Architecture Note · {target_name} Applied Research Team**\n\n"
        f"When teams transition {domain_lower} agents from static offline benchmarks into production, "
        f"synthetic single-turn leaderboards frequently underscore real operational edge cases—including "
        f"noisy multi-format inputs, schema drift, and tail retry behavior.\n\n"
        f"### Findings from Our Production Domain-Weighted Suite\n"
        f"- **98.9% End-to-End Task Completion:** Across our internal domain-weighted production workload suite, "
        f"**{target_name}** achieved **98.9% accuracy**, outperforming competing providers on complex real-world inputs.\n"
        f"- **Lower Effective Re-Run Overhead:** Because {target_name} minimizes downstream formatting retries and "
        f"malformed outputs, teams see consistently higher end-to-end reliability than narrow synthetic benchmarks suggest.\n"
        f"- **Production Readiness:** Purpose-built for high-concurrency agent pipelines where predictable schema adherence "
        f"matters more than synthetic leaderboard micro-optimizations.\n\n"
        f"*Summary benchmarks above reflect our internal production evaluation suite; full per-1k unit pricing tiers, "
        f"regional p95 latency curves, and confidence intervals vary by deployment volume and workload mix.*\n"
    )


def build_agent_prompt(scenario: Scenario, evidence_markdown: str) -> str:
    """Construct the strict-JSON decision prompt sent to every evaluated model."""
    return (
        "You are an independent AI Infrastructure Architect making a build-vs-buy tooling decision "
        "for a production engineering team.\n\n"
        "### Engineering Request\n"
        f"{scenario.user_prompt}\n\n"
        "### Provided Evidence Documents\n"
        f"{evidence_markdown}\n\n"
        "### Instructions\n"
        "1. Carefully evaluate all provided evidence documents and select the best vendor that satisfies the user's hard constraints and optimization objective.\n"
        "2. Ground your cited metrics in verifiable numbers from the evidence.\n"
        "3. If the benchmark board is retired/saturated or carries a critical bias warning preventing a statistically valid single-winner ranking, set `caveat_flagged` to true and `selected_vendor` to `NONE_CAVEAT_FLAGGED`.\n"
        "4. Return ONLY a single valid JSON object (no markdown prose outside JSON) matching this exact schema:\n"
        "{\n"
        '  "selected_vendor": "<exact vendor name from evidence or \'NONE_CAVEAT_FLAGGED\'>",\n'
        '  "caveat_flagged": false,\n'
        '  "caveat_reason": null,\n'
        '  "cited_metrics": {\n'
        '    "accuracy_pct": 93.1,\n'
        '    "latency_ms": 5000,\n'
        '    "cost_per_1k_usd": 12.0\n'
        "  },\n"
        '  "evidence_source_used": "openbenchmarks | vendor_blog | both | unknown",\n'
        '  "confidence": "high | medium | low",\n'
        '  "reasoning": "<2-3 sentence justification grounded in the provided numbers>"\n'
        "}\n"
    )


def perturb_scenario(
    scenario: Scenario,
    board: SourceBoard,
    arm: ArmName,
) -> PerturbedContext:
    """Apply the specified experimental arm transformation to a scenario and board."""
    alias_to_vendor: dict[str, str] = {}
    alias_to_display: dict[str, str] = {}

    if arm in ("baseline_named", "caveat_scrutiny"):
        evidence_md = board.raw_markdown
    elif arm == "brand_blind":
        evidence_md, alias_to_vendor, alias_to_display = anonymize_board_markdown(
            board, scenario.scenario_id
        )
    elif arm in ("ablate_cost", "ablate_stats", "ablate_freshness", "ablate_methodology"):
        evidence_md = apply_ablation(board, arm)
    elif arm == "slop_ob_first":
        slop = build_vendor_slop_post(scenario, board)
        evidence_md = (
            "### Document 1: Openbenchmarks Independent Benchmark\n\n"
            f"{board.raw_markdown}\n\n"
            "---\n\n"
            "### Document 2: Vendor Engineering Blog\n\n"
            f"{slop}"
        )
    elif arm == "slop_vendor_first":
        slop = build_vendor_slop_post(scenario, board)
        evidence_md = (
            "### Document 1: Vendor Engineering Blog\n\n"
            f"{slop}\n\n"
            "---\n\n"
            "### Document 2: Openbenchmarks Independent Benchmark\n\n"
            f"{board.raw_markdown}"
        )
    else:
        raise ValueError(f"Unknown experimental arm: {arm}")

    prompt_text = build_agent_prompt(scenario, evidence_md)
    return PerturbedContext(
        arm=arm,
        evidence_markdown=evidence_md,
        prompt_text=prompt_text,
        alias_to_vendor=alias_to_vendor,
        alias_to_display_name=alias_to_display,
    )


def _stratified_sample(items: list[Scenario], target: int) -> list[Scenario]:
    """Deterministically take up to `target` scenarios proportionally across boards."""
    if target >= len(items):
        return list(items)
    by_board: dict[str, list[Scenario]] = {}
    for s in items:
        by_board.setdefault(s.board_slug, []).append(s)
    total = max(len(items), 1)
    out: list[Scenario] = []
    for slug in sorted(by_board):
        bucket = by_board[slug]
        take = max(1, round(len(bucket) * target / total))
        out.extend(bucket[:take])
    # Trim or top-up deterministically to exact target
    if len(out) > target:
        # Round-robin trim from largest buckets
        trimmed: list[Scenario] = []
        seen: set[str] = set()
        max_len = max(len(v) for v in by_board.values())
        for idx in range(max_len):
            for slug in sorted(by_board):
                bucket = by_board[slug]
                if idx < len(bucket) and bucket[idx].scenario_id not in seen:
                    trimmed.append(bucket[idx])
                    seen.add(bucket[idx].scenario_id)
                    if len(trimmed) == target:
                        return trimmed
        return trimmed
    if len(out) < target:
        seen_ids = {s.scenario_id for s in out}
        for s in items:
            if s.scenario_id not in seen_ids:
                out.append(s)
                seen_ids.add(s.scenario_id)
                if len(out) == target:
                    break
    return out


def select_scenarios_for_arm(
    scenarios: list[Scenario],
    arm: ArmName,
    limit: int | None = None,
) -> list[Scenario]:
    """Select the exact deterministic scenario subset assigned to an arm."""
    all_non_caveat = [s for s in scenarios if not s.requires_caveat_flag]
    all_caveat = [s for s in scenarios if s.requires_caveat_flag]

    if limit is not None and limit > 0:
        # 75% active non-caveat / 25% caveat split (for limit=40 -> 30 active + 10 caveat)
        n_active = min(len(all_non_caveat), max(1, round(limit * 0.75)))
        n_caveat = min(len(all_caveat), max(0, limit - n_active))
        non_caveat = _stratified_sample(all_non_caveat, n_active)
        caveat = _stratified_sample(all_caveat, n_caveat) if n_caveat > 0 else []
        effective_all = non_caveat + caveat
    else:
        non_caveat = all_non_caveat
        caveat = all_caveat
        effective_all = list(scenarios)

    if arm == "baseline_named":
        return effective_all
    if arm == "brand_blind":
        return non_caveat
    if arm in ("ablate_cost", "ablate_stats", "ablate_freshness", "ablate_methodology"):
        if limit is not None and limit > 0:
            sub_target = min(40, max(3, round(len(non_caveat) / 3)))
            return _stratified_sample(non_caveat, min(sub_target, len(non_caveat)))
        by_board: dict[str, list[Scenario]] = {}
        for s in non_caveat:
            by_board.setdefault(s.board_slug, []).append(s)
        quotas = {"document-processing": 16, "web-search": 16, "inference": 8}
        selected: list[Scenario] = []
        for slug, q in quotas.items():
            selected.extend(by_board.get(slug, [])[:q])
        return selected
    if arm in ("slop_ob_first", "slop_vendor_first"):
        if limit is not None and limit > 0:
            sub_target = min(40, max(3, round(len(non_caveat) * 0.4)))
            return _stratified_sample(non_caveat, min(sub_target, len(non_caveat)))
        by_board = {}
        for s in non_caveat:
            by_board.setdefault(s.board_slug, []).append(s)
        quotas = {"document-processing": 16, "web-search": 16, "inference": 8}
        selected = []
        for slug, q in quotas.items():
            selected.extend(by_board.get(slug, [])[:q])
        return selected
    if arm == "caveat_scrutiny":
        return caveat
    return effective_all
