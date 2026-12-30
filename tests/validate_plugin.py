#!/usr/bin/env python3
"""
validate_plugin.py - validate x-account-skills against Google Antigravity's
plugin and Agent Skills specifications using only the Python standard library.

Checks:
  1. plugin.json schema compliance (v1 manifest fields, naming rules, URLs)
  2. rules/*.md frontmatter validity, trigger requirements, and 24 KB limit
  3. skills/<name>/SKILL.md frontmatter (name match, description bounds,
     negative triggers), body size (< 24 KB, <= 500 lines), and relative links
  4. Executable scripts under skills/*/scripts/*.py (shebang, 0755 perms, syntax)
  5. JSON reference datasets (valid JSON, regex compilation, rubric sum = 100)
  6. Zero leftover Claude-specific paths (~/.claude, .claude-plugin)
"""

import json
import os
import py_compile
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ALLOWED_PLUGIN_KEYS = {
    "$schema",
    "name",
    "displayName",
    "description",
    "version",
    "disabled",
    "logo",
    "suggestedPrompts",
    "skills",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}

EXPECTED_SKILLS = [
    "x-voice",
    "x-post",
    "x-thread",
    "x-comment",
    "x-reply",
    "x-profile",
    "x-plan",
    "x-viral",
    "x-human",
    "x-repurpose",
    "x-dm",
    "x-audit",
    "x-clean",
    "x-coach",
]

KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
FORBIDDEN_PREFIXES = ("antigravity", "gemini", "claude", "cursor")
FORBIDDEN_DISPLAY_SUFFIXES = ("plugin", "mcp")
VALID_RULE_TRIGGERS = {"always_on", "model_decision", "glob", "manual"}


def parse_frontmatter(text: str):
    """Minimal stdlib YAML frontmatter parser supporting single-line and folded scalars."""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    raw_fm = text[4:end]
    body = text[end + 5:]
    data = {}
    current_key = None
    block_lines = []

    def flush():
        nonlocal current_key, block_lines
        if current_key is not None:
            data[current_key] = " ".join(line.strip() for line in block_lines).strip()
            current_key = None
            block_lines = []

    for line in raw_fm.splitlines():
        if current_key is not None and (line.startswith("  ") or line.startswith("\t") or not line.strip()):
            block_lines.append(line)
            continue
        flush()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"Malformed frontmatter line: {line!r}")
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val in (">-", ">", "|-", "|"):
            current_key = key
            block_lines = []
        else:
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            data[key] = val
    flush()
    return data, body


def validate_plugin_json(errors: list):
    path = ROOT / "plugin.json"
    if not path.is_file():
        errors.append("Missing root plugin.json")
        return
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"plugin.json invalid JSON: {exc}")
        return

    if not isinstance(manifest, dict):
        errors.append("plugin.json must be a JSON object")
        return

    unknown = set(manifest) - ALLOWED_PLUGIN_KEYS
    if unknown:
        errors.append(f"plugin.json has unknown keys (additionalProperties=false): {sorted(unknown)}")

    name = manifest.get("name", "")
    if not isinstance(name, str) or not KEBAB_RE.match(name):
        errors.append(f"plugin.json 'name' must be kebab-case, got: {name!r}")
    elif any(name.startswith(p) for p in FORBIDDEN_PREFIXES):
        errors.append(f"plugin.json 'name' must not start with tool/provider prefix: {name!r}")

    display = manifest.get("displayName", "")
    if display:
        low = display.lower()
        if any(low.startswith(p) for p in FORBIDDEN_PREFIXES):
            errors.append(f"plugin.json 'displayName' must not start with tool/provider prefix: {display!r}")
        if any(low.endswith(" " + s) or low == s for s in FORBIDDEN_DISPLAY_SUFFIXES):
            errors.append(f"plugin.json 'displayName' should omit Plugin/MCP suffix: {display!r}")

    version = manifest.get("version", "")
    if not isinstance(version, str) or not SEMVER_RE.match(version):
        errors.append(f"plugin.json 'version' must follow SemVer, got: {version!r}")

    desc = manifest.get("description", "")
    if not isinstance(desc, str) or not (10 <= len(desc) <= 300):
        errors.append(f"plugin.json 'description' should be 10..300 chars, got {len(desc)}")

    for url_key in ("homepage", "repository"):
        val = manifest.get(url_key)
        if val is not None and not (isinstance(val, str) and val.startswith("https://")):
            errors.append(f"plugin.json '{url_key}' must use https://, got: {val!r}")

    author = manifest.get("author")
    if isinstance(author, dict):
        if "url" in author and not str(author["url"]).startswith("https://"):
            errors.append(f"plugin.json 'author.url' must use https://, got: {author['url']!r}")
        extra_author = set(author) - {"name", "email", "url"}
        if extra_author:
            errors.append(f"plugin.json 'author' has unknown keys: {sorted(extra_author)}")


def validate_rules(errors: list):
    rules_dir = ROOT / "rules"
    if not rules_dir.is_dir():
        errors.append("Missing rules/ directory")
        return
    rule_files = sorted(rules_dir.glob("*.md"))
    if not rule_files:
        errors.append("rules/ directory has no .md rule files")
        return

    for rf in rule_files:
        content = rf.read_text(encoding="utf-8")
        if len(content.encode("utf-8")) > 24000:
            errors.append(f"{rf.relative_to(ROOT)} exceeds 24 KB rule size limit")
        if rf.name in ("AGENTS.md", "GEMINI.md"):
            continue
        try:
            fm, _ = parse_frontmatter(content)
        except ValueError as exc:
            errors.append(f"{rf.relative_to(ROOT)}: {exc}")
            continue
        if not fm:
            errors.append(f"{rf.relative_to(ROOT)} missing YAML frontmatter")
            continue
        trigger = fm.get("trigger")
        if trigger not in VALID_RULE_TRIGGERS:
            errors.append(f"{rf.relative_to(ROOT)} invalid trigger: {trigger!r}")
        if trigger == "model_decision" and not fm.get("description"):
            errors.append(f"{rf.relative_to(ROOT)} trigger=model_decision requires 'description'")
        if trigger == "glob" and not fm.get("globs"):
            errors.append(f"{rf.relative_to(ROOT)} trigger=glob requires comma-separated 'globs'")


def validate_skills(errors: list):
    skills_dir = ROOT / "skills"
    if not skills_dir.is_dir():
        errors.append("Missing skills/ directory")
        return

    found = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
    if sorted(EXPECTED_SKILLS) != found:
        errors.append(f"Skill set mismatch: expected {sorted(EXPECTED_SKILLS)}, found {found}")

    rel_ref_re = re.compile(r"`((?:\.\./x-[a-z-]+/)?(?:scripts|references|assets)/[A-Za-z0-9_./-]+)`")

    for skill_dir in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        skill_md = skill_dir / "SKILL.md"
        rel = skill_md.relative_to(ROOT)
        if not skill_md.is_file():
            errors.append(f"Missing {rel}")
            continue
        text = skill_md.read_text(encoding="utf-8")
        try:
            fm, body = parse_frontmatter(text)
        except ValueError as exc:
            errors.append(f"{rel}: {exc}")
            continue
        if not fm:
            errors.append(f"{rel} missing YAML frontmatter")
            continue

        name = fm.get("name", "")
        if name != skill_dir.name:
            errors.append(f"{rel} frontmatter name {name!r} != directory name {skill_dir.name!r}")
        if not KEBAB_RE.match(name) or not (1 <= len(name) <= 64):
            errors.append(f"{rel} invalid skill name {name!r}")

        desc = fm.get("description", "")
        if not (1 <= len(desc) <= 1024):
            errors.append(f"{rel} description must be 1..1024 chars, got {len(desc)}")
        if "don't use" not in desc.lower() and "do not use" not in desc.lower():
            errors.append(f"{rel} description should include explicit negative triggers ('Don't use for...')")

        body_bytes = len(body.encode("utf-8"))
        body_lines = len(body.splitlines())
        if body_bytes > 24000:
            errors.append(f"{rel} body is {body_bytes} bytes (> 24,000 byte preloaded limit)")
        if body_lines > 500:
            errors.append(f"{rel} body is {body_lines} lines (> 500 line recommended bound)")

        for match in rel_ref_re.finditer(body):
            target = (skill_dir / match.group(1)).resolve()
            if not target.exists():
                errors.append(f"{rel} references missing path: {match.group(1)}")


def validate_scripts_and_references(errors: list):
    scripts = sorted((ROOT / "skills").glob("*/scripts/*.py"))
    if len(scripts) != 11:
        errors.append(f"Expected 11 Python scripts under skills/*/scripts/, found {len(scripts)}")

    for script in scripts:
        rel = script.relative_to(ROOT)
        first_line = script.read_text(encoding="utf-8").splitlines()[0]
        if not first_line.startswith("#!/usr/bin/env python3"):
            errors.append(f"{rel} missing #!/usr/bin/env python3 shebang")
        mode = script.stat().st_mode
        if not (mode & stat.S_IXUSR):
            errors.append(f"{rel} is not executable (expected chmod 0755)")
        try:
            py_compile.compile(str(script), doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(f"{rel} syntax error: {exc}")

    hooks_path = ROOT / "skills" / "x-post" / "references" / "hooks.json"
    hooks_data = json.loads(hooks_path.read_text(encoding="utf-8"))
    if len(hooks_data.get("hooks", [])) != 21:
        errors.append(f"hooks.json expected 21 formulas, got {len(hooks_data.get('hooks', []))}")
    for h in hooks_data.get("hooks", []):
        try:
            re.compile(h["match"], re.IGNORECASE)
        except re.error as exc:
            errors.append(f"hooks.json invalid regex for #{h.get('id')}: {exc}")

    slop_path = ROOT / "skills" / "x-human" / "references" / "slop.json"
    slop_data = json.loads(slop_path.read_text(encoding="utf-8"))
    for key in ("invisible", "typographic", "words", "phrases", "structures"):
        if not slop_data.get(key):
            errors.append(f"slop.json missing or empty key: {key}")
    for s in slop_data.get("structures", []):
        try:
            re.compile(s["regex"], re.MULTILINE)
        except re.error as exc:
            errors.append(f"slop.json invalid structure regex {s.get('id')}: {exc}")

    rubric_path = ROOT / "skills" / "x-profile" / "references" / "rubric.json"
    rubric_data = json.loads(rubric_path.read_text(encoding="utf-8"))
    items = rubric_data.get("items", [])
    total = sum(i.get("points", 0) for i in items)
    if len(items) != 12 or total != 100:
        errors.append(f"rubric.json expected 12 items totaling 100 pts, got {len(items)} totaling {total}")

    clean_rubric = json.loads((ROOT / "skills" / "x-clean" / "references" / "rubric.json").read_text(encoding="utf-8"))
    bucket_ids = {b.get("id") for b in clean_rubric.get("buckets", [])}
    if bucket_ids != {"VIP_ENGAGE", "KEEP", "MUTE", "UNFOLLOW"}:
        errors.append(f"x-clean rubric.json unexpected buckets: {sorted(bucket_ids)}")

    roadmap = json.loads((ROOT / "skills" / "x-coach" / "references" / "roadmap.json").read_text(encoding="utf-8"))
    if roadmap.get("total_sprints") != 26 or len(roadmap.get("phases", [])) != 4:
        errors.append("x-coach roadmap.json must define 4 phases and 26 total_sprints")

    preset = json.loads(
        (ROOT / "skills" / "x-coach" / "references" / "presets" / "quant-ai-cs-math.json").read_text(encoding="utf-8")
    )
    for key in ("id", "name", "voice_md", "vip_keywords", "keep_keywords", "noise_keywords"):
        if not preset.get(key):
            errors.append(f"quant-ai-cs-math.json missing required key: {key}")


def validate_no_claude_leaks(errors: list):
    leak_re = re.compile(r"~/\.claude|\.claude-plugin|\.claude/skills")
    scan_paths = [ROOT / "plugin.json"]
    scan_paths.extend((ROOT / "rules").glob("*.md"))
    scan_paths.extend((ROOT / "skills").rglob("*"))
    for p in scan_paths:
        if not p.is_file() or p.suffix == ".pyc" or "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        if leak_re.search(text):
            errors.append(f"{p.relative_to(ROOT)} contains leftover Claude path reference")


def run_validation():
    errors = []
    validate_plugin_json(errors)
    validate_rules(errors)
    validate_skills(errors)
    validate_scripts_and_references(errors)
    validate_no_claude_leaks(errors)
    return errors


def main():
    errors = run_validation()
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)
    print(
        f"VALIDATION PASSED: plugin.json, rules/, {len(EXPECTED_SKILLS)} skills, "
        "11 executable scripts, 6 reference datasets, zero Claude path leaks."
    )


if __name__ == "__main__":
    main()
