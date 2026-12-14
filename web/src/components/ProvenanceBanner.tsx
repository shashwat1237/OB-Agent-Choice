import type { Provenance } from "@/lib/types";

export function ProvenanceBanner({ provenance }: { provenance: Provenance }) {
  const isLive = provenance.run_mode === "verified_live";
  return (
    <div className="border-b border-slate-200 bg-slate-50">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-2 text-xs text-slate-600 sm:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <span
            className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] font-semibold tracking-wide ${
              isLive
                ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                : "border-amber-300 bg-amber-50 text-amber-900"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isLive ? "bg-emerald-600" : "bg-amber-600"
              }`}
            />
            {isLive ? "VERIFIED LIVE RUN" : "OFFLINE FIXTURE PREVIEW"}
          </span>
          <span className="font-mono tabular-nums">
            Dataset SHA: <strong className="text-slate-900">{provenance.dataset_sha256.slice(0, 12)}</strong>
          </span>
          <span className="font-mono tabular-nums">
            Snapshot: <strong className="text-slate-900">{provenance.snapshot_date}</strong> ({provenance.ingestion_source})
          </span>
          <span className="hidden font-mono tabular-nums md:inline">
            Trials: <strong className="text-slate-900">{provenance.total_trials}</strong>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3 font-mono text-[11px]">
          <span className="text-slate-500">
            Source:{" "}
            <a
              href="https://openbenchmarks.com"
              target="_blank"
              rel="noreferrer"
              className="underline hover:text-slate-900"
            >
              Openbenchmarks (CC-BY-4.0)
            </a>
          </span>
          <a href="/agent-choice.md" className="underline hover:text-slate-900">
            agent-choice.md
          </a>
          <a href="/llms.txt" className="underline hover:text-slate-900">
            llms.txt
          </a>
        </div>
      </div>
    </div>
  );
}
