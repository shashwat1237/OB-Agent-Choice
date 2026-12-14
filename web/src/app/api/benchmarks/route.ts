import { NextResponse } from "next/server";
import { loadBoardData } from "@/lib/data";

export async function GET() {
  const board = loadBoardData();
  const payload = {
    site: {
      name: "OB-Agent-Choice",
      attribution: "Openbenchmarks (https://openbenchmarks.com) — CC-BY-4.0",
      license: "CC-BY-4.0",
    },
    provenance: board.provenance,
    benchmarks: [
      {
        slug: "agent-choice",
        name: "OB-Agent-Choice: Agent Build-vs-Buy & Benchmark Scrutiny Evaluation",
        api_url: "/api/benchmarks/agent-choice",
        markdown_url: "/agent-choice.md",
        axes: ["decision_quality", "cost", "latency"],
        never_blend_axes: true,
        headline_findings: board.headline_findings,
        models: board.models.map((m) => ({
          tool_id: m.tool_id,
          display_name: m.display_name,
          mcnemar_tier: m.mcnemar_tier,
          grounded_optimal_rate: m.grounded_optimal_rate,
          cost_per_1k_grounded_usd: m.cost_per_1k_grounded_usd,
          latency_median_ms: m.latency_median_ms,
        })),
      },
    ],
  };

  return NextResponse.json(payload, {
    status: 200,
    headers: {
      "Access-Control-Allow-Origin": "*",
      "Cache-Control": "public, s-maxage=3600",
    },
  });
}
