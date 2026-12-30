#!/usr/bin/env python3
"""
state.py - unified state coordinator shared by app/server.py and the
standalone `/x-clean` and `/x-coach` CLI scripts via `$X_STATE/coach.db`
and canonical `$X_STATE/*.md` files.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from app import tools_bridge

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_script_module(name: str, rel_path: str):
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cleaner_mod = _load_script_module("x_clean_cleaner", "skills/x-clean/scripts/cleaner.py")
sprint_mod = _load_script_module("x_coach_sprint", "skills/x-coach/scripts/sprint.py")

ALLOWED_STATE_FILES = (
    "voice.md",
    "plan.md",
    "log.md",
    "swipe.md",
    "sprint.md",
    "cleaner.md",
)


def ensure_ready(state_dir: Path) -> None:
    sprint_mod.ensure_initialized(state_dir)
    conn = cleaner_mod.connect_db(state_dir)
    conn.close()


def read_state_file(state_dir: Path, filename: str) -> str:
    if filename not in ALLOWED_STATE_FILES:
        raise ValueError(f"Disallowed state file: {filename}")
    path = state_dir / filename
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def write_state_file(state_dir: Path, filename: str, content: str) -> dict[str, Any]:
    if filename not in ALLOWED_STATE_FILES:
        raise ValueError(f"Disallowed state file: {filename}")
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / filename
    path.write_text(content, encoding="utf-8")
    return {"filename": filename, "bytes": len(content.encode("utf-8")), "path": str(path)}


def list_state_files(state_dir: Path) -> list[dict[str, Any]]:
    out = []
    for name in ALLOWED_STATE_FILES:
        p = state_dir / name
        out.append(
            {
                "filename": name,
                "exists": p.is_file(),
                "bytes": p.stat().st_size if p.is_file() else 0,
            }
        )
    return out


def get_settings(state_dir: Path) -> dict[str, Any]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        return {
            "state_dir": str(state_dir),
            "preset_id": sprint_mod.get_meta(conn, "preset_id", ""),
            "positioning_spine": sprint_mod.get_meta(conn, "positioning_spine", ""),
            "start_date": sprint_mod.get_meta(conn, "start_date", "2027-01-04"),
            "start_followers": int(sprint_mod.get_meta(conn, "start_followers", "100") or 100),
            "target_followers": int(sprint_mod.get_meta(conn, "target_followers", "10000") or 10000),
            "daily_unfollow_cap": int(sprint_mod.get_meta(conn, "daily_unfollow_cap", "30") or 30),
            "premium": sprint_mod.get_meta(conn, "premium", "1") == "1",
            "agy_model": sprint_mod.get_meta(conn, "agy_model", "") or "",
            "agy_effort": sprint_mod.get_meta(conn, "agy_effort", "") or "",
            "agy_triage_effort": sprint_mod.get_meta(conn, "agy_triage_effort", "low") or "low",
        }
    finally:
        conn.close()


def update_settings(state_dir: Path, updates: dict[str, Any]) -> dict[str, Any]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        if "daily_unfollow_cap" in updates:
            cap = max(1, min(100, int(updates["daily_unfollow_cap"])))
            sprint_mod.set_meta(conn, "daily_unfollow_cap", str(cap))
        if "premium" in updates:
            sprint_mod.set_meta(conn, "premium", "1" if updates["premium"] else "0")
        for key in ("agy_model", "agy_effort", "agy_triage_effort", "positioning_spine"):
            if key in updates:
                sprint_mod.set_meta(conn, key, str(updates[key] or "").strip())
        reseed = False
        start_fol = int(sprint_mod.get_meta(conn, "start_followers", "100") or 100)
        target_fol = int(sprint_mod.get_meta(conn, "target_followers", "10000") or 10000)
        start_dt = sprint_mod.get_meta(conn, "start_date", "2027-01-04") or "2027-01-04"
        if "target_followers" in updates:
            target_fol = max(10, int(updates["target_followers"]))
            reseed = True
        if "start_followers" in updates:
            start_fol = max(0, int(updates["start_followers"]))
            reseed = True
        if "start_date" in updates and updates["start_date"]:
            start_dt = str(updates["start_date"])
            reseed = True
    finally:
        conn.close()

    if reseed:
        sprint_mod.init_coach(
            state_dir,
            start_date=start_dt,
            start_followers=start_fol,
            target_followers=target_fol,
            preset_id=None,
            force_voice=False,
        )
    else:
        sprint_mod.sync_sprint_markdown(state_dir)
    return get_settings(state_dir)


def get_dashboard(state_dir: Path) -> dict[str, Any]:
    ensure_ready(state_dir)
    status = sprint_mod.get_status(state_dir)
    roadmap = sprint_mod.list_roadmap_data(state_dir)
    cleaner_sum = cleaner_mod.get_summary(state_dir)
    latest_audit = get_latest_audit(state_dir)
    return {
        **status,
        "sprints": roadmap["sprints"],
        "snapshots": roadmap["snapshots"],
        "cleaner": cleaner_sum,
        "latest_audit": latest_audit,
        "presets": sprint_mod.list_presets(),
        "settings": get_settings(state_dir),
    }


def list_drafts(state_dir: Path, limit: int = 50) -> list[dict[str, Any]]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        rows = conn.execute(
            "SELECT * FROM drafts ORDER BY CASE status WHEN 'draft' THEN 0 ELSE 1 END, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def save_draft(
    state_dir: Path,
    *,
    content: str,
    mode: str = "post",
    topic: str = "",
    premium: bool = True,
) -> dict[str, Any]:
    ensure_ready(state_dir)
    lint = tools_bridge.lint_draft(content, premium=premium, mode=mode)
    hook = lint.get("hook", {})
    hum = lint.get("humanized", {})
    det = lint.get("detect", {})
    cnt = lint.get("count_premium" if premium else "count_standard", {})

    conn = sprint_mod.connect_db(state_dir)
    now = sprint_mod.utc_now_iso()
    try:
        cur = conn.execute(
            """
            INSERT INTO drafts(
                mode, topic, content, humanized_content, hook_score, hook_formula,
                human_score, weighted_count, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)
            """,
            (
                mode,
                topic.strip(),
                content,
                hum.get("text", content),
                hook.get("score"),
                hook.get("formula", "") or "",
                det.get("human_score"),
                cnt.get("weighted"),
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def mark_draft_posted(state_dir: Path, draft_id: int) -> dict[str, Any]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    now = sprint_mod.utc_now_iso()
    today = sprint_mod.today_iso()
    try:
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (int(draft_id),)).fetchone()
        if row is None:
            raise KeyError(f"Draft not found: {draft_id}")
        conn.execute(
            "UPDATE drafts SET status = 'posted', posted_at = ? WHERE id = ?",
            (now, int(draft_id)),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM drafts WHERE id = ?", (int(draft_id),)).fetchone())
    finally:
        conn.close()

    # Append to $X_STATE/log.md
    log_path = state_dir / "log.md"
    first_line = next((ln.strip() for ln in updated["content"].splitlines() if ln.strip()), "")
    formula = updated["hook_formula"] or "unclassified"
    entry = (
        f"\n## {today} · {updated['mode'].upper()} · {formula}\n\n"
        f"- **Logged at:** {now}\n"
        f"- **Weighted chars:** {updated['weighted_count'] if updated['weighted_count'] is not None else 'n/a'}\n"
        f"- **Hook:** {first_line}\n\n"
        f"```text\n{updated['content'].strip()}\n```\n"
    )
    if log_path.is_file():
        existing = log_path.read_text(encoding="utf-8")
        log_path.write_text(existing.rstrip() + "\n" + entry, encoding="utf-8")
    else:
        log_path.write_text("# log.md\n" + entry, encoding="utf-8")

    # Auto-check daily_post task if present today
    try:
        sprint_mod.toggle_daily_task(state_dir, "daily_post", done=True)
    except KeyError:
        pass
    return updated


def delete_draft(state_dir: Path, draft_id: int) -> bool:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        cur = conn.execute("DELETE FROM drafts WHERE id = ?", (int(draft_id),))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def save_audit_run(state_dir: Path, filename: str, csv_text: str) -> dict[str, Any]:
    ensure_ready(state_dir)
    result = tools_bridge.run_audit_csv(csv_text)
    conn = sprint_mod.connect_db(state_dir)
    now = sprint_mod.utc_now_iso()
    try:
        cur = conn.execute(
            """
            INSERT INTO audit_runs(filename, posts_count, summary_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (filename or "analytics.csv", int(result.get("posts", 0)), json.dumps(result), now),
        )
        conn.commit()
        row_id = cur.lastrowid
    finally:
        conn.close()
    return {"id": row_id, "filename": filename, "created_at": now, "report": result}


def get_latest_audit(state_dir: Path) -> dict[str, Any] | None:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        row = conn.execute("SELECT * FROM audit_runs ORDER BY id DESC LIMIT 1").fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "filename": row["filename"],
            "posts_count": row["posts_count"],
            "created_at": row["created_at"],
            "report": json.loads(row["summary_json"]),
        }
    finally:
        conn.close()


def get_chat_history(state_dir: Path, limit: int = 40) -> list[dict[str, Any]]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        rows = conn.execute(
            "SELECT * FROM chat_messages ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
    finally:
        conn.close()


def append_chat_message(state_dir: Path, role: str, content: str) -> dict[str, Any]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    now = sprint_mod.utc_now_iso()
    try:
        cur = conn.execute(
            "INSERT INTO chat_messages(role, content, created_at) VALUES (?, ?, ?)",
            (role, content, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def heuristic_score_with_preset(state_dir: Path, *, only_unclassified: bool = True) -> dict[str, Any]:
    settings = get_settings(state_dir)
    preset_id = settings.get("preset_id") or ""
    keep_kw: list[str] = []
    vip_kw: list[str] = []
    noise_kw: list[str] = []
    if preset_id:
        try:
            preset = sprint_mod.load_preset(preset_id)
            keep_kw = preset.get("keep_keywords", [])
            vip_kw = preset.get("vip_keywords", [])
            noise_kw = preset.get("noise_keywords", [])
        except FileNotFoundError:
            pass
    return cleaner_mod.heuristic_score(
        state_dir,
        only_unclassified=only_unclassified,
        keep_keywords=keep_kw,
        vip_keywords=vip_kw,
        noise_keywords=noise_kw,
    )
