"""The docs point at things that exist: relative links, heading anchors and make targets."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".git", ".claude", ".hallmark", ".venv", "dist", "plugin-everyday"}
DOCS = [p for p in ROOT.rglob("*.md") if not SKIP & set(p.relative_to(ROOT).parts)]
FENCE = re.compile(r"^(`{3,}|~{3,}).*?^\1\s*$", re.M | re.S)


def slug(heading):
    """The anchor GitHub gives a heading."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path):
    return {slug(h) for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", FENCE.sub("", path.read_text()), re.M)}


class DocsTests(unittest.TestCase):
    def test_relative_links_resolve(self):
        broken = []
        for doc in DOCS:
            text = re.sub(r"`[^`\n]*`", "", FENCE.sub("", doc.read_text()))
            for target in re.findall(r"\]\(([^)\s]+)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
                if re.match(r"[a-z][a-z0-9+.-]*:", target):
                    continue
                path, _, anchor = target.partition("#")
                file = (doc.parent / path).resolve() if path else doc
                if not file.exists() or (anchor and file.suffix == ".md" and anchor not in anchors(file)):
                    broken.append(f"{doc.relative_to(ROOT)}: {target}")
        self.assertEqual(broken, [])

    def test_make_targets_exist(self):
        targets = set(re.findall(r"^([a-z-]+):", (ROOT / "Makefile").read_text(), re.M))
        for doc in DOCS:
            text = doc.read_text()
            code = "\n".join(m.group(0) for m in FENCE.finditer(text))
            named = set(re.findall(r"`make ([a-z-]+)`", text) + re.findall(r"^(?:\$ )?make ([a-z-]+)", code, re.M))
            self.assertEqual(named - targets, set(), doc.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
