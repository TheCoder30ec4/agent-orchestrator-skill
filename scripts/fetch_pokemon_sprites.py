#!/usr/bin/env python3
"""Download Pokemon official artwork to use as agent avatars (account profile pictures).

The artwork belongs to Nintendo / Game Freak / The Pokemon Company. This script is for
personal avatar use only. Do not commit the images or redistribute them in a repo; the
destination is refused if it is inside this checkout.

Usage: fetch_pokemon_sprites.py [--dest DIR] (--all | --pokemon NAME...) [--dry-run]
"""

import argparse
import importlib.util
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ORCH = REPO / "plugin" / "skills" / "orchestrate" / "scripts" / "orch.py"
URL = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/{}.png"


def load_orch():
    spec = importlib.util.spec_from_file_location("orch_table", ORCH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dest", default="~/.claude/orchestrator/avatars")
    ap.add_argument("--pokemon", nargs="+", metavar="NAME")
    ap.add_argument("--all", action="store_true", help="every Pokemon in ROLE_POKEMON")
    ap.add_argument("--dry-run", action="store_true", help="print URLs only")
    a = ap.parse_args()
    if bool(a.all) == bool(a.pokemon):
        ap.error("give exactly one of --all or --pokemon")
    dest = Path(a.dest).expanduser().resolve()
    if dest == REPO or REPO in dest.parents:
        sys.exit(
            f"error: dest {dest} is inside the repo checkout; artwork is copyrighted and must stay out of the repo"
        )
    o = load_orch()
    lower = {k.lower(): (k, v) for k, v in o.POKEMON.items()}
    names = sorted(set(o.ROLE_POKEMON.values())) if a.all else a.pokemon
    ok = skipped = 0
    failed = []
    for n in names:
        if n.lower() not in lower:
            failed.append(f"{n} (unknown Pokemon)")
            continue
        name, dex = lower[n.lower()]
        url, out = URL.format(dex), dest / f"{name.lower()}.png"
        if a.dry_run:
            print(f"{name}: {url} -> {out}")
        elif out.exists():
            skipped += 1
        else:
            try:
                dest.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(url, timeout=10) as r:
                    out.write_bytes(r.read())
                ok += 1
            except Exception as e:  # noqa: BLE001
                failed.append(f"{name} ({e})")
    if not a.dry_run:
        print(f"downloaded {ok}, skipped {skipped}, failed {len(failed)} -> {dest}")
    for f in failed:
        print(f"failed: {f}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
