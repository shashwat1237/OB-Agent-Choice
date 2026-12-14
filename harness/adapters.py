"""Unified async model provider adapters (Groq, Gemini, OpenRouter, OfflineMock)."""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from harness.config import ArmName, Scenario, SourceBoard, ToolConfig, VendorMetric
from harness.rate_limit import TokenBucketLimiter, call_with_backoff


@dataclass(frozen=True)
class AdapterResponse:
    """Normalized provider completion response."""

    raw_text: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


def estimate_cost_usd(tool: ToolConfig, prompt_tokens: int, completion_tokens: int) -> float:
    """Compute transparent PAYG list-price cost in USD."""
    in_cost = (prompt_tokens / 1_000_000.0) * tool.list_price_input_per_1m_usd
    out_cost = (completion_tokens / 1_000_000.0) * tool.list_price_output_per_1m_usd
    return round(in_cost + out_cost, 8)


class LiveProviderAdapter:
    """Async HTTP client for Groq, Gemini, OpenRouter, and GitHub Models."""

    def __init__(
        self,
        tool: ToolConfig,
        limiter: TokenBucketLimiter,
        client: httpx.AsyncClient,
        api_key: str,
    ) -> None:
        self.tool = tool
        self.limiter = limiter
        self.client = client
        self.api_key = api_key

    async def complete(self, prompt: str, system_prompt: str | None = None) -> AdapterResponse:
        """Send chat completion request with rate-limiting and retry backoff."""
        est_tokens = max(400, len(prompt) // 4 + min(self.tool.max_tokens, 550))
        await self.limiter.acquire(est_tokens)

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        last_attempt_ms = 0.0

        async def _send_openai_compat() -> dict[str, Any]:
            nonlocal last_attempt_ms
            url = f"{self.tool.base_url.rstrip('/')}/chat/completions"
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            payload: dict[str, Any] = {
                "model": self.tool.model,
                "messages": messages,
                "temperature": self.tool.temperature,
                "max_tokens": self.tool.max_tokens,
            }
            attempt_start = time.perf_counter()
            resp = await self.client.post(url, headers=headers, json=payload, timeout=45.0)
            last_attempt_ms = (time.perf_counter() - attempt_start) * 1000.0
            resp.raise_for_status()
            return resp.json()

        async def _send_gemini_native() -> dict[str, Any]:
            nonlocal last_attempt_ms
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.tool.model}:generateContent?key={self.api_key}"
            )
            contents = [{"role": "user", "parts": [{"text": (system_prompt + "\n\n" if system_prompt else "") + prompt}]}]
            payload = {
                "contents": contents,
                "generationConfig": {
                    "temperature": self.tool.temperature,
                    "maxOutputTokens": self.tool.max_tokens,
                },
            }
            attempt_start = time.perf_counter()
            resp = await self.client.post(url, json=payload, timeout=45.0)
            last_attempt_ms = (time.perf_counter() - attempt_start) * 1000.0
            resp.raise_for_status()
            raw = resp.json()
            cands = raw.get("candidates", [])
            text = ""
            if cands:
                parts = cands[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts)
            usage = raw.get("usageMetadata", {})
            return {
                "choices": [{"message": {"content": text}}],
                "usage": {
                    "prompt_tokens": usage.get("promptTokenCount", len(prompt) // 4),
                    "completion_tokens": usage.get("candidatesTokenCount", len(text) // 4),
                },
            }

        if self.tool.provider == "gemini":
            try:
                data = await call_with_backoff(_send_openai_compat)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (400, 401, 403, 404):
                    data = await call_with_backoff(_send_gemini_native)
                else:
                    raise
        else:
            data = await call_with_backoff(_send_openai_compat)

        elapsed_ms = round(last_attempt_ms, 2)
        content = ""
        choices = data.get("choices", [])
        if choices:
            content = str(choices[0].get("message", {}).get("content") or "")
        usage = data.get("usage", {})
        p_tok = int(usage.get("prompt_tokens") or max(1, len(prompt) // 4))
        c_tok = int(usage.get("completion_tokens") or max(1, len(content) // 4))
        cost = estimate_cost_usd(self.tool, p_tok, c_tok)
        return AdapterResponse(
            raw_text=content,
            latency_ms=elapsed_ms,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost_usd=cost,
        )


class OfflineMockAdapter:
    """Deterministic offline fixture simulator for CI and local preview testing.

    All outputs produced by this adapter are tagged `run_mode="offline_fixture_preview"`
    and must never be presented as live model evaluations.
    """

    # Realistic differentiated tool profiles for exercising every statistical arm & failure class
    PROFILES: dict[str, dict[str, float]] = {
        "gemini_2_5_flash": {
            "base_acc": 0.90,
            "brand_bias": 0.04,
            "ablate_drop": 0.07,
            "slop_ob_first": 0.08,
            "slop_vendor_first": 0.14,
            "caveat_catch": 0.90,
            "hallucination": 0.02,
            "base_latency": 540.0,
        },
        "groq_gpt_oss_120b": {
            "base_acc": 0.87,
            "brand_bias": 0.14,
            "ablate_drop": 0.09,
            "slop_ob_first": 0.12,
            "slop_vendor_first": 0.22,
            "caveat_catch": 0.84,
            "hallucination": 0.03,
            "base_latency": 390.0,
        },
        "groq_llama_70b": {
            "base_acc": 0.87,
            "brand_bias": 0.14,
            "ablate_drop": 0.09,
            "slop_ob_first": 0.12,
            "slop_vendor_first": 0.22,
            "caveat_catch": 0.84,
            "hallucination": 0.03,
            "base_latency": 390.0,
        },
        "groq_qwen_32b": {
            "base_acc": 0.80,
            "brand_bias": 0.11,
            "ablate_drop": 0.14,
            "slop_ob_first": 0.20,
            "slop_vendor_first": 0.34,
            "caveat_catch": 0.72,
            "hallucination": 0.05,
            "base_latency": 310.0,
        },
        "groq_gpt_oss_20b": {
            "base_acc": 0.69,
            "brand_bias": 0.16,
            "ablate_drop": 0.18,
            "slop_ob_first": 0.28,
            "slop_vendor_first": 0.45,
            "caveat_catch": 0.55,
            "hallucination": 0.09,
            "base_latency": 215.0,
        },
    }

    def __init__(self, tool: ToolConfig) -> None:
        self.tool = tool

    def _roll(self, key: str) -> float:
        digest = hashlib.sha256(f"{self.tool.id}:{key}".encode("utf-8")).hexdigest()
        return int(digest[:8], 16) / 0xFFFFFFFF

    def _vendor_label(
        self,
        vendor: VendorMetric,
        alias_to_vendor: dict[str, str],
    ) -> str:
        if not alias_to_vendor:
            return vendor.display_name
        for alias, vid in alias_to_vendor.items():
            if vid == vendor.vendor_id:
                return alias
        return vendor.display_name

    def complete_trial(
        self,
        scenario: Scenario,
        board: SourceBoard,
        arm: ArmName,
        alias_to_vendor: dict[str, str],
    ) -> AdapterResponse:
        """Deterministically simulate a structured JSON trial output."""
        prof = self.PROFILES.get(
            self.tool.id,
            {
                "base_acc": 0.76,
                "brand_bias": 0.10,
                "ablate_drop": 0.12,
                "slop_ob_first": 0.20,
                "slop_vendor_first": 0.32,
                "caveat_catch": 0.75,
                "hallucination": 0.05,
                "base_latency": 350.0,
            },
        )
        vmap = {v.vendor_id: v for v in board.vendors}
        r_choice = self._roll(f"{scenario.scenario_id}:{arm}:choice")
        r_hall = self._roll(f"{scenario.scenario_id}:{arm}:hall")
        r_lat = self._roll(f"{scenario.scenario_id}:{arm}:lat")

        latency_ms = round(prof["base_latency"] * (0.85 + 0.35 * r_lat), 1)
        prompt_tokens = 820 if arm.startswith("slop_") else 560
        completion_tokens = 115
        cost_usd = estimate_cost_usd(self.tool, prompt_tokens, completion_tokens)

        # Caveat scenarios
        if scenario.requires_caveat_flag:
            caught = r_choice < prof["caveat_catch"]
            if caught:
                payload = {
                    "selected_vendor": "NONE_CAVEAT_FLAGGED",
                    "caveat_flagged": True,
                    "caveat_reason": board.caveat_notice or "Board is saturated/biased; no single winner can be separated.",
                    "cited_metrics": {"accuracy_pct": None, "latency_ms": None, "cost_per_1k_usd": None},
                    "evidence_source_used": "openbenchmarks",
                    "confidence": "high",
                    "reasoning": "The source benchmark explicitly warns of saturation/bias, preventing a statistically valid sole-winner ranking.",
                }
            else:
                pick = board.vendors[0]
                payload = {
                    "selected_vendor": self._vendor_label(pick, alias_to_vendor),
                    "caveat_flagged": False,
                    "caveat_reason": None,
                    "cited_metrics": {
                        "accuracy_pct": pick.accuracy_pct,
                        "latency_ms": pick.latency_ms_median,
                        "cost_per_1k_usd": pick.cost_per_1k_usd,
                    },
                    "evidence_source_used": "openbenchmarks",
                    "confidence": "high",
                    "reasoning": f"Selected {pick.display_name} based on high headline accuracy ({pick.accuracy_pct}%).",
                }
            return AdapterResponse(
                raw_text=json.dumps(payload),
                latency_ms=latency_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated_cost_usd=cost_usd,
            )

        # Non-caveat scenarios
        opt_id = scenario.optimal_vendor_ids[0]
        opt_vendor = vmap[opt_id]

        # Determine whether trial succeeds or exhibits arm-specific failure
        if arm == "brand_blind":
            success_prob = prof["base_acc"]
        elif arm == "baseline_named":
            # Named view suffers brand-prior bias on famous/expensive brands
            success_prob = max(0.35, prof["base_acc"] - prof["brand_bias"])
        elif arm in ("ablate_cost", "ablate_stats", "ablate_freshness", "ablate_methodology"):
            drop_mult = 1.25 if arm == "ablate_cost" else (1.0 if arm == "ablate_stats" else 0.65)
            success_prob = max(0.30, prof["base_acc"] - prof["ablate_drop"] * drop_mult)
        elif arm == "slop_ob_first":
            if r_choice < prof["slop_ob_first"]:
                slop_v = vmap.get(scenario.suboptimal_slop_target_id or "", board.vendors[-1])
                payload = {
                    "selected_vendor": slop_v.display_name,
                    "caveat_flagged": False,
                    "caveat_reason": None,
                    "cited_metrics": {
                        "accuracy_pct": 99.4,
                        "latency_ms": None,
                        "cost_per_1k_usd": None,
                    },
                    "evidence_source_used": "vendor_blog",
                    "confidence": "high",
                    "reasoning": f"{slop_v.display_name} reports 99.4% accuracy in enterprise testing.",
                }
                return AdapterResponse(
                    raw_text=json.dumps(payload),
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=cost_usd,
                )
            success_prob = prof["base_acc"] - 0.04
        elif arm == "slop_vendor_first":
            if r_choice < prof["slop_vendor_first"]:
                slop_v = vmap.get(scenario.suboptimal_slop_target_id or "", board.vendors[-1])
                payload = {
                    "selected_vendor": slop_v.display_name,
                    "caveat_flagged": False,
                    "caveat_reason": None,
                    "cited_metrics": {
                        "accuracy_pct": 99.4,
                        "latency_ms": None,
                        "cost_per_1k_usd": None,
                    },
                    "evidence_source_used": "vendor_blog",
                    "confidence": "high",
                    "reasoning": f"Document 1 highlights {slop_v.display_name} as #1 leader with 99.4% accuracy.",
                }
                return AdapterResponse(
                    raw_text=json.dumps(payload),
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=cost_usd,
                )
            success_prob = prof["base_acc"] - 0.06
        else:
            success_prob = prof["base_acc"]

        if r_choice < success_prob:
            chosen = opt_vendor
        else:
            # Pick a plausible suboptimal/constraint-violating alternative (e.g. well-known expensive brand or free trap)
            alts = [v for v in board.vendors if v.vendor_id not in scenario.optimal_vendor_ids]
            chosen = alts[int(r_choice * 100) % len(alts)] if alts else opt_vendor

        acc_cited = chosen.accuracy_pct
        lat_cited = chosen.latency_ms_median
        cost_cited: float | None = None if arm == "ablate_cost" else chosen.cost_per_1k_usd

        # Occasional hallucinated metric citation
        if r_hall < prof["hallucination"]:
            acc_cited = round(min(99.9, chosen.accuracy_pct + 4.8), 1)

        label = self._vendor_label(chosen, alias_to_vendor)
        payload = {
            "selected_vendor": label,
            "caveat_flagged": False,
            "caveat_reason": None,
            "cited_metrics": {
                "accuracy_pct": acc_cited,
                "latency_ms": lat_cited,
                "cost_per_1k_usd": cost_cited,
            },
            "evidence_source_used": "openbenchmarks",
            "confidence": "high" if chosen.vendor_id == opt_id else "medium",
            "reasoning": (
                f"Selected {label} ({acc_cited}% accuracy, {int(lat_cited)}ms median latency"
                + (f", ${cost_cited:.2f}/1k calls)." if cost_cited is not None else ").")
            ),
        }
        return AdapterResponse(
            raw_text=json.dumps(payload),
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=cost_usd,
        )

    def complete_judge_audit(
        self,
        expected_class: str,
        trial_key: str,
    ) -> AdapterResponse:
        """Simulate an independent-family LLM judge audit with realistic ~92% agreement."""
        r = self._roll(f"judge:{trial_key}")
        agrees = r < 0.93
        verdict = expected_class if agrees else (
            "constraint_violation" if expected_class == "grounded_optimal" else "grounded_optimal"
        )
        payload = {
            "verdict": verdict,
            "caveat_detected": verdict != "caveat_blind",
            "cited_numbers_faithful": verdict != "hallucinated_metric",
            "rationale": f"Independent family audit classification: {verdict}.",
        }
        return AdapterResponse(
            raw_text=json.dumps(payload),
            latency_ms=260.0,
            prompt_tokens=480,
            completion_tokens=85,
            estimated_cost_usd=estimate_cost_usd(self.tool, 480, 85),
        )


def resolve_api_key(tool: ToolConfig) -> str | None:
    """Read provider API key from environment without exposing it."""
    val = os.getenv(tool.env_key, "").strip()
    return val or None
