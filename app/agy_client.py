#!/usr/bin/env python3
"""
agy_client.py - zero-dependency orchestration wrapper for the local `agy` CLI.

Runs `agy -p` in headless mode using the user's existing authenticated plan:
  - Structured JSON outputs (`--output-format json --json-schema <file>`) for
    follow classification, sprint planning, and sprint retrospectives.
  - Streaming NDJSON outputs (`--output-format stream-json`) forwarded as SSE
    events for Coach Chat and interactive drafting in the Studio.

Never logs into external services or asks the user to paste secrets.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Iterator


class AgyError(RuntimeError):
    """Typed error raised when `agy` CLI is missing, unauthenticated, or fails."""


CLEANER_CLASSIFICATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "classifications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "handle": {"type": "string"},
                    "bucket": {
                        "type": "string",
                        "enum": ["VIP_ENGAGE", "KEEP", "MUTE", "UNFOLLOW"],
                    },
                    "score": {"type": "integer", "minimum": 0, "maximum": 100},
                    "rationale": {"type": "string"},
                },
                "required": ["id", "bucket", "score", "rationale"],
            },
        }
    },
    "required": ["classifications"],
}

SPRINT_TEXT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "markdown": {"type": "string"},
        "next_actions": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["title", "markdown", "next_actions"],
}


def find_agy_binary() -> str | None:
    return shutil.which("agy")


def check_health() -> dict[str, Any]:
    binary = find_agy_binary()
    if not binary:
        return {
            "available": False,
            "binary": None,
            "version": None,
            "message": "agy CLI not found on PATH. Install and authenticate `agy` to enable AI features; all offline tools still work.",
        }
    try:
        proc = subprocess.run(
            [binary, "--version"],
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        ver = (proc.stdout or proc.stderr).strip().splitlines()
        return {
            "available": proc.returncode == 0,
            "binary": binary,
            "version": ver[0] if ver else "unknown",
            "message": "ready" if proc.returncode == 0 else (proc.stderr.strip() or f"exit {proc.returncode}"),
        }
    except Exception as exc:
        return {"available": False, "binary": binary, "version": None, "message": str(exc)}


def build_command(
    prompt: str,
    *,
    output_format: str = "json",
    json_schema_path: Path | None = None,
    model: str | None = None,
    effort: str | None = None,
    binary: str | None = None,
) -> list[str]:
    cmd = [binary or find_agy_binary() or "agy", "-p", prompt, "--output-format", output_format]
    if json_schema_path is not None:
        cmd.extend(["--json-schema", str(json_schema_path)])
    if model and model.strip():
        cmd.extend(["--model", model.strip()])
    if effort and effort.strip():
        cmd.extend(["--effort", effort.strip()])
    return cmd


def _extract_structured_payload(stdout_text: str) -> Any:
    raw = stdout_text.strip()
    if not raw:
        raise AgyError("agy returned empty stdout")
    parsed = json.loads(raw)
    if isinstance(parsed, dict):
        status = str(parsed.get("status", "")).upper()
        if status == "ERROR":
            raise AgyError(str(parsed.get("error") or parsed.get("message") or "agy returned ERROR status"))
        if "structured_output" in parsed and parsed["structured_output"] is not None:
            return parsed["structured_output"]
        if "result" in parsed and isinstance(parsed["result"], (dict, list)):
            return parsed["result"]
        if "result" in parsed and isinstance(parsed["result"], str):
            try:
                return json.loads(parsed["result"])
            except json.JSONDecodeError:
                return {"raw": parsed["result"]}
    return parsed


def run_structured(
    prompt: str,
    schema: dict[str, Any],
    *,
    cwd: Path | None = None,
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 180,
) -> Any:
    binary = find_agy_binary()
    if not binary:
        raise AgyError("agy CLI is not installed or not on PATH. Authenticate `agy` locally or use offline quick score.")

    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(schema, tf)
        schema_path = Path(tf.name)

    try:
        cmd = build_command(
            prompt,
            output_format="json",
            json_schema_path=schema_path,
            model=model,
            effort=effort,
            binary=binary,
        )
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            raise AgyError(err or f"agy exited with status {proc.returncode}")
        return _extract_structured_payload(proc.stdout)
    except subprocess.TimeoutExpired as exc:
        raise AgyError(f"agy timed out after {timeout}s") from exc
    except json.JSONDecodeError as exc:
        raise AgyError(f"Failed to parse JSON from agy: {exc}") from exc
    finally:
        schema_path.unlink(missing_ok=True)


def parse_stream_event_line(line: str) -> dict[str, Any] | None:
    """Normalize one NDJSON line from `agy --output-format stream-json`."""
    stripped = line.strip()
    if not stripped:
        return None
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        return {"type": "delta", "text": stripped}

    if not isinstance(obj, dict):
        return None

    ev = str(obj.get("event") or obj.get("type") or "").lower()
    if ev == "error" or str(obj.get("status", "")).upper() == "ERROR":
        return {"type": "error", "error": str(obj.get("error") or obj.get("message") or "agy error")}

    if "text_delta" in obj and isinstance(obj["text_delta"], str):
        return {"type": "delta", "text": obj["text_delta"]}

    step = obj.get("step")
    if isinstance(step, dict):
        td = step.get("text_delta")
        if isinstance(td, str):
            return {"type": "delta", "text": td}

    if ev in ("result", "done") or obj.get("done") is True:
        res_text = obj.get("result") or obj.get("text") or obj.get("content") or ""
        if isinstance(res_text, str) and res_text:
            return {"type": "done", "text": res_text}
        return {"type": "done", "text": ""}

    if isinstance(obj.get("delta"), str):
        return {"type": "delta", "text": obj["delta"]}
    if isinstance(obj.get("text"), str) and ev in ("active", "agent_response", "message", ""):
        return {"type": "delta", "text": obj["text"]}
    return None


def stream_prompt(
    prompt: str,
    *,
    cwd: Path | None = None,
    model: str | None = None,
    effort: str | None = None,
) -> Iterator[dict[str, Any]]:
    binary = find_agy_binary()
    if not binary:
        yield {
            "type": "error",
            "error": "agy CLI is not installed or not on PATH. Install and authenticate `agy` to stream AI drafts.",
        }
        return

    cmd = build_command(prompt, output_format="stream-json", model=model, effort=effort, binary=binary)
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    emitted_done = False
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            event = parse_stream_event_line(line)
            if event is None:
                continue
            if event["type"] == "done":
                emitted_done = True
            yield event
        proc.wait(timeout=30)
        if proc.returncode != 0:
            err = (proc.stderr.read() if proc.stderr else "").strip()
            yield {"type": "error", "error": err or f"agy exited with status {proc.returncode}"}
        elif not emitted_done:
            yield {"type": "done", "text": ""}
    except Exception as exc:
        proc.kill()
        yield {"type": "error", "error": str(exc)}
    finally:
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()


def _truncate(text: str, limit: int = 3500) -> str:
    t = text.strip()
    return t if len(t) <= limit else (t[:limit] + "\n...[truncated]")


def build_coach_prompt(
    user_message: str,
    *,
    voice_md: str,
    sprint_md: str,
    cleaner_md: str,
    plan_md: str,
    history: list[dict[str, str]],
) -> str:
    hist_lines = []
    for m in history[-8:]:
        role = "User" if m["role"] == "user" else "Coach"
        hist_lines.append(f"{role}: {m['content']}")
    hist_block = "\n".join(hist_lines) if hist_lines else "(new conversation)"
    return (
        "You are the user's structured X Account Growth Coach (0 to 10,000 followers by end of 2027). "
        "Stay concise, concrete, and honest. Never fabricate metrics or proof (use {{your number}}). "
        "Never recommend scraping, auto-posting, or automated unfollowing.\n\n"
        f"--- voice.md ---\n{_truncate(voice_md, 2500)}\n\n"
        f"--- sprint.md ---\n{_truncate(sprint_md, 2000)}\n\n"
        f"--- cleaner.md ---\n{_truncate(cleaner_md, 1200)}\n\n"
        f"--- plan.md ---\n{_truncate(plan_md, 1500)}\n\n"
        f"--- recent chat ---\n{hist_block}\n\n"
        f"User: {user_message}\nCoach:"
    )


def build_draft_prompt(
    mode: str,
    brief: str,
    *,
    voice_md: str,
    sprint_md: str,
    plan_md: str,
) -> str:
    mode_guidance = {
        "post": "Write ONE crisp X post in the user's voice. No hashtags, no 'A thread', no AI slop.",
        "thread": "Write an X thread separated by lines containing exactly `---`. Make post 1 a strong standalone hook.",
        "comment": "Write a high-signal reply/comment adding genuine insight, data, or a sharp counterpoint. No generic praise.",
        "reply": "Write a warm, substantive reply under the user's own post that invites further conversation.",
        "repurpose": "Extract 3 standalone post drafts separated by lines containing `---` from the source notes below.",
    }.get(mode, "Write ONE crisp X post in the user's voice.")
    return (
        f"You are executing the `/x-{mode}` workflow. Output ONLY the ready-to-paste draft text "
        "(no preamble, no surrounding markdown fences). "
        "Read the voice profile carefully, never use em dashes or AI slop words, and never invent proof "
        "(use {{your number}} if a real figure is needed).\n\n"
        f"Task: {mode_guidance}\n\n"
        f"--- voice.md ---\n{_truncate(voice_md, 3000)}\n\n"
        f"--- sprint.md ---\n{_truncate(sprint_md, 1200)}\n\n"
        f"--- plan.md ---\n{_truncate(plan_md, 1000)}\n\n"
        f"User brief / source:\n{brief.strip()}\n"
    )


def build_sprint_plan_prompt(*, voice_md: str, sprint_md: str, cleaner_md: str, audit_summary: str) -> str:
    return (
        "Generate a concrete 2-week Sprint Plan in Markdown for the active sprint described in `sprint.md`. "
        "Include: (1) Sprint Goal & main metric, (2) 3 content angles aligned to `voice.md`, "
        "(3) Weekly thread/artifact plan, (4) Daily 30-45 min reply + cleanup focus, and "
        "(5) 3 concrete next actions. Never fabricate metrics — use {{your number}} where missing.\n\n"
        f"--- voice.md ---\n{_truncate(voice_md, 2500)}\n\n"
        f"--- sprint.md ---\n{_truncate(sprint_md, 2000)}\n\n"
        f"--- cleaner.md ---\n{_truncate(cleaner_md, 1000)}\n\n"
        f"--- latest audit ---\n{_truncate(audit_summary, 1000)}\n"
    )


def build_retro_prompt(*, voice_md: str, sprint_md: str, cleaner_md: str, audit_summary: str) -> str:
    return (
        "Write an honest 2-week Sprint Retrospective in Markdown based on the real state below. "
        "Cover: What Worked, What Lagged, Evidence from Audit/Cleaner, One Thing to STOP, "
        "One Thing to DOUBLE DOWN ON, and 3 concrete actions for the next sprint. "
        "Never fabricate numbers — use {{your number}} if data is missing.\n\n"
        f"--- voice.md ---\n{_truncate(voice_md, 2000)}\n\n"
        f"--- sprint.md ---\n{_truncate(sprint_md, 2000)}\n\n"
        f"--- cleaner.md ---\n{_truncate(cleaner_md, 1000)}\n\n"
        f"--- latest audit ---\n{_truncate(audit_summary, 1200)}\n"
    )


def build_cleaner_classify_prompt(accounts: list[dict[str, Any]], *, voice_md: str) -> str:
    slim = [
        {
            "id": a["id"],
            "handle": a.get("handle") or "",
            "display_name": a.get("display_name") or "",
            "bio": (a.get("bio") or "")[:300],
        }
        for a in accounts
    ]
    return (
        "Classify each X account against the user's positioning in `voice.md` into one of 4 buckets:\n"
        "- VIP_ENGAGE (85-100): high-signal niche leaders, active peers, or collaborators worth replying to daily.\n"
        "- KEEP (55-84): clearly relevant to the niche or genuinely useful signal.\n"
        "- MUTE (30-54): borderline or noisy right now.\n"
        "- UNFOLLOW (0-29): off-niche, spam, engagement bait, crypto/promo noise, or irrelevant.\n\n"
        "Return strict JSON matching the provided schema with a concise 1-sentence rationale per account.\n\n"
        f"--- voice.md ---\n{_truncate(voice_md, 2500)}\n\n"
        f"--- accounts ---\n{json.dumps(slim, indent=2)}\n"
    )
