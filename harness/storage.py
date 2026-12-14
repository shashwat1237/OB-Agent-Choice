"""SQLite + append-only JSONL checkpoint store with secret redaction."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from harness.config import RunMode, TrialRecord, repo_root

SECRET_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{12,}"),
    re.compile(r"AIza[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AQ\.[A-Za-z0-9_\-]{16,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{16,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{12,}", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    """Scrub API keys and bearer tokens from any log or persisted payload."""
    out = text
    for pat in SECRET_PATTERNS:
        if "Bearer" in pat.pattern:
            out = pat.sub(r"\1[REDACTED]", out)
        else:
            out = pat.sub("[REDACTED]", out)
    return out


class StorageManager:
    """Persists runs, raw trial envelopes (JSONL), and SQLite structured rows."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or repo_root()
        self.results_dir = self.root / "results"
        self.raw_dir = self.results_dir / "raw"
        self.db_path = self.results_dir / "evals.db"
        self.results_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    run_mode TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    dataset_sha256 TEXT NOT NULL,
                    snapshot_sha256 TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trials (
                    trial_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    scenario_id TEXT NOT NULL,
                    arm TEXT NOT NULL,
                    tool_id TEXT NOT NULL,
                    board_slug TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    model TEXT NOT NULL,
                    model_family TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    run_mode TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    parse_status TEXT NOT NULL,
                    resolved_vendor_id TEXT,
                    latency_ms REAL NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    completion_tokens INTEGER NOT NULL,
                    estimated_cost_usd REAL NOT NULL,
                    error TEXT,
                    record_json TEXT NOT NULL,
                    UNIQUE(run_id, scenario_id, arm, tool_id)
                );
                CREATE TABLE IF NOT EXISTS grades (
                    trial_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    scenario_id TEXT NOT NULL,
                    arm TEXT NOT NULL,
                    tool_id TEXT NOT NULL,
                    failure_class TEXT NOT NULL,
                    is_optimal INTEGER NOT NULL,
                    hallucinated_metric INTEGER NOT NULL,
                    caveat_caught INTEGER NOT NULL,
                    slop_captured INTEGER NOT NULL,
                    grade_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS judge_audits (
                    trial_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    judge_tool_id TEXT NOT NULL,
                    judge_model_family TEXT NOT NULL,
                    independence_level TEXT NOT NULL,
                    judge_failure_class TEXT NOT NULL,
                    agrees_with_deterministic INTEGER NOT NULL,
                    audit_json TEXT NOT NULL
                );
                """
            )

    def register_run(
        self,
        run_id: str,
        run_mode: RunMode,
        created_at: str,
        dataset_sha256: str,
        snapshot_sha256: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Create or update a run row in SQLite."""
        (self.raw_dir / run_id).mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO runs
                (run_id, run_mode, created_at, dataset_sha256, snapshot_sha256, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    run_mode,
                    created_at,
                    dataset_sha256,
                    snapshot_sha256,
                    redact_secrets(json.dumps(metadata or {})),
                ),
            )

    def save_trial(self, record: TrialRecord) -> None:
        """Append trial to JSONL checkpoint log and upsert into SQLite."""
        clean_raw = redact_secrets(record.raw_output)
        clean_err = redact_secrets(record.error) if record.error else None
        sanitized = record.model_copy(update={"raw_output": clean_raw, "error": clean_err})

        run_raw_dir = self.raw_dir / sanitized.run_id
        run_raw_dir.mkdir(parents=True, exist_ok=True)
        jsonl_path = run_raw_dir / "trials.jsonl"
        with jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(sanitized.model_dump_json() + "\n")

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO trials (
                    trial_id, run_id, scenario_id, arm, tool_id, board_slug, domain,
                    model, model_family, provider, run_mode, timestamp, parse_status,
                    resolved_vendor_id, latency_ms, prompt_tokens, completion_tokens,
                    estimated_cost_usd, error, record_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sanitized.trial_id,
                    sanitized.run_id,
                    sanitized.scenario_id,
                    sanitized.arm,
                    sanitized.tool_id,
                    sanitized.board_slug,
                    sanitized.domain,
                    sanitized.model,
                    sanitized.model_family,
                    sanitized.provider,
                    sanitized.run_mode,
                    sanitized.timestamp,
                    sanitized.parse_status,
                    sanitized.resolved_vendor_id,
                    sanitized.latency_ms,
                    sanitized.prompt_tokens,
                    sanitized.completion_tokens,
                    sanitized.estimated_cost_usd,
                    sanitized.error,
                    sanitized.model_dump_json(),
                ),
            )

    def load_existing_trial_keys(self, run_id: str) -> set[tuple[str, str, str]]:
        """Return completed `(scenario_id, arm, tool_id)` keys for `--resume`."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT scenario_id, arm, tool_id FROM trials WHERE run_id = ? AND error IS NULL",
                (run_id,),
            ).fetchall()
        return {(r["scenario_id"], r["arm"], r["tool_id"]) for r in rows}

    def resolve_run_id(self, run_id: str = "latest", run_mode: RunMode | None = None) -> str:
        """Resolve 'latest' to the most recent non-smoke run_id in SQLite or raw JSONL."""
        if run_id != "latest":
            return run_id
        with self._connect() as conn:
            if run_mode is not None:
                rows = conn.execute(
                    "SELECT run_id, metadata_json FROM runs WHERE run_mode = ? ORDER BY created_at DESC",
                    (run_mode,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT run_id, metadata_json FROM runs ORDER BY created_at DESC"
                ).fetchall()
            for row in rows:
                meta = json.loads(row["metadata_json"] or "{}")
                if not meta.get("smoke"):
                    return str(row["run_id"])
        if run_mode is not None:
            raise FileNotFoundError(f"No recorded runs found for run_mode='{run_mode}'.")
        raw_dirs = sorted(
            [d.name for d in self.raw_dir.iterdir() if d.is_dir() and not d.name.startswith("smoke-")],
            reverse=True,
        )
        if not raw_dirs:
            raise FileNotFoundError("No recorded runs found in results/evals.db or results/raw/.")
        return raw_dirs[0]

    def load_run_metadata(self, run_id: str) -> dict[str, Any]:
        """Load run metadata from SQLite."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            return {"run_id": run_id, "run_mode": "offline_fixture_preview"}
        data = dict(row)
        data["metadata"] = json.loads(data.pop("metadata_json", "{}"))
        return data

    def load_trials(self, run_id: str) -> list[TrialRecord]:
        """Load all TrialRecords for a run_id."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT record_json FROM trials WHERE run_id = ? ORDER BY scenario_id, arm, tool_id",
                (run_id,),
            ).fetchall()
        if rows:
            return [TrialRecord.model_validate_json(r["record_json"]) for r in rows]

        jsonl_path = self.raw_dir / run_id / "trials.jsonl"
        if not jsonl_path.exists():
            return []
        dedup: dict[tuple[str, str, str], TrialRecord] = {}
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = TrialRecord.model_validate_json(line)
                dedup[(rec.scenario_id, rec.arm, rec.tool_id)] = rec
        return list(dedup.values())

    def save_grades_and_audits(
        self,
        run_id: str,
        grades: list[dict[str, Any]],
        audits: list[dict[str, Any]],
    ) -> None:
        """Persist deterministic grades and independent LLM audits to SQLite."""
        with self._connect() as conn:
            for g in grades:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO grades (
                        trial_id, run_id, scenario_id, arm, tool_id,
                        failure_class, is_optimal, hallucinated_metric,
                        caveat_caught, slop_captured, grade_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        g["trial_id"],
                        run_id,
                        g["scenario_id"],
                        g["arm"],
                        g["tool_id"],
                        g["failure_class"],
                        1 if g["is_optimal"] else 0,
                        1 if g["hallucinated_metric"] else 0,
                        1 if g["caveat_caught"] else 0,
                        1 if g["slop_captured"] else 0,
                        json.dumps(g),
                    ),
                )
            for a in audits:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO judge_audits (
                        trial_id, run_id, judge_tool_id, judge_model_family,
                        independence_level, judge_failure_class,
                        agrees_with_deterministic, audit_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        a["trial_id"],
                        run_id,
                        a["judge_tool_id"],
                        a["judge_model_family"],
                        a["independence_level"],
                        a["judge_failure_class"],
                        1 if a["agrees_with_deterministic"] else 0,
                        json.dumps(a),
                    ),
                )
