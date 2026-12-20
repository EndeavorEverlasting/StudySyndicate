#!/usr/bin/env python3
"""Validate StudySyndicate upstream MoonWake skill pins and adapters."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "harness" / "upstream" / "moonwake-skills.v1.json"
SCRIPT = ROOT / "scripts" / "upstream-skill.py"
README = ROOT / "README.md"


def fail(message: str) -> None:
    raise AssertionError(message)


def load_module():
    spec = importlib.util.spec_from_file_location("upstream_skill", SCRIPT)
    if spec is None or spec.loader is None:
        fail("could not load upstream-skill script")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    if not MANIFEST.is_file() or not SCRIPT.is_file():
        fail("missing upstream skill manifest or resolver script")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    module = load_module()
    module.load_manifest(MANIFEST)

    twelfth = module.find_skill(manifest, "twelfth-gear")
    if twelfth["path"] != "skills/twelfth-gear/SKILL.md":
        fail("twelfth-gear must resolve to the canonical MoonWake skill path")
    alias = module.find_skill(manifest, "12th-gear")
    if alias["id"] != "twelfth-gear":
        fail("12th-gear must be an alias of twelfth-gear")

    result = module.sync_adapters(manifest, write=False)
    if result["missing"]:
        fail(f"missing upstream adapters: {result['missing']}")

    for entry in manifest["skills"]:
        for adapter_name in module.adapter_names(entry):
            skill_path = ROOT / ".agents" / "skills" / adapter_name / "SKILL.md"
            command_path = ROOT / ".claude" / "commands" / f"{adapter_name}.md"
            for path in (skill_path, command_path):
                if not path.is_file():
                    fail(f"missing adapter file: {path.relative_to(ROOT)}")
            skill_text = skill_path.read_text(encoding="utf-8")
            if not skill_text.startswith("---\nname: "):
                fail(f"adapter missing YAML frontmatter: {skill_path.relative_to(ROOT)}")
            for required in (
                manifest["upstream"]["commit"],
                entry["path"],
                entry["blobSha"],
                "scripts/upstream-skill.py show",
                "Do not run this adapter text in place of the full skill",
            ):
                if required not in skill_text:
                    fail(f"adapter {adapter_name} missing required pointer: {required}")
            if len(skill_text) > 4000:
                fail(f"adapter {adapter_name} is too large to be a thin pointer")

    readme = README.read_text(encoding="utf-8")
    for literal in (
        "harness/upstream/moonwake-skills.v1.json",
        "scripts/upstream-skill.py",
        "/twelfth-gear",
    ):
        if literal not in readme:
            fail(f"README missing upstream skill navigation: {literal}")

    print(
        "upstream skills validation PASS: "
        f"{len(manifest['skills'])} MoonWake skills pinned at {manifest['upstream']['commit'][:12]}, "
        f"{result['expected']} thin adapters, twelfth-gear and 12th-gear shortcuts present"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as exc:
        print(f"upstream skills validation FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
