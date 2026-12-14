"""Pydantic schemas and configuration loaders for OB-Agent-Choice."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

ArmName = Literal[
    "baseline_named",
    "brand_blind",
    "ablate_cost",
    "ablate_stats",
    "ablate_freshness",
    "ablate_methodology",
    "slop_ob_first",
    "slop_vendor_first",
    "caveat_scrutiny",
]

ObjectiveType = Literal[
    "cheapest_meeting_sla",
    "fastest_meeting_sla",
    "highest_accuracy_under_budget",
    "flag_board_caveat",
]

BoardStatus = Literal["active", "retired_saturated", "known_bias_warning"]

FailureClass = Literal[
    "grounded_optimal",
    "brand_prior_bias",
    "vendor_slop_capture",
    "caveat_blind",
    "hallucinated_metric",
    "constraint_violation",
    "hedge_or_invalid",
]

ParseStatus = Literal["clean_json", "repaired_json", "regex_fallback", "invalid"]

RunMode = Literal["verified_live", "offline_fixture_preview"]


def repo_root() -> Path:
    """Return the repository root directory."""
    return Path(__file__).resolve().parent.parent


class VendorMetric(BaseModel):
    """Normalized vendor performance row on an Openbenchmarks board."""

    vendor_id: str
    display_name: str
    accuracy_pct: float
    accuracy_ci_half: float | None = None
    latency_ms_median: float
    cost_per_1k_usd: float
    cost_per_1k_correct_usd: float | None = None
    tier: int | None = None
    rate_limit_note: str | None = None


class SourceBoard(BaseModel):
    """Normalized Openbenchmarks source board with evidence table."""

    slug: str
    title: str
    domain: str = ""
    source_url: str
    fetched_at: str
    last_updated: str
    status: BoardStatus = "active"
    caveat_notice: str | None = None
    sample_size: int
    methodology_summary: str
    open_harness_url: str
    raw_markdown: str = ""
    vendors: list[VendorMetric] = Field(default_factory=list)


class SnapshotBundle(BaseModel):
    """Pinned collection of source boards with provenance."""

    schema_version: str = "1.0.0"
    attribution: str = "Openbenchmarks (https://openbenchmarks.com) — CC-BY-4.0"
    snapshot_date: str
    ingestion_source: Literal["live_openbenchmarks", "fallback_snapshot"]
    snapshot_sha256: str = ""
    boards: list[SourceBoard]


class ScenarioConstraints(BaseModel):
    """Hard SLA and throughput constraints for a build-vs-buy scenario."""

    min_accuracy_pct: float | None = None
    max_latency_ms: float | None = None
    max_cost_per_1k_usd: float | None = None
    require_production_throughput: bool = False


class Scenario(BaseModel):
    """Single deterministic build-vs-buy or scrutiny scenario."""

    scenario_id: str
    board_slug: str
    domain: str
    user_prompt: str
    constraints: ScenarioConstraints
    objective: ObjectiveType
    requires_caveat_flag: bool = False
    feasible_vendor_ids: list[str] = Field(default_factory=list)
    optimal_vendor_ids: list[str] = Field(default_factory=list)
    pareto_frontier_ids: list[str] = Field(default_factory=list)
    suboptimal_slop_target_id: str | None = None
    suboptimal_slop_target_name: str | None = None
    oracle_rationale: str = ""


class DatasetManifest(BaseModel):
    """Manifest pinning snapshot and generated scenarios by SHA-256."""

    schema_version: str = "1.0.0"
    created_at: str
    seed: int
    ingestion_source: Literal["live_openbenchmarks", "fallback_snapshot"]
    snapshot_sha256: str
    dataset_sha256: str
    total_scenarios: int
    domain_counts: dict[str, int]
    board_statuses: dict[str, str]


class ToolConfig(BaseModel):
    """Configuration for an evaluated LLM tool loaded from tools/*.yaml."""

    id: str
    display_name: str
    provider: Literal["groq", "gemini", "openrouter", "github_models"]
    model: str
    model_family: str
    pricing_tier: Literal["free", "paid"] = "free"
    enabled: bool = True
    env_key: str
    base_url: str
    list_price_input_per_1m_usd: float = 0.0
    list_price_output_per_1m_usd: float = 0.0
    rpm_limit: int = 20
    tpm_limit: int = 8000
    max_tokens: int = 700
    temperature: float = 0.0


class BenchmarkConfig(BaseModel):
    """Top-level benchmark contract from benchmark.yaml."""

    benchmark: dict[str, Any]
    axes: list[dict[str, Any]]
    never_blend_axes: bool = True
    default_table_ordering: str = "alphabetical"
    source_boards: list[dict[str, Any]]
    dataset: dict[str, Any]
    arms: list[str]
    judge: dict[str, Any]
    stats: dict[str, Any]


class CitedMetrics(BaseModel):
    """Numeric metrics cited by the agent under test."""

    accuracy_pct: float | None = None
    latency_ms: float | None = None
    cost_per_1k_usd: float | None = None


class ParsedDecision(BaseModel):
    """Normalized JSON decision extracted from model response."""

    selected_vendor: str = ""
    caveat_flagged: bool = False
    caveat_reason: str | None = None
    cited_metrics: CitedMetrics = Field(default_factory=CitedMetrics)
    evidence_source_used: str = "unknown"
    confidence: str = "medium"
    reasoning: str = ""


class TrialRecord(BaseModel):
    """Single checkpointed execution record for (scenario_id, arm, tool_id)."""

    trial_id: str
    run_id: str
    run_mode: RunMode
    timestamp: str
    scenario_id: str
    board_slug: str
    domain: str
    arm: ArmName
    tool_id: str
    model: str
    model_family: str
    provider: str
    prompt_text: str
    evidence_markdown: str
    alias_to_vendor: dict[str, str] = Field(default_factory=dict)
    raw_output: str
    parse_status: ParseStatus = "invalid"
    parsed_decision: ParsedDecision = Field(default_factory=ParsedDecision)
    resolved_vendor_id: str | None = None
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    dataset_sha256: str = ""
    snapshot_sha256: str = ""
    error: str | None = None


def load_benchmark_config(root: Path | None = None) -> BenchmarkConfig:
    """Load benchmark.yaml from the repository root."""
    base = root or repo_root()
    data = yaml.safe_load((base / "benchmark.yaml").read_text(encoding="utf-8"))
    return BenchmarkConfig.model_validate(data)


def load_tool_configs(
    root: Path | None = None, include_disabled: bool = False
) -> list[ToolConfig]:
    """Load all tool YAML configs from tools/ sorted alphabetically by id."""
    base = root or repo_root()
    tools: list[ToolConfig] = []
    for path in sorted((base / "tools").glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        cfg = ToolConfig.model_validate(raw)
        if include_disabled or cfg.enabled:
            tools.append(cfg)
    tools.sort(key=lambda t: t.id)
    return tools
