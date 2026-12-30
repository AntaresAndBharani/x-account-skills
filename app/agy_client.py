#!/usr/bin/env python3
"""
agy_client.py - zero-dependency orchestration wrapper for the local `agy` CLI.

Runs `agy -p` in headless mode using the user's existing authenticated plan:
  - Structured JSON outputs (`--output-format json --json-schema <file>`) for
    follow classification, sprint planning, and sprint retrospectives.
  - Streaming NDJSON outputs (`--output-format stream-json`) forwarded as SSE
    events for Coach Chat and interactive drafting in the Studio.
  - Read-only capability discovery (`agy models` / `agy agents`) with short
    TTL caching and graceful offline fallback.

Never logs into external services or asks the user to paste secrets.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterator

VALID_EFFORTS: tuple[str, ...] = ("", "low", "medium", "high", "xhigh", "max")
EFFORT_CHOICES: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
VALID_MODES: tuple[str, ...] = ("", "default", "accept-edits", "auto", "plan")
MODE_CHOICES: tuple[str, ...] = ("default", "accept-edits", "auto", "plan")
TIMEOUT_CHOICES: tuple[str, ...] = ("1m", "2m", "5m", "10m", "20m")

_TIMEOUT_RE = re.compile(r"^(?:\d+(?:s|m|h))+$")
_TIMEOUT_PART_RE = re.compile(r"(\d+)(s|m|h)")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@ -]{0,119}$")
_AGENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")
_CONV_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")

_CACHE_TTL_SECONDS = 60.0
_cache_lock = threading.Lock()
_cap_cache: dict[str, Any] = {"ts": 0.0, "binary": None, "models": [], "agents": []}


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


def parse_timeout_seconds(value: str | None, *, default: int = 180) -> int:
    """Convert a validated Go duration string (e.g. '5m', '1m30s') into seconds."""
    text = (value or "").strip()
    if not text:
        return default
    if not _TIMEOUT_RE.match(text):
        raise ValueError(f"Invalid print timeout: {text!r} (expected e.g. 30s, 2m, 5m, 10m)")
    total = 0
    for amount, unit in _TIMEOUT_PART_RE.findall(text):
        n = int(amount)
        if unit == "s":
            total += n
        elif unit == "m":
            total += n * 60
        elif unit == "h":
            total += n * 3600
    if total <= 0:
        return default
    return total


def normalize_options(opts: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize user-supplied `agy` CLI options.

    Raises `ValueError` for invalid or flag-like values so HTTP handlers return 400
    and subprocess calls remain immune to option injection.
    """
    raw = opts or {}
    if not isinstance(raw, dict):
        raise ValueError("agy options must be an object")

    out: dict[str, Any] = {}

    if "model" in raw:
        model = str(raw.get("model") or "").strip()
        if model and (model.startswith("-") or not _MODEL_RE.match(model)):
            raise ValueError(f"Invalid agy model slug: {model!r}")
        out["model"] = model

    if "effort" in raw:
        effort = str(raw.get("effort") or "").strip().lower()
        if effort not in VALID_EFFORTS:
            raise ValueError(f"Invalid agy effort: {effort!r} (valid: {', '.join(EFFORT_CHOICES)})")
        out["effort"] = effort

    if "agent" in raw:
        agent = str(raw.get("agent") or "").strip()
        if agent and (agent.startswith("-") or not _AGENT_RE.match(agent)):
            raise ValueError(f"Invalid agy agent name: {agent!r}")
        out["agent"] = agent

    if "mode" in raw:
        mode = str(raw.get("mode") or "").strip().lower()
        if mode not in VALID_MODES:
            raise ValueError(f"Invalid agy mode: {mode!r} (valid: {', '.join(MODE_CHOICES)})")
        out["mode"] = mode

    if "timeout" in raw or "print_timeout" in raw:
        raw_to = raw.get("timeout") if "timeout" in raw else raw.get("print_timeout")
        timeout = str(raw_to or "").strip().lower()
        if timeout and not _TIMEOUT_RE.match(timeout):
            raise ValueError(f"Invalid agy print timeout: {timeout!r} (expected e.g. 30s, 2m, 5m, 10m)")
        out["timeout"] = timeout

    if "sandbox" in raw:
        out["sandbox"] = bool(raw.get("sandbox"))

    if "disable_slash_commands" in raw:
        out["disable_slash_commands"] = bool(raw.get("disable_slash_commands"))

    if "conversation_id" in raw:
        conv_id = str(raw.get("conversation_id") or "").strip()
        if conv_id and (conv_id.startswith("-") or not _CONV_ID_RE.match(conv_id)):
            raise ValueError(f"Invalid agy conversation_id: {conv_id!r}")
        out["conversation_id"] = conv_id

    if "continue_session" in raw:
        out["continue_session"] = bool(raw.get("continue_session"))

    return out


def _parse_models_output(text: str) -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lower = stripped.lower()
        if lower.startswith("available models") or lower.startswith("model ") and "label" in lower:
            continue
        parts = re.split(r"\s{2,}|\t+", stripped, maxsplit=1)
        if len(parts) == 2:
            slug, label = parts[0].strip(), parts[1].strip()
        else:
            tokens = stripped.split(None, 1)
            slug = tokens[0].strip()
            label = tokens[1].strip() if len(tokens) > 1 else slug
        if not slug or slug.startswith("-") or not _MODEL_RE.match(slug) or slug in seen:
            continue
        seen.add(slug)
        fixed = "orchestrator" in slug.lower() or "orchestrator" in label.lower()
        models.append({"slug": slug, "label": label or slug, "fixed_effort": fixed})
    return models


def _parse_agents_output(text: str) -> list[dict[str, Any]]:
    agents: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lower = stripped.lower()
        if lower.startswith("available agents") or lower.startswith("no custom agents"):
            continue
        parts = re.split(r"\s{2,}|\t+", stripped, maxsplit=1)
        if len(parts) == 2:
            name, desc = parts[0].strip(), parts[1].strip()
        else:
            tokens = stripped.split(None, 1)
            name = tokens[0].strip()
            desc = tokens[1].strip() if len(tokens) > 1 else ""
        if not name or name.startswith("-") or not _AGENT_RE.match(name) or name in seen:
            continue
        seen.add(name)
        agents.append({"name": name, "description": desc})
    return agents


def _run_discovery_subcommand(binary: str, subcommand: str, timeout: int = 10) -> str:
    try:
        proc = subprocess.run(
            [binary, subcommand],
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            return ""
        return proc.stdout or ""
    except Exception:
        return ""


def list_models(*, force_refresh: bool = False) -> list[dict[str, Any]]:
    return discover_capabilities(force_refresh=force_refresh)["models"]


def list_agents(*, force_refresh: bool = False) -> list[dict[str, Any]]:
    return discover_capabilities(force_refresh=force_refresh)["agents"]


def discover_capabilities(*, force_refresh: bool = False) -> dict[str, Any]:
    binary = find_agy_binary()
    if not binary:
        return {
            "models": [],
            "agents": [],
            "efforts": list(EFFORT_CHOICES),
            "modes": list(MODE_CHOICES),
            "timeouts": list(TIMEOUT_CHOICES),
        }
    now = time.monotonic()
    with _cache_lock:
        if (
            not force_refresh
            and _cap_cache["binary"] == binary
            and (now - float(_cap_cache["ts"])) < _CACHE_TTL_SECONDS
        ):
            return {
                "models": list(_cap_cache["models"]),
                "agents": list(_cap_cache["agents"]),
                "efforts": list(EFFORT_CHOICES),
                "modes": list(MODE_CHOICES),
                "timeouts": list(TIMEOUT_CHOICES),
            }

    models = _parse_models_output(_run_discovery_subcommand(binary, "models"))
    agents = _parse_agents_output(_run_discovery_subcommand(binary, "agents"))
    with _cache_lock:
        _cap_cache["ts"] = now
        _cap_cache["binary"] = binary
        _cap_cache["models"] = models
        _cap_cache["agents"] = agents

    return {
        "models": list(models),
        "agents": list(agents),
        "efforts": list(EFFORT_CHOICES),
        "modes": list(MODE_CHOICES),
        "timeouts": list(TIMEOUT_CHOICES),
    }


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
    agent: str | None = None,
    mode: str | None = None,
    print_timeout: str | None = None,
    sandbox: bool = False,
    disable_slash_commands: bool = False,
    conversation_id: str | None = None,
    binary: str | None = None,
) -> list[str]:
    norm = normalize_options(
        {
            "model": model or "",
            "effort": effort or "",
            "agent": agent or "",
            "mode": mode or "",
            "timeout": print_timeout or "",
            "sandbox": bool(sandbox),
            "disable_slash_commands": bool(disable_slash_commands),
            "conversation_id": conversation_id or "",
        }
    )
    cmd = [binary or find_agy_binary() or "agy", "-p", prompt, "--output-format", output_format]
    if json_schema_path is not None:
        cmd.extend(["--json-schema", str(json_schema_path)])
    if norm["model"]:
        cmd.extend(["--model", norm["model"]])
    if norm["effort"]:
        cmd.extend(["--effort", norm["effort"]])
    if norm["agent"]:
        cmd.extend(["--agent", norm["agent"]])
    if norm["mode"] and norm["mode"] != "default":
        cmd.extend(["--mode", norm["mode"]])
    if norm["timeout"]:
        cmd.extend(["--print-timeout", norm["timeout"]])
    if norm["sandbox"]:
        cmd.append("--sandbox")
    if norm["disable_slash_commands"]:
        cmd.append("--disable-slash-commands")
    if norm["conversation_id"]:
        cmd.extend(["--conversation", norm["conversation_id"]])
    return cmd


def _extract_structured_payload(stdout_text: str, meta_out: dict[str, Any] | None = None) -> Any:
    raw = stdout_text.strip()
    if not raw:
        raise AgyError("agy returned empty stdout")
    parsed = json.loads(raw)
    if isinstance(parsed, dict):
        if meta_out is not None:
            for key in ("conversation_id", "duration_seconds", "usage", "num_turns", "model", "agent"):
                if parsed.get(key) is not None:
                    meta_out[key] = parsed[key]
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
    agent: str | None = None,
    mode: str | None = None,
    print_timeout: str | None = None,
    sandbox: bool = False,
    disable_slash_commands: bool = False,
    conversation_id: str | None = None,
    timeout: int = 180,
    meta_out: dict[str, Any] | None = None,
) -> Any:
    binary = find_agy_binary()
    if not binary:
        raise AgyError("agy CLI is not installed or not on PATH. Authenticate `agy` locally or use offline quick score.")

    effective_timeout = timeout
    if print_timeout and print_timeout.strip():
        effective_timeout = max(30, parse_timeout_seconds(print_timeout, default=timeout) + 15)

    if meta_out is not None:
        for k, v in (
            ("model", (model or "").strip()),
            ("effort", (effort or "").strip()),
            ("agent", (agent or "").strip()),
            ("mode", (mode or "").strip()),
            ("timeout", (print_timeout or "").strip()),
        ):
            if v:
                meta_out.setdefault(k, v)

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
            agent=agent,
            mode=mode,
            print_timeout=print_timeout,
            sandbox=sandbox,
            disable_slash_commands=disable_slash_commands,
            conversation_id=conversation_id,
            binary=binary,
        )
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            text=True,
            capture_output=True,
            timeout=effective_timeout,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            raise AgyError(err or f"agy exited with status {proc.returncode}")
        return _extract_structured_payload(proc.stdout, meta_out=meta_out)
    except subprocess.TimeoutExpired as exc:
        raise AgyError(f"agy timed out after {effective_timeout}s") from exc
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

    if ev == "init":
        init_payload = obj.get("init") if isinstance(obj.get("init"), dict) else {}
        return {
            "type": "init",
            "conversation_id": str(obj.get("conversation_id") or init_payload.get("conversation_id") or ""),
            "model": str(init_payload.get("model") or ""),
            "agent": str(init_payload.get("agent") or ""),
            "permission_mode": str(init_payload.get("permission_mode") or ""),
        }

    step_update = obj.get("step_update")
    if isinstance(step_update, dict):
        td = step_update.get("text_delta")
        if isinstance(td, str):
            return {"type": "delta", "text": td}
        return None

    if "text_delta" in obj and isinstance(obj["text_delta"], str):
        return {"type": "delta", "text": obj["text_delta"]}

    step = obj.get("step")
    if isinstance(step, dict):
        td = step.get("text_delta")
        if isinstance(td, str):
            return {"type": "delta", "text": td}

    if ev in ("result", "done") or obj.get("done") is True:
        res_obj = obj.get("result")
        if isinstance(res_obj, dict):
            if str(res_obj.get("status", "")).upper() == "ERROR":
                return {"type": "error", "error": str(res_obj.get("error") or res_obj.get("message") or "agy error")}
            text = res_obj.get("response") or res_obj.get("text") or res_obj.get("content") or ""
            return {
                "type": "done",
                "text": text if isinstance(text, str) else "",
                "conversation_id": str(res_obj.get("conversation_id") or obj.get("conversation_id") or ""),
                "duration_seconds": res_obj.get("duration_seconds"),
                "usage": res_obj.get("usage") if isinstance(res_obj.get("usage"), dict) else None,
            }
        res_text = res_obj or obj.get("response") or obj.get("text") or obj.get("content") or ""
        return {
            "type": "done",
            "text": res_text if isinstance(res_text, str) else "",
        }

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
    agent: str | None = None,
    mode: str | None = None,
    print_timeout: str | None = None,
    sandbox: bool = False,
    disable_slash_commands: bool = False,
    conversation_id: str | None = None,
) -> Iterator[dict[str, Any]]:
    binary = find_agy_binary()
    if not binary:
        yield {
            "type": "error",
            "error": "agy CLI is not installed or not on PATH. Install and authenticate `agy` to stream AI drafts.",
        }
        return

    cmd = build_command(
        prompt,
        output_format="stream-json",
        model=model,
        effort=effort,
        agent=agent,
        mode=mode,
        print_timeout=print_timeout,
        sandbox=sandbox,
        disable_slash_commands=disable_slash_commands,
        conversation_id=conversation_id,
        binary=binary,
    )
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    emitted_done = False
    meta: dict[str, Any] = {}
    if model and model.strip():
        meta["model"] = model.strip()
    if effort and effort.strip():
        meta["effort"] = effort.strip()
    if agent and agent.strip():
        meta["agent"] = agent.strip()
    if mode and mode.strip():
        meta["mode"] = mode.strip()
    if conversation_id and conversation_id.strip():
        meta["conversation_id"] = conversation_id.strip()

    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            event = parse_stream_event_line(line)
            if event is None:
                continue
            if event["type"] == "init":
                for k in ("conversation_id", "model", "agent"):
                    if event.get(k):
                        meta[k] = event[k]
                yield event
                continue
            if event["type"] == "done":
                emitted_done = True
                for k in ("conversation_id", "duration_seconds", "usage"):
                    if event.get(k) not in (None, ""):
                        meta[k] = event[k]
                event = {**event, "meta": dict(meta)}
            yield event
        proc.wait(timeout=30)
        if proc.returncode != 0:
            err = (proc.stderr.read() if proc.stderr else "").strip()
            yield {"type": "error", "error": err or f"agy exited with status {proc.returncode}"}
        elif not emitted_done:
            yield {"type": "done", "text": "", "meta": dict(meta)}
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
