#!/usr/bin/env python3
"""Offline tests for StudySyndicate upstream MoonWake skill adapters."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "scripts" / "upstream-skill.py"
SPEC = importlib.util.spec_from_file_location("upstream_skill", MODULE)
assert SPEC is not None and SPEC.loader is not None
upstream = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(upstream)


class UpstreamSkillTests(unittest.TestCase):
    def setUp(self):
        self.manifest = upstream.load_manifest()

    def test_manifest_pins_moonwake_commit_and_twelfth_gear(self):
        self.assertEqual(
            "30116980a8378580ff67432be05ec3149ed29a2c",
            self.manifest["upstream"]["commit"],
        )
        entry = upstream.find_skill(self.manifest, "twelfth-gear")
        self.assertEqual("skills/twelfth-gear/SKILL.md", entry["path"])
        self.assertEqual("3309043344e8b874094d121e5cc3d955ff9b9a58", entry["blobSha"])
        self.assertEqual(entry, upstream.find_skill(self.manifest, "12th-gear"))

    def test_git_blob_sha1_matches_git_object_vector(self):
        self.assertEqual(
            "ce013625030ba8dba906f756967f9e9ca394464a",
            upstream.git_blob_sha1(b"hello\n"),
        )

    def test_adapters_exist_and_look_upstream_not_at_copies(self):
        for adapter_name in ("twelfth-gear", "12th-gear"):
            skill = ROOT / ".agents" / "skills" / adapter_name / "SKILL.md"
            command = ROOT / ".claude" / "commands" / f"{adapter_name}.md"
            self.assertTrue(skill.is_file(), skill)
            self.assertTrue(command.is_file(), command)
            text = skill.read_text(encoding="utf-8")
            self.assertIn(f"name: {adapter_name}", text)
            self.assertIn("scripts/upstream-skill.py show twelfth-gear", text)
            self.assertIn(self.manifest["upstream"]["commit"], text)
            self.assertIn("Do not run this adapter text in place of the full skill", text)
            self.assertNotIn("twelfth_gear_entrypoint.cjs", text)

    def test_expected_adapters_match_checked_in_files(self):
        result = upstream.sync_adapters(self.manifest, write=False)
        self.assertEqual([], result["missing"])
        self.assertEqual(result["expected"], result["identical"])

    def test_local_resolve_verifies_blob_and_rejects_drift(self):
        entry = {
            "id": "demo",
            "skillName": "demo",
            "aliases": [],
            "path": "skills/demo/SKILL.md",
            "blobSha": upstream.git_blob_sha1("demo body\n".encode("utf-8")),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "skills" / "demo" / "SKILL.md"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"demo body\r\n")
            self.assertEqual("demo body\n", upstream.normalize_text(upstream.resolve_local(entry, root)))
            target.write_text("changed body\n", encoding="utf-8")
            with self.assertRaises(upstream.UpstreamSkillError):
                upstream.resolve_local(entry, root)

    def test_unknown_skill_fails_closed(self):
        with self.assertRaises(upstream.UpstreamSkillError):
            upstream.find_skill(self.manifest, "no-such-skill")

    def test_cli_list_is_offline_and_mentions_twelfth_gear(self):
        result = subprocess.run(
            [sys.executable, str(MODULE), "list"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("twelfth-gear -> skills/twelfth-gear/SKILL.md", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
