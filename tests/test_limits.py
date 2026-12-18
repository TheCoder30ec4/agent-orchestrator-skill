"""Phase 2: a run always ends. Deadlines, budget, cutting scope, no follow-up creep."""

import json
import os
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import orch  # noqa: E402
import test_orch as T  # noqa: E402
from test_reliability import Rel, report  # noqa: E402

USAGE = (
    "You are currently using your subscription\n\nCurrent session: 47% used · resets Nov 29 at 8am "
    "(Asia/Calcutta)\nCurrent week (all models): 60% used · resets Dec 4 at 4:30am (Asia/Calcutta)\n"
)
TEAM = [{"name": "w", "extends": "writer", "owns": ["docs/**"]}]


def task(tid, priority="must", deps=(), minutes=20, **kw):
    return {
        "id": tid,
        "title": f"task {tid}",
        "agent": "w",
        "priority": priority,
        "minutes": minutes,
        "depends_on": list(deps),
        "owns": [f"docs/{tid}/**"],
        "acceptance": ["x"],
        **kw,
    }


def wrap(*deps):
    return {
        "id": "END",
        "title": "wrap up",
        "agent": "orchestrator",
        "depends_on": list(deps),
        "minutes": 5,
        "acceptance": ["x"],
    }


class Lim(Rel):
    def run_with(self, tasks, *flags):
        rc, out, err = self.cli(
            "run", "init", "--from-plan", self.plan_file(team=TEAM, tasks=tasks), "--id", "demo", *flags
        )
        self.assertEqual(rc, 0, err)
        return out

    def statuses(self):
        return {k: t["status"] for k, t in self.run_json()["tasks"].items()}

    def expire(self):
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        r = json.loads(p.read_text())
        r["clock"]["deadline"] = time.time() - 1
        p.write_text(json.dumps(r))


class Usage(Lim):
    def test_parse_usage_text(self):
        got = orch.parse_usage(USAGE, datetime(2026, 11, 29, 3, 0).timestamp())
        self.assertEqual(got["five_hour"]["used_percentage"], 47)
        self.assertEqual(datetime.fromtimestamp(got["five_hour"]["resets_at"]), datetime(2026, 11, 29, 8, 0))
        self.assertEqual(got["seven_day"]["used_percentage"], 60)
        late = orch.parse_usage("Current session: 5% used · resets 1:30am", datetime(2026, 11, 29, 23, 0).timestamp())
        self.assertEqual(datetime.fromtimestamp(late["five_hour"]["resets_at"]), datetime(2026, 11, 30, 1, 30))
        self.assertIsNone(orch.parse_usage("something else entirely"))

    def test_usage_is_read_cached_and_becomes_the_deadline(self):
        reset = datetime.fromtimestamp(time.time() + 7200)
        text = f"Current session: 30% used · resets {reset:%b} {reset.day} at {reset.hour % 12 or 12}:{reset:%M}{'pm' if reset.hour >= 12 else 'am'}"
        os.environ.pop("ORCH_NO_USAGE")
        with mock.patch.object(orch, "run_usage", return_value=text) as run:
            self.run_with([task("A")])
        os.environ["ORCH_NO_USAGE"] = "1"
        self.assertEqual(run.call_count, 1)
        clock = self.run_json()["clock"]
        self.assertAlmostEqual(clock["deadline"], reset.timestamp(), delta=61)
        self.assertEqual(clock["left"], 70)

    def test_unreadable_usage_falls_back_to_hours(self):
        os.environ.pop("ORCH_NO_USAGE")
        with mock.patch.object(orch, "run_usage", return_value="???"):
            self.run_with([task("A")])
        os.environ["ORCH_NO_USAGE"] = "1"
        clock = self.run_json()["clock"]
        self.assertAlmostEqual(clock["deadline"], time.time() + 5 * 3600, delta=30)
        self.assertIsNone(clock["left"])

    def test_a_failing_read_is_not_retried_on_every_command(self):
        os.environ.pop("ORCH_NO_USAGE")
        with mock.patch.object(orch, "run_usage", return_value=None) as run:
            orch.refresh_usage(orch.Ctx())
            orch.refresh_usage(orch.Ctx())
        os.environ["ORCH_NO_USAGE"] = "1"
        self.assertEqual(run.call_count, 1)


class CutAndFinish(Lim):
    def test_could_goes_before_should_and_dependencies_inherit(self):
        tasks = [task("A", "could"), task("B", "must", ["A"]), task("C", "should"), task("D", "could")]
        self.run_with(tasks + [wrap("B", "C", "D")], "--hours", "1")  # 40 for A->B + 5, room for no extra chain
        self.assertEqual(orch.effective_priority(self.run_json()["tasks"])["A"], 2)
        self.cli("task", "start", "A")
        self.assertEqual(self.statuses()["B"], "pending")  # the chain a must needs is kept

    def test_what_does_not_fit_is_cut_and_wrap_up_still_runs(self):
        tasks = [task("A", minutes=20), task("B", "could", ["A"], minutes=60), wrap("A", "B")]
        self.run_with(tasks, "--hours", "0.75")
        rc, out, err = self.cli("task", "start", "A")
        self.assertEqual(rc, 0, err)
        self.assertIn("due by", out)
        self.assertIn("cut", out)
        self.assertEqual(self.statuses()["B"], "skipped")
        self.assertEqual(self.done("A", report(files_changed=[]))[0], 0)  # what did fit can finish
        self.assertIn("task B", " ".join(self.run_json()["backlog"]))

    def test_after_the_deadline_only_wrap_up_starts_and_extend_restores(self):
        self.run_with([task("A"), task("B", deps=["A"]), wrap("A", "B")], "--hours", "2")
        self.expire()
        rc, _, err = self.cli("task", "start", "A")
        self.assertEqual(rc, 1)
        self.assertIn("deadline", err)
        self.assertEqual(self.statuses(), {"A": "skipped", "B": "skipped", "END": "pending"})
        self.assertEqual(self.cli("task", "start", "END")[0], 0)
        rc, out, err = self.cli("run", "extend", "--hours", "2")
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.statuses()["A"], "pending")
        self.assertEqual(self.run_json()["backlog"], [])

    def test_budget_cuts_too(self):
        tasks = [task("A", size="S"), task("B", "could", size="L", model="opus"), wrap("A", "B")]
        self.run_with(tasks, "--hours", "5", "--left", "30")
        rc, out, err = self.cli("task", "start", "A")
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.statuses()["B"], "skipped")

    def test_hours_zero_turns_limits_off(self):
        self.run_with([task("A", minutes=900)], "--hours", "0")
        self.assertEqual(self.cli("task", "start", "A")[0], 0)

    def test_plan_check_shows_the_schedule(self):
        tasks = [task("A"), task("B", "could", ["A"], minutes=90), wrap("A", "B")]
        rc, out, err = self.cli("plan", "--check", self.plan_file(team=TEAM, tasks=tasks), "--hours", "1")
        self.assertEqual(rc, 0, err + out)
        self.assertRegex(out, r"A\s+must\s+\S+\s+\S+\s+20 min\s+\d\d:\d\d")
        self.assertRegex(out, r"B\s+could.*will not fit")
        self.assertIn("Deadline", out)


class HardStop(Lim):
    def test_agent_past_its_timebox_cannot_edit_or_run_commands(self):
        self.run_with([task("A")], "--hours", "2")
        self.cli("task", "start", "A")
        base = {
            "agent_type": "orch-demo-w",
            "tool_name": "Write",
            "tool_input": {"file_path": str(self.proj / "docs/A/x.md")},
        }
        self.assertIsNone(self.hook("pretool", base))
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        r = json.loads(p.read_text())
        r["tasks"]["A"]["stop_ts"] = time.time() - 1
        p.write_text(json.dumps(r))
        self.assertEqual(self.hook("pretool", base)["permissionDecision"], "deny")
        bash = {"agent_type": "orch-demo-w", "tool_name": "Bash", "tool_input": {"command": "ls"}}
        self.assertIn("time is up", self.hook("pretool", bash)["permissionDecisionReason"])
        self.assertIsNone(self.hook("pretool", {k: v for k, v in base.items() if k != "agent_type"}))


class NoCreep(Lim):
    def add(self, tid, *extra):
        return self.cli("task", "add", tid, "--title", f"extra {tid}", "--agent", "w", *extra)

    def test_additions_need_a_blocker_and_are_capped(self):
        self.run_with([task("A")])
        rc, _, err = self.add("X0")
        self.assertEqual(rc, 1)
        self.assertIn("--blocker", err)
        for i in range(1, 4):
            self.assertEqual(self.add(f"X{i}", "--blocker", "acceptance fails")[0], 0)
        rc, _, err = self.add("X4", "--blocker", "one more")
        self.assertEqual(rc, 1)
        self.assertIn("backlog add", err)
        self.assertEqual(self.cli("backlog", "add", "tidy names")[0], 0)
        self.assertIn("tidy names", self.cli("backlog", "list")[1])
        self.assertIn("Added 3/3", self.cli("status")[1])

    def test_only_the_user_extends_or_forces(self):
        self.run_with([task("A")])
        for cmd in (
            "run extend --hours 5",
            "task add X --title t --agent w --force",
            "run init --from-plan p.md --hours 0",
        ):
            p = {"tool_name": "Bash", "tool_input": {"command": f"python3 /x/orch.py {cmd}"}}
            self.assertEqual(self.hook("pretool", p)["permissionDecision"], "ask", cmd)

    def test_small_requests_are_not_nudged(self):
        small = "please do a quick fix to rename the build helper in the api service module today"
        self.assertIsNone(self.hook("prompt", {"prompt": small}))
        big = "build a full application with a database, an api service and a frontend pipeline for it"
        self.assertIsNotNone(self.hook("prompt", {"prompt": big}))


class ReviewLimit(T.PrBase):
    def test_changes_past_the_round_limit_are_refused(self):
        self.open_pr()
        self.assertEqual(self.review("changes")[0], 0)
        self.assertEqual(self.review("changes")[0], 3)  # escalated at the limit of 2
        rc, _, err = self.review("changes")
        self.assertEqual(rc, 1)
        self.assertIn("round limit", err)
        self.assertEqual(self.review("approve", body=None)[0], 0)


if __name__ == "__main__":
    unittest.main()
