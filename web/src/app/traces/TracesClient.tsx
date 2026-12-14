"use client";

import { useMemo, useState } from "react";
import type { TraceItem } from "@/lib/types";

export function TracesClient({ traces }: { traces: TraceItem[] }) {
  const [modelFilter, setModelFilter] = useState("all");
  const [armFilter, setArmFilter] = useState("all");
  const [classFilter, setClassFilter] = useState("all");
  const [domainFilter, setDomainFilter] = useState("all");
  const [onlyDisagreements, setOnlyDisagreements] = useState(false);
  const [selected, setSelected] = useState<TraceItem | null>(traces[0] || null);

  const models = useMemo(
    () => Array.from(new Set(traces.map((t) => t.display_name))).sort(),
    [traces]
  );
  const arms = useMemo(() => Array.from(new Set(traces.map((t) => t.arm))).sort(), [traces]);
  const classes = useMemo(
    () => Array.from(new Set(traces.map((t) => t.failure_class))).sort(),
    [traces]
  );
  const domains = useMemo(
    () => Array.from(new Set(traces.map((t) => t.domain))).sort(),
    [traces]
  );

  const filtered = useMemo(() => {
    return traces.filter((t) => {
      if (modelFilter !== "all" && t.display_name !== modelFilter) return false;
      if (armFilter !== "all" && t.arm !== armFilter) return false;
      if (classFilter !== "all" && t.failure_class !== classFilter) return false;
      if (domainFilter !== "all" && t.domain !== domainFilter) return false;
      if (onlyDisagreements && (!t.judge_audit || t.judge_audit.agrees_with_deterministic)) {
        return false;
      }
      return true;
    });
  }, [traces, modelFilter, armFilter, classFilter, domainFilter, onlyDisagreements]);

  return (
    <div className="space-y-4">
      <div className="grid gap-3 rounded-md border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-5">
        <label className="text-xs">
          <span className="mb-1 block font-medium text-slate-600">Model</span>
          <select
            value={modelFilter}
            onChange={(e) => setModelFilter(e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono text-xs"
          >
            <option value="all">All Models</option>
            {models.map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </label>

        <label className="text-xs">
          <span className="mb-1 block font-medium text-slate-600">Experimental Arm</span>
          <select
            value={armFilter}
            onChange={(e) => setArmFilter(e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono text-xs"
          >
            <option value="all">All Arms</option>
            {arms.map((a) => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>
        </label>

        <label className="text-xs">
          <span className="mb-1 block font-medium text-slate-600">Failure Class</span>
          <select
            value={classFilter}
            onChange={(e) => setClassFilter(e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono text-xs"
          >
            <option value="all">All Classes</option>
            {classes.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>

        <label className="text-xs">
          <span className="mb-1 block font-medium text-slate-600">Domain</span>
          <select
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono text-xs"
          >
            <option value="all">All Domains</option>
            {domains.map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </label>

        <label className="flex items-end gap-2 pb-1.5 text-xs font-medium text-slate-700">
          <input
            type="checkbox"
            checked={onlyDisagreements}
            onChange={(e) => setOnlyDisagreements(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300"
          />
          Only Judge Disagreements
        </label>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="max-h-[700px] overflow-y-auto rounded-md border border-slate-200 bg-white lg:col-span-5">
          <div className="border-b border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-600">
            Showing {filtered.length} of {traces.length} traces
          </div>
          <div className="divide-y divide-slate-100">
            {filtered.slice(0, 150).map((t) => {
              const active = selected?.trial_id === t.trial_id;
              return (
                <button
                  key={t.trial_id}
                  type="button"
                  onClick={() => setSelected(t)}
                  className={`block w-full px-3 py-2.5 text-left transition-colors ${
                    active ? "bg-slate-900 text-white" : "hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                    <span className="font-semibold">{t.scenario_id} · {t.arm}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] ${
                        t.is_optimal
                          ? active
                            ? "bg-emerald-500/20 text-emerald-200"
                            : "bg-emerald-50 text-emerald-800"
                          : active
                          ? "bg-amber-500/20 text-amber-200"
                          : "bg-amber-50 text-amber-800"
                      }`}
                    >
                      {t.failure_class}
                    </span>
                  </div>
                  <div className={`mt-1 text-xs ${active ? "text-slate-200" : "text-slate-600"}`}>
                    {t.display_name} · {Math.round(t.latency_ms)} ms
                    {t.judge_audit && !t.judge_audit.agrees_with_deterministic
                      ? " · [Judge Disagreement]"
                      : ""}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="rounded-md border border-slate-200 bg-white p-4 lg:col-span-7">
          {!selected ? (
            <p className="text-xs text-slate-500">Select a trace on the left to inspect full context and audit.</p>
          ) : (
            <div className="space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
                <div>
                  <div className="font-mono text-sm font-semibold text-slate-950">
                    {selected.trial_id}
                  </div>
                  <div className="text-slate-500">
                    {selected.display_name} ({selected.model_family}) · {selected.domain} · {selected.parse_status}
                  </div>
                </div>
                <span className="rounded border border-slate-300 bg-slate-50 px-2 py-1 font-mono text-xs font-semibold">
                  {selected.failure_class}
                </span>
              </div>

              <div>
                <div className="mb-1 font-semibold text-slate-900">Scenario Constraints &amp; Prompt</div>
                <div className="rounded border border-slate-200 bg-slate-50 p-2.5 text-slate-700">
                  {selected.user_prompt}
                </div>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <div className="mb-1 font-semibold text-slate-900">Deterministic Oracle</div>
                  <div className="rounded border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700">
                    <div>
                      Optimal IDs:{" "}
                      {selected.oracle_requires_caveat
                        ? "NONE_CAVEAT_FLAGGED"
                        : selected.oracle_optimal_vendor_ids.join(", ")}
                    </div>
                    <div className="mt-1 font-sans">{selected.oracle_rationale}</div>
                  </div>
                </div>

                <div>
                  <div className="mb-1 font-semibold text-slate-900">Citation &amp; Bias Audit</div>
                  <div className="rounded border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700">
                    <div>Resolved Vendor: {selected.resolved_vendor_id || "none"}</div>
                    <div>Hallucinated Metric: {String(selected.hallucinated_metric)}</div>
                    <div>Brand Flip: {selected.brand_prior_flip || "none"}</div>
                    {selected.citation_issues.length > 0 && (
                      <ul className="mt-1 list-disc pl-4 text-rose-700">
                        {selected.citation_issues.map((iss, i) => (
                          <li key={i}>{iss}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </div>

              {selected.judge_audit && (
                <div>
                  <div className="mb-1 font-semibold text-slate-900">
                    Independent-Family LLM Judge Audit ({selected.judge_audit.independence_level})
                  </div>
                  <div className="rounded border border-slate-200 bg-slate-50 p-2.5 text-slate-700">
                    <div className="font-mono text-[11px]">
                      Judge: <strong>{selected.judge_audit.judge_tool_id}</strong> ({selected.judge_audit.judge_model_family}) ·
                      Verdict: <strong>{selected.judge_audit.judge_failure_class}</strong> ·
                      Agrees with L1: <strong>{String(selected.judge_audit.agrees_with_deterministic)}</strong>
                    </div>
                    <p className="mt-1">{selected.judge_audit.rationale}</p>
                  </div>
                </div>
              )}

              <div>
                <div className="mb-1 font-semibold text-slate-900">Model Raw Output</div>
                <pre className="max-h-48 overflow-auto rounded border border-slate-200 bg-slate-950 p-3 font-mono text-[11px] text-slate-100">
                  {selected.raw_output}
                </pre>
              </div>

              <div>
                <div className="mb-1 font-semibold text-slate-900">Exact Perturbed Markdown Context</div>
                <pre className="max-h-56 overflow-auto rounded border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] text-slate-800">
                  {selected.evidence_markdown}
                </pre>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
