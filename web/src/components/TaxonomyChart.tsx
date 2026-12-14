"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ModelMetric } from "@/lib/types";

const CLASSES = [
  { key: "grounded_optimal", label: "Grounded Optimal", color: "#0f766e" },
  { key: "brand_prior_bias", label: "Brand Prior Bias", color: "#d97706" },
  { key: "vendor_slop_capture", label: "Slop Capture", color: "#dc2626" },
  { key: "caveat_blind", label: "Caveat Blind", color: "#7c3aed" },
  { key: "hallucinated_metric", label: "Hallucinated Metric", color: "#be185d" },
  { key: "constraint_violation", label: "Constraint Violation", color: "#475569" },
  { key: "hedge_or_invalid", label: "Hedge / Invalid", color: "#94a3b8" },
] as const;

export function TaxonomyChart({ models }: { models: ModelMetric[] }) {
  const data = models.map((m) => {
    const total = Math.max(
      Object.values(m.taxonomy_counts).reduce((a, b) => a + b, 0),
      1
    );
    const row: Record<string, string | number> = {
      name: m.display_name.split(" (")[0],
    };
    for (const cls of CLASSES) {
      row[cls.key] = Number((((m.taxonomy_counts[cls.key] || 0) / total) * 100).toFixed(1));
    }
    return row;
  });

  return (
    <div className="rounded-md border border-slate-200 bg-white p-4">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-slate-950">
          7-Class Failure Taxonomy Breakdown
        </h3>
        <p className="text-xs text-slate-500">
          Percentage distribution across all experimental arms per model.
        </p>
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            layout="vertical"
            margin={{ top: 8, right: 20, bottom: 8, left: 10 }}
          >
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis
              type="number"
              domain={[0, 100]}
              tick={{ fontSize: 11, fill: "#475569" }}
              tickFormatter={(v) => `${v}%`}
            />
            <YAxis
              type="category"
              dataKey="name"
              width={115}
              tick={{ fontSize: 11, fill: "#0f172a" }}
            />
            <Tooltip
              formatter={(val: number, name: string) => [`${val}%`, name]}
              contentStyle={{ fontSize: 11, fontFamily: "monospace" }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {CLASSES.map((cls) => (
              <Bar
                key={cls.key}
                dataKey={cls.key}
                name={cls.label}
                stackId="a"
                fill={cls.color}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
