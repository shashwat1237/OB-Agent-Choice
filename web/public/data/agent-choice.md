# OB-Agent-Choice Benchmark Report

> **Run Mode:** `verified_live` | **Generated:** 2026-12-14T18:21:51Z | **Dataset SHA-256:** `e3dcc1bb7ccf`
> **Attribution:** Source benchmark evidence ingested from Openbenchmarks (https://openbenchmarks.com) under CC-BY-4.0.

## Empirical Headline Findings

- **Top Grounded Decision Rate:** `75.0%` — GPT-OSS 120B (Groq) (95% CI 55.0–90.0%, Tier 1)
- **Largest Brand-Prior Flip:** `41.7%` — GPT-OSS 20B (Groq) flipped on 4 harmful + 1 helpful pairs (McNemar p=0.375)
- **Highest-Impact Evidence Ablation:** `-33.3 pp` — Mean accuracy drop across models under ablate cost
- **Peak Vendor-Slop Capture · Judge κ:** `0.0% · κ=0.51` — GPT-OSS 120B (Groq) worst slop capture; L1/L2 agreement 76.6%

## Three-Axis Primary Leaderboard (Alphabetical Order)

> Decision Quality, Cost, and Latency are reported on three separate axes and are never blended into an arbitrary composite score.

| Model | Tier | Grounded Optimal (95% CI) | Brand-Blind | Brand Flip | Slop Capture | Caveat Catch | $/1k Decisions | $/1k Grounded | Median Latency | P95 Latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GPT-OSS 120B (Groq) | Tier 1 | 75.0% (55.0–90.0%) | 91.7% | 33.3% | 0.0% | 87.5% | $0.782 | $1.043 | 2913 ms | 15892 ms |
| GPT-OSS 20B (Groq) | Tier 1 | 70.0% (50.0–90.0%) | 83.3% | 41.7% | 0.0% | 93.8% | $0.484 | $0.691 | 1211 ms | 2649 ms |
| Qwen3.8 27B (Groq) | Tier 1 | 65.0% (45.0–85.0%) | 58.3% | 33.3% | 0.0% | 100.0% | $0.598 | $0.920 | 1352 ms | 33424 ms |

## Independent-Family LLM Judge Audit

- Audited trials: **64**
- Raw agreement (Layer 1 Deterministic vs Layer 2 Cross-Family Judge): **76.6%**
- Cohen's κ: **0.506**

## Source Openbenchmarks Boards

- **Document Processing Benchmark: Parsers on Redlined Contracts (2026)** (`active`, N=1500, updated Nov 26, 2026) — https://openbenchmarks.com/document-processing
- **Web Search API Benchmark for LLM Agents (2026)** (`active`, N=445, updated 2 Dec 2026) — https://openbenchmarks.com/web-search
- **LLM Inference Provider Benchmark 2026 (GLM 5.3 Flash)** (`active`, N=600, updated Sep 3, 2026) — https://openbenchmarks.com/inference
- **Company News Search Benchmark (Retired - Saturated)** (`retired_saturated`, N=300, updated 2 Dec 2026) — https://openbenchmarks.com/company-news
- **Company News & Enrichment Benchmark (Temporal-Bias Warning)** (`known_bias_warning`, N=300, updated 2 Dec 2026) — https://openbenchmarks.com/company-news
