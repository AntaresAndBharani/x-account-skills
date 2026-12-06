#!/usr/bin/env python3
"""
test_tools.py - zero-dependency unittest suite covering all nine Python tools,
cross-skill sibling imports, and Antigravity plugin validation.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"

# Allow importing validate_plugin directly
sys.path.insert(0, str(ROOT / "tests"))
import validate_plugin  # noqa: E402


def run_script(rel_path: str, *args: str, stdin_text: str | None = None):
    script = SKILLS / rel_path
    return subprocess.run(
        [sys.executable, str(script), *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
    )


class TestPluginValidation(unittest.TestCase):
    def test_plugin_manifest_and_skills_valid(self):
        errors = validate_plugin.run_validation()
        self.assertEqual(errors, [], msg="\n".join(errors))


class TestCountTool(unittest.TestCase):
    def test_weighted_url_emoji_and_cjk(self):
        # URL counts as 23 regardless of length; ZWJ emoji counts as 2; ellipsis counts as 2
        text = "Hi 👨‍💻 https://example.com/a/very/long/path/that/exceeds/twenty/three/chars …"
        res = run_script("x-post/scripts/count.py", "-", "--json", stdin_text=text)
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        # "Hi " (3) + emoji (2) + " " (1) + url (23) + " " (1) + "…" (2) = 32
        self.assertEqual(data["weighted"], 32)
        self.assertTrue(data["fits"])
        self.assertEqual(data["emoji"], 1)
        self.assertEqual(len(data["urls"]), 1)

    def test_over_limit_fails_standard_passes_premium_with_late_mention(self):
        body = ("a" * 290) + " @lateuser"
        res_std = run_script("x-post/scripts/count.py", "-", "--json", stdin_text=body)
        self.assertEqual(res_std.returncode, 1)
        std_data = json.loads(res_std.stdout)
        self.assertFalse(std_data["fits"])

        res_prem = run_script("x-post/scripts/count.py", "-", "--premium", "--json", stdin_text=body)
        self.assertEqual(res_prem.returncode, 0)
        prem_data = json.loads(res_prem.stdout)
        self.assertTrue(prem_data["fits"])
        self.assertIsNotNone(prem_data["fold"])
        mention_checks = [c for c in prem_data["checks"] if c["check"] == "MENTIONS"]
        self.assertEqual(mention_checks[0]["status"], "WARN")


class TestHookscoreTool(unittest.TestCase):
    def test_single_strong_hook_and_formula_classification(self):
        hook = "Nobody tells you your first 1,000 followers come from replies."
        res = run_script("x-post/scripts/hookscore.py", "--hook", hook, "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["formula_id"], 6)
        self.assertEqual(data["formula"], "Nobody Tells You")
        self.assertEqual(data["verdict"], "STRONG")
        self.assertGreaterEqual(data["score"], 70.0)

    def test_dealbreakers_flagged_in_batch(self):
        batch = "\n".join([
            "A thread 🧵",
            "Hey guys, check out https://example.com #marketing",
            "I lost $18,000 on one missing contract clause.",
        ])
        res = run_script("x-post/scripts/hookscore.py", "-", "--json", stdin_text=batch)
        self.assertEqual(res.returncode, 0, res.stderr)
        items = json.loads(res.stdout)
        self.assertEqual(len(items), 3)
        self.assertTrue(items[0]["flags"])
        self.assertGreaterEqual(len(items[1]["flags"]), 3)
        self.assertEqual(items[2]["flags"], [])


class TestThreadTool(unittest.TestCase):
    def test_thread_split_numbering_and_sibling_url_weight(self):
        # Verify cross-skill import of x-post/scripts/count.py weights long URLs at 23
        long_url = "https://example.com/" + ("x" * 120)
        draft = "\n---\n".join([
            "I audited 40 landing pages this month. Three patterns drove 80% of conversions:",
            "First, cut the hero paragraph to one concrete outcome.",
            "Second, show a real screenshot before asking for an email.",
            f"Third, put the proof next to the button. Full checklist here: {long_url}",
        ])
        res = run_script("x-thread/scripts/thread.py", "-", "--number", "--json", stdin_text=draft)
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(len(data["posts"]), 4)
        self.assertTrue(data["posts"][0]["text"].endswith("1/4"))
        # If count.py was imported properly, post 4's weighted length is well under 120 (not > 180)
        self.assertLess(data["posts"][3]["weighted"], 120)
        statuses = {c["check"]: c["status"] for c in data["checks"]}
        self.assertEqual(statuses["FITS"], "PASS")
        self.assertEqual(statuses["LINKS"], "PASS")


class TestHumanizeAndDetectTools(unittest.TestCase):
    def test_humanize_strips_slop_and_invisible_preserves_emoji_zwj_and_urls(self):
        sloppy = (
            "Let\u200b\u2019s delve into a game-changer \u2014 👨‍💻 https://example.com/delve-robust "
            "🏴\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"
        )
        res = run_script("x-human/scripts/humanize.py", "-", "--json", stdin_text=sloppy)
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        clean = data["text"]
        self.assertNotIn("\u200b", clean)
        self.assertNotIn("—", clean)
        self.assertIn("👨‍💻", clean)
        self.assertIn("https://example.com/delve-robust", clean)
        self.assertIn("🏴\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f", clean)

    def test_detect_short_post_and_before_after_comparison(self):
        short = "We cut onboarding time from 4 days to 19 minutes."
        res_short = run_script("x-human/scripts/detect.py", "-", "--json", stdin_text=short)
        self.assertEqual(res_short.returncode, 0, res_short.stderr)
        short_data = json.loads(res_short.stdout)
        self.assertIsNone(short_data["checks"]["BURSTINESS"]["score"])
        self.assertIsNone(short_data["checks"]["SPECIFICITY"]["score"])
        self.assertEqual(short_data["verdict"], "PASS")

        before = (
            "In today's fast-paced world, we must leverage robust, seamless frameworks — "
            "not just to delve into synergy, but to unlock transformative value. "
            "Let that sink in. Read that again. RT if you agree!"
        )
        after = (
            "We killed our 30-minute onboarding call in March.\n\n"
            "It worked fast. "
            "Every new customer now gets a 4-minute Loom walkthrough and a single Notion checklist that takes them from zero to their first live sync before lunch, and I got 6 hours a week back.\n\n"
            "Completion jumped from 61% to 88% across 42 accounts. "
            "Turns out they didn't want a kickoff call at all."
        )
        with tempfile.TemporaryDirectory() as tmp:
            p_before = Path(tmp) / "before.txt"
            p_after = Path(tmp) / "after.txt"
            p_before.write_text(before, encoding="utf-8")
            p_after.write_text(after, encoding="utf-8")
            res_cmp = run_script("x-human/scripts/detect.py", str(p_before), str(p_after), "--json")
            self.assertEqual(res_cmp.returncode, 0, res_cmp.stderr)
            cmp_data = json.loads(res_cmp.stdout)
            self.assertEqual(len(cmp_data), 2)
            self.assertEqual(cmp_data[0]["verdict"], "FLAGGED")
            self.assertGreater(cmp_data[1]["human_score"], cmp_data[0]["human_score"] + 40)
            self.assertEqual(cmp_data[1]["verdict"], "PASS")


class TestViralTools(unittest.TestCase):
    def test_pull_url_parsing_and_embed_html_parsing_offline(self):
        sys.path.insert(0, str(SKILLS / "x-viral" / "scripts"))
        import pull  # noqa: E402

        urls = pull.parse_urls([
            "https://twitter.com/alice/status/12345",
            "https://mobile.x.com/alice/statuses/12345",  # duplicate id
            "https://x.com/bob_dev/status/67890?s=20",
        ])
        self.assertEqual(urls, [
            "https://x.com/alice/status/12345",
            "https://x.com/bob_dev/status/67890",
        ])

        sample_embed = {
            "url": "https://x.com/alice/status/12345",
            "author_name": "Alice",
            "html": (
                '<blockquote class="twitter-tweet"><p>Nobody tells you this.<br>'
                'Line two with <a href="https://t.co/abc">pic.twitter.com/xyz</a></p>'
                '<a href="https://twitter.com/alice/status/12345">Sep 12, 2026</a></blockquote>'
            ),
        }
        parsed = pull.parse_embed(sample_embed, sample_embed["url"])
        self.assertEqual(parsed["account"], "@alice")
        self.assertEqual(parsed["format"], "media")
        self.assertEqual(parsed["date"], "Sep 12, 2026")
        self.assertEqual(parsed["hook"], "Nobody tells you this.")
        self.assertEqual(parsed["lines"], 2)

    def test_swipe_outlier_ranking_and_markdown_export(self):
        header = "url\taccount\tname\tdate\tformat\tlines\twords\tviews\tlikes\treplies\treposts\thook\ttext"
        rows = [
            header,
            "https://x.com/a/status/1\t@a\tA\tSep 1\ttext\t1\t10\t1000\t20\t2\t1\tNormal update about lunch\tNormal update about lunch",
            "https://x.com/a/status/2\t@a\tA\tSep 2\ttext\t1\t10\t1100\t22\t3\t1\tShipping a tiny bugfix today\tShipping a tiny bugfix today",
            "https://x.com/a/status/3\t@a\tA\tSep 3\ttext\t1\t10\t900\t18\t1\t0\tReading docs this morning\tReading docs this morning",
            "https://x.com/a/status/4\t@a\tA\tSep 4\ttext\t1\t10\t1050\t21\t2\t1\tCoffee before standup\tCoffee before standup",
            "https://x.com/a/status/5\t@a\tA\tSep 5\ttext\t1\t11\t6500\t180\t45\t30\tNobody tells you your first 100 users come from cold replies.\tNobody tells you your first 100 users come from cold replies.",
            "https://x.com/b/status/1\t@b\tB\tSep 1\ttext\t1\t5\t50000\t500\t10\t5\tSkipped single post\tSkipped single post",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv = Path(tmp) / "swipe.tsv"
            out_md = Path(tmp) / "swipe.md"
            tsv.write_text("\n".join(rows) + "\n", encoding="utf-8")
            res = run_script("x-viral/scripts/swipe.py", str(tsv), "--out", str(out_md), "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["n"], 5)
            self.assertEqual(len(data["skipped"]), 1)
            self.assertEqual(data["posts"][0]["formula"], "Nobody Tells You")
            self.assertGreater(data["posts"][0]["outlier"], 5.0)
            md_content = out_md.read_text(encoding="utf-8")
            self.assertIn("# Swipe file", md_content)
            self.assertIn("shape to reuse:", md_content)


class TestAuditTool(unittest.TestCase):
    def test_audit_csv_parses_separates_replies_and_finds_format_gap(self):
        csv_lines = [
            "Date,Post text,Post link,Impressions,Likes,Engagements,Replies,Reposts,Bookmarks,Shares,New follows",
            '2026-09-01,"@someone totally agree with this",https://x.com/me/status/0,400,5,10,1,0,0,0,0',
            '2026-09-02,"I lost $4,000 on one missing clause.",https://x.com/me/status/1,1000,60,90,15,10,5,5,4',
            '2026-09-03,"I wasted two years building in stealth.",https://x.com/me/status/2,1200,70,105,18,12,6,4,5',
            '2026-09-04,"Nobody tells you churn hides in annual plans.",https://x.com/me/status/3,1100,65,98,14,11,8,3,3',
            '2026-09-05,"Read our latest blog https://t.co/abc1",https://x.com/me/status/4,1000,6,10,1,1,1,0,0',
            '2026-09-06,"New newsletter issue https://t.co/abc2",https://x.com/me/status/5,1100,7,11,1,1,0,0,0',
            '2026-09-07,"Check out this guide https://t.co/abc3",https://x.com/me/status/6,950,5,9,1,0,1,0,0',
        ]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "analytics.csv"
            csv_path.write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
            res = run_script("x-audit/scripts/audit.py", str(csv_path), "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["posts"], 6)
            self.assertEqual(data["replies_set_aside"], 1)
            self.assertEqual(data["ranked"][0]["formula"], "Cost Confession")
            fmt_findings = [f for f in data["findings"] if f["dimension"] == "format"]
            self.assertTrue(fmt_findings)
            self.assertEqual(fmt_findings[0]["group"], "text only")
            self.assertGreater(fmt_findings[0]["ratio"], 5.0)


class TestWeightsTool(unittest.TestCase):
    def test_weights_offline_json_and_text(self):
        res_json = run_script("x-plan/scripts/weights.py", "--offline", "--json")
        self.assertEqual(res_json.returncode, 0, res_json.stderr)
        data = json.loads(res_json.stdout)
        self.assertEqual(data["source"], "offline snapshot")
        self.assertGreater(data["weights"]["Reply"], data["weights"]["Favorite"])
        self.assertLess(data["weights"]["MuteAuthor"], 0)

        res_txt = run_script("x-plan/scripts/weights.py", "--offline")
        self.assertEqual(res_txt.returncode, 0, res_txt.stderr)
        self.assertIn("REWARDED", res_txt.stdout)
        self.assertIn("PUNISHED", res_txt.stdout)


if __name__ == "__main__":
    unittest.main()
