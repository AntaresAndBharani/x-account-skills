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

from app import agy_client, tools_bridge

REPO_ROOT = Path(__file__).resolve().parent.parent
AGY_SURFACES: tuple[str, ...] = ("coach_chat", "studio", "sprint_actions", "cleaner")
_SURFACE_META_PREFIX = "agy_surface_"
_COACH_CONV_META_KEY = "agy_conversation_id"
_COACH_CONTINUE_META_KEY = "agy_continue_session"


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


def _empty_surface_override() -> dict[str, Any]:
    return {
        "model": "",
        "effort": "",
        "agent": "",
        "mode": "",
        "timeout": "",
        "sandbox": False,
        "disable_slash_commands": False,
    }


def _validate_surface(surface: str) -> str:
    s = str(surface or "").strip().lower()
    if s not in AGY_SURFACES:
        raise ValueError(f"Unknown agy surface: {surface!r} (valid: {', '.join(AGY_SURFACES)})")
    return s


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
            "agy_agent": sprint_mod.get_meta(conn, "agy_agent", "") or "",
            "agy_mode": sprint_mod.get_meta(conn, "agy_mode", "") or "",
            "agy_timeout": sprint_mod.get_meta(conn, "agy_timeout", "") or "",
            "agy_sandbox": sprint_mod.get_meta(conn, "agy_sandbox", "0") == "1",
            "agy_disable_slash_commands": sprint_mod.get_meta(conn, "agy_disable_slash_commands", "0") == "1",
        }
    finally:
        conn.close()


def update_settings(state_dir: Path, updates: dict[str, Any]) -> dict[str, Any]:
    ensure_ready(state_dir)
    agy_updates: dict[str, Any] = {}
    for src_key, norm_key in (
        ("agy_model", "model"),
        ("agy_effort", "effort"),
        ("agy_agent", "agent"),
        ("agy_mode", "mode"),
        ("agy_timeout", "timeout"),
        ("agy_sandbox", "sandbox"),
        ("agy_disable_slash_commands", "disable_slash_commands"),
    ):
        if src_key in updates:
            agy_updates[norm_key] = updates[src_key]
    norm_agy = agy_client.normalize_options(agy_updates) if agy_updates else {}
    triage_norm = (
        agy_client.normalize_options({"effort": updates["agy_triage_effort"]})["effort"]
        if "agy_triage_effort" in updates
        else None
    )

    conn = sprint_mod.connect_db(state_dir)
    try:
        if "daily_unfollow_cap" in updates:
            cap = max(1, min(100, int(updates["daily_unfollow_cap"])))
            sprint_mod.set_meta(conn, "daily_unfollow_cap", str(cap))
        if "premium" in updates:
            sprint_mod.set_meta(conn, "premium", "1" if updates["premium"] else "0")
        if "positioning_spine" in updates:
            sprint_mod.set_meta(conn, "positioning_spine", str(updates["positioning_spine"] or "").strip())
        if triage_norm is not None:
            sprint_mod.set_meta(conn, "agy_triage_effort", triage_norm)
        for norm_key, meta_key in (
            ("model", "agy_model"),
            ("effort", "agy_effort"),
            ("agent", "agy_agent"),
            ("mode", "agy_mode"),
            ("timeout", "agy_timeout"),
        ):
            if norm_key in norm_agy:
                sprint_mod.set_meta(conn, meta_key, norm_agy[norm_key])
        if "sandbox" in norm_agy:
            sprint_mod.set_meta(conn, "agy_sandbox", "1" if norm_agy["sandbox"] else "0")
        if "disable_slash_commands" in norm_agy:
            sprint_mod.set_meta(
                conn,
                "agy_disable_slash_commands",
                "1" if norm_agy["disable_slash_commands"] else "0",
            )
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


def get_surface_overrides(state_dir: Path) -> dict[str, dict[str, Any]]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        out: dict[str, dict[str, Any]] = {}
        for surface in AGY_SURFACES:
            raw = sprint_mod.get_meta(conn, f"{_SURFACE_META_PREFIX}{surface}", "") or ""
            base = _empty_surface_override()
            if surface == "coach_chat":
                base["continue_session"] = sprint_mod.get_meta(conn, _COACH_CONTINUE_META_KEY, "1") == "1"
            if raw:
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        norm = agy_client.normalize_options(parsed)
                        base.update(norm)
                except (json.JSONDecodeError, ValueError):
                    pass
            out[surface] = base
        return out
    finally:
        conn.close()


def update_surface_override(
    state_dir: Path,
    surface: str,
    overrides: dict[str, Any] | None = None,
    *,
    reset: bool = False,
    save_as_default: bool = False,
) -> dict[str, Any]:
    surf = _validate_surface(surface)
    ensure_ready(state_dir)
    if reset:
        conn = sprint_mod.connect_db(state_dir)
        try:
            sprint_mod.set_meta(conn, f"{_SURFACE_META_PREFIX}{surf}", json.dumps(_empty_surface_override()))
        finally:
            conn.close()
        return {"defaults": get_settings(state_dir), "surface_overrides": get_surface_overrides(state_dir)}

    norm = agy_client.normalize_options(overrides or {})
    if save_as_default:
        eff = resolve_effective_agy_options(state_dir, surf, norm)
        default_updates = {
            "agy_model": eff["model"],
            "agy_agent": eff["agent"],
            "agy_mode": eff["mode"],
            "agy_timeout": eff["timeout"],
            "agy_sandbox": eff["sandbox"],
            "agy_disable_slash_commands": eff["disable_slash_commands"],
        }
        if surf == "cleaner":
            default_updates["agy_triage_effort"] = eff["effort"]
        else:
            default_updates["agy_effort"] = eff["effort"]
        update_settings(state_dir, default_updates)
        conn = sprint_mod.connect_db(state_dir)
        try:
            sprint_mod.set_meta(conn, f"{_SURFACE_META_PREFIX}{surf}", json.dumps(_empty_surface_override()))
            if surf == "coach_chat" and "continue_session" in norm:
                sprint_mod.set_meta(conn, _COACH_CONTINUE_META_KEY, "1" if norm["continue_session"] else "0")
        finally:
            conn.close()
        return {"defaults": get_settings(state_dir), "surface_overrides": get_surface_overrides(state_dir)}

    current = get_surface_overrides(state_dir)[surf]
    continue_session = current.pop("continue_session", True)
    for k in ("model", "effort", "agent", "mode", "timeout", "sandbox", "disable_slash_commands"):
        if k in norm:
            current[k] = norm[k]
    if "continue_session" in norm:
        continue_session = bool(norm["continue_session"])
    conn = sprint_mod.connect_db(state_dir)
    try:
        sprint_mod.set_meta(conn, f"{_SURFACE_META_PREFIX}{surf}", json.dumps(current))
        if surf == "coach_chat":
            sprint_mod.set_meta(conn, _COACH_CONTINUE_META_KEY, "1" if continue_session else "0")
    finally:
        conn.close()
    return {"defaults": get_settings(state_dir), "surface_overrides": get_surface_overrides(state_dir)}


def resolve_effective_agy_options(
    state_dir: Path,
    surface: str,
    request_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    surf = _validate_surface(surface)
    settings = get_settings(state_dir)
    surf_ov = get_surface_overrides(state_dir)[surf]
    req_norm = agy_client.normalize_options(request_overrides or {})

    fallback_effort = (settings.get("agy_triage_effort") or "low") if surf == "cleaner" else (settings.get("agy_effort") or "")
    eff: dict[str, Any] = {
        "model": settings.get("agy_model") or "",
        "effort": fallback_effort,
        "agent": settings.get("agy_agent") or "",
        "mode": settings.get("agy_mode") or "",
        "timeout": settings.get("agy_timeout") or "",
        "sandbox": bool(settings.get("agy_sandbox")),
        "disable_slash_commands": bool(settings.get("agy_disable_slash_commands")),
    }
    if surf == "coach_chat":
        eff["continue_session"] = bool(surf_ov.get("continue_session", True))

    for k in ("model", "effort", "agent", "mode", "timeout"):
        if surf_ov.get(k):
            eff[k] = surf_ov[k]
    if surf_ov.get("sandbox"):
        eff["sandbox"] = True
    if surf_ov.get("disable_slash_commands"):
        eff["disable_slash_commands"] = True

    for k in ("model", "effort", "agent", "mode", "timeout", "sandbox", "disable_slash_commands", "continue_session"):
        if k in req_norm:
            if k in ("model", "effort", "agent", "mode", "timeout") and req_norm[k] == "":
                continue
            eff[k] = req_norm[k]
    return eff


def get_coach_conversation_id(state_dir: Path) -> str:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        return sprint_mod.get_meta(conn, _COACH_CONV_META_KEY, "") or ""
    finally:
        conn.close()


def set_coach_conversation_id(state_dir: Path, conv_id: str) -> None:
    try:
        norm = agy_client.normalize_options({"conversation_id": conv_id})["conversation_id"]
    except ValueError:
        # A malformed ID emitted by `agy` mid-stream must not abort the chat; start fresh next turn.
        norm = ""
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        sprint_mod.set_meta(conn, _COACH_CONV_META_KEY, norm)
    finally:
        conn.close()


def reset_coach_chat(state_dir: Path, *, clear_history: bool = False) -> dict[str, Any]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        sprint_mod.set_meta(conn, _COACH_CONV_META_KEY, "")
        deleted = 0
        if clear_history:
            cur = conn.execute("DELETE FROM chat_messages")
            deleted = cur.rowcount or 0
            conn.commit()
        return {"ok": True, "coach_conversation_id": "", "cleared_messages": deleted}
    finally:
        conn.close()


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


def _decode_chat_row(row: Any) -> dict[str, Any]:
    d = dict(row)
    raw_meta = d.get("meta_json")
    meta = None
    if raw_meta:
        try:
            parsed = json.loads(raw_meta)
            if isinstance(parsed, dict):
                meta = parsed
        except json.JSONDecodeError:
            meta = None
    d["meta"] = meta
    return d


def get_chat_history(state_dir: Path, limit: int = 40) -> list[dict[str, Any]]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    try:
        rows = conn.execute(
            "SELECT * FROM chat_messages ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_decode_chat_row(r) for r in reversed(rows)]
    finally:
        conn.close()


def append_chat_message(
    state_dir: Path,
    role: str,
    content: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_ready(state_dir)
    conn = sprint_mod.connect_db(state_dir)
    now = sprint_mod.utc_now_iso()
    meta_json = json.dumps(meta) if meta else None
    try:
        cur = conn.execute(
            "INSERT INTO chat_messages(role, content, meta_json, created_at) VALUES (?, ?, ?, ?)",
            (role, content, meta_json, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _decode_chat_row(row)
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
