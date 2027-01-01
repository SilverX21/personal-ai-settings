#!/usr/bin/env python3
"""Generate Antigravity versions of the agents in agents/.

Antigravity reads <name>/agent.md with its own tool names and model tiers, so every
agent gets a converted copy. Only name, description, tools, model and the
subagent flags are written; the body is copied as is.

  antigravity-agent.py SRC_DIR OUT_DIR
"""
import importlib.util
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # keeps __pycache__ out of tools/
_spec = importlib.util.spec_from_file_location("claude_agent", Path(__file__).with_name("claude-agent.py"))
claude = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(claude)

TOOL_MAP = {
    "Read": ["read_file"],
    "Grep": ["read_file"],
    "Glob": ["read_file"],
    "Edit": ["edit_file"],
    "MultiEdit": ["edit_file"],
    "Write": ["write_file"],
    "Bash": ["run_command", "manage_task"],
    "WebFetch": ["search_web"],
    "WebSearch": ["search_web"],
}
# A source agent with no `tools:` has every tool; Antigravity's default is read-only.
ALL_TOOLS = ["Read", "Edit", "Write", "Bash", "WebSearch"]
# Real tool names with no Antigravity equivalent: safe to deny, nothing to remove.
UNMAPPED = {"Agent", "MCPSearch", "NotebookEdit", "Skill", "TodoWrite"}
MODEL_TIERS = {"haiku": "flash", "opus": "pro"}


def model_tier(entries):
    model = claude.claude_model(entries) or (entries[0] if entries else "")
    return next((tier for family, tier in MODEL_TIERS.items() if family in model), "inherit")


def convert(name, text):
    fm, body = claude.split_front_matter(text)
    if fm is None:
        raise ValueError(f"{name}: no front matter")
    keys = {key: lines for key, lines in claude.blocks(fm)}
    if "description" not in keys:
        raise ValueError(f"{name}: no description")

    source = ALL_TOOLS
    if "tools" in keys:
        source = claude.claude_tools(claude.items(keys["tools"]))
        dropped = [s for s in source if s not in TOOL_MAP]
        if dropped:
            print(f"note: {name}: no Antigravity tool for {', '.join(dropped)}", file=sys.stderr)
    # Must be honoured, or a read-only agent would get write and shell access.
    denied = claude.items(keys["disallowedTools"]) if "disallowedTools" in keys else []
    unknown = [s for s in denied if s not in TOOL_MAP and s not in UNMAPPED]
    if unknown:  # ignoring one would grant the tool it was meant to deny
        raise ValueError(f"{name}: unknown disallowedTools entry: {', '.join(unknown)}")
    tools = list(dict.fromkeys(t for s in source if s not in denied for t in TOOL_MAP.get(s, [])))

    lines = [
        f"name: {name}",
        *keys["description"],
        f"tools: [{', '.join(tools)}]",
        f"model: {model_tier(claude.items(keys['model']) if 'model' in keys else [])}",
        "subagent: true",
        "mainAgent: false",
    ]
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def main(src_dir, out_dir):
    out = Path(out_dir)
    # Convert everything before touching out_dir: installed links point into it.
    agents = {f.stem: convert(f.stem, f.read_text())
              for f in sorted(Path(src_dir).glob("*.md")) if f.name != "README.md"}
    shutil.rmtree(out, ignore_errors=True)  # generated only, so stale agents go too
    for name, text in agents.items():
        (out / name).mkdir(parents=True)
        (out / name / "agent.md").write_text(text)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
