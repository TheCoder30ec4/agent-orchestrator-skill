"""Phase 3: the live dashboard and token counting."""

import json
import shutil
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import orch  # noqa: E402
from test_reliability import Rel  # noqa: E402

TEAM = [{"name": "w", "extends": "writer", "owns": ["docs/**"]}]
EVIL = "<script>alert(1)</script>"


def entry(mid, out, ts=None, model="claude-haiku-5-5", inp=1, cache=100):
    return (
        json.dumps(
            {
                "timestamp": ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.999Z"),
                "message": {
                    "id": mid,
                    "model": model,
                    "usage": {
                        "input_tokens": inp,
                        "output_tokens": out,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": cache,
                    },
                },
            }
        )
        + "\n"
    )


class Board(Rel):
    def setUp(self):
        super().setUp()
        self.html = self.proj / ".claude/orchestrator/dashboard.html"

    def start(self, title="Write the guide"):
        tasks = [
            {"id": "T1", "title": title, "agent": "w", "acceptance": ["x"], "size": "S"},
            {"id": "T2", "title": "Wrap up", "agent": "orchestrator", "depends_on": ["T1"], "acceptance": ["x"]},
        ]
        out = self.init_run(team=TEAM, tasks=tasks)
        return out

    def page(self):
        return self.html.read_text()


class DashboardTests(Board):
    def test_written_at_run_start_and_updated_by_commands(self):
        self.assertIn("dashboard.html", self.start())
        self.assertIn("Write the guide", self.page())
        self.assertIn("waiting", self.page())
        self.cli("task", "start", "T1")
        self.assertIn("running", self.page())
        self.assertNotIn('http-equiv="refresh"', self.page())
        self.cli("backlog", "add", "tidy later")
        self.assertIn("tidy later", self.page())
        self.cli("run", "close", "--status", "aborted")
        self.assertIn("ABORTED", self.page())

    def test_text_from_agents_is_escaped(self):
        self.start(EVIL)
        self.cli("backlog", "add", EVIL)
        self.assertNotIn(EVIL, self.page())
        self.assertIn("&lt;script&gt;", self.page())

    def test_live_data_is_a_plain_script_with_the_same_escaped_page(self):
        self.start(EVIL)
        data = (self.proj / ".claude/orchestrator/dashboard-data.js").read_text()
        self.assertTrue(data.startswith("window.ORCH_DASH_PAGE="))
        self.assertEqual(json.loads(data[len("window.ORCH_DASH_PAGE=") : -2]), self.page())
        self.assertNotIn("<script", data)  # the title is escaped inside the data too
        self.assertIn("&lt;script&gt;", data)

    def test_page_updates_in_place_and_falls_back_to_reload(self):
        self.start()
        page = self.page()
        self.assertIn(
            'setAttribute("src", "dashboard-data.js', page
        )  # a script made by the page: no fetch, works on file://
        self.assertIn("location.reload()", page)  # any failure of the live update reloads the page
        self.assertIn("var morph = function", page)
        self.assertIn("a.nodeType === 3", page)  # text is changed in place, the nodes are kept

    def test_can_be_turned_off(self):
        orch.write_json(self.proj / ".claude/orchestrator/config.json", {"dashboard": False})
        self.start()
        self.assertFalse(self.html.exists())

    def test_agent_activity_shows_without_leaking_values(self):
        self.start()
        self.cli("task", "start", "T1")
        self.html.unlink()
        self.hook(
            "pretool",
            {
                "agent_type": "orch-demo-w",
                "tool_name": "Bash",
                "tool_input": {"command": "curl TOKEN=abc123 -H 'Authorization: s3cret' http://x"},
            },
        )
        self.assertIn("ran curl", self.page())
        self.assertNotIn("s3cret", self.page())
        self.assertNotIn("abc123", self.page())

    def test_a_broken_dashboard_never_breaks_a_command(self):
        self.start()
        with mock.patch.object(orch, "render_dashboard", side_effect=KeyError("bad")):
            self.assertEqual(self.cli("task", "start", "T1")[0], 0)
        self.assertIn("dashboard", self.cli("status")[1])

    def test_notes_and_times_stay_meaningful(self):
        self.start()
        self.cli("task", "skip", "T1", "--reason", "not needed")
        self.assertNotIn("waits on", self.page())
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        run = json.loads(p.read_text())
        run["tasks"]["T1"].update(
            status="done", due_ts=None, started="2026-01-01T00:00:00+0000", finished="2026-01-01T02:00:00+0000"
        )
        p.write_text(json.dumps(run))
        self.cli("dashboard")
        self.assertIn(">120m<", self.page())  # no timebox recorded: do not invent one

    def test_command_prints_path(self):
        self.start()
        with mock.patch.object(orch.webbrowser, "open") as opened:
            rc, out, err = self.cli("dashboard", "--open")
        self.assertEqual(rc, 0, err)
        self.assertIn("dashboard.html", out)
        opened.assert_called_once()


class TokenTests(Board):
    def transcripts(self):
        main = Path(self.tmp.name) / "sess.jsonl"
        sub = main.with_suffix("") / "subagents"
        sub.mkdir(parents=True)
        main.write_text(entry("old", 999, ts="2000-01-01T00:00:00Z") + entry("m1", 10) + entry("m1", 30))
        (sub / "agent-abc.jsonl").write_text(entry("s1", 7))
        return main, sub / "agent-abc.jsonl"

    def test_counts_per_agent_once_per_message_and_only_new_lines(self):
        self.start()
        self.cli("task", "start", "T1")
        main, agent = self.transcripts()
        self.hook(
            "subagent",
            {
                "hook_event_name": "SubagentStart",
                "agent_id": "abc",
                "agent_type": "orch-demo-w",
                "transcript_path": str(main),
            },
        )
        ctx = orch.Ctx()
        got = orch.count_tokens(ctx, ctx.load_run(), max_age=0)
        self.assertEqual(got["by_agent"]["manager"]["output"], 30)  # repeated id counted once, old ignored
        self.assertEqual(got["by_agent"]["w"]["output"], 7)
        self.assertEqual(got["by_task"].get("T1", 0), 108)
        with open(agent, "a") as f:
            f.write(entry("s2", 5) + '{"half a line')
        got = orch.count_tokens(ctx, ctx.load_run(), max_age=0)
        self.assertEqual(got["by_agent"]["w"]["output"], 12)
        rc, out, err = self.cli("usage")
        self.assertEqual(rc, 0, err)
        self.assertIn("manager", out)

    def test_fallback_agents_are_credited_to_their_role(self):
        self.start()
        self.cli("task", "start", "T1")
        main, agent = self.transcripts()
        agent.write_text(
            json.dumps({"message": {"content": '<agent-definition name="orch-demo-w">'}}) + "\n" + entry("s1", 7)
        )
        self.hook(
            "subagent",
            {
                "hook_event_name": "SubagentStart",
                "agent_id": "abc",
                "agent_type": "general-purpose",
                "transcript_path": str(main),
            },
        )
        ctx = orch.Ctx()
        got = orch.count_tokens(ctx, ctx.load_run(), max_age=0)
        self.assertEqual(got["by_agent"]["w"]["output"], 7)
        self.assertNotIn("general-purpose", got["by_agent"])

    def stamp_history(self):
        """Give every history event a time two minutes after the last, so the attempts do not depend on the clock.

        `started` and `finished` follow the history, as `task start|done|fail` leave them.
        """
        path = self.proj / ".claude/orchestrator/runs/demo/run.json"
        run = json.loads(path.read_text())
        base = datetime.now(timezone.utc) + timedelta(hours=1)  # after the run's clock start
        i = 0
        for t in run["tasks"].values():
            for h in t["history"]:
                h["ts"] = (base + timedelta(minutes=2 * i)).strftime("%Y-%m-%dT%H:%M:%S+0000")
                i += 1
            starts_ = [h["ts"] for h in t["history"] if h["event"].startswith("start")]
            if starts_:
                t["started"] = starts_[-1]
                if t.get("finished"):
                    t["finished"] = t["history"][-1]["ts"]
        path.write_text(json.dumps(run))
        return [h["ts"] for t in run["tasks"].values() for h in t["history"] if h["event"].startswith("start")]

    def utc(self, stamp, minutes=0):
        when = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z") + timedelta(minutes=minutes)
        return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def test_a_retried_task_counts_the_tokens_of_every_attempt(self):
        self.start()
        self.cli("task", "start", "T1")
        main, agent = self.transcripts()
        self.hook(
            "subagent",
            {
                "hook_event_name": "SubagentStart",
                "agent_id": "abc",
                "agent_type": "orch-demo-w",
                "transcript_path": str(main),
            },
        )
        self.cli("task", "fail", "T1", "--reason", "tests")
        self.cli("task", "retry", "T1")
        self.cli("task", "start", "T1")  # overwrites `started`; the first attempt must still count
        first, second = self.stamp_history()
        agent.write_text(entry("a1", 10, ts=self.utc(first, 1)) + entry("a2", 20, ts=self.utc(second, 1)))
        ctx = orch.Ctx()
        got = orch.count_tokens(ctx, ctx.load_run(), max_age=0)
        self.assertEqual(got["by_task"].get("T1", 0), 111 + 121)  # both attempts: 1 + 10 + 100, then 1 + 20 + 100
        self.assertEqual(got["by_agent"]["w"]["total"], 111 + 121)

    def test_an_agent_that_moves_on_to_a_second_task_is_split_between_them(self):
        self.init_run(
            team=TEAM,
            tasks=[
                {"id": "T1", "title": "First", "agent": "w", "acceptance": ["x"]},
                {"id": "T2", "title": "Second", "agent": "w", "acceptance": ["x"], "depends_on": ["T1"]},
            ],
        )
        self.cli("task", "start", "T1")
        main, agent = self.transcripts()
        self.hook(
            "subagent",
            {
                "hook_event_name": "SubagentStart",
                "agent_id": "abc",
                "agent_type": "orch-demo-w",
                "transcript_path": str(main),
            },
        )
        self.done("T1")
        self.cli("task", "start", "T2")
        first, second = self.stamp_history()
        agent.write_text(entry("a1", 10, ts=self.utc(first, 1)) + entry("a2", 20, ts=self.utc(second, 1)))
        ctx = orch.Ctx()
        got = orch.count_tokens(ctx, ctx.load_run(), max_age=0)
        self.assertEqual(got["by_task"].get("T1", 0), 111)
        self.assertEqual(got["by_task"].get("T2", 0), 121)
        self.assertEqual(got["by_agent"]["w"]["total"], 232)

    def test_no_transcripts_says_unavailable(self):
        self.start()
        self.assertIn("unavailable", self.page())


class SampleTranscriptTests(Board):
    """Runs the counting on recorded-shape samples (tests/fixtures/transcripts), so a format change shows up here."""

    FIXTURES = TESTS / "fixtures" / "transcripts"

    def setUp(self):
        super().setUp()
        self.samples = Path(self.tmp.name) / "transcripts"
        shutil.copytree(self.FIXTURES, self.samples)

    def register(self, main):
        self.start()
        self.cli("task", "start", "T1")
        self.hook(
            "subagent",
            {
                "hook_event_name": "SubagentStart",
                "agent_id": "a1b2c3d4",
                "agent_type": "orch-demo-w",
                "transcript_path": str(main),
            },
        )
        ctx = orch.Ctx()
        run = ctx.load_run()
        run["clock"] = {"start": 0}  # the samples are dated 2026-01-01
        for h in run["tasks"]["T1"]["history"]:  # so the task has to run then too
            h["ts"] = "2026-01-01T10:00:00+0000"
        return ctx, run

    def test_samples_contain_no_personal_paths(self):
        for path in self.FIXTURES.rglob("*.jsonl"):
            text = path.read_text()
            self.assertNotIn("/Users/", text, path)
            self.assertNotIn("/home/", text, path)

    def test_sample_session_counts_match_hand_totals(self):
        ctx, run = self.register(self.samples / "session-sample.jsonl")
        got = orch.count_tokens(ctx, run, max_age=0)
        manager = got["by_agent"]["manager"]
        self.assertEqual(manager["input"], 320)  # 120 + 200, each message counted once
        self.assertEqual(manager["cache_write"], 500)
        self.assertEqual(manager["cache_read"], 8200)
        self.assertEqual(manager["output"], 140)  # last copy of the repeated message: 60 + 80
        self.assertEqual(manager["total"], 9160)
        self.assertEqual(got["by_agent"]["w"]["total"], 1070)  # the subagent sample, credited to its role
        self.assertEqual(got["by_task"]["T1"], 1070)
        self.assertEqual(got["total"]["total"], 10230)

    def test_sample_subagent_is_identified_by_its_agent_definition(self):
        ctx, run = self.register(self.samples / "session-sample.jsonl")
        sub = self.samples / "session-sample" / "subagents" / "agent-a1b2c3d4.jsonl"
        self.assertEqual(orch.named_in(sub, run), "w")
        found = orch.fallback_identity(
            ctx, run["id"], run, {"agent_id": "a1b2c3d4", "transcript_path": str(self.samples / "session-sample.jsonl")}
        )
        self.assertEqual(found, "w")

    def test_unknown_format_is_unavailable_not_wrong(self):
        # the sample renames output_tokens: no number may be shown, not a total built from the other fields
        ctx, run = self.register(self.samples / "unknown-format.jsonl")
        got = orch.count_tokens(ctx, run, max_age=0)
        self.assertFalse(got["available"])
        self.assertEqual(got["total"]["total"], 0)
        rc, out, err = self.cli("usage")
        self.assertEqual(rc, 0, err)
        self.assertIn("unavailable", out)


if __name__ == "__main__":
    unittest.main()
