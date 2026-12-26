#!/usr/bin/env python3
"""Check and safely sync Byte Skills against its upstream Git repository.

Standard-library only. Fails closed on dirty source checkouts, never force-merges,
and degrades gracefully (`offline_skipped`, exit 0) when remote checks fail.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
from typing import Any

DEFAULT_TARGET = Path.home() / ".agents" / "skills"
DEFAULT_CACHE = Path.home() / ".cache" / "byte-skills" / "update-check.json"
DEFAULT_CONFIG = Path.home() / ".config" / "byte-skills" / "auto-update.json"
DEFAULT_APP_PATH = Path.home() / "Applications" / "Byte.app"
INSTALL_META_NAME = ".byte-install.json"
APP_BUILD_META_REL = Path("Contents/Resources/.byte-app-build.json")


def utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def atomic_write_json(path: Path, data: dict[str, Any], mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def load_auto_config(config_path: Path) -> dict[str, Any]:
    raw = read_json(config_path) or {}
    ttl = raw.get("ttlHours")
    ttl_hours = float(ttl) if isinstance(ttl, (int, float)) and ttl >= 0 else 12.0
    app_path_raw = raw.get("appPath")
    app_path = Path(app_path_raw).expanduser() if isinstance(app_path_raw, str) and app_path_raw.strip() else DEFAULT_APP_PATH
    return {
        "autoApply": bool(raw.get("autoApply", False)),
        "ttlHours": ttl_hours,
        "allTargets": raw.get("allTargets") if isinstance(raw.get("allTargets"), bool) else None,
        "bridge": raw.get("bridge") if isinstance(raw.get("bridge"), bool) else None,
        "updateApp": bool(raw.get("updateApp", False)),
        "appPath": app_path,
        "relaunchApp": bool(raw.get("relaunchApp", True)),
    }


def compute_desktop_tree_sha256(source_repo: Path) -> str:
    """Deterministic content hash over files bundled into Byte.app."""
    root = source_repo.resolve()
    files: list[Path] = []
    for rel_dir in ("apps/byte-desktop", "apps/byte-workbench/lib"):
        base = root / rel_dir
        if not base.is_dir():
            continue
        for fp in base.rglob("*"):
            if not fp.is_file() or fp.is_symlink():
                continue
            parts = fp.relative_to(root).parts
            if "node_modules" in parts or "__pycache__" in parts:
                continue
            if fp.name in ("desktop.test.mjs", "ui.browser.mjs", ".DS_Store"):
                continue
            files.append(fp)
    skills_dir = root / "skills"
    if skills_dir.is_dir():
        for fp in skills_dir.rglob("*"):
            if not fp.is_file() or fp.is_symlink():
                continue
            parts = fp.relative_to(root).parts
            if "node_modules" in parts or "__pycache__" in parts:
                continue
            if fp.suffix == ".mjs" or fp.name == "SKILL.md":
                files.append(fp)
    license_fp = root / "LICENSE"
    if license_fp.is_file() and not license_fp.is_symlink():
        files.append(license_fp)

    files.sort(key=lambda p: p.relative_to(root).as_posix())
    h = hashlib.sha256()
    for fp in files:
        rel = fp.relative_to(root).as_posix().encode("utf-8")
        h.update(rel)
        h.update(b"\0")
        h.update(hashlib.sha256(fp.read_bytes()).digest())
        h.update(b"\n")
    return h.hexdigest()


def check_app_status(
    source_repo: Path | None,
    app_path: Path = DEFAULT_APP_PATH,
) -> dict[str, Any]:
    resolved_app = app_path.expanduser()
    if platform.system() != "Darwin" and not resolved_app.exists():
        return {"status": "app_not_applicable", "appPath": str(resolved_app)}
    if not resolved_app.is_dir():
        return {"status": "app_not_installed", "appPath": str(resolved_app)}
    meta = read_json(resolved_app / APP_BUILD_META_REL)
    current_tree = compute_desktop_tree_sha256(source_repo) if source_repo and source_repo.is_dir() else ""
    if not meta or meta.get("schema") != 1:
        return {
            "status": "app_untracked",
            "appPath": str(resolved_app),
            "appVersion": None,
            "builtCommit": None,
            "builtTreeSha256": None,
            "currentTreeSha256": current_tree or None,
        }
    built_tree = str(meta.get("desktopTreeSha256", "")).strip()
    if current_tree and built_tree != current_tree:
        status = "app_rebuild_needed"
    else:
        status = "up_to_date"
    return {
        "status": status,
        "appPath": str(resolved_app),
        "appVersion": meta.get("appVersion"),
        "builtCommit": meta.get("builtCommit"),
        "builtTreeSha256": built_tree,
        "currentTreeSha256": current_tree or None,
        "builtAt": meta.get("builtAt"),
    }


def _is_app_running(app_path: Path) -> bool:
    if platform.system() != "Darwin":
        return False
    bin_path = str(app_path / "Contents/MacOS/Byte")
    proc = subprocess.run(["pgrep", "-f", bin_path], capture_output=True, text=True, check=False)
    return proc.returncode == 0


def _relaunch_app(app_path: Path) -> bool:
    if platform.system() != "Darwin":
        return False
    subprocess.run(
        ["osascript", "-e", 'tell application id "local.byteskills.workbench" to quit'],
        capture_output=True,
        text=True,
        check=False,
    )
    bin_path = str(app_path / "Contents/MacOS/Byte")
    for _ in range(10):
        if not _is_app_running(app_path):
            break
        time.sleep(0.3)
    proc = subprocess.run(["open", "-a", str(app_path)], capture_output=True, text=True, check=False)
    return proc.returncode == 0


def apply_app_update(
    target: Path = DEFAULT_TARGET,
    app_path: Path = DEFAULT_APP_PATH,
    relaunch: bool = True,
    allow_dirty: bool = False,
) -> dict[str, Any]:
    meta = read_install_meta(target)
    if not meta:
        return {
            "ok": False,
            "status": "untracked_install",
            "message": f"Missing {INSTALL_META_NAME}; run ./install.sh first.",
        }
    source_repo = Path(str(meta.get("sourceRepo", ""))).expanduser()
    build_sh = source_repo / "apps" / "byte-desktop" / "build.sh"
    if not build_sh.is_file():
        return {
            "ok": False,
            "status": "missing_build_script",
            "sourceRepo": str(source_repo),
        }
    if not allow_dirty and repo_is_dirty(source_repo):
        return {
            "ok": False,
            "status": "dirty_repo_skipped",
            "sourceRepo": str(source_repo),
            "message": "Source checkout has uncommitted changes; pass --allow-dirty to rebuild local changes.",
        }
    resolved_app = app_path.expanduser().resolve()
    was_running = _is_app_running(resolved_app)
    proc = subprocess.run(
        ["bash", str(build_sh), "--replace", str(resolved_app)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "ok": False,
            "status": "app_build_failed",
            "appPath": str(resolved_app),
            "error": (proc.stderr or proc.stdout)[-1500:],
        }
    relaunched = False
    if relaunch and was_running:
        relaunched = _relaunch_app(resolved_app)
    app_after = check_app_status(source_repo, resolved_app)
    return {
        "ok": True,
        "status": "app_updated",
        "appPath": str(resolved_app),
        "wasRunning": was_running,
        "relaunched": relaunched,
        "app": app_after,
    }


def run_git(
    args: list[str],
    cwd: Path | None = None,
    timeout: float = 10.0,
) -> tuple[int, str, str]:
    cmd = ["git"]
    if cwd is not None:
        cmd.extend(["-C", str(cwd)])
    cmd.extend(args)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except FileNotFoundError:
        return 127, "", "git not found"
    except Exception as exc:  # pragma: no cover - defensive
        return 1, "", str(exc)


def read_install_meta(target: Path) -> dict[str, Any] | None:
    meta = read_json(target / INSTALL_META_NAME)
    if not meta or meta.get("schema") != 1:
        return None
    return meta


def repo_is_dirty(source_repo: Path) -> bool:
    rc, out, _ = run_git(["status", "--porcelain"], cwd=source_repo, timeout=5.0)
    return rc != 0 or bool(out)


def local_head(source_repo: Path) -> str:
    if not source_repo.is_dir():
        return ""
    rc, out, _ = run_git(["rev-parse", "HEAD"], cwd=source_repo, timeout=5.0)
    return out if rc == 0 else ""


def remote_head(remote_url: str, branch: str, timeout: float) -> tuple[str, str]:
    if not remote_url:
        return "", "missing remoteUrl"
    ref = f"refs/heads/{branch}"
    rc, out, err = run_git(["ls-remote", remote_url, ref], timeout=timeout)
    if rc != 0:
        return "", err or f"git ls-remote exit {rc}"
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == ref:
            return parts[0], ""
    # Fallback: HEAD if named branch missing
    return "", f"branch {branch} not found on remote"


def is_ancestor(source_repo: Path, anc: str, desc: str) -> bool:
    if not anc or not desc:
        return False
    if anc == desc:
        return True
    rc, _, _ = run_git(["merge-base", "--is-ancestor", anc, desc], cwd=source_repo, timeout=5.0)
    return rc == 0


def apply_update(
    target: Path,
    all_targets: bool | None = None,
    bridge: bool | None = None,
    cache_file: Path = DEFAULT_CACHE,
    timeout: float = 30.0,
) -> dict[str, Any]:
    meta = read_install_meta(target)
    if not meta:
        return {
            "ok": False,
            "status": "untracked_install",
            "target": str(target),
            "message": f"Missing {INSTALL_META_NAME}; reinstall once with ./install.sh to anchor version tracking.",
        }

    source_repo = Path(str(meta.get("sourceRepo", ""))).expanduser()
    remote_url = str(meta.get("remoteUrl", "")).strip()
    branch = str(meta.get("branch", "main")).strip() or "main"
    installed_commit = str(meta.get("installedCommit", "")).strip()

    if not source_repo.is_dir():
        return {
            "ok": False,
            "status": "missing_source_repo",
            "sourceRepo": str(source_repo),
            "message": "Anchored sourceRepo directory does not exist.",
        }

    if repo_is_dirty(source_repo):
        return {
            "ok": False,
            "status": "dirty_repo_skipped",
            "sourceRepo": str(source_repo),
            "installedCommit": installed_commit,
            "message": "Source checkout has uncommitted changes; refusing automatic update.",
        }

    pull_info = "skipped_no_remote"
    if remote_url:
        rc, out, err = run_git(
            ["pull", "--ff-only", remote_url, branch],
            cwd=source_repo,
            timeout=timeout,
        )
        if rc != 0:
            # Degrade gracefully when offline or diverged without rewriting history.
            status = "diverged_skipped" if "Not possible to fast-forward" in err or "diverg" in err.lower() else "offline_skipped"
            return {
                "ok": False,
                "status": status,
                "sourceRepo": str(source_repo),
                "installedCommit": installed_commit,
                "error": err or out,
            }
        pull_info = out or "already_up_to_date"

    new_head = local_head(source_repo)
    use_all = bool(meta.get("allTargets", False)) if all_targets is None else all_targets
    use_bridge = bool(meta.get("bridge", False)) if bridge is None else bridge
    install_sh = source_repo / "install.sh"
    if not install_sh.is_file():
        return {
            "ok": False,
            "status": "missing_installer",
            "sourceRepo": str(source_repo),
            "message": "install.sh not found in sourceRepo.",
        }

    install_cmd = ["bash", str(install_sh)]
    if use_all:
        install_cmd.append("--all")
    else:
        install_cmd.extend(["--target", str(target)])
    if use_bridge:
        install_cmd.append("--bridge")

    inst_proc = subprocess.run(install_cmd, capture_output=True, text=True, check=False)
    if inst_proc.returncode != 0:
        return {
            "ok": False,
            "status": "install_failed",
            "sourceRepo": str(source_repo),
            "error": (inst_proc.stderr or inst_proc.stdout)[-1000:],
        }

    check_cmd = ["bash", str(install_sh), "--check"]
    if use_all:
        check_cmd.append("--all")
    else:
        check_cmd.extend(["--target", str(target)])
    if use_bridge:
        check_cmd.append("--bridge")

    chk_proc = subprocess.run(check_cmd, capture_output=True, text=True, check=False)
    result = {
        "ok": chk_proc.returncode == 0,
        "status": "updated" if chk_proc.returncode == 0 else "check_failed",
        "sourceRepo": str(source_repo),
        "remoteUrl": remote_url,
        "branch": branch,
        "previousCommit": installed_commit,
        "installedCommit": new_head,
        "pull": pull_info,
        "allTargets": use_all,
        "bridge": use_bridge,
        "checkedAt": utc_now_iso(),
    }
    if chk_proc.returncode != 0:
        result["error"] = (chk_proc.stderr or chk_proc.stdout)[-1000:]

    if result["ok"]:
        atomic_write_json(
            cache_file,
            {
                "schema": 1,
                "status": "up_to_date",
                "target": str(target),
                "sourceRepo": str(source_repo),
                "remoteUrl": remote_url,
                "branch": branch,
                "installedCommit": new_head,
                "localHead": new_head,
                "remoteHead": new_head,
                "checkedAt": result["checkedAt"],
                "fromCache": False,
            },
        )
    return result


def check_update(
    target: Path,
    cache_file: Path = DEFAULT_CACHE,
    config_path: Path = DEFAULT_CONFIG,
    ttl_hours: float | None = None,
    timeout: float = 4.0,
    force: bool = False,
    offline: bool = False,
    auto_apply: bool = False,
) -> dict[str, Any]:
    cfg = load_auto_config(config_path)
    effective_ttl = cfg["ttlHours"] if ttl_hours is None else ttl_hours
    should_auto_apply = auto_apply or cfg["autoApply"]

    meta = read_install_meta(target)
    if not meta:
        return {
            "ok": True,
            "status": "untracked_install",
            "target": str(target),
            "message": f"Missing {INSTALL_META_NAME}; run ./install.sh to enable update tracking.",
            "fromCache": False,
        }

    source_repo = Path(str(meta.get("sourceRepo", ""))).expanduser()
    remote_url = str(meta.get("remoteUrl", "")).strip()
    branch = str(meta.get("branch", "main")).strip() or "main"
    installed_commit = str(meta.get("installedCommit", "")).strip()

    if not force and effective_ttl > 0:
        cached = read_json(cache_file)
        if (
            cached
            and cached.get("schema") == 1
            and cached.get("target") == str(target)
            and cached.get("installedCommit") == installed_commit
            and cached.get("remoteUrl") == remote_url
            and cached.get("branch") == branch
        ):
            checked_at = parse_iso(cached.get("checkedAt"))
            if checked_at is not None:
                age_hours = (datetime.now(timezone.utc) - checked_at).total_seconds() / 3600.0
                if 0 <= age_hours < effective_ttl:
                    out = dict(cached)
                    out["fromCache"] = True
                    out["cacheAgeHours"] = round(age_hours, 3)
                    out["ok"] = True
                    if should_auto_apply and out.get("status") in (
                        "update_available",
                        "local_ahead_uninstalled",
                    ):
                        out["applyResult"] = apply_update(
                            target=target,
                            all_targets=cfg["allTargets"],
                            bridge=cfg["bridge"],
                            cache_file=cache_file,
                        )
                    return out

    loc_head = local_head(source_repo)
    rem_head = ""
    remote_err = ""
    if offline:
        remote_err = "offline mode requested"
    else:
        rem_head, remote_err = remote_head(remote_url, branch, timeout=timeout)

    if remote_err:
        if loc_head and installed_commit and loc_head != installed_commit and is_ancestor(source_repo, installed_commit, loc_head):
            status = "local_ahead_uninstalled"
        else:
            status = "offline_skipped"
    elif rem_head and rem_head != installed_commit:
        if loc_head == rem_head:
            status = "local_ahead_uninstalled"
        elif loc_head and is_ancestor(source_repo, rem_head, loc_head):
            status = "ahead_of_remote" if installed_commit == loc_head else "local_ahead_uninstalled"
        else:
            status = "update_available"
    elif loc_head and installed_commit and loc_head != installed_commit:
        status = "local_ahead_uninstalled"
    else:
        status = "up_to_date"

    app_info = check_app_status(source_repo, cfg["appPath"])
    result: dict[str, Any] = {
        "ok": True,
        "schema": 1,
        "status": status,
        "target": str(target),
        "sourceRepo": str(source_repo),
        "remoteUrl": remote_url,
        "branch": branch,
        "installedCommit": installed_commit,
        "localHead": loc_head,
        "remoteHead": rem_head,
        "checkedAt": utc_now_iso(),
        "fromCache": False,
        "app": app_info,
    }
    if remote_err:
        result["note"] = remote_err

    # Avoid caching transient offline results for the full TTL.
    if status != "offline_skipped":
        atomic_write_json(cache_file, {k: v for k, v in result.items() if k not in ("ok", "fromCache")})

    if should_auto_apply and status in ("update_available", "local_ahead_uninstalled"):
        result["applyResult"] = apply_update(
            target=target,
            all_targets=cfg["allTargets"],
            bridge=cfg["bridge"],
            cache_file=cache_file,
        )
        if result["applyResult"].get("ok"):
            result["status"] = "updated"
            result["installedCommit"] = result["applyResult"].get("installedCommit", installed_commit)
            app_info = check_app_status(source_repo, cfg["appPath"])
            result["app"] = app_info

    if should_auto_apply and cfg["updateApp"] and app_info.get("status") in ("app_rebuild_needed", "app_untracked"):
        result["appApplyResult"] = apply_app_update(
            target=target,
            app_path=cfg["appPath"],
            relaunch=cfg["relaunchApp"],
            allow_dirty=False,
        )
        if result["appApplyResult"].get("ok"):
            result["app"] = result["appApplyResult"].get("app", app_info)

    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Check installed Byte Skills against upstream Git.")
    p_check.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    p_check.add_argument("--cache-file", type=Path, default=DEFAULT_CACHE)
    p_check.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    p_check.add_argument("--ttl-hours", type=float, default=None)
    p_check.add_argument("--timeout", type=float, default=4.0)
    p_check.add_argument("--force", action="store_true")
    p_check.add_argument("--offline", action="store_true")
    p_check.add_argument("--auto-apply", action="store_true")
    p_check.add_argument("--json", action="store_true")

    p_apply = sub.add_parser("apply", help="Safely fast-forward source repo and reinstall.")
    p_apply.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    p_apply.add_argument("--cache-file", type=Path, default=DEFAULT_CACHE)
    p_apply.add_argument("--all", dest="all_targets", action="store_true", default=None)
    p_apply.add_argument("--no-all", dest="all_targets", action="store_false")
    p_apply.add_argument("--bridge", dest="bridge", action="store_true", default=None)
    p_apply.add_argument("--no-bridge", dest="bridge", action="store_false")
    p_apply.add_argument("--timeout", type=float, default=30.0)
    p_apply.add_argument("--json", action="store_true")

    p_app = sub.add_parser("apply-app", help="Atomically rebuild Byte.app with --replace and optionally relaunch.")
    p_app.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    p_app.add_argument("--app-path", type=Path, default=DEFAULT_APP_PATH)
    p_app.add_argument("--relaunch", dest="relaunch", action="store_true", default=True)
    p_app.add_argument("--no-relaunch", dest="relaunch", action="store_false")
    p_app.add_argument("--allow-dirty", action="store_true")
    p_app.add_argument("--json", action="store_true")

    p_th = sub.add_parser("tree-hash", help="Print deterministic desktop bundle tree SHA-256.")
    p_th.add_argument("--repo", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "tree-hash":
        print(compute_desktop_tree_sha256(args.repo))
        return 0
    if args.command == "check":
        res = check_update(
            target=args.target.expanduser().resolve(),
            cache_file=args.cache_file.expanduser(),
            config_path=args.config.expanduser(),
            ttl_hours=args.ttl_hours,
            timeout=args.timeout,
            force=args.force,
            offline=args.offline,
            auto_apply=args.auto_apply,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.command == "apply-app":
        res = apply_app_update(
            target=args.target.expanduser().resolve(),
            app_path=args.app_path.expanduser(),
            relaunch=args.relaunch,
            allow_dirty=args.allow_dirty,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    res = apply_update(
        target=args.target.expanduser().resolve(),
        all_targets=args.all_targets,
        bridge=args.bridge,
        cache_file=args.cache_file.expanduser(),
        timeout=args.timeout,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
