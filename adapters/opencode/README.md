# OpenCode Adapter

## Managed surfaces

| Surface | Target | Source / Mechanism |
| --- | --- | --- |
| Global instructions | `~/.config/opencode/AGENTS.md` | Root `AGENTS.md` + `AGENTS.suffix.md` |
| Long-term memory | `~/.config/opencode/MEMORY.md` | Agent-managed facts only (not overwritten by repo sync) |
| Skills | `~/.config/opencode/skills/<name>/` | `./install.sh --opencode`, symlink to `skills/<name>` |
| Agents | `~/.config/opencode/agents/<name>.md` | Same, symlink to a copy converted by `tools/opencode-agent.py` |

`OPENCODE_CONFIG_DIR` changes where `install.sh` links. OpenCode also reads `~/.claude/skills`, so skills installed for Claude Code show up there too.

## Agent conversion

- Every agent is a `subagent`. Tools map to permission rules, and the last matching rule wins. `shell`, `edit` and `webfetch` ask, with or without `tools:`; the other listed tools run without asking. Without `tools:`, only those three `ask` rules and the deny rules are written, and the rest follows your OpenCode config.
- With `tools:`, everything else is denied, MCP tools included. `.env` reads still ask. Folders outside the project ask too, except for reading the installed and repo `skills/` folders. `opencode --auto` approves every ask, and a non-interactive `opencode run` without it rejects them.
- `disallowedTools` become deny rules, written last. `Write` and `Edit` both map to `edit`, so denying one denies both.
- Agents with `skills:` may load them and are told to, since OpenCode does not preload skills.
- An unknown `disallowedTools` entry, a space before the colon, or a quoted `tools`/`disallowedTools` key fails the conversion. Until it is fixed, agents cannot be installed; skills, listing and `--remove` still work.

## Limits

- No `model` is written: agents use the session's model.
- Agent rules are applied after yours, so they override stricter rules in your OpenCode config: an agent's `allow` (read, grep, glob, websearch, subagent, skill) lifts your `ask` or `deny`, and its `ask` (shell, edit, webfetch, `.env` reads, outside folders) turns your `deny` into a prompt. Check this before relying on a global `deny`.
- An agent with `shell` can still change files through commands.
- Any agent with `subagent` (listed in `tools:`, or kept because it has no `tools:`) can delegate to an agent that has more access.
- `TodoWrite` and `MCPSearch` have no mapping and are dropped.
- The repo's `Explore` agent sits next to OpenCode's built-in `explore`.

## Notes

- Legacy `~/.opencode/AGENTS.md` is not managed by this adapter.
