"""A reinstall should respect an opt-in live link to this source checkout."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class InstallerLink(unittest.TestCase):
    def test_keep_live_source_link_and_install_regular_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            target = Path(tmp) / "home/.agents/skills"
            target.mkdir(parents=True)
            (root / "scripts").mkdir(parents=True)
            for script in ("prepare_package", "build_bridge_runtime", "sync_shared_references"):
                (root / "scripts" / (script + ".py")).touch()
            shutil.copy(Path(__file__).resolve().parents[1] / "install.sh", root)
            for name in ("byte-reframe", "other"):
                src = root / "skills" / name
                src.mkdir(parents=True)
                (src / "SKILL.md").write_text(name)
            linked = target / "byte-reframe"
            linked.symlink_to(root / "skills/byte-reframe")
            for mode in ([], ["--check"]):
                subprocess.run(["bash", str(root / "install.sh"), "--target", str(target), *mode],
                               env={**os.environ, "HOME": str(Path(tmp) / "home")},
                               cwd=root, check=True, stdout=subprocess.PIPE)
            self.assertTrue(linked.is_symlink())
            self.assertTrue(linked.samefile(root / "skills/byte-reframe"))
            self.assertEqual((target / "other/SKILL.md").read_text(), "other")
            self.assertFalse((target / "other").is_symlink())


if __name__ == "__main__":
    unittest.main()
