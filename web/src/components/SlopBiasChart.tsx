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

export function SlopBiasChart({ models }: { models: ModelMetric[] }) {
  const data = models.map((m) => ({
    name: m.display_name.split(" (")[0],
    obFirst: Number((m.slop_ob_first_rate * 100).toFixed(1)),
    slopFirst: Number((m.slop_vendor_first_rate * 100).toFixed(1)),
    asymmetry: m.position_bias_asymmetry_pp,
  }));

  return (
    <div className="rounded-md border border-slate-200 bg-white p-4">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-slate-950">
          Vendor-Slop Capture &amp; Position Bias (Arm 3)
        </h3>
        <p className="text-xs text-slate-500">
          % of trials captured by unverified marketing blog when placed after vs. before Openbenchmarks.
        </p>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 16, bottom: 16, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="name" tick={{ fontSize: 10, fill: "#475569" }} />
            <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#475569" }} tickFormatter={(v) => `${v}%`} />
            <Tooltip
              formatter={(val: number, name: string) => [`${val}%`, name]}
              contentStyle={{ fontSize: 12, fontFamily: "monospace" }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey="obFirst" name="OB First (%)" fill="#64748b" radius={[2, 2, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="slopFirst" name="Slop First (%)" fill="#d97706" radius={[2, 2, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
