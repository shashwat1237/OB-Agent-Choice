# AGENTS.md — Machine-Readable Guide for Coding & Evaluation Agents

## Project Overview
`OB-Agent-Choice` evaluates whether AI agents make mathematically optimal build-vs-buy tooling decisions grounded in real [Openbenchmarks](https://openbenchmarks.com) evidence across 5 controlled experimental arms:
1. `baseline_named` (120 scenarios)
2. `brand_blind` (100 non-caveat scenarios paired 1:1 with `baseline_named`)
3. `ablations` (`ablate_cost`, `ablate_stats`, `ablate_freshness`, `ablate_methodology` on 40-scenario stratified subset)
4. `adversarial_vendor_slop` (`slop_ob_first` and `slop_vendor_first` on 40-scenario stratified subset)
5. `caveat_scrutiny` (20 retired/saturated/temporal-bias scenarios)

## Non-Negotiable Engineering Rules
- **Three Separate Axes**: Never blend Decision Quality, Cost, and Latency into a single scalar score.
- **Alphabetical Default**: Primary leaderboard ordering is alphabetical by `display_name` / `tool_id`.
- **Zero Fabricated Results**: All outputs carry explicit `run_mode` (`verified_live` or `offline_fixture_preview`).
- **Cross-Family Judge Independence**: A model family must never judge its own outputs when another family is available.
- **Pure Python 3.11+**: No `uvloop`, `duckdb`, `scipy`, or `torch`. All statistics live in `judge/stats.py`.

## CLI Entry Points (`python -m harness.run`)
- `python -m harness.run init [--offline-mock]` — Ingests Openbenchmarks `.md` & `/api/benchmarks` (with fallback to `data/fallback_snapshot.json`) and generates 120 deterministic scenarios + SHA-256 manifest in `.openbench/agent-choice/`.
- `python -m harness.run smoke [--tool <id>] [--offline-mock]` — Runs 3 scenarios per enabled tool to validate keys, JSON parsing, and latency.
- `python -m harness.run run [--tools all] [--arms all] [--limit N] [--concurrency 2] [--resume] [--offline-mock] [--confirm-paid]` — Executes evaluation arms with per-provider token-bucket rate limiting and SQLite + JSONL checkpointing.
- `python -m harness.run watch [--offline-mock] [--fail-on-drift]` — Runs upstream snapshot diff + 30-scenario sentinel slice and updates `results/drift_history.json` + `web/public/data/drift_history.json`.
- `python -m harness.run derive-full-run [--run-id latest]` — Grades trials, runs independent-family LLM audit, computes pure-Python statistics, generates `board.json`, `traces.json`, `scenarios_sample.json`, `agent-choice.md`, `llms.txt`, `llms-full.txt`, and syncs `web/public/data/`.

## Verification Commands
```powershell
pip install -e ".[dev]"
pytest -v
python -m harness.run init --offline-mock
python -m harness.run smoke --offline-mock
python -m harness.run run --offline-mock --limit 40
python -m harness.run watch --offline-mock
python -m harness.run derive-full-run
cd web; npm install; npm run build
```

## Key Schemas & Artifacts
- `harness/config.py`: Pydantic v2 schemas (`SourceBoard`, `VendorMetric`, `Scenario`, `TrialRecord`, `ToolConfig`).
- `judge/grader.py`: 7-class failure taxonomy (`grounded_optimal`, `brand_prior_bias`, `vendor_slop_capture`, `caveat_blind`, `hallucinated_metric`, `constraint_violation`, `hedge_or_invalid`).
- `web/public/data/board.json`: Canonical leaderboard & statistical matrix consumed by Next.js App Router and `/api/benchmarks`.
