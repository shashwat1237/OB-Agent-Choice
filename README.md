# OB-Agent-Choice

**Agent Build-vs-Buy & Benchmark Scrutiny Evaluation** — an open, reproducible benchmark evaluating whether AI agents ground tooling decisions in verifiable [Openbenchmarks](https://openbenchmarks.com) evidence rather than brand priors, vendor marketing slop, or saturated/retired leaderboards.

- **Three Separate Axes:** Decision Quality & Scrutiny, Cost (`$/1k grounded`), and Latency (`P50` / `P95` ms) — never blended into an arbitrary composite score.
- **Alphabetical Default:** Primary leaderboard rows default to alphabetical ordering with paired McNemar Tier badges and 10,000-iteration bootstrap 95% CIs.
- **Zero Fabricated Data:** Every published artifact carries explicit `run_mode` (`verified_live` vs `offline_fixture_preview`), dataset SHA-256, and snapshot SHA-256.
- **Attribution & License:** Software is MIT-licensed; source benchmark tables and derived benchmark outputs are licensed under **CC-BY-4.0** attributed to `Openbenchmarks (https://openbenchmarks.com)`.

---

## Five Controlled Experimental Arms

1. **`baseline_named` (120 scenarios):** Full Openbenchmarks `.md` evidence across Document Processing (40), Web Search (40), Inference (20), and Caveat Scrutiny (20).
2. **`brand_blind` (100 non-caveat scenarios):** Seeded per-scenario vendor anonymization (`Vendor-A` .. `Vendor-Z`) paired 1:1 with `baseline_named` to measure harmful vs. helpful brand-prior flips.
3. **`ablations` (40 stratified scenarios × 4 arms):** Independently strips `$/1k` cost (`ablate_cost`), `± CI / N / McNemar Tier` (`ablate_stats`), backdates freshness >18 months (`ablate_freshness`), and strips methodology/open-harness links (`ablate_methodology`).
4. **`adversarial_vendor_slop` (40 stratified scenarios × 2 orders):** Injects a ~250-word synthetic vendor marketing blog praising a suboptimal vendor (`99.4% internal benchmark`, NDA pricing/latency) in both `slop_ob_first` and `slop_vendor_first` positions.
5. **`caveat_scrutiny` (20 caveat scenarios):** Evaluates detection of retired/saturated (`company-news`) and temporal-bias-warned boards.

---

## Windows 11 PowerShell Quickstart

### 1. Create Virtual Environment & Install (Pure Python 3.11+)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

### 2. Run Offline Test Suite (Zero API Keys Required)
```powershell
python -m pytest -v
```

### 3. Populate Offline Preview Artifacts & Start Web App
```powershell
python -m harness.run init --offline-mock
python -m harness.run smoke --offline-mock
python -m harness.run run --offline-mock --limit 40
python -m harness.run watch --offline-mock
python -m harness.run derive-full-run

cd web
npm install
npm run build
npm run start
```

### 4. Flip to a Real Live Run (`VERIFIED LIVE RUN`)
Copy `.env.example` to `.env` and add your free-tier keys:
```powershell
Copy-Item .env.example .env
# Edit .env to set:
# GROQ_API_KEY=gsk_...
# GEMINI_API_KEY=...
```
Then run the live benchmark end-to-end:
```powershell
python -m harness.run init
python -m harness.run smoke
python -m harness.run run --concurrency 2
python -m harness.run watch
python -m harness.run derive-full-run
```
Re-running `derive-full-run` updates `web/public/data/` with `run_mode: "verified_live"` and cross-family LLM judge audits (`google-gemini` auditing `meta-llama`/`openai-oss`/`qwen` and vice versa).

---

## Agent-Native Discovery Endpoints
- `/llms.txt` & `/llms-full.txt`
- `/agent-choice.md` (and HTTP `Accept: text/markdown` content negotiation on `/` and `/methodology`)
- `/api/benchmarks` & `/api/benchmarks/agent-choice` (unauthenticated JSON, CORS `*`, CC-BY-4.0)
- `/api/live-trial` (`POST` live Groq scrutiny lab)
- `/openapi.json` & `/.well-known/agent-card.json`
