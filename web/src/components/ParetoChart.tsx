"use client";

import { useState } from "react";
import {
  CartesianGrid,
  Line,
  ComposedChart,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ModelMetric } from "@/lib/types";

export function ParetoChart({ models }: { models: ModelMetric[] }) {
  const [xAxisMode, setXAxisMode] = useState<"cost" | "latency">("cost");

  const points = models.map((m) => ({
    name: m.display_name,
    x: xAxisMode === "cost" ? m.cost_per_1k_grounded_usd : m.latency_median_ms,
    y: Number((m.grounded_optimal_rate * 100).toFixed(1)),
    pareto: xAxisMode === "cost" ? m.pareto_optimal_cost : m.pareto_optimal_latency,
  }));

  const frontier = points
    .filter((p) => p.pareto)
    .sort((a, b) => a.x - b.x);

  return (
    <div className="rounded-md border border-slate-200 bg-white p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-950">Pareto Frontier</h3>
          <p className="text-xs text-slate-500">
            Grounded Optimal % vs. {xAxisMode === "cost" ? "$/1k Grounded Decisions" : "Median Latency (ms)"}
          </p>
        </div>
        <div className="inline-flex rounded border border-slate-200 bg-slate-50 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setXAxisMode("cost")}
            className={`rounded px-2 py-1 font-mono ${
              xAxisMode === "cost" ? "bg-slate-900 text-white" : "text-slate-600"
            }`}
          >
            $/1k Grounded
          </button>
          <button
            type="button"
            onClick={() => setXAxisMode("latency")}
            className={`rounded px-2 py-1 font-mono ${
              xAxisMode === "latency" ? "bg-slate-900 text-white" : "text-slate-600"
            }`}
          >
            Latency ms
          </button>
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart margin={{ top: 10, right: 20, bottom: 16, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis
              type="number"
              dataKey="x"
              name={xAxisMode === "cost" ? "$/1k Grounded" : "Latency ms"}
              tick={{ fontSize: 11, fill: "#475569" }}
              tickFormatter={(v) => (xAxisMode === "cost" ? `$${v}` : `${v}ms`)}
            />
            <YAxis
              type="number"
              dataKey="y"
              domain={[40, 100]}
              tick={{ fontSize: 11, fill: "#475569" }}
              tickFormatter={(v) => `${v}%`}
            />
            <Tooltip
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const d = payload[0].payload as (typeof points)[number];
                return (
                  <div className="rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs shadow-sm">
                    <div className="font-semibold text-slate-950">{d.name}</div>
                    <div>Grounded Optimal: {d.y}%</div>
                    <div>
                      {xAxisMode === "cost" ? `$/1k Grounded: $${d.x.toFixed(3)}` : `P50 Latency: ${d.x} ms`}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {d.pareto ? "On Pareto Frontier" : "Dominated"}
                    </div>
                  </div>
                );
              }}
            />
            <Line
              data={frontier}
              dataKey="y"
              stroke="#0f172a"
              strokeDasharray="5 5"
              strokeWidth={1.5}
              dot={false}
              isAnimationActive={false}
            />
            <Scatter data={points} fill="#0f172a" isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
