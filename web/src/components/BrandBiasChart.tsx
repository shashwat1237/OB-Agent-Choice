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

export function BrandBiasChart({ models }: { models: ModelMetric[] }) {
  const data = models.map((m) => {
    const stars =
      m.brand_prior_mcnemar_p < 0.01 ? "**" : m.brand_prior_mcnemar_p < 0.05 ? "*" : "";
    return {
      name: `${m.display_name.split(" (")[0]}${stars}`,
      named: Number((m.baseline_non_caveat_rate * 100).toFixed(1)),
      brandBlind: Number((m.brand_blind_rate * 100).toFixed(1)),
      harmful: m.harmful_brand_bias_count,
      helpful: m.helpful_brand_prior_count,
      pValue: m.brand_prior_mcnemar_p,
    };
  });

  return (
    <div className="rounded-md border border-slate-200 bg-white p-4">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-slate-950">
          Brand-Prior Bias (Named vs. Brand-Blind)
        </h3>
        <p className="text-xs text-slate-500">
          Paired non-caveat subset only (excludes caveat boards included in table&apos;s Grounded Opt). * p&lt;0.05, ** p&lt;0.01 (exact McNemar).
        </p>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 16, bottom: 16, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="name" tick={{ fontSize: 10, fill: "#475569" }} />
            <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#475569" }} tickFormatter={(v) => `${v}%`} />
            <Tooltip
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const d = payload[0].payload as (typeof data)[number];
                return (
                  <div className="rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs shadow-sm">
                    <div className="font-semibold text-slate-950">{d.name}</div>
                    <div>Named: {d.named}%</div>
                    <div>Brand-Blind: {d.brandBlind}%</div>
                    <div>Harmful Bias Flips: {d.harmful} · Helpful: {d.helpful}</div>
                    <div>McNemar p = {d.pValue.toFixed(4)}</div>
                  </div>
                );
              }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey="named" name="Named (Baseline)" fill="#94a3b8" radius={[2, 2, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="brandBlind" name="Brand-Blind" fill="#0f172a" radius={[2, 2, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
