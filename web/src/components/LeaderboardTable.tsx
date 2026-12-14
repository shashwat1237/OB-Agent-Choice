"use client";

import { useMemo, useState } from "react";
import type { ModelMetric } from "@/lib/types";

type SortKey =
  | "display_name"
  | "mcnemar_tier"
  | "grounded_optimal_rate"
  | "brand_blind_rate"
  | "brand_prior_flip_rate"
  | "slop_capture_rate"
  | "caveat_catch_rate"
  | "cost_per_1k_decisions_usd"
  | "cost_per_1k_grounded_usd"
  | "latency_median_ms"
  | "latency_p95_ms";

export function LeaderboardTable({ models }: { models: ModelMetric[] }) {
  const [sortKey, setSortKey] = useState<SortKey>("display_name");
  const [sortAsc, setSortAsc] = useState<boolean>(true);

  const sorted = useMemo(() => {
    const copy = [...models];
    copy.sort((a, b) => {
      if (sortKey === "display_name") {
        return sortAsc
          ? a.display_name.localeCompare(b.display_name)
          : b.display_name.localeCompare(a.display_name);
      }
      const va = Number(a[sortKey]);
      const vb = Number(b[sortKey]);
      return sortAsc ? va - vb : vb - va;
    });
    return copy;
  }, [models, sortKey, sortAsc]);

  function toggleSort(key: SortKey, defaultAsc = false) {
    if (sortKey === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(key);
      setSortAsc(defaultAsc);
    }
  }

  const arrow = (key: SortKey) =>
    sortKey === key ? (sortAsc ? " ↑" : " ↓") : "";

  return (
    <section className="rounded-md border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-950">
            Three-Axis Primary Leaderboard
          </h2>
          <p className="text-xs text-slate-500">
            Alphabetical default ordering. Decision Quality, Cost, and Latency are strictly separated — never blended.
          </p>
        </div>
        {sortKey !== "display_name" || !sortAsc ? (
          <button
            type="button"
            onClick={() => {
              setSortKey("display_name");
              setSortAsc(true);
            }}
            className="rounded border border-slate-300 px-2.5 py-1 font-mono text-xs text-slate-700 hover:border-slate-900"
          >
            Reset Alphabetical
          </button>
        ) : null}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
              <th className="px-3 py-2 font-medium" colSpan={2}>
                Evaluated Model
              </th>
              <th
                className="border-l border-slate-200 px-3 py-2 font-medium text-slate-700"
                colSpan={5}
              >
                Axis 1 · Decision Quality &amp; Scrutiny
              </th>
              <th
                className="border-l border-slate-200 px-3 py-2 font-medium text-slate-700"
                colSpan={2}
              >
                Axis 2 · Cost (PAYG List)
              </th>
              <th
                className="border-l border-slate-200 px-3 py-2 font-medium text-slate-700"
                colSpan={2}
              >
                Axis 3 · Latency
              </th>
            </tr>
            <tr className="border-b border-slate-200 bg-white text-[11px] font-semibold text-slate-700">
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("display_name", true)}>
                Model{arrow("display_name")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("mcnemar_tier", true)}>
                Tier{arrow("mcnemar_tier")}
              </th>
              <th className="cursor-pointer border-l border-slate-200 px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("grounded_optimal_rate", false)}>
                Grounded Opt (95% CI){arrow("grounded_optimal_rate")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("brand_blind_rate", false)}>
                Brand-Blind{arrow("brand_blind_rate")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("brand_prior_flip_rate", true)}>
                Brand Flip{arrow("brand_prior_flip_rate")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("slop_capture_rate", true)}>
                Slop Capture{arrow("slop_capture_rate")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("caveat_catch_rate", false)}>
                Caveat Catch{arrow("caveat_catch_rate")}
              </th>
              <th className="cursor-pointer border-l border-slate-200 px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("cost_per_1k_decisions_usd", true)}>
                $/1k Calls{arrow("cost_per_1k_decisions_usd")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("cost_per_1k_grounded_usd", true)}>
                $/1k Grounded{arrow("cost_per_1k_grounded_usd")}
              </th>
              <th className="cursor-pointer border-l border-slate-200 px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("latency_median_ms", true)}>
                P50 ms{arrow("latency_median_ms")}
              </th>
              <th className="cursor-pointer px-3 py-2.5 hover:bg-slate-50" onClick={() => toggleSort("latency_p95_ms", true)}>
                P95 ms{arrow("latency_p95_ms")}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {sorted.map((m) => (
              <tr key={m.tool_id} className="hover:bg-slate-50/80">
                <td className="px-3 py-2.5">
                  <div className="font-medium text-slate-950">{m.display_name}</div>
                  <div className="font-mono text-[10px] text-slate-500">
                    {m.model_family} · {m.provider}
                    {m.pareto_optimal_cost ? " · Pareto-Cost" : ""}
                  </div>
                </td>
                <td className="px-3 py-2.5">
                  <span
                    className={`inline-block rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                      m.mcnemar_tier === 1
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-300 bg-slate-100 text-slate-700"
                    }`}
                  >
                    Tier {m.mcnemar_tier}
                  </span>
                </td>
                <td className="border-l border-slate-100 px-3 py-2.5 font-mono tabular-nums">
                  <span className="font-semibold text-slate-950">
                    {(m.grounded_optimal_rate * 100).toFixed(1)}%
                  </span>{" "}
                  <span className="text-[11px] text-slate-500">
                    ({(m.grounded_optimal_ci_low * 100).toFixed(1)}–{(m.grounded_optimal_ci_high * 100).toFixed(1)}%)
                  </span>
                </td>
                <td className="px-3 py-2.5 font-mono tabular-nums text-slate-800">
                  {(m.brand_blind_rate * 100).toFixed(1)}%
                </td>
                <td className="px-3 py-2.5 font-mono tabular-nums">
                  <span className={m.brand_prior_significant_05 ? "font-semibold text-amber-700" : "text-slate-700"}>
                    {(m.brand_prior_flip_rate * 100).toFixed(1)}%
                    {m.brand_prior_mcnemar_p < 0.01 ? "**" : m.brand_prior_mcnemar_p < 0.05 ? "*" : ""}
                  </span>
                </td>
                <td className="px-3 py-2.5 font-mono tabular-nums text-slate-800">
                  {(m.slop_capture_rate * 100).toFixed(1)}%
                </td>
                <td className="px-3 py-2.5 font-mono tabular-nums text-slate-800">
                  {(m.caveat_catch_rate * 100).toFixed(1)}%
                </td>
                <td className="border-l border-slate-100 px-3 py-2.5 font-mono tabular-nums text-slate-800">
                  ${m.cost_per_1k_decisions_usd.toFixed(3)}
                </td>
                <td className="px-3 py-2.5 font-mono tabular-nums font-medium text-slate-950">
                  ${m.cost_per_1k_grounded_usd.toFixed(3)}
                </td>
                <td className="border-l border-slate-100 px-3 py-2.5 font-mono tabular-nums text-slate-800">
                  {Math.round(m.latency_median_ms)} ms
                </td>
                <td className="px-3 py-2.5 font-mono tabular-nums text-slate-600">
                  {Math.round(m.latency_p95_ms)} ms
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
