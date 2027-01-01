#!/usr/bin/env bash
# Install byte skills into the current user's skill directories.
# Usage: ./install.sh [--target DIR]... [--all] [--bridge] [--check]
# Default target: ~/.agents/skills (read by ZCode and OpenAI-compatible harnesses).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGETS=()
CHECK_ONLY=0
BRIDGE_RUNTIME=0
ALL_TARGETS=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      [[ $# -ge 2 && -n "$2" ]] || { echo "--target requires a directory" >&2; exit 2; }
      TARGETS+=("$2")
      shift 2
      ;;
    --all)
      TARGETS+=("${HOME}/.agents/skills" "${HOME}/.codex/skills")
      if [[ -d "${HOME}/.gemini/config/skills" ]]; then
        TARGETS+=("${HOME}/.gemini/config/skills")
      fi
      ALL_TARGETS=1
      shift
      ;;
    --check)
      CHECK_ONLY=1
      shift
      ;;
    --bridge)
      BRIDGE_RUNTIME=1
      shift
      ;;
    *)
      echo "unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  TARGETS+=("${HOME}/.agents/skills")
fi

if [[ $CHECK_ONLY -eq 0 ]]; then
  python3 "$REPO_DIR/scripts/prepare_package.py"
fi
python3 "$REPO_DIR/scripts/build_bridge_runtime.py" --check

if [[ $CHECK_ONLY -eq 1 ]]; then
  python3 "$REPO_DIR/scripts/sync_shared_references.py" --check
else
  python3 "$REPO_DIR/scripts/sync_shared_references.py"
fi

for target in "${TARGETS[@]}"; do
  if [[ "$target" == "/" || "$target" == "$HOME" ]]; then
    echo "refusing unsafe skill target: $target" >&2
    exit 2
  fi
  if [[ $CHECK_ONLY -eq 1 ]]; then
    for skill_dir in "$REPO_DIR"/skills/*/; do
      name="$(basename "$skill_dir")"
      if ! diff -qr -x __pycache__ -x '*.pyc' -x node_modules "$skill_dir" "$target/$name" >/dev/null; then
        echo "out of sync: $target/$name" >&2
        exit 1
      fi
    done
    echo "verified installed skills -> $target"
    if [[ $BRIDGE_RUNTIME -eq 1 ]]; then
      python3 "$target/byte-bridge/scripts/bridge.py" doctor
    fi
    continue
  fi

  RETIRED_SKILLS=(
    byte-auto byte-brainstorm byte-build byte-design-supervise
    byte-discuss byte-future byte-plan byte-relay
    byte-research byte-review byte-status byte-team
  )
  mkdir -p "$target"
  for retired in "${RETIRED_SKILLS[@]}"; do
    if [[ -e "$target/$retired" ]]; then
      rm -rf "$target/$retired"
      echo "removed retired $retired from $target"
    fi
  done
  TARGET_BRIDGE=$BRIDGE_RUNTIME
  if [[ $TARGET_BRIDGE -eq 0 ]]; then
    if [[ -d "$target/byte-bridge/runtime/node_modules" ]]; then
      TARGET_BRIDGE=1
    elif [[ -f "$target/.byte-install.json" ]] && grep -q '"bridge": true' "$target/.byte-install.json" 2>/dev/null; then
      TARGET_BRIDGE=1
    fi
  fi
  for skill_dir in "$REPO_DIR"/skills/*/; do
    name="$(basename "$skill_dir")"
    # A live link to this checkout already contains the current release.
    # Preserve that choice on reinstall. Never remove the source itself.
    if [[ "$target/$name" -ef "$skill_dir" ]]; then
      echo "using source for $name -> $target"
      continue
    fi
    rm -rf "$target/$name"
    mkdir -p "$target/$name"
    tar -C "$skill_dir" --exclude='__pycache__' --exclude='*.pyc' --exclude='node_modules' -cf - . |
      tar -C "$target/$name" -xf -
    echo "installed $name -> $target/$name"
  done
  chmod +x "$target"/byte-bridge/scripts/*.py 2>/dev/null || true
  if [[ $TARGET_BRIDGE -eq 1 ]]; then
    python3 "$target/byte-bridge/scripts/bridge.py" bootstrap
  fi
  python3 - "$REPO_DIR" "$target" "$TARGET_BRIDGE" "$ALL_TARGETS" <<'PY'
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

repo_dir = Path(sys.argv[1]).resolve()
target_dir = Path(sys.argv[2]).resolve()
bridge_enabled = sys.argv[3] == "1"
all_targets = sys.argv[4] == "1"

def git_out(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo_dir), *args],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return ""

remote_url = git_out("remote", "get-url", "origin")
branch = git_out("rev-parse", "--abbrev-ref", "HEAD") or "main"
commit = git_out("rev-parse", "HEAD")

record = {
    "schema": 1,
    "sourceRepo": str(repo_dir),
    "remoteUrl": remote_url,
    "branch": branch,
    "installedCommit": commit,
    "installedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    "bridge": bridge_enabled,
    "allTargets": all_targets,
}
dest = target_dir / ".byte-install.json"
fd, tmp_name = tempfile.mkstemp(prefix=".byte-install.", dir=str(target_dir))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.chmod(tmp_name, 0o600)
    os.replace(tmp_name, dest)
except Exception:
    try:
        os.unlink(tmp_name)
    except OSError:
        pass
    raise
PY
done

cat <<'EOF'

Next steps:
  - ZCode / Codex-style harnesses: skills are picked up from the target dir.
  - byte-relay needs zstd on PATH to read DSH sessions: `brew install zstd`.
  - Use `./install.sh --all` for both ~/.agents/skills and ~/.codex/skills.
  - Add `--bridge` to install the bundled Bridge runtime dependencies (Node 24.15–24.x).
  - Add `--target DIR` for another harness (for example ~/.claude/skills).
  - Use `./install.sh --all --check` to verify installed-copy parity.
  - Use $byte-bridge for cross-chat cooperation; it preserves existing Byte ownership.
EOF
