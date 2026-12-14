"""End-to-end offline pipeline integration test: init -> smoke -> run -> watch -> derive."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from harness.config import repo_root
from harness.run import run_cli


def test_full_pipeline_offline(tmp_path: Path):
    # Stage repo config files into isolated tmp_path
    src_root = repo_root()
    shutil.copy2(src_root / "benchmark.yaml", tmp_path / "benchmark.yaml")
    shutil.copytree(src_root / "tools", tmp_path / "tools")
    shutil.copytree(src_root / "data", tmp_path / "data")

    assert run_cli(["init", "--offline-mock"], root=tmp_path) == 0
    assert (tmp_path / ".openbench" / "agent-choice" / "manifest.json").exists()
    assert (tmp_path / ".openbench" / "agent-choice" / "dataset" / "scenarios.jsonl").exists()

    assert run_cli(["smoke", "--offline-mock"], root=tmp_path) == 0
    assert run_cli(["run", "--offline-mock", "--limit", "20", "--run-id", "offline-e2e"], root=tmp_path) == 0
    # Verify --resume skips cleanly with 0 errors
    assert run_cli(["run", "--offline-mock", "--limit", "20", "--run-id", "offline-e2e", "--resume"], root=tmp_path) == 0
    assert run_cli(["watch", "--offline-mock"], root=tmp_path) == 0
    assert run_cli(["derive-full-run", "--run-id", "offline-e2e"], root=tmp_path) == 0

    pub_dir = tmp_path / "web" / "public" / "data"
    expected_files = [
        "board.json",
        "traces.json",
        "scenarios_sample.json",
        "drift_history.json",
        "agent-choice.md",
        "llms.txt",
        "llms-full.txt",
    ]
    for fname in expected_files:
        p = pub_dir / fname
        assert p.exists(), f"Missing {fname}"
        assert p.stat().st_size > 0, f"Empty {fname}"

    board = json.loads((pub_dir / "board.json").read_text(encoding="utf-8"))
    assert board["provenance"]["run_mode"] == "offline_fixture_preview"
    assert len(board["models"]) >= 3
    # Alphabetical default ordering check
    names = [m["display_name"].lower() for m in board["models"]]
    assert names == sorted(names)
    assert board["judge_audit"]["total_audited"] > 0
