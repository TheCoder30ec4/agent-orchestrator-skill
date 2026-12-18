"""Tests for build_variants.py, install.py auto-update, name derivation, version sync."""

import argparse
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


bv = load("build_variants", "scripts/build_variants.py")
inst = load("install_py", "install.py")
orch = load("orch_mod", "plugin/skills/orchestrate/scripts/orch.py")


def quiet(f, *a, **k):
    with redirect_stdout(io.StringIO()) as buf:
        r = f(*a, **k)
    return r, buf.getvalue()


def fixture(root):
    (root / "plugin/a/drop").mkdir(parents=True)
    (root / "plugin/a/keep.txt").write_text("keep")
    (root / "plugin/a/drop/x.txt").write_text("x")
    (root / "plugin/b.txt").write_text("orig")
    (root / "plugin/__pycache__").mkdir()
    (root / "plugin/__pycache__/z.pyc").write_text("z")
    (root / "variants/everyday/sub").mkdir(parents=True)
    (root / "variants/everyday/exclude.txt").write_text("a/drop\n")
    (root / "variants/everyday/b.txt").write_text("over")
    (root / "variants/everyday/sub/new.txt").write_text("new")


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.root = Path(self.t.name)
        fixture(self.root)

    def tearDown(self):
        self.t.cleanup()

    def test_build_rules_and_determinism(self):
        out = self.root / "plugin-everyday"
        out.mkdir()
        (out / "stale.txt").write_text("old")
        quiet(bv.main, [], self.root)
        first = bv.files(out)
        self.assertEqual(first, {"a/keep.txt", "b.txt", "sub/new.txt"})
        self.assertEqual((out / "b.txt").read_text(), "over")
        quiet(bv.main, [], self.root)
        self.assertEqual(bv.files(out), first)

    def test_check_pass_and_fail(self):
        quiet(bv.main, [], self.root)
        self.assertEqual(quiet(bv.main, ["--check"], self.root)[0], 0)
        (self.root / "plugin-everyday/b.txt").write_text("tampered")
        r, o = quiet(bv.main, ["--check"], self.root)
        self.assertEqual(r, 1)
        self.assertIn("differs: b.txt", o)
        (self.root / "plugin-everyday/b.txt").write_text("over")
        (self.root / "plugin-everyday/extra.txt").write_text("e")
        self.assertIn("extra: extra.txt", quiet(bv.main, ["--check"], self.root)[1])

    def test_check_fails_when_output_missing(self):
        self.assertEqual(quiet(bv.main, ["--check"], self.root)[0], 1)

    @unittest.skipUnless((ROOT / "plugin-everyday").exists(), "plugin-everyday/ not built yet")
    def test_repo_everyday_in_sync(self):
        r, o = quiet(bv.main, ["--check"])
        self.assertEqual(r, 0, o)


class AutoUpdateTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.t.name
        self.s = Path(self.t.name) / "settings.json"
        self.old_run, self.old_which = inst.run, inst.shutil.which

    def tearDown(self):
        inst.run, inst.shutil.which = self.old_run, self.old_which
        if self.old is None:
            os.environ.pop("CLAUDE_CONFIG_DIR")
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.old
        self.t.cleanup()

    def args(self, **k):
        d = dict(scope="user", project=self.t.name, variant="dev", local=False, no_auto_update=False)
        return argparse.Namespace(**{**d, **k})

    def test_merge_preserves_keys_and_backs_up(self):
        self.s.write_text(json.dumps({"theme": "dark", "extraKnownMarketplaces": {"other": {"x": 1}}}))
        _, out = quiet(inst.enable_auto_update, self.args())
        d = json.loads(self.s.read_text())
        self.assertEqual(d["theme"], "dark")
        self.assertEqual(d["extraKnownMarketplaces"]["other"], {"x": 1})
        self.assertEqual(
            d["extraKnownMarketplaces"]["agent-orchestrator"],
            {"source": {"source": "github", "repo": "TheCoder30ec4/agent-orchestrator-skill"}, "autoUpdate": True},
        )
        self.assertNotIn(
            "agent-orchestrator",
            json.loads(self.s.with_name("settings.json.bak").read_text()).get("extraKnownMarketplaces", {}),
        )
        self.assertIn("autoUpdate", out)

    def test_create_when_missing_and_project_scope(self):
        quiet(inst.enable_auto_update, self.args())
        self.assertTrue(self.s.exists())
        proj = Path(self.t.name) / "proj"
        quiet(inst.enable_auto_update, self.args(scope="project", project=str(proj)))
        self.assertTrue((proj / ".claude/settings.json").exists())

    def test_invalid_json_untouched(self):
        self.s.write_text("{nope")
        quiet(inst.enable_auto_update, self.args())
        self.assertEqual(self.s.read_text(), "{nope")

    def test_install_flow_mocked(self):
        calls = []
        inst.run = lambda cmd: calls.append(cmd) or 0
        inst.shutil.which = lambda n: "/bin/claude"
        for kw, expect_au in (({}, True), ({"local": True}, False), ({"no_auto_update": True}, False)):
            self.s.unlink(missing_ok=True)
            calls.clear()
            with self.assertRaises(SystemExit) as e:
                quiet(inst.install_plugin, self.args(variant="everyday", **kw))
            self.assertEqual(e.exception.code, 0)
            self.assertIn("agent-orchestrator-everyday@agent-orchestrator", calls[-1])
            self.assertEqual(self.s.exists(), expect_au)
            self.assertEqual(calls[0][4], str(inst.ROOT) if kw.get("local") else inst.REPO)

    def test_claude_missing_exits(self):
        inst.shutil.which = lambda n: None
        with self.assertRaises(SystemExit):
            inst.install_plugin(self.args())
        self.assertFalse(self.s.exists())


class NameAndVersionTests(unittest.TestCase):
    def test_plugin_name_derivation(self):
        self.assertEqual(orch.plugin_name(), "agent-orchestrator-dev")
        with tempfile.TemporaryDirectory() as t:
            sd = Path(t) / "skills" / "orchestrate"
            (Path(t) / ".claude-plugin").mkdir()
            pj = Path(t) / ".claude-plugin/plugin.json"
            pj.write_text('{"name": "agent-orchestrator-everyday"}')
            old = orch.SKILL_DIR
            orch.SKILL_DIR = sd
            try:
                self.assertEqual(orch.plugin_name(), "agent-orchestrator-everyday")
                pj.write_text("bad")
                self.assertEqual(orch.plugin_name(), "agent-orchestrator-dev")
            finally:
                orch.SKILL_DIR = old

    def test_skill_ref_uses_name(self):
        old = orch.IN_PLUGIN
        orch.IN_PLUGIN = True
        try:
            self.assertEqual(orch.skill_ref(), f"{orch.plugin_name()}:orchestrate")
        finally:
            orch.IN_PLUGIN = old

    def test_versions_single_source(self):
        dirs = ["plugin"] + (["plugin-everyday"] if (ROOT / "plugin-everyday").exists() else [])
        for d in dirs:
            v = json.loads((ROOT / d / ".claude-plugin/plugin.json").read_text())["version"]
            self.assertEqual(v, orch.VERSION, d)
        v = json.loads((ROOT / "variants/everyday/.claude-plugin/plugin.json").read_text())["version"]
        self.assertEqual(v, orch.VERSION, "variants/everyday")
        m = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertNotIn("version", m)
        self.assertEqual(
            [p["name"] for p in m["plugins"]],
            ["agent-orchestrator-dev", "agent-orchestrator-everyday", "agent-orchestrator-lite"],
        )
        for p in m["plugins"]:
            self.assertNotIn("version", p)
        self.assertIn(f"## [{orch.VERSION}]", (ROOT / "CHANGELOG.md").read_text())


if __name__ == "__main__":
    unittest.main()
