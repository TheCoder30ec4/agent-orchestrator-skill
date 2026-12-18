"""The feature dashboard (docs/design/feature-plans.md section 3): one section per feature, in a fixed order."""

import json
import re
import sys
import time
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
from test_features import FEATS, TASKS, TEAM, F  # noqa: E402

EVIL = "<img src=x onerror=alert(1)>\"'&"
SAFE = "&lt;img src=x onerror=alert(1)&gt;&quot;&#x27;&amp;"
TWO = [
    dict(TASKS[0], id="T1", title="Login API"),
    dict(TASKS[0], id="T3", title="Login form", agent="ui", feature="login"),
    dict(TASKS[1], id="T2", agent="docs", depends_on=["T1"]),
]
TEAM2 = TEAM + [{"name": "docs", "extends": "docs", "owns": ["docs/**"]}, {"name": "rev", "extends": "reviewer"}]


class Design(F):
    def setUp(self):
        super().setUp()
        self.html = self.proj / ".claude/orchestrator/dashboard.html"

    def page(self, **kw):
        if not self.html.exists():
            kw.setdefault("team", TEAM2)
            self.ok_init(**kw)
        return self.html.read_text()

    def edit(self, fn):
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        run = json.loads(p.read_text())
        fn(run)
        p.write_text(json.dumps(run))
        self.assertEqual(self.cli("dashboard")[0], 0)
        return self.html.read_text()

    def section(self, page, slug):
        return re.search(rf'<section class="feature" id="{slug}".*?</section>', page, re.S).group(0)


class Sections(Design):
    def test_three_layers_in_a_fixed_order(self):
        sec = self.section(self.page(), "login")
        order = [sec.index(x) for x in ("<h2", "<h3>Agents</h3>", "<details", "<h3>Plan</h3>", "plans/login.md")]
        self.assertEqual(order, sorted(order))
        self.assertIn("status", sec)
        self.assertIn("0/1 tasks done", sec)
        self.assertIn("login-lead", sec)  # its orchestrator

    def test_two_features_two_agents_in_one(self):
        page = self.page(tasks=TWO, features=FEATS)
        login, reports = self.section(page, "login"), self.section(page, "reports")
        self.assertEqual(login.count("<details"), 2)
        self.assertEqual(reports.count("<details"), 1)
        self.assertIn('href="#login"', page)
        self.assertIn('href="#reports"', page)
        keys = re.findall(r'<details data-key="([^"]+)"', page)
        self.assertEqual(len(keys), len(set(keys)), keys)
        self.assertIn("demo/login/api", keys)
        self.assertIn("demo/login/ui", keys)

    def test_an_agent_in_two_features_gets_two_keys(self):
        tasks = TWO + [dict(TASKS[0], id="T4", title="Look", agent="rev", feature="login", depends_on=["T1"])]
        tasks.append(dict(TASKS[0], id="T5", title="Look again", agent="rev", feature="reports", depends_on=["T1"]))
        page = self.page(tasks=tasks)
        self.assertEqual(len(re.findall(r'data-key="demo/(?:login|reports)/rev"', page)), 2)

    def test_every_field_of_an_open_agent(self):
        self.page(tasks=TWO)
        self.start("T1")

        def fill(run):
            t = run["tasks"]["T1"]
            t.update(
                now="Writing the route",
                now_ts=1_700_000_000,
                steps=[{"text": "Add route", "done": True}, {"text": "Test it", "done": False}],
            )
            t["verification"] = {"commands": ["x"], "results": [{}]}
            t["due_ts"] = time.time() + 600

        sec = self.section(self.edit(fill), "login")
        row = re.search(r'<details data-key="demo/login/api">.*?</details>', sec, re.S).group(0)
        for want in ("T1 Login API", "Writing the route at", "last action", "[x]", "[ ]", "Add route", "Test it", "time",
                     "of ", "model", "tokens", "backend/**", "checks", "ran, 1 passed", "Backend", "in progress"):  # fmt: skip
            self.assertIn(want, row)

    def test_blocked_and_awaiting_check(self):
        self.page(tasks=TWO)
        self.start("T1")
        self.start("T3")

        def mark(run):
            run["tasks"]["T1"]["claim"] = "blocked"
            run["tasks"]["T3"]["claim"] = "done"

        page = self.edit(mark)
        sec = self.section(page, "login")
        self.assertIn('<span class="bad">blocked</span>', sec)
        self.assertIn("in progress, awaiting check", sec)
        self.assertIn("Problems", page)
        self.assertIn("T1: blocked", page)
        self.assertIn("feature login: blocked", page)

    def test_hostile_text_is_escaped_everywhere(self):
        self.page(tasks=TWO)
        self.start("T1")

        def bad(run):
            f = run["features"]["login"]
            f.update(title=EVIL, goal=EVIL, now=EVIL, scope=[EVIL], risks=[EVIL], non_goals=[EVIL], acceptance=[EVIL])
            t = run["tasks"]["T1"]
            t.update(now=EVIL, steps=[{"text": EVIL, "done": False}], title=EVIL, unverified=EVIL)
            for a in run["team"]["agents"]:
                a.update(role=EVIL, owns=[EVIL + "/**"])
            run["hierarchy"], run["hierarchy_note"] = "flat", EVIL

        page = self.edit(bad)
        self.assertNotIn("<img", page)
        self.assertNotIn("onerror=alert(1)>", page)
        self.assertGreater(page.count(SAFE), 12)

    def test_hostile_slug_never_becomes_an_attribute(self):
        self.page(tasks=TWO)
        evil = '"><script>x</script>'

        def bad(run):
            run["features"][evil] = run["features"].pop("login")
            run["feature_order"] = [evil, "reports"]
            for t in run["tasks"].values():
                if t.get("feature") == "login":
                    t["feature"] = evil

        page = self.edit(bad)
        self.assertNotIn("<script>x", page)
        self.assertIn('id="feature-1"', page)

    def test_flat_mode_is_announced_with_its_reason(self):
        self.page()

        def flat(run):
            run.update(hierarchy="flat", hierarchy_note="max_depth is 1")
            for f in run["features"].values():
                f["lead"] = None

        page = self.edit(flat)
        self.assertIn("flat mode, no feature orchestrators: max_depth is 1", page)
        self.assertIn("the main orchestrator runs this feature", self.section(page, "login"))

    def test_old_run_without_the_new_keys(self):
        self.page()

        def old(run):
            for k in ("features", "feature_order", "hierarchy", "hierarchy_note"):
                run.pop(k, None)
            for t in run["tasks"].values():
                for k in ("feature", "steps", "claim", "now", "now_ts"):
                    t.pop(k, None)

        page = self.edit(old)
        self.assertNotIn('class="feature"', page)
        self.assertNotIn("<details", page)
        self.assertIn("All tasks", page)
        self.assertIn("Login API", page)
        self.assertNotIn("Problems", page)

    def test_missing_plan_file_is_said_and_the_page_holds(self):
        self.page()
        (self.proj / "plans/login.md").unlink()
        page = self.edit(lambda r: None)
        sec = self.section(page, "login")
        self.assertIn("plan file missing:", sec)
        self.assertIn("plans/login.md", sec)
        self.assertIn("Users sign in", sec)
        self.assertNotIn("plan file missing", self.section(page, "reports"))

    def test_the_page_makes_no_network_request(self):
        self.page()
        page = self.edit(lambda r: None)
        self.assertNotRegex(page, r"https?://")
        self.assertNotIn("@import", page)
        self.assertNotRegex(page, r"\bsrc\s*=")
        self.assertNotRegex(page, r"url\(")
        self.assertNotRegex(page, r"<link\b")

    def test_agent_rows_survive_a_refresh_in_the_page_script(self):
        page = self.page()
        for want in ("sessionStorage", "toggle", "scrollTo", "details[data-key]", "try {"):
            self.assertIn(want, page)
        self.assertGreaterEqual(page.count("catch"), 3)  # every storage call is guarded

    def test_states_not_started_and_finished(self):
        page = self.page()
        self.assertIn("not started", self.section(page, "login"))

        def finish(run):
            for t in run["tasks"].values():
                t["status"] = "done"
            for f in run["features"].values():
                f["status"] = "partial"
            run["tasks"]["T2"]["status"] = "skipped"

        page = self.edit(finish)
        self.assertIn('<span class="warn">partial</span>', page)
        self.assertIn('<span class="ok">done</span>', self.section(page, "login"))

    def test_numbers_unavailable_are_said(self):
        page = self.page()
        self.assertIn("unavailable", page)
        self.assertIn("Session limit", page)


if __name__ == "__main__":
    unittest.main()
