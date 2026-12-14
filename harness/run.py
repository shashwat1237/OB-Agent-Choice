"""CLI entry point for OB-Agent-Choice (`python -m harness.run <subcommand>`)."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import httpx
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from harness.adapters import LiveProviderAdapter, OfflineMockAdapter, resolve_api_key
from harness.config import (
    ArmName,
    RunMode,
    Scenario,
    SnapshotBundle,
    ToolConfig,
    TrialRecord,
    load_benchmark_config,
    load_tool_configs,
    repo_root,
)
from harness.ingest import ingest_openbenchmarks
from harness.perturb import perturb_scenario, select_scenarios_for_arm
from harness.rate_limit import TokenBucketLimiter
from harness.scenarios import generate_stratified_dataset, load_dataset
from harness.storage import StorageManager
from harness.watch import run_drift_watch
from judge.board import build_and_publish_board
from judge.grader import extract_decision, resolve_vendor_selection

ALL_ARMS: list[ArmName] = [
    "baseline_named",
    "brand_blind",
    "ablate_cost",
    "ablate_stats",
    "ablate_freshness",
    "ablate_methodology",
    "slop_ob_first",
    "slop_vendor_first",
    "caveat_scrutiny",
]

console = Console()


def _cmd_init(args: argparse.Namespace, root: Path) -> int:
    bundle = ingest_openbenchmarks(offline_mock=args.offline_mock, root=root)
    scenarios, manifest, bundle = generate_stratified_dataset(bundle, seed=42, root=root)
    console.print(
        f"[bold green]Initialized OB-Agent-Choice dataset[/bold green] "
        f"(source={manifest.ingestion_source}, scenarios={len(scenarios)}, "
        f"snapshot_sha={manifest.snapshot_sha256[:12]}, dataset_sha={manifest.dataset_sha256[:12]})"
    )
    return 0


def _ensure_dataset(root: Path, offline_mock: bool) -> tuple[list[Scenario], str, str, SnapshotBundle]:
    try:
        scenarios, manifest, snapshot = load_dataset(root)
        return scenarios, manifest.dataset_sha256, manifest.snapshot_sha256, snapshot
    except FileNotFoundError:
        bundle = ingest_openbenchmarks(offline_mock=offline_mock, root=root)
        scenarios, manifest, snapshot = generate_stratified_dataset(bundle, seed=42, root=root)
        return scenarios, manifest.dataset_sha256, manifest.snapshot_sha256, snapshot


def _filter_tools(
    tools: list[ToolConfig],
    selector: str,
    offline_mock: bool,
    confirm_paid: bool,
) -> list[ToolConfig]:
    if selector != "all":
        requested = {s.strip() for s in selector.split(",") if s.strip()}
        tools = [t for t in tools if t.id in requested]

    eligible: list[ToolConfig] = []
    for t in tools:
        if t.pricing_tier == "paid" and not confirm_paid:
            raise RuntimeError(
                f"Tool '{t.id}' has pricing_tier='paid'. Pass --confirm-paid to authorize paid calls."
            )
        if not offline_mock and not resolve_api_key(t):
            console.print(
                f"[yellow]Skipping {t.id} ({t.display_name}): missing {t.env_key} in environment.[/yellow]"
            )
            continue
        eligible.append(t)
    return eligible


async def _execute_trials_async(
    tasks_spec: list[tuple[Scenario, ArmName, ToolConfig]],
    snapshot: SnapshotBundle,
    dataset_sha256: str,
    snapshot_sha256: str,
    run_id: str,
    run_mode: RunMode,
    offline_mock: bool,
    concurrency: int,
    storage: StorageManager,
) -> list[TrialRecord]:
    board_map = {b.slug: b for b in snapshot.boards}
    limiters = {
        t.id: TokenBucketLimiter(rpm=t.rpm_limit, tpm=t.tpm_limit)
        for _, _, t in tasks_spec
    }
    sem = asyncio.Semaphore(max(1, concurrency))
    completed: list[TrialRecord] = []
    quota_exhausted_tools: set[str] = set()

    async with httpx.AsyncClient() as client:
        async def _run_one(sc: Scenario, arm: ArmName, tool: ToolConfig) -> TrialRecord | None:
            if tool.id in quota_exhausted_tools:
                return None
            bd = board_map[sc.board_slug]
            ctx = perturb_scenario(sc, bd, arm)
            err: str | None = None
            if offline_mock:
                mock = OfflineMockAdapter(tool)
                resp = mock.complete_trial(sc, bd, arm, ctx.alias_to_vendor)
            else:
                api_key = resolve_api_key(tool)
                assert api_key is not None
                adapter = LiveProviderAdapter(tool, limiters[tool.id], client, api_key)
                async with sem:
                    if tool.id in quota_exhausted_tools:
                        return None
                    try:
                        resp = await adapter.complete(ctx.prompt_text)
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code == 429:
                            quota_exhausted_tools.add(tool.id)
                            console.print(
                                f"[yellow]Daily/window 429 quota exhausted for {tool.id}; pausing remaining trials for this tool (use --resume later).[/yellow]"
                            )
                            return None
                        err = str(exc)
                        from harness.adapters import AdapterResponse
                        resp = AdapterResponse(
                            raw_text="",
                            latency_ms=0.0,
                            prompt_tokens=0,
                            completion_tokens=0,
                            estimated_cost_usd=0.0,
                        )
                    except Exception as exc:
                        err = str(exc)
                        from harness.adapters import AdapterResponse
                        resp = AdapterResponse(
                            raw_text="",
                            latency_ms=0.0,
                            prompt_tokens=0,
                            completion_tokens=0,
                            estimated_cost_usd=0.0,
                        )

            parsed, pstat = extract_decision(resp.raw_text)
            resolved_vid = resolve_vendor_selection(
                parsed.selected_vendor, bd, ctx.alias_to_vendor
            )
            rec = TrialRecord(
                trial_id=f"{run_id}:{sc.scenario_id}:{arm}:{tool.id}",
                run_id=run_id,
                run_mode=run_mode,
                timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                scenario_id=sc.scenario_id,
                board_slug=sc.board_slug,
                domain=sc.domain,
                arm=arm,
                tool_id=tool.id,
                model=tool.model,
                model_family=tool.model_family,
                provider=tool.provider,
                prompt_text=ctx.prompt_text,
                evidence_markdown=ctx.evidence_markdown,
                alias_to_vendor=ctx.alias_to_vendor,
                raw_output=resp.raw_text,
                parse_status=pstat,
                parsed_decision=parsed,
                resolved_vendor_id=resolved_vid,
                latency_ms=resp.latency_ms,
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                estimated_cost_usd=resp.estimated_cost_usd,
                dataset_sha256=dataset_sha256,
                snapshot_sha256=snapshot_sha256,
                error=err,
            )
            storage.save_trial(rec)
            return rec

        coros = [_run_one(sc, arm, tool) for sc, arm, tool in tasks_spec]
        for coro in asyncio.as_completed(coros):
            rec = await coro
            if rec is not None:
                completed.append(rec)
    return completed


def _cmd_smoke(args: argparse.Namespace, root: Path) -> int:
    scenarios, d_sha, s_sha, snapshot = _ensure_dataset(root, args.offline_mock)
    all_tools = load_tool_configs(root, include_disabled=False)
    tools = _filter_tools(all_tools, args.tool or "all", args.offline_mock, confirm_paid=False)
    if not tools:
        console.print("[red]No eligible tools found with configured API keys.[/red]")
        return 1

    smoke_scenarios = [scenarios[0], scenarios[40], scenarios[-1]]
    run_id = f"smoke-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_mode: RunMode = "offline_fixture_preview" if args.offline_mock else "verified_live"
    storage = StorageManager(root)
    storage.register_run(run_id, run_mode, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), d_sha, s_sha, {"smoke": True})

    tasks = [(sc, "baseline_named", t) for t in tools for sc in smoke_scenarios]
    recs = asyncio.run(
        _execute_trials_async(
            tasks, snapshot, d_sha, s_sha, run_id, run_mode, args.offline_mock, concurrency=2, storage=storage
        )
    )

    tbl = Table(title=f"OB-Agent-Choice Smoke Check ({run_mode})")
    tbl.add_column("Tool")
    tbl.add_column("Scenarios")
    tbl.add_column("Clean/Repaired JSON")
    tbl.add_column("Mean Latency (ms)")
    tbl.add_column("Errors")
    for t in tools:
        mine = [r for r in recs if r.tool_id == t.id]
        ok_parse = sum(1 for r in mine if r.parse_status in ("clean_json", "repaired_json"))
        avg_lat = sum(r.latency_ms for r in mine) / max(len(mine), 1)
        errs = sum(1 for r in mine if r.error)
        tbl.add_row(t.display_name, str(len(mine)), f"{ok_parse}/{len(mine)}", f"{avg_lat:.1f}", str(errs))
    console.print(tbl)
    return 0


def _cmd_run(args: argparse.Namespace, root: Path) -> int:
    scenarios, d_sha, s_sha, snapshot = _ensure_dataset(root, args.offline_mock)
    all_tools = load_tool_configs(root, include_disabled=False)
    tools = _filter_tools(all_tools, args.tools, args.offline_mock, confirm_paid=args.confirm_paid)
    if not tools:
        console.print("[red]No eligible tools configured for run.[/red]")
        return 1

    arms: list[ArmName]
    if args.arms == "all":
        arms = list(ALL_ARMS)
    else:
        arms = [a.strip() for a in args.arms.split(",") if a.strip()]  # type: ignore[assignment]

    storage = StorageManager(root)
    run_mode: RunMode = "offline_fixture_preview" if args.offline_mock else "verified_live"

    if args.resume and not args.run_id:
        try:
            run_id = storage.resolve_run_id("latest", run_mode=run_mode)
        except FileNotFoundError:
            run_id = f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    else:
        run_id = args.run_id or f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    storage.register_run(
        run_id=run_id,
        run_mode=run_mode,
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        dataset_sha256=d_sha,
        snapshot_sha256=s_sha,
        metadata={"arms": arms, "tools": [t.id for t in tools], "limit": args.limit},
    )

    existing = storage.load_existing_trial_keys(run_id) if args.resume else set()
    tasks: list[tuple[Scenario, ArmName, ToolConfig]] = []
    for arm in arms:
        # Caveat scenarios already run unmodified in baseline_named; skip duplicate calls unless run standalone
        if arm == "caveat_scrutiny" and "baseline_named" in arms:
            continue
        arm_scenarios = select_scenarios_for_arm(scenarios, arm, limit=args.limit)
        for sc in arm_scenarios:
            for tool in tools:
                if (sc.scenario_id, arm, tool.id) in existing:
                    continue
                tasks.append((sc, arm, tool))

    console.print(
        f"[cyan]Executing {len(tasks)} trials[/cyan] (run_id={run_id}, mode={run_mode}, skipped_resumed={len(existing)})"
    )
    if tasks:
        asyncio.run(
            _execute_trials_async(
                tasks,
                snapshot,
                d_sha,
                s_sha,
                run_id,
                run_mode,
                args.offline_mock,
                concurrency=args.concurrency,
                storage=storage,
            )
        )
    console.print(f"[bold green]Run complete:[/bold green] {run_id}")
    return 0


def _cmd_watch(args: argparse.Namespace, root: Path) -> int:
    record = run_drift_watch(
        offline_mock=args.offline_mock,
        root=root,
        sentinel_size=args.sentinel_size,
    )
    console.print(
        f"[bold]Drift Watch ({record['run_mode']})[/bold]: status={record['status']} "
        f"sentinel_acc={record['sentinel_accuracy']*100:.1f}% "
        f"(p={record['mcnemar_p_vs_previous']:.4f}, upstream_changed={record['upstream_snapshot_changed']})"
    )
    if args.fail_on_drift and record["status"] == "DRIFT_DETECTED":
        return 1
    return 0


def _cmd_derive(args: argparse.Namespace, root: Path) -> int:
    board = build_and_publish_board(
        run_id=args.run_id,
        root=root,
        run_judge=not args.no_judge,
        judge_sample_rate=args.judge_sample_rate,
        max_audits_per_judge=args.max_audits_per_judge,
    )
    prov = board["provenance"]
    console.print(
        f"[bold green]Published OB-Agent-Choice artifacts[/bold green] "
        f"(run_id={prov['run_id']}, run_mode={prov['run_mode']}, "
        f"models={len(board['models'])}, trials={prov['total_trials']}, "
        f"judge_kappa={board['judge_audit']['cohens_kappa']:.3f})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m harness.run", description="OB-Agent-Choice Harness CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Ingest Openbenchmarks boards and generate 120 scenarios")
    p_init.add_argument("--offline-mock", action="store_true", help="Use pinned fallback snapshot offline")

    p_smoke = sub.add_parser("smoke", help="Validate env keys and run 3-scenario smoke test")
    p_smoke.add_argument("--tool", default="all", help="Tool ID or 'all'")
    p_smoke.add_argument("--offline-mock", action="store_true", help="Run with OfflineMockAdapter")

    p_run = sub.add_parser("run", help="Run evaluation arms across enabled tools")
    p_run.add_argument("--tools", default="all", help="Comma-separated tool IDs or 'all'")
    p_run.add_argument("--arms", default="all", help="Comma-separated arm names or 'all'")
    p_run.add_argument("--limit", type=int, default=None, help="Limit total scenarios (stratified)")
    p_run.add_argument("--concurrency", type=int, default=2, help="Async concurrency limit")
    p_run.add_argument("--resume", action="store_true", help="Resume incomplete run from SQLite")
    p_run.add_argument("--run-id", default=None, help="Explicit run_id")
    p_run.add_argument("--offline-mock", action="store_true", help="Run offline fixture preview")
    p_run.add_argument("--confirm-paid", action="store_true", help="Authorize paid-tier models")

    p_watch = sub.add_parser("watch", help="Run autonomous drift monitor")
    p_watch.add_argument("--offline-mock", action="store_true", help="Use offline mock sentinel")
    p_watch.add_argument("--fail-on-drift", action="store_true", help="Exit 1 if drift detected")
    p_watch.add_argument("--sentinel-size", type=int, default=30, help="Number of sentinel scenarios (default 30)")

    p_derive = sub.add_parser("derive-full-run", help="Grade, audit, compute stats & publish web artifacts")
    p_derive.add_argument("--run-id", default="latest", help="Run ID or 'latest'")
    p_derive.add_argument("--no-judge", action="store_true", help="Skip Layer-2 LLM audit")
    p_derive.add_argument("--judge-sample-rate", type=float, default=0.25, help="Random audit sample rate (default 0.25)")
    p_derive.add_argument("--max-audits-per-judge", type=int, default=None, help="Cap total L2 judge calls per judge model")

    return parser


def run_cli(argv: Sequence[str] | None = None, root: Path | None = None) -> int:
    """Programmatic entry point used by __main__ and tests."""
    load_dotenv(override=False)
    base = root or repo_root()
    load_benchmark_config(base)
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "init":
        return _cmd_init(args, base)
    if args.command == "smoke":
        return _cmd_smoke(args, base)
    if args.command == "run":
        return _cmd_run(args, base)
    if args.command == "watch":
        return _cmd_watch(args, base)
    if args.command == "derive-full-run":
        return _cmd_derive(args, base)
    return 1


def main() -> None:
    sys.exit(run_cli())


if __name__ == "__main__":
    main()
