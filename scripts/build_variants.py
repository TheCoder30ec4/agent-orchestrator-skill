#!/usr/bin/env python3
"""Generate plugin-everyday/ from plugin/ + variants/everyday/.

  python3 scripts/build_variants.py          # regenerate plugin-everyday/
  python3 scripts/build_variants.py --check  # exit 1 if committed output is stale

Rule: copy plugin/, drop paths listed in variants/everyday/exclude.txt, then copy every
other file under variants/everyday/ over the same relative path. __pycache__ is ignored.
"""

import argparse
import filecmp
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def build(root, out):
    src, var = root / "plugin", root / "variants" / "everyday"
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=IGNORE)
    ex = var / "exclude.txt"
    for line in ex.read_text().splitlines() if ex.exists() else []:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        t = out / line
        if t.is_dir():
            shutil.rmtree(t)
        elif t.exists():
            t.unlink()
        else:
            sys.exit(f"exclude.txt: {line} not found under plugin/")
    for f in sorted(var.rglob("*")):
        rel = f.relative_to(var)
        if not f.is_file() or rel == Path("exclude.txt") or "__pycache__" in rel.parts or f.name == ".DS_Store":
            continue
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out / rel)


def files(d):
    return {
        p.relative_to(d).as_posix()
        for p in d.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"
    }


def diff(a, b):
    fa, fb = (files(a) if a.exists() else set()), files(b)
    d = [f"missing: {f}" for f in sorted(fb - fa)] + [f"extra: {f}" for f in sorted(fa - fb)]
    return d + [f"differs: {f}" for f in sorted(fa & fb) if not filecmp.cmp(a / f, b / f, shallow=False)]


def main(argv=None, root=ROOT):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    out = root / "plugin-everyday"
    if not a.check:
        build(root, out)
        print(f"built {out} ({len(files(out))} files)")
        return 0
    with tempfile.TemporaryDirectory() as t:
        fresh = Path(t) / "plugin-everyday"
        build(root, fresh)
        d = diff(out, fresh)
    if d:
        print("plugin-everyday/ is stale; run: python3 scripts/build_variants.py\n" + "\n".join(d[:30]))
        return 1
    print("plugin-everyday/ is in sync")
    return 0


if __name__ == "__main__":
    sys.exit(main())
