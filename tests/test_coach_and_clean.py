#!/usr/bin/env python3
"""
test_coach_and_clean.py - zero-dependency unittest suite covering
`skills/x-clean/scripts/cleaner.py` and `skills/x-coach/scripts/sprint.py`.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLEANER_SCRIPT = ROOT / "skills" / "x-clean" / "scripts" / "cleaner.py"
SPRINT_SCRIPT = ROOT / "skills" / "x-coach" / "scripts" / "sprint.py"

sys.path.insert(0, str(CLEANER_SCRIPT.parent))
sys.path.insert(0, str(SPRINT_SCRIPT.parent))
import cleaner  # noqa: E402
import sprint  # noqa: E402


def run_cli(script: Path, state_dir: Path, *args: str, stdin_text: str | None = None):
    return subprocess.run(
        [sys.executable, str(script), "--state-dir", str(state_dir), "--json", *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
    )


class TestCleanerTool(unittest.TestCase):
    def test_archive_and_paste_import_dedup_heuristic_and_vip_promotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            # Apply quant preset so voice.md exists
            sprint.init_coach(state_dir, preset_id="quant-ai-cs-math")

            archive_js = """window.YTD.following.part0 = [
              {"following": {"accountId": "111", "userLink": "https://twitter.com/intent/user?user_id=111"}},
              {"following": {"accountId": "222", "userLink": "https://twitter.com/intent/user?user_id=222"}}
            ];"""
            r_arch = run_cli(CLEANER_SCRIPT, state_dir, "import-archive", "-", stdin_text=archive_js)
            self.assertEqual(r_arch.returncode, 0, r_arch.stderr)
            self.assertEqual(json.loads(r_arch.stdout)["inserted"], 2)

            # Re-import same archive -> updated, not duplicated
            r_arch2 = run_cli(CLEANER_SCRIPT, state_dir, "import-archive", "-", stdin_text=archive_js)
            self.assertEqual(json.loads(r_arch2.stdout)["inserted"], 0)
            self.assertEqual(json.loads(r_arch2.stdout)["updated"], 2)

            paste_text = """
Jane Quant
@janequant
Follows you
Following
Quantitative researcher in market microstructure, stochastic calculus, and ML for trading.

Promo Bot
@freeairdrops
Following
100x gem giveaway airdrop free signals telegram dm for promo guaranteed profit
"""
            r_paste = run_cli(CLEANER_SCRIPT, state_dir, "import-paste", "-", stdin_text=paste_text)
            self.assertEqual(r_paste.returncode, 0, r_paste.stderr)
            p_data = json.loads(r_paste.stdout)
            self.assertEqual(p_data["parsed"], 2)
            self.assertEqual(p_data["inserted"], 2)

            # Offline heuristic scoring with preset keywords
            preset = sprint.load_preset("quant-ai-cs-math")
            h_res = cleaner.heuristic_score(
                state_dir,
                keep_keywords=preset["keep_keywords"],
                vip_keywords=preset["vip_keywords"],
                noise_keywords=preset["noise_keywords"],
            )
            self.assertEqual(h_res["scored"], 2)

            jane = cleaner.list_accounts(state_dir, search="janequant")["accounts"][0]
            promo = cleaner.list_accounts(state_dir, search="freeairdrops")["accounts"][0]
            self.assertEqual(jane["bucket"], "VIP_ENGAGE")
            self.assertEqual(promo["bucket"], "UNFOLLOW")

            # Protected account must never be overwritten by AI classifications
            cleaner.mark_account(state_dir, row_id=promo["id"], protected=True)
            a_res = cleaner.apply_classifications(
                state_dir,
                [{"id": promo["id"], "bucket": "UNFOLLOW", "score": 1, "rationale": "noise"}],
            )
            self.assertEqual(a_res["skipped_protected"], 1)
            promo_after = cleaner.list_accounts(state_dir, search="freeairdrops")["accounts"][0]
            self.assertTrue(promo_after["protected"])
            self.assertEqual(promo_after["bucket"], "KEEP")

            # Unprotect and verify daily cap enforcement
            cleaner.mark_account(state_dir, row_id=promo["id"], protected=False, bucket="UNFOLLOW")
            batch = cleaner.get_daily_batch(state_dir, cap=1)
            self.assertEqual(len(batch["batch"]), 1)
            cleaner.mark_account(state_dir, row_id=promo["id"], status="unfollowed")
            batch_after = cleaner.get_daily_batch(state_dir, cap=1)
            self.assertEqual(batch_after["remaining_today"], 0)
            self.assertEqual(batch_after["batch"], [])

            # Promote VIPs into plan.md idempotently
            v1 = cleaner.promote_vips(state_dir)
            v2 = cleaner.promote_vips(state_dir)
            self.assertEqual(v1["promoted"], 1)
            self.assertEqual(v2["promoted"], 1)
            plan_md = (state_dir / "plan.md").read_text(encoding="utf-8")
            self.assertEqual(plan_md.count(cleaner.VIP_START_MARKER), 1)
            self.assertIn("@janequant", plan_md)
            self.assertTrue((state_dir / "cleaner.md").is_file())


class TestSprintTool(unittest.TestCase):
    def test_init_scurve_tasks_streak_gates_and_advance(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            r_init = run_cli(
                SPRINT_SCRIPT,
                state_dir,
                "init",
                "--start-date",
                "2027-01-04",
                "--start-followers",
                "120",
                "--target-followers",
                "10000",
                "--preset",
                "quant-ai-cs-math",
            )
            self.assertEqual(r_init.returncode, 0, r_init.stderr)
            self.assertTrue((state_dir / "voice.md").is_file())
            self.assertTrue((state_dir / "sprint.md").is_file())

            road = sprint.list_roadmap_data(state_dir)
            self.assertEqual(len(road["sprints"]), 26)
            self.assertEqual(road["sprints"][-1]["target_followers"], 10000)
            self.assertGreaterEqual(road["sprints"][9]["target_followers"], 950)
            self.assertGreaterEqual(road["sprints"][17]["target_followers"], 4900)

            # Daily tasks & streak
            today = date.today().isoformat()
            yesterday = (date.today() - timedelta(days=1)).isoformat()
            sprint.get_today_tasks(state_dir, yesterday)
            sprint.toggle_daily_task(state_dir, "daily_post", done=True, date_str=yesterday)
            sprint.get_today_tasks(state_dir, today)
            sprint.toggle_daily_task(state_dir, "daily_post", done=True, date_str=today)
            self.assertEqual(sprint.compute_streak(state_dir, today), 2)

            # Follower snapshot & pace
            sprint.log_followers(state_dir, 260, following=300, notes="Week 1 check")
            pace = sprint.compute_pace(state_dir, as_of_date="2027-01-10")
            self.assertEqual(pace["current_followers"], 260)
            self.assertEqual(pace["status"], "AHEAD")

            # Phase 0 -> Phase 1 blocked until gates done
            adv_blocked = sprint.advance_sprint(state_dir, force=False)
            self.assertFalse(adv_blocked["advanced"])
            self.assertTrue(adv_blocked["incomplete_gates"])

            for g in sprint.list_roadmap_data(state_dir)["gates"]:
                if g["phase"] == 0:
                    sprint.toggle_gate(state_dir, g["gate_key"], done=True)
            adv_ok = sprint.advance_sprint(state_dir, force=False)
            self.assertTrue(adv_ok["advanced"])
            self.assertEqual(adv_ok["active_sprint"], 2)

            sprint_md = (state_dir / "sprint.md").read_text(encoding="utf-8")
            self.assertIn("Sprint 2:", sprint_md)

    def test_task_and_gate_guides_hydration(self):
        roadmap = sprint.load_roadmap()
        valid_tabs = {"today", "sprint", "studio", "cleaner", "settings"}

        def assert_valid_guide(guide, ctx):
            self.assertIsInstance(guide, dict, ctx)
            self.assertIsInstance(guide.get("goal"), str, ctx)
            self.assertTrue(guide["goal"].strip(), ctx)
            steps = guide.get("steps")
            self.assertIsInstance(steps, list, ctx)
            self.assertTrue(2 <= len(steps) <= 4, f"{ctx}: expected 2-4 steps, got {len(steps)}")
            for s in steps:
                self.assertIsInstance(s, str, ctx)
                self.assertTrue(s.strip(), ctx)
            self.assertIsInstance(guide.get("ready_when"), str, ctx)
            self.assertTrue(guide["ready_when"].strip(), ctx)
            self.assertIsInstance(guide.get("coach_prompt"), str, ctx)
            self.assertTrue(guide["coach_prompt"].strip(), ctx)
            action = guide.get("action")
            if action is not None:
                self.assertIsInstance(action, dict, ctx)
                self.assertTrue(str(action.get("label", "")).strip(), ctx)
                self.assertIn(action.get("tab"), valid_tabs, ctx)

        # Every gate (15), daily task (12), and weekly overlay task (2) has a valid guide
        gate_count = 0
        task_count = 0
        for ph in roadmap["phases"]:
            for g in ph["gates"]:
                assert_valid_guide(g.get("guide"), f"phase {ph['phase']} gate {g['key']}")
                gate_count += 1
            for t in ph["daily_tasks"]:
                assert_valid_guide(t.get("guide"), f"phase {ph['phase']} task {t['key']}")
                task_count += 1
        for wd, t in roadmap["weekly_overlay_tasks"].items():
            assert_valid_guide(t.get("guide"), f"weekly overlay {wd} task {t['key']}")
        self.assertEqual(gate_count, 15)
        self.assertEqual(task_count, 12)
        self.assertEqual(len(roadmap["weekly_overlay_tasks"]), 2)

        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            sprint.init_coach(state_dir, start_date="2027-01-04", start_followers=100, target_followers=10000)

            # Phase 0 status, today tasks, toggle_daily_task, roadmap, and toggle_gate include guides
            st0 = sprint.get_status(state_dir)
            for t in st0["today_tasks"]:
                assert_valid_guide(t.get("guide"), f"p0 status task {t['task_key']}")
            for g in st0["phase_gates"]:
                assert_valid_guide(g.get("guide"), f"p0 status gate {g['gate_key']}")

            p0_reply = next(t for t in st0["today_tasks"] if t["task_key"] == "reply_block")["guide"]
            p0_post = next(t for t in st0["today_tasks"] if t["task_key"] == "daily_post")["guide"]

            toggled_tasks = sprint.toggle_daily_task(state_dir, "daily_post", done=True)
            for t in toggled_tasks:
                assert_valid_guide(t.get("guide"), f"toggled task {t['task_key']}")

            road = sprint.list_roadmap_data(state_dir)
            self.assertEqual(len(road["gates"]), 15)
            for g in road["gates"]:
                assert_valid_guide(g.get("guide"), f"roadmap gate {g['gate_key']}")

            toggled_gate = sprint.toggle_gate(state_dir, "p0_voice_locked", done=True)
            assert_valid_guide(toggled_gate.get("guide"), "toggled gate p0_voice_locked")

            # Seed an active UNFOLLOW follow and advance into Phase 1 to verify dynamic cleanup_batch
            # plus phase-distinct guides for duplicate keys (reply_block, daily_post)
            conn = cleaner.connect_db(state_dir)
            try:
                cleaner.upsert_accounts(
                    conn,
                    cleaner.parse_following_paste("Noisy Bot\n@noisybot99\nCrypto giveaway spam\n"),
                )
                conn.execute("UPDATE follows SET bucket='UNFOLLOW', status='active', protected=0 WHERE handle='noisybot99'")
                conn.commit()
            finally:
                conn.close()

            adv = sprint.advance_sprint(state_dir, force=True)
            self.assertTrue(adv["advanced"])
            tomorrow = (date.today() + timedelta(days=1)).isoformat()
            p1_tasks = sprint.get_today_tasks(state_dir, date_str=tomorrow)
            p1_by_key = {t["task_key"]: t for t in p1_tasks}
            self.assertIn("cleanup_batch", p1_by_key)
            assert_valid_guide(p1_by_key["cleanup_batch"].get("guide"), "dynamic p1 cleanup_batch")
            self.assertNotEqual(p1_by_key["reply_block"]["guide"]["goal"], p0_reply["goal"])
            self.assertNotEqual(p1_by_key["daily_post"]["guide"]["goal"], p0_post["goal"])

            # Mutating returned guide does not mutate subsequent calls
            p1_by_key["reply_block"]["guide"]["steps"].append("mutated")
            p1_tasks_again = sprint.get_today_tasks(state_dir, date_str=tomorrow)
            p1_reply_again = next(t for t in p1_tasks_again if t["task_key"] == "reply_block")
            self.assertNotIn("mutated", p1_reply_again["guide"]["steps"])

            # sprint.md remains concise (does not dump guide playbooks)
            sprint_md = (state_dir / "sprint.md").read_text(encoding="utf-8")
            self.assertNotIn("Ready to check when:", sprint_md)


if __name__ == "__main__":
    unittest.main()
