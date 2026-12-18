"""plugin-lite/ is the edition for Anthropic's plugin directory. Without Verified status the directory
refuses hooks, scripts and commands, so this fails when one gets in."""

import json
import re
import unittest
from pathlib import Path

LITE = Path(__file__).resolve().parent.parent / "plugin-lite"
FILES = [p for p in LITE.rglob("*") if p.is_file()]
TEXT = [p for p in FILES if p.suffix != ".png"]


class DirectoryEdition(unittest.TestCase):
    def test_only_allowed_files(self):
        for p in FILES:
            rel = p.relative_to(LITE).as_posix()
            ok = p.suffix == ".md" or rel in ("LICENSE", ".claude-plugin/plugin.json", ".claude-plugin/icon.png")
            self.assertTrue(ok, f"{rel} is not allowed in the directory edition")
            self.assertNotIn(p.name.lower(), ("claude.md", "claude.local.md", "agents.md"))
        self.assertLess(sum(p.stat().st_size for p in TEXT), 500 * 1024)

    def test_manifest_declares_nothing_that_runs(self):
        manifest = json.loads((LITE / ".claude-plugin/plugin.json").read_text())
        allowed = {"name", "version", "description", "keywords", "license", "author", "homepage", "repository"}
        self.assertEqual(set(manifest) - allowed, set())

    def test_no_commands_in_the_text(self):
        for p in TEXT:
            text = p.read_text(encoding="utf-8")
            self.assertFalse(text.startswith("#!"), p)
            for bad in (
                r"!`",
                r"\$\{?[A-Z_]{3,}",
                r"\b(python3?|node|bash|sh|npx|uvx|pip|npm|curl) [\w./\"-]+",
                r"(?m)^allowed-tools",
            ):
                self.assertIsNone(re.search(bad, text), f"{p.name}: {bad}")
            for lang in re.findall(r"(?m)^```(\w+)", text):
                self.assertIn(lang, ("text", "markdown", "json"), p)

    def test_readme_is_long_enough_and_links_resolve(self):
        prose = re.sub(r"(?s)```.*?```", "", (LITE / "README.md").read_text())
        self.assertGreaterEqual(len(prose.split()), 40)
        for p in LITE.rglob("*.md"):
            prose = re.sub(r"(?s)```.*?```", "", p.read_text())
            for link in re.findall(r"\]\(([^)#:]+)\)", prose):
                self.assertTrue((p.parent / link).exists(), f"{p.name}: {link}")


if __name__ == "__main__":
    unittest.main()
