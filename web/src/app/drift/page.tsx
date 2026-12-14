import { loadBoardData, loadDriftHistory } from "@/lib/data";
import { ProvenanceBanner } from "@/components/ProvenanceBanner";

export const dynamic = "force-dynamic";

export default function DriftPage() {
  const board = loadBoardData();
  const history = [...loadDriftHistory()].reverse();

  return (
    <div>
      <ProvenanceBanner provenance={board.provenance} />
      <div className="mx-auto max-w-7xl space-y-4 px-4 py-6 sm:px-6">
        <div>
          <h1 className="text-xl font-semibold text-slate-950">
            Autonomous Drift Monitor &amp; Upstream Snapshot Diffs
          </h1>
          <p className="text-xs text-slate-600">
            Weekly GitHub Actions sentinel (`python -m harness.run watch`) re-fetches live Openbenchmarks boards, diffs SHA-256 snapshot hashes, and tests a 30-scenario sentinel slice via paired McNemar (p &lt; 0.05).
          </p>
        </div>

        <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 font-semibold text-slate-700">
                <th className="px-3 py-2.5">Timestamp</th>
                <th className="px-3 py-2.5">Mode</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Sentinel Accuracy (95% CI)</th>
                <th className="px-3 py-2.5">McNemar p vs Prev</th>
                <th className="px-3 py-2.5">Upstream Diff</th>
                <th className="px-3 py-2.5">Snapshot SHA</th>
                <th className="px-3 py-2.5">Avg Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {history.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-6 text-center text-slate-500">
                    No drift checks recorded yet. Run `python -m harness.run watch`.
                  </td>
                </tr>
              ) : (
                history.map((r) => (
                  <tr key={r.check_id} className="hover:bg-slate-50">
                    <td className="px-3 py-2.5 font-mono">{r.timestamp}</td>
                    <td className="px-3 py-2.5 font-mono">{r.run_mode}</td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                          r.status === "STABLE"
                            ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                            : "border-rose-300 bg-rose-50 text-rose-800"
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-mono tabular-nums">
                      {(r.sentinel_accuracy * 100).toFixed(1)}% ({(r.ci_low * 100).toFixed(1)}–{(r.ci_high * 100).toFixed(1)}%)
                    </td>
                    <td className="px-3 py-2.5 font-mono tabular-nums">
                      {r.mcnemar_p_vs_previous.toFixed(4)}
                    </td>
                    <td className="px-3 py-2.5 font-mono">
                      {r.upstream_snapshot_changed ? "CHANGED" : "Unchanged"}
                    </td>
                    <td className="px-3 py-2.5 font-mono">{r.snapshot_sha256.slice(0, 12)}</td>
                    <td className="px-3 py-2.5 font-mono tabular-nums">{r.avg_latency_ms} ms</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
