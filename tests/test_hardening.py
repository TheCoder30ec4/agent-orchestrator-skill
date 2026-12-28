"""Regression tests for the bugs fixed after 2.9.0: each one failed before its fix."""

import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import orch  # noqa: E402
import test_features as F  # noqa: E402
import test_orch as T  # noqa: E402
import test_reliability as R  # noqa: E402

ORCH = "python3 orch.py "


class H(R.Rel):
    def two(self):
        team = [{"name": "api", "extends": "backend", "owns": ["backend/**"]}]
        t = {"agent": "api", "acceptance": ["x"], "verify": [R.PASS]}
        tasks = [dict(t, id="T1", title="One"), dict(t, id="T2", title="Two", depends_on=["T1"])]
        self.init_run(team=team, tasks=tasks)

    def write_hook(self, path, **kw):
        base = {"tool_name": "Write", "agent_type": "orch-demo-api", "tool_input": {"file_path": str(path)}}
        return (self.hook("pretool", dict(base, **kw)) or {}).get("permissionDecision")

    def bash(self, cmd, agent=None):
        p = {"tool_name": "Bash", "tool_input": {"command": cmd}, **({"agent_type": agent} if agent else {})}
        return (self.hook("pretool", p) or {}).get("permissionDecision")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.proj), *args], check=True, capture_output=True)

    def repo(self):
        self.git("init", "-q")
        self.git("config", "user.email", "a@example.com")
        self.git("config", "user.name", "a")
        self.git("commit", "-q", "--allow-empty", "-m", "x")


class Guards(H):
    def test_overrides_cannot_be_hidden(self):
        self.two()
        for cmd in (
            "task start T1 --force",
            "task start T1 \\\n  --force",
            'task start T1 --"force"',
            'task add T9 --title "a; b" --agent api --verify "x"',
            "task done T1 --note 'a & b' --accept-unverified why",
            'run init --from-plan p --hours "0"',
            "run init --from-plan p --hours=0.0",
            "--project . run extend",
        ):
            self.assertEqual(self.bash(ORCH + cmd), "ask", cmd)
            self.assertEqual(self.bash(ORCH + cmd, "orch-demo-api"), "deny", cmd)
        self.assertEqual(self.bash(f"bash -c '{ORCH}task start T1 --force'"), "ask")
        for cmd in ("task start T1", "run init --from-plan p --hours 0.5", "task add T9 --title a --blocker b"):
            self.assertIsNone(self.bash(ORCH + cmd), cmd)

    def test_abbreviated_options_are_refused(self):
        self.two()
        for args in (("task", "start", "T1", "--forc"), ("task", "done", "T1", "--accept-unv", "x")):
            with self.assertRaises(SystemExit):
                self.cli(*args)
        self.assertEqual(self.run_json()["tasks"]["T1"]["status"], "pending")

    def test_merge_and_push_in_other_forms(self):
        env = {"cwd": ".", "agent": None, "base": "main", "cur": lambda d: "x"}
        for cmd in (
            "gh pr -R o/r merge 1",
            "gh api -X PUT repos/o/r/pulls/1/merge",
            "gh api graphql -f query='mutation{mergePullRequest(input:{})}'",
            "timeout 60 git push --force",
            "if true; then git push --force; fi",
            "for i in 1; do gh pr merge $i; done",
        ):
            self.assertIn("deny", [h[1] for h in orch.guard_hits(cmd, env)], cmd)
        for cmd in ("gh pr -R o/r view 1", "gh api repos/o/r/pulls/1/merge", "timeout 60 git push origin x"):
            self.assertEqual(orch.guard_hits(cmd, env), [], cmd)

    def test_damaged_bookkeeping_keeps_the_checks_on(self):
        self.two()
        run = self.proj / ".claude/orchestrator/runs/demo"
        for name in ("transcripts.json", "fallback_agents.json"):
            (run / name).write_text("{")
        self.assertEqual(self.write_hook(self.proj / "other/x", transcript_path="/x.jsonl"), "deny")

    def test_fallback_agent_is_recognised_once_its_transcript_is_written(self):
        self.two()
        log = Path(self.tmp.name) / "s/subagents/agent-q.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("")
        who = {"agent_type": "general-purpose", "agent_id": "q", "transcript_path": f"{self.tmp.name}/s.jsonl"}
        self.assertIsNone(self.write_hook(self.proj / "other/x", **who))
        log.write_text(json.dumps({"message": '<agent-definition name="orch-demo-api">'}) + "\n")
        self.assertEqual(self.write_hook(self.proj / "other/x", **who), "deny")

    def test_session_started_in_a_subfolder(self):
        self.repo()
        self.two()
        (self.proj / "sub").mkdir()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.proj / "sub")}):
            os.environ.pop("ORCH_PROJECT_DIR")
            self.assertEqual(self.write_hook(self.proj / "other/x"), "deny")


class Plans(H):
    def check_and_init(self, team, tasks):
        path = self.plan_file(team=team, tasks=tasks)
        rc, out, err = self.cli("plan", "--check", path)
        self.assertEqual((rc, self.cli("run", "init", "--from-plan", path)[0]), (1, 1), out)
        self.assertFalse((self.proj / ".claude/agents").exists())
        return out + err

    def test_check_refuses_what_init_refuses(self):
        for bad in ({"model": "sonet"}, {"parent": "ghost"}, {"depends_on": ["ghost"]}, {"owns": ["./backend/**"]}):
            self.check_and_init([dict(T.TEAM[0], **bad)], [T.TASKS[0]])
        self.assertIn("duplicate", self.check_and_init([T.TEAM[0], T.TEAM[0]], [T.TASKS[0]]))

    def test_malformed_plans_are_errors_not_tracebacks(self):
        t = {"id": "T1", "title": "a", "agent": "orchestrator"}
        for tasks in ([], None, ["x"], [dict(t, id=1)], [dict(t, weight="big")], [dict(t, acceptance="x")]):
            self.check_and_init([], tasks)
        self.assertEqual(self.cli("plan", "--check", self.plan_file([], [dict(t, depends_on=None)]))[0], 0)
        self.assertEqual(self.cli("plan", "--check", str(self.proj))[0], 1)

    def test_check_writes_nothing_and_ignores_the_active_run(self):
        (self.cfg / "orchestrator").mkdir()
        (self.cfg / "orchestrator/config.json").write_text('{"feature_plans": false}')
        self.two()
        before = sorted(self.proj.rglob("*"))
        self.assertEqual(self.cli("plan", "--check", str(self.proj / "plan.md"))[0], 0)
        self.assertEqual(sorted(self.proj.rglob("*")), before)

    def test_parallel_features_may_not_share_files_in_different_waves(self):
        team = [
            dict(T.TEAM[1], name=n, owns=[o], depends_on=[]) for n, o in (("a", "x/**"), ("b", "y/**"), ("c", "x/z"))
        ]
        feat = {"goal": "g", "acceptance": ["a"]}
        task = {"acceptance": ["a"], "verify": [R.PASS]}
        tasks = [
            dict(task, id="A1", title="1", agent="a", feature="f1"),
            dict(task, id="B1", title="2", agent="b", feature="f2"),
            dict(task, id="B2", title="3", agent="c", feature="f2", depends_on=["B1"]),
        ]
        for deps, rc in ([], 1), (["f1"], 0):
            feats = [dict(feat, slug="f1", title="1"), dict(feat, slug="f2", title="2", depends_on=deps)]
            p = self.proj / "p.json"
            p.write_text(json.dumps({"title": "t", "team": {"agents": team}, "features": feats, "tasks": tasks}))
            got = self.cli("plan", "--check", str(p))
            self.assertEqual((got[0], "run in parallel" in got[1]), (rc, bool(rc)), got[1])

    def test_empty_spawn_depth(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": ""}):
            self.two()


class Judge(H):
    def warned(self, team, size):
        t = {"agent": "api", "acceptance": ["x"], "verify": [R.PASS], "size": size}
        rc, out, err = self.cli("plan", "--check", self.plan_file(team=team, tasks=[dict(t, id="T1", title="One")]))
        self.assertEqual(rc, 0, out + err)
        return "no judge in the team" in out

    def test_a_code_team_without_a_judge_is_pointed_out(self):
        api = {"name": "api", "extends": "backend", "owns": ["backend/**"]}
        ui = {"name": "ui", "extends": "frontend", "owns": ["frontend/**"]}
        self.assertTrue(self.warned([api, ui], "L"))
        self.assertFalse(self.warned([api, ui], "S"))
        self.assertFalse(self.warned([api], "L"))
        self.assertFalse(self.warned([api, ui, {"name": "judge", "extends": "judge"}], "L"))


class JudgeRuns(H):
    def start(self, size="L"):
        team = [{"name": "api", "extends": "backend", "owns": ["backend/**"]}, {"name": "judge", "extends": "judge"}]
        t = {"id": "T1", "title": "One", "agent": "api", "acceptance": ["x"], "verify": [R.PASS], "size": size}
        self.init_run(team=team, tasks=[t])
        out = self.cli("task", "start", "T1")[1]
        self.spawn("a1", "orch-demo-api")
        return out

    def judge(self, aid, prompt, kind="orch-demo-judge"):
        self.hook("pretool", {"tool_name": "Agent", "tool_input": {"subagent_type": kind, "prompt": prompt}})
        self.spawn(aid, kind)

    def spawn(self, aid, kind):
        self.hook("subagent", {"hook_event_name": "SubagentStart", "agent_id": aid, "agent_type": kind})

    def test_a_skipped_judge_is_named(self):
        self.assertIn('launch the judge (subagent_type "orch-demo-judge")', self.start())
        rc, out, err = self.done()
        self.assertEqual((rc, "T1 was not judged" in out), (0, True), out + err)
        self.assertIn("NOT JUDGED: T1", self.cli("status")[1])
        self.judge("j1", "Check T10 and the backend")  # a judge ran, but not for this task
        self.assertIn("NOT JUDGED: T1", self.cli("status")[1])
        self.judge("j2", "Judge T1.")  # judged late: the report no longer complains
        self.assertNotIn("NOT JUDGED", self.cli("status")[1])

    def test_a_judge_run_as_general_purpose_counts(self):
        self.start()
        self.judge("j1", '<agent-definition name="orch-demo-judge">\nJudge task T1', "general-purpose")
        (self.proj / ".claude/orchestrator/runs/demo/fallback_agents.json").write_text('{"j1": "judge"}')
        self.assertNotIn("not judged", self.done()[1])

    def test_small_tasks_need_no_judge(self):
        self.assertNotIn("judge", self.start("S"))
        self.assertNotIn("judged", self.done()[1])


class State(H):
    def test_close_is_never_a_false_completed(self):
        self.two()
        rc, _, err = self.cli("run", "close")
        self.assertEqual((rc, "T1, T2" in err), (1, True), err)
        self.assertEqual(self.cli("task", "skip", "T1")[0], 0)  # drops T2 as well
        self.assertIn("Progress: 0/2 tasks (0%), 2 skipped", self.cli("status")[1])
        self.assertEqual(self.cli("run", "close")[0], 0)

    def test_done_task_cannot_be_skipped(self):
        self.two()
        self.cli("task", "start", "T1")
        self.assertEqual(self.done()[0], 0)
        self.assertEqual(self.cli("task", "skip", "T1")[0], 1)
        self.assertEqual([t["status"] for t in self.run_json()["tasks"].values()], ["done", "pending"])

    def test_activate_needs_an_id(self):
        self.two()
        self.assertEqual(self.cli("run", "activate")[0], 1)
        self.assertEqual(self.cli("status")[0], 0)

    def test_task_add_keeps_every_repeated_value(self):
        self.two()
        add = ("task", "add", "X", "--title", "x", "--agent", "api", "--blocker", "b")
        self.assertEqual(self.cli(*add, "--depends-on", "T1", "--depends-on", "T2", "--owns", "a", "--owns", "b")[0], 0)
        t = self.run_json()["tasks"]["X"]
        self.assertEqual((t["depends_on"], t["owns"]), (["T1", "T2"], ["a", "b"]))
        self.assertEqual(self.cli("task", "add", "a b", "--title", "y", "--agent", "api", "--blocker", "b")[0], 1)

    def test_task_add_to_a_feature_and_extend_reopens_it(self):
        self.two()
        slug = next(iter(self.run_json()["features"]))
        add = ("--agent", "api", "--blocker", "b", "--feature")
        self.assertEqual(self.cli("task", "add", "X", "--title", "x", *add, slug)[0], 0)
        self.assertEqual(self.run_json()["tasks"]["X"]["feature"], slug)
        self.assertEqual(self.cli("task", "add", "Y", "--title", "y", *add, "ghost")[0], 1)
        path = self.proj / ".claude/orchestrator/runs/demo/run.json"
        run = self.run_json()
        run["features"][slug]["status"] = "partial"
        run["tasks"]["T2"].update(status="skipped", cut="did not fit")
        path.write_text(json.dumps(run))
        self.assertEqual(self.cli("task", "add", "Z", "--title", "z", *add, slug)[0], 1)
        self.assertEqual(self.cli("run", "extend", "--hours", "1")[0], 0)
        self.assertEqual(self.run_json()["features"][slug]["status"], "in_progress")

    def test_team_create_respects_max_agents_and_updates_ownership(self):
        self.two()
        new = lambda n, o: dict(T.TEAM[1], name=n, owns=[o], depends_on=[])  # noqa: E731
        many = json.dumps([new(f"x{i}", f"d{i}/**") for i in range(12)])
        self.assertEqual(self.cli("team", "create", "--spec", "-", stdin=many)[0], 1)
        rc, _, err = self.cli("team", "create", "--force", "--spec", "-", stdin=json.dumps([new("api", "moved/**")]))
        self.assertEqual(rc, 0, err)
        self.assertIsNone(self.write_hook(self.proj / "moved/x"))
        self.assertEqual(self.write_hook(self.proj / "backend/x"), "deny")

    def test_one_damaged_file_does_not_stop_the_rest(self):
        self.two()
        bad = self.proj / ".claude/orchestrator/runs/aa/run.json"
        bad.parent.mkdir()
        bad.write_text("{")
        for args in (("run", "list"), ("stats",)):
            rc, out, err = self.cli(*args)
            self.assertEqual((rc, "skipped" in err), (0, True), err)
        self.cli("lessons", "add", "good one")
        with open(self.cfg / "orchestrator/lessons.jsonl", "a") as f:
            f.write("{bad\n")
        rc, out, _ = self.cli("lessons", "list")
        self.assertEqual((rc, "good one" in out), (0, True))

    def test_old_hook_errors_are_dropped(self):
        self.two()
        log = self.proj / ".claude/orchestrator/hook_errors.log"
        log.write_text("2020-01-01T00:00:00+0000 hook pretool: old\n")
        self.assertNotIn("PROBLEMS", self.cli("status")[1])
        log.write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z") + " hook pretool: new\n")
        self.assertIn("PROBLEMS", self.cli("status")[1])


class RealGit(H):
    def test_state_is_ignored_but_shared_config_is_not(self):
        self.repo()
        self.two()
        (self.proj / ".claude/orchestrator/config.json").write_text("{}")
        self.git("add", "-A")
        r = subprocess.run(["git", "-C", str(self.proj), "ls-files"], capture_output=True, text=True)
        state = [x for x in r.stdout.splitlines() if x.startswith(".claude/orchestrator")]
        self.assertEqual(state, [".claude/orchestrator/config.json"])

    def test_non_ascii_and_absolute_worktree_paths_are_owned(self):
        self.repo()
        self.two()
        self.cli("task", "start", "T1")
        (self.proj / "backend").mkdir()
        (self.proj / "backend/café.py").write_text("x")
        self.git("add", "backend")
        self.git("commit", "-qm", "x")
        self.git("worktree", "add", "-q", ".claude/worktrees/w", "HEAD")
        rep = R.report(files_changed=[str(self.proj / ".claude/worktrees/w/backend/a.py")])
        rc, out, err = self.done(rep=rep)
        self.assertEqual((rc, "ownership" in out), (0, False), out + err)


class Health(T.V2Base):
    prime = T.HealthTests.prime

    def runs(self, *rows):
        keys = ("workflowName", "status", "conclusion", "createdAt")
        self.fake.gh_on("run list", json.dumps([dict(zip(keys, ("ci", *r))) for r in rows]))
        for source in ("code-scanning", "secret-scanning"):
            self.fake.gh_on(source, "[]")

    def test_unfinished_run_does_not_hide_the_last_result(self):
        self.prime()
        self.runs(("in_progress", "", "2026-01-02T00:00:00Z"), ("completed", "failure", "2026-01-01T00:00:00Z"))
        out = self.j("git", "health", rc=3)
        self.assertEqual((out["healthy"], out["pending"]), (False, ["ci"]))

    def test_a_new_failure_after_a_fix_gets_a_task(self):
        self.prime()
        self.runs(("completed", "failure", "2026-01-01T00:00:00Z"))
        self.assertEqual(self.j("git", "health", "--create-tasks", rc=3)["tasks_created"], ["H1"])
        fixed = {"status": "done", "finished": "2026-01-01T05:00:00+0000"}
        self.patch_run(lambda r: r["tasks"]["H1"].update(fixed))
        self.assertEqual(self.j("git", "health", "--create-tasks", rc=3)["tasks_created"], [])
        self.runs(("completed", "failure", "2026-01-02T00:00:00Z"))
        self.assertEqual(self.j("git", "health", "--create-tasks", rc=3)["tasks_created"], ["H2"])


class Templates(unittest.TestCase):
    def test_commands_are_block_scalars(self):
        """`run: echo "a: b" # c` is not the command that was typed; a block scalar keeps it whole."""
        for p in (orch.TEMPLATES / "workflows").glob("*.yml"):
            self.assertIsNone(re.search(r"run: __ORCH_\w+_CMD__", p.read_text()), p.name)
        text, missing = orch.render("  run: |\n    __ORCH_TEST_CMD__", {"TEST_CMD": 'echo "a: b" # c'})
        self.assertEqual((text, missing), ('  run: |\n    echo "a: b" # c', []))


class ClosedFeatures(F.F):
    def test_close_needs_every_declared_feature_closed(self):
        self.ok_init(tasks=[F.TASKS[0]], features=[F.FEATS[0]])
        self.start()
        self.assertEqual(self.done()[0], 0)
        rc, _, err = self.cli("run", "close")
        self.assertEqual((rc, "feature done" in err, "login" in err), (1, True, True), err)
        self.assertEqual(self.cli("feature", "done", "login")[0], 0)
        self.assertEqual(self.cli("run", "close")[0], 0)

    def test_derived_feature_is_done_with_its_tasks(self):
        tasks = [{k: v for k, v in t.items() if k != "feature"} for t in F.TASKS]
        self.ok_init(features=None, tasks=tasks)
        self.start()
        self.assertEqual(self.done()[0], 0)
        self.assertEqual(sorted(f["status"] for f in self.listing().values()), ["done", "not started"])
        self.assertEqual(self.cli("task", "skip", "T2")[0], 0)
        self.assertEqual(sorted(f["status"] for f in self.listing().values()), ["done", "skipped"])
        self.assertEqual(self.cli("run", "close")[0], 0)
        self.assertNotIn("awaiting check", (self.proj / "plans/INDEX.md").read_text())


class RunAgentsStayOutOfCommits(H):
    def test_only_the_users_own_agents_are_added(self):
        self.repo()
        mine = self.proj / ".claude" / "agents" / "mine.md"
        mine.parent.mkdir(parents=True, exist_ok=True)
        mine.write_text("---\nname: mine\ndescription: d\n---\n")
        self.two()
        self.assertTrue(list(mine.parent.glob("orch-*.md")))
        self.git("add", "-A")
        out = subprocess.run(
            ["git", "-C", str(self.proj), "ls-files", ".claude"], capture_output=True, text=True, check=True
        ).stdout.split()
        self.assertEqual(out, [".claude/agents/mine.md"])

    def test_an_existing_ignore_file_is_kept(self):
        path = self.proj / ".claude" / "agents" / ".gitignore"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("theirs\n")
        self.two()
        self.assertEqual(path.read_text(), "theirs\n")


if __name__ == "__main__":
    unittest.main()
