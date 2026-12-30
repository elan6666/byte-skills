#!/usr/bin/env python3
"""Vendor an allowlisted, pinned copy of cursor/plugins pstack into byte-do.

Maintainer utility (stdlib only). Never renames or creates new top-level skill
directories under skills/; renames nested SKILL.md files to SKILL.pstack.md so
marketplace packaging never mistakes them for standalone skill templates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / "skills" / "byte-do" / "references" / "pstack"
MANIFEST_PATH = VENDOR_DIR / "manifest.json"
UPSTREAM_META_PATH = VENDOR_DIR / "UPSTREAM.json"
KEEP_FILES = {"manifest.json", "ADAPTER.md", "UPSTREAM.json"}

MD_LINK_RE = re.compile(r"(\]\([^)#]*?)SKILL\.md((?:#[^)]*)?\))")
SLASH_SKILL_RE = re.compile(r"(/)(SKILL\.md)(?![A-Za-z0-9_.-])")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_rel(raw: str) -> PurePosixPath:
    if not isinstance(raw, str) or not raw or raw.startswith("/") or "\\" in raw:
        raise ValueError(f"Unsafe relative path: {raw!r}")
    p = PurePosixPath(raw)
    if ".." in p.parts or "." in p.parts:
        raise ValueError(f"Relative path escapes root: {raw!r}")
    return p


def check_no_symlinks(base: Path, rel: PurePosixPath) -> Path:
    cur = base
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Symlink refused: {cur}")
    return cur


def rewrite_skill_links(data: bytes, rel_file: str) -> bytes:
    if not rel_file.endswith(".md"):
        return data
    text = data.decode("utf-8")
    updated = MD_LINK_RE.sub(r"\1SKILL.pstack.md\2", text)
    updated = SLASH_SKILL_RE.sub(r"\1SKILL.pstack.md", updated)
    return updated.encode("utf-8")


def git_info(repo: Path) -> tuple[str, str]:
    commit = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    date = subprocess.check_output(
        ["git", "-C", str(repo), "log", "-1", "--format=%cI"], text=True
    ).strip()
    return commit, date


def collect_items(manifest: dict) -> list[tuple[PurePosixPath, PurePosixPath]]:
    items: list[tuple[PurePosixPath, PurePosixPath]] = []
    seen_dest: set[str] = set()
    for section in ("extraFiles", "entries"):
        for item in manifest.get(section, []):
            src = safe_rel(item["source"])
            dst = safe_rel(item["file"])
            if dst.name == "SKILL.md":
                raise ValueError(f"Vendored file must not be named SKILL.md: {dst}")
            if src.name == "SKILL.md" and dst.name != "SKILL.pstack.md":
                raise ValueError(f"Expected SKILL.pstack.md destination for {src}, got {dst}")
            key = dst.as_posix()
            if key in seen_dest:
                raise ValueError(f"Duplicate destination in manifest: {key}")
            seen_dest.add(key)
            items.append((src, dst))
    return items


def build_expected(source_repo: Path, manifest: dict) -> tuple[dict[str, bytes], dict]:
    pstack_root = source_repo / manifest["upstream"]["path"]
    if not pstack_root.is_dir() or pstack_root.is_symlink():
        raise ValueError(f"Missing or symlinked upstream pstack dir: {pstack_root}")
    commit, date = git_info(source_repo)
    expected_commit = manifest["upstream"]["commit"]
    if commit != expected_commit:
        raise ValueError(
            f"Upstream commit mismatch: repo HEAD is {commit}, manifest pins {expected_commit}"
        )

    files_out: dict[str, bytes] = {}
    records: list[dict] = []
    for src_rel, dst_rel in collect_items(manifest):
        src_path = check_no_symlinks(pstack_root, src_rel)
        if not src_path.is_file():
            raise ValueError(f"Missing upstream file: {src_path}")
        raw = src_path.read_bytes()
        vendored = rewrite_skill_links(raw, dst_rel.as_posix())
        files_out[dst_rel.as_posix()] = vendored
        records.append(
            {
                "source": src_rel.as_posix(),
                "file": dst_rel.as_posix(),
                "upstreamSha256": sha256_bytes(raw),
                "vendoredSha256": sha256_bytes(vendored),
            }
        )

    records.sort(key=lambda r: r["file"])
    meta = {
        "schema": 1,
        "repo": manifest["upstream"]["repo"],
        "path": manifest["upstream"]["path"],
        "commit": commit,
        "date": date,
        "license": manifest["upstream"]["license"],
        "fileCount": len(records),
        "files": records,
    }
    return files_out, meta


def existing_vendored_files() -> set[str]:
    found: set[str] = set()
    if not VENDOR_DIR.exists():
        return found
    for path in VENDOR_DIR.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in vendor dir: {path}")
        if path.is_file():
            rel = path.relative_to(VENDOR_DIR).as_posix()
            if rel not in KEEP_FILES:
                found.add(rel)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Path to cursor/plugins checkout")
    parser.add_argument("--check", action="store_true", help="Verify without writing")
    args = parser.parse_args()

    source_repo = Path(args.source).resolve()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    files_out, meta = build_expected(source_repo, manifest)
    meta_bytes = (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    actual_files = existing_vendored_files()
    expected_keys = set(files_out.keys())
    drift: list[str] = []

    for extra in sorted(actual_files - expected_keys):
        drift.append(f"unexpected: {extra}")
    for rel in sorted(expected_keys):
        dest = VENDOR_DIR / rel
        if not dest.is_file() or dest.read_bytes() != files_out[rel]:
            drift.append(f"changed: {rel}")
    if not UPSTREAM_META_PATH.is_file() or UPSTREAM_META_PATH.read_bytes() != meta_bytes:
        drift.append("changed: UPSTREAM.json")

    if args.check:
        if drift:
            for item in drift:
                print(item, file=sys.stderr)
            return 1
        print(f"pstack vendor verified: {len(files_out)} files @ {meta['commit'][:12]}")
        return 0

    for extra in sorted(actual_files - expected_keys):
        (VENDOR_DIR / extra).unlink()
    for rel, content in files_out.items():
        dest = check_no_symlinks(VENDOR_DIR, safe_rel(rel))
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file() or dest.read_bytes() != content:
            dest.write_bytes(content)
    UPSTREAM_META_PATH.write_bytes(meta_bytes)
    print(f"vendored {len(files_out)} files from {meta['commit'][:12]} into {VENDOR_DIR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
