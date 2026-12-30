#!/usr/bin/env python3
"""
sprint.py - zero-dependency E2E 0->10K X growth sprint coach engine.

Manages the 4-phase, 26-sprint 2027 compounding S-curve roadmap inside
`$X_STATE/coach.db` (SQLite), keeps `$X_STATE/sprint.md` in sync for all
Antigravity `/x-*` skills, tracks daily 30-45 min checklists and streaks,
logs follower snapshots with pace calculation, manages phase-gate checklists,
and applies built-in niche starter presets (`quant-ai-cs-math`).

Zero external dependencies: pure Python 3 standard library.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
ROADMAP_PATH = SKILL_DIR / "references" / "roadmap.json"
PRESETS_DIR = SKILL_DIR / "references" / "presets"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def resolve_state_dir(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_dir = os.environ.get("X_ACCOUNT_STATE_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    local_dir = Path.cwd() / ".x-account"
    if local_dir.is_dir():
        return local_dir.resolve()
    return (Path.home() / ".gemini" / "config" / "x").resolve()


def get_db_path(state_dir: Path) -> Path:
    return state_dir / "coach.db"


def load_roadmap() -> dict[str, Any]:
    return json.loads(ROADMAP_PATH.read_text(encoding="utf-8"))


def list_presets() -> list[dict[str, Any]]:
    if not PRESETS_DIR.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(PRESETS_DIR.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        out.append(
            {
                "id": data.get("id", p.stem),
                "name": data.get("name", p.stem),
                "description": data.get("description", ""),
                "positioning_spine": data.get("positioning_spine", ""),
            }
        )
    return out


def load_preset(preset_id: str) -> dict[str, Any]:
    safe_id = Path(preset_id).name
    if safe_id.endswith(".json"):
        safe_id = safe_id[:-5]
    path = PRESETS_DIR / f"{safe_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Unknown preset: {preset_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def connect_db(state_dir: Path) -> sqlite3.Connection:
    state_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(get_db_path(state_dir)), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    ensure_schema(conn)
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sprints (
            number INTEGER PRIMARY KEY,
            phase INTEGER NOT NULL,
            title TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            target_followers INTEGER NOT NULL,
            plan_md TEXT NOT NULL DEFAULT '',
            retro_md TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'upcoming',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS phase_gates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phase INTEGER NOT NULL,
            gate_key TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            done INTEGER NOT NULL DEFAULT 0,
            completed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS daily_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            sprint_number INTEGER NOT NULL,
            task_key TEXT NOT NULL,
            label TEXT NOT NULL,
            minutes INTEGER NOT NULL DEFAULT 10,
            category TEXT NOT NULL DEFAULT 'general',
            done INTEGER NOT NULL DEFAULT 0,
            completed_at TEXT,
            UNIQUE(date, task_key)
        );

        CREATE TABLE IF NOT EXISTS follower_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL UNIQUE,
            followers INTEGER NOT NULL,
            following INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mode TEXT NOT NULL DEFAULT 'post',
            topic TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL,
            humanized_content TEXT NOT NULL DEFAULT '',
            hook_score REAL,
            hook_formula TEXT NOT NULL DEFAULT '',
            human_score REAL,
            weighted_count INTEGER,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL,
            posted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS audit_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL DEFAULT 'analytics.csv',
            posts_count INTEGER NOT NULL DEFAULT 0,
            summary_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            meta_json TEXT,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_daily_tasks_date ON daily_tasks(date);
        CREATE INDEX IF NOT EXISTS idx_snapshots_date ON follower_snapshots(date);
        """
    )
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "meta_json" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN meta_json TEXT")
    conn.commit()


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO meta(key, value, updated_at) VALUES(?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (key, str(value), now),
    )
    conn.commit()


def _interp_smooth(start_val: float, end_val: float, t: float) -> float:
    """Smooth easing interpolation between two milestone points."""
    t = max(0.0, min(1.0, t))
    # Blend linear and smoothstep for a realistic compounding curve
    smooth = t * t * (3.0 - 2.0 * t)
    eased = 0.65 * t + 0.35 * smooth
    return start_val + (end_val - start_val) * eased


def generate_scurve_targets(
    start_followers: int = 100,
    target_followers: int = 10000,
    total_sprints: int = 26,
) -> list[int]:
    """
    Generate realistic compounding S-curve end-of-sprint follower targets.

    Anchored to:
      Sprint 1  -> ~2% of target (or start_followers + small reset lift)
      Sprint 10 -> 10% of target (1,000 for 10K goal)
      Sprint 18 -> 50% of target (5,000 for 10K goal)
      Sprint 26 -> 100% of target (10,000)
    """
    s = max(0, int(start_followers))
    goal = max(s + total_sprints, int(target_followers))
    p1 = max(s, min(goal, round(s + (goal - s) * 0.01)))
    p10 = max(p1, min(goal, round(goal * 0.10)))
    p18 = max(p10, min(goal, round(goal * 0.50)))

    # If the user already starts above a milestone anchor, interpolate smoothly upward.
    if s >= p10:
        anchors = [(1, s), (total_sprints, goal)]
    elif s >= p1:
        anchors = [(1, s), (10, p10), (18, p18), (total_sprints, goal)]
    else:
        anchors = [(1, p1), (10, p10), (18, p18), (total_sprints, goal)]

    targets: list[int] = []
    for n in range(1, total_sprints + 1):
        val = float(goal)
        for i in range(len(anchors) - 1):
            x0, y0 = anchors[i]
            x1, y1 = anchors[i + 1]
            if n <= x1:
                span = max(1, x1 - x0)
                t = (n - x0) / span
                val = _interp_smooth(y0, y1, t)
                break
        rounded = int(round(val / 10.0) * 10) if val >= 500 else int(round(val))
        if n == total_sprints:
            rounded = goal
        if targets and rounded < targets[-1]:
            rounded = targets[-1]
        targets.append(rounded)
    return targets


def _phase_for_sprint(sprint_num: int, roadmap: dict[str, Any]) -> dict[str, Any]:
    for ph in roadmap["phases"]:
        if ph["sprint_start"] <= sprint_num <= ph["sprint_end"]:
            return ph
    return roadmap["phases"][-1]


def _build_guide_index(
    roadmap: dict[str, Any],
) -> tuple[dict[tuple[int, str], dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    phase_tasks: dict[tuple[int, str], dict[str, Any]] = {}
    fallback_tasks: dict[str, dict[str, Any]] = {}
    gates: dict[str, dict[str, Any]] = {}

    for overlay in roadmap.get("weekly_overlay_tasks", {}).values():
        key = overlay.get("key")
        guide = overlay.get("guide")
        if key and isinstance(guide, dict):
            fallback_tasks[key] = guide

    for ph in roadmap.get("phases", []):
        ph_num = int(ph["phase"])
        for task in ph.get("daily_tasks", []):
            key = task.get("key")
            guide = task.get("guide")
            if key and isinstance(guide, dict):
                phase_tasks[(ph_num, key)] = guide
                fallback_tasks.setdefault(key, guide)
        for gate in ph.get("gates", []):
            key = gate.get("key")
            guide = gate.get("guide")
            if key and isinstance(guide, dict):
                gates[key] = guide

    return phase_tasks, fallback_tasks, gates


def _lookup_task_guide(phase_num: int, task_key: str, roadmap: dict[str, Any]) -> dict[str, Any] | None:
    phase_tasks, fallback_tasks, _ = _build_guide_index(roadmap)
    guide = phase_tasks.get((int(phase_num), task_key)) or fallback_tasks.get(task_key)
    return copy.deepcopy(guide) if guide is not None else None


def _lookup_gate_guide(gate_key: str, roadmap: dict[str, Any]) -> dict[str, Any] | None:
    _, _, gates = _build_guide_index(roadmap)
    guide = gates.get(gate_key)
    return copy.deepcopy(guide) if guide is not None else None


def apply_preset(state_dir: Path, preset_id: str, *, force: bool = False) -> dict[str, Any]:
    preset = load_preset(preset_id)
    state_dir.mkdir(parents=True, exist_ok=True)
    voice_path = state_dir / "voice.md"
    wrote_voice = False
    if force or not voice_path.is_file():
        voice_path.write_text(preset["voice_md"], encoding="utf-8")
        wrote_voice = True

    conn = connect_db(state_dir)
    try:
        set_meta(conn, "preset_id", preset["id"])
        set_meta(conn, "positioning_spine", preset.get("positioning_spine", ""))
        set_meta(conn, "language", preset.get("language", "en"))
        set_meta(conn, "premium", "1" if preset.get("premium", True) else "0")
    finally:
        conn.close()

    return {
        "preset_id": preset["id"],
        "name": preset["name"],
        "voice_path": str(voice_path),
        "wrote_voice": wrote_voice,
    }


def init_coach(
    state_dir: Path,
    *,
    start_date: str | None = None,
    start_followers: int = 100,
    target_followers: int = 10000,
    preset_id: str | None = "quant-ai-cs-math",
    force_voice: bool = False,
) -> dict[str, Any]:
    roadmap = load_roadmap()
    total_sprints = int(roadmap.get("total_sprints", 26))
    sprint_days = int(roadmap.get("sprint_length_days", 14))
    start_dt = date.fromisoformat(start_date) if start_date else date(2027, 1, 4)

    targets = generate_scurve_targets(start_followers, target_followers, total_sprints)
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        set_meta(conn, "initialized", "1")
        set_meta(conn, "start_date", start_dt.isoformat())
        set_meta(conn, "start_followers", str(start_followers))
        set_meta(conn, "target_followers", str(target_followers))
        set_meta(conn, "target_date", (start_dt + timedelta(days=total_sprints * sprint_days - 1)).isoformat())
        if get_meta(conn, "active_sprint") is None:
            set_meta(conn, "active_sprint", "1")
        if get_meta(conn, "daily_unfollow_cap") is None:
            set_meta(conn, "daily_unfollow_cap", "30")
        if get_meta(conn, "agy_model") is None:
            set_meta(conn, "agy_model", "")
        if get_meta(conn, "agy_effort") is None:
            set_meta(conn, "agy_effort", "")
        if get_meta(conn, "agy_triage_effort") is None:
            set_meta(conn, "agy_triage_effort", "low")

        # Seed 26 sprints without wiping existing plans/retros if re-initialized
        for n in range(1, total_sprints + 1):
            s_start = start_dt + timedelta(days=(n - 1) * sprint_days)
            s_end = s_start + timedelta(days=sprint_days - 1)
            ph = _phase_for_sprint(n, roadmap)
            title = f"Sprint {n}: {ph['name']}"
            status = "active" if n == 1 else "upcoming"
            existing = conn.execute("SELECT number FROM sprints WHERE number = ?", (n,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO sprints(number, phase, title, start_date, end_date, target_followers, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (n, ph["phase"], title, s_start.isoformat(), s_end.isoformat(), targets[n - 1], status, now),
                )
            else:
                conn.execute(
                    """
                    UPDATE sprints
                    SET start_date = ?, end_date = ?, target_followers = ?, updated_at = ?
                    WHERE number = ?
                    """,
                    (s_start.isoformat(), s_end.isoformat(), targets[n - 1], now, n),
                )

        # Seed phase gates idempotently
        for ph in roadmap["phases"]:
            for gate in ph["gates"]:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO phase_gates(phase, gate_key, label, done)
                    VALUES (?, ?, ?, 0)
                    """,
                    (ph["phase"], gate["key"], gate["label"]),
                )

        # Seed initial follower snapshot if none exists
        snap_count = conn.execute("SELECT COUNT(*) FROM follower_snapshots").fetchone()[0]
        if snap_count == 0:
            conn.execute(
                """
                INSERT INTO follower_snapshots(date, followers, following, notes, created_at)
                VALUES (?, ?, NULL, 'Initial baseline', ?)
                """,
                (today_iso(), int(start_followers), now),
            )
        conn.commit()
    finally:
        conn.close()

    preset_res = None
    if preset_id:
        preset_res = apply_preset(state_dir, preset_id, force=force_voice)

    sync_sprint_markdown(state_dir)
    return {
        "initialized": True,
        "state_dir": str(state_dir),
        "start_date": start_dt.isoformat(),
        "start_followers": start_followers,
        "target_followers": target_followers,
        "total_sprints": total_sprints,
        "preset": preset_res,
    }


def ensure_initialized(state_dir: Path) -> None:
    conn = connect_db(state_dir)
    try:
        inited = get_meta(conn, "initialized")
    finally:
        conn.close()
    if inited != "1":
        init_coach(state_dir)


def get_active_sprint(state_dir: Path) -> dict[str, Any]:
    ensure_initialized(state_dir)
    conn = connect_db(state_dir)
    try:
        active_num = int(get_meta(conn, "active_sprint", "1") or 1)
        row = conn.execute("SELECT * FROM sprints WHERE number = ?", (active_num,)).fetchone()
        if row is None:
            row = conn.execute("SELECT * FROM sprints ORDER BY number ASC LIMIT 1").fetchone()
        return dict(row)
    finally:
        conn.close()


def get_today_tasks(state_dir: Path, date_str: str | None = None) -> list[dict[str, Any]]:
    ensure_initialized(state_dir)
    roadmap = load_roadmap()
    target_date = date_str or today_iso()
    dt = date.fromisoformat(target_date)
    active = get_active_sprint(state_dir)
    phase_cfg = _phase_for_sprint(active["number"], roadmap)

    conn = connect_db(state_dir)
    try:
        existing = conn.execute(
            "SELECT * FROM daily_tasks WHERE date = ? ORDER BY id ASC",
            (target_date,),
        ).fetchall()
        if not existing:
            templates = list(phase_cfg.get("daily_tasks", []))
            overlay = roadmap.get("weekly_overlay_tasks", {}).get(str(dt.weekday()))
            if overlay:
                templates.append(overlay)
            # If user has active UNFOLLOW backlog in Phase >= 1, add a compact cleanup reminder
            if active["phase"] >= 1:
                has_follows_tbl = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='follows'"
                ).fetchone()
                if has_follows_tbl:
                    unfollow_cnt = conn.execute(
                        "SELECT COUNT(*) FROM follows WHERE status='active' AND protected=0 AND bucket='UNFOLLOW'"
                    ).fetchone()[0]
                    if unfollow_cnt > 0:
                        templates.append(
                            {
                                "key": "cleanup_batch",
                                "label": f"Manual follow-cleaner batch ({unfollow_cnt} left in queue)",
                                "minutes": 5,
                                "category": "clean",
                            }
                        )
            for tpl in templates:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO daily_tasks(date, sprint_number, task_key, label, minutes, category, done)
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                    """,
                    (target_date, active["number"], tpl["key"], tpl["label"], int(tpl.get("minutes", 10)), tpl.get("category", "general")),
                )
            conn.commit()
            existing = conn.execute(
                "SELECT * FROM daily_tasks WHERE date = ? ORDER BY id ASC",
                (target_date,),
            ).fetchall()

        return [
            {
                "id": r["id"],
                "date": r["date"],
                "sprint_number": r["sprint_number"],
                "task_key": r["task_key"],
                "label": r["label"],
                "minutes": r["minutes"],
                "category": r["category"],
                "done": bool(r["done"]),
                "completed_at": r["completed_at"],
                "guide": _lookup_task_guide(
                    int(_phase_for_sprint(int(r["sprint_number"]), roadmap)["phase"]),
                    r["task_key"],
                    roadmap,
                ),
            }
            for r in existing
        ]
    finally:
        conn.close()


def toggle_daily_task(
    state_dir: Path,
    task_key: str,
    *,
    done: bool | None = None,
    date_str: str | None = None,
) -> list[dict[str, Any]]:
    target_date = date_str or today_iso()
    get_today_tasks(state_dir, target_date)
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        row = conn.execute(
            "SELECT * FROM daily_tasks WHERE date = ? AND task_key = ?",
            (target_date, task_key),
        ).fetchone()
        if row is None:
            raise KeyError(f"Task not found for {target_date}: {task_key}")
        new_done = (0 if row["done"] else 1) if done is None else (1 if done else 0)
        completed_at = now if new_done else None
        conn.execute(
            "UPDATE daily_tasks SET done = ?, completed_at = ? WHERE id = ?",
            (new_done, completed_at, row["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    sync_sprint_markdown(state_dir)
    return get_today_tasks(state_dir, target_date)


def compute_streak(state_dir: Path, up_to_date: str | None = None) -> int:
    conn = connect_db(state_dir)
    try:
        rows = conn.execute(
            """
            SELECT date, SUM(done) AS done_cnt
            FROM daily_tasks
            GROUP BY date
            HAVING done_cnt > 0
            ORDER BY date DESC
            """
        ).fetchall()
    finally:
        conn.close()

    done_dates = {r["date"] for r in rows}
    if not done_dates:
        return 0
    cursor = date.fromisoformat(up_to_date) if up_to_date else date.fromisoformat(today_iso())
    if cursor.isoformat() not in done_dates:
        cursor -= timedelta(days=1)
    streak = 0
    while cursor.isoformat() in done_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def log_followers(
    state_dir: Path,
    followers: int,
    *,
    following: int | None = None,
    notes: str = "",
    date_str: str | None = None,
) -> dict[str, Any]:
    ensure_initialized(state_dir)
    snap_date = date_str or today_iso()
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        conn.execute(
            """
            INSERT INTO follower_snapshots(date, followers, following, notes, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
              followers = excluded.followers,
              following = COALESCE(excluded.following, follower_snapshots.following),
              notes = excluded.notes
            """,
            (snap_date, int(followers), following, notes.strip(), now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM follower_snapshots WHERE date = ?", (snap_date,)).fetchone()
    finally:
        conn.close()
    sync_sprint_markdown(state_dir)
    return dict(row)


def compute_pace(state_dir: Path, as_of_date: str | None = None) -> dict[str, Any]:
    ensure_initialized(state_dir)
    conn = connect_db(state_dir)
    try:
        target_followers = int(get_meta(conn, "target_followers", "10000") or 10000)
        start_followers = int(get_meta(conn, "start_followers", "100") or 100)
        start_date_str = get_meta(conn, "start_date", "2027-01-04") or "2027-01-04"
        target_date_str = get_meta(conn, "target_date", "2027-12-31") or "2027-12-31"
        active_num = int(get_meta(conn, "active_sprint", "1") or 1)
        active_sprint = conn.execute("SELECT * FROM sprints WHERE number = ?", (active_num,)).fetchone()
        latest_snap = conn.execute(
            "SELECT * FROM follower_snapshots ORDER BY date DESC, id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()

    current = int(latest_snap["followers"]) if latest_snap else start_followers
    as_of = date.fromisoformat(as_of_date) if as_of_date else date.fromisoformat(today_iso())
    target_dt = date.fromisoformat(target_date_str)
    start_dt = date.fromisoformat(start_date_str)
    expected = active_sprint["target_followers"] if active_sprint else start_followers
    if as_of < start_dt:
        expected = start_followers

    delta = current - expected
    if as_of < start_dt:
        pace_status = "ON_TRACK"
    elif delta >= max(25, int(expected * 0.05)):
        pace_status = "AHEAD"
    elif delta <= -max(25, int(expected * 0.15)):
        pace_status = "BEHIND"
    else:
        pace_status = "ON_TRACK"

    weeks_left = max(1.0, (target_dt - max(as_of, start_dt)).days / 7.0)
    remaining = max(0, target_followers - current)
    req_per_week = round(remaining / weeks_left, 1)
    progress_pct = round(min(100.0, (current / max(1, target_followers)) * 100.0), 1)

    return {
        "current_followers": current,
        "start_followers": start_followers,
        "target_followers": target_followers,
        "expected_followers": expected,
        "delta": delta,
        "status": pace_status,
        "progress_pct": progress_pct,
        "remaining": remaining,
        "weeks_left": round(weeks_left, 1),
        "required_per_week": req_per_week,
        "target_date": target_date_str,
    }


def list_roadmap_data(state_dir: Path) -> dict[str, Any]:
    ensure_initialized(state_dir)
    roadmap = load_roadmap()
    conn = connect_db(state_dir)
    try:
        active_num = int(get_meta(conn, "active_sprint", "1") or 1)
        sprints = [dict(r) for r in conn.execute("SELECT * FROM sprints ORDER BY number ASC").fetchall()]
        gates = [dict(r) for r in conn.execute("SELECT * FROM phase_gates ORDER BY phase ASC, id ASC").fetchall()]
        snapshots = [dict(r) for r in conn.execute("SELECT * FROM follower_snapshots ORDER BY date ASC").fetchall()]
    finally:
        conn.close()

    for g in gates:
        g["done"] = bool(g["done"])
        g["guide"] = _lookup_gate_guide(g["gate_key"], roadmap)

    return {
        "active_sprint": active_num,
        "phases": roadmap["phases"],
        "sprints": sprints,
        "gates": gates,
        "snapshots": snapshots,
        "pace": compute_pace(state_dir),
    }


def toggle_gate(state_dir: Path, gate_key: str, *, done: bool | None = None) -> dict[str, Any]:
    ensure_initialized(state_dir)
    roadmap = load_roadmap()
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        row = conn.execute("SELECT * FROM phase_gates WHERE gate_key = ?", (gate_key,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown phase gate: {gate_key}")
        new_done = (0 if row["done"] else 1) if done is None else (1 if done else 0)
        completed_at = now if new_done else None
        conn.execute(
            "UPDATE phase_gates SET done = ?, completed_at = ? WHERE id = ?",
            (new_done, completed_at, row["id"]),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM phase_gates WHERE id = ?", (row["id"],)).fetchone()
    finally:
        conn.close()
    sync_sprint_markdown(state_dir)
    out = dict(updated)
    out["done"] = bool(out["done"])
    out["guide"] = _lookup_gate_guide(out["gate_key"], roadmap)
    return out


def update_sprint_text(
    state_dir: Path,
    sprint_number: int,
    *,
    plan_md: str | None = None,
    retro_md: str | None = None,
) -> dict[str, Any]:
    ensure_initialized(state_dir)
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        row = conn.execute("SELECT * FROM sprints WHERE number = ?", (sprint_number,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown sprint: {sprint_number}")
        new_plan = row["plan_md"] if plan_md is None else plan_md
        new_retro = row["retro_md"] if retro_md is None else retro_md
        conn.execute(
            "UPDATE sprints SET plan_md = ?, retro_md = ?, updated_at = ? WHERE number = ?",
            (new_plan, new_retro, now, sprint_number),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM sprints WHERE number = ?", (sprint_number,)).fetchone()
    finally:
        conn.close()
    sync_sprint_markdown(state_dir)
    return dict(updated)


def advance_sprint(state_dir: Path, *, force: bool = False) -> dict[str, Any]:
    ensure_initialized(state_dir)
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        active_num = int(get_meta(conn, "active_sprint", "1") or 1)
        total = conn.execute("SELECT COUNT(*) FROM sprints").fetchone()[0]
        if active_num >= total:
            return {"advanced": False, "reason": "Already on final sprint", "active_sprint": active_num}

        cur = conn.execute("SELECT * FROM sprints WHERE number = ?", (active_num,)).fetchone()
        nxt = conn.execute("SELECT * FROM sprints WHERE number = ?", (active_num + 1,)).fetchone()
        if cur["phase"] != nxt["phase"] and not force:
            incomplete = conn.execute(
                "SELECT gate_key, label FROM phase_gates WHERE phase = ? AND done = 0",
                (cur["phase"],),
            ).fetchall()
            if incomplete:
                return {
                    "advanced": False,
                    "reason": "Phase gates incomplete",
                    "incomplete_gates": [dict(r) for r in incomplete],
                    "active_sprint": active_num,
                }

        conn.execute("UPDATE sprints SET status = 'completed', updated_at = ? WHERE number = ?", (now, active_num))
        conn.execute("UPDATE sprints SET status = 'active', updated_at = ? WHERE number = ?", (now, active_num + 1))
        set_meta(conn, "active_sprint", str(active_num + 1))
    finally:
        conn.close()
    sync_sprint_markdown(state_dir)
    return {"advanced": True, "active_sprint": active_num + 1, "sprint": get_active_sprint(state_dir)}


def get_status(state_dir: Path) -> dict[str, Any]:
    ensure_initialized(state_dir)
    roadmap = load_roadmap()
    active = get_active_sprint(state_dir)
    phase_cfg = _phase_for_sprint(active["number"], roadmap)
    tasks = get_today_tasks(state_dir)
    pace = compute_pace(state_dir)
    streak = compute_streak(state_dir)

    conn = connect_db(state_dir)
    try:
        gates = [
            {
                **dict(r),
                "done": bool(r["done"]),
                "guide": _lookup_gate_guide(r["gate_key"], roadmap),
            }
            for r in conn.execute("SELECT * FROM phase_gates WHERE phase = ? ORDER BY id ASC", (active["phase"],)).fetchall()
        ]
        preset_id = get_meta(conn, "preset_id", "")
        spine = get_meta(conn, "positioning_spine", "")
    finally:
        conn.close()

    return {
        "active_sprint": active,
        "phase": {
            "phase": phase_cfg["phase"],
            "name": phase_cfg["name"],
            "summary": phase_cfg["summary"],
            "weekly_cadence": phase_cfg["weekly_cadence"],
        },
        "pace": pace,
        "streak": streak,
        "today_tasks": tasks,
        "today_minutes_total": sum(t["minutes"] for t in tasks),
        "today_done": sum(1 for t in tasks if t["done"]),
        "phase_gates": gates,
        "preset_id": preset_id,
        "positioning_spine": spine,
    }


def sync_sprint_markdown(state_dir: Path) -> Path:
    status = get_status(state_dir)
    sprint = status["active_sprint"]
    phase = status["phase"]
    pace = status["pace"]

    lines = [
        "# sprint.md",
        "",
        f"Updated: {utc_now_iso()}",
        "",
        f"## Active Sprint: {sprint['title']}",
        "",
        f"- **Phase {phase['phase']}:** {phase['name']} — {phase['summary']}",
        f"- **Dates:** {sprint['start_date']} to {sprint['end_date']}",
        f"- **Sprint target followers:** {sprint['target_followers']:,}",
        f"- **Current followers:** {pace['current_followers']:,} / {pace['target_followers']:,} ({pace['progress_pct']}%)",
        f"- **Pace:** {pace['status']} (delta vs sprint target: {pace['delta']:+d}, needed/wk: {pace['required_per_week']})",
        f"- **Streak:** {status['streak']} day(s)",
        f"- **Weekly cadence:** {phase['weekly_cadence']}",
        "",
        "## Phase Gates",
        "",
    ]
    for g in status["phase_gates"]:
        mark = "x" if g["done"] else " "
        lines.append(f"- [{mark}] {g['label']} (`{g['gate_key']}`)")

    lines.extend(["", f"## Today ({today_iso()})", ""])
    for t in status["today_tasks"]:
        mark = "x" if t["done"] else " "
        lines.append(f"- [{mark}] {t['label']} ({t['minutes']}m)")

    if sprint.get("plan_md"):
        lines.extend(["", "## Sprint Plan", "", sprint["plan_md"].strip()])
    if sprint.get("retro_md"):
        lines.extend(["", "## Sprint Retro", "", sprint["retro_md"].strip()])
    lines.append("")

    out_path = state_dir / "sprint.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2))
        return
    print(json.dumps(data, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E2E 0->10K X Growth Sprint Coach")
    parser.add_argument("--state-dir", default=None, help="Override $X_STATE directory")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize 26-sprint 2027 roadmap")
    p_init.add_argument("--start-date", default=None, help="ISO start date (default 2027-01-04)")
    p_init.add_argument("--start-followers", type=int, default=100)
    p_init.add_argument("--target-followers", type=int, default=10000)
    p_init.add_argument("--preset", default="quant-ai-cs-math")
    p_init.add_argument("--force-voice", action="store_true")

    sub.add_parser("status", help="Show active sprint, pace, streak, and gates")

    p_today = sub.add_parser("today", help="Show today's 30-45m checklist")
    p_today.add_argument("--date", default=None)

    p_check = sub.add_parser("check", help="Toggle or set a daily task")
    p_check.add_argument("task_key")
    p_check.add_argument("--date", default=None)
    p_check.add_argument("--done", action="store_true")
    p_check.add_argument("--undone", action="store_true")

    p_fol = sub.add_parser("log-followers", help="Log a follower count snapshot")
    p_fol.add_argument("followers", type=int)
    p_fol.add_argument("--following", type=int, default=None)
    p_fol.add_argument("--notes", default="")
    p_fol.add_argument("--date", default=None)

    p_gate = sub.add_parser("gate", help="Toggle or set a phase gate")
    p_gate.add_argument("gate_key")
    p_gate.add_argument("--done", action="store_true")
    p_gate.add_argument("--undone", action="store_true")

    p_adv = sub.add_parser("advance", help="Advance to the next sprint")
    p_adv.add_argument("--force", action="store_true")

    sub.add_parser("roadmap", help="Dump full 4-phase / 26-sprint roadmap")

    p_pre = sub.add_parser("apply-preset", help="Apply a niche starter preset")
    p_pre.add_argument("preset_id")
    p_pre.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)
    state_dir = resolve_state_dir(args.state_dir)

    if args.command == "init":
        res = init_coach(
            state_dir,
            start_date=args.start_date,
            start_followers=args.start_followers,
            target_followers=args.target_followers,
            preset_id=args.preset or None,
            force_voice=args.force_voice,
        )
        _emit(res, args.json)
        return 0

    if args.command == "status":
        _emit(get_status(state_dir), args.json)
        return 0

    if args.command == "today":
        _emit({"date": args.date or today_iso(), "tasks": get_today_tasks(state_dir, args.date)}, args.json)
        return 0

    if args.command == "check":
        done_val = True if args.done else (False if args.undone else None)
        tasks = toggle_daily_task(state_dir, args.task_key, done=done_val, date_str=args.date)
        _emit({"date": args.date or today_iso(), "tasks": tasks}, args.json)
        return 0

    if args.command == "log-followers":
        snap = log_followers(state_dir, args.followers, following=args.following, notes=args.notes, date_str=args.date)
        _emit({"snapshot": snap, "pace": compute_pace(state_dir)}, args.json)
        return 0

    if args.command == "gate":
        done_val = True if args.done else (False if args.undone else None)
        _emit(toggle_gate(state_dir, args.gate_key, done=done_val), args.json)
        return 0

    if args.command == "advance":
        _emit(advance_sprint(state_dir, force=args.force), args.json)
        return 0

    if args.command == "roadmap":
        _emit(list_roadmap_data(state_dir), args.json)
        return 0

    if args.command == "apply-preset":
        _emit(apply_preset(state_dir, args.preset_id, force=args.force), args.json)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
