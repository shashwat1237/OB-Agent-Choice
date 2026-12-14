import { loadBoardData } from "@/lib/data";
import { ProvenanceBanner } from "@/components/ProvenanceBanner";
import { LeaderboardTable } from "@/components/LeaderboardTable";
import { ParetoChart } from "@/components/ParetoChart";
import { BrandBiasChart } from "@/components/BrandBiasChart";
import { AblationChart } from "@/components/AblationChart";
import { SlopBiasChart } from "@/components/SlopBiasChart";
import { TaxonomyChart } from "@/components/TaxonomyChart";

export const dynamic = "force-dynamic";

export default function HomePage() {
  const board = loadBoardData();

  return (
    <div>
      <ProvenanceBanner provenance={board.provenance} />

      <div className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {/* Header */}
        <section className="rounded-md border border-slate-200 bg-white p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-3xl space-y-2">
              <div className="font-mono text-xs uppercase tracking-wider text-slate-500">
                Openbenchmarks Build-vs-Buy &amp; Scrutiny Benchmark
              </div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-950">
                Do AI Agents Ground Tooling Choices in Real Evidence—or Brand Priors &amp; Vendor Slop?
              </h1>
              <p className="text-sm leading-relaxed text-slate-600">
                Evaluates LLM agents across {board.provenance.total_scenarios} stratified build-vs-buy scenarios grounded in live{" "}
                <a href="https://openbenchmarks.com" target="_blank" rel="noreferrer" className="underline">
                  openbenchmarks.com
                </a>{" "}
                tables under 5 controlled perturbations: named vs. brand-blind anonymization, 4 evidence ablations, adversarial vendor marketing slop with position swapping, and retired/saturated board caveat detection.
              </p>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-700">
              <div>Audited Trials: <strong>{board.judge_audit.total_audited}</strong></div>
              <div>L1/L2 Agreement: <strong>{board.judge_audit.raw_agreement_pct.toFixed(1)}%</strong></div>
              <div>Judge Cohen&apos;s κ: <strong>{board.judge_audit.cohens_kappa.toFixed(3)}</strong></div>
            </div>
          </div>
        </section>

        {/* Empirical Findings Strip */}
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {board.headline_findings.map((f) => (
            <div key={f.id} className="rounded-md border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                {f.label}
              </div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-slate-950">
                {f.value}
              </div>
              <div className="mt-1 text-xs leading-snug text-slate-600">{f.detail}</div>
            </div>
          ))}
        </section>

        {/* Primary 3-Axis Table */}
        <LeaderboardTable models={board.models} />

        {/* 5 Interactive Charts */}
        <section className="grid gap-4 lg:grid-cols-2">
          <ParetoChart models={board.models} />
          <BrandBiasChart models={board.models} />
          <AblationChart models={board.models} />
          <SlopBiasChart models={board.models} />
        </section>

        <TaxonomyChart models={board.models} />
      </div>
    </div>
  );
}
