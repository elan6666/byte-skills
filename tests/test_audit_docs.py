"""Tests for generic agent-prose auditing, declarative rule checks,
stale-doc archiving, and blinded A/B/C instruction ablation."""

from __future__ import annotations

import json
import os
from pathlib import Path
import random
import stat
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "byte-evolve" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import audit_docs  # noqa: E402


class TestAuditDocs(unittest.TestCase):
    def _make_project(self, root: Path) -> Path:
        proj = root / "proj"
        (proj / ".byte-os" / "agents").mkdir(parents=True)
        (proj / "src").mkdir(parents=True)
        (proj / "AGENTS.md").write_text(
            "# Project\n\n"
            "Never hardcode API keys.\n"
            "Must pass tests before finish.\n"
            "See program.json and workboard.json.\n"
            "Active role: .byte-os/agents/lead.md\n",
            encoding="utf-8",
        )
        (proj / ".byte-os" / "agents" / "lead.md").write_text("# Lead\n", encoding="utf-8")
        (proj / ".byte-os" / "agents" / "lead-history-through-r1.md").write_text(
            "# Old history\n" + ("legacy\n" * 20),
            encoding="utf-8",
        )
        (proj / ".byte-os" / "workboard.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "agents": [{"id": "lead", "document": ".byte-os/agents/lead.md"}],
                }
            ),
            encoding="utf-8",
        )
        (proj / ".byte-os" / "program.json").write_text(
            json.dumps({"schema": 1, "status": "active", "lead": "codex:app:abc"}),
            encoding="utf-8",
        )
        (proj / "src" / "app.py").write_text(
            "import os\napi_key = os.environ.get('API_KEY')\n",
            encoding="utf-8",
        )
        return proj

    def test_inventory_skips_external_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = self._make_project(root)
            secret = root / "outside.md"
            secret.write_text("TOP SECRET", encoding="utf-8")
            os.symlink(secret, proj / ".byte-os" / "agents" / "escape.md")

            rep = audit_docs.cmd_inventory(proj)
            paths = [d["path"] for d in rep["documents"]]
            self.assertIn("AGENTS.md", paths)
            self.assertIn(".byte-os/agents/lead.md", paths)
            self.assertIn(".byte-os/agents/lead-history-through-r1.md", paths)
            self.assertNotIn(".byte-os/agents/escape.md", paths)
            self.assertEqual(len(rep["skippedSymlinksOutsideProject"]), 1)

    def test_check_rules_all_primitives_and_ignore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(Path(tmp))
            rules = {
                "schema": 1,
                "rules": [
                    {
                        "id": "no-secret",
                        "type": "forbidden_pattern",
                        "scope": ["src/**/*.py"],
                        "pattern": r"api_key\s*=\s*['\"]sk_[A-Za-z0-9]+['\"]",
                        "controls": {
                            "positive_control": "api_key = 'sk_123456'",
                            "negative_control": "api_key = os.environ['API_KEY']",
                        },
                    },
                    {
                        "id": "req-import",
                        "type": "required_pattern",
                        "scope": ["src/app.py"],
                        "pattern": r"import os",
                        "controls": {
                            "positive_control": "print('hi')",
                            "negative_control": "import os\nprint('hi')",
                        },
                    },
                    {
                        "id": "agents-size",
                        "type": "max_bytes",
                        "scope": ["AGENTS.md"],
                        "maxBytes": 2000,
                        "controls": {
                            "positive_control": "x" * 2001,
                            "negative_control": "x" * 100,
                        },
                    },
                    {
                        "id": "program-active",
                        "type": "json_invariant",
                        "scope": [".byte-os/program.json"],
                        "jsonPath": "status",
                        "op": "equals",
                        "value": "active",
                        "controls": {
                            "positive_control": json.dumps({"status": "paused"}),
                            "negative_control": json.dumps({"status": "active"}),
                        },
                    },
                ],
            }
            (proj / ".byte-os" / "rules.json").write_text(json.dumps(rules), encoding="utf-8")

            res = audit_docs.cmd_check_rules(proj, verify_controls=True)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["p0Count"], 0)
            self.assertTrue(all(c["ok"] for c in res["controls"]))

            # Inline ignore suppresses an intentional line; unignored line fails.
            (proj / "src" / "app.py").write_text(
                "import os\napi_key = 'sk_allowed'  # byte-rule-ignore:no-secret\n",
                encoding="utf-8",
            )
            self.assertTrue(audit_docs.cmd_check_rules(proj, verify_controls=True)["ok"])

            (proj / "src" / "app.py").write_text(
                "import os\napi_key = 'sk_leak123'\n",
                encoding="utf-8",
            )
            bad = audit_docs.cmd_check_rules(proj, verify_controls=True)
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["findings"][0]["code"], "RULE_VIOLATION")

    def test_check_rules_blocks_vacuous_scope_and_bad_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(Path(tmp))
            rules = {
                "schema": 1,
                "rules": [
                    {
                        "id": "empty-scope-rule",
                        "type": "forbidden_pattern",
                        "scope": ["does-not-exist/**/*.py"],
                        "pattern": "BAD",
                        "controls": {
                            "positive_control": "GOOD_ONLY",  # Deliberately fails to trigger
                            "negative_control": "GOOD_ONLY",
                        },
                    }
                ],
            }
            (proj / ".byte-os" / "rules.json").write_text(json.dumps(rules), encoding="utf-8")
            res = audit_docs.cmd_check_rules(proj, verify_controls=True)
            self.assertFalse(res["ok"])
            codes = {f["code"] for f in res["findings"]}
            self.assertIn("VACUOUS_SCOPE", codes)
            self.assertIn("CONTROL_FAILED", codes)

    def test_stale_docs_and_reversible_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(Path(tmp))
            # Add conflicting paused header and superseded prose marker.
            (proj / "AGENTS.md").write_text(
                "# Project\n\n全面暂停通知\nNever hardcode API keys.\n" + ("a" * 5200),
                encoding="utf-8",
            )
            (proj / ".byte-os" / "rules.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "rules": [
                            {
                                "id": "no-secret",
                                "type": "forbidden_pattern",
                                "scope": ["src/**/*.py"],
                                "pattern": "sk_",
                                "replaces_prose_markers": ["Never hardcode API keys"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            stale = audit_docs.cmd_stale_docs(proj, max_root_bytes=5000)
            types = {f["type"] for f in stale["findings"]}
            self.assertIn("orphaned_role_doc", types)
            self.assertIn("bloat_root_doc", types)
            self.assertIn("legacy_conflict_header", types)
            self.assertIn("superseded_prose", types)

            # Dry run keeps files untouched.
            dry = audit_docs.cmd_archive_stale(proj, apply=False)
            self.assertEqual(dry["candidatesCount"], 1)
            self.assertTrue((proj / ".byte-os" / "agents" / "lead-history-through-r1.md").is_file())

            # Apply moves only the orphaned doc and keeps active lead.md intact.
            app = audit_docs.cmd_archive_stale(proj, apply=True)
            self.assertEqual(app["archivedCount"], 1)
            self.assertFalse((proj / ".byte-os" / "agents" / "lead-history-through-r1.md").exists())
            self.assertTrue((proj / ".byte-os" / "agents" / "lead.md").is_file())
            manifest = json.loads((proj / app["manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["entries"]), 1)
            archived_fp = proj / manifest["entries"][0]["archivedPath"]
            self.assertTrue(archived_fp.is_file())
            self.assertEqual(audit_docs.sha256_file(archived_fp), manifest["entries"][0]["sha256"])

    def test_ablation_property_bijection_and_pruning_thresholds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = self._make_project(root)
            for seed in range(5):
                run_dir = root / f"abl-{seed}"
                init_res = audit_docs.cmd_ablation_init(
                    proj,
                    run_dir,
                    task="Test task",
                    threshold=2.0,
                    replicates=3,
                    seed=seed,
                )
                self.assertEqual(init_res["blindSlotsCount"], 9)
                key_file = run_dir / "blind_key.private.json"
                mode = stat.S_IMODE(key_file.stat().st_mode)
                self.assertEqual(mode, 0o600)
                key_map = json.loads(key_file.read_text(encoding="utf-8"))["mapping"]
                # Bijection property: exactly 3 replicates per A/B/C.
                counts = {"A": 0, "B": 0, "C": 0}
                for slot in key_map.values():
                    counts[slot["condition"]] += 1
                self.assertEqual(counts, {"A": 3, "B": 3, "C": 3})

                # Case 1: gain < threshold (1.9 < 2.0) -> PRUNE_TO_C
                scores = json.loads((run_dir / "blind_scores.template.json").read_text(encoding="utf-8"))
                vals = {"C": [7.0, 7.0, 7.0], "B": [8.9, 8.9, 8.9], "A": [8.5, 8.5, 8.5]}
                idxs = {"A": 0, "B": 0, "C": 0}
                for row in scores["runs"]:
                    cid = key_map[row["blindId"]]["condition"]
                    row["score"] = vals[cid][idxs[cid]]
                    row["probePassed"] = True
                    idxs[cid] += 1
                sf = run_dir / "scores_case1.json"
                sf.write_text(json.dumps(scores), encoding="utf-8")
                opened = json.loads((run_dir / "opened_files.template.json").read_text(encoding="utf-8"))
                opened["runs"][0]["openedFiles"] = ["AGENTS.md"]
                of = run_dir / "opened.json"
                of.write_text(json.dumps(opened), encoding="utf-8")
                scored1 = audit_docs.cmd_ablation_score(run_dir, scores_file=sf, opened_file=of)
                self.assertEqual(scored1["decision"], "PRUNE_TO_C")
                self.assertIn(".byte-os/agents/lead.md", scored1["neverOpenedDocuments"])

                # Case 2: B - C == 2.0 >= threshold, A - B == 0.5 -> PRUNE_TO_B
                vals2 = {"C": [7.0, 7.0, 7.0], "B": [9.0, 9.0, 9.0], "A": [9.5, 9.5, 9.5]}
                idxs2 = {"A": 0, "B": 0, "C": 0}
                for row in scores["runs"]:
                    cid = key_map[row["blindId"]]["condition"]
                    row["score"] = vals2[cid][idxs2[cid]]
                    idxs2[cid] += 1
                sf2 = run_dir / "scores_case2.json"
                sf2.write_text(json.dumps(scores), encoding="utf-8")
                self.assertEqual(
                    audit_docs.cmd_ablation_score(run_dir, scores_file=sf2)["decision"],
                    "PRUNE_TO_B",
                )

                # Case 3: A - B == 2.0 >= threshold -> KEEP_A
                vals3 = {"C": [5.0, 5.0, 5.0], "B": [7.0, 7.0, 7.0], "A": [9.0, 9.0, 9.0]}
                idxs3 = {"A": 0, "B": 0, "C": 0}
                for row in scores["runs"]:
                    cid = key_map[row["blindId"]]["condition"]
                    row["score"] = vals3[cid][idxs3[cid]]
                    idxs3[cid] += 1
                sf3 = run_dir / "scores_case3.json"
                sf3.write_text(json.dumps(scores), encoding="utf-8")
                self.assertEqual(
                    audit_docs.cmd_ablation_score(run_dir, scores_file=sf3)["decision"],
                    "KEEP_A",
                )

            # Tampered blindId must fail closed.
            bad_scores = json.loads((root / "abl-0" / "scores_case1.json").read_text(encoding="utf-8"))
            bad_scores["runs"][0]["blindId"] = "blind-99"
            bad_sf = root / "abl-0" / "bad.json"
            bad_sf.write_text(json.dumps(bad_scores), encoding="utf-8")
            with self.assertRaises(ValueError):
                audit_docs.cmd_ablation_score(root / "abl-0", scores_file=bad_sf)

    def test_hygiene_combines_sections_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(Path(tmp))
            res = audit_docs.cmd_hygiene(proj, check_update_flag=False, verify_controls=False)
            self.assertTrue(res["ok"])
            self.assertEqual(res["update"]["status"], "skipped")
            self.assertEqual(res["rules"]["status"], "no_rules_file")
            self.assertEqual(res["staleDocs"]["orphanedCount"], 1)
            self.assertTrue(len(res["recommendedActions"]) >= 1)


if __name__ == "__main__":
    unittest.main()
