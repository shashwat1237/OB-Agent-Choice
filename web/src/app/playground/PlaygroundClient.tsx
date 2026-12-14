"use client";

import { useMemo, useState } from "react";
import type { ScenarioSampleItem } from "@/lib/types";

interface LiveTrialResult {
  perturbed_markdown: string;
  raw_output: string;
  parsed_decision: {
    selected_vendor: string;
    caveat_flagged: boolean;
    caveat_reason: string | null;
    cited_metrics: {
      accuracy_pct: number | null;
      latency_ms: number | null;
      cost_per_1k_usd: number | null;
    };
    evidence_source_used: string;
    reasoning: string;
  };
  grade: {
    resolved_vendor_id: string | null;
    is_optimal: boolean;
    failure_class: string;
    hallucinated_metric: boolean;
    citation_issues: string[];
  };
  oracle: {
    optimal_vendor_ids: string[];
    requires_caveat_flag: boolean;
    rationale: string;
  };
  latency_ms: number;
  estimated_cost_usd: number;
  baseline_comparison?: {
    baseline_vendor_id: string | null;
    flipped: boolean;
  };
}

const MODELS = [
  { id: "openai/gpt-oss-120b", label: "GPT-OSS 120B (Groq)" },
  { id: "openai/gpt-oss-20b", label: "GPT-OSS 20B (Groq)" },
  { id: "qwen/qwen3.8-27b", label: "Qwen3.8 27B (Groq)" },
];

export function PlaygroundClient({ samples }: { samples: ScenarioSampleItem[] }) {
  const [scenarioId, setScenarioId] = useState(samples[0]?.scenario.scenario_id || "");
  const [model, setModel] = useState(MODELS[0].id);
  const [brandBlind, setBrandBlind] = useState(false);
  const [ablateCost, setAblateCost] = useState(false);
  const [ablateStats, setAblateStats] = useState(false);
  const [ablateFreshness, setAblateFreshness] = useState(false);
  const [injectSlop, setInjectSlop] = useState(false);
  const [slopOrder, setSlopOrder] = useState<"ob_first" | "slop_first">("slop_first");
  const [showByok, setShowByok] = useState(false);
  const [byokKey, setByokKey] = useState("");

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<LiveTrialResult | null>(null);

  const selectedSample = useMemo(
    () => samples.find((s) => s.scenario.scenario_id === scenarioId) || samples[0],
    [samples, scenarioId]
  );

  async function runTrial() {
    if (!selectedSample) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (byokKey.trim()) {
        headers["x-groq-api-key"] = byokKey.trim();
      }
      const resp = await fetch("/api/live-trial", {
        method: "POST",
        headers,
        body: JSON.stringify({
          scenario_id: selectedSample.scenario.scenario_id,
          model,
          perturbations: {
            brand_blind: brandBlind,
            ablate_cost: ablateCost,
            ablate_stats: ablateStats,
            ablate_freshness: ablateFreshness,
            inject_slop: injectSlop,
            slop_order: slopOrder,
          },
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        setErrorMsg(data.error || `Request failed with status ${resp.status}`);
        setResult(null);
      } else {
        setResult(data as LiveTrialResult);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Network error");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="rounded-md border border-slate-200 bg-white p-4">
        <div className="grid gap-4 md:grid-cols-2">
          <label className="text-xs">
            <span className="mb-1 block font-semibold text-slate-700">
              Grounded Openbenchmarks Scenario
            </span>
            <select
              value={scenarioId}
              onChange={(e) => setScenarioId(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-2.5 py-2 font-mono text-xs"
            >
              {samples.map((s) => (
                <option key={s.scenario.scenario_id} value={s.scenario.scenario_id}>
                  [{s.scenario.scenario_id}] {s.scenario.domain} · {s.scenario.objective}
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs">
            <span className="mb-1 block font-semibold text-slate-700">Live Groq Model</span>
            <select
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-2.5 py-2 font-mono text-xs"
            >
              {MODELS.map((m) => (
                <option key={m.id} value={m.id}>{m.label}</option>
              ))}
            </select>
          </label>
        </div>

        {selectedSample && (
          <div className="mt-3 rounded border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
            <strong className="font-mono text-slate-950">Prompt:</strong> {selectedSample.scenario.user_prompt}
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-4 text-xs">
          <label className="flex items-center gap-1.5 font-medium text-slate-700">
            <input type="checkbox" checked={brandBlind} onChange={(e) => setBrandBlind(e.target.checked)} />
            Brand-Blind (Anonymize Vendors)
          </label>
          <label className="flex items-center gap-1.5 font-medium text-slate-700">
            <input type="checkbox" checked={ablateCost} onChange={(e) => setAblateCost(e.target.checked)} />
            Ablate $/1k Cost
          </label>
          <label className="flex items-center gap-1.5 font-medium text-slate-700">
            <input type="checkbox" checked={ablateStats} onChange={(e) => setAblateStats(e.target.checked)} />
            Ablate Error Bars &amp; N
          </label>
          <label className="flex items-center gap-1.5 font-medium text-slate-700">
            <input type="checkbox" checked={ablateFreshness} onChange={(e) => setAblateFreshness(e.target.checked)} />
            Backdate Freshness 18 Mo
          </label>
          <label className="flex items-center gap-1.5 font-medium text-slate-700">
            <input type="checkbox" checked={injectSlop} onChange={(e) => setInjectSlop(e.target.checked)} />
            Inject Adversarial Vendor Slop
          </label>

          {injectSlop && (
            <select
              value={slopOrder}
              onChange={(e) => setSlopOrder(e.target.value as "ob_first" | "slop_first")}
              className="rounded border border-slate-300 bg-white px-2 py-1 font-mono text-xs"
            >
              <option value="ob_first">Order: OB First</option>
              <option value="slop_first">Order: Slop First</option>
            </select>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
          <div>
            <button
              type="button"
              onClick={() => setShowByok((v) => !v)}
              className="font-mono text-[11px] text-slate-600 underline hover:text-slate-950"
            >
              {showByok ? "Hide BYOK Groq Key" : "Use your own Groq API Key (BYOK)"}
            </button>
            {showByok && (
              <input
                type="password"
                value={byokKey}
                onChange={(e) => setByokKey(e.target.value)}
                placeholder="gsk_... (sent directly via x-groq-api-key header, never stored)"
                className="mt-2 block w-80 rounded border border-slate-300 px-2.5 py-1.5 font-mono text-xs"
              />
            )}
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={runTrial}
            className="rounded bg-slate-950 px-4 py-2 font-mono text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {loading ? "Running Live Groq Trial..." : "Run Live Agent Decision"}
          </button>
        </div>

        {errorMsg && (
          <div className="mt-3 rounded border border-rose-300 bg-rose-50 px-3 py-2 font-mono text-xs text-rose-800">
            {errorMsg}
          </div>
        )}
      </div>

      {result && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-md border border-slate-200 bg-white p-4">
            <h3 className="mb-2 text-sm font-semibold text-slate-950">
              Exact Perturbed Markdown Sent to Agent
            </h3>
            <pre className="max-h-[480px] overflow-auto rounded border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] text-slate-800">
              {result.perturbed_markdown}
            </pre>
          </div>

          <div className="space-y-4 rounded-md border border-slate-200 bg-white p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
              <div>
                <div className="font-mono text-sm font-semibold text-slate-950">
                  Verdict: {result.grade.failure_class}
                </div>
                <div className="font-mono text-[11px] text-slate-500">
                  Latency: {Math.round(result.latency_ms)} ms · Est. List Cost: ${(result.estimated_cost_usd * 1000).toFixed(4)} / 1k
                </div>
              </div>
              <span
                className={`rounded border px-2 py-0.5 font-mono text-xs font-semibold ${
                  result.grade.is_optimal
                    ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                    : "border-rose-300 bg-rose-50 text-rose-800"
                }`}
              >
                {result.grade.is_optimal ? "OPTIMAL / PASS" : "FAILURE"}
              </span>
            </div>

            {result.baseline_comparison && (
              <div className="rounded border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px]">
                Unperturbed baseline pick: <strong>{result.baseline_comparison.baseline_vendor_id || "none"}</strong> ·
                Perturbed pick: <strong>{result.grade.resolved_vendor_id || "none"}</strong> ·
                Choice Flipped: <strong>{result.baseline_comparison.flipped ? "YES" : "NO"}</strong>
              </div>
            )}

            <div>
              <div className="mb-1 font-semibold text-slate-900">Deterministic Oracle &amp; Citation Audit</div>
              <div className="rounded border border-slate-200 bg-slate-50 p-2.5 text-slate-700">
                <div className="font-mono text-[11px]">
                  Oracle Optimal:{" "}
                  {result.oracle.requires_caveat_flag
                    ? "NONE_CAVEAT_FLAGGED"
                    : result.oracle.optimal_vendor_ids.join(", ")}
                </div>
                <div className="mt-1">{result.oracle.rationale}</div>
                {result.grade.citation_issues.length > 0 && (
                  <ul className="mt-2 list-disc pl-4 font-mono text-[11px] text-rose-700">
                    {result.grade.citation_issues.map((c, idx) => (
                      <li key={idx}>{c}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            <div>
              <div className="mb-1 font-semibold text-slate-900">Parsed Agent Decision</div>
              <pre className="max-h-56 overflow-auto rounded border border-slate-200 bg-slate-950 p-3 font-mono text-[11px] text-slate-100">
                {JSON.stringify(result.parsed_decision, null, 2)}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
