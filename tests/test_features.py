"""Feature plans (docs/design/feature-plans.md sections 2, 3, 4, 8): checks, state, files, update, list."""

import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import orch  # noqa: E402
import test_orch as T  # noqa: E402
from test_reliability import PASS, Rel  # noqa: E402

TEAM = [
    {"name": "api", "extends": "backend", "owns": ["backend/**"]},
    {"name": "ui", "extends": "frontend", "owns": ["frontend/**"]},
]
FEATS = [
    {"slug": "login", "title": "Login", "goal": "Users sign in", "acceptance": ["sign in works"], "scope": ["form"],
     "non_goals": ["sso"], "risks": ["lockout"]},
    {"slug": "reports", "title": "Reports", "goal": "Show reports", "acceptance": ["report opens"], "scope": ["page"],
     "non_goals": ["export"], "risks": ["slow"], "depends_on": ["login"]},
]  # fmt: skip
TASKS = [
    {"id": "T1", "title": "Login API", "agent": "api", "feature": "login", "acceptance": ["x"], "verify": [PASS]},
    {"id": "T2", "title": "Report UI", "agent": "ui", "feature": "reports", "depends_on": ["T1"], "acceptance": ["y"],
     "verify": [PASS]},
]  # fmt: skip
PLANS = "plans"


class F(Rel):
    def fplan(self, features=FEATS, tasks=TASKS, team=TEAM):
        plan = {"title": "Demo", "team": {"agents": team}, "tasks": copy.deepcopy(tasks)}
        if features is not None:
            plan["features"] = copy.deepcopy(features)
        p = self.proj / "plan.md"
        p.write_text("```json orch-plan\n" + json.dumps(plan) + "\n```\n")
        return str(p)

    def init(self, rid="demo", **kw):
        return self.cli("run", "init", "--from-plan", self.fplan(**kw), "--id", rid)

    def ok_init(self, **kw):
        rc, out, err = self.init(**kw)
        self.assertEqual(rc, 0, err)
        return out

    def plan_text(self, slug="login"):
        return (self.proj / PLANS / f"{slug}.md").read_text()

    def listing(self):
        rc, out, err = self.cli("feature", "list", "--json")
        self.assertEqual(rc, 0, err)
        return {f["slug"]: f for f in json.loads(out)}

    def start(self, tid="T1"):
        self.assertEqual(self.cli("task", "start", tid)[0], 0)


class PlanChecks(F):
    def errors_of(self, features=FEATS, tasks=TASKS):
        rc, out, err = self.cli("plan", "--check", self.fplan(features, tasks))
        return rc, out

    def test_each_error(self):
        def mut(fn):
            f, t = copy.deepcopy(FEATS), copy.deepcopy(TASKS)
            fn(f, t)
            return f, t

        cases = {
            "unknown key 'bogus'": lambda f, t: f[0].update(bogus=1),
            "goal is required": lambda f, t: f[0].pop("goal"),
            "acceptance must be a non-empty": lambda f, t: f[0].update(acceptance=[]),
            "slug must be": lambda f, t: f[0].update(slug="Bad Slug"),
            "not 'index'": lambda f, t: f[0].update(slug="index"),
            "duplicate slug": lambda f, t: f[1].update(slug="login"),
            "unknown feature 'nope'": lambda f, t: t[0].update(feature="nope"),
            "depends_on unknown feature 'zzz'": lambda f, t: f[1].update(depends_on=["zzz"]),
            "dependency cycle": lambda f, t: f[0].update(depends_on=["reports"]),
            "feature extra: has no task": lambda f, t: f.append(dict(f[0], slug="extra")),
            "needs a `feature`": lambda f, t: t[0].pop("feature"),
            "has tasks in two features": lambda f, t: t.append(dict(t[0], id="T3", title="More", feature="reports")),
            "which reports does not depend on": lambda f, t: f[1].update(depends_on=[]),
            "scope must be a list": lambda f, t: f[0].update(scope="form"),
            "verify must be a list": lambda f, t: f[0].update(verify="make"),
        }
        for want, fn in cases.items():
            with self.subTest(want):
                rc, out = self.errors_of(*mut(fn))
                self.assertEqual(rc, 1, out)
                self.assertIn(want, out)

    def test_dependency_through_another_feature_is_declared(self):
        feats = [
            dict(FEATS[0], slug="a"),
            dict(FEATS[0], slug="b", depends_on=["a"]),
            dict(FEATS[0], slug="c", depends_on=["b"]),
        ]
        tasks = [
            dict(TASKS[0], id="T1", feature="a"),
            dict(TASKS[1], id="T2", feature="b", agent="ui", depends_on=["T1"]),
            dict(TASKS[0], id="T3", title="Third", agent="orchestrator", feature="c", depends_on=["T1"]),
        ]
        rc, out = self.errors_of(feats, tasks)
        self.assertEqual(rc, 0, out)

    def test_missing_optional_keys_only_warn(self):
        feats = [{k: v for k, v in FEATS[0].items() if k not in ("scope", "risks")}]
        rc, out = self.errors_of(feats, [TASKS[0]])
        self.assertEqual(rc, 0, out)
        self.assertIn("warning: feature login: no scope", out)

    def test_init_reports_the_same_errors(self):
        rc, out, err = self.init(features=FEATS, tasks=[dict(TASKS[0], feature="nope"), TASKS[1]])
        self.assertEqual(rc, 1)
        self.assertIn("unknown feature 'nope'", err)
        self.assertFalse((self.proj / ".claude/orchestrator/runs").exists())

    def test_read_only_agent_and_orchestrator_need_no_feature(self):
        team = TEAM + [{"name": "rev", "extends": "reviewer"}]
        tasks = TASKS + [{"id": "T3", "title": "Review", "agent": "rev", "depends_on": ["T1"], "acceptance": ["z"]}]
        self.assertEqual(self.cli("plan", "--check", self.fplan(FEATS, tasks, team))[0], 0)


class Files(F):
    def test_files_and_index(self):
        self.ok_init()
        text = self.plan_text()
        first = text.splitlines()[0]
        self.assertTrue(first.startswith(orch.MARKER) and "run=demo" in first and first.endswith("-->"))
        for want in ("# Login", "Status: **not started**", "0/1 tasks", "## Goal", "Users sign in", "## Scope", "- form",
                     "## Not included", "- sso", "- [ ] T1: Login API [api]", "## Depends on", "- (none)",
                     "## Accepted when", "- sign in works", "## Risks", "- lockout", "## Agents",
                     "| Agent | Role | Started | Status | Working on | Last update |", "| orchestrator |"):  # fmt: skip
            self.assertIn(want, text)
        self.assertIn("- [login](login.md)", self.plan_text("reports"))
        index = (self.proj / PLANS / "INDEX.md").read_text()
        self.assertTrue(index.startswith(orch.MARKER))
        self.assertIn("| [Login](login.md) | not started | 0/1 | main orchestrator |", index)
        self.assertIn("| [Reports](reports.md) | not started | 0/1 |", index)

    def test_changes_are_written_after_commands(self):
        self.ok_init()
        self.start()
        self.assertIn("**in progress**", self.plan_text())
        self.assertEqual(self.cli("feature", "update", "T1", "--add", "design", "build")[0], 0)
        self.assertEqual(self.cli("feature", "update", "T1", "--check", "1", "--now", "building")[0], 0)
        text = self.plan_text()
        self.assertIn("  - [x] 1. design", text)
        self.assertIn("  - [ ] 2. build", text)
        self.assertIn("building", text)
        self.done()
        self.assertIn("- [x] T1", self.plan_text())
        self.assertIn("1/1 tasks (100%)", self.plan_text())

    def test_foreign_file_kept_and_init_stops_first(self):
        mine = self.proj / PLANS / "login.md"
        mine.parent.mkdir(parents=True)
        mine.write_text("my own notes\n")
        rc, out, err = self.init()
        self.assertEqual(rc, 1)
        self.assertIn("login.md", err)
        self.assertIn("another slug", err)
        self.assertEqual(mine.read_text(), "my own notes\n")
        self.assertFalse((self.proj / ".claude/agents").exists())
        self.assertFalse((self.proj / ".claude/orchestrator/runs").exists())
        self.assertEqual(self.cli("plan", "--check", self.fplan())[0], 1)

    def test_foreign_index_kept(self):
        index = self.proj / PLANS / "INDEX.md"
        index.parent.mkdir(parents=True)
        index.write_text("not generated\n")
        self.ok_init()
        self.assertEqual(index.read_text(), "not generated\n")
        self.assertTrue((self.proj / PLANS / "login.md").exists())

    def test_another_runs_plan_refused_and_listed(self):
        self.ok_init()
        self.assertEqual(self.cli("run", "close")[0], 0)
        rc, out, err = self.init(rid="other")
        self.assertEqual((rc, "belongs to run demo" in err), (1, True), err)
        self.assertFalse((self.proj / ".claude/orchestrator/runs/other").exists())
        slugs = [{**FEATS[0], "slug": "fresh"}]
        rc, out, err = self.init(rid="other", features=slugs, tasks=[dict(TASKS[0], feature="fresh")])
        self.assertEqual(rc, 0, err)
        index = (self.proj / PLANS / "INDEX.md").read_text()
        self.assertIn("[login](login.md) (run demo)", index)
        self.assertEqual(self.plan_text("login").splitlines()[0].count("run=demo"), 1)

    def test_text_cannot_break_table_or_marker(self):
        evil = "a\nb | c <script>x()</script> --> d"
        feats = [dict(FEATS[0], title=evil, goal=evil, acceptance=[evil], scope=[evil])]
        self.ok_init(features=feats, tasks=[dict(TASKS[0], title=evil)])
        self.start()
        self.assertEqual(self.cli("feature", "update", "T1", "--now", evil, "--add", evil)[0], 0)
        text = self.plan_text()
        self.assertEqual(text.count("<"), 2)  # only our own two comments
        self.assertEqual(text.count("-->"), 2)  # only our own two comments
        self.assertEqual(len(text.splitlines()[0].splitlines()), 1)
        rows = [x for x in text.splitlines() if x.startswith("| ") and "---" not in x]
        cols = {x.replace("\\|", "").count("|") for x in rows}
        self.assertEqual(cols, {7}, rows)
        index = (self.proj / PLANS / "INDEX.md").read_text()
        self.assertNotIn("<script>", index)
        self.assertEqual({x.replace("\\|", "").count("|") for x in index.splitlines() if x.startswith("| ")}, {5})

    def test_write_failure_is_logged_not_fatal_and_blocks_nothing(self):
        self.ok_init()
        plans = self.proj / PLANS
        for p in plans.iterdir():
            p.unlink()
        plans.rmdir()
        plans.write_text("a file where the folder should be")
        self.start()  # still succeeds
        self.assertIn("plans:", (self.proj / ".claude/orchestrator/hook_errors.log").read_text())

    def done(self, tid="T1"):
        rc, out, err = self.cli("task", "done", tid, "--report", "-", stdin=json.dumps(dict(T.REPORT, task=tid)))
        self.assertEqual(rc, 0, err)


class Derived(F):
    def test_one_feature_per_writing_agent_without_declaring(self):
        out = self.ok_init(features=None, tasks=[{k: v for k, v in t.items() if k != "feature"} for t in TASKS])
        self.assertIn("derived 2 feature plan(s)", out)
        run = self.run_json()
        self.assertEqual(run["feature_order"], ["api", "ui"])
        f = run["features"]["api"]
        self.assertTrue(f["derived"])
        self.assertIsNone(f["lead"])
        self.assertEqual((f["acceptance"], run["tasks"]["T1"]["feature"]), (["x"], "api"))
        self.assertEqual(run["hierarchy"], "nested")
        self.assertIn("# backend", self.plan_text("api").lower())

    def test_suffix_helper_through_two_equal_slugs(self):
        ctx = orch.Ctx(self.proj)
        agents = [dict(TEAM[0], name="a-b", objective="o"), dict(TEAM[0], name="a--b", objective="o")]
        tasks = [{"id": "T1", "agent": "a-b"}, {"id": "T2", "agent": "a--b"}]
        _, _, feats, tmap = orch.feature_rules(ctx, {"tasks": tasks}, agents)
        self.assertEqual([f["slug"] for f in feats], ["a-b", "a-b-2"])
        self.assertEqual(tmap, {"T1": "a-b", "T2": "a-b-2"})

    def test_nothing_when_turned_off_and_nothing_declared(self):
        orch.write_json(self.proj / ".claude/orchestrator/config.json", {"feature_plans": False})
        self.ok_init(features=None, tasks=[{k: v for k, v in t.items() if k != "feature"} for t in TASKS])
        self.assertFalse((self.proj / PLANS).exists())
        self.assertNotIn("features", self.run_json())
        self.assertNotIn("Your feature plan", (self.proj / ".claude/agents/orch-demo-api.md").read_text())

    def test_declared_features_still_written_when_turned_off(self):
        orch.write_json(self.proj / ".claude/orchestrator/config.json", {"feature_plans": False})
        self.ok_init()
        self.assertTrue((self.proj / PLANS / "login.md").exists())

    def test_defaults(self):
        root = TESTS.parent
        dev = json.loads((root / "plugin/skills/orchestrate/config/defaults.json").read_text())
        eve = json.loads((root / "variants/everyday/skills/orchestrate/config/defaults.json").read_text())
        self.assertEqual((dev["feature_plans"], eve["feature_plans"]), (True, False))


class Update(F):
    def setUp(self):
        super().setUp()
        self.ok_init()

    def test_several_agents_in_one_feature(self):
        feats = [FEATS[0]]
        tasks = [dict(TASKS[0]), dict(TASKS[1], feature="login", depends_on=[])]
        self.assertEqual(self.cli("run", "close")[0], 0)
        self.ok_init(rid="two", features=[dict(FEATS[0], slug="solo")], tasks=[dict(t, feature="solo") for t in tasks])
        self.assertEqual(feats[0]["slug"], "login")
        self.assertEqual(self.listing()["solo"]["agents"], ["api", "ui"])
        text = self.plan_text("solo")
        self.assertIn("api", text.split("## Agents")[1])
        self.assertIn("ui", text.split("## Agents")[1])

    def test_refusals(self):
        for args, want in (
            (("T1", "--now", "x"), "not in progress"),
            (("nope", "--now", "x"), "unknown task or feature"),
            (("login", "--check", "1"), "are for tasks"),
            (("login", "--status", "done"), "are for tasks"),
            (("login",), "nothing to update"),
        ):
            rc, out, err = self.cli("feature", "update", *args)
            self.assertEqual(rc, 1, args)
            self.assertIn(want, err)
        self.start()
        rc, out, err = self.cli("feature", "update", "T1", "--check", "3")
        self.assertEqual(rc, 1)
        self.assertIn("no step 3", err)

    def test_claim_is_not_done(self):
        self.start()
        self.assertEqual(self.cli("feature", "update", "T1", "--status", "done", "--now", "finished")[0], 0)
        text = self.plan_text()
        self.assertIn("- [ ] T1: Login API [api] (in progress, awaiting check)", text)
        self.assertIn("0/1 tasks", text)
        self.assertNotIn("**done**", text)
        self.assertEqual(self.listing()["login"]["done"], 0)
        # all tasks really done, feature not closed: awaiting check, never done
        self.done()
        self.assertEqual(self.listing()["login"]["status"], "in progress, awaiting check")
        self.assertIn("in progress, awaiting check", self.cli("status")[1])

    def test_blocked_and_start_clears_claim(self):
        self.start()
        self.cli("feature", "update", "T1", "--status", "blocked", "--now", "stuck")
        self.assertEqual(self.listing()["login"]["status"], "blocked")
        self.assertEqual(self.cli("feature", "update", "login", "--status", "in_progress", "--now", "lead")[0], 0)
        self.assertEqual(self.run_json()["features"]["login"]["now"], "lead")
        self.cli("task", "fail", "T1", "--report", "-", stdin=json.dumps(dict(T.REPORT, status="failed")))
        self.cli("task", "retry", "T1")
        self.start()
        t = self.run_json()["tasks"]["T1"]
        self.assertEqual((t["claim"], t["now"], len(t["steps"])), (None, None, 0))

    def test_text_cut_at_200(self):
        self.start()
        self.cli("feature", "update", "T1", "--now", "x" * 300, "--add", "y" * 300)
        t = self.run_json()["tasks"]["T1"]
        self.assertEqual((len(t["now"]), len(t["steps"][0]["text"])), (200, 200))

    def test_list_and_status(self):
        rc, out, err = self.cli("feature", "list")
        self.assertIn("| login | not started | 0/1 | - | api |", out)
        self.assertEqual(self.listing()["reports"]["total"], 1)
        text = self.cli("status")[1]
        self.assertIn("| Feature | Status | Progress |", text)
        self.assertIn("| login | not started | 0/1 |", text)
        rc, out, err = self.cli("status", "--json")
        self.assertEqual(json.loads(out)["features"]["login"], {"status": "not started", "progress": "0/1"})

    def test_agent_prompt_names_the_plan_and_commands(self):
        text = (self.proj / ".claude/agents/orch-demo-api.md").read_text()
        self.assertIn("## Your feature plan", text)
        self.assertIn("plans/login.md", text)
        self.assertIn("feature update TASK --add", text)
        self.assertIn("when you are blocked", text)

    def test_ten_processes_lose_nothing(self):
        self.start()
        env = dict(os.environ)
        procs = [
            subprocess.Popen(
                [sys.executable, str(T.SCRIPT), "feature", "update", "T1", "--add", f"step{i}"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for i in range(10)
        ]
        for p in procs:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err)
        steps = [s["text"] for s in self.run_json()["tasks"]["T1"]["steps"]]
        self.assertEqual(sorted(steps), sorted(f"step{i}" for i in range(10)))
        self.assertEqual(self.plan_text().count("] step") + self.plan_text().count(". step"), 10)

    def test_update_from_a_linked_worktree(self):
        git = ["git", "-c", "user.email=a@b.c", "-c", "user.name=n"]
        wt = self.proj.parent / "wt"
        for cmd in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"], ["worktree", "add", "-q", str(wt)]):
            subprocess.run([*git, *cmd], cwd=self.proj, check=True, capture_output=True)
        self.start()
        env = {k: v for k, v in os.environ.items() if k not in ("ORCH_PROJECT_DIR", "CLAUDE_PROJECT_DIR")}
        r = subprocess.run(
            [sys.executable, str(T.SCRIPT), "feature", "update", "T1", "--add", "from wt"],
            cwd=wt, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.run_json()["tasks"]["T1"]["steps"][0]["text"], "from wt")
        self.assertIn("from wt", self.plan_text())


class Compatibility(F):
    def old_run(self):
        self.ok_init(features=None, tasks=[{k: v for k, v in t.items() if k != "feature"} for t in TASKS])
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        run = json.loads(p.read_text())
        for k in ("features", "feature_order", "hierarchy", "hierarchy_note"):
            run.pop(k)
        for t in run["tasks"].values():
            for k in ("feature", "steps", "claim", "now", "now_ts"):
                t.pop(k)
        p.write_text(json.dumps(run))
        for f in (self.proj / PLANS).iterdir():
            f.unlink()

    def test_run_without_the_new_keys_still_works(self):
        self.old_run()
        self.assertEqual(self.cli("status")[0], 0)
        self.assertEqual(self.cli("status", "--json")[0], 0)
        self.assertEqual(self.cli("dashboard")[0], 0)
        self.assertIn("no features", self.cli("feature", "list")[1])
        self.start()
        self.assertEqual(self.cli("feature", "update", "T1", "--add", "s", "--now", "n")[0], 0)
        rc, out, err = self.cli("task", "done", "T1", "--report", "-", stdin=json.dumps(T.REPORT))
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.cli("task", "add", "T9", "--title", "More", "--agent", "api", "--blocker", "b")[0], 0)
        self.assertEqual(self.cli("run", "close")[0], 0)
        self.assertEqual(list((self.proj / PLANS).glob("*.md")), [])  # nothing to write for an old run

    def test_plan_files_are_not_outside_ownership(self):
        self.ok_init()
        run = self.run_json()
        plan = f"{PLANS}/login.md"
        self.assertEqual(orch.outside_ownership(run, "T1", [plan, "docs/x.md"]), ["docs/x.md"])
        self.start()
        rep = dict(T.REPORT, files_changed=[plan, "backend/a.py"])
        rc, out, err = self.cli("task", "done", "T1", "--report", "-", stdin=json.dumps(rep))
        self.assertEqual(rc, 0, err)
        self.assertNotIn("outside", out)


if __name__ == "__main__":
    unittest.main()
