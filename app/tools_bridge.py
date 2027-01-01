#!/usr/bin/env python3
"""
tools_bridge.py - zero-dependency wrapper calling the bundled skill scripts
(`count.py`, `hookscore.py`, `thread.py`, `humanize.py`, `detect.py`,
`audit.py`, `weights.py`) via Python subprocess and returning parsed JSON.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"


def _run_json_script(
    rel_script: str,
    args: list[str],
    *,
    stdin_text: str | None = None,
    timeout: int = 30,
) -> tuple[int, Any, str]:
    script_path = SKILLS_DIR / rel_script
    proc = subprocess.run(
        [sys.executable, str(script_path), *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    parsed: Any = None
    if proc.stdout.strip():
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError:
            parsed = {"raw": proc.stdout.strip()}
    return proc.returncode, parsed, proc.stderr.strip()


def count_text(text: str, *, premium: bool = False) -> dict[str, Any]:
    args = ["-", "--json"]
    if premium:
        args.append("--premium")
    _, data, stderr = _run_json_script("x-post/scripts/count.py", args, stdin_text=text)
    if not isinstance(data, dict):
        return {"weighted": len(text), "fits": False, "error": stderr or "count.py failed"}
    return data


def score_hook(first_line: str) -> dict[str, Any]:
    if not first_line.strip():
        return {"score": 0.0, "verdict": "EMPTY", "formula": "", "formula_id": None, "flags": []}
    # `--hook=<value>` binds the value to the option even when the draft starts with
    # `-`/`--`, so untrusted text can never be parsed as another argparse option.
    _, data, stderr = _run_json_script("x-post/scripts/hookscore.py", [f"--hook={first_line}", "--json"])
    if not isinstance(data, dict):
        return {"score": 0.0, "verdict": "ERROR", "error": stderr or "hookscore.py failed"}
    return data


def humanize_text(text: str) -> dict[str, Any]:
    if not text.strip():
        return {"text": text, "changes": [], "flags": []}
    _, data, stderr = _run_json_script("x-human/scripts/humanize.py", ["-", "--json"], stdin_text=text)
    if not isinstance(data, dict):
        return {"text": text, "error": stderr or "humanize.py failed"}
    return data


def detect_human(text: str) -> dict[str, Any]:
    if not text.strip():
        return {"human_score": None, "verdict": "EMPTY", "checks": {}}
    _, data, stderr = _run_json_script("x-human/scripts/detect.py", ["-", "--json"], stdin_text=text)
    if not isinstance(data, dict):
        return {"human_score": None, "verdict": "ERROR", "error": stderr or "detect.py failed"}
    return data


def split_thread(text: str, *, number: bool = True) -> dict[str, Any]:
    if not text.strip():
        return {"posts": [], "checks": []}
    args = ["-", "--json"]
    if number:
        args.append("--number")
    _, data, stderr = _run_json_script("x-thread/scripts/thread.py", args, stdin_text=text)
    if not isinstance(data, dict):
        return {"posts": [], "checks": [], "error": stderr or "thread.py failed"}
    return data


def run_audit_csv(csv_text: str, *, min_impressions: int = 50) -> dict[str, Any]:
    with tempfile.NamedTemporaryFile("w", suffix=".csv", encoding="utf-8", delete=False) as tf:
        tf.write(csv_text)
        tmp_path = Path(tf.name)
    try:
        rc, data, stderr = _run_json_script(
            "x-audit/scripts/audit.py",
            [str(tmp_path), "--min-impressions", str(int(min_impressions)), "--json"],
            timeout=60,
        )
        if not isinstance(data, dict):
            raise RuntimeError(stderr or f"audit.py failed (exit {rc})")
        return data
    finally:
        tmp_path.unlink(missing_ok=True)


def get_ranking_weights(*, offline: bool = True) -> dict[str, Any]:
    args = ["--json"]
    if offline:
        args.append("--offline")
    _, data, stderr = _run_json_script("x-plan/scripts/weights.py", args)
    if not isinstance(data, dict):
        return {"error": stderr or "weights.py failed"}
    return data


def lint_draft(text: str, *, premium: bool = True, mode: str = "post") -> dict[str, Any]:
    """Run deterministic offline lints on a draft (count, hook, humanize, detect, optional thread)."""
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    count_std = count_text(text, premium=False)
    count_prem = count_text(text, premium=True) if premium else count_std
    hook = score_hook(first_line)
    humanized = humanize_text(text)
    detect = detect_human(text)

    result: dict[str, Any] = {
        "mode": mode,
        "count_standard": count_std,
        "count_premium": count_prem,
        "hook": hook,
        "humanized": humanized,
        "detect": detect,
    }
    if mode == "thread":
        result["thread"] = split_thread(text, number=True)
    return result
