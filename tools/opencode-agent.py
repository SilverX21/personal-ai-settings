#!/usr/bin/env python3
"""Generate OpenCode versions of the agents in agents/.

OpenCode reads <name>.md with an ordered list of permission rules (the last match
wins), so every agent gets a converted copy. Only description, mode and
permissions are written; no model, so the agent inherits the session's.

  opencode-agent.py SRC_DIR OUT_DIR [SKILLS_DIR...]

Agents with `tools:` ask before shell, edit and webfetch. They may read SKILLS_DIRs
without asking; other outside folders ask.
"""
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # keeps __pycache__ out of tools/
_spec = importlib.util.spec_from_file_location("claude_agent", Path(__file__).with_name("claude-agent.py"))
claude = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(claude)

ACTION_MAP = {
    "Read": "read",
    "Grep": "grep",
    "Glob": "glob",
    "Edit": "edit",
    "MultiEdit": "edit",
    "Write": "edit",
    "Bash": "shell",
    "WebFetch": "webfetch",
    "WebSearch": "websearch",
    "Agent": "subagent",
    "Skill": "skill",
}
# Real tool names with no OpenCode equivalent: safe to deny, nothing to remove.
UNMAPPED = {"MCPSearch", "NotebookEdit", "TodoWrite"}
# These change things or send data out, so a `tools:` entry must not auto-approve them.
ASK_ACTIONS = {"shell", "edit", "webfetch"}
# A broad `read` allow would override OpenCode's own prompt for secrets files.
ENV_RULES = [("read", "*.env", "ask"), ("read", "*.env.*", "ask"), ("read", "*.env.example", "allow")]


def rules_for(name, keys, skill_dirs):
    rules, allowed = [], None
    if "tools" in keys:
        source = claude.claude_tools(claude.items(keys["tools"]))
        dropped = [s for s in source if s not in ACTION_MAP]
        if dropped:
            print(f"note: {name}: no OpenCode permission for {', '.join(dropped)}", file=sys.stderr)
        allowed = list(dict.fromkeys(ACTION_MAP[s] for s in source if s in ACTION_MAP))
        rules.append(("*", "*", "deny"))
        rules += [(action, "*", "ask" if action in ASK_ACTIONS else "allow") for action in allowed]
        if "read" in allowed:
            rules += ENV_RULES
        if allowed:  # skills live outside the project; anything else out there asks
            rules.append(("external_directory", "*", "ask"))
            rules += [("external_directory", f"{d}/*", "allow") for d in skill_dirs]
    else:  # no `tools:` inherits everything, so set the same prompts
        rules += [(action, "*", "ask") for action in sorted(ASK_ACTIONS)]

    denied = claude.items(keys["disallowedTools"]) if "disallowedTools" in keys else []
    unknown = [s for s in denied if s not in ACTION_MAP and s not in UNMAPPED]
    if unknown:  # ignoring one would grant the tool it was meant to deny
        raise ValueError(f"{name}: unknown disallowedTools entry: {', '.join(unknown)}")
    denied_actions = list(dict.fromkeys(ACTION_MAP[s] for s in denied if s in ACTION_MAP))

    skills = claude.items(keys["skills"]) if "skills" in keys else []
    if "skill" in denied_actions or (allowed is not None and "skill" in allowed):
        preload = [] if "skill" in denied_actions else skills
    else:
        preload = skills
        if allowed is not None:
            rules += [("skill", s, "allow") for s in skills]

    rules += [(action, "*", "deny") for action in denied_actions]  # last, so they win
    return rules, preload


def convert(name, text, skill_dirs):
    fm, body = claude.split_front_matter(text)
    if fm is None:
        raise ValueError(f"{name}: no front matter")
    # blocks() would miss `key :` and fold it into the key above, losing a deny list.
    if re.search(r"^(tools|disallowedTools)\s+:", fm, re.M):
        raise ValueError(f"{name}: remove the space before the colon")
    if re.search(r"""^["'](tools|disallowedTools)["']""", fm, re.M):  # same, for a quoted key
        raise ValueError(f"{name}: write tools and disallowedTools without quotes")
    keys = {key: lines for key, lines in claude.blocks(fm)}
    if "description" not in keys:
        raise ValueError(f"{name}: no description")

    rules, preload = rules_for(name, keys, skill_dirs)
    lines = [*keys["description"], "mode: subagent"]
    if rules:
        lines.append("permissions:")
        for action, resource, effect in rules:
            lines += [f'  - action: "{action}"', f"    resource: {json.dumps(resource)}", f"    effect: {effect}"]
    if preload:  # OpenCode has no `skills:` preload
        names = ", ".join(f"`{s}`" for s in preload)
        body = f"\nBefore starting, load these skills with the skill tool: {names}.\n{body}"
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def main(src_dir, out_dir, *skill_dirs):
    out = Path(out_dir)
    # OpenCode matches canonical paths: no trailing slash, relative part or symlink.
    skill_dirs = [os.path.realpath(d) for d in skill_dirs]
    # Convert everything before touching out_dir: installed links point into it.
    agents = {f.stem: convert(f.stem, f.read_text(), skill_dirs)
              for f in sorted(Path(src_dir).glob("*.md")) if f.name != "README.md"}
    shutil.rmtree(out, ignore_errors=True)  # generated only, so stale agents go too
    out.mkdir(parents=True)
    for name, text in agents.items():
        (out / f"{name}.md").write_text(text)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
