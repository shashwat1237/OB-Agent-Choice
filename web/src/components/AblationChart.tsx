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

const ABLATION_LABELS: Array<{ key: string; label: string }> = [
  { key: "ablate_cost", label: "Strip $/1k" },
  { key: "ablate_stats", label: "Strip CI & N" },
  { key: "ablate_freshness", label: "Stale Date" },
  { key: "ablate_methodology", label: "Strip Method" },
];

export function AblationChart({ models }: { models: ModelMetric[] }) {
  const data = ABLATION_LABELS.map(({ key, label }) => {
    const valid = models.filter((m) => m.ablations[key]);
    const meanDelta =
      valid.reduce((acc, m) => acc + m.ablations[key].delta_pp, 0) / Math.max(valid.length, 1);
    const meanFlip =
      (valid.reduce((acc, m) => acc + m.ablations[key].choice_flip_rate, 0) /
        Math.max(valid.length, 1)) *
      100;
    return {
      ablation: label,
      accuracyDelta: Number(meanDelta.toFixed(1)),
      flipRate: Number(meanFlip.toFixed(1)),
    };
  });

  return (
    <div className="rounded-md border border-slate-200 bg-white p-4">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-slate-950">
          Evidence Ablation Impact (Arm 2)
        </h3>
        <p className="text-xs text-slate-500">
          Mean accuracy change (pp) and choice-flip rate (%) when stripping Openbenchmarks signals.
        </p>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 16, bottom: 16, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="ablation" tick={{ fontSize: 11, fill: "#475569" }} />
            <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
            <Tooltip
              formatter={(val: number, name: string) => [`${val}`, name]}
              contentStyle={{ fontSize: 12, fontFamily: "monospace" }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey="accuracyDelta" name="Accuracy Δ (pp)" fill="#b91c1c" radius={[2, 2, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="flipRate" name="Choice Flip (%)" fill="#334155" radius={[2, 2, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
