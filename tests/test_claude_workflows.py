#!/usr/bin/env python3
"""
test_claude_workflows.py - zero-dependency stdlib unittest suite verifying
the v1.3.0 Claude Code Review & interactive @claude workflow contracts.
"""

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

        review_text = pr_review_yml.read_text(encoding="utf-8")
        self.assertIn("name: PR Review", review_text)
        self.assertIn("ROUND_CAP: 3", review_text)
        self.assertIn('VERDICT_MARKER: "<!-- pr-review-verdict -->"', review_text)
        self.assertIn(f'CI_WORKFLOW_NAME: "{ci_workflow_name}"', review_text)
        self.assertIn("actions/checkout@v7", review_text)
        self.assertNotIn("actions/checkout@v4", review_text)
        self.assertIn("[skip pr-review]", review_text)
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

    def test_pr_review_prompt_and_changelog_contract(self) -> None:
        prompt_md = REPO_ROOT / ".github" / "workflows" / "prompts" / "pr-review.md"
        changelog_md = REPO_ROOT / "CHANGELOG.md"

        self.assertTrue(prompt_md.is_file(), ".github/workflows/prompts/pr-review.md must exist")
        self.assertTrue(changelog_md.is_file(), "CHANGELOG.md must exist")

        prompt_text = prompt_md.read_text(encoding="utf-8")
        self.assertIn("pr_review_output.json", prompt_text)
        self.assertIn("APPROVED", prompt_text)
        self.assertIn("CHANGES_REQUESTED", prompt_text)
        self.assertIn("Advisor Mode Guidance", prompt_text)
        self.assertIn("Headless CI Execution Constraints", prompt_text)
        self.assertIn("run_in_background", prompt_text)
        self.assertIn("validate_plugin.py", prompt_text)
        self.assertIn("unittest discover", prompt_text)
        self.assertNotIn("Opus 5.5", prompt_text)

        changelog_text = changelog_md.read_text(encoding="utf-8")
        self.assertIn("## [Unreleased]", changelog_text)


if __name__ == "__main__":
    unittest.main()
