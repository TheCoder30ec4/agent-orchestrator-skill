"""Unit tests for orch.py (stdlib unittest).  Run: python3 -m unittest discover tests"""

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugin" / "skills" / "orchestrate" / "scripts" / "orch.py"
sys.path.insert(0, str(SCRIPT.parent))
import orch  # noqa: E402

TEAM = [
    {"name": "architect", "extends": "architect", "owns": ["contracts/**"]},
    {"name": "api", "extends": "backend", "owns": ["backend/**"], "depends_on": ["architect"], "group": "Backend"},
    {"name": "ui", "extends": "frontend", "owns": ["frontend/**"], "depends_on": ["architect"]},
]
TASKS = [
    {"id": "T1", "title": "Contracts", "agent": "architect", "acceptance": ["valid"]},
    {"id": "T2", "title": "API", "agent": "api", "depends_on": ["T1"], "acceptance": ["tests"], "verify": ["echo ok"]},
    {"id": "T3", "title": "UI", "agent": "ui", "depends_on": ["T1"], "acceptance": ["build"], "verify": ["echo ok"]},
    {"id": "T4", "title": "Integrate", "agent": "orchestrator", "depends_on": ["T2", "T3"], "acceptance": ["e2e"]},
]
REPORT = {
    "status": "done",
    "task": "T1",
    "completed": ["c"],
    "files_changed": ["contracts/a.yaml"],
    "dependencies": [],
    "issues": [],
    "remaining": [],
    "validation": [],
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = Path(self.tmp.name) / "proj"
        self.cfg = Path(self.tmp.name) / "cfg"
        self.proj.mkdir()
        self.cfg.mkdir()
        self.env = {
            "ORCH_PROJECT_DIR": str(self.proj),
            "CLAUDE_CONFIG_DIR": str(self.cfg),
            "ORCH_NO_USAGE": "1",
        }  # never call the real `claude` from tests
        self._old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def cli(self, *args, stdin=None):
        """Run in-process; returns (rc, stdout, stderr)."""
        o, e = io.StringIO(), io.StringIO()
        old_stdin = sys.stdin
        sys.stdin = io.StringIO(stdin or "")
        try:
            with redirect_stdout(o), redirect_stderr(e):
                rc = orch.main(list(args))
        finally:
            sys.stdin = old_stdin
        return rc, o.getvalue(), e.getvalue()

    def plan_file(self, team=TEAM, tasks=TASKS):
        p = self.proj / "plan.md"
        p.write_text(
            "# Plan\n\n```json orch-plan\n"
            + json.dumps({"title": "Demo", "team": {"agents": team}, "tasks": tasks})
            + "\n```\n"
        )
        return str(p)

    def init_run(self, **kw):
        rc, out, err = self.cli("run", "init", "--from-plan", self.plan_file(**kw), "--id", "demo")
        self.assertEqual(rc, 0, err)
        return out


class FrontmatterTests(Base):
    def test_parse_existing_style_agent(self):
        text = (
            '---\nname: tester\ndescription: "Line one.\\nLine two with \\"quotes\\""\n'
            "model: haiku\ncolor: blue\ntools:\n  - Read\n  - Bash\nnotes: >\n  folded\n  text\n---\nBody"
        )
        fm, body = orch.parse_frontmatter(text)
        self.assertEqual(fm["description"], 'Line one.\nLine two with "quotes"')
        self.assertEqual(fm["tools"], ["Read", "Bash"])
        self.assertEqual(fm["notes"], "folded text")
        self.assertEqual(body, "Body")

    def test_roundtrip_dump(self):
        fm = {"name": "a", "description": 'x: "y"', "tools": ["Read", "Bash(git *)"], "maxTurns": 5}
        parsed, _ = orch.parse_frontmatter(orch.dump_frontmatter(fm) + "\nbody")
        self.assertEqual(parsed["description"], 'x: "y"')
        self.assertEqual(orch.tool_list(parsed["tools"]), ["Read", "Bash(git *)"])
        self.assertEqual(parsed["maxTurns"], 5)

    def test_missing_frontmatter(self):
        with self.assertRaises(orch.OrchError):
            orch.parse_frontmatter("no frontmatter")

    def test_validate_frontmatter_errors(self):
        errs, warns = orch.validate_frontmatter(
            {
                "name": "bad name",
                "model": "gpt-4",
                "permissionMode": "bypassPermissions",
                "tools": "Read, Wrte",
                "effort": "huge",
                "maxTurns": 0,
            }
        )
        joined = " ".join(errs)
        for needle in ("invalid name", "model", "bypassPermissions", "effort", "maxTurns", "description"):
            self.assertIn(needle, joined)
        self.assertTrue(any("Wrte" in w for w in warns))

    def test_mcp_and_scoped_tools_ok(self):
        errs, warns = orch.validate_frontmatter(
            {
                "name": "ok",
                "description": "a sufficiently long description of the agent",
                "tools": "mcp__github__search, Bash(npm test *), Agent(worker)",
            }
        )
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])


class FactoryTests(Base):
    def test_create_validate_and_no_overwrite(self):
        spec = json.dumps({"name": "csv-reporter", "extends": "generalist", "owns": ["report.py"]})
        rc, out, err = self.cli("agent", "create", "--scope", "project", "--spec", "-", stdin=spec)
        self.assertEqual(rc, 0, err)
        path = self.proj / ".claude" / "agents" / "csv-reporter.md"
        self.assertTrue(path.exists())
        rc, out, _ = self.cli("agent", "validate", str(path))
        self.assertEqual(rc, 0, out)
        # second create without --force refuses; with --force regenerates
        rc, _, err = self.cli("agent", "create", "--scope", "project", "--spec", "-", stdin=spec)
        self.assertEqual(rc, 1)
        self.assertIn("--force", err)
        rc, _, _ = self.cli("agent", "create", "--scope", "project", "--force", "--spec", "-", stdin=spec)
        self.assertEqual(rc, 0)

    def test_never_overwrites_handwritten_agent(self):
        d = self.proj / ".claude" / "agents"
        d.mkdir(parents=True)
        (d / "mine.md").write_text("---\nname: mine\ndescription: hand written agent here\n---\nhi")
        spec = json.dumps({"name": "mine", "extends": "generalist"})
        rc, _, err = self.cli("agent", "create", "--scope", "project", "--force", "--spec", "-", stdin=spec)
        self.assertEqual(rc, 1)
        self.assertIn("not generated", err)
        self.assertIn("hand written", (d / "mine.md").read_text())

    def test_user_scope_goes_to_config_dir(self):
        spec = json.dumps({"name": "reviewer", "extends": "security"})
        rc, _, err = self.cli("agent", "create", "--scope", "user", "--spec", "-", stdin=spec)
        self.assertEqual(rc, 0, err)
        self.assertTrue((self.cfg / "agents" / "reviewer.md").exists())
        self.assertIn("reviewer", json.loads((self.cfg / "orchestrator" / "registry.json").read_text())["agents"])

    def test_invalid_spec_writes_nothing(self):
        specs = json.dumps(
            {
                "agents": [
                    {"name": "good", "extends": "generalist"},
                    {
                        "name": "bad",
                        "description": "x",
                        "objective": "y",
                        "responsibilities": [],
                        "outputs": ["o"],
                        "validation": ["v"],
                    },
                ]
            }
        )
        rc, _, err = self.cli("agent", "create", "--scope", "project", "--spec", "-", stdin=specs)
        self.assertEqual(rc, 1)
        self.assertIn("responsibilities", err)
        self.assertFalse((self.proj / ".claude" / "agents" / "good.md").exists())

    def test_unknown_role_and_owns_conflict(self):
        with self.assertRaises(orch.OrchError):
            orch.resolve_spec(orch.Ctx(), {"name": "x", "extends": "nope"})
        e, _ = orch.validate_spec(
            dict(
                orch.resolve_spec(orch.Ctx(), {"name": "x", "extends": "generalist"}),
                owns=["a/**"],
                must_not_modify=["a/**"],
            ),
            {},
        )
        self.assertTrue(any("both contain" in x for x in e))

    def test_vague_lint(self):
        _, w = orch.validate_spec(
            {
                "name": "v",
                "description": "Helps with various things",
                "objective": "do stuff",
                "responsibilities": ["etc"],
                "outputs": ["o"],
                "validation": ["v"],
            },
            {},
        )
        self.assertTrue(any("vague" in x for x in w))

    def test_parent_adds_agent_tool_and_depth_limit(self):
        ctx = orch.Ctx()
        specs = [{"name": "lead", "extends": "backend"}, {"name": "worker", "extends": "backend", "parent": "lead"}]
        created, _, names = orch.create_agents(ctx, specs, "run", "r1")
        lead = (self.proj / ".claude" / "agents" / "orch-r1-lead.md").read_text()
        fm, body = orch.parse_frontmatter(lead)
        self.assertIn("Agent", orch.tool_list(fm["tools"]))
        self.assertIn("orch-r1-worker", body)
        deep = [
            {"name": "a", "extends": "backend"},
            {"name": "b", "extends": "backend", "parent": "a"},
            {"name": "c", "extends": "backend", "parent": "b"},
        ]
        with self.assertRaises(orch.OrchError) as cm:
            orch.create_agents(ctx, deep, "run", "r2")
        self.assertIn("max_depth", str(cm.exception))

    def test_max_agents(self):
        ctx = orch.Ctx()
        ctx.cfg["max_agents"] = 2
        with self.assertRaises(orch.OrchError):
            orch.create_agents(ctx, [{"name": f"a{i}", "extends": "generalist"} for i in range(3)], "run", "r")


class PlanTests(Base):
    def analyze(self, tasks, owns=None, cfg=None):
        owns = owns or {"architect": ["contracts/**"], "api": ["backend/**"], "ui": ["frontend/**"]}
        return orch.analyze_plan(tasks, owns, cfg or {"max_parallel": 5})

    def test_waves_and_critical_path(self):
        an = self.analyze(TASKS)
        self.assertEqual(an["errors"], [])
        self.assertEqual(an["waves"], [["T1"], ["T2", "T3"], ["T4"]])
        self.assertEqual(an["critical_path"][0], "T1")
        self.assertEqual(an["critical_path"][-1], "T4")

    def test_cycle_unknown_dup(self):
        cyc = [
            {"id": "A", "title": "a", "agent": "api", "depends_on": ["B"]},
            {"id": "B", "title": "b", "agent": "api", "depends_on": ["A"]},
        ]
        self.assertTrue(any("cycle" in e for e in self.analyze(cyc)["errors"]))
        unk = [{"id": "A", "title": "a", "agent": "ghost", "depends_on": ["Z"]}]
        errs = self.analyze(unk)["errors"]
        self.assertTrue(any("ghost" in e for e in errs))
        self.assertTrue(any("Z" in e for e in errs))
        dup = [{"id": "A", "title": "Build API", "agent": "api"}, {"id": "B", "title": "build  api!", "agent": "api"}]
        self.assertTrue(any("duplicate" in e for e in self.analyze(dup)["errors"]))

    def test_parallel_ownership_conflict(self):
        tasks = [
            {"id": "A", "title": "a", "agent": "api"},
            {"id": "B", "title": "b", "agent": "ui", "owns": ["backend/models/**"]},
        ]
        self.assertTrue(any("parallel" in e for e in self.analyze(tasks)["errors"]))
        tasks[1]["depends_on"] = ["A"]  # serializing resolves it
        self.assertEqual(self.analyze(tasks)["errors"], [])

    def test_max_parallel_splits_waves(self):
        owns = {f"a{i}": [f"d{i}/**"] for i in range(5)}
        tasks = [{"id": f"T{i}", "title": f"t{i}", "agent": f"a{i}"} for i in range(5)]
        an = orch.analyze_plan(tasks, owns, {"max_parallel": 2})
        self.assertEqual([len(w) for w in an["waves"]], [2, 2, 1])

    def test_glob_overlap(self):
        self.assertTrue(orch.globs_overlap("src/**", "src/api/**"))
        self.assertFalse(orch.globs_overlap("frontend/**", "backend/**"))
        self.assertTrue(orch.globs_overlap("README.md", "*.md"))
        self.assertFalse(orch.globs_overlap("README.md", "docs/**"))

    def test_plan_check_cli(self):
        rc, out, err = self.cli("plan", "--check", self.plan_file())
        self.assertEqual(rc, 0, err)
        self.assertIn("Wave 2: T2, T3  (parallel)", out)
        self.assertIn("Backend [group]", out)
        rc, out, _ = self.cli("plan", "--check", self.plan_file(tasks=TASKS + [TASKS[0]]))
        self.assertEqual(rc, 1)


class RunTests(Base):
    def test_full_lifecycle_and_resume_semantics(self):
        out = self.init_run()
        self.assertIn('subagent_type "orch-demo-api"', out)
        self.assertEqual(self.cli("task", "start", "T2")[0], 1)  # deps not done
        self.assertEqual(self.cli("task", "start", "T1")[0], 0)
        rc, out, _ = self.cli(
            "task", "done", "T1", "--report", "-", stdin="text\n```ORCH_REPORT\n" + json.dumps(REPORT) + "\n```\n"
        )
        self.assertEqual(rc, 0)
        self.assertIn("ready now: T2, T3", out)
        rc, _, err = self.cli("task", "start", "T1")  # never re-run done work
        self.assertEqual(rc, 1)
        self.assertIn("already done", err)
        # simulate interruption: T2 in progress, new process sees it
        self.cli("task", "start", "T2")
        rc, out, _ = self.cli("status", "--json")
        st = json.loads(out)
        self.assertEqual(st["tasks"]["T1"], "done")
        self.assertEqual(st["tasks"]["T2"], "in_progress")
        self.assertEqual(st["tasks"]["T3"], "ready")
        # session hook announces the unfinished run
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "hook", "session"],
            input="{}",
            capture_output=True,
            text=True,
            env={**os.environ, **self.env},
        )
        self.assertIn("T2", json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"])
        rc, out, _ = self.cli("run", "close", "--status", "aborted")
        self.assertEqual(rc, 0)
        self.assertFalse((self.proj / ".claude" / "agents" / "orch-demo-api.md").exists())
        self.assertTrue((self.proj / ".claude" / "orchestrator" / "runs" / "demo" / "report.md").exists())

    def test_retry_limit(self):
        self.init_run()
        for _ in range(3):  # max_retries=2 -> 3 attempts
            self.assertEqual(self.cli("task", "start", "T1")[0], 0)
            self.cli("task", "fail", "T1", "--reason", "boom")
            self.cli("task", "retry", "T1", "--reason", "again")
        rc, _, err = self.cli("task", "start", "T1")
        self.assertEqual(rc, 1)
        self.assertIn("max attempts", err)

    def test_report_ownership_and_missing_fields(self):
        self.init_run()
        self.cli("task", "start", "T1")
        bad = dict(REPORT, files_changed=["backend/hack.py"])
        del bad["issues"]
        rc, out, _ = self.cli("task", "done", "T1", "--report", "-", stdin=json.dumps(bad))
        self.assertEqual(rc, 0)
        self.assertIn("missing fields: issues", out)
        self.assertIn("outside architect's ownership", out)

    def test_task_add_rejects_duplicates(self):
        self.init_run()
        self.assertEqual(self.cli("task", "add", "T9", "--title", "contracts", "--agent", "api")[0], 1)
        self.assertEqual(
            self.cli(
                "task",
                "add",
                "T9",
                "--title",
                "Fix UI mismatch",
                "--agent",
                "ui",
                "--depends-on",
                "T3",
                "--blocker",
                "ui calls a missing field",
            )[0],
            0,
        )

    def test_second_active_run_blocked(self):
        self.init_run()
        rc, _, err = self.cli("run", "init", "--from-plan", self.plan_file(), "--id", "other")
        self.assertEqual(rc, 1)
        self.assertIn("still active", err)

    def test_promote_and_stats(self):
        self.init_run()
        self.cli("task", "start", "T1")
        self.cli("task", "fail", "T1")
        self.cli("task", "retry", "T1")
        self.cli("task", "start", "T1")
        self.cli("task", "fail", "T1")
        rc, out, _ = self.cli("stats")
        self.assertIn("Repeatedly failing roles", out)
        rc, out, err = self.cli("agent", "promote", "orch-demo-api", "--to", "user", "--as", "api-dev")
        self.assertEqual(rc, 0, err)
        self.assertTrue((self.cfg / "agents" / "api-dev.md").exists())

    def test_lessons(self):
        self.cli("lessons", "add", "--tag", "web", "contracts", "first")
        rc, out, _ = self.cli("lessons", "list", "--tag", "web")
        self.assertIn("contracts first", out)

    def test_free_text_after_an_option(self):
        a = orch.parse_args(["agent", "remove", "--scope", "user", "x", "y"])
        self.assertEqual(a.names, ["x", "y"])
        for bad in (["lessons", "add", "--nope", "x"], ["status", "extra"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                orch.parse_args(bad)


class HookTests(Base):
    def hook(self, event, payload, extra_env=None):
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "hook", event],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env={**os.environ, **self.env, **(extra_env or {})},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)["hookSpecificOutput"] if res.stdout.strip() else None

    def test_plan_mode_injection(self):
        out = self.hook("prompt", {"permission_mode": "plan", "prompt": "build a SaaS"})
        self.assertIn("orchestrate", out["additionalContext"])
        self.assertIsNone(self.hook("prompt", {"permission_mode": "default", "prompt": "fix typo"}))
        nudge = self.hook(
            "prompt",
            {"permission_mode": "default", "prompt": "Build a task app with auth, a database, a React UI and Docker"},
        )
        self.assertIn("sizing step", nudge["additionalContext"])
        self.assertIsNone(
            self.hook("prompt", {"permission_mode": "default", "prompt": "/help me build an app with many parts now"})
        )
        self.assertIsNone(self.hook("prompt", {"permission_mode": "plan", "prompt": "x [no-orchestrate]"}))

    def test_ownership_enforcement(self):
        self.init_run()
        base = {"tool_name": "Write", "agent_type": "orch-demo-api", "cwd": str(self.proj)}
        deny = self.hook("pretool", dict(base, tool_input={"file_path": "frontend/x.js"}))
        self.assertEqual(deny["permissionDecision"], "deny")
        self.assertIsNone(self.hook("pretool", dict(base, tool_input={"file_path": "backend/x.py"})))
        abs_ok = str(self.proj / "backend" / "y.py")
        self.assertIsNone(self.hook("pretool", dict(base, tool_input={"file_path": abs_ok})))
        scratch = Path(self.tmp.name) / "scratch"
        self.assertIsNone(
            self.hook(
                "pretool", dict(base, scratchpad_dir=str(scratch), tool_input={"file_path": str(scratch / "t.txt")})
            )
        )
        outside = self.hook("pretool", dict(base, tool_input={"file_path": str(Path(self.tmp.name) / "x")}))
        self.assertEqual(outside["permissionDecision"], "deny")
        # main session and foreign agents are not restricted
        self.assertIsNone(
            self.hook(
                "pretool", {"tool_name": "Write", "cwd": str(self.proj), "tool_input": {"file_path": "frontend/x.js"}}
            )
        )
        self.assertIsNone(
            self.hook("pretool", dict(base, agent_type="Explore", tool_input={"file_path": "frontend/x.js"}))
        )
        events = (self.proj / ".claude/orchestrator/runs/demo/events.jsonl").read_text()
        self.assertIn("ownership_denied", events)

    def test_fallback_general_purpose_identified(self):
        self.init_run()
        tdir = Path(self.tmp.name) / "transcripts" / "sess"
        (tdir / "subagents").mkdir(parents=True)
        (tdir / "subagents" / "agent-abc.jsonl").write_text(
            json.dumps({"message": {"content": '<agent-definition name="orch-demo-ui">...'}}) + "\n"
        )
        base = {
            "tool_name": "Write",
            "agent_type": "general-purpose",
            "agent_id": "abc",
            "transcript_path": str(tdir) + ".jsonl",
            "cwd": str(self.proj),
        }
        deny = self.hook("pretool", dict(base, tool_input={"file_path": "backend/x.py"}))
        self.assertEqual(deny["permissionDecision"], "deny")
        self.assertIsNone(self.hook("pretool", dict(base, tool_input={"file_path": "frontend/x.js"})))
        other = dict(base, agent_id="zzz")  # unrelated general-purpose agent: unrestricted
        self.assertIsNone(self.hook("pretool", dict(other, tool_input={"file_path": "backend/x.py"})))

    def test_core_protection(self):
        target = SCRIPT.parent.parent / "SKILL.md"
        out = self.hook(
            "pretool", {"tool_name": "Edit", "cwd": str(self.proj), "tool_input": {"file_path": str(target)}}
        )
        self.assertEqual(out["permissionDecision"], "ask")

    def test_subagent_logging(self):
        self.init_run()
        self.hook("subagent", {"hook_event_name": "SubagentStart", "agent_id": "a1", "agent_type": "orch-demo-api"})
        self.hook("subagent", {"hook_event_name": "SubagentStop", "agent_id": "a1", "agent_type": "orch-demo-api"})
        rc, out, _ = self.cli("status")
        self.assertIn("1 started, 1 finished", out)

    def test_hooks_never_crash(self):
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "hook", "pretool"],
            input="not json",
            capture_output=True,
            text=True,
            env={**os.environ, **self.env},
        )
        self.assertEqual(res.returncode, 0)
        (self.proj / ".claude/orchestrator").mkdir(parents=True)
        (self.proj / ".claude/orchestrator/active").write_text("ghost\n")
        self.assertIsNone(self.hook("session", {}))
        self.assertIsNone(
            self.hook("pretool", {"tool_name": "Write", "agent_type": "x", "tool_input": {"file_path": "a"}})
        )


class EnvTests(Base):
    def test_env_json(self):
        rc, out, _ = self.cli("env", "--json")
        self.assertEqual(rc, 0)
        info = json.loads(out)
        self.assertIn("capabilities", info)
        self.assertEqual(info["config"]["max_retries"], 2)

    def test_config_override(self):
        d = self.proj / ".claude" / "orchestrator"
        d.mkdir(parents=True)
        (d / "config.json").write_text('{"max_agents": 3}')
        self.assertEqual(orch.Ctx().cfg["max_agents"], 3)


class PackagingTests(unittest.TestCase):
    def test_hooks_json_points_at_script(self):
        hooks = json.loads((ROOT / "plugin/hooks/hooks.json").read_text())["hooks"]
        for ev in ("UserPromptSubmit", "SessionStart", "PreToolUse", "SubagentStart", "SubagentStop"):
            cmd = hooks[ev][0]["hooks"][0]["command"]
            self.assertIn("skills/orchestrate/scripts/orch.py", cmd)
        self.assertTrue(SCRIPT.exists())

    def test_seed_roles_are_valid_specs(self):
        roles = json.loads((SCRIPT.parent.parent / "templates/roles.json").read_text())
        for name, spec in roles.items():
            errs, _ = orch.validate_spec(dict(spec, name=name), {})
            self.assertEqual(errs, [], name)

    def test_skill_md_size(self):
        text = (SCRIPT.parent.parent / "SKILL.md").read_text()
        fm, _ = orch.parse_frontmatter(text)
        self.assertEqual(fm["name"], "orchestrate")
        self.assertLess(len(fm["description"]), 1536)
        self.assertLess(len(text.splitlines()), 500)


class RoutingAndBudgetTests(Base):
    def sized(self, *sizes_models):
        tasks = [dict(t) for t in TASKS]
        for t, (size, model) in zip(tasks, sizes_models):
            t.update(size=size, model=model)
        return tasks

    def limits(self, used, ts=None, resets_in=3600):
        orch.write_json(
            self.cfg / "orchestrator" / "limits.json",
            {
                "ts": ts or time.time(),
                "five_hour": {"used_percentage": used, "resets_at": int(time.time()) + resets_in},
            },
        )

    def test_statusline_records_limits(self):
        payload = {
            "cwd": str(self.proj),
            "model": {"display_name": "Opus"},
            "rate_limits": {"five_hour": {"used_percentage": 42.4, "resets_at": 4102444800}},
        }
        rc, out, _ = self.cli("hook", "statusline", stdin=json.dumps(payload))
        self.assertEqual(rc, 0)
        self.assertIn("5h 42% used", out)
        saved = json.loads((self.cfg / "orchestrator" / "limits.json").read_text())
        self.assertEqual(saved["five_hour"]["used_percentage"], 42.4)

    def test_plan_rejects_oversized_and_bad_fields(self):
        orch.write_json(
            self.proj / ".claude" / "orchestrator" / "config.json", {"budget": {"size_pct": {"S": 3, "M": 8, "L": 90}}}
        )
        rc, out, _ = self.cli("plan", "--check", self.plan_file(tasks=self.sized(("L", "opus"))))
        self.assertEqual(rc, 1)
        self.assertIn("split it", out)
        rc, out, _ = self.cli("plan", "--check", self.plan_file(tasks=self.sized(("XL", "gpt"))))
        self.assertIn("size must be", out)
        self.assertIn("model must be", out)

    def test_unsized_plan_has_no_budget_output(self):
        rc, out, _ = self.cli("plan", "--check", self.plan_file(), "--left", "1")
        self.assertEqual(rc, 0)
        self.init_run()
        self.assertEqual(self.cli("task", "start", "T1", "--left", "0")[0], 0)

    def test_task_start_gate_and_force(self):
        self.init_run(tasks=self.sized(("M", "sonnet")))
        rc, _, err = self.cli("task", "start", "T1", "--left", "20")  # 8% needed, 5% free
        self.assertEqual(rc, 1)
        self.assertIn("cut", err)
        self.cli("run", "extend", "--left", "100")
        rc, out, err = self.cli("task", "start", "T1", "--left", "20", "--force")
        self.assertEqual(rc, 0, err)
        self.assertIn("model: sonnet", out)

    def test_stale_usage_never_blocks(self):
        self.init_run(tasks=self.sized(("M", "sonnet")))
        self.limits(99, ts=time.time() - 7200)
        self.assertEqual(self.cli("task", "start", "T1")[0], 0)

    def test_model_escalates_on_third_attempt(self):
        self.init_run(tasks=self.sized(("S", "haiku")))
        seen = []
        for _ in range(3):
            rc, out, err = self.cli("task", "start", "T1")
            self.assertEqual(rc, 0, err)
            seen.append(out.split("model: ")[1].split()[0])
            self.cli("task", "fail", "T1", "--reason", "x")
            self.cli("task", "retry", "T1", "--reason", "x")
        self.assertEqual(seen, ["haiku", "haiku", "sonnet"])

    def test_measured_cost_replaces_guess(self):
        ctx = orch.Ctx()
        self.assertAlmostEqual(orch.estimate_pct(ctx, "haiku", "M"), 1.6)
        self.init_run(tasks=self.sized(("M", "haiku")))
        self.limits(10, ts=time.time() - 5)
        self.cli("task", "start", "T1")
        w = json.loads((self.cfg / "orchestrator" / "limits.json").read_text())["five_hour"]
        orch.write_json(
            self.cfg / "orchestrator" / "limits.json", {"ts": time.time() + 1, "five_hour": dict(w, used_percentage=14)}
        )
        self.cli("task", "done", "T1", "--report", "-", stdin=json.dumps(REPORT))
        hist = json.loads((self.cfg / "orchestrator" / "cost_history.json").read_text())
        self.assertEqual(hist, {"haiku:M": [4.0]})

    def test_pokemon_names_are_visible_without_the_repo_flow(self):
        out = self.init_run()
        self.assertIn("Backend Engineer · Machamp", out)
        self.assertIn("agent label: Alakazam", self.cli("task", "start", "T1")[1])
        self.assertIn("Machamp · orch-demo-api", self.cli("status")[1])
        orch.write_json(self.proj / ".claude" / "orchestrator" / "config.json", {"git": {"agent_identity": False}})
        self.assertNotIn("Machamp", self.cli("status")[1])

    def test_skills_list_and_discipline_in_agent_file(self):
        team = [
            dict(TEAM[1], depends_on=[], skills=["ponytail:ponytail", "hallmark"]),
            {"name": "judge", "extends": "judge"},
        ]
        tasks = [{"id": "T1", "title": "API", "agent": "api", "acceptance": ["x"], "verify": ["echo ok"]}]
        self.init_run(team=team, tasks=tasks)
        agents = self.proj / ".claude" / "agents"
        api = (agents / "orch-demo-api.md").read_text()
        fm, body = orch.parse_frontmatter(api)
        self.assertEqual(fm["skills"], ["ponytail:ponytail", "hallmark"])
        self.assertEqual(fm["model"], "haiku")
        self.assertIn("## Coding discipline (ponycave)", body)
        self.assertNotIn("MIT License", body)
        judge = (agents / "orch-demo-judge.md").read_text()
        self.assertNotIn("ponycave", judge)
        self.assertNotIn("Write", orch.parse_frontmatter(judge)[0]["tools"])


# ------------------------------------------------------------------ v2 (git / PR / deploy)
from unittest import mock  # noqa: E402

V2_TEAM = [
    {"name": "api", "extends": "backend", "owns": ["backend/**"]},
    {"name": "rev", "extends": "reviewer"},
    {"name": "guardian", "extends": "main-guardian", "owns": ["backend/**"]},
]
V2_TASKS = [
    {"id": "T1", "title": "Task CRUD API", "agent": "api", "acceptance": ["tests pass"], "verify": ["echo ok"]},
    {"id": "T2", "title": "Review", "agent": "rev", "depends_on": ["T1"]},
    {"id": "T3", "title": "Integrate", "agent": "orchestrator", "depends_on": ["T2"]},
]
HEAD = "a" * 40


def CP(out="", rc=0, err=""):
    return subprocess.CompletedProcess([], rc, out, err)


class Fake:
    """First-match-wins handlers keyed by substring of the joined argv; records every call."""

    def __init__(self):
        self.gh_calls, self.git_calls, self.gh_h, self.git_h = [], [], [], []
        self.git_on("rev-parse --is-inside-work-tree", "true\n")
        self.git_on("remote get-url", "git@github.com:o/r.git\n")
        self.gh_on("--version", "gh version 2.62.0 (2026-01-01)\n")
        self.gh_on("auth status", "")

    def gh_on(self, key, resp):
        self.gh_h.insert(0, (key, resp))

    def git_on(self, key, resp):
        self.git_h.insert(0, (key, resp))

    def _answer(self, handlers, args, input_):
        key = " ".join(args)
        for k, r in handlers:
            if k in key:
                if callable(r):
                    r = r(args, input_)
                if isinstance(r, Exception):
                    raise r
                return r
        return ""

    def gh(self, args, input=None):  # noqa: A002
        self.gh_calls.append((list(args), input))
        r = self._answer(self.gh_h, args, input)
        return r if isinstance(r, subprocess.CompletedProcess) else CP(r)

    def git(self, args, cwd=None):
        self.git_calls.append(list(args))
        r = self._answer(self.git_h, args, None)
        return r if isinstance(r, subprocess.CompletedProcess) else CP(r)

    def gh_argvs(self):
        return [" ".join(a) for a, _ in self.gh_calls]


class V2Base(Base):
    git_cfg = {"enabled": True}

    def setUp(self):
        super().setUp()
        self.fake = Fake()
        for name, fn in (("run_gh", self.fake.gh), ("run_git", self.fake.git)):
            p = mock.patch.object(orch, name, fn)
            p.start()
            self.addCleanup(p.stop)
        plan = {"title": "Demo", "team": {"agents": V2_TEAM}, "tasks": V2_TASKS}
        if self.git_cfg is not None:
            plan["git"] = self.git_cfg
        pf = self.proj / "plan.md"
        pf.write_text("```json orch-plan\n" + json.dumps(plan) + "\n```\n")
        rc, _, err = self.cli("run", "init", "--from-plan", str(pf), "--id", "demo")
        self.assertEqual(rc, 0, err)

    def j(self, *args, rc=0, stdin=None):
        code, out, err = self.cli(*args, stdin=stdin)
        self.assertEqual(code, rc, err or out)
        return json.loads(out) if out.strip() else None

    def err(self, *args, rc=1, stdin=None):
        code, out, err = self.cli(*args, stdin=stdin)
        self.assertEqual(code, rc, out)
        self.assertEqual(out, "")
        return err

    def run_json(self):
        return json.loads((self.proj / ".claude/orchestrator/runs/demo/run.json").read_text())

    def patch_run(self, fn):
        p = self.proj / ".claude/orchestrator/runs/demo/run.json"
        r = json.loads(p.read_text())
        fn(r)
        p.write_text(json.dumps(r))

    def start_t1(self):
        out = self.cli("task", "start", "T1")[1]
        self.assertIn("branch: orch/demo/t1-task-crud-api (base main)", out)


class ConfigAndCompatTests(Base):
    def test_config_merges_git_one_level_deep(self):
        (self.proj / ".claude/orchestrator").mkdir(parents=True)
        (self.proj / ".claude/orchestrator/config.json").write_text(
            json.dumps({"git": {"enabled": True, "merge_method": "rebase"}, "max_agents": 3})
        )
        cfg = orch.Ctx().cfg
        self.assertEqual(cfg["max_agents"], 3)
        self.assertTrue(cfg["git"]["enabled"])
        self.assertEqual(cfg["git"]["merge_method"], "rebase")
        self.assertEqual(cfg["git"]["remote"], "origin")  # untouched default survives

    def test_defaults_have_git_key_off(self):
        d = json.loads((SCRIPT.parent.parent / "config/defaults.json").read_text())
        self.assertFalse(d["git"]["enabled"])
        self.assertIs(d["git"]["deploy_requires_approval"], True)
        self.assertEqual(orch.VERSION, "2.10.0")

    def test_v1_unchanged_when_git_off(self):
        self.init_run()
        out = self.cli("task", "start", "T1")[1]
        self.assertNotIn("branch:", out)
        self.assertNotIn("PR #", self.cli("status")[1])
        self.assertNotIn("prs", json.loads(self.cli("status", "--json")[1]))
        run = json.loads((self.proj / ".claude/orchestrator/runs/demo/run.json").read_text())
        self.assertNotIn("git", run)
        self.assertNotIn("branch", run["tasks"]["T1"])
        rc, out, err = self.cli("task", "done", "T1", "--report", "-", stdin=json.dumps(REPORT))
        self.assertEqual(rc, 0)
        self.assertNotIn("warning: PR", out)

    def test_v2_commands_refuse_when_off(self):
        self.init_run()
        for args in (
            ("git", "plan"),
            ("git", "health"),
            ("pr", "status", "T1"),
            ("pr", "open", "T1"),
            ("deploy", "plan", "--answers", "-"),
        ):
            code, out, err = self.cli(*args, stdin="{}")
            self.assertEqual((code, out), (1, ""), args)
            self.assertIn("git integration is off", err)

    def test_bash_guard_silent_when_off(self):
        self.init_run()
        o = io.StringIO()
        with redirect_stdout(o):
            orch.hook_pretool(orch.Ctx(), {"tool_name": "Bash", "tool_input": {"command": "git push -f origin main"}})
        self.assertEqual(o.getvalue(), "")

    def test_plan_check_git_validation(self):
        bad = {
            "title": "x",
            "team": {"agents": TEAM},
            "tasks": TASKS,
            "git": {"enabled": True, "bogus": 1, "merge_method": "nope"},
        }
        p = self.proj / "bad.json"
        p.write_text(json.dumps(bad))
        rc, out, err = self.cli("plan", "--check", str(p))
        self.assertEqual(rc, 1)
        self.assertIn("unknown key 'bogus'", out)
        self.assertIn("git.merge_method", out)
        bad["git"] = {"enabled": True}
        p.write_text(json.dumps(bad))
        rc, out, _ = self.cli("plan", "--check", str(p))
        self.assertEqual(rc, 0)
        self.assertIn("git.enabled but no reviewer in team", out)
        bad["git"] = {"deploy_requires_approval": False}
        p.write_text(json.dumps(bad))
        self.assertEqual(self.cli("plan", "--check", str(p))[0], 1)

    def test_deploy_approval_cannot_be_disabled(self):
        self.init_run()
        (self.proj / ".claude/orchestrator").mkdir(parents=True, exist_ok=True)
        (self.proj / ".claude/orchestrator/config.json").write_text(
            json.dumps({"git": {"enabled": True, "deploy_requires_approval": False}})
        )
        code, out, err = self.cli("git", "health")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("git.deploy_requires_approval cannot be disabled", err)


class TaskFieldTests(V2Base):
    def test_task_start_sets_branch_and_status_shows_pr(self):
        self.start_t1()
        self.assertEqual(self.run_json()["tasks"]["T1"]["branch"], "orch/demo/t1-task-crud-api")
        self.patch_run(lambda r: r["tasks"]["T1"].update(pr={"number": 5, "state": "open"}))
        self.assertIn("PR #5 open", self.cli("status")[1])
        self.assertEqual(json.loads(self.cli("status", "--json")[1])["prs"]["T1"]["number"], 5)
        rc, out, _ = self.cli("task", "done", "T1", "--no-report")
        self.assertIn("warning: PR #5 is open, not merged", out)

    def test_orchestrator_task_gets_no_branch(self):
        self.patch_run(lambda r: r["tasks"]["T1"].update(status="done") or r["tasks"]["T2"].update(status="done"))
        out = self.cli("task", "start", "T3")[1]
        self.assertNotIn("branch:", out)
        self.assertIsNone(self.run_json()["tasks"]["T3"]["branch"])


class DetectTests(V2Base):
    def setup_repo(self, **kw):
        f = self.fake
        f.git_on("rev-list --count", "120\n")
        f.git_on("ls-files", "\n".join(f"f{i}" for i in range(40)) + "\n")
        f.git_on("branch -r", "  origin/main\n  origin/HEAD -> origin/main\n  origin/x\n")
        f.gh_on(
            "repo view",
            json.dumps(
                {
                    "nameWithOwner": "o/r",
                    "defaultBranchRef": {"name": "trunk"},
                    "visibility": "PUBLIC",
                    "isEmpty": False,
                    "viewerPermission": "ADMIN",
                    "deleteBranchOnMerge": False,
                    "squashMergeAllowed": True,
                    "mergeCommitAllowed": True,
                    "rebaseMergeAllowed": True,
                    **kw,
                }
            ),
        )
        f.gh_on("api repos/o/r", json.dumps({"security_and_analysis": {"secret_scanning": {"status": "enabled"}}}))
        f.gh_on(
            "api repos/o/r/rulesets",
            json.dumps([{"id": 1, "name": "main", "target": "branch", "enforcement": "active", "extra": 1}]),
        )
        f.gh_on("branches/trunk/protection", orch.OrchError("gh api: Not Found (HTTP 404)"))
        f.gh_on("pr list", json.dumps([{"number": 1}, {"number": 2}]))

    def test_detect_brownfield_and_stores_in_run(self):
        self.setup_repo()
        d = self.j("git", "detect")
        self.assertEqual((d["repo"], d["mode"], d["base_branch"]), ("o/r", "brownfield", "trunk"))
        self.assertEqual(d["signals"]["open_prs"], 2)
        self.assertEqual(d["signals"]["branches"], 2)
        self.assertEqual(
            d["protection"]["rulesets"], [{"id": 1, "name": "main", "target": "branch", "enforcement": "active"}]
        )
        self.assertFalse(d["protection"]["branch_protection"])
        self.assertEqual(d["security"]["secret_scanning"], "enabled")
        self.assertEqual(d["visibility"], "public")
        g = self.run_json()["git"]
        self.assertEqual((g["repo"], g["base_branch"], g["mode"]), ("o/r", "trunk", "brownfield"))
        self.assertEqual(g["config"], {"enabled": True})

    def test_detect_greenfield(self):
        self.setup_repo()
        self.fake.git_on("rev-list --count", "1\n")
        self.fake.git_on("ls-files", "README.md\n")
        self.assertEqual(self.j("git", "detect")["mode"], "greenfield")

    def test_detect_not_a_repo_and_missing_gh_do_not_fail(self):
        self.fake.git_on("rev-parse --is-inside-work-tree", CP("", 128, "fatal"))
        self.fake.gh_on("--version", orch.OrchError("gh not installed"))
        d = self.j("git", "detect")
        self.assertEqual((d["mode"], d["git_repo"], d["repo"]), ("none", False, None))
        self.assertFalse(d["gh"]["installed"])
        self.assertIn("gh not installed", d["warnings"])

    def test_detect_works_when_git_off(self):
        self.patch_run(lambda r: r.pop("git"))
        (self.proj / ".claude/orchestrator").mkdir(parents=True, exist_ok=True)
        (self.proj / ".claude/orchestrator/config.json").write_text(json.dumps({"git": {"enabled": False}}))
        d = self.j("git", "detect")
        self.assertFalse(d["enabled"])

    def test_non_github_remote_is_warning(self):
        self.fake.git_on("remote get-url", "git@gitlab.com:o/r.git\n")
        d = self.j("git", "detect")
        self.assertFalse(d["remote"]["github"])
        self.assertTrue(any("not a GitHub repo" in w for w in d["warnings"]))


class RenderTests(unittest.TestCase):
    def test_unknown_tokens_reported_missing(self):
        txt, miss = orch.render("a: __ORCH_X__\nb: __ORCH_Y__", {"X": "1"})
        self.assertEqual(miss, ["Y"])
        self.assertIn("a: 1", txt)

    def test_values_rejected(self):
        for bad in ("a\nb", "${{ secrets.X }}"):
            with self.assertRaises(orch.OrchError) as c:
                orch.render("run: __ORCH_CMD__", {"CMD": bad})
            self.assertIn("invalid value for CMD", str(c.exception))

    def test_line_token_indents_and_empty_removes(self):
        txt, _ = orch.render("u:\n  # __ORCH_U__\nz: 1", {"U": "- a\n  b: 1"})
        self.assertEqual(txt, "u:\n  - a\n    b: 1\nz: 1")
        txt, _ = orch.render("u:\n  # __ORCH_U__\nz: 1", {"U": ""})
        self.assertEqual(txt, "u:\nz: 1")

    def test_fallback(self):
        txt, miss = orch.render("x __ORCH_A__", {}, fallback="<!-- fill in -->")
        self.assertEqual((txt, miss), ("x <!-- fill in -->", []))

    def test_templates_parse(self):
        tdir = SCRIPT.parent.parent / "templates" / "github"
        json.loads((tdir / "ruleset.main.json").read_text())
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed: YAML parse check not run")
        for p in tdir.rglob("*.yml"):
            yaml.safe_load(p.read_text())

    def test_dependabot_updates(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "package.json").write_text("{}")
            (Path(d) / "requirements-dev.txt").write_text("")
            out = orch.dependabot_updates(d)
        self.assertIn('"npm"', out)
        self.assertIn('"pip"', out)


class GitPlanTests(DetectTests):
    def prime(self, permission="ADMIN", **kw):
        self.setup_repo(viewerPermission=permission, **kw)
        self.fake.gh_on("api user", "alice\n")
        self.fake.gh_on("repos/o/r/languages", json.dumps({"Python": 10, "Go": 5}))
        self.fake.git_on("rev-list --count", "1\n")
        self.fake.git_on("ls-files", "README.md\n")
        self.fake.gh_on("api repos/o/r/rulesets", "[]")

    def test_dry_plan(self):
        self.prime()
        out = self.j("git", "plan")
        self.assertFalse(out["applied"])
        self.assertEqual(sorted(out["missing_vars"]), ["BUILD_CMD", "INSTALL_CMD", "TEST_CMD"])
        self.assertEqual(out["vars"]["CODEOWNER"], "@alice")
        self.assertEqual(out["vars"]["CODEQL_LANGUAGES"], "go, python, actions")
        paths = [f["path"] for f in out["files"]]
        self.assertIn(".github/workflows/codeql.yml", paths)
        self.assertNotIn(".github/workflows/sonar.yml", paths)
        self.assertTrue(all(f["action"] == "create" and not f["written"] for f in out["files"]))
        ids = [c["id"] for c in out["commands"]]
        self.assertEqual(ids, ["merge-settings", "security", "dependabot-alerts", "ruleset"])
        self.assertEqual(out["commands"][-1]["argv"], ["gh", "api", "-X", "POST", "repos/o/r/rulesets", "--input", "-"])
        rs = out["ruleset"]
        self.assertEqual(rs["conditions"]["ref_name"]["include"], ["~DEFAULT_BRANCH"])
        checks = [
            c["context"]
            for r in rs["rules"]
            if r["type"] == "required_status_checks"
            for c in r["parameters"]["required_status_checks"]
        ]
        self.assertEqual(checks, ["ci", "codeql", "orch/review"])
        self.assertFalse([c for c in self.fake.gh_argvs() if " -X " in c])  # dry: no writes
        self.assertFalse((self.proj / ".github").exists())

    def test_apply_needs_both_flags(self):
        for flags in (["--apply"], ["--yes"]):
            code, out, err = self.cli("git", "plan", *flags)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("refusing to apply settings without --apply --yes", err)

    def test_apply_runs_pending_in_order_and_stops_on_failure(self):
        self.prime()
        out = self.j(
            "git", "plan", "--apply", "--yes", "--var", "TEST_CMD=t", "--var", "INSTALL_CMD=i", "--var", "BUILD_CMD=b"
        )
        self.assertTrue(out["applied"])
        self.assertEqual(
            [r["id"] for r in out["results"]], ["merge-settings", "security", "dependabot-alerts", "ruleset"]
        )
        ruleset_call = [c for c in self.fake.gh_calls if "rulesets" in " ".join(c[0]) and "POST" in c[0]][0]
        self.assertEqual(json.loads(ruleset_call[1])["name"], "orch-main")
        self.assertFalse((self.proj / ".github").exists())  # apply never writes files
        self.fake.gh_on("vulnerability-alerts", orch.OrchError("gh api: boom"))
        code, stdout, err = self.cli("git", "plan", "--apply", "--yes")
        self.assertEqual(code, 1)
        res = json.loads(stdout)["results"]  # stdout still carries results on failure
        self.assertEqual([r["id"] for r in res][-1], "dependabot-alerts")
        self.assertFalse(res[-1]["ok"])
        self.assertIn("boom", err)

    def test_apply_needs_admin(self):
        self.prime(permission="WRITE")
        self.assertIn("needs admin on o/r", self.err("git", "plan", "--apply", "--yes"))
        self.assertTrue(any("ADMIN" in w for w in self.j("git", "plan")["warnings"]))

    def test_ruleset_plan_tier_failure_message(self):
        self.prime()
        self.fake.gh_on("-X POST repos/o/r/rulesets", orch.OrchError("gh api: Upgrade (HTTP 403)"))
        code, out, err = self.cli("git", "plan", "--apply", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("rulesets unavailable on this plan", json.loads(out)["results"][-1]["stderr"])

    def test_write_never_overwrites_and_needs_vars(self):
        self.prime()
        self.assertIn("missing --var", self.err("git", "plan", "--write"))
        v = ["--var", "TEST_CMD=pytest", "--var", "INSTALL_CMD=pip install -e .", "--var", "BUILD_CMD=true"]
        (self.proj / ".github").mkdir()
        (self.proj / ".github/CODEOWNERS").write_text("* @keep\n")
        out = self.j("git", "plan", "--write", *v)
        acts = {f["path"]: (f["action"], f["written"]) for f in out["files"]}
        self.assertEqual(acts[".github/CODEOWNERS"], ("skip-exists", False))
        self.assertEqual(acts[".github/workflows/ci.yml"], ("create", True))
        self.assertEqual((self.proj / ".github/CODEOWNERS").read_text(), "* @keep\n")
        ci = (self.proj / ".github/workflows/ci.yml").read_text()
        self.assertIn("pytest", ci)
        self.assertNotIn("__ORCH_", ci)
        self.assertIn("<!-- fill in -->", (self.proj / ".github/pull_request_template.md").read_text())

    def test_brownfield_keeps_foreign_protection(self):
        self.prime()
        self.fake.git_on("rev-list --count", "50\n")
        self.fake.git_on("ls-files", "\n".join(f"f{i}" for i in range(10)))
        self.fake.gh_on(
            "api repos/o/r/rulesets",
            json.dumps([{"id": 9, "name": "company", "target": "branch", "enforcement": "active"}]),
        )
        out = self.j("git", "plan")
        rc = [c for c in out["commands"] if c["id"] == "ruleset"][0]
        self.assertEqual(rc["status"], "skipped")
        self.assertIn("existing protection 'company' on trunk kept", out["skipped"][0]["reason"])

    def test_private_without_ghas_drops_codeql(self):
        self.prime(visibility="PRIVATE")
        out = self.j("git", "plan")
        self.assertNotIn(".github/workflows/codeql.yml", [f["path"] for f in out["files"]])
        self.assertTrue(any("Advanced Security" in w for w in out["warnings"]))
        checks = [
            c["context"]
            for r in out["ruleset"]["rules"]
            if r["type"] == "required_status_checks"
            for c in r["parameters"]["required_status_checks"]
        ]
        self.assertEqual(checks, ["ci", "orch/review"])

    def test_empty_remote_bootstrap(self):
        self.prime(isEmpty=True)
        out = self.j("git", "plan")
        self.assertEqual(out["commands"][0]["argv"], ["git", "push", "-u", "origin", "HEAD:trunk"])
        self.fake.git_on("rev-list --count", "0\n")
        out = self.j("git", "plan")  # dry-run still plans, but says what is missing
        self.assertTrue(any("make an initial commit first" in w for w in out["warnings"]))
        self.assertIn("BLOCKED", out["commands"][0]["why"])

    def test_merge_method_merge_drops_linear_history(self):
        self.prime()
        self.patch_run(lambda r: r["git"]["config"].update(merge_method="merge"))
        rs = self.j("git", "plan")["ruleset"]
        self.assertNotIn("required_linear_history", [r["type"] for r in rs["rules"]])
        pr = [r for r in rs["rules"] if r["type"] == "pull_request"][0]
        self.assertEqual(pr["parameters"]["allowed_merge_methods"], ["merge"])

    def test_non_default_base_ruleset_ref(self):
        self.prime()
        rs = self.j("git", "plan", "--base", "develop")["ruleset"]
        self.assertEqual(rs["conditions"]["ref_name"]["include"], ["refs/heads/develop"])


class HealthTests(V2Base):
    def prime(self, failing=True):
        self.fake.gh_on(
            "run list",
            json.dumps(
                [
                    {
                        "workflowName": "ci",
                        "status": "completed",
                        "conclusion": "failure" if failing else "success",
                        "headSha": "abc",
                        "url": "u1",
                    },
                    {
                        "workflowName": "ci",
                        "status": "completed",
                        "conclusion": "success",
                        "headSha": "old",
                        "url": "u0",
                    },
                ]
            ),
        )
        self.fake.gh_on(
            "code-scanning",
            json.dumps(
                [
                    {
                        "number": 42,
                        "html_url": "u2",
                        "rule": {"id": "js/sqli", "security_severity_level": "high"},
                        "most_recent_instance": {"location": {"path": "api/db.js"}},
                    },
                    {"number": 43, "rule": {"id": "x", "security_severity_level": "low"}},
                ]
            ),
        )
        self.fake.gh_on("dependabot", orch.OrchError("gh api: Not Found (HTTP 404)"))
        self.fake.gh_on("secret-scanning", "[]")

    def test_unhealthy_exit_3_and_findings(self):
        self.prime()
        out = self.j("git", "health", rc=3)
        self.assertFalse(out["healthy"])
        self.assertEqual([f["id"] for f in out["findings"]], ["ci-ci", "cs-42"])
        self.assertEqual(out["alerts"]["code_scanning"]["open"], 2)
        self.assertEqual(len(out["alerts"]["code_scanning"]["blocking"]), 1)
        self.assertFalse(out["alerts"]["dependabot"]["available"])
        self.assertEqual(out["ci"][0]["conclusion"], "failure")

    def test_healthy_exit_0(self):
        self.prime(failing=False)
        self.fake.gh_on("code-scanning", "[]")
        self.assertTrue(self.j("git", "health")["healthy"])

    def test_any_secret_alert_blocks(self):
        self.prime(failing=False)
        self.fake.gh_on("code-scanning", "[]")
        self.fake.gh_on("secret-scanning", json.dumps([{"number": 7, "secret_type": "aws_key"}]))
        out = self.j("git", "health", rc=3)
        self.assertEqual(out["findings"][0]["id"], "secret-7")

    def test_create_tasks_dedupes(self):
        self.prime()
        out = self.j("git", "health", "--create-tasks", rc=3)
        self.assertEqual(out["tasks_created"], ["H1", "H2"])
        t = self.run_json()["tasks"]["H2"]
        self.assertEqual((t["agent"], t["finding"], t["title"]), ("guardian", "cs-42", "Fix js/sqli in api/db.js"))
        self.assertEqual(t["acceptance"], ["cs-42 resolved on main (git health)"])
        self.assertEqual(self.j("git", "health", "--create-tasks", rc=3)["tasks_created"], [])

    def test_create_tasks_needs_guardian(self):
        self.prime()
        self.patch_run(lambda r: r["team"].update(agents=[x for x in r["team"]["agents"] if x["name"] != "guardian"]))
        self.assertIn("add a main-guardian agent first", self.err("git", "health", "--create-tasks"))


class PrBase(V2Base):
    def setUp(self):
        super().setUp()
        self.start_t1()
        f = self.fake
        f.git_on("rev-parse --verify", "x\n")
        f.git_on("rev-list --count", "2\n")
        f.git_on("diff --name-only", "backend/a.py\n")
        f.git_on("rev-parse orch/", HEAD + "\n")
        f.gh_on("pr create", "https://github.com/o/r/pull/12\n")

    def open_pr(self):
        return self.j("pr", "open", "T1")

    def set_view(self, head=HEAD, checks=None, files=("backend/a.py",), **kw):
        if checks is None:
            checks = [
                {"name": "ci", "conclusion": "SUCCESS"},
                {"name": "codeql", "conclusion": "SUCCESS"},
                {"context": "orch/review", "state": "SUCCESS"},
            ]
        view = {
            "number": 12,
            "url": "u",
            "state": "OPEN",
            "isDraft": False,
            "headRefOid": head,
            "baseRefName": "main",
            "mergeable": "MERGEABLE",
            "mergeStateStatus": "CLEAN",
            "statusCheckRollup": checks,
            "files": [{"path": p} for p in files],
            "mergedAt": None,
            "mergeCommit": None,
            **kw,
        }
        self.fake.gh_on("pr view 12 -R o/r --json number", json.dumps(view))

    def review(self, verdict, body="fix it"):
        self.fake.gh_on("--json headRefOid", json.dumps({"headRefOid": HEAD}))
        args = ["pr", "review", "T1", "--verdict", verdict]
        if body:
            args += ["--body-file", "-"]
        return self.cli(*args, stdin=body)


class PrOpenTests(PrBase):
    def test_open_pushes_and_creates_pr(self):
        out = self.open_pr()
        self.assertTrue(out["pushed"])
        self.assertFalse(out["existing"])
        self.assertEqual(out["pr"]["number"], 12)
        self.assertIn(["push", "-u", "origin", "orch/demo/t1-task-crud-api"], self.fake.git_calls)
        self.assertFalse([c for c in self.fake.git_calls if c[0] == "push" and any("force" in x for x in c)])
        create = [a for a, _ in self.fake.gh_calls if a[:2] == ["pr", "create"]][0]
        self.assertEqual(create[create.index("--title") + 1], "feat: Task CRUD API [T1]")
        self.assertEqual(create[create.index("-R") + 1], "o/r")
        pr = self.run_json()["tasks"]["T1"]["pr"]
        self.assertEqual((pr["number"], pr["state"], pr["head_sha"]), (12, "open", HEAD))

    def test_open_again_only_pushes(self):
        self.open_pr()
        n = len([a for a, _ in self.fake.gh_calls if a[:2] == ["pr", "create"]])
        self.patch_run(lambda r: r["tasks"]["T1"]["pr"].update(state="changes_requested", reviewed_sha="b" * 40))
        out = self.open_pr()
        self.assertTrue(out["existing"])
        self.assertEqual(len([a for a, _ in self.fake.gh_calls if a[:2] == ["pr", "create"]]), n)
        pr = self.run_json()["tasks"]["T1"]["pr"]
        self.assertEqual((pr["state"], pr["review"]), ("open", "stale"))

    def test_preconditions(self):
        self.patch_run(lambda r: r["tasks"]["T1"].update(status="pending"))
        self.assertIn("pr open needs in_progress", self.err("pr", "open", "T1"))
        self.patch_run(lambda r: r["tasks"]["T1"].update(status="in_progress", branch=None))
        self.assertIn("has no branch", self.err("pr", "open", "T1"))
        self.assertIn("unknown task T9", self.err("pr", "open", "T9"))
        self.patch_run(lambda r: r["tasks"]["T1"].update(branch="b"))
        self.fake.git_on("rev-parse --verify", CP("", 128))
        self.assertIn("branch b not found", self.err("pr", "open", "T1"))
        self.fake.git_on("rev-parse --verify", "x")
        self.fake.git_on("rev-list --count", "0\n")
        self.assertIn("nothing to open", self.err("pr", "open", "T1"))
        self.fake.git_on("rev-list --count", "1\n")
        self.fake.git_on("diff --name-only", "backend/a.py\nREADME.md\n")
        self.assertIn("files outside T1's ownership: README.md", self.err("pr", "open", "T1"))

    def test_push_rejected_never_forces(self):
        self.fake.git_on("push", CP("", 1, "! [rejected] (non-fast-forward)"))
        self.assertIn("never force-push", self.err("pr", "open", "T1"))

    def test_dry_run_changes_nothing(self):
        out = self.j("pr", "open", "T1", "--dry-run")
        self.assertTrue(out["dry_run"])
        self.assertTrue(any(c["argv"][:2] == ["git", "push"] for c in out["commands"]))
        self.assertFalse([c for c in self.fake.git_calls if c[0] in ("push", "fetch")])
        self.assertFalse([a for a, _ in self.fake.gh_calls if a[:2] == ["pr", "create"]])
        self.assertIsNone(self.run_json()["tasks"]["T1"]["pr"])


class PrReviewTests(PrBase):
    def test_changes_then_escalation(self):
        self.open_pr()
        rc, out, err = self.review("changes")
        self.assertEqual(rc, 0, err)
        o = json.loads(out)
        self.assertEqual((o["round"], o["state"], o["escalated"]), (1, "changes_requested", False))
        review = [(a, i) for a, i in self.fake.gh_calls if a[:2] == ["pr", "review"]][0][0]
        self.assertIn("--comment", review)
        self.assertNotIn("--approve", review)
        self.assertNotIn("--request-changes", review)
        status = [a for a, _ in self.fake.gh_calls if "statuses" in " ".join(a)][0]
        self.assertIn("context=orch/review", status)
        self.assertIn("state=failure", status)
        rc, out, _ = self.review("changes")
        self.assertEqual(rc, 3)
        o = json.loads(out)
        self.assertEqual((o["round"], o["escalated"]), (2, True))
        pr = self.run_json()["tasks"]["T1"]
        self.assertEqual(
            (pr["review_rounds"], pr["pr"]["state"], pr["pr"]["escalated"]), (2, "changes_requested", True)
        )
        rc, out, _ = self.review("approve", body="")  # approve clears the flag
        self.assertEqual(rc, 0)
        self.assertFalse(json.loads(out)["escalated"])
        self.assertEqual(self.run_json()["tasks"]["T1"]["pr"]["state"], "approved")

    def test_changes_needs_body_and_pr_must_be_live(self):
        self.open_pr()
        self.fake.gh_on("--json headRefOid", json.dumps({"headRefOid": HEAD}))
        self.assertIn("changes verdict needs --body-file", self.err("pr", "review", "T1", "--verdict", "changes"))
        self.patch_run(lambda r: r["tasks"]["T1"]["pr"].update(state="merged"))
        self.assertIn("is merged", self.err("pr", "review", "T1", "--verdict", "approve"))
        self.assertIn("has no PR", self.err("pr", "review", "T2", "--verdict", "approve"))

    def test_dry_run_posts_nothing(self):
        self.open_pr()
        self.fake.gh_on("--json headRefOid", json.dumps({"headRefOid": HEAD}))
        out = self.j("pr", "review", "T1", "--verdict", "approve", "--dry-run")
        self.assertTrue(out["dry_run"])
        self.assertFalse([a for a, _ in self.fake.gh_calls if a[:2] == ["pr", "review"]])
        self.assertEqual(self.run_json()["tasks"]["T1"]["review_rounds"], 0)


# A real orch.py process with fake gh/git that dawdles between loading and saving run state,
# so concurrent commands always overlap.
SLOW_CLI = """
import json, sys, time
sys.path[:0] = [{scripts!r}, {tests!r}]
import orch, test_orch
fake = test_orch.Fake()
fake.gh_on("--json headRefOid", json.dumps({{"headRefOid": test_orch.HEAD}}))
orch.run_gh, orch.run_git = fake.gh, fake.git
load = orch.Ctx.load_run
def slow(self, rid=None):
    run = load(self, rid)
    time.sleep(0.5)
    return run
orch.Ctx.load_run = slow
sys.exit(orch.main(sys.argv[1:]))
"""


class ConcurrencyTests(V2Base):
    def test_parallel_commands_keep_every_change(self):
        pr = {"number": 12, "url": "u", "state": "open", "review": "none", "checks": "none"}
        self.patch_run(lambda r: [r["tasks"][t].update(pr=dict(pr)) for t in ("T1", "T2")])
        code = SLOW_CLI.format(scripts=str(SCRIPT.parent), tests=str(ROOT / "tests"))
        cmds = [
            ["pr", "review", "T1", "--verdict", "approve"],
            ["pr", "review", "T2", "--verdict", "approve"],
            ["task", "add", "T9", "--title", "Follow up", "--agent", "api", "--blocker", "bug"],
        ]
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", code, *c],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for c in cmds
        ]
        for p in procs:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err or out)
        tasks = self.run_json()["tasks"]
        self.assertIn("T9", tasks)
        for t in ("T1", "T2"):
            self.assertEqual((tasks[t]["review_rounds"], tasks[t]["pr"]["review"]), (1, "approved"), t)


class PrStatusMergeTests(PrBase):
    def approved(self):
        self.open_pr()
        self.set_view()
        self.review("approve", body="ok")

    def test_status_gate_ready(self):
        self.approved()
        out = self.j("pr", "status", "T1")
        self.assertTrue(out["gate"]["ready"])
        self.assertEqual(
            (out["review"], out["checks"]["summary"], out["pr"]["state"]), ("approved", "success", "approved")
        )
        self.assertEqual(self.run_json()["tasks"]["T1"]["pr"]["checks"], "success")

    def test_status_pending_missing_and_failure(self):
        self.approved()
        self.set_view(checks=[{"name": "ci", "conclusion": "SUCCESS"}, {"context": "orch/review", "state": "SUCCESS"}])
        out = self.j("pr", "status", "T1")
        self.assertEqual(out["checks"]["summary"], "pending")
        self.assertIn("check pending: codeql", out["blocked_by"])
        self.set_view(checks=[{"name": "ci", "conclusion": "CANCELLED"}, {"name": "x", "conclusion": "SUCCESS"}])
        out = self.j("pr", "status", "T1")
        self.assertEqual(out["checks"]["summary"], "failure")
        self.assertEqual(out["checks"]["other"], [{"name": "x", "state": "success"}])

    def test_status_stale_after_new_push_and_ownership(self):
        self.approved()
        self.set_view(head="c" * 40, files=("backend/a.py", "docs/x.md"))
        out = self.j("pr", "status", "T1")
        self.assertEqual((out["review"], out["pr"]["state"]), ("stale", "open"))
        self.assertEqual(out["files_outside_ownership"], ["docs/x.md"])
        self.assertIn("head changed since review; re-review", out["blocked_by"])
        self.assertFalse(out["gate"]["ready"])

    def test_status_sees_merge_and_all(self):
        self.approved()
        self.set_view(mergedAt="2026-01-01", mergeCommit={"oid": "m1"}, state="MERGED")
        self.assertEqual(self.j("pr", "status", "--all")["prs"][0]["pr"]["state"], "merged")
        pr = self.run_json()["tasks"]["T1"]["pr"]
        self.assertEqual((pr["state"], pr["merged_sha"]), ("merged", "m1"))
        self.assertEqual(self.j("pr", "status", "--all")["prs"], [])
        self.assertEqual(self.cli("pr", "status")[0], 2)
        self.assertIn("has no PR", self.err("pr", "status", "T2"))

    def test_merge_blocked_exit_3(self):
        self.open_pr()
        self.set_view()
        out = self.j("pr", "merge", "T1", rc=3)
        self.assertFalse(out["merged"])
        self.assertIn("review pending", out["blocked_by"])
        self.assertFalse([c for c in self.fake.gh_argvs() if c.startswith("pr merge")])

    def test_merge_passes_match_head_and_marks_merged(self):
        self.approved()
        self.fake.gh_on("--json mergeCommit", json.dumps({"mergeCommit": {"oid": "def"}}))
        out = self.j("pr", "merge", "T1")
        self.assertEqual((out["merged"], out["merge_commit"], out["method"]), (True, "def", "squash"))
        argv = [a for a, _ in self.fake.gh_calls if a[:2] == ["pr", "merge"]][0]
        self.assertEqual(argv[argv.index("--match-head-commit") + 1], HEAD)
        self.assertIn("--squash", argv)
        self.assertIn("--delete-branch", argv)
        self.assertNotIn("--admin", argv)
        self.assertNotIn("--auto", argv)
        r = self.run_json()["tasks"]["T1"]
        self.assertEqual((r["pr"]["state"], r["status"]), ("merged", "in_progress"))  # task not auto-done

    def test_merge_needs_yes_when_auto_merge_off(self):
        self.patch_run(lambda r: r["git"]["config"].update(auto_merge=False))
        self.approved()
        out = self.j("pr", "merge", "T1", rc=3)
        self.assertIn("auto_merge is off: merge needs --yes (user approval)", out["blocked_by"])
        self.assertTrue(self.j("pr", "merge", "T1", "--yes")["merged"])

    def test_merge_head_moved_blocks(self):
        self.approved()
        self.set_view(head="d" * 40)
        out = self.j("pr", "merge", "T1", rc=3)
        self.assertIn("head changed since review; re-review", out["blocked_by"])

    def test_merge_gh_failure_is_exit_1(self):
        self.approved()
        self.fake.gh_on("pr merge", orch.OrchError("gh pr: Pull request is not mergeable"))
        self.assertIn("not mergeable", self.err("pr", "merge", "T1"))

    def test_merge_dry_run(self):
        self.approved()
        out = self.j("pr", "merge", "T1", "--dry-run")
        self.assertTrue(out["dry_run"])
        self.assertFalse(out["merged"])
        self.assertIn("--match-head-commit", out["commands"][0]["argv"])
        self.assertFalse([c for c in self.fake.gh_argvs() if c.startswith("pr merge")])

    def test_merge_warns_on_failing_nonrequired_check(self):
        self.approved()
        self.set_view(
            checks=[
                {"name": "ci", "conclusion": "SUCCESS"},
                {"name": "codeql", "conclusion": "SUCCESS"},
                {"context": "orch/review", "state": "SUCCESS"},
                {"name": "lint", "conclusion": "FAILURE"},
            ]
        )
        out = self.j("pr", "merge", "T1")
        self.assertEqual(out["warnings"], ["non-required check failing: lint"])


ANS = {
    "target": "vercel",
    "environments": ["staging", "production"],
    "approvers": ["alice"],
    "smoke_urls": {"staging": "https://s.example", "production": "https://p.example"},
    "variables": {"production": {"VERCEL_ORG_ID": "team_x"}},
}


# Flags the real gh 2.x accepts per subcommand (checked with `gh <cmd> --help`).
GH_FLAGS = {
    ("repo", "view"): {"--json"},  # OWNER/REPO is positional; no -R
    ("repo", "edit"): {
        "--enable-squash-merge",
        "--enable-merge-commit",
        "--enable-rebase-merge",
        "--delete-branch-on-merge",
    },
    ("api",): {"-X", "--input", "-f", "-F", "--jq", "--method"},  # no -R
    ("pr", "create"): {"-R", "--base", "--head", "--title", "--body-file", "--draft"},
    ("pr", "review"): {"-R", "--comment", "--approve", "--request-changes", "--body-file"},
    ("pr", "view"): {"-R", "--json"},
    ("pr", "list"): {"-R", "--head", "--state", "--json", "--limit"},  # --head: checked with gh pr list --help
    ("pr", "merge"): {"-R", "--squash", "--merge", "--rebase", "--delete-branch", "--match-head-commit", "--body"},
    ("run", "list"): {"-R", "--branch", "--limit", "--json"},
    ("secret", "list"): {"-R", "--env", "--json"},
    ("variable", "list"): {"-R", "--env", "--json"},
    ("variable", "set"): {"-R", "--env", "--body"},
}
GH_JSON = {
    ("repo", "view"): {
        "nameWithOwner",
        "defaultBranchRef",
        "visibility",
        "isEmpty",
        "viewerPermission",
        "deleteBranchOnMerge",
        "squashMergeAllowed",
        "mergeCommitAllowed",
        "rebaseMergeAllowed",
    },
    ("run", "list"): {"databaseId", "workflowName", "status", "conclusion", "headSha", "url", "createdAt"},
    ("pr", "view"): {
        "number",
        "url",
        "state",
        "isDraft",
        "headRefOid",
        "baseRefName",
        "mergeable",
        "mergeStateStatus",
        "statusCheckRollup",
        "files",
        "mergedAt",
        "mergeCommit",
    },
}


def assert_gh_shapes(tc, calls):
    """Every recorded gh argv uses only flags that subcommand really has."""
    for args in calls:
        if args[0] in ("--version", "auth"):
            continue
        key = (args[0],) if args[0] == "api" else tuple(args[:2])
        tc.assertIn(key, GH_FLAGS, f"unaudited gh call: {args}")
        flags = [x for x in args[len(key) :] if x.startswith("-") and not x.startswith("--body=") and x != "-"]
        tc.assertFalse(set(flags) - GH_FLAGS[key], f"bad flag in {args}")
        if key in GH_JSON and "--json" in args:
            tc.assertFalse(set(args[args.index("--json") + 1].split(",")) - GH_JSON[key], f"bad --json in {args}")
        if key == ("repo", "view"):
            tc.assertRegex(args[2], r"^[\w.-]+/[\w.-]+$")


class ArgvShapeTests(PrBase):
    def test_detect_plan_health_pr_flow_shapes(self):
        f = self.fake
        f.gh_on(
            "repo view",
            json.dumps(
                {
                    "nameWithOwner": "o/r",
                    "defaultBranchRef": {"name": "main"},
                    "visibility": "PUBLIC",
                    "isEmpty": False,
                    "viewerPermission": "ADMIN",
                }
            ),
        )
        f.gh_on("run list", "[]")
        for a in (("git", "detect"), ("git", "plan"), ("git", "health")):
            self.cli(*a)
        self.open_pr()
        self.set_view()
        self.review("approve", body="ok")
        self.cli("pr", "status", "T1")
        self.cli("pr", "merge", "T1")
        self.assertIn(
            "repo view o/r --json nameWithOwner,defaultBranchRef,visibility,isEmpty,"
            "viewerPermission,deleteBranchOnMerge,squashMergeAllowed,mergeCommitAllowed,"
            "rebaseMergeAllowed",
            f.gh_argvs(),
        )
        assert_gh_shapes(self, [a for a, _ in f.gh_calls])
        seen = {tuple(a[:2]) for a, _ in f.gh_calls}
        for need in (("repo", "view"), ("run", "list"), ("pr", "create"), ("pr", "review"), ("pr", "merge")):
            self.assertIn(need, seen)

    def test_empty_repo_detect(self):
        f = self.fake
        f.git_on("rev-list --count", "0\n")
        f.gh_on(
            "repo view",
            json.dumps(
                {
                    "nameWithOwner": "o/r",
                    "defaultBranchRef": {"name": ""},
                    "visibility": "PUBLIC",
                    "isEmpty": True,
                    "viewerPermission": "ADMIN",
                }
            ),
        )
        f.gh_on("branches/main/protection", orch.OrchError("gh api: Not Found (HTTP 404)"))
        d = self.j("git", "detect")
        self.assertEqual(
            (d["visibility"], d["empty"], d["permission"], d["default_branch"], d["mode"]),
            ("public", True, "ADMIN", None, "greenfield"),
        )
        self.assertEqual(d["base_branch"], "main")
        plan = self.j("git", "plan")
        self.assertEqual(plan["commands"][0]["id"], "bootstrap")
        self.assertTrue(any("initial commit" in w for w in plan["warnings"]))


class IdentityTests(PrBase):
    def setUp(self):
        super().setUp()
        self.fake.git_on("config user.name", "Ch Varun\n")
        self.fake.git_on("config user.email", "ch.v@example.com\n")

    def ident(self, agent="api"):
        return self.j("git", "identity", agent)["identities"][0]

    def test_plus_address_and_flags(self):
        i = self.ident()
        self.assertEqual((i["agent"], i["name"], i["email"]), ("api", "Machamp api agent", "ch.v+api@example.com"))
        self.assertEqual(
            i["commit_flags"], ["-c", "user.name=Machamp api agent", "-c", "user.email=ch.v+api@example.com"]
        )
        self.assertEqual(i["env"]["GIT_AUTHOR_EMAIL"], "ch.v+api@example.com")
        self.assertEqual(i["trailer"], "Co-authored-by: Machamp api agent <ch.v+api@example.com>")
        out = self.j("git", "identity")
        self.assertEqual([x["agent"] for x in out["identities"]], ["api", "rev", "guardian"])
        self.assertEqual(out["warnings"], [])
        self.assertIn("unknown team agent", self.err("git", "identity", "nope"))

    def test_sanitise_and_override(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_emails={"rev": "1+rev@users.noreply.github.com"}))
        self.patch_run(lambda r: r["team"]["agents"][0].update(name="Api Q!"))
        self.assertEqual(self.ident("Api Q!")["email"], "ch.v+api-q-@example.com")
        self.assertEqual(self.ident("rev")["email"], "1+rev@users.noreply.github.com")

    def test_same_mode(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_email_mode="same"))
        self.assertEqual(self.ident()["email"], "ch.v@example.com")

    def test_empty_email_fallback_warns(self):
        self.fake.git_on("config user.email", "\n")
        out = self.j("git", "identity", "api")
        self.assertEqual(out["identities"][0]["email"], "api@agents.invalid")
        self.assertEqual(len(out["warnings"]), 1)

    def test_name_format_and_owner(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_owner="Zed", agent_name_format="{agent} by {owner}"))
        self.assertEqual(self.ident()["name"], "api by Zed")
        self.patch_run(lambda r: r["git"]["config"].pop("agent_owner"))
        self.assertEqual(self.ident()["name"], "api by Ch Varun")
        self.fake.git_on("config user.name", "\n")
        self.assertEqual(self.ident()["name"], "api by orch")

    def test_default_format_and_pokemon_fields(self):
        i = self.ident()
        self.assertEqual((i["pokemon"], i["dex"]), ("Machamp", 68))
        self.assertEqual(self.ident("rev")["name"], "Pikachu rev agent")
        self.assertEqual(self.ident("rev")["dex"], 25)

    def test_owner_token_still_works(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_name_format="{owner} {agent} agent"))
        self.assertEqual(self.ident()["name"], "Ch Varun api agent")

    def test_role_mapping_and_hash_fallback(self):
        ag = [
            {"name": "architect", "extends": "architect"},
            {"name": "x1", "extends": "nope"},
            {"name": "x2"},
            {"name": "ui", "extends": "frontend"},
            {"name": "ui2", "extends": "frontend"},
        ]
        a = orch.team_pokemon({}, ag)
        self.assertEqual(a["architect"][0], "Alakazam")
        self.assertEqual(a["ui"][0], "Eevee")
        self.assertEqual(a, orch.team_pokemon({}, ag))
        names = [v[0] for v in a.values()]
        self.assertEqual(len(set(names)), len(names))  # ui2 collides on role, gets a pool pick
        many = [{"name": f"w{i}"} for i in range(len(orch.POKEMON_POOL))]
        got = [v[0] for v in orch.team_pokemon({}, many).values()]
        self.assertEqual(sorted(got), sorted(orch.POKEMON_POOL))

    def test_agent_pokemon_override_and_validation(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_pokemon={"api": "pikachu", "rev": "Homer"}))
        i = self.ident()
        self.assertEqual((i["name"], i["dex"]), ("Pikachu api agent", 25))
        self.assertEqual((self.ident("rev")["name"], self.ident("rev")["dex"]), ("Homer rev agent", None))
        self.assertEqual(orch.validate_git_cfg({"agent_pokemon": {"a": "Mew"}}), [])
        for bad in ({"a": "Mew\nX"}, {"a": "${{ x }}"}, {"a": ""}, ["Mew"]):
            self.assertTrue(orch.validate_git_cfg({"agent_pokemon": bad}), bad)

    def test_off_switch(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_identity=False))
        self.assertIn("agent_identity is false", self.err("git", "identity"))
        self.assertNotIn("commit with:", self.cli("task", "start", "T2")[1])

    def test_task_start_line(self):
        self.patch_run(lambda r: r["tasks"]["T1"].update(status="pending"))
        out = self.cli("task", "start", "T1")[1]
        self.assertIn(
            "commit with: git -c 'user.name=Machamp api agent' -c user.email=ch.v+api@example.com commit", out
        )

    def test_pr_open_identity_warnings(self):
        self.fake.git_on("log ", "ch.v+api@example.com\n")
        self.assertEqual(self.open_pr()["identity_warnings"], [])

    def test_pr_open_identity_warning_present(self):
        self.fake.git_on("log ", "ch.v+api@example.com\nme@real.com\n")
        w = self.open_pr()["identity_warnings"]
        self.assertEqual(len(w), 1)
        self.assertIn("me@real.com", w[0])

    def test_pr_open_no_warnings_when_off(self):
        self.patch_run(lambda r: r["git"]["config"].update(agent_identity=False))
        self.fake.git_on("log ", "me@real.com\n")
        self.assertEqual(self.open_pr()["identity_warnings"], [])

    def test_merge_co_author_trailers(self):
        self.open_pr()
        self.set_view()
        self.review("approve", body="ok")
        self.fake.git_on("log ", "ch.v+api@example.com\nch.v+guardian@example.com\n")
        out = self.j("pr", "merge", "T1", "--dry-run")
        argv = out["commands"][0]["argv"]
        body = argv[argv.index("--body") + 1]
        self.assertEqual(body.splitlines(), out["co_authors"])
        self.assertNotIn("api agent", body)
        self.assertIn("Co-authored-by: Blastoise guardian agent <ch.v+guardian@example.com>", body)

    def test_merge_no_trailers_when_author_only(self):
        self.open_pr()
        self.set_view()
        self.review("approve", body="ok")
        self.fake.git_on("log ", "ch.v+api@example.com\n")
        self.assertNotIn("--body", self.j("pr", "merge", "T1", "--dry-run")["commands"][0]["argv"])

    def test_config_validation(self):
        for bad in ({"agent_identity": "yes"}, {"agent_email_mode": "x"}, {"agent_emails": {"a": "nope"}}):
            self.assertTrue(orch.validate_git_cfg(bad), bad)
        self.assertEqual(
            orch.validate_git_cfg(
                {
                    "agent_identity": False,
                    "agent_email_mode": "same",
                    "agent_name_format": "{agent}",
                    "agent_owner": "",
                    "agent_emails": {"a": "a@b.c"},
                }
            ),
            [],
        )
        d = json.loads((SCRIPT.parent.parent / "config/defaults.json").read_text())["git"]
        self.assertEqual((d["agent_identity"], d["agent_email_mode"], d["agent_emails"]), (True, "plus", {}))


class DeployTests(V2Base):
    def setUp(self):
        super().setUp()
        self.fake.gh_on("api user --jq", "alice\n")
        self.fake.gh_on("users/alice", "42\n")
        self.fake.gh_on("secret list", json.dumps([{"name": "VERCEL_TOKEN"}]))
        self.fake.gh_on("variable list", orch.OrchError("gh variable: HTTP 403"))

    def plan(self, ans=ANS, *flags, rc=0):
        return self.j("deploy", "plan", "--answers", "-", *flags, rc=rc, stdin=json.dumps(ans))

    def test_vercel_plan(self):
        out = self.plan()
        self.assertEqual(out["template"], "workflows/deploy-vercel.yml")
        self.assertTrue(out["approval_required"])
        self.assertEqual(
            [f["path"] for f in out["files"]],
            [".github/workflows/deploy-staging.yml", ".github/workflows/deploy-production.yml"],
        )
        ids = [c["id"] for c in out["settings_commands"]]
        self.assertEqual(ids, ["env-staging", "env-production", "var-production-VERCEL_ORG_ID"])
        tok = [c for c in out["credentials"] if c["name"] == "VERCEL_TOKEN" and c["environment"] == "production"][0]
        self.assertEqual(tok["store"], "gh secret set VERCEL_TOKEN -R o/r --env production")
        self.assertIs(tok["present"], True)
        proj = [c for c in out["credentials"] if c["name"] == "VERCEL_PROJECT_ID"][0]
        self.assertIsNone(proj["present"])  # 403 -> null
        blob = json.dumps(out)
        self.assertNotIn("--body", json.dumps([c["store"] for c in out["credentials"]]))
        self.assertIn("--body", blob)  # only the non-secret variable command
        self.assertEqual(self.run_json()["deploy"]["answers"]["target"], "vercel")
        self.assertFalse(any("-X" in a and ("POST" in a or "PUT" in a) for a, _ in self.fake.gh_calls))

    def test_write_renders_per_env_and_no_overwrite(self):
        out = self.plan(ANS, "--write")
        stg = (self.proj / ".github/workflows/deploy-staging.yml").read_text()
        prod = (self.proj / ".github/workflows/deploy-production.yml").read_text()
        self.assertIn("environment: staging", stg)
        self.assertNotIn("__ORCH_", stg)
        self.assertIn("https://p.example", prod)
        self.assertNotIn("__ORCH_", prod)
        self.assertTrue(all(f["written"] for f in out["files"]))
        out = self.plan(ANS, "--write")
        self.assertTrue(all(f["action"] == "skip-exists" for f in out["files"]))

    def test_invalid_answers(self):
        for bad, why in (
            ({**ANS, "target": "heroku"}, "target"),
            ({**ANS, "environments": []}, "environments"),
            ({**ANS, "smoke_urls": {"staging": "x"}}, "smoke_urls"),
            ({"target": "aws", "environments": ["p"], "smoke_urls": {"p": "u"}}, "deploy_cmd"),
        ):
            self.assertIn(
                f"invalid answers: {why}", self.err("deploy", "plan", "--answers", "-", stdin=json.dumps(bad))
            )

    def test_apply_needs_both_flags_and_runs_env_commands(self):
        self.assertEqual(self.cli("deploy", "plan", "--answers", "-", "--yes", stdin=json.dumps(ANS))[0], 2)
        out = self.plan(ANS, "--apply", "--yes")
        self.assertTrue(out["applied"])
        envcall = [(a, i) for a, i in self.fake.gh_calls if "environments/production" in " ".join(a)][0]
        body = json.loads(envcall[1])
        self.assertEqual(body["reviewers"], [{"type": "User", "id": 42}])
        self.assertEqual(body["deployment_branch_policy"]["protected_branches"], True)
        self.assertFalse([a for a, _ in self.fake.gh_calls if a[:2] == ["secret", "set"]])

    def test_apply_failure_exit_1_with_results(self):
        self.fake.gh_on("environments/production", orch.OrchError("gh api: HTTP 500"))
        code, out, err = self.cli("deploy", "plan", "--answers", "-", "--apply", "--yes", stdin=json.dumps(ANS))
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["results"][-1]["ok"])

    def test_private_free_plan_warns_and_continues(self):
        self.fake.gh_on("environments/", orch.OrchError("gh api: Upgrade to Pro (HTTP 403)"))
        out = self.plan(ANS, "--apply", "--yes")
        self.assertTrue(any("deploys are NOT gated by GitHub" in w for w in out["warnings"]))

    def test_unresolvable_approver(self):
        self.fake.gh_on("users/alice", orch.OrchError("gh api: Not Found"))
        self.assertIn("cannot resolve approver", self.err("deploy", "plan", "--answers", "-", stdin=json.dumps(ANS)))

    def test_pages_forced_env_and_other_target(self):
        out = self.plan(
            {
                "target": "pages",
                "environments": ["production"],
                "build_cmd": "npm run build",
                "output_dir": "dist",
                "smoke_urls": {"production": "https://x.github.io"},
            }
        )
        self.assertEqual(out["environments"], ["github-pages"])
        self.assertTrue(any("overridden" in w for w in out["warnings"]))
        self.assertIn("pages-source", [c["id"] for c in out["settings_commands"]])
        out = self.plan(
            {
                "target": "other",
                "environments": ["production"],
                "custom_credentials": [{"name": "X_KEY", "kind": "secret", "obtain": "somewhere"}],
            }
        )
        self.assertEqual((out["files"], out["template"]), ([], None))
        self.assertTrue(any("no template for target 'other'" in w for w in out["warnings"]))
        self.assertEqual(out["credentials"][0]["store"], "gh secret set X_KEY -R o/r --env production")


class GuardTests(V2Base):
    cur = "feature"

    def setUp(self):
        super().setUp()
        self.fake.git_on("rev-parse --abbrev-ref HEAD", lambda a, i: self.cur + "\n")

    def guard(self, cmd, agent=None, **extra):
        o = io.StringIO()
        p = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(self.proj)}
        if agent:
            p["agent_type"] = agent
        p.update(extra)
        with redirect_stdout(o):
            orch.hook_pretool(orch.Ctx(), p)
        if not o.getvalue():
            return None
        h = json.loads(o.getvalue())["hookSpecificOutput"]
        self.assertTrue(h["permissionDecisionReason"].startswith("agent-orchestrator: "))
        return h["permissionDecision"], h["permissionDecisionReason"]

    def denied(self, cmd, text, **kw):
        r = self.guard(cmd, **kw)
        self.assertIsNotNone(r, cmd)
        self.assertEqual(r[0], "deny", cmd)
        self.assertIn(text, r[1], cmd)

    def test_d1_force_push(self):
        for c in (
            "git push -f",
            "git push --force origin x",
            "git push --force-with-lease origin x",
            "git push origin +x:y",
            "git push --mirror",
            "git push -fu origin x",
            "git push --force-if-includes",
        ):
            self.denied(c, "force-push is never allowed")
        self.denied('bash -c "git push -f"', "force-push")
        self.assertIsNone(self.guard("git push -u origin feature"))

    def test_d2_push_to_base(self):
        for c in (
            "git push origin main",
            "git push origin HEAD:main",
            "git push origin :main",
            "git push origin refs/heads/main",
            "git push origin feature:main",
            "git push --all",
            "git push --delete origin main",
            "git push origin '*:main'",
        ):
            self.denied(c, "pushing to main is not allowed; open a PR: orch.py pr open <task>")
        self.assertIsNone(self.guard("git push origin feature"))
        self.assertIsNone(self.guard("git push"))  # bare push on a feature branch
        self.assertIsNone(self.guard("git push origin HEAD"))

    def test_d2_bare_push_on_base_and_chains(self):
        GuardTests.cur = "main"
        try:
            self.denied("git push", "pushing to main")
            self.denied("git push origin", "pushing to main")
            self.denied("git push origin HEAD", "pushing to main")
            self.denied("git -C x push", "pushing to main")
        finally:
            GuardTests.cur = "feature"
        self.denied("echo hi && git push origin main", "pushing to main")
        self.denied("FOO=1 sudo git -c a=b push origin main", "pushing to main")
        self.denied("git add . ; git commit -m x | cat\ngit push origin main", "pushing to main")
        self.denied("eval 'git push origin main'", "pushing to main")
        self.denied("git --git-dir=.git push origin main", "pushing to main")
        self.denied("git push origin main 2>&1", "pushing to main")
        self.assertIsNone(self.guard('git commit -m "git push origin main"'))

    def test_base_follows_run_base_branch(self):
        self.patch_run(lambda r: r.setdefault("git", {}).update(base_branch="trunk"))
        self.denied("git push origin trunk", "pushing to trunk")
        self.assertIsNone(self.guard("git push origin main"))

    def test_d3_raw_merge_and_d4_admin(self):
        self.denied("gh pr merge 3 --squash", "merge through orch.py pr merge")
        self.denied("gh -R o/r pr merge 3", "merge through orch.py pr merge")
        self.denied("gh pr view 3 --admin", "--admin bypasses protection")
        self.assertIsNone(self.guard("gh pr view 3"))

    def test_d5_statuses_and_deployments(self):
        self.denied("gh api repos/o/r/statuses/abc -f state=success", "set only by orch.py")
        self.denied("gh api repos/o/r/actions/runs/1/pending_deployments", "set only by orch.py")
        self.assertIsNone(self.guard("gh api repos/o/r/pulls"))

    def test_d6_subagent_only_actions(self):
        orch_py = f'python3 "{SCRIPT}"'
        for c in (
            f"{orch_py} pr merge T1",
            f"{orch_py} git plan --apply --yes",
            f"{orch_py} deploy plan --answers a --apply --yes",
        ):
            self.denied(c, "only the orchestrator (main session)", agent="orch-demo-api")
            self.assertIsNone(self.guard(c))  # main session allowed
        self.assertIsNone(self.guard(f"{orch_py} git plan", agent="orch-demo-api"))

    def test_d7_d8_review_and_open_identity(self):
        orch_py = f"python3 {SCRIPT}"
        self.denied(f"{orch_py} pr review T1 --verdict approve", "authors cannot review", agent="orch-demo-api")
        self.assertIsNone(self.guard(f"{orch_py} pr review T1 --verdict approve", agent="orch-demo-rev"))
        self.denied(f"{orch_py} pr open T1", "only open PRs for your own tasks", agent="orch-demo-rev")
        self.assertIsNone(self.guard(f"{orch_py} pr open T1", agent="orch-demo-api"))
        self.assertIsNone(self.guard(f"{orch_py} --project x pr open T1 --title t", agent="orch-demo-api"))
        self.assertIsNone(self.guard(f"{orch_py} pr review T1 --verdict approve", agent="Explore"))

    def test_a1_ask(self):
        for c in (
            "gh secret set X",
            "gh variable delete Y",
            "gh workflow run deploy.yml",
            "gh repo edit o/r --x",
            "gh release create v1",
            "gh api -X PUT repos/o/r/rulesets/1",
            "gh api --method=DELETE repos/o/r/branches/main/protection",
            "gh api repos/o/r/environments/prod -f x=1",
            "gh api -XPATCH repos/o/r/pages",
        ):
            r = self.guard(c)
            self.assertEqual(r[0], "ask", c)
            self.assertIn("needs explicit user approval", r[1])
        self.assertIsNone(self.guard("gh api repos/o/r/rulesets"))  # GET
        self.assertIsNone(self.guard("gh api -X POST repos/o/r/issues"))
        self.assertIsNone(self.guard("gh secret list"))

    def test_parse_failure_fails_closed_only_when_risky(self):
        r = self.guard("git push origin 'main")
        self.assertEqual((r[0], r[1]), ("ask", "agent-orchestrator: could not parse command"))
        self.assertIsNone(self.guard("echo 'oops"))

    def test_deny_wins_and_is_logged(self):
        r = self.guard("gh secret set X && git push -f")
        self.assertEqual(r[0], "deny")
        ev = (self.proj / ".claude/orchestrator/runs/demo/events.jsonl").read_text()
        self.assertIn("git_guard_denied", ev)

    def test_noop_outside_git_repo(self):
        self.fake.git_on("rev-parse --is-inside-work-tree", CP("", 128))
        self.assertIsNone(self.guard("git push -f"))

    def test_write_tools_unchanged(self):
        o = io.StringIO()
        with redirect_stdout(o):
            orch.hook_pretool(orch.Ctx(), {"tool_name": "Read", "tool_input": {}})
        self.assertEqual(o.getvalue(), "")

    def test_hooks_json_has_bash_entry_and_keeps_write_entry(self):
        hooks = json.loads((ROOT / "plugin/hooks/hooks.json").read_text())["hooks"]["PreToolUse"]
        self.assertEqual(hooks[0]["matcher"], "Write|Edit|MultiEdit|NotebookEdit")
        self.assertEqual(hooks[1]["matcher"], "Bash")
        self.assertIn("hook pretool", hooks[1]["hooks"][0]["command"])


if __name__ == "__main__":
    unittest.main()


class FetchSpritesTests(unittest.TestCase):
    FETCH = ROOT / "scripts" / "fetch_pokemon_sprites.py"

    def run_fetch(self, *args):
        p = subprocess.run([sys.executable, str(self.FETCH), *args], capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr

    def test_dry_run_prints_urls(self):
        with tempfile.TemporaryDirectory() as d:
            rc, out, _ = self.run_fetch("--dry-run", "--dest", d, "--pokemon", "Pikachu")
        self.assertEqual(rc, 0)
        self.assertIn("official-artwork/25.png", out)

    def test_all_dry_run(self):
        with tempfile.TemporaryDirectory() as d:
            rc, out, _ = self.run_fetch("--dry-run", "--dest", d, "--all")
        self.assertEqual(rc, 0)
        self.assertIn("official-artwork/376.png", out)

    def test_refuses_dest_inside_repo(self):
        rc, _, err = self.run_fetch("--dry-run", "--dest", str(ROOT / "avatars"), "--pokemon", "Mew")
        self.assertNotEqual(rc, 0)
        self.assertIn("inside the repo", err)
