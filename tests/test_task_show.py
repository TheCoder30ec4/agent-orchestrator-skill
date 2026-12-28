"""task show: read-only for every caller; the non-JSON report error carries an example."""

import json
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import test_features as F  # noqa: E402
from test_reliability import Rel  # noqa: E402


class Show(Rel):
    def test_text_and_json(self):
        self.one_task()
        rc, out, err = self.cli("task", "show", "T1")
        self.assertEqual(rc, 0, err)
        for want in ("id: T1", "title: API", "status: pending", "agent: api", "acceptance: x", "attempts: 0"):
            self.assertIn(want, out)
        rc, out, err = self.cli("task", "show", "T1", "--json")
        self.assertEqual(rc, 0, err)
        self.assertEqual((json.loads(out)["id"], json.loads(out)["agent"]), ("T1", "api"))

    def test_unknown_id_and_run_unchanged(self):
        self.one_task()
        before = (self.proj / ".claude/orchestrator/runs/demo/run.json").read_bytes()
        rc, _, err = self.cli("task", "show", "T9")
        self.assertEqual(rc, 1)
        self.assertIn("error:", err)
        self.cli("task", "show", "T1")
        self.assertEqual((self.proj / ".claude/orchestrator/runs/demo/run.json").read_bytes(), before)

    def test_plain_text_report_shows_example(self):
        self.one_task()
        self.assertEqual(self.cli("task", "start", "T1")[0], 0)
        rc, _, err = self.done("T1", "all finished, no json")
        self.assertEqual(rc, 1)
        self.assertIn("expected an ORCH_REPORT block", err)
        self.assertIn("```ORCH_REPORT", err)
        self.assertIn('"task": "T1"', err)


class Hook(F.F):
    def bash(self, cmd, agent):
        p = {"tool_name": "Bash", "tool_input": {"command": cmd}, "agent_type": agent}
        return (self.hook("pretool", p) or {}).get("permissionDecision")

    def test_show_allowed_for_lead_and_agent(self):
        self.ok_init()
        cmd = "python3 orch.py task show T2"
        self.assertEqual(self.bash("python3 orch.py task skip T2", "orch-demo-login-lead"), "deny")
        self.assertNotEqual(self.bash(cmd, "orch-demo-login-lead"), "deny")
        self.assertNotEqual(self.bash(cmd, "orch-demo-api"), "deny")


if __name__ == "__main__":
    unittest.main()
