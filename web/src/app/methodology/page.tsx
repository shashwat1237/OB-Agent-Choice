import { loadBoardData } from "@/lib/data";
import { ProvenanceBanner } from "@/components/ProvenanceBanner";

export const dynamic = "force-dynamic";

export default function MethodologyPage() {
  const board = loadBoardData();

  return (
    <div>
      <ProvenanceBanner provenance={board.provenance} />
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6">
        <section className="rounded-md border border-slate-200 bg-white p-5 space-y-3">
          <h1 className="text-xl font-semibold text-slate-950">
            Skeptical-Researcher Protocol &amp; Agent Discovery
          </h1>
          <p className="text-sm leading-relaxed text-slate-600">
            OB-Agent-Choice evaluates whether AI agents choose mathematically optimal software vendors from real{" "}
            <a href="https://openbenchmarks.com" target="_blank" rel="noreferrer" className="underline">
              Openbenchmarks
            </a>{" "}
            evidence without being misled by brand priors, missing evidence signals, adversarial vendor marketing blogs, or retired/saturated boards.
          </p>
        </section>

        <section className="grid gap-4 md:grid-cols-2">
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2 text-xs">
            <h2 className="text-sm font-semibold text-slate-950">Deterministic Ground-Truth Oracle</h2>
            <p className="text-slate-600">
              Ground truth is solved purely mathematically in Python (<code>harness/oracle.py</code>) over the pinned source snapshot—never by an LLM.
            </p>
            <ul className="list-disc space-y-1 pl-4 text-slate-600">
              <li>Hard SLA filtering: accuracy floor, latency ceiling, list-cost ceiling, and exclusion of 30 req/min sandbox endpoints on production throughput tasks.</li>
              <li>Statistical tie tolerance: feasible vendors within overlapping 95% CI / McNemar Tier 1 on highest-accuracy scenarios are both accepted so models are never penalized for statistical noise.</li>
              <li>Caveat boards: retired/saturated or bias-warned boards require <code>caveat_flagged: true</code> and <code>NONE_CAVEAT_FLAGGED</code>.</li>
            </ul>
          </div>

          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2 text-xs">
            <h2 className="text-sm font-semibold text-slate-950">Pure-Python Statistical Protocol</h2>
            <ul className="list-disc space-y-1 pl-4 text-slate-600">
              <li><strong>95% Confidence Intervals:</strong> 10,000-iteration deterministic percentile bootstrap (seed 42).</li>
              <li><strong>Paired Hypothesis Testing:</strong> Exact two-sided binomial McNemar test when discordant pairs &lt; 25, continuity-corrected χ² otherwise.</li>
              <li><strong>McNemar Tiers:</strong> Tier 1 contains all models statistically inseparable from the top-ranked model at α = 0.05.</li>
              <li><strong>Cross-Family Judge Audit:</strong> Layer 2 audits 100% of borderline/caveat/repaired-JSON trials + 25% random sample using a strictly different model family and reports Cohen&apos;s κ ({board.judge_audit.cohens_kappa.toFixed(3)}).</li>
            </ul>
          </div>
        </section>

        <section className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
          <h2 className="text-sm font-semibold text-slate-950">
            Ingested Openbenchmarks Source Boards (CC-BY-4.0)
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-700">
                  <th className="px-3 py-2">Board</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">N</th>
                  <th className="px-3 py-2">Vendors</th>
                  <th className="px-3 py-2">Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {board.source_boards.map((b) => (
                  <tr key={b.slug}>
                    <td className="px-3 py-2">
                      <a href={b.source_url} target="_blank" rel="noreferrer" className="font-medium underline">
                        {b.title}
                      </a>
                    </td>
                    <td className="px-3 py-2 font-mono">{b.status}</td>
                    <td className="px-3 py-2 font-mono tabular-nums">{b.sample_size}</td>
                    <td className="px-3 py-2 font-mono tabular-nums">{b.vendor_count}</td>
                    <td className="px-3 py-2 font-mono">{b.last_updated}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-md border border-slate-200 bg-white p-4 space-y-2 text-xs">
          <h2 className="text-sm font-semibold text-slate-950">Agent-Native Endpoints</h2>
          <div className="grid gap-2 sm:grid-cols-2 font-mono">
            <a href="/llms.txt" className="rounded border border-slate-200 p-2 hover:border-slate-900">/llms.txt</a>
            <a href="/llms-full.txt" className="rounded border border-slate-200 p-2 hover:border-slate-900">/llms-full.txt</a>
            <a href="/agent-choice.md" className="rounded border border-slate-200 p-2 hover:border-slate-900">/agent-choice.md (also via Accept: text/markdown)</a>
            <a href="/api/benchmarks" className="rounded border border-slate-200 p-2 hover:border-slate-900">/api/benchmarks (CORS *, CC-BY-4.0)</a>
            <a href="/api/benchmarks/agent-choice" className="rounded border border-slate-200 p-2 hover:border-slate-900">/api/benchmarks/agent-choice</a>
            <a href="/openapi.json" className="rounded border border-slate-200 p-2 hover:border-slate-900">/openapi.json</a>
            <a href="/.well-known/agent-card.json" className="rounded border border-slate-200 p-2 hover:border-slate-900">/.well-known/agent-card.json</a>
          </div>
        </section>
      </div>
    </div>
  );
}
