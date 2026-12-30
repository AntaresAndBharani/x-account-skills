#!/usr/bin/env python3
"""
test_claude_workflows.py - zero-dependency stdlib unittest suite verifying
the v1.4.0 Claude Code Review, interactive @claude, scheduled Security Review,
weekly Update Claude Plugins workflows, vendored plugin checksums, and docs.
"""

import importlib.util
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_ADVISOR_DISABLE_ENV_VARS = (
    "DISABLE_TELEMETRY",
    "CLAUDE_CODE_DISABLE_ADVISOR_TOOL",
    "CLAUDE_CODE_DISABLE_FEATURE_FLAGS",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
)

HEADLESS_SECURITY_GUARDS = (
    'ENABLE_PATTERN_RULES: "1"',
    'ENABLE_CODE_SECURITY_REVIEW: "0"',
    'ENABLE_STOP_REVIEW: "0"',
    'ENABLE_COMMIT_REVIEW: "0"',
)


def _load_workflow_script(name: str, rel_path: str):
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestClaudeWorkflows(unittest.TestCase):
    def test_claude_interactive_workflow_contract(self) -> None:
        claude_yml = REPO_ROOT / ".github" / "workflows" / "claude.yml"
        self.assertTrue(claude_yml.is_file(), ".github/workflows/claude.yml must exist")
        content = claude_yml.read_text(encoding="utf-8")

        self.assertIn("name: Claude Code", content)
        self.assertIn("actions/checkout@v7", content)
        self.assertNotIn("actions/checkout@v4", content)
        self.assertIn("anthropics/claude-code-action@v1", content)
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", content)
        self.assertIn("plugin_marketplaces: ./.claude/plugins", content)
        self.assertIn("frontend-design@fractanomics-official-plugins", content)
        self.assertIn("security-guidance@fractanomics-official-plugins", content)
        for guard in HEADLESS_SECURITY_GUARDS:
            self.assertIn(guard, content)
        self.assertIn('settings: \'{"advisorModel": "opus"}\'', content)
        self.assertIn("--model sonnet --effort high --advisor opus", content)
        self.assertIn("Skipping Claude Code step", content)
        self.assertNotIn("claude-opus-5-5", content)
        self.assertNotIn("Opus 5.5", content)
        self.assertNotIn("private repository", content)
        for forbidden_var in FORBIDDEN_ADVISOR_DISABLE_ENV_VARS:
            self.assertNotIn(forbidden_var, content)

    def test_pr_review_workflow_and_ci_parity_contract(self) -> None:
        pr_review_yml = REPO_ROOT / ".github" / "workflows" / "pr-review.yml"
        ci_yml = REPO_ROOT / ".github" / "workflows" / "ci.yml"

        self.assertTrue(pr_review_yml.is_file(), ".github/workflows/pr-review.yml must exist")
        self.assertTrue(ci_yml.is_file(), ".github/workflows/ci.yml must exist")

        ci_text = ci_yml.read_text(encoding="utf-8")
        ci_name_match = re.search(r"^name:\s*(.+)$", ci_text, flags=re.MULTILINE)
        self.assertIsNotNone(ci_name_match, "ci.yml must declare a top-level workflow name")
        ci_workflow_name = ci_name_match.group(1).strip().strip('"').strip("'")
        self.assertEqual(ci_workflow_name, "Validate & Test")
        self.assertIn("sync_claude_plugins.py --check", ci_text)

        review_text = pr_review_yml.read_text(encoding="utf-8")
        self.assertIn("name: PR Review", review_text)
        self.assertIn("ROUND_CAP: 3", review_text)
        self.assertIn('VERDICT_MARKER: "<!-- pr-review-verdict -->"', review_text)
        self.assertIn(f'CI_WORKFLOW_NAME: "{ci_workflow_name}"', review_text)
        self.assertIn("actions/checkout@v7", review_text)
        self.assertNotIn("actions/checkout@v4", review_text)
        self.assertIn("[skip pr-review]", review_text)
        self.assertIn("pr-review-hooks-gate", review_text)
        self.assertIn("pr-review-merge-aborted", review_text)
        self.assertIn("needs-human-review", review_text)
        self.assertIn("plugin_marketplaces: ./.claude/plugins", review_text)
        for guard in HEADLESS_SECURITY_GUARDS:
            self.assertIn(guard, review_text)
        self.assertIn("anthropics/claude-code-action@v1", review_text)
        self.assertIn(
            "--model sonnet --effort high --advisor opus --permission-mode default",
            review_text,
        )
        self.assertIn('settings: \'{"advisorModel": "opus"}\'', review_text)
        self.assertIn('--disallowedTools "Agent,Task"', review_text)
        self.assertIn("Fail when review produced no verdict", review_text)
        self.assertIn("rm -f pr_meta.json pr_diff.txt pr_review_output.json", review_text)
        self.assertIn("Skipping Claude review step", review_text)
        self.assertNotIn("private repository", review_text)
        self.assertNotIn("claude-opus-5-5", review_text)
        self.assertNotIn("Opus 5.5", review_text)
        for forbidden_var in FORBIDDEN_ADVISOR_DISABLE_ENV_VARS:
            self.assertNotIn(forbidden_var, review_text)

    def test_security_review_and_plugin_update_workflows(self) -> None:
        sec_yml = REPO_ROOT / ".github" / "workflows" / "security-review.yml"
        upd_yml = REPO_ROOT / ".github" / "workflows" / "update-claude-plugins.yml"
        sec_prompt = REPO_ROOT / ".github" / "workflows" / "prompts" / "security-review.md"

        self.assertTrue(sec_yml.is_file(), ".github/workflows/security-review.yml must exist")
        self.assertTrue(upd_yml.is_file(), ".github/workflows/update-claude-plugins.yml must exist")
        self.assertTrue(sec_prompt.is_file(), ".github/workflows/prompts/security-review.md must exist")

        sec_text = sec_yml.read_text(encoding="utf-8")
        self.assertIn("name: Security Review", sec_text)
        self.assertIn("actions/checkout@v7", sec_text)
        self.assertIn("actions/setup-python@v7", sec_text)
        self.assertIn('cron: "40 6 * * 1,3,5"', sec_text)
        self.assertIn("plugin_marketplaces: ./.claude/plugins", sec_text)
        self.assertIn("security-guidance@fractanomics-official-plugins", sec_text)
        self.assertIn("security_review_publish.py", sec_text)
        for guard in HEADLESS_SECURITY_GUARDS:
            self.assertIn(guard, sec_text)

        upd_text = upd_yml.read_text(encoding="utf-8")
        self.assertIn("name: Update Claude Plugins", upd_text)
        self.assertIn("actions/checkout@v7", upd_text)
        self.assertIn("actions/setup-python@v7", upd_text)
        self.assertIn('cron: "40 5 * * 0"', upd_text)
        self.assertIn("sync_claude_plugins.py --sync", upd_text)
        self.assertIn("sync_claude_plugins.py --check", upd_text)
        self.assertIn("sync_claude_plugins.py --publish", upd_text)

        sec_prompt_text = sec_prompt.read_text(encoding="utf-8")
        self.assertIn("security_review_output.json", sec_prompt_text)
        self.assertIn("validate_plugin.py", sec_prompt_text)
        self.assertIn("sync_claude_plugins.py --check", sec_prompt_text)

    def test_pr_review_prompt_docs_and_changelog_contract(self) -> None:
        prompt_md = REPO_ROOT / ".github" / "workflows" / "prompts" / "pr-review.md"
        changelog_md = REPO_ROOT / "CHANGELOG.md"
        claude_md = REPO_ROOT / "CLAUDE.md"
        sec_guidance_md = REPO_ROOT / ".claude" / "claude-security-guidance.md"
        arch_md = REPO_ROOT / "docs" / "architecture.md"

        for p in (prompt_md, changelog_md, claude_md, sec_guidance_md, arch_md):
            self.assertTrue(p.is_file(), f"{p} must exist")

        prompt_text = prompt_md.read_text(encoding="utf-8")
        self.assertIn("pr_review_output.json", prompt_text)
        self.assertIn("APPROVED", prompt_text)
        self.assertIn("CHANGES_REQUESTED", prompt_text)
        self.assertIn("Advisor Mode Guidance", prompt_text)
        self.assertIn("Headless CI Execution Constraints", prompt_text)
        self.assertIn("run_in_background", prompt_text)
        self.assertIn("validate_plugin.py", prompt_text)
        self.assertIn("sync_claude_plugins.py --check", prompt_text)
        self.assertIn("unittest discover", prompt_text)
        self.assertIn("docs/architecture.md", prompt_text)
        self.assertNotIn("Opus 5.5", prompt_text)

        changelog_text = changelog_md.read_text(encoding="utf-8")
        self.assertIn("## [Unreleased]", changelog_text)

    def test_vendored_plugins_and_scripts_integrity(self) -> None:
        sync_mod = _load_workflow_script(
            "sync_claude_plugins", ".github/workflows/scripts/sync_claude_plugins.py"
        )
        self.assertEqual(sync_mod.run_check(), [])

        pub_mod = _load_workflow_script(
            "security_review_publish", ".github/workflows/scripts/security_review_publish.py"
        )
        report = pub_mod.normalize_report(
            {
                "vulnerabilities_found": True,
                "fixes_applied": False,
                "summary": "Test report",
                "findings": [
                    {
                        "id": "SEC-001",
                        "severity": "high",
                        "title": "Sample",
                        "category": "CWE-78",
                        "location": "app/agy_client.py:1",
                        "description": "Test",
                        "status": "manual_action_required",
                        "remediation": "Review",
                    }
                ],
                "verification": [],
            }
        )
        self.assertEqual(report["counts"]["high"], 1)
        summary_md = pub_mod.render_step_summary(
            report, action_taken="Dry run", pr_url=None, issue_url=None, dry_run=True
        )
        self.assertIn("SEC-001", summary_md)


if __name__ == "__main__":
    unittest.main()
