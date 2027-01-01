#!/usr/bin/env python3
"""Read-only reverse reference inventory for a trusted skill or software checkout."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
from posixpath import normpath
import re
import subprocess

# Only source, public instructions and tests. No history, state or binary data.
ALLOWED = {".md", ".py", ".sh", ".js", ".mjs", ".ts", ".tsx", ".yaml", ".yml", ".toml"}
SKIP = {".git", ".byte-os", "node_modules", "runtime", "dist", "vendor", "pstack", "__pycache__"}


def inventory(root, changed):
    root = root.resolve(strict=True)
    paths = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root)
    names = set()
    for path in paths.decode("utf8", "replace").split("\0"):
        p = Path(path)
        if p.suffix in ALLOWED and not SKIP.intersection(p.parts) and (p.parts[0] in
                {"skills", "apps", "shared", "scripts", "tests", "docs", "src", "lib", "packages"}
                or len(p.parts) == 1):
            names.add(path)
    for path in changed:
        if path not in names or not (root / path).is_file():
            raise ValueError("provide a listed source file relative to the checkout")
    # Do not expand a reference to every file with the same name.
    aliases = defaultdict(set)
    for path in names:
        p = Path(path)
        aliases[p.name].add(path)
        if p.name == "SKILL.md":
            aliases[p.parent.name].add(path)

    edges = defaultdict(set)
    for path in names:
        p = root / path
        if not p.is_file() or p.resolve() != p or p.stat().st_size > 512000:
            continue
        code = p.read_text(errors="replace")
        for token in re.findall(r"[\w./-]+", code):
            token = token.rstrip(".")
            dest = normpath(str(Path(path).parent / token)) if "/" in token and not token.startswith("/") else None
            if token in names:
                edges[token].add(path)
            elif dest in names:
                edges[dest].add(path)
            elif len(aliases.get(token, ())) == 1 and len(token) > 3:
                edges[next(iter(aliases[token]))].add(path)
        if p.suffix == ".py":
            for name in re.findall(r"(?m)^\s*(?:import|from)\s+([a-zA-Z_]\w*)", code):
                candidates = aliases.get(name + ".py", ())
                if len(candidates) == 1:
                    edges[next(iter(candidates))].add(path)
        if path.startswith("shared/"):
            edges[path].update(n for n in names if n.startswith("skills/") and n.endswith("/references/" + p.name))
    seen = set(changed)
    frontier = set(seen)
    levels = []
    while frontier:
        frontier = {other for src in frontier for other in edges[src]} - seen
        if frontier:
            levels.append(sorted(frontier))
            seen.update(frontier)
    return {"changed": sorted(set(changed)), "consumerLayers": levels,
            "check": "Possible dependencies only. Inspect contracts, indirect runtime users, tests, installed copies and one unaffected case."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument("changed", nargs="+")
    args = parser.parse_args()
    print(json.dumps(inventory(args.project, args.changed), ensure_ascii=False, indent=2))
