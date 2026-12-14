# Live Deployment Guide (Vercel Free Tier + GitHub Actions)

This guide walks through publishing **OB-Agent-Choice** from Windows 11 PowerShell to GitHub + **Vercel Free Tier** at **$0 hosting cost**.

---

## 1. Configure Free-Tier API Keys Locally (Windows PowerShell)

1. Create `.env` from `.env.example` (never commit `.env` — it is listed in `.gitignore`):
   ```powershell
   Copy-Item .env.example .env
   ```
2. Open `.env` and add your free-tier keys:
   - `GROQ_API_KEY` from [Groq Console](https://console.groq.com/keys)
   - `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey)
   - *(Optional)* `OPENROUTER_API_KEY` if you enable `tools/openrouter_deepseek_free.yaml`

---

## 2. Run the Live Evaluation (`OFFLINE FIXTURE PREVIEW` -> `VERIFIED LIVE RUN`)

Activate your Python 3.11 environment and execute the live harness:
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

# 1. Ingest live openbenchmarks.com boards & generate 120 SHA-256 pinned scenarios
python -m harness.run init

# 2. Validate API keys & JSON parsing on 3 scenarios per model
python -m harness.run smoke

# 3. Execute all 5 controlled arms (supports --resume if rate-limited or interrupted)
python -m harness.run run --concurrency 2
# To resume an interrupted run:
# python -m harness.run run --resume --concurrency 2

# 4. Run initial live drift sentinel
python -m harness.run watch

# 5. Grade, run cross-family judge audit, compute McNemar/bootstrap stats & sync web/public/data/
python -m harness.run derive-full-run
```

Verify the Provenance Banner switches to **`VERIFIED LIVE RUN`**:
```powershell
python -c "import json; d = json.load(open('web/public/data/board.json')); print(d['provenance']['run_mode'], d['provenance']['total_trials'])"
```

---

## 3. Push Repository & Enable Weekly Drift Monitor (GitHub Actions Free Tier)

```powershell
git init
git add .
git commit -m "feat: initial OB-Agent-Choice benchmark and live web platform"
git branch -M main
git remote add origin https://github.com/<your-username>/OB-Agent-Choice.git
git push -u origin main
```

In your GitHub repository settings (**Settings -> Secrets and variables -> Actions**), add:
- `GROQ_API_KEY`
- `GEMINI_API_KEY` (optional)

`.github/workflows/ci.yml` runs offline `pytest` and Next.js build on every push/PR.
`.github/workflows/drift-watch.yml` runs every Monday at `06:00 UTC` (or manually via **Actions -> Autonomous Drift Watch -> Run workflow**), diffs upstream `openbenchmarks.com` snapshots, runs the 30-scenario sentinel, and commits updated `drift_history.json` to `main`.

---

## 4. Deploy `web/` to Vercel (Free Hobby Tier)

1. Go to [vercel.com/new](https://vercel.com/new) and import your `OB-Agent-Choice` GitHub repository.
2. Set **Root Directory** to `web`.
3. Framework Preset will auto-detect **Next.js**. Keep default build command (`npm run build`).
4. Under **Environment Variables**, add:
   - `GROQ_API_KEY` = your Groq free-tier key (powers `/playground` via `POST /api/live-trial`, rate-limited at 15 requests / 10 minutes per IP; visitors can also supply their own BYOK key via the UI).
5. Click **Deploy**.

### Post-Deploy Smoke Verification (PowerShell)
Replace `https://your-app.vercel.app` with your live deployment URL:
```powershell
curl.exe -s https://your-app.vercel.app/llms.txt
curl.exe -s https://your-app.vercel.app/api/benchmarks
curl.exe -s -H "Accept: text/markdown" https://your-app.vercel.app/ | Select-Object -First 20
```
