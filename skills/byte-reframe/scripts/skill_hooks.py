#!/usr/bin/env python3
"""Open-Closed Declarative Skill Hook Registry (SPI) for Byte projects.

Implements three-layer hook resolution (Core Defaults -> Self-Registering
Frontmatter Manifest -> Project Overlay) so future interfaces, custom slots, and
new domain skills take effect automatically without closed-world enum edits.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CORE_SLOTS = (
    "team_compose",
    "pre_analysis",
    "seminar_open",
    "pre_handoff",
    "pre_review",
    "post_decision",
    "post_task",
)

DEFAULT_HOOKS: dict[str, list[str]] = {
    "team_compose": ["byte-reframe:adaptive", "byte-bridge:team"],
    "pre_analysis": ["byte-reframe:adaptive"],
    "seminar_open": ["byte-reframe:adaptive"],
    "pre_handoff": ["byte-reframe:adaptive"],
    "pre_review": [],
    "post_decision": ["decision-log", "self-evolve"],
    "post_task": ["byte-evolve:learn"],
}

_RESERVED_OVERLAY_KEYS = {"disableDefault", "disabled"}

_BUILTIN_TOKENS = {
    "byte-reframe:adaptive",
    "byte-reframe:skip",
    "byte-reframe:light",
    "byte-reframe:full",
    "byte-bridge:team",
    "decision-log",
    "self-evolve",
}


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for it in items:
        tok = str(it).strip()
        if tok and tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def _read_program(project_root: Path) -> dict[str, Any]:
    p = project_root / ".byte-os" / "program.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _parse_frontmatter_hooks(skill_md: Path) -> list[str]:
    """Extract optional `hooks:` list from the first 40 lines of a SKILL.md YAML frontmatter."""
    try:
        lines = skill_md.read_text(encoding="utf-8", errors="replace").splitlines()[:40]
    except OSError:
        return []
    if not lines or lines[0].strip() != "---":
        return []
    fm: list[str] = []
    for ln in lines[1:]:
        if ln.strip() == "---":
            break
        fm.append(ln)
    else:
        return []

    slots: list[str] = []
    collecting = False
    for ln in fm:
        stripped = ln.strip()
        if collecting:
            if stripped.startswith("- "):
                val = stripped[2:].strip().strip("'\"")
                if val:
                    slots.append(val)
                continue
            elif stripped == "" or stripped.startswith("#"):
                continue
            else:
                collecting = False
        m = re.match(r"^hooks\s*:\s*(.*)$", stripped)
        if m:
            rest = m.group(1).strip()
            if not rest:
                collecting = True
            elif rest.startswith("[") and rest.endswith("]"):
                inner = rest[1:-1]
                for part in inner.split(","):
                    tok = part.strip().strip("'\"")
                    if tok:
                        slots.append(tok)
            else:
                for part in rest.split(","):
                    tok = part.strip().strip("'\"")
                    if tok:
                        slots.append(tok)
    return _dedupe(slots)


def _scan_frontmatter_hooks(project_root: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Discover self-registering skills under `<project>/.agents/skills/*/SKILL.md`."""
    discovered: dict[str, list[str]] = {}
    auto_skills: list[str] = []
    local_dir = project_root / ".agents" / "skills"
    if not local_dir.is_dir():
        return discovered, auto_skills
    for child in sorted(local_dir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        sm = child / "SKILL.md"
        if not sm.is_file():
            continue
        declared_slots = _parse_frontmatter_hooks(sm)
        if declared_slots:
            auto_skills.append(child.name)
            for slot in declared_slots:
                discovered.setdefault(slot, []).append(child.name)
    return discovered, auto_skills


def resolve_hooks(project_root: Path) -> dict[str, Any]:
    """Merge Core Defaults -> Frontmatter Auto-Discovery -> Project Overlay across open slots."""
    prog = _read_program(project_root)
    raw_hooks = prog.get("skillHooks")
    raw_map = raw_hooks if isinstance(raw_hooks, dict) else {}
    disable_default = bool(raw_map.get("disableDefault"))
    disabled_raw = raw_map.get("disabled")
    disabled_set = (
        {str(x).strip() for x in disabled_raw if isinstance(x, str) and x.strip()}
        if isinstance(disabled_raw, list)
        else set()
    )

    policy = prog.get("reframePolicy")
    if isinstance(policy, dict) and policy.get("enabled") is False:
        disabled_set.update({"byte-reframe:adaptive", "byte-reframe:light", "byte-reframe:full"})
    auto_by_slot, auto_skills = _scan_frontmatter_hooks(project_root)

    overlay_slots = [
        str(k).strip()
        for k in raw_map.keys()
        if str(k).strip() and str(k).strip() not in _RESERVED_OVERLAY_KEYS
    ]
    all_slots = _dedupe([*CORE_SLOTS, *auto_by_slot.keys(), *overlay_slots])
    custom_slots = [s for s in all_slots if s not in CORE_SLOTS]

    merged: dict[str, list[str]] = {}
    overlays: dict[str, list[str]] = {}
    overlay_count = 0
    for slot in all_slots:
        base = [] if disable_default else list(DEFAULT_HOOKS.get(slot, []))
        auto_items = list(auto_by_slot.get(slot, []))
        extra_raw = raw_map.get(slot)
        extra: list[str] = []
        if isinstance(extra_raw, list):
            extra = _dedupe([str(x) for x in extra_raw if isinstance(x, str)])
        elif isinstance(extra_raw, str) and extra_raw.strip():
            extra = [extra_raw.strip()]
        # Preserve prior per-slot opt-outs and explicit report formats.
        legacy = "full" if slot == "seminar_open" else "light"
        if f"byte-reframe:{legacy}" in disabled_set or any(
            t.startswith("byte-reframe:") and t not in disabled_set for t in extra
        ):
            base = [t for t in base if t != "byte-reframe:adaptive"]
        overlays[slot] = [t for t in _dedupe([*auto_items, *extra]) if t not in disabled_set]
        overlay_count += len(extra)
        merged[slot] = [
            tok for tok in _dedupe([*base, *auto_items, *extra]) if tok not in disabled_set
        ]

    return {
        "ok": True,
        "slots": all_slots,
        "customSlots": custom_slots,
        "disableDefault": disable_default,
        "disabled": sorted(disabled_set),
        "hooks": merged,
        "overlays": overlays,
        "autoDiscovered": sorted(auto_skills),
        "projectOverlayCount": overlay_count,
    }


def _skill_exists(project_root: Path, token: str) -> bool:
    tok = token.strip()
    if not tok or tok in _BUILTIN_TOKENS or ":" in tok:
        return True
    candidates: list[Path] = []
    if "/" in tok or tok.endswith(".md"):
        p = Path(tok)
        candidates.append(p if p.is_absolute() else (project_root / p))
    else:
        candidates.extend([
            project_root / ".agents" / "skills" / tok / "SKILL.md",
            Path.home() / ".agents" / "skills" / tok / "SKILL.md",
            Path.home() / ".gemini" / "config" / "skills" / tok / "SKILL.md",
            Path.home() / ".codex" / "skills" / tok / "SKILL.md",
        ])
    return any(c.is_file() for c in candidates)


def _norm_skill_name(token: str) -> str:
    tok = token.strip()
    if "/" in tok:
        parts = [p for p in Path(tok).parts if p not in (".", "..")]
        if len(parts) >= 2 and parts[-1].lower() == "skill.md":
            return parts[-2]
        return Path(tok).stem
    return tok


def validate_hooks(project_root: Path) -> dict[str, Any]:
    """Validate declared hooks exist and surface local skills missing both frontmatter & overlay."""
    resolved = resolve_hooks(project_root)
    hooks = resolved["hooks"]
    missing_skills: list[dict[str, str]] = []
    mounted_names: set[str] = set()

    for slot, items in hooks.items():
        for tok in items:
            if tok in _BUILTIN_TOKENS or ":" in tok:
                continue
            mounted_names.add(_norm_skill_name(tok))
            if not _skill_exists(project_root, tok):
                missing_skills.append({"slot": slot, "skill": tok})

    local_skills: list[str] = []
    unmounted_project_skills: list[str] = []
    local_dir = project_root / ".agents" / "skills"
    if local_dir.is_dir():
        for child in sorted(local_dir.iterdir()):
            if child.is_dir() and not child.name.startswith(".") and (child / "SKILL.md").is_file():
                local_skills.append(child.name)
                if child.name not in mounted_names:
                    unmounted_project_skills.append(child.name)

    return {
        "ok": len(missing_skills) == 0,
        "resolved": resolved,
        "missingSkills": missing_skills,
        "localProjectSkills": local_skills,
        "unmountedProjectSkills": unmounted_project_skills,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--slot", default=None, help="Any core or custom hook slot name")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = args.project.resolve()
    if args.validate:
        out: Any = validate_hooks(root)
    else:
        out = resolve_hooks(root)
        if args.slot:
            out = {
                "ok": True,
                "slot": args.slot,
                "hooks": out["hooks"].get(args.slot, []),
                "overlays": out["overlays"].get(args.slot, []),
            }

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
