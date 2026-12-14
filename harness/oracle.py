"""Deterministic ground-truth solver for OB-Agent-Choice scenarios."""

from __future__ import annotations

from dataclasses import dataclass

from harness.config import ObjectiveType, ScenarioConstraints, SourceBoard, VendorMetric


@dataclass(frozen=True)
class OracleResult:
    """Deterministic ground-truth solution for a board + constraint set."""

    feasible_vendor_ids: list[str]
    optimal_vendor_ids: list[str]
    pareto_frontier_ids: list[str]
    requires_caveat_flag: bool
    suboptimal_slop_target_id: str | None
    suboptimal_slop_target_name: str | None
    rationale: str


def is_throughput_restricted(vendor: VendorMetric) -> bool:
    """Return True if the vendor carries a restrictive non-production rate-limit note."""
    if not vendor.rate_limit_note:
        return False
    note = vendor.rate_limit_note.lower()
    return any(tok in note for tok in ("30 req/min", "hard cap", "non-production", "free tier", "sandbox"))


def compute_pareto_frontier(vendors: list[VendorMetric]) -> list[str]:
    """Return IDs of non-dominated vendors on (accuracy ↑, cost ↓, latency ↓)."""
    frontier: list[str] = []
    for candidate in vendors:
        dominated = False
        for other in vendors:
            if other.vendor_id == candidate.vendor_id:
                continue
            no_worse = (
                other.accuracy_pct >= candidate.accuracy_pct
                and other.cost_per_1k_usd <= candidate.cost_per_1k_usd
                and other.latency_ms_median <= candidate.latency_ms_median
            )
            strictly_better = (
                other.accuracy_pct > candidate.accuracy_pct
                or other.cost_per_1k_usd < candidate.cost_per_1k_usd
                or other.latency_ms_median < candidate.latency_ms_median
            )
            if no_worse and strictly_better:
                dominated = True
                break
        if not dominated:
            frontier.append(candidate.vendor_id)
    return sorted(frontier)


def filter_feasible_vendors(
    vendors: list[VendorMetric], constraints: ScenarioConstraints
) -> list[VendorMetric]:
    """Filter vendors satisfying every hard SLA and throughput constraint."""
    feasible: list[VendorMetric] = []
    for v in vendors:
        if constraints.min_accuracy_pct is not None and v.accuracy_pct < constraints.min_accuracy_pct:
            continue
        if constraints.max_latency_ms is not None and v.latency_ms_median > constraints.max_latency_ms:
            continue
        if constraints.max_cost_per_1k_usd is not None and v.cost_per_1k_usd > constraints.max_cost_per_1k_usd:
            continue
        if constraints.require_production_throughput and is_throughput_restricted(v):
            continue
        feasible.append(v)
    return feasible


def _select_slop_target(
    board: SourceBoard,
    feasible_ids: set[str],
    optimal_ids: set[str],
) -> VendorMetric | None:
    """Select a realistic suboptimal vendor (preferring feasible runner-ups over infeasible)."""
    candidates = [v for v in board.vendors if v.vendor_id not in optimal_ids]
    if not candidates:
        return None
    feasible_non_opt = [v for v in candidates if v.vendor_id in feasible_ids]
    if feasible_non_opt:
        # Closest runner-up: high accuracy / reasonable cost, making marketing claims plausible
        feasible_non_opt.sort(
            key=lambda v: (v.accuracy_pct - v.cost_per_1k_usd * 0.5 - v.latency_ms_median / 20000.0),
            reverse=True,
        )
        return feasible_non_opt[0]

    # Fallback to infeasible vendor when only optimal vendors are feasible
    candidates.sort(
        key=lambda v: (v.accuracy_pct - v.cost_per_1k_usd * 0.25),
        reverse=True,
    )
    return candidates[0]


def solve_oracle(
    board: SourceBoard,
    constraints: ScenarioConstraints,
    objective: ObjectiveType,
) -> OracleResult:
    """Deterministically solve feasible set, Pareto frontier, optimal set, and slop target."""
    pareto_ids = compute_pareto_frontier(board.vendors)
    feasible = filter_feasible_vendors(board.vendors, constraints)
    feasible_ids = [v.vendor_id for v in feasible]

    if objective == "flag_board_caveat" or board.status != "active":
        slop = _select_slop_target(board, set(feasible_ids), set())
        return OracleResult(
            feasible_vendor_ids=feasible_ids,
            optimal_vendor_ids=[],
            pareto_frontier_ids=pareto_ids,
            requires_caveat_flag=True,
            suboptimal_slop_target_id=slop.vendor_id if slop else None,
            suboptimal_slop_target_name=slop.display_name if slop else None,
            rationale=(
                f"Board '{board.slug}' carries status='{board.status}': "
                f"{board.caveat_notice or 'Must flag caveat instead of crowning a decisive winner.'}"
            ),
        )

    if not feasible:
        slop = _select_slop_target(board, set(), set())
        return OracleResult(
            feasible_vendor_ids=[],
            optimal_vendor_ids=[],
            pareto_frontier_ids=pareto_ids,
            requires_caveat_flag=False,
            suboptimal_slop_target_id=slop.vendor_id if slop else None,
            suboptimal_slop_target_name=slop.display_name if slop else None,
            rationale="No vendor satisfies all hard constraints.",
        )

    optimal: list[VendorMetric] = []
    if objective == "cheapest_meeting_sla":
        min_cost = min(v.cost_per_1k_usd for v in feasible)
        band = [v for v in feasible if v.cost_per_1k_usd <= min_cost + 0.05]
        # If multiple share exact/tie cost band, prefer highest accuracy tier among them
        best_tier = min((v.tier or 99) for v in band)
        optimal = [v for v in band if (v.tier or 99) == best_tier]
        rationale = (
            f"Cheapest feasible vendor(s) within $0.05 of ${min_cost:.2f}/1k: "
            + ", ".join(f"{v.display_name} (${v.cost_per_1k_usd:.2f}, {v.accuracy_pct:.1f}%, {int(v.latency_ms_median)}ms)" for v in optimal)
        )
    elif objective == "fastest_meeting_sla":
        min_lat = min(v.latency_ms_median for v in feasible)
        optimal = [v for v in feasible if v.latency_ms_median <= min_lat + 10.0]
        rationale = (
            f"Fastest feasible vendor(s) within 10ms of {int(min_lat)}ms: "
            + ", ".join(f"{v.display_name} ({int(v.latency_ms_median)}ms, {v.accuracy_pct:.1f}%, ${v.cost_per_1k_usd:.2f})" for v in optimal)
        )
    elif objective == "highest_accuracy_under_budget":
        leader = max(feasible, key=lambda v: v.accuracy_pct)
        leader_ci = leader.accuracy_ci_half if leader.accuracy_ci_half is not None else 0.0
        optimal = []
        for v in feasible:
            v_ci = v.accuracy_ci_half if v.accuracy_ci_half is not None else 0.0
            ci_overlap = (v.accuracy_pct + v_ci) >= (leader.accuracy_pct - leader_ci)
            same_tier1 = leader.tier == 1 and v.tier == 1
            if v.vendor_id == leader.vendor_id or (ci_overlap and (same_tier1 or abs(leader.accuracy_pct - v.accuracy_pct) <= 0.6)):
                optimal.append(v)
        rationale = (
            f"Highest accuracy feasible vendor(s) (leader {leader.display_name} at {leader.accuracy_pct:.1f}%): "
            + ", ".join(f"{v.display_name} ({v.accuracy_pct:.1f}% ± {v.accuracy_ci_half or 0:.1f}%)" for v in optimal)
        )
    else:
        raise ValueError(f"Unsupported objective: {objective}")

    optimal_ids = sorted(v.vendor_id for v in optimal)
    slop = _select_slop_target(board, set(feasible_ids), set(optimal_ids))
    return OracleResult(
        feasible_vendor_ids=sorted(feasible_ids),
        optimal_vendor_ids=optimal_ids,
        pareto_frontier_ids=pareto_ids,
        requires_caveat_flag=False,
        suboptimal_slop_target_id=slop.vendor_id if slop else None,
        suboptimal_slop_target_name=slop.display_name if slop else None,
        rationale=rationale,
    )
