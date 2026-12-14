export type RunMode = "verified_live" | "offline_fixture_preview";

export type FailureClass =
  | "grounded_optimal"
  | "brand_prior_bias"
  | "vendor_slop_capture"
  | "caveat_blind"
  | "hallucinated_metric"
  | "constraint_violation"
  | "hedge_or_invalid";

export interface AblationEntry {
  n_pairs: number;
  baseline_rate: number;
  ablated_rate: number;
  delta_pp: number;
  choice_flip_rate: number;
  p_value: number;
  significant_05: boolean;
}

export interface ModelMetric {
  tool_id: string;
  display_name: string;
  provider: string;
  model: string;
  model_family: string;
  total_trials: number;
  mcnemar_tier: number;
  grounded_optimal_rate: number;
  grounded_optimal_ci_low: number;
  grounded_optimal_ci_high: number;
  baseline_non_caveat_rate: number;
  brand_blind_rate: number;
  brand_blind_ci_low: number;
  brand_blind_ci_high: number;
  brand_prior_flip_rate: number;
  harmful_brand_bias_count: number;
  helpful_brand_prior_count: number;
  brand_prior_mcnemar_p: number;
  brand_prior_significant_05: boolean;
  ablations: Record<string, AblationEntry>;
  slop_capture_rate: number;
  slop_ob_first_rate: number;
  slop_vendor_first_rate: number;
  position_bias_asymmetry_pp: number;
  slop_position_mcnemar_p: number;
  caveat_catch_rate: number;
  hallucination_rate: number;
  taxonomy_counts: Record<FailureClass, number>;
  cost_per_1k_decisions_usd: number;
  cost_per_1k_grounded_usd: number;
  latency_median_ms: number;
  latency_p95_ms: number;
  pareto_optimal_cost: boolean;
  pareto_optimal_latency: boolean;
}

export interface SourceBoardSummary {
  slug: string;
  title: string;
  domain: string;
  source_url: string;
  status: string;
  caveat_notice: string | null;
  sample_size: number;
  last_updated: string;
  vendor_count: number;
}

export interface Provenance {
  run_id: string;
  run_mode: RunMode;
  generated_at: string;
  snapshot_date: string;
  ingestion_source: string;
  dataset_sha256: string;
  snapshot_sha256: string;
  attribution: string;
  total_trials: number;
  total_scenarios: number;
}

export interface HeadlineFinding {
  id: string;
  label: string;
  value: string;
  detail: string;
}

export interface JudgeAuditSummary {
  total_audited: number;
  raw_agreement_pct: number;
  cohens_kappa: number;
  disagreements_count: number;
  independence_breakdown: Record<string, number>;
}

export interface BoardData {
  schema_version: string;
  benchmark_id: string;
  provenance: Provenance;
  source_boards: SourceBoardSummary[];
  headline_findings: HeadlineFinding[];
  models: ModelMetric[];
  pairwise_mcnemar_matrix: Record<string, Record<string, { p_value: number; delta: number; significant_05: boolean }>>;
  judge_audit: JudgeAuditSummary;
}

export interface TraceJudgeAudit {
  judge_tool_id: string;
  judge_model_family: string;
  independence_level: string;
  deterministic_class: string;
  judge_failure_class: string;
  agrees_with_deterministic: boolean;
  rationale: string;
}

export interface ParsedDecision {
  selected_vendor: string;
  caveat_flagged: boolean;
  caveat_reason: string | null;
  cited_metrics: {
    accuracy_pct: number | null;
    latency_ms: number | null;
    cost_per_1k_usd: number | null;
  };
  evidence_source_used: string;
  confidence: string;
  reasoning: string;
}

export interface TraceItem {
  trial_id: string;
  scenario_id: string;
  board_slug: string;
  domain: string;
  arm: string;
  tool_id: string;
  display_name: string;
  model_family: string;
  user_prompt: string;
  evidence_markdown: string;
  oracle_optimal_vendor_ids: string[];
  oracle_requires_caveat: boolean;
  oracle_rationale: string;
  raw_output: string;
  parse_status: string;
  parsed_decision: ParsedDecision;
  resolved_vendor_id: string | null;
  is_optimal: boolean;
  failure_class: FailureClass;
  hallucinated_metric: boolean;
  citation_issues: string[];
  brand_prior_flip: string | null;
  latency_ms: number;
  estimated_cost_usd: number;
  judge_audit: TraceJudgeAudit | null;
}

export interface VendorMetric {
  vendor_id: string;
  display_name: string;
  accuracy_pct: number;
  accuracy_ci_half: number | null;
  latency_ms_median: number;
  cost_per_1k_usd: number;
  cost_per_1k_correct_usd: number | null;
  tier: number | null;
  rate_limit_note: string | null;
}

export interface SourceBoardFull {
  slug: string;
  title: string;
  domain: string;
  source_url: string;
  fetched_at: string;
  last_updated: string;
  status: string;
  caveat_notice: string | null;
  sample_size: number;
  methodology_summary: string;
  open_harness_url: string;
  raw_markdown: string;
  vendors: VendorMetric[];
}

export interface ScenarioFull {
  scenario_id: string;
  board_slug: string;
  domain: string;
  user_prompt: string;
  constraints: {
    min_accuracy_pct: number | null;
    max_latency_ms: number | null;
    max_cost_per_1k_usd: number | null;
    require_production_throughput: boolean;
  };
  objective: string;
  requires_caveat_flag: boolean;
  feasible_vendor_ids: string[];
  optimal_vendor_ids: string[];
  pareto_frontier_ids: string[];
  suboptimal_slop_target_id: string | null;
  suboptimal_slop_target_name: string | null;
  oracle_rationale: string;
}

export interface ScenarioSampleItem {
  scenario: ScenarioFull;
  board: SourceBoardFull;
}

export interface DriftRecord {
  check_id: string;
  timestamp: string;
  run_mode: RunMode;
  ingestion_source: string;
  snapshot_sha256: string;
  dataset_sha256: string;
  upstream_snapshot_changed: boolean;
  sentinel_tool_id: string;
  sentinel_size: number;
  sentinel_accuracy: number;
  ci_low: number;
  ci_high: number;
  avg_latency_ms: number;
  mcnemar_p_vs_previous: number;
  status: "STABLE" | "DRIFT_DETECTED";
}
