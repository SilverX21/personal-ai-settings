#!/usr/bin/env python3
"""Generate Claude Code versions of the agents in agents/.

agents/*.md is the source and keeps Copilot-style front matter:
  model: ["Claude Sonnet 5.5 (anthropic)", "GPT-6.2 Sol (copilot)", "Gemini 4 Neon (copilot)", ...]
  tools: [vscode, execute, read, edit, search, web, todo, agent]         VS Code tool sets
Claude Code wants one model string and Claude tool names, so this rewrites those
lines (and drops Copilot-only keys). Everything else, body included, is copied as is.

  claude-agent.py SRC_DIR OUT_DIR
Writes only the agents whose front matter changes. Stale outputs are removed.
Agents already in Claude format are not written; install.sh links the source instead.
"""
import re
import sys
from pathlib import Path

# Copilot tool set -> Claude Code tools. Anything not listed (vscode/*, github/*,
# azure-mcp/*, browser, ms-python.*) has no Claude equivalent and is dropped.
TOOL_MAP = {
    "execute": ["Bash"],
    "read": ["Read"],
    "edit": ["Edit", "Write"],
    "search": ["Grep", "Glob"],
    "web": ["WebFetch", "WebSearch"],
    "agent": ["Agent"],
    "todo": ["TodoWrite"],
    "grep": ["Grep"],
    "glob": ["Glob"],
}
DROP_KEYS = {"argument-hint", "user-invocable"}  # Copilot-only, Claude Code ignores them
# Values Claude Code's agent `model:` accepts besides a full model ID.
MODEL_ALIASES = {"sonnet", "opus", "haiku", "inherit"}


def is_claude_model(value):
    return value in MODEL_ALIASES or bool(re.fullmatch(r"claude-[\w.-]+", value))


def is_claude_tool(name):
    """Claude Code tool names are capitalized (Read, Bash) or MCP tools (mcp__server__tool)."""
    return bool(name) and (name[0].isupper() or name.startswith("mcp__"))


def split_front_matter(text):
    """Expects LF; Path.read_text() already turns CRLF into LF (universal newlines)."""
    m = re.match(r"---\n(.*?\n)---\n", text, re.S)
    return (m.group(1), text[m.end():]) if m else (None, text)


def blocks(fm):
    """Top-level keys with their continuation lines: [(key, [lines])]."""
    out = []
    for line in fm.splitlines():
        m = re.match(r"^([\w-]+):", line)
        if m:
            out.append((m.group(1), [line]))
        elif out:
            out[-1][1].append(line)
        else:
            out.append((None, [line]))
    return out


def items(block_lines):
    """Value of a key as a list: `[a, "b"]`, `a, b` or a YAML `- a` list."""
    # Drop YAML comments: one left on an entry stops it matching a deny list.
    first, *rest = [re.sub(r"(^|\s)#.*", "", line) for line in block_lines]
    value = first.split(":", 1)[1] + "\n" + "\n".join(rest)
    value = value.strip()
    if not value:
        return []
    value = value.strip("[]")
    parts = re.split(r"[,\n]", value)
    return [p.strip().lstrip("- ").strip().strip("\"'") for p in parts if p.strip().lstrip("- ").strip()]


def claude_model(entries):
    """First Claude entry -> claude-<family>-<version>. None if there is none."""
    for e in entries:
        label = re.sub(r"\(.*?\)", "", e).strip()
        if label.lower().startswith("claude "):
            return re.sub(r"[ .]+", "-", label.lower())
        if re.fullmatch(r"claude-[\w.-]+", e):  # already a model ID
            return e
    return None


def claude_tools(entries):
    out = []
    for e in entries:
        if is_claude_tool(e):
            names = [e]
        else:
            names = TOOL_MAP.get(e.split("/")[0], [])
        for n in names:
            if n not in out:
                out.append(n)
    return out


def convert(text):
    fm, body = split_front_matter(text)
    if fm is None:
        return text
    lines = []
    for key, blk in blocks(fm):
        if key in DROP_KEYS:
            continue
        if key == "model":
            e = items(blk)
            if len(e) == 1 and is_claude_model(e[0]):
                lines.extend(blk)  # already Claude format
                continue
            m = claude_model(e)
            if m:
                lines.append(f"model: {m}")
            else:
                print("warning: no Claude model in list, model line dropped", file=sys.stderr)
        elif key == "tools":
            e = items(blk)
            if e and all(is_claude_tool(x) for x in e):
                lines.extend(blk)  # already Claude format
                continue
            t = claude_tools(e)
            if t:
                lines.append("tools: " + ", ".join(t))
            else:
                # Never drop the line: Claude Code gives an agent with no `tools:` every tool.
                # Kept as is, `tools: []` stays empty and an unmapped list fails to launch.
                lines.extend(blk)
                print("warning: no tools map to Claude Code, tools line kept as is", file=sys.stderr)
        else:
            lines.extend(blk)
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def main(src_dir, out_dir):
    src, out = Path(src_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    wanted = set()
    for f in sorted(src.glob("*.md")):
        if f.name == "README.md":
            continue
        text = f.read_text()
        new = convert(text)
        if new != text:
            (out / f.name).write_text(new)
            wanted.add(f.name)
    for stale in out.glob("*.md"):
        if stale.name not in wanted:
            stale.unlink()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
