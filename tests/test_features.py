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
from test_reliability import FAIL, PASS, Rel  # noqa: E402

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
                     "| Agent | Role | Started | Status | Working on | Last update |", "| orch-demo-login-lead | feature orchestrator |"):  # fmt: skip
            self.assertIn(want, text)
        self.assertIn("- [login](login.md)", self.plan_text("reports"))
        index = (self.proj / PLANS / "INDEX.md").read_text()
        self.assertTrue(index.startswith(orch.MARKER))
        self.assertIn("| [Login](login.md) | not started | 0/1 | orch-demo-login-lead |", index)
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
        self.assertEqual(self.cli("run", "close", "--status", "aborted")[0], 0)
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
        self.assertEqual(self.cli("run", "close", "--status", "aborted")[0], 0)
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

    def test_a_step_can_be_added_and_ticked_in_one_call(self):
        self.start()
        rc, out, err = self.cli("feature", "update", "T1", "--add", "a", "b", "--check", "2")
        self.assertEqual(rc, 0, err)
        self.assertEqual([s["done"] for s in self.run_json()["tasks"]["T1"]["steps"]], [False, True])

    def test_text_cut_at_200(self):
        self.start()
        self.cli("feature", "update", "T1", "--now", "x" * 300, "--add", "y" * 300)
        t = self.run_json()["tasks"]["T1"]
        self.assertEqual((len(t["now"]), len(t["steps"][0]["text"])), (200, 200))

    def test_list_and_status(self):
        rc, out, err = self.cli("feature", "list")
        self.assertIn("| login | not started | 0/1 | orch-demo-login-lead | api |", out)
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
        self.assertEqual(self.cli("run", "close", "--status", "aborted")[0], 0)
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


class Leads(F):
    def setcfg(self, **kw):
        orch.write_json(self.proj / ".claude/orchestrator/config.json", kw)

    def test_every_feature_gets_a_lead_that_parents_its_agents(self):
        self.ok_init()
        run = self.run_json()
        specs = {a["name"]: a for a in run["team"]["agents"]}
        self.assertEqual(
            {s: f["lead"] for s, f in run["features"].items()}, {"login": "login-lead", "reports": "reports-lead"}
        )
        self.assertEqual((specs["api"]["parent"], specs["ui"]["parent"]), ("login-lead", "reports-lead"))
        self.assertEqual(specs["login-lead"]["extends"], "feature-lead")
        self.assertNotIn("owns", specs["login-lead"])
        lead = (self.proj / ".claude/agents/orch-demo-login-lead.md").read_text()
        self.assertIn("orch-demo-api", lead.split("You lead sub-agents")[1])
        self.assertIn('tools: "Agent', lead)
        self.assertEqual(run["hierarchy"], "nested")

    def test_agent_used_by_several_features_has_no_parent_and_derived_has_no_lead(self):
        team = TEAM + [{"name": "rev", "extends": "reviewer"}]
        tasks = TASKS + [
            {"id": "T3", "title": "Review a", "agent": "rev", "feature": "login", "depends_on": ["T1"], "acceptance": ["z"]},
            {"id": "T4", "title": "Review b", "agent": "rev", "feature": "reports", "depends_on": ["T2"], "acceptance": ["z"]},
        ]  # fmt: skip
        self.ok_init(tasks=tasks, team=team)
        specs = {a["name"]: a for a in self.run_json()["team"]["agents"]}
        self.assertNotIn("parent", {k: v for k, v in specs["rev"].items() if v})
        self.assertEqual(specs["api"]["parent"], "login-lead")

    def test_derived_features_get_no_lead(self):
        self.ok_init(features=None, tasks=[{k: v for k, v in t.items() if k != "feature"} for t in TASKS])
        run = self.run_json()
        self.assertEqual({f["lead"] for f in run["features"].values()}, {None})
        self.assertNotIn("api-lead", run["names"])

    def test_flat_mode_is_announced_everywhere(self):
        for kw, env in (({"max_depth": 1}, None), ({}, "1")):
            with self.subTest(kw=kw, env=env):
                self.setUp()
                old = os.environ.get("CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH")
                if env:
                    os.environ["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"] = env
                try:
                    self.setcfg(**kw)
                    out = self.ok_init()
                    self.assertIn("flat mode", out)
                    self.assertIn("needs 2", out)
                    run = self.run_json()
                    self.assertEqual(run["hierarchy"], "flat")
                    self.assertIn("needs 2", run["hierarchy_note"])
                    self.assertEqual({f["lead"] for f in run["features"].values()}, {None})
                    self.assertFalse((self.proj / ".claude/agents/orch-demo-login-lead.md").exists())
                    self.assertIn("Flat mode", self.cli("status")[1])
                    self.assertIn("flat mode", self.cli("doctor")[1])
                    start = self.cli("feature", "start", "login")[1]
                    self.assertIn("the main orchestrator runs this feature itself", start)
                    self.assertIn("needs 2", start)
                finally:
                    if old is None:
                        os.environ.pop("CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH", None)
                    else:
                        os.environ["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"] = old

    def test_leads_count_towards_max_agents(self):
        self.setcfg(max_agents=3)
        rc, out = self.cli("plan", "--check", self.fplan())[:2]
        self.assertEqual(rc, 1)
        self.assertIn("2 agents plus 2 feature orchestrators is above max_agents (3)", out)
        self.setcfg(max_agents=3, max_depth=1)  # flat: no leads, so it fits
        self.assertEqual(self.cli("plan", "--check", self.fplan())[0], 0)

    def test_feature_start_waits_for_dependencies_and_prints_the_launch(self):
        self.ok_init()
        rc, out, err = self.cli("feature", "start", "reports")
        self.assertEqual(rc, 1)
        self.assertIn("depends on login", err)
        rc, out, err = self.cli("feature", "start", "login")
        self.assertEqual(rc, 0, err)
        for want in ('subagent_type "orch-demo-login-lead"', "model sonnet", "agent label:", "plan file:",
                     "login.md", "- T1 Login API: agent orch-demo-api", "accepted when: x"):  # fmt: skip
            self.assertIn(want, out)
        self.assertEqual(self.listing()["login"]["status"], "in progress")
        self.start()
        self.done()
        self.assertEqual(self.cli("feature", "done", "login")[0], 0)
        self.assertEqual(self.cli("feature", "start", "reports")[0], 0)

    def test_feature_done_checks_tasks_and_verify(self):
        feats = [dict(FEATS[0], verify=[FAIL])]
        self.ok_init(features=feats, tasks=[TASKS[0]])
        rc, out, err = self.cli("feature", "done", "login")
        self.assertEqual(rc, 1)
        self.assertIn("still has tasks that can be done: T1", err)
        self.start()
        self.done()
        rc, out, err = self.cli("feature", "done", "login")
        self.assertEqual(rc, 1)
        self.assertIn("verify failed", err)
        self.assertEqual(self.run_json()["features"]["login"]["status"], "pending")
        feats[0]["verify"] = [PASS]
        orch.write_json(self.proj / "x", {})
        run = self.run_json()
        run["features"]["login"]["verify"] = [PASS]
        orch.write_json(self.proj / ".claude/orchestrator/runs/demo/run.json", run)
        rc, out, err = self.cli("feature", "done", "login")
        self.assertEqual((rc, out.strip()), (0, "login done"), err)
        self.assertEqual(self.listing()["login"]["status"], "done")
        self.assertEqual(self.cli("feature", "done", "login")[0], 1)

    def test_agent_whose_tasks_were_all_cut_is_not_done(self):
        self.assertEqual(orch.agents_shown([{"status": "skipped"}]), "skipped")
        self.assertEqual(orch.agents_shown([{"status": "skipped"}, {"status": "done"}]), "done")

    def test_feature_done_is_partial_when_a_task_was_cut(self):
        self.ok_init(tasks=[TASKS[0]], features=[FEATS[0]])
        run = self.run_json()
        run["tasks"]["T1"]["status"] = "skipped"
        orch.write_json(self.proj / ".claude/orchestrator/runs/demo/run.json", run)
        self.assertEqual(self.cli("feature", "done", "login")[0], 0)
        self.assertEqual(self.listing()["login"]["status"], "partial")

    def test_max_parallel_counts_working_agents_not_leads(self):
        self.setcfg(max_parallel=1)
        tasks = [TASKS[0], dict(TASKS[1], depends_on=[])]
        self.ok_init(tasks=tasks)
        self.start("T1")  # the two leads wait: only T1 counts
        rc, out, err = self.cli("task", "start", "T2")
        self.assertEqual(rc, 1)
        self.assertIn("wait for one to finish", err)
        self.done("T1")
        self.assertEqual(self.cli("task", "start", "T2")[0], 0)

    def test_old_plan_without_features_is_not_limited(self):
        self.setcfg(max_parallel=1, feature_plans=False)
        tasks = [{k: v for k, v in t.items() if k != "feature"} for t in (TASKS[0], dict(TASKS[1], depends_on=[]))]
        self.ok_init(features=None, tasks=tasks)
        self.start("T1")
        self.assertEqual(self.cli("task", "start", "T2")[0], 0)

    def done(self, tid="T1"):
        rc, out, err = self.cli("task", "done", tid, "--report", "-", stdin=json.dumps(dict(T.REPORT, task=tid)))
        self.assertEqual(rc, 0, err)

    def test_plan_files_of_this_run_only_are_ignored_for_ownership(self):
        self.ok_init()
        run = self.run_json()
        self.assertEqual(orch.outside_ownership(run, "T1", ["plans/notes.md", "plans/login.md"]), ["plans/notes.md"])


class Guards(F):
    LEAD, API, REP = "orch-demo-login-lead", "orch-demo-api", "orch-demo-reports-lead"

    def setUp(self):
        super().setUp()
        self.ok_init()

    def hook(self, payload):
        res = subprocess.run(
            [sys.executable, str(T.SCRIPT), "hook", "pretool"],
            input=json.dumps(dict(payload, cwd=str(self.proj))),
            capture_output=True,
            text=True,
            env=dict(os.environ),
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)["hookSpecificOutput"] if res.stdout.strip() else None

    def run_as(self, agent, cmd, **kw):
        return self.hook({"tool_name": "Bash", "agent_type": agent, "tool_input": {"command": cmd}, **kw})

    def orch(self, *args):
        return f'python3 "{T.SCRIPT}" ' + " ".join(args)

    def denied(self, agent, *args, **kw):
        out = self.run_as(agent, self.orch(*args), **kw)
        self.assertIsNotNone(out, args)
        self.assertEqual(out["permissionDecision"], "deny", args)
        return out["permissionDecisionReason"]

    def allowed(self, agent, *args, **kw):
        self.assertIsNone(self.run_as(agent, self.orch(*args), **kw), args)

    def test_lead_manages_only_its_own_feature(self):
        for args in (("task", "start", "T1"), ("task", "done", "T1"), ("task", "fail", "T1"), ("task", "retry", "T1"),
                     ("task", "skip", "T1"), ("feature", "update", "login", "--now", "x"),
                     ("feature", "update", "T1", "--now", "x"), ("backlog", "add", "later"), ("status",),
                     ("feature", "list"), ("run", "list")):  # fmt: skip
            self.allowed(self.LEAD, *args)
        for args in (("task", "start", "T2"), ("task", "done", "T2"), ("task", "add", "T9", "--title", "x", "--agent", "api"),
                     ("feature", "start", "login"), ("feature", "done", "login"), ("feature", "update", "reports"),
                     ("feature", "update", "T2", "--now", "x"), ("run", "close"), ("run", "extend")):  # fmt: skip
            self.denied(self.LEAD, *args)
        out = self.run_as(self.LEAD, f"bash -c '{self.orch('task', 'start', 'T2')}'")
        self.assertEqual(out["permissionDecision"], "deny")

    def test_agent_updates_only_its_own_tasks(self):
        for args in (("feature", "update", "T1", "--add", "a", "b"), ("status",), ("feature", "list"), ("run", "list")):
            self.allowed(self.API, *args)
        for args in (("feature", "update", "T2", "--now", "x"), ("feature", "update", "login", "--now", "x"),
                     ("task", "start", "T1"), ("task", "done", "T1"), ("feature", "start", "login"),
                     ("feature", "done", "login"), ("run", "close")):  # fmt: skip
            self.denied(self.API, *args)

    def test_main_session_is_not_limited(self):
        for args in (("task", "start", "T2"), ("feature", "done", "login"), ("run", "close")):
            self.assertIsNone(self.hook({"tool_name": "Bash", "tool_input": {"command": self.orch(*args)}}))

    def test_generated_plan_files_cannot_be_edited_by_agents(self):
        for tool, ti in (
            ("Write", {"file_path": str(self.proj / "plans/login.md")}),
            ("Edit", {"file_path": "plans/INDEX.md"}),
        ):
            out = self.hook({"tool_name": tool, "agent_type": self.API, "tool_input": ti})
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("feature update", out["permissionDecisionReason"])
        self.assertIsNone(
            self.hook({"tool_name": "Write", "agent_type": self.API, "tool_input": {"file_path": "backend/x.py"}})
        )
        out = self.run_as(self.API, "echo x >> plans/login.md")
        self.assertIn("feature update", out["permissionDecisionReason"])
        for cmd in ("cat plans/login.md", "cat plans/login.md 2>/dev/null", "cat plans/login.md 2>&1 | head"):
            self.assertIsNone(self.run_as(self.API, cmd), cmd)
        self.assertIsNotNone(self.run_as(self.API, "echo x 2>/dev/null > plans/login.md"))

    def test_pr_commands_do_not_crash_the_hook(self):
        # a crashed hook lets the command through, so the PR rules after it would be skipped
        for args in (("pr", "review", "T1", "--verdict", "approve"), ("pr", "open", "T1")):
            self.allowed(self.API, *args)
        self.assertFalse((self.proj / ".claude/orchestrator/hook_errors.log").exists())

    def test_fallback_identity_reads_the_agent_definition_first(self):
        tdir = Path(self.tmp.name) / "transcripts" / "sess"
        (tdir / "subagents").mkdir(parents=True)
        first = f'Your siblings: {self.LEAD}, {self.REP}. <agent-definition name="{self.API}">...'
        (tdir / "subagents" / "agent-abc.jsonl").write_text(json.dumps({"message": {"content": first}}) + "\n")
        extra = {"agent_id": "abc", "transcript_path": str(tdir) + ".jsonl"}
        self.denied("general-purpose", "task", "start", "T1", **extra)  # an agent, not the lead
        self.allowed("general-purpose", "feature", "update", "T1", **extra)
        run = self.run_json()
        self.assertEqual(orch.named_in(tdir / "subagents" / "agent-abc.jsonl", run), "api")
        # the dashboard looks actions up by the generated name, also for a stand-in
        events = orch.run_events(orch.Ctx(str(self.proj)), run["id"])
        self.assertEqual({e["agent"] for e in events if e["event"] == "tool"}, {self.API})

    def launch(self, caller, kind, prompt="do T1"):
        ti = {"subagent_type": kind, "prompt": prompt}
        return self.hook({"tool_name": "Agent", "agent_type": caller, "tool_input": ti})

    def test_lead_launches_only_its_own_identified_agents(self):
        definition = '<agent-definition name="%s">\nrules\n</agent-definition>\nTASK'
        self.assertIsNone(self.launch(self.LEAD, self.API))
        self.assertIsNone(self.launch(self.LEAD, "general-purpose", definition % self.API))
        for kind, prompt in (
            ("general-purpose", f"You are {self.API}, do T1"),  # summarized: its file limits would not apply
            ("general-purpose", definition % "orch-demo-ui"),
            ("orch-demo-ui", "do T2"),
            ("Explore", "look around"),
        ):
            out = self.launch(self.LEAD, kind, prompt)
            self.assertEqual((out or {}).get("permissionDecision"), "deny", (kind, prompt))
            self.assertIn("agent prompt NAME", out["permissionDecisionReason"])
        self.assertIsNone(self.launch(self.API, "Explore"))
        self.assertIsNone(self.hook({"tool_name": "Agent", "tool_input": {"subagent_type": "Explore", "prompt": "x"}}))


if __name__ == "__main__":
    unittest.main()
