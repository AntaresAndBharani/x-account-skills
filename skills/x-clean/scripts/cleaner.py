#!/usr/bin/env python3
"""
cleaner.py - zero-dependency ToS-safe X Follow Accounts Cleaner.

Manages hybrid ingestion of X Data Archive `following.js` and copy-pasted
Following page batches into `$X_STATE/coach.db` (SQLite), supports offline
heuristic scoring against `voice.md`, applies structured AI classifications
while honoring protected whitelists, produces safe daily unfollow batches
(default 30/day), promotes `VIP_ENGAGE` handles into `$X_STATE/plan.md`, and
keeps `$X_STATE/cleaner.md` in sync.

Zero external dependencies: pure Python 3 standard library.
Never logs into X, scrapes X, or automates follows/unfollows.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VIP_START_MARKER = "<!-- VIP_ENGAGE_START -->"
VIP_END_MARKER = "<!-- VIP_ENGAGE_END -->"

VALID_BUCKETS = ("VIP_ENGAGE", "KEEP", "MUTE", "UNFOLLOW", "UNCLASSIFIED")
VALID_STATUSES = ("active", "kept", "muted", "unfollowed")

DEFAULT_DAILY_CAP = 30

NOISE_LINES = {
    "follows you",
    "following",
    "follow",
    "follow back",
    "subscribe",
    "subscribed",
    "pending",
    "blocked",
    "muted",
    "verified account",
    "click to unfollow",
    "unfollow",
    "more",
    "profile",
    "·",
}

DEFAULT_NOISE_KEYWORDS = {
    "giveaway",
    "airdrop",
    "dm for promo",
    "follow4follow",
    "f4f",
    "100x gem",
    "free signals",
    "whatsapp",
    "telegram signals",
    "pump group",
    "parody",
    "fan account",
    "meme page",
    "nsfw",
    "onlyfans",
    "crypto promo",
    "guaranteed returns",
    "get rich quick",
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "have", "will",
    "about", "into", "more", "what", "when", "where", "which", "their", "they",
    "them", "been", "being", "also", "just", "than", "then", "only", "some",
    "over", "under", "very", "like", "make", "made", "most", "much", "many",
    "such", "both", "each", "other", "could", "would", "should", "here", "there",
    "does", "done", "don", "not", "but", "are", "was", "were", "can", "you",
    "our", "who", "how", "why", "all", "any", "out", "new", "use", "using",
    "posts", "write", "writing", "voice", "name", "handle", "never", "really",
    "want", "know", "need", "things", "thing", "every", "first", "second",
}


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

        CREATE TABLE IF NOT EXISTS follows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id TEXT UNIQUE,
            handle TEXT UNIQUE,
            display_name TEXT NOT NULL DEFAULT '',
            bio TEXT NOT NULL DEFAULT '',
            profile_url TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'paste',
            bucket TEXT NOT NULL DEFAULT 'UNCLASSIFIED',
            score INTEGER,
            rationale TEXT NOT NULL DEFAULT '',
            protected INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            queued_date TEXT,
            actioned_at TEXT,
            promoted_to_plan INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_follows_bucket ON follows(bucket);
        CREATE INDEX IF NOT EXISTS idx_follows_status ON follows(status);
        CREATE INDEX IF NOT EXISTS idx_follows_actioned ON follows(actioned_at);
        """
    )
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


def normalize_handle(handle: str | None) -> str | None:
    if not handle:
        return None
    h = handle.strip().lstrip("@").strip()
    h = re.sub(r"[^A-Za-z0-9_]", "", h)
    if not h or len(h) > 30:
        return None
    return h.lower()


def build_profile_url(handle: str | None = None, account_id: str | None = None) -> str:
    if handle:
        return f"https://x.com/{urllib.parse.quote(normalize_handle(handle) or '', safe='')}"
    if account_id:
        return f"https://x.com/intent/user?user_id={urllib.parse.quote(str(account_id), safe='')}"
    return ""


_SAFE_PROFILE_HOSTS = ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com")


def safe_profile_url(url: str | None) -> str:
    """Return `url` only if it is an https:// X/Twitter link; otherwise ''.

    Imported archives are untrusted input, and the URL is rendered as a link
    in the PWA, so `javascript:`/`data:`/third-party URLs are dropped.
    """
    raw = str(url or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 0x20 for ch in raw):
        return ""
    try:
        parsed = urllib.parse.urlsplit(raw)
        port = parsed.port
    except ValueError:
        return ""
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() not in _SAFE_PROFILE_HOSTS:
        return ""
    if parsed.username or parsed.password or port is not None:
        return ""
    return raw


def parse_following_js(raw_text: str) -> list[dict[str, str | None]]:
    """Parse X Data Archive `following.js` (with or without `window.YTD... = ` prefix)."""
    text = raw_text.strip()
    if not text:
        return []
    # Strip leading JS assignment such as `window.YTD.following.part0 = [...]`
    if not text.startswith("["):
        eq_idx = text.find("=")
        bracket_idx = text.find("[", eq_idx + 1 if eq_idx != -1 else 0)
        if bracket_idx != -1:
            text = text[bracket_idx:].strip()
    # Strip trailing semicolon
    if text.endswith(";"):
        text = text[:-1].strip()

    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("following.js payload must decode to a JSON array")

    accounts: list[dict[str, str | None]] = []
    seen_ids: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        inner = item.get("following", item)
        if not isinstance(inner, dict):
            continue
        account_id = str(inner.get("accountId") or inner.get("account_id") or "").strip()
        if not account_id or account_id in seen_ids:
            continue
        seen_ids.add(account_id)
        user_link = safe_profile_url(inner.get("userLink") or inner.get("user_link"))
        if not user_link:
            user_link = build_profile_url(account_id=account_id)
        accounts.append(
            {
                "account_id": account_id,
                "handle": None,
                "display_name": "",
                "bio": "",
                "profile_url": user_link,
                "source": "archive",
            }
        )
    return accounts


def _is_handle_line(line: str) -> str | None:
    stripped = line.strip()
    m = re.match(r"^@([A-Za-z0-9_]{1,30})$", stripped)
    if m:
        return m.group(1).lower()
    m = re.match(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})/?$", stripped, re.I)
    if m:
        candidate = m.group(1).lower()
        if candidate not in {"i", "intent", "home", "search", "explore", "settings"}:
            return candidate
    return None


def _try_parse_delimited(text: str) -> list[dict[str, str | None]] | None:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    header = lines[0].lower()
    delim = None
    if "\t" in lines[0] and ("handle" in header or "username" in header or "bio" in header):
        delim = "\t"
    elif "," in lines[0] and ("handle" in header or "username" in header) and ("bio" in header or "name" in header):
        delim = ","
    if not delim:
        return None

    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    out: list[dict[str, str | None]] = []
    for row in reader:
        norm_row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        raw_handle = norm_row.get("handle") or norm_row.get("username") or norm_row.get("screen_name") or ""
        handle = normalize_handle(raw_handle)
        account_id = norm_row.get("account_id") or norm_row.get("id") or None
        if not handle and not account_id:
            continue
        display_name = norm_row.get("display_name") or norm_row.get("name") or ""
        bio = norm_row.get("bio") or norm_row.get("description") or ""
        out.append(
            {
                "account_id": account_id or None,
                "handle": handle,
                "display_name": display_name,
                "bio": bio,
                "profile_url": build_profile_url(handle=handle, account_id=account_id),
                "source": "paste",
            }
        )
    return out


def parse_following_paste(raw_text: str) -> list[dict[str, str | None]]:
    """
    Parse copy-pasted text from X's Following page or CSV/TSV into account records.

    Handles blocks like:
        Jane Quant
        @janequant
        Follows you
        Following
        Applied math, stochastic calculus, and ML for markets.
    As well as single-line formats like:
        @janequant - ML & quant research
    """
    text = raw_text.strip()
    if not text:
        return []

    delimited = _try_parse_delimited(text)
    if delimited is not None:
        return delimited

    raw_lines = [ln.strip() for ln in text.splitlines()]
    # First check if input is structured as @handle blocks
    handle_indices: list[tuple[int, str]] = []
    for idx, line in enumerate(raw_lines):
        if not line:
            continue
        h = _is_handle_line(line)
        if h:
            handle_indices.append((idx, h))

    accounts: list[dict[str, str | None]] = []
    seen_handles: set[str] = set()

    if handle_indices:
        for pos, (h_idx, handle) in enumerate(handle_indices):
            if handle in seen_handles:
                continue
            seen_handles.add(handle)
            # Display name is typically the non-empty, non-noise line immediately above @handle
            display_name = ""
            if h_idx > 0:
                prev_idx = h_idx - 1
                while prev_idx >= 0 and (not raw_lines[prev_idx] or raw_lines[prev_idx].lower() in NOISE_LINES):
                    prev_idx -= 1
                # Only treat as display name if it's not part of the previous account's bio far above
                prev_handle_idx = handle_indices[pos - 1][0] if pos > 0 else -1
                if prev_idx > prev_handle_idx:
                    candidate = raw_lines[prev_idx]
                    if candidate.lower() not in NOISE_LINES and not _is_handle_line(candidate):
                        display_name = candidate

            # Bio lines are between h_idx + 1 and the display name of the next handle
            next_limit = len(raw_lines)
            if pos + 1 < len(handle_indices):
                next_h_idx = handle_indices[pos + 1][0]
                # Reserve the line right before the next handle as next account's display name if non-noise
                reserve = next_h_idx - 1
                while reserve > h_idx and (not raw_lines[reserve] or raw_lines[reserve].lower() in NOISE_LINES):
                    reserve -= 1
                next_limit = reserve if reserve > h_idx else next_h_idx

            bio_lines: list[str] = []
            for bi in range(h_idx + 1, next_limit):
                bl = raw_lines[bi]
                if not bl or bl.lower() in NOISE_LINES:
                    continue
                bio_lines.append(bl)
            bio = " ".join(bio_lines).strip()
            accounts.append(
                {
                    "account_id": None,
                    "handle": handle,
                    "display_name": display_name,
                    "bio": bio,
                    "profile_url": build_profile_url(handle=handle),
                    "source": "paste",
                }
            )
        return accounts

    # Fallback: single-line "@handle - bio" or "@handle: bio" entries
    for line in raw_lines:
        if not line:
            continue
        m = re.match(r"^@([A-Za-z0-9_]{1,30})(?:\s*[-:|—–]\s*(.*))?$", line)
        if not m:
            continue
        handle = m.group(1).lower()
        if handle in seen_handles:
            continue
        seen_handles.add(handle)
        bio = (m.group(2) or "").strip()
        accounts.append(
            {
                "account_id": None,
                "handle": handle,
                "display_name": "",
                "bio": bio,
                "profile_url": build_profile_url(handle=handle),
                "source": "paste",
            }
        )
    return accounts


def upsert_accounts(conn: sqlite3.Connection, accounts: list[dict[str, Any]]) -> dict[str, int]:
    now = utc_now_iso()
    inserted = 0
    updated = 0
    skipped = 0

    for acc in accounts:
        account_id = str(acc.get("account_id") or "").strip() or None
        handle = normalize_handle(acc.get("handle"))
        if not account_id and not handle:
            skipped += 1
            continue

        display_name = str(acc.get("display_name") or "").strip()
        bio = str(acc.get("bio") or "").strip()
        source = str(acc.get("source") or "paste").strip()
        profile_url = safe_profile_url(acc.get("profile_url")) or build_profile_url(handle=handle, account_id=account_id)

        existing = None
        if account_id:
            existing = conn.execute("SELECT * FROM follows WHERE account_id = ?", (account_id,)).fetchone()
        if existing is None and handle:
            existing = conn.execute("SELECT * FROM follows WHERE handle = ?", (handle,)).fetchone()

        if existing is None:
            conn.execute(
                """
                INSERT INTO follows(
                    account_id, handle, display_name, bio, profile_url, source, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (account_id, handle, display_name, bio, profile_url, source, now),
            )
            inserted += 1
        else:
            new_account_id = existing["account_id"] or account_id
            new_handle = existing["handle"] or handle
            new_display = display_name if display_name else existing["display_name"]
            new_bio = bio if bio else existing["bio"]
            new_url = build_profile_url(handle=new_handle, account_id=new_account_id) or existing["profile_url"]
            new_source = existing["source"]
            if source != existing["source"] and existing["source"] in ("archive", "paste"):
                new_source = "hybrid"
            conn.execute(
                """
                UPDATE follows
                SET account_id = ?, handle = ?, display_name = ?, bio = ?,
                    profile_url = ?, source = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_account_id, new_handle, new_display, new_bio, new_url, new_source, now, existing["id"]),
            )
            updated += 1

    conn.commit()
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "total": inserted + updated}


def _extract_voice_keywords(state_dir: Path) -> set[str]:
    voice_path = state_dir / "voice.md"
    if not voice_path.is_file():
        return set()
    text = voice_path.read_text(encoding="utf-8").lower()
    # Focus on words >= 3 chars, excluding markdown syntax and stopwords
    tokens = re.findall(r"[a-z][a-z0-9_+-]{2,}", text)
    return {t for t in tokens if t not in STOPWORDS and not t.startswith("http")}


def heuristic_score(
    state_dir: Path,
    *,
    only_unclassified: bool = True,
    keep_keywords: list[str] | None = None,
    vip_keywords: list[str] | None = None,
    noise_keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically score accounts offline using voice.md + optional preset keywords."""
    conn = connect_db(state_dir)
    try:
        voice_kw = _extract_voice_keywords(state_dir)
        keep_kw = {k.lower().strip() for k in (keep_keywords or []) if k.strip()} | voice_kw
        vip_kw = {k.lower().strip() for k in (vip_keywords or []) if k.strip()}
        noise_kw = {k.lower().strip() for k in (noise_keywords or []) if k.strip()} | DEFAULT_NOISE_KEYWORDS

        query = "SELECT * FROM follows WHERE protected = 0"
        if only_unclassified:
            query += " AND bucket = 'UNCLASSIFIED'"
        rows = conn.execute(query).fetchall()

        now = utc_now_iso()
        scored = 0
        counts = {"VIP_ENGAGE": 0, "KEEP": 0, "MUTE": 0, "UNFOLLOW": 0}

        for row in rows:
            haystack = f"{row['display_name']} {row['handle'] or ''} {row['bio']}".lower()
            if not haystack.strip() or (not row["bio"].strip() and not row["display_name"].strip()):
                # Archive-only ID with no bio yet: keep unclassified unless explicitly scored later
                continue

            vip_hits = sorted(k for k in vip_kw if k in haystack)
            keep_hits = sorted(k for k in keep_kw if len(k) >= 3 and k in haystack)
            noise_hits = sorted(k for k in noise_kw if k in haystack)

            score = 45
            score += min(len(vip_hits) * 18, 45)
            score += min(len(keep_hits) * 8, 35)
            score -= min(len(noise_hits) * 20, 45)
            score = max(0, min(100, score))

            if score >= 85:
                bucket = "VIP_ENGAGE"
            elif score >= 55:
                bucket = "KEEP"
            elif score >= 30:
                bucket = "MUTE"
            else:
                bucket = "UNFOLLOW"

            parts: list[str] = []
            if vip_hits:
                parts.append(f"vip hits: {', '.join(vip_hits[:4])}")
            if keep_hits:
                parts.append(f"niche hits: {', '.join(keep_hits[:5])}")
            if noise_hits:
                parts.append(f"noise hits: {', '.join(noise_hits[:3])}")
            rationale = "Offline heuristic (" + ("; ".join(parts) if parts else "weak niche overlap") + ")"

            conn.execute(
                """
                UPDATE follows
                SET bucket = ?, score = ?, rationale = ?, updated_at = ?
                WHERE id = ? AND protected = 0
                """,
                (bucket, score, rationale, now, row["id"]),
            )
            counts[bucket] += 1
            scored += 1

        conn.commit()
    finally:
        conn.close()
    sync_cleaner_markdown(state_dir)
    return {"scored": scored, "buckets": counts}


def apply_classifications(state_dir: Path, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply AI or manual classifications, strictly protecting rows with protected=1."""
    conn = connect_db(state_dir)
    now = utc_now_iso()
    applied = 0
    skipped_protected = 0
    not_found = 0

    try:
        for item in items:
            bucket = str(item.get("bucket") or "").upper().strip()
            if bucket not in VALID_BUCKETS:
                continue
            score_raw = item.get("score")
            score = None
            if score_raw is not None:
                score = max(0, min(100, int(round(float(score_raw)))))
            rationale = str(item.get("rationale") or "").strip()[:500]

            row = None
            if item.get("id") is not None:
                row = conn.execute("SELECT * FROM follows WHERE id = ?", (int(item["id"]),)).fetchone()
            if row is None and item.get("handle"):
                h = normalize_handle(str(item["handle"]))
                if h:
                    row = conn.execute("SELECT * FROM follows WHERE handle = ?", (h,)).fetchone()
            if row is None and item.get("account_id"):
                row = conn.execute(
                    "SELECT * FROM follows WHERE account_id = ?", (str(item["account_id"]).strip(),)
                ).fetchone()

            if row is None:
                not_found += 1
                continue
            if row["protected"]:
                skipped_protected += 1
                continue

            conn.execute(
                """
                UPDATE follows
                SET bucket = ?, score = ?, rationale = ?, updated_at = ?
                WHERE id = ?
                """,
                (bucket, score, rationale, now, row["id"]),
            )
            applied += 1

        conn.commit()
    finally:
        conn.close()
    sync_cleaner_markdown(state_dir)
    return {"applied": applied, "skipped_protected": skipped_protected, "not_found": not_found}


def get_daily_cap(conn: sqlite3.Connection) -> int:
    raw = get_meta(conn, "daily_unfollow_cap", str(DEFAULT_DAILY_CAP))
    try:
        return max(1, min(100, int(raw or DEFAULT_DAILY_CAP)))
    except ValueError:
        return DEFAULT_DAILY_CAP


def get_summary(state_dir: Path, cap: int | None = None) -> dict[str, Any]:
    conn = connect_db(state_dir)
    try:
        daily_cap = cap if cap is not None else get_daily_cap(conn)
        today = today_iso()
        total = conn.execute("SELECT COUNT(*) FROM follows").fetchone()[0]
        protected = conn.execute("SELECT COUNT(*) FROM follows WHERE protected = 1").fetchone()[0]

        bucket_rows = conn.execute(
            "SELECT bucket, COUNT(*) AS cnt FROM follows WHERE status = 'active' GROUP BY bucket"
        ).fetchall()
        buckets = {b: 0 for b in VALID_BUCKETS}
        for r in bucket_rows:
            buckets[r["bucket"]] = r["cnt"]

        status_rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM follows GROUP BY status").fetchall()
        statuses = {s: 0 for s in VALID_STATUSES}
        for r in status_rows:
            statuses[r["status"]] = r["cnt"]

        unfollowed_today = conn.execute(
            "SELECT COUNT(*) FROM follows WHERE status = 'unfollowed' AND actioned_at LIKE ?",
            (f"{today}%",),
        ).fetchone()[0]

        remaining_today = max(0, daily_cap - unfollowed_today)
        vip_promoted = conn.execute(
            "SELECT COUNT(*) FROM follows WHERE bucket = 'VIP_ENGAGE' AND promoted_to_plan = 1"
        ).fetchone()[0]

        return {
            "total": total,
            "protected": protected,
            "buckets": buckets,
            "statuses": statuses,
            "daily_cap": daily_cap,
            "unfollowed_today": unfollowed_today,
            "remaining_today": remaining_today,
            "vip_promoted": vip_promoted,
        }
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "account_id": row["account_id"],
        "handle": row["handle"],
        "display_name": row["display_name"],
        "bio": row["bio"],
        "profile_url": safe_profile_url(row["profile_url"]) or build_profile_url(row["handle"], row["account_id"]),
        "source": row["source"],
        "bucket": row["bucket"],
        "score": row["score"],
        "rationale": row["rationale"],
        "protected": bool(row["protected"]),
        "status": row["status"],
        "queued_date": row["queued_date"],
        "actioned_at": row["actioned_at"],
        "promoted_to_plan": bool(row["promoted_to_plan"]),
        "updated_at": row["updated_at"],
    }


def get_daily_batch(
    state_dir: Path,
    *,
    cap: int | None = None,
    include_mute: bool = False,
) -> dict[str, Any]:
    conn = connect_db(state_dir)
    try:
        daily_cap = cap if cap is not None else get_daily_cap(conn)
        today = today_iso()
        unfollowed_today = conn.execute(
            "SELECT COUNT(*) FROM follows WHERE status = 'unfollowed' AND actioned_at LIKE ?",
            (f"{today}%",),
        ).fetchone()[0]
        remaining = max(0, daily_cap - unfollowed_today)

        target_buckets = ("UNFOLLOW", "MUTE") if include_mute else ("UNFOLLOW",)
        placeholders = ",".join("?" for _ in target_buckets)
        rows = conn.execute(
            f"""
            SELECT * FROM follows
            WHERE status = 'active'
              AND protected = 0
              AND bucket IN ({placeholders})
            ORDER BY
              CASE bucket WHEN 'UNFOLLOW' THEN 0 WHEN 'MUTE' THEN 1 ELSE 2 END,
              COALESCE(score, 50) ASC,
              id ASC
            LIMIT ?
            """,
            (*target_buckets, remaining),
        ).fetchall()

        if rows:
            ids = [r["id"] for r in rows]
            id_ph = ",".join("?" for _ in ids)
            conn.execute(f"UPDATE follows SET queued_date = ? WHERE id IN ({id_ph})", (today, *ids))
            conn.commit()

        return {
            "date": today,
            "daily_cap": daily_cap,
            "unfollowed_today": unfollowed_today,
            "remaining_today": remaining,
            "batch": [_row_to_dict(r) for r in rows],
        }
    finally:
        conn.close()


def list_accounts(
    state_dir: Path,
    *,
    bucket: str | None = None,
    status: str | None = None,
    search: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    conn = connect_db(state_dir)
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if bucket and bucket.upper() != "ALL":
            clauses.append("bucket = ?")
            params.append(bucket.upper())
        if status and status.lower() != "all":
            clauses.append("status = ?")
            params.append(status.lower())
        if search:
            like = f"%{search.strip().lower()}%"
            clauses.append("(LOWER(COALESCE(handle,'')) LIKE ? OR LOWER(display_name) LIKE ? OR LOWER(bio) LIKE ?)")
            params.extend([like, like, like])

        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        total = conn.execute(f"SELECT COUNT(*) FROM follows {where}", params).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT * FROM follows {where}
            ORDER BY
              CASE bucket
                WHEN 'VIP_ENGAGE' THEN 0
                WHEN 'UNFOLLOW' THEN 1
                WHEN 'MUTE' THEN 2
                WHEN 'KEEP' THEN 3
                ELSE 4
              END,
              COALESCE(score, -1) DESC,
              id ASC
            LIMIT ? OFFSET ?
            """,
            (*params, limit, offset),
        ).fetchall()
        return {"total": total, "accounts": [_row_to_dict(r) for r in rows]}
    finally:
        conn.close()


def mark_account(
    state_dir: Path,
    *,
    row_id: int | None = None,
    handle: str | None = None,
    account_id: str | None = None,
    status: str | None = None,
    bucket: str | None = None,
    protected: bool | None = None,
) -> dict[str, Any]:
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        row = None
        if row_id is not None:
            row = conn.execute("SELECT * FROM follows WHERE id = ?", (int(row_id),)).fetchone()
        elif handle:
            h = normalize_handle(handle)
            if h:
                row = conn.execute("SELECT * FROM follows WHERE handle = ?", (h,)).fetchone()
        elif account_id:
            row = conn.execute("SELECT * FROM follows WHERE account_id = ?", (str(account_id).strip(),)).fetchone()
        if row is None:
            raise KeyError("Account not found")

        new_status = row["status"]
        new_actioned = row["actioned_at"]
        if status is not None:
            st = status.lower().strip()
            if st not in VALID_STATUSES:
                raise ValueError(f"Invalid status: {status}")
            new_status = st
            new_actioned = now if st in ("unfollowed", "muted", "kept") else None

        new_bucket = row["bucket"]
        if bucket is not None:
            bk = bucket.upper().strip()
            if bk not in VALID_BUCKETS:
                raise ValueError(f"Invalid bucket: {bucket}")
            new_bucket = bk

        new_protected = int(row["protected"])
        if protected is not None:
            new_protected = 1 if protected else 0
            if new_protected and new_bucket == "UNFOLLOW":
                new_bucket = "KEEP"

        conn.execute(
            """
            UPDATE follows
            SET status = ?, bucket = ?, protected = ?, actioned_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_status, new_bucket, new_protected, new_actioned, now, row["id"]),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM follows WHERE id = ?", (row["id"],)).fetchone()
    finally:
        conn.close()
    sync_cleaner_markdown(state_dir)
    return _row_to_dict(updated)


def promote_vips(state_dir: Path, *, limit: int = 20) -> dict[str, Any]:
    """Idempotently sync VIP_ENGAGE accounts into $X_STATE/plan.md between markers."""
    conn = connect_db(state_dir)
    now = utc_now_iso()
    try:
        rows = conn.execute(
            """
            SELECT * FROM follows
            WHERE bucket = 'VIP_ENGAGE' AND status = 'active'
            ORDER BY COALESCE(score, 0) DESC, id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        vip_lines: list[str] = []
        promoted_handles: list[str] = []
        ids: list[int] = []
        for r in rows:
            label = f"@{r['handle']}" if r["handle"] else (f"id:{r['account_id']}" if r["account_id"] else f"row:{r['id']}")
            score_txt = f"{r['score']}/100" if r["score"] is not None else "n/a"
            reason = r["rationale"] or (r["bio"][:80] + ("..." if len(r["bio"]) > 80 else ""))
            vip_lines.append(f"- {label} ({score_txt}) — {reason or 'High-signal niche account'}")
            promoted_handles.append(label)
            ids.append(r["id"])

        block_body = "\n".join(vip_lines) if vip_lines else "- (No VIP_ENGAGE accounts yet — run `/x-clean` to classify follows.)"
        block = (
            f"{VIP_START_MARKER}\n"
            f"## VIP Engage Roster (synced by `/x-clean` on {today_iso()})\n\n"
            f"{block_body}\n"
            f"{VIP_END_MARKER}"
        )

        plan_path = state_dir / "plan.md"
        if plan_path.is_file():
            existing_md = plan_path.read_text(encoding="utf-8")
            pattern = re.compile(
                re.escape(VIP_START_MARKER) + r".*?" + re.escape(VIP_END_MARKER),
                re.DOTALL,
            )
            if pattern.search(existing_md):
                new_md = pattern.sub(block, existing_md)
            else:
                new_md = existing_md.rstrip() + "\n\n" + block + "\n"
        else:
            new_md = "# plan.md\n\n" + block + "\n"
        plan_path.write_text(new_md, encoding="utf-8")

        if ids:
            ph = ",".join("?" for _ in ids)
            conn.execute(
                f"UPDATE follows SET promoted_to_plan = 1, updated_at = ? WHERE id IN ({ph})",
                (now, *ids),
            )
            conn.commit()
    finally:
        conn.close()

    sync_cleaner_markdown(state_dir)
    return {"promoted": len(promoted_handles), "handles": promoted_handles, "plan_path": str(state_dir / "plan.md")}


def sync_cleaner_markdown(state_dir: Path) -> Path:
    """Write a readable summary of follow-cleaner progress and VIP roster to `$X_STATE/cleaner.md`."""
    summary = get_summary(state_dir)
    conn = connect_db(state_dir)
    try:
        vips = conn.execute(
            """
            SELECT handle, account_id, display_name, score, rationale
            FROM follows
            WHERE bucket = 'VIP_ENGAGE' AND status = 'active'
            ORDER BY COALESCE(score, 0) DESC, id ASC
            LIMIT 25
            """
        ).fetchall()
    finally:
        conn.close()

    lines = [
        "# cleaner.md",
        "",
        f"Updated: {utc_now_iso()}",
        "",
        "## Inventory Summary",
        "",
        f"- **Total tracked:** {summary['total']}",
        f"- **Protected (whitelist):** {summary['protected']}",
        f"- **Daily safe unfollow cap:** {summary['daily_cap']} (done today: {summary['unfollowed_today']}, remaining: {summary['remaining_today']})",
        "",
        "## Active Buckets",
        "",
        f"- **VIP_ENGAGE:** {summary['buckets']['VIP_ENGAGE']}",
        f"- **KEEP:** {summary['buckets']['KEEP']}",
        f"- **MUTE:** {summary['buckets']['MUTE']}",
        f"- **UNFOLLOW:** {summary['buckets']['UNFOLLOW']}",
        f"- **UNCLASSIFIED:** {summary['buckets']['UNCLASSIFIED']}",
        "",
        "## Status Totals",
        "",
        f"- **active:** {summary['statuses']['active']}",
        f"- **kept:** {summary['statuses']['kept']}",
        f"- **muted:** {summary['statuses']['muted']}",
        f"- **unfollowed:** {summary['statuses']['unfollowed']}",
        "",
        "## Top VIP_ENGAGE Accounts",
        "",
    ]
    if vips:
        for v in vips:
            label = f"@{v['handle']}" if v["handle"] else f"id:{v['account_id']}"
            score_txt = f"{v['score']}/100" if v["score"] is not None else "n/a"
            reason = v["rationale"] or v["display_name"] or ""
            lines.append(f"- {label} ({score_txt}) — {reason}")
    else:
        lines.append("- None yet. Import your following list and run `/x-clean` classification.")
    lines.append("")

    out_path = state_dir / "cleaner.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def _read_input_text(file_arg: str) -> str:
    if file_arg == "-":
        return sys.stdin.read()
    return Path(file_arg).read_text(encoding="utf-8")


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2))
        return
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                print(f"{k}: {json.dumps(v)}")
            else:
                print(f"{k}: {v}")
    else:
        print(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ToS-safe X Follow Accounts Cleaner")
    parser.add_argument("--state-dir", default=None, help="Override $X_STATE directory")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    p_arch = sub.add_parser("import-archive", help="Import X Data Archive following.js")
    p_arch.add_argument("file", help="Path to following.js (or '-' for stdin)")

    p_paste = sub.add_parser("import-paste", help="Import pasted X Following page text or CSV/TSV")
    p_paste.add_argument("file", help="Path to pasted text file (or '-' for stdin)")

    p_heur = sub.add_parser("heuristic-score", help="Offline heuristic score using voice.md")
    p_heur.add_argument("--all", action="store_true", help="Rescore already-classified unprotected rows")

    p_apply = sub.add_parser("apply-classifications", help="Apply JSON classifications (skips protected)")
    p_apply.add_argument("file", help="Path to JSON array of classifications (or '-' for stdin)")

    p_batch = sub.add_parser("batch", help="Show today's safe manual unfollow batch")
    p_batch.add_argument("--cap", type=int, default=None, help="Override daily cap")
    p_batch.add_argument("--include-mute", action="store_true", help="Also include MUTE bucket")

    p_mark = sub.add_parser("mark", help="Mark an account's status, bucket, or protected flag")
    p_mark.add_argument("--id", type=int, default=None, dest="row_id")
    p_mark.add_argument("--handle", default=None)
    p_mark.add_argument("--account-id", default=None)
    p_mark.add_argument("--status", choices=VALID_STATUSES, default=None)
    p_mark.add_argument("--bucket", choices=VALID_BUCKETS, default=None)
    p_mark.add_argument("--protect", action="store_true")
    p_mark.add_argument("--unprotect", action="store_true")

    p_vip = sub.add_parser("promote-vip", help="Sync VIP_ENGAGE roster into plan.md")
    p_vip.add_argument("--limit", type=int, default=20)

    sub.add_parser("summary", help="Show cleaner summary stats")

    args = parser.parse_args(argv)
    state_dir = resolve_state_dir(args.state_dir)

    if args.command == "import-archive":
        accounts = parse_following_js(_read_input_text(args.file))
        conn = connect_db(state_dir)
        try:
            stats = upsert_accounts(conn, accounts)
        finally:
            conn.close()
        sync_cleaner_markdown(state_dir)
        _emit({"parsed": len(accounts), **stats}, args.json)
        return 0

    if args.command == "import-paste":
        accounts = parse_following_paste(_read_input_text(args.file))
        conn = connect_db(state_dir)
        try:
            stats = upsert_accounts(conn, accounts)
        finally:
            conn.close()
        sync_cleaner_markdown(state_dir)
        _emit({"parsed": len(accounts), **stats}, args.json)
        return 0

    if args.command == "heuristic-score":
        res = heuristic_score(state_dir, only_unclassified=not args.all)
        _emit(res, args.json)
        return 0

    if args.command == "apply-classifications":
        payload = json.loads(_read_input_text(args.file))
        items = payload.get("classifications", payload) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValueError("Classifications JSON must be a list or {\"classifications\": [...]}")
        res = apply_classifications(state_dir, items)
        _emit(res, args.json)
        return 0

    if args.command == "batch":
        res = get_daily_batch(state_dir, cap=args.cap, include_mute=args.include_mute)
        _emit(res, args.json)
        return 0

    if args.command == "mark":
        prot: bool | None = None
        if args.protect:
            prot = True
        elif args.unprotect:
            prot = False
        res = mark_account(
            state_dir,
            row_id=args.row_id,
            handle=args.handle,
            account_id=args.account_id,
            status=args.status,
            bucket=args.bucket,
            protected=prot,
        )
        _emit(res, args.json)
        return 0

    if args.command == "promote-vip":
        res = promote_vips(state_dir, limit=args.limit)
        _emit(res, args.json)
        return 0

    if args.command == "summary":
        _emit(get_summary(state_dir), args.json)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
