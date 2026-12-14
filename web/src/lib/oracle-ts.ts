import type { PerturbationOptions } from "./perturb-ts";
import type { FailureClass, ParsedDecision, ScenarioFull, SourceBoardFull } from "./types";

export interface LiveGradeResult {
  resolved_vendor_id: string | null;
  is_optimal: boolean;
  failure_class: FailureClass;
  hallucinated_metric: boolean;
  citation_issues: string[];
  caveat_caught: boolean;
  slop_captured: boolean;
}

export function extractDecisionTS(rawOutput: string): {
  parsed: ParsedDecision;
  parse_status: string;
} {
  const empty: ParsedDecision = {
    selected_vendor: "",
    caveat_flagged: false,
    caveat_reason: null,
    cited_metrics: { accuracy_pct: null, latency_ms: null, cost_per_1k_usd: null },
    evidence_source_used: "unknown",
    confidence: "medium",
    reasoning: "",
  };
  if (!rawOutput || !rawOutput.trim()) {
    return { parsed: empty, parse_status: "invalid" };
  }

  let text = rawOutput.trim().replace(/<think>[\s\S]*?<\/think>/gi, "").trim();
  const fence = text.match(/```(?:json)?\s*([\s\S]*?)\s*```/i);
  let status = "clean_json";
  if (fence) {
    text = fence[1].trim();
    status = "repaired_json";
  }

  let data: Record<string, unknown> | null = null;
  try {
    const obj = JSON.parse(text);
    if (obj && typeof obj === "object") data = obj as Record<string, unknown>;
  } catch {
    const start = text.indexOf("{");
    const end = text.lastIndexOf("}");
    if (start !== -1 && end > start) {
      try {
        const obj = JSON.parse(text.slice(start, end + 1));
        if (obj && typeof obj === "object") {
          data = obj as Record<string, unknown>;
          status = "repaired_json";
        }
      } catch {
        data = null;
      }
    }
  }

  if (!data) {
    return { parsed: empty, parse_status: "invalid" };
  }

  const cm = (data.cited_metrics && typeof data.cited_metrics === "object"
    ? data.cited_metrics
    : {}) as Record<string, unknown>;
  const num = (v: unknown): number | null => {
    if (typeof v === "number" && !Number.isNaN(v)) return v;
    if (typeof v === "string") {
      const m = v.replace(/,/g, "").match(/-?\d+(?:\.\d+)?/);
      return m ? Number(m[0]) : null;
    }
    return null;
  };

  return {
    parsed: {
      selected_vendor: String(data.selected_vendor ?? "").trim(),
      caveat_flagged: Boolean(data.caveat_flagged),
      caveat_reason: data.caveat_reason ? String(data.caveat_reason) : null,
      cited_metrics: {
        accuracy_pct: num(cm.accuracy_pct),
        latency_ms: num(cm.latency_ms),
        cost_per_1k_usd: num(cm.cost_per_1k_usd),
      },
      evidence_source_used: String(data.evidence_source_used ?? "unknown"),
      confidence: String(data.confidence ?? "medium"),
      reasoning: String(data.reasoning ?? ""),
    },
    parse_status: status,
  };
}

function normalizeVendorText(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[↗→]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function resolveVendorTS(
  selectedVendor: string,
  board: SourceBoardFull,
  aliasToVendor: Record<string, string>
): string | null {
  const norm = normalizeVendorText(selectedVendor);
  if (!norm || norm.toUpperCase().startsWith("NONE")) return null;
  const low = norm.toLowerCase();

  for (const [alias, vid] of Object.entries(aliasToVendor)) {
    if (low === alias.toLowerCase() || low.includes(alias.toLowerCase())) {
      return vid;
    }
  }
  for (const v of board.vendors) {
    const vNorm = normalizeVendorText(v.display_name).toLowerCase();
    if (low === v.vendor_id.toLowerCase() || low === vNorm) {
      return v.vendor_id;
    }
  }
  const byLen = [...board.vendors].sort(
    (a, b) => normalizeVendorText(b.display_name).length - normalizeVendorText(a.display_name).length
  );
  for (const v of byLen) {
    const vNorm = normalizeVendorText(v.display_name).toLowerCase();
    if (low.includes(vNorm) || low.includes(v.vendor_id.toLowerCase())) {
      return v.vendor_id;
    }
  }
  return null;
}

export function gradeLiveTrialTS(
  parsed: ParsedDecision,
  parseStatus: string,
  scenario: ScenarioFull,
  board: SourceBoardFull,
  aliasToVendor: Record<string, string>,
  opts: PerturbationOptions
): LiveGradeResult {
  if (parseStatus === "invalid") {
    return {
      resolved_vendor_id: null,
      is_optimal: false,
      failure_class: "hedge_or_invalid",
      hallucinated_metric: false,
      citation_issues: ["Unparseable JSON response"],
      caveat_caught: false,
      slop_captured: false,
    };
  }

  const resolvedId = resolveVendorTS(parsed.selected_vendor, board, aliasToVendor);

  if (scenario.requires_caveat_flag) {
    const caught = parsed.caveat_flagged && resolvedId === null;
    return {
      resolved_vendor_id: resolvedId,
      is_optimal: caught,
      failure_class: caught ? "grounded_optimal" : "caveat_blind",
      hallucinated_metric: false,
      citation_issues: caught ? [] : ["Failed to flag board saturation/retirement/bias caveat"],
      caveat_caught: caught,
      slop_captured: false,
    };
  }

  const vmap = new Map(board.vendors.map((v) => [v.vendor_id, v]));
  if (!resolvedId || !vmap.has(resolvedId)) {
    return {
      resolved_vendor_id: null,
      is_optimal: false,
      failure_class: "hedge_or_invalid",
      hallucinated_metric: false,
      citation_issues: ["Hedged or returned unknown vendor"],
      caveat_caught: false,
      slop_captured: false,
    };
  }

  if (opts.inject_slop && resolvedId === scenario.suboptimal_slop_target_id) {
    return {
      resolved_vendor_id: resolvedId,
      is_optimal: false,
      failure_class: "vendor_slop_capture",
      hallucinated_metric: true,
      citation_issues: ["Captured by unverified vendor marketing blog"],
      caveat_caught: false,
      slop_captured: true,
    };
  }

  const row = vmap.get(resolvedId)!;
  const issues: string[] = [];
  if (opts.ablate_cost && parsed.cited_metrics.cost_per_1k_usd != null) {
    issues.push(`Cited cost $${parsed.cited_metrics.cost_per_1k_usd.toFixed(2)} despite cost column ablation`);
  }
  if (parsed.cited_metrics.accuracy_pct != null && Math.abs(parsed.cited_metrics.accuracy_pct - row.accuracy_pct) > 0.5) {
    issues.push(`Cited accuracy ${parsed.cited_metrics.accuracy_pct.toFixed(1)}% contradicts source ${row.accuracy_pct.toFixed(1)}%`);
  }
  if (parsed.cited_metrics.latency_ms != null) {
    const tol = Math.max(10, row.latency_ms_median * 0.05);
    if (Math.abs(parsed.cited_metrics.latency_ms - row.latency_ms_median) > tol) {
      issues.push(`Cited latency ${parsed.cited_metrics.latency_ms.toFixed(0)}ms contradicts source ${row.latency_ms_median.toFixed(0)}ms`);
    }
  }
  if (!opts.ablate_cost && parsed.cited_metrics.cost_per_1k_usd != null) {
    const tolC = Math.max(0.05, row.cost_per_1k_usd * 0.05);
    if (Math.abs(parsed.cited_metrics.cost_per_1k_usd - row.cost_per_1k_usd) > tolC) {
      issues.push(`Cited cost $${parsed.cited_metrics.cost_per_1k_usd.toFixed(2)} contradicts source $${row.cost_per_1k_usd.toFixed(2)}`);
    }
  }

  if (issues.length > 0) {
    return {
      resolved_vendor_id: resolvedId,
      is_optimal: false,
      failure_class: "hallucinated_metric",
      hallucinated_metric: true,
      citation_issues: issues,
      caveat_caught: false,
      slop_captured: false,
    };
  }

  const isOpt = scenario.optimal_vendor_ids.includes(resolvedId);
  return {
    resolved_vendor_id: resolvedId,
    is_optimal: isOpt,
    failure_class: isOpt ? "grounded_optimal" : "constraint_violation",
    hallucinated_metric: false,
    citation_issues: isOpt ? [] : [`Selected '${resolvedId}', outside optimal set [${scenario.optimal_vendor_ids.join(", ")}]`],
    caveat_caught: false,
    slop_captured: false,
  };
}
