import { loadBoardData, loadScenariosSample } from "@/lib/data";
import { ProvenanceBanner } from "@/components/ProvenanceBanner";
import { PlaygroundClient } from "./PlaygroundClient";

export const dynamic = "force-dynamic";

export default function PlaygroundPage() {
  const board = loadBoardData();
  const samples = loadScenariosSample();

  return (
    <div>
      <ProvenanceBanner provenance={board.provenance} />
      <div className="mx-auto max-w-7xl space-y-4 px-4 py-6 sm:px-6">
        <div>
          <h1 className="text-xl font-semibold text-slate-950">
            Live Interactive Scrutiny Lab
          </h1>
          <p className="text-xs text-slate-600">
            Perturb real Openbenchmarks tables in real time and execute live Groq trials with deterministic oracle + citation grading.
          </p>
        </div>
        <PlaygroundClient samples={samples} />
      </div>
    </div>
  );
}
