#!/usr/bin/env python3
"""Structural check for skill folders: tools/validate_skills.py SKILL_DIR [SKILL_DIR...]

Each SKILL.md needs frontmatter whose name equals the folder name and a description,
and every scripts/... path it mentions (also as ${CLAUDE_SKILL_DIR}/scripts/...) must exist.
"""
import re
import sys
from pathlib import Path


def check(d):
    errors = []
    skill = d / "SKILL.md"
    if not skill.is_file():
        return [f"{d.name}: missing SKILL.md"]
    text = skill.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return [f"{d.name}: SKILL.md must start with YAML frontmatter"]
    fields = dict(re.findall(r"^([\w-]+):[ \t]*(.*)$", m.group(1), re.M))
    if fields.get("name") != d.name:
        errors.append(f"{d.name}: frontmatter name is '{fields.get('name')}', expected '{d.name}'")
    if not fields.get("description"):
        errors.append(f"{d.name}: missing description")
    for ref in sorted(set(re.findall(r"(?:\$\{CLAUDE_SKILL_DIR\}/)?(scripts/[\w./-]+)", text))):
        if not (d / ref).is_file():
            errors.append(f"{d.name}: SKILL.md mentions missing file {ref}")
    return errors


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    errors = [e for a in argv for e in check(Path(a))]
    for e in errors:
        print(f"- {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
