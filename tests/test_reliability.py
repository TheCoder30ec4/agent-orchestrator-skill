"""One test per failure listed for 2.5.0: each reproduces a way the skill used to fail."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import orch  # noqa: E402
import test_orch as T  # noqa: E402

PY = f'"{sys.executable}" -c'
FAIL, PASS = f'{PY} "import sys; sys.exit(1)"', f'{PY} "print(1)"'


def report(status="done", **kw):
    return json.dumps(dict(T.REPORT, status=status, **kw))


class Rel(T.Base):
    def one_task(self, verify=None, **task):
        team = [{"name": "api", "extends": "backend", "owns": ["backend/**"]}]
        t = {"id": "T1", "title": "API", "agent": "api", "acceptance": ["x"], "verify": verify or [PASS], **task}
        self.init_run(team=team, tasks=[t])

    def run_json(self):
        return json.loads((self.proj / ".claude/orchestrator/runs/demo/run.json").read_text())

    def done(self, tid="T1", rep=None, *extra):
        return self.cli("task", "done", tid, "--report", "-", *extra, stdin=rep or report())

    def hook(self, event, payload):
        rc, out, err = self.cli("hook", event, stdin=json.dumps(dict(payload, cwd=str(self.proj))))
        self.assertEqual(rc, 0, err)
        return json.loads(out)["hookSpecificOutput"] if out.strip() else None


class NoFalseSuccess(Rel):
    def test_f1_done_needs_start_and_done_dependencies(self):
        self.init_run()
        rc, _, err = self.done("T1")
        self.assertEqual(rc, 1)
        self.assertIn("not in progress", err)
        rc, _, err = self.done("T2")
        self.assertEqual(rc, 1)

    def test_f2_empty_or_failed_report_is_refused(self):
        self.one_task()
        self.cli("task", "start", "T1")
        for bad in ("{}", report("failed"), report("partial")):
            self.assertEqual(self.done(rep=bad)[0], 1, bad)
        self.assertEqual(self.run_json()["tasks"]["T1"]["status"], "in_progress")

    def test_f3_failing_verify_refuses_done(self):
        self.one_task(verify=[PASS, FAIL])
        self.cli("task", "start", "T1")
        rc, _, err = self.done()
        self.assertEqual(rc, 1)
        self.assertIn("verify failed", err)
        self.assertEqual(self.run_json()["tasks"]["T1"]["status"], "in_progress")

    def test_f3_passing_verify_is_recorded(self):
        self.one_task()
        self.cli("task", "start", "T1")
        rc, out, err = self.done()
        self.assertEqual(rc, 0, err)
        self.assertIn("verified", out)
        self.assertTrue(self.run_json()["tasks"]["T1"]["verification"]["passed"])

    def test_f3_code_task_without_verify_is_rejected_by_plan_check(self):
        tasks = [{"id": "T1", "title": "API", "agent": "api", "acceptance": ["x"]}]
        rc, out, _ = self.cli("plan", "--check", self.plan_file(team=[{**T.TEAM[1], "depends_on": []}], tasks=tasks))
        self.assertEqual(rc, 1)
        self.assertIn("verify", out)

    def test_f3_accept_unverified_is_explicit_and_marked(self):
        self.one_task(verify=[FAIL])
        self.cli("task", "start", "T1")
        rc, out, err = self.done("T1", None, "--accept-unverified", "tool missing on this machine")
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.run_json()["tasks"]["T1"]["unverified"], "tool missing on this machine")
        self.assertIn("UNVERIFIED", self.cli("status")[1])

    def test_f3_no_report_needs_proof(self):
        team = [{"name": "w", "extends": "writer", "owns": ["docs/**"]}]
        self.init_run(team=team, tasks=[{"id": "T1", "title": "Doc", "agent": "w", "acceptance": ["x"]}])
        self.cli("task", "start", "T1")
        self.assertEqual(self.cli("task", "done", "T1", "--no-report")[0], 1)


class PlanAndOwnership(Rel):
    def test_f4_directory_and_glob_overlap(self):
        self.assertTrue(orch.globs_overlap("backend", "backend/**"))
        self.assertTrue(orch.globs_overlap("backend/a.py", "backend"))
        self.assertFalse(orch.globs_overlap("backend", "frontend/**"))

    def test_f5_ownership_is_strict_and_normalised(self):
        self.assertFalse(orch.owned_by("backend/../frontend/x.js", ["backend/**"]))
        self.assertFalse(orch.owned_by("../x", ["**"]))
        self.assertFalse(orch.owned_by("backend/a/b.py", ["backend/*"]))
        for path, glob in [
            ("backend/a/b.py", "backend/**"),
            ("backend/a.py", "backend/*"),
            ("a/test_x.py", "**/test_*.py"),
            ("test_x.py", "**/test_*.py"),
            ("backend/a.py", "backend"),
            ("backend/a.py", "backend/"),
        ]:
            self.assertTrue(orch.owned_by(path, [glob]), (path, glob))
        # deny rules stay broad: loosening them would remove protection
        self.assertTrue(orch.denied_by("a/b/.env", ["*.env"]))

    def test_f6_unknown_keys_are_rejected(self):
        team = [{"name": "w", "extends": "writer", "owns": ["docs/**"], "ownz": []}]
        tasks = [{"id": "T1", "title": "Doc", "agent": "w", "depends": ["T0"], "acceptance": ["x"]}]
        rc, out, _ = self.cli("plan", "--check", self.plan_file(team=team, tasks=tasks))
        self.assertEqual(rc, 1)
        self.assertIn("'depends'", out)
        self.assertIn("'ownz'", out)

    def test_f11_worktree_paths_count_as_project_paths(self):
        self.one_task()
        wt = self.proj / ".claude" / "worktrees" / "agent-1"
        (wt / "backend").mkdir(parents=True)
        (self.proj / ".git" / "worktrees" / "agent-1").mkdir(parents=True)
        (wt / ".git").write_text(f"gitdir: {self.proj}/.git/worktrees/agent-1\n")
        base = {"tool_name": "Write", "agent_type": "orch-demo-api"}
        self.assertIsNone(self.hook("pretool", dict(base, tool_input={"file_path": str(wt / "backend/a.py")})))
        deny = self.hook("pretool", dict(base, tool_input={"file_path": str(wt / "frontend/a.js")}))
        self.assertEqual(deny["permissionDecision"], "deny")

    def test_f12_project_is_the_git_root_not_a_subfolder(self):
        (self.proj / ".git").mkdir()
        (self.proj / "sub" / "dir").mkdir(parents=True)
        with mock.patch.dict(os.environ):
            os.environ.pop("ORCH_PROJECT_DIR")
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            self.assertEqual(orch.find_project(self.proj / "sub" / "dir"), self.proj.resolve())

    def test_f15_agents_get_a_turn_limit_from_task_size(self):
        self.one_task(size="L")
        fm, _ = orch.parse_frontmatter((self.proj / ".claude/agents/orch-demo-api.md").read_text())
        self.assertEqual(fm["maxTurns"], 100)

    def test_f18_changes_outside_ownership_are_reported(self):
        git = lambda *a: subprocess.run(
            [
                "git",
                "-C",
                str(self.proj),
                "-c",
                "user.name=t",  # noqa: E731
                "-c",
                "user.email=t@t",
                *a,
            ],
            check=True,
            capture_output=True,
        )
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "init")
        self.one_task()
        self.cli("task", "start", "T1")
        (self.proj / "stray.sh").write_text("written through a shell")
        rc, out, err = self.done()
        self.assertEqual(rc, 0, err)
        self.assertIn("stray.sh", out)

    def test_f18_worktree_tasks_are_checked_in_both_checkouts(self):
        git = lambda *a: subprocess.run(
            [
                "git",
                "-C",
                str(self.proj),
                "-c",
                "user.name=t",  # noqa: E731
                "-c",
                "user.email=t@t",
                *a,
            ],
            check=True,
            capture_output=True,
        )
        git("init", "-q")
        (self.proj / ".gitignore").write_text(".claude/\nplan.md\n")
        git("add", ".gitignore")
        git("commit", "-q", "-m", "init")
        self.one_task()
        self.cli("task", "start", "T1")
        wt = self.proj / ".claude" / "worktrees" / "w1"
        git("worktree", "add", "-q", str(wt), "-b", "w1")
        (wt / "outside_in_worktree.txt").write_text("x")
        (self.proj / "stray_in_main.sh").write_text("x")
        rc, out, err = self.done("T1", None, "--cwd", str(wt))
        self.assertEqual(rc, 0, err)
        self.assertIn("outside_in_worktree.txt", out)
        self.assertIn("stray_in_main.sh", out)


class NeverStuckNeverLost(Rel):
    def test_f8_damaged_state_recovers_from_last_good_copy(self):
        self.one_task()
        self.cli("task", "start", "T1")
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        p.write_text('{"id": "demo", "tasks"')
        rc, out, err = self.cli("status")
        self.assertEqual(rc, 0, err)
        self.assertIn("recovered", err)

    def test_f9_hook_errors_are_not_silent(self):
        self.one_task()
        with mock.patch.object(orch, "hook_subagent", side_effect=RuntimeError("boom")):
            self.cli("hook", "subagent", stdin=json.dumps({"cwd": str(self.proj)}))
        self.assertIn("boom", self.cli("status")[1])

    def test_f13_final_failure_moves_dependents_to_backlog_and_wrap_up_runs(self):
        tasks = [dict(t) for t in T.TASKS]
        self.init_run(tasks=tasks)
        for tid in ("T1", "T3"):
            self.cli("task", "start", tid)
            self.assertEqual(self.done(tid, report(files_changed=[]))[0], 0, tid)
        for _ in range(3):
            self.cli("task", "start", "T2")
            self.cli("task", "fail", "T2", "--reason", "no")
            self.cli("task", "retry", "T2", "--reason", "again")
        self.assertEqual(self.run_json()["tasks"]["T2"]["status"], "failed")
        self.assertEqual(self.cli("task", "start", "T4")[0], 0)  # wrap-up is never blocked forever
        self.assertIn("T2", " ".join(self.run_json()["backlog"]))

    def test_f16_lock_wait_is_bounded(self):
        path = self.proj / "x.lock"
        holder = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys,time; sys.path.insert(0, sys.argv[1]); import orch\n"
                "with orch.locked(__import__('pathlib').Path(sys.argv[2])):\n"
                "    print('held', flush=True); time.sleep(20)",
                str(T.SCRIPT.parent),
                str(path),
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            holder.stdout.readline()
            with mock.patch.object(orch, "LOCK_TIMEOUT", 0.2), self.assertRaises(orch.OrchError):
                with orch.locked(path):
                    pass
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()

    def test_f17_reads_are_retried_writes_are_not(self):
        bad = subprocess.CompletedProcess([], 1, "", "HTTP 502: Bad Gateway")
        good = subprocess.CompletedProcess([], 0, "[]", "")
        with mock.patch.object(orch.time, "sleep"):
            with mock.patch.object(orch.subprocess, "run", side_effect=[bad, good]) as run:
                self.assertEqual(orch.run_gh(["pr", "list"]).stdout, "[]")
                self.assertEqual(run.call_count, 2)
            with mock.patch.object(orch.subprocess, "run", side_effect=[bad, good]) as run:
                with self.assertRaises(orch.OrchError):
                    orch.run_gh(["pr", "create"])
                self.assertEqual(run.call_count, 1)

    def test_close_always_writes_a_report(self):
        self.one_task()
        self.cli("task", "start", "T1")
        with mock.patch.object(orch, "status_text", side_effect=KeyError("broken")):
            rc, _, err = self.cli("run", "close", "--status", "aborted")
        self.assertEqual(rc, 0, err)
        report_md = (self.proj / ".claude/orchestrator/runs/demo/report.md").read_text()
        self.assertIn("T1", report_md)

    def test_usage_limit_interruption_is_recorded(self):
        self.one_task()
        self.cli("task", "start", "T1")
        self.cli("hook", "stopfailure", stdin=json.dumps({"cwd": str(self.proj), "error": "rate_limit"}))
        self.assertIn("rate_limit", self.run_json_events())
        hooks = json.loads((T.ROOT / "plugin/hooks/hooks.json").read_text())["hooks"]
        self.assertEqual(hooks["StopFailure"][0]["matcher"], "rate_limit")

    def run_json_events(self):
        return (self.proj / ".claude/orchestrator/runs/demo/events.jsonl").read_text()

    def test_doctor_reports_problems(self):
        self.one_task()
        rc, out, err = self.cli("doctor")
        self.assertEqual(rc, 0, err)
        self.assertIn("no hook has run", out)
        self.assertIn("not a git repository", out)


class OnlyTheUserRaisesLimits(Rel):
    def test_bash_guard_asks_or_denies_without_the_repo_flow(self):
        self.one_task()
        for cmd in (
            'python3 "/x/orch.py" task done T1 --accept-unverified "r"',
            'python3 /x/orch.py task add T9 --title t --agent api --verify "rm -rf x"',
            "python3 /x/orch.py task start T1 --force",
        ):
            p = {"tool_name": "Bash", "tool_input": {"command": cmd}}
            self.assertEqual(self.hook("pretool", p)["permissionDecision"], "ask", cmd)
            sub = self.hook("pretool", dict(p, agent_type="orch-demo-api"))
            self.assertEqual(sub["permissionDecision"], "deny", cmd)
        ok = {"tool_name": "Bash", "tool_input": {"command": "python3 /x/orch.py task start T1"}}
        self.assertIsNone(self.hook("pretool", ok))


class RepoFlow(T.PrBase):
    def test_f7_pr_open_adopts_a_pr_that_was_never_recorded(self):
        self.fake.gh_on("pr list", json.dumps([{"number": 12, "url": "https://github.com/o/r/pull/12"}]))
        out = self.open_pr()
        self.assertEqual(out["pr"]["number"], 12)
        self.assertFalse(any(a.startswith("pr create") for a in self.fake.gh_argvs()))

    def test_f10_parallel_code_tasks_are_told_to_use_a_worktree(self):
        self.patch_run(lambda r: r["tasks"]["T2"].update(depends_on=[]))
        self.assertIn("worktree", self.cli("task", "start", "T2")[1])


if __name__ == "__main__":
    unittest.main()
