"""Tests for Byte Skills upstream update checker and safe fast-forward sync."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "byte-evolve" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import update_check  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(cwd), *args],
        text=True,
        stderr=subprocess.STDOUT,
    ).strip()


class TestUpdateCheck(unittest.TestCase):
    def _setup_repos(self, root: Path) -> tuple[Path, Path, Path, Path, Path]:
        bare = root / "origin.git"
        work = root / "source"
        target = root / "installed"
        cache = root / "cache.json"
        cfg = root / "auto-update.json"
        bare.mkdir()
        target.mkdir()
        git(bare, "init", "--bare", "-b", "main")
        subprocess.check_call(["git", "clone", str(bare), str(work)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        git(work, "config", "user.email", "test@example.com")
        git(work, "config", "user.name", "Test")
        git(work, "checkout", "-B", "main")

        # Minimal fake install.sh that writes .byte-install.json and supports --check.
        (work / "skills" / "demo").mkdir(parents=True)
        (work / "skills" / "demo" / "SKILL.md").write_text("v1\n", encoding="utf-8")
        (work / "install.sh").write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "CHECK=0\n"
            "TARGET=''\n"
            "while [[ $# -gt 0 ]]; do\n"
            "  case \"$1\" in\n"
            "    --check) CHECK=1; shift ;;\n"
            "    --target) TARGET=\"$2\"; shift 2 ;;\n"
            "    *) shift ;;\n"
            "  esac\n"
            "done\n"
            "REPO_DIR=\"$(cd \"$(dirname \"$0\")\" && pwd)\"\n"
            "if [[ $CHECK -eq 1 ]]; then\n"
            "  diff -q \"$REPO_DIR/skills/demo/SKILL.md\" \"$TARGET/demo/SKILL.md\"\n"
            "  exit $?\n"
            "fi\n"
            "mkdir -p \"$TARGET/demo\"\n"
            "cp \"$REPO_DIR/skills/demo/SKILL.md\" \"$TARGET/demo/SKILL.md\"\n"
            "HEAD_SHA=\"$(git -C \"$REPO_DIR\" rev-parse HEAD)\"\n"
            "REMOTE_URL=\"$(git -C \"$REPO_DIR\" remote get-url origin)\"\n"
            "cat > \"$TARGET/.byte-install.json\" <<EOF\n"
            "{\"schema\":1,\"sourceRepo\":\"$REPO_DIR\",\"remoteUrl\":\"$REMOTE_URL\",\"branch\":\"main\",\"installedCommit\":\"$HEAD_SHA\",\"installedAt\":\"2026-12-25T00:00:00Z\",\"bridge\":false,\"allTargets\":false}\n"
            "EOF\n",
            encoding="utf-8",
        )
        (work / "install.sh").chmod(0o755)
        git(work, "add", ".")
        git(work, "commit", "-m", "v1")
        git(work, "push", "-u", "origin", "main")
        subprocess.check_call(["bash", str(work / "install.sh"), "--target", str(target)])
        return bare, work, target, cache, cfg

    def _push_upstream_v2(self, root: Path, bare: Path) -> str:
        other = root / "upstream_clone"
        subprocess.check_call(["git", "clone", str(bare), str(other)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        git(other, "config", "user.email", "test@example.com")
        git(other, "config", "user.name", "Test")
        (other / "skills" / "demo" / "SKILL.md").write_text("v2\n", encoding="utf-8")
        git(other, "add", ".")
        git(other, "commit", "-m", "v2")
        git(other, "push", "origin", "main")
        return git(other, "rev-parse", "HEAD")

    def test_up_to_date_cache_and_offline_degrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, target, cache, cfg = self._setup_repos(root)

            res1 = update_check.check_update(target=target, cache_file=cache, config_path=cfg, ttl_hours=12)
            self.assertEqual(res1["status"], "up_to_date")
            self.assertFalse(res1["fromCache"])

            # Second call hits TTL cache.
            res2 = update_check.check_update(target=target, cache_file=cache, config_path=cfg, ttl_hours=12)
            self.assertEqual(res2["status"], "up_to_date")
            self.assertTrue(res2["fromCache"])

            # Forced offline check degrades cleanly with exit-0 compatible result.
            res3 = update_check.check_update(target=target, cache_file=cache, config_path=cfg, force=True, offline=True)
            self.assertTrue(res3["ok"])
            self.assertEqual(res3["status"], "offline_skipped")

    def test_update_available_dirty_fail_closed_and_clean_apply(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare, work, target, cache, cfg = self._setup_repos(root)
            v2_sha = self._push_upstream_v2(root, bare)

            chk = update_check.check_update(target=target, cache_file=cache, config_path=cfg, force=True)
            self.assertEqual(chk["status"], "update_available")
            self.assertEqual(chk["remoteHead"], v2_sha)

            # Dirty source checkout must refuse auto-update (fail closed).
            dirty_file = work / "uncommitted.txt"
            dirty_file.write_text("wip\n", encoding="utf-8")
            dirty_res = update_check.apply_update(target=target, cache_file=cache)
            self.assertFalse(dirty_res["ok"])
            self.assertEqual(dirty_res["status"], "dirty_repo_skipped")
            dirty_file.unlink()

            # Clean checkout fast-forwards and reinstalls automatically.
            ok_res = update_check.apply_update(target=target, cache_file=cache)
            self.assertTrue(ok_res["ok"], ok_res)
            self.assertEqual(ok_res["status"], "updated")
            self.assertEqual(ok_res["installedCommit"], v2_sha)
            self.assertEqual((target / "demo" / "SKILL.md").read_text(encoding="utf-8"), "v2\n")

    def test_app_tree_hash_status_and_apply_app(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, work, target, cache, cfg = self._setup_repos(root)
            desktop_dir = work / "apps" / "byte-desktop"
            desktop_dir.mkdir(parents=True)
            (desktop_dir / "server.mjs").write_text("// v1\n", encoding="utf-8")
            fake_app = root / "Byte.app"

            # Not installed yet
            self.assertEqual(update_check.check_app_status(work, fake_app)["status"], "app_not_installed")

            # Installed without fingerprint -> app_untracked
            (fake_app / "Contents" / "Resources").mkdir(parents=True)
            self.assertEqual(update_check.check_app_status(work, fake_app)["status"], "app_untracked")

            # Fake build.sh --replace writes matching .byte-app-build.json
            (desktop_dir / "build.sh").write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "if [[ \"$1\" == \"--replace\" ]]; then shift; fi\n"
                "OUT=\"$1\"\n"
                "REPO=\"$(cd \"$(dirname \"$0\")/../..\" && pwd)\"\n"
                "mkdir -p \"$OUT/Contents/Resources\"\n"
                "TH=\"$(python3 \"" + str(SCRIPT_DIR / "update_check.py") + "\" tree-hash --repo \"$REPO\")\"\n"
                "cat > \"$OUT/Contents/Resources/.byte-app-build.json\" <<EOF\n"
                "{\"schema\":1,\"appVersion\":\"0.6.0\",\"sourceRepo\":\"$REPO\",\"builtCommit\":\"abc\",\"desktopTreeSha256\":\"$TH\",\"builtAt\":\"2026-12-25T00:00:00Z\"}\n"
                "EOF\n",
                encoding="utf-8",
            )
            (desktop_dir / "build.sh").chmod(0o755)
            h1 = update_check.compute_desktop_tree_sha256(work)
            applied = update_check.apply_app_update(target=target, app_path=fake_app, relaunch=False, allow_dirty=True)
            self.assertTrue(applied["ok"], applied)
            self.assertEqual(applied["app"]["status"], "up_to_date")
            self.assertEqual(applied["app"]["builtTreeSha256"], h1)

            # Mutating bundled server.mjs flips status to app_rebuild_needed.
            (desktop_dir / "server.mjs").write_text("// v2\n", encoding="utf-8")
            h2 = update_check.compute_desktop_tree_sha256(work)
            self.assertNotEqual(h1, h2)
            self.assertEqual(update_check.check_app_status(work, fake_app)["status"], "app_rebuild_needed")


if __name__ == "__main__":
    unittest.main()
