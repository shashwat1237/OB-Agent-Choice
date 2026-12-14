import { loadBoardData, loadTracesData } from "@/lib/data";
import { ProvenanceBanner } from "@/components/ProvenanceBanner";
import { TracesClient } from "./TracesClient";

export const dynamic = "force-dynamic";

export default function TracesPage() {
  const board = loadBoardData();
  const traces = loadTracesData();

  return (
    <div>
      <ProvenanceBanner provenance={board.provenance} />
      <div className="mx-auto max-w-7xl space-y-4 px-4 py-6 sm:px-6">
        <div>
          <h1 className="text-xl font-semibold text-slate-950">
            Reproducible Trace &amp; Independent Judge Audit Explorer
          </h1>
          <p className="text-xs text-slate-600">
            Inspect exact perturbed markdown context, oracle ground truth, cited metric verification, and cross-family LLM judge disagreements.
          </p>
        </div>
        <TracesClient traces={traces} />
      </div>
    </div>
  );
}
