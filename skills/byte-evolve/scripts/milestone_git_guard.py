#!/usr/bin/env python3
"""Clean milestone Git commit guard.

Scans staged or explicitly supplied repository paths and blocks:
- Oversized artifacts (> max_mb, default 5 MB)
- Model weights / raw biomedical archives (.h5ad, .pt, .ckpt, .safetensors, .pkl, .pickle, .npz > 1MB)
- Secret/credential patterns (API keys, private keys, tokens)
- Sealed/held-out split path indicators
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


FORBIDDEN_EXTS = frozenset({
    ".h5ad", ".pt", ".pth", ".ckpt", ".safetensors", ".bin",
    ".pkl", ".pickle", ".parquet", ".tar", ".gz", ".zip", ".dmg",
})

SECRET_PATTERNS = (
    ("openai_or_sk_key", re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("hf_token", re.compile(rb"\bhf_[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(rb"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b")),
    ("google_api_key", re.compile(rb"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("private_key_block", re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)

SEALED_PATH_HINTS = ("sealed_holdout", "blind_panel", "formal_holdout", "kolf21j_raw", ".env")


def scan_paths(repo: Path, rel_paths: list[str], *, max_mb: float = 5.0) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    checked = 0
    max_bytes = int(max_mb * 1024 * 1024)

    for rel in rel_paths:
        p = (repo / rel).resolve()
        if not p.is_file():
            continue
        checked += 1
        low = rel.lower()
        for hint in SEALED_PATH_HINTS:
            if hint in low:
                findings.append({"severity": "P0", "path": rel, "rule": "sealed_or_env_path", "detail": hint})
        ext = p.suffix.lower()
        size = p.stat().st_size
        if ext in FORBIDDEN_EXTS:
            findings.append({"severity": "P0", "path": rel, "rule": "forbidden_binary_ext", "detail": f"{ext} ({size} bytes)"})
        elif size > max_bytes:
            findings.append({"severity": "P0", "path": rel, "rule": "oversized_file", "detail": f"{size} > {max_bytes} bytes"})
        if size <= max_bytes and ext not in FORBIDDEN_EXTS:
            try:
                head = p.read_bytes()[:2_000_000]
            except OSError:
                continue
            if b"\x00" not in head[:4096]:
                for name, pat in SECRET_PATTERNS:
                    if pat.search(head):
                        findings.append({"severity": "P0", "path": rel, "rule": f"secret_pattern:{name}", "detail": "matched secret token pattern"})

    return {
        "ok": len(findings) == 0,
        "repo": str(repo),
        "checked_files": checked,
        "findings": findings,
    }


def list_staged_files(repo: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--max-mb", type=float, default=5.0)
    ap.add_argument("--staged", action="store_true", help="Scan git staged files")
    ap.add_argument("paths", nargs="*", help="Explicit repo-relative paths to scan")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    targets = list(args.paths)
    if args.staged:
        targets.extend(list_staged_files(repo))
    res = scan_paths(repo, sorted(set(targets)), max_mb=args.max_mb)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
