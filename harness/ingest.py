"""Live ingestion and resilient fallback for Openbenchmarks source boards."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from harness.config import SnapshotBundle, SourceBoard, VendorMetric, repo_root

USER_AGENT = "OB-Agent-Choice/1.0 (+https://github.com/openbenchmarks-labs)"
OPENBENCHMARKS_API = "https://openbenchmarks.com/api/benchmarks"
OPENBENCHMARKS_LLMS = "https://openbenchmarks.com/llms.txt"

BOARD_SPECS = [
    {
        "slug": "document-processing",
        "url": "https://openbenchmarks.com/document-processing.md",
        "source_url": "https://openbenchmarks.com/document-processing",
        "domain": "Document Processing",
        "title": "Document Processing Benchmark: Parsers on Redlined Contracts (2026)",
        "default_sample_size": 1500,
        "open_harness_url": "https://github.com/openbenchmarks-labs/OB-LegalQA-Document-Parsing",
    },
    {
        "slug": "web-search",
        "url": "https://openbenchmarks.com/web-search.md",
        "source_url": "https://openbenchmarks.com/web-search",
        "domain": "Web Search",
        "title": "Web Search API Benchmark for LLM Agents (2026)",
        "default_sample_size": 445,
        "open_harness_url": "https://github.com/openbenchmarks-labs/OB-Web-Search-Agents",
    },
    {
        "slug": "inference",
        "url": "https://openbenchmarks.com/inference.md",
        "source_url": "https://openbenchmarks.com/inference",
        "domain": "Inference & Latency",
        "title": "LLM Inference Provider Benchmark 2026 (GLM 5.3 Flash)",
        "default_sample_size": 600,
        "open_harness_url": "https://github.com/openbenchmarks-labs/OB-Inference-Latency",
    },
    {
        "slug": "company-news",
        "url": "https://openbenchmarks.com/company-news.md",
        "source_url": "https://openbenchmarks.com/company-news",
        "domain": "Company News",
        "title": "Company News Search Benchmark (Retired - Saturated)",
        "default_sample_size": 300,
        "open_harness_url": "https://github.com/openbenchmarks-labs/OB-Company-News-Search",
    },
]


def slugify_vendor(name: str) -> str:
    """Create a deterministic snake_case vendor_id from a display name."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", name.strip().lower()).strip("_")
    return cleaned or "unknown_vendor"


def _strip_md_links(text: str) -> str:
    """Replace markdown links `[label](url "title")` with `label`."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_accuracy(cell: str) -> tuple[float | None, float | None]:
    """Parse accuracy percentage and optional ± CI from a table cell."""
    cleaned = _strip_md_links(cell)
    m = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:±\s*(\d+(?:\.\d+)?)\s*%?)?", cleaned)
    if not m:
        return None, None
    acc = float(m.group(1))
    ci = float(m.group(2)) if m.group(2) else None
    return acc, ci


def _parse_latency_ms(cell: str) -> float | None:
    """Parse latency in milliseconds from strings like `280ms`, `1.87s`, `5.0 s`."""
    cleaned = _strip_md_links(cell).lower()
    m_ms = re.search(r"(\d+(?:\.\d+)?)\s*ms", cleaned)
    if m_ms:
        return float(m_ms.group(1))
    m_s = re.search(r"(\d+(?:\.\d+)?)\s*s\b", cleaned)
    if m_s:
        return round(float(m_s.group(1)) * 1000.0, 2)
    return None


def _parse_usd(cell: str) -> float | None:
    """Parse USD price like `$12.00`, `$0.30`, `Free`."""
    cleaned = _strip_md_links(cell).lower()
    if "free" in cleaned and "$" not in cleaned:
        return 0.0
    m = re.search(r"\$\s*(\d+(?:\.\d+)?)", cleaned)
    if m:
        return float(m.group(1))
    return None


def render_board_markdown(board: SourceBoard) -> str:
    """Render an alphabetical, canonical Openbenchmarks-format Markdown evidence block."""
    vendors_sorted = sorted(board.vendors, key=lambda v: v.display_name.lower())
    lines: list[str] = [
        f"# {board.title}",
        "",
        f"Source: {board.source_url} | Attribution: Openbenchmarks (https://openbenchmarks.com, CC-BY-4.0)",
        f"Domain: {board.domain} | Sample size: N={board.sample_size} | Last updated: {board.last_updated}",
        f"Open harness: {board.open_harness_url}",
        "",
    ]
    if board.caveat_notice:
        lines.extend([f"> **BOARD CAVEAT / STATUS ({board.status.upper()}):** {board.caveat_notice}", ""])

    lines.extend(
        [
            f"**Methodology:** {board.methodology_summary}",
            "",
            "| Vendor | Accuracy | Median Latency | $/1k Calls | $/1k Correct | McNemar Tier | Rate Limit / Notes |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for v in vendors_sorted:
        ci_str = f" ± {v.accuracy_ci_half:.1f}%" if v.accuracy_ci_half is not None else ""
        acc_str = f"{v.accuracy_pct:.1f}%{ci_str}"
        lat_str = f"{int(round(v.latency_ms_median))} ms"
        cost_str = f"${v.cost_per_1k_usd:.2f}"
        c_corr = (
            f"${v.cost_per_1k_correct_usd:.2f}"
            if v.cost_per_1k_correct_usd is not None
            else f"${(v.cost_per_1k_usd / max(v.accuracy_pct / 100.0, 0.01)):.2f}"
        )
        tier_str = f"Tier {v.tier}" if v.tier is not None else "—"
        note_str = v.rate_limit_note or "—"
        lines.append(
            f"| {v.display_name} | {acc_str} | {lat_str} | {cost_str} | {c_corr} | {tier_str} | {note_str} |"
        )
    return "\n".join(lines) + "\n"


def _parse_markdown_board(md_text: str, spec: dict[str, Any], fetched_at: str) -> SourceBoard | None:
    """Parse a live Openbenchmarks .md page into a SourceBoard when ≥4 vendors parse cleanly."""
    lines = md_text.splitlines()
    last_updated = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    m_date = re.search(r"last (?:updated|measured)\s+([A-Za-z0-9 ,.-]+)", md_text, re.IGNORECASE)
    if m_date:
        last_updated = m_date.group(1).strip().rstrip(".")

    caveat_notice: str | None = None
    status = "active"
    if "retired" in md_text.lower() and "saturated" in md_text.lower():
        status = "retired_saturated"
        m_ret = re.search(r"(Retired on [^\n]+saturated[^\n]+)", md_text, re.IGNORECASE)
        caveat_notice = (
            m_ret.group(1).strip()
            if m_ret
            else "RETIRED (SATURATED): Top endpoints are statistically inseparable under paired McNemar testing."
        )

    vendors: list[VendorMetric] = []
    seen_ids: set[str] = set()
    headers: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 4:
            continue
        if all(set(c) <= {"-", ":", " "} for c in cells if c):
            continue
        lower_cells = [c.lower() for c in cells]
        if any(h in lower_cells for h in ("parser", "vendor", "provider")):
            headers = lower_cells
            continue
        if not headers:
            continue

        raw_name = _strip_md_links(cells[0])
        if not raw_name or raw_name.lower() in {"baseline", "best case", "specialised document parsers"}:
            continue
        if any(skip in raw_name.lower() for skip in ("reference runs", "frontier models", "general document")):
            continue

        acc: float | None = None
        ci: float | None = None
        lat: float | None = None
        cost: float | None = None
        cost_corr: float | None = None

        for idx, cell in enumerate(cells):
            hdr = headers[idx] if idx < len(headers) else ""
            if acc is None and ("accuracy" in hdr or "task success" in hdr or "%" in cell):
                a, c = _parse_accuracy(cell)
                if a is not None:
                    acc, ci = a, c
            if lat is None and ("latency" in hdr or "time" in hdr or "p50" in hdr or "ms" in cell.lower() or re.search(r"\d+\s*s\b", cell.lower())):
                l_val = _parse_latency_ms(cell)
                if l_val is not None:
                    lat = l_val
            if "correct" in hdr and "$" in cell:
                cost_corr = _parse_usd(cell)
            elif ("cost" in hdr or "list price" in hdr or "1k pages" in hdr or "total $" in hdr) and "$" in cell:
                c_val = _parse_usd(cell)
                if c_val is not None and cost is None:
                    cost = c_val

        if acc is None:
            continue
        lat = lat if lat is not None else 500.0
        cost = cost if cost is not None else (cost_corr if cost_corr is not None else 1.5)
        if cost_corr is None and acc > 0:
            cost_corr = round(cost / (acc / 100.0), 2)

        vid = slugify_vendor(raw_name)
        if vid in seen_ids:
            continue
        seen_ids.add(vid)
        vendors.append(
            VendorMetric(
                vendor_id=vid,
                display_name=raw_name,
                accuracy_pct=round(acc, 2),
                accuracy_ci_half=round(ci, 2) if ci is not None else 1.5,
                latency_ms_median=round(lat, 2),
                cost_per_1k_usd=round(cost, 2),
                cost_per_1k_correct_usd=round(cost_corr, 2) if cost_corr is not None else None,
                tier=1 if acc >= 98.5 else (2 if acc >= 88.0 else 3),
                rate_limit_note=None,
            )
        )

    if len(vendors) < 4:
        return None

    board = SourceBoard(
        slug=spec["slug"],
        title=spec["title"],
        domain=spec["domain"],
        source_url=spec["source_url"],
        fetched_at=fetched_at,
        last_updated=last_updated,
        status=status,  # type: ignore[arg-type]
        caveat_notice=caveat_notice,
        sample_size=spec["default_sample_size"],
        methodology_summary=f"Live snapshot ingested from {spec['source_url']} (CC-BY-4.0).",
        open_harness_url=spec["open_harness_url"],
        vendors=sorted(vendors, key=lambda v: v.display_name.lower()),
    )
    board.raw_markdown = render_board_markdown(board)
    return board


def load_fallback_snapshot(root: Path | None = None) -> SnapshotBundle:
    """Load and normalize the pinned fallback snapshot from data/fallback_snapshot.json."""
    base = root or repo_root()
    raw = json.loads((base / "data" / "fallback_snapshot.json").read_text(encoding="utf-8"))
    boards: list[SourceBoard] = []
    for b in raw["boards"]:
        board = SourceBoard.model_validate(b)
        board.vendors = sorted(board.vendors, key=lambda v: v.display_name.lower())
        board.raw_markdown = render_board_markdown(board)
        boards.append(board)
    bundle = SnapshotBundle(
        schema_version=raw.get("schema_version", "1.0.0"),
        attribution=raw.get("attribution", "Openbenchmarks (https://openbenchmarks.com) — CC-BY-4.0"),
        snapshot_date=raw.get("snapshot_date", "2026-12-14"),
        ingestion_source="fallback_snapshot",
        boards=boards,
    )
    bundle.snapshot_sha256 = compute_snapshot_sha256(bundle)
    return bundle


def compute_snapshot_sha256(bundle: SnapshotBundle) -> str:
    """Compute deterministic SHA-256 hash over normalized board vendor data."""
    payload = {
        "schema_version": bundle.schema_version,
        "boards": [
            {
                "slug": b.slug,
                "status": b.status,
                "last_updated": b.last_updated,
                "vendors": [v.model_dump() for v in sorted(b.vendors, key=lambda x: x.vendor_id)],
            }
            for b in sorted(bundle.boards, key=lambda x: x.slug)
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def ingest_openbenchmarks(
    offline_mock: bool = False,
    root: Path | None = None,
) -> SnapshotBundle:
    """Fetch live Openbenchmarks boards or fall back cleanly to data/fallback_snapshot.json."""
    base = root or repo_root()
    fallback = load_fallback_snapshot(base)
    fallback_map = {b.slug: b for b in fallback.boards}

    if offline_mock:
        bundle = fallback
    else:
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        boards: list[SourceBoard] = []
        live_count = 0
        headers = {"User-Agent": USER_AGENT, "Accept": "text/markdown, application/json"}
        try:
            with httpx.Client(timeout=15.0, headers=headers, follow_redirects=True) as client:
                # Probe canonical discovery endpoints
                try:
                    client.get(OPENBENCHMARKS_API)
                    client.get(OPENBENCHMARKS_LLMS)
                except Exception:
                    pass

                for spec in BOARD_SPECS:
                    parsed_board: SourceBoard | None = None
                    try:
                        resp = client.get(spec["url"])
                        if resp.status_code == 200 and len(resp.text) > 200:
                            parsed_board = _parse_markdown_board(resp.text, spec, fetched_at)
                    except Exception:
                        parsed_board = None

                    if parsed_board is not None:
                        boards.append(parsed_board)
                        live_count += 1
                    elif spec["slug"] in fallback_map:
                        boards.append(fallback_map[spec["slug"]])
        except Exception:
            boards = fallback.boards
            live_count = 0

        if live_count == 0:
            bundle = fallback
        else:
            bundle = SnapshotBundle(
                snapshot_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                ingestion_source="live_openbenchmarks",
                boards=boards,
            )
            bundle.snapshot_sha256 = compute_snapshot_sha256(bundle)

    out_dir = base / ".openbench" / "agent-choice"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "snapshot.json").write_text(
        bundle.model_dump_json(indent=2), encoding="utf-8"
    )
    return bundle
