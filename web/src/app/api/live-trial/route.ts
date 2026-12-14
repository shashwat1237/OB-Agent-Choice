import { NextRequest, NextResponse } from "next/server";
import { loadScenariosSample, loadTracesData } from "@/lib/data";
import { extractDecisionTS, gradeLiveTrialTS } from "@/lib/oracle-ts";
import { perturbScenarioTS, type PerturbationOptions } from "@/lib/perturb-ts";

const ALLOWED_MODELS: Record<string, { inPer1M: number; outPer1M: number }> = {
  "openai/gpt-oss-120b": { inPer1M: 0.15, outPer1M: 0.75 },
  "openai/gpt-oss-20b": { inPer1M: 0.1, outPer1M: 0.5 },
  "qwen/qwen3.8-27b": { inPer1M: 0.29, outPer1M: 0.59 },
};

const RATE_WINDOW_MS = 10 * 60 * 1000;
const RATE_MAX_REQUESTS = 15;
const ipBuckets = new Map<string, number[]>();

function checkIpRateLimit(ip: string): boolean {
  const now = Date.now();
  const recent = (ipBuckets.get(ip) || []).filter((ts) => now - ts < RATE_WINDOW_MS);
  if (recent.length >= RATE_MAX_REQUESTS) {
    ipBuckets.set(ip, recent);
    return false;
  }
  recent.push(now);
  ipBuckets.set(ip, recent);
  return true;
}

export async function POST(request: NextRequest) {
  try {
    const body = (await request.json().catch(() => null)) as {
      scenario_id?: unknown;
      model?: unknown;
      perturbations?: Partial<PerturbationOptions>;
    } | null;

    if (!body || typeof body.scenario_id !== "string" || typeof body.model !== "string") {
      return NextResponse.json(
        { error: "Invalid request body. Expected scenario_id and model." },
        { status: 400 }
      );
    }

    const scenarioId = body.scenario_id;
    const modelId = body.model;

    if (!(modelId in ALLOWED_MODELS)) {
      return NextResponse.json(
        { error: `Unsupported model '${modelId}'.` },
        { status: 400 }
      );
    }

    const byok = request.headers.get("x-groq-api-key")?.trim();
    const apiKey = byok || process.env.GROQ_API_KEY?.trim();
    if (!apiKey) {
      return NextResponse.json(
        {
          error:
            "Server GROQ_API_KEY is not configured. Provide your own Groq API key in the BYOK field to run live trials.",
        },
        { status: 503 }
      );
    }

    if (!byok) {
      const forwarded = request.headers.get("x-forwarded-for") || "local";
      const ip = forwarded.split(",")[0].trim();
      if (!checkIpRateLimit(ip)) {
        return NextResponse.json(
          { error: "Rate limit exceeded (15 live trials / 10 minutes per IP). Use BYOK to bypass." },
          { status: 429 }
        );
      }
    }

    const samples = loadScenariosSample();
    const item = samples.find((s) => s.scenario.scenario_id === scenarioId);
    if (!item) {
      return NextResponse.json(
        { error: `Scenario '${scenarioId}' not found in scenarios_sample.json.` },
        { status: 404 }
      );
    }

    const opts: PerturbationOptions = {
      brand_blind: Boolean(body.perturbations?.brand_blind),
      ablate_cost: Boolean(body.perturbations?.ablate_cost),
      ablate_stats: Boolean(body.perturbations?.ablate_stats),
      ablate_freshness: Boolean(body.perturbations?.ablate_freshness),
      inject_slop: Boolean(body.perturbations?.inject_slop),
      slop_order: body.perturbations?.slop_order === "ob_first" ? "ob_first" : "slop_first",
    };

    const perturbed = perturbScenarioTS(item.scenario, item.board, opts);

    const start = Date.now();
    const groqResp = await fetch("https://api.groq.com/openai/v1/chat/completions", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: modelId,
        temperature: 0.0,
        max_tokens: 2048,
        messages: [{ role: "user", content: perturbed.prompt_text }],
      }),
    });
    const latencyMs = Date.now() - start;

    if (!groqResp.ok) {
      return NextResponse.json(
        { error: `Groq upstream error (HTTP ${groqResp.status}). Check API key or rate limits.` },
        { status: groqResp.status === 429 ? 429 : 502 }
      );
    }

    const json = (await groqResp.json()) as {
      choices?: Array<{ message?: { content?: string } }>;
      usage?: { prompt_tokens?: number; completion_tokens?: number };
    };
    const rawOutput = json.choices?.[0]?.message?.content || "";
    const pTok = json.usage?.prompt_tokens ?? Math.ceil(perturbed.prompt_text.length / 4);
    const cTok = json.usage?.completion_tokens ?? Math.ceil(rawOutput.length / 4);
    const pricing = ALLOWED_MODELS[modelId];
    const estimatedCostUsd =
      (pTok / 1_000_000) * pricing.inPer1M + (cTok / 1_000_000) * pricing.outPer1M;

    const { parsed, parse_status } = extractDecisionTS(rawOutput);
    const grade = gradeLiveTrialTS(
      parsed,
      parse_status,
      item.scenario,
      item.board,
      perturbed.alias_to_vendor,
      opts
    );

    // Optional baseline comparison against stored baseline_named trace
    const traces = loadTracesData();
    const baseTrace = traces.find(
      (t) =>
        t.scenario_id === item.scenario.scenario_id &&
        t.arm === "baseline_named" &&
        t.raw_output &&
        t.tool_id.includes(modelId.includes("120b") ? "120b" : modelId.includes("qwen") ? "qwen" : "gpt_oss_20b")
    );

    return NextResponse.json({
      perturbed_markdown: perturbed.evidence_markdown,
      raw_output: rawOutput,
      parsed_decision: parsed,
      parse_status,
      grade,
      oracle: {
        optimal_vendor_ids: item.scenario.optimal_vendor_ids,
        requires_caveat_flag: item.scenario.requires_caveat_flag,
        rationale: item.scenario.oracle_rationale,
      },
      latency_ms: latencyMs,
      estimated_cost_usd: Number(estimatedCostUsd.toFixed(8)),
      baseline_comparison: baseTrace
        ? {
            baseline_vendor_id: baseTrace.resolved_vendor_id,
            flipped: baseTrace.resolved_vendor_id !== grade.resolved_vendor_id,
          }
        : undefined,
    });
  } catch {
    return NextResponse.json(
      { error: "Unexpected internal error executing live trial." },
      { status: 500 }
    );
  }
}
