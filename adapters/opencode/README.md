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

- Every agent is a `subagent`. Tools map to permission rules, and the last matching rule wins.
- With `tools:`, everything else is denied, MCP tools included. `.env` reads still ask. Folders outside the project ask too, except for reading the installed and repo `skills/` folders. Edits in skill folders ask only when the skill folder is outside the open project. Inside it (for example when OpenCode is open in this repo or in `$HOME`), an agent with `edit` changes them without asking. `opencode --auto` approves every ask.
- `disallowedTools` become deny rules, written last. `Write` and `Edit` both map to `edit`, so denying one denies both.
- Agents with `skills:` may load them and are told to, since OpenCode does not preload skills.
- An unknown `disallowedTools` entry, a space before the colon, or a quoted `tools`/`disallowedTools` key fails the conversion. Until it is fixed, agents cannot be installed; skills, listing and `--remove` still work.

## Limits

- No `model` is written: agents use the session's model.
- Agent rules are applied after yours, so they override stricter rules in your OpenCode config: an agent's `allow` lifts your `ask` or `deny`, and its `ask` (`.env` reads, outside folders, skill edits) turns your `deny` into a prompt. Check this before relying on a global `deny`.
- An agent with `shell` can still change files through commands.
- An agent with no `tools:` keeps `subagent`, so it can delegate to an agent that has more access.
- `TodoWrite` and `MCPSearch` have no mapping and are dropped.
- The repo's `Explore` agent sits next to OpenCode's built-in `explore`.

## Notes

- Legacy `~/.opencode/AGENTS.md` is not managed by this adapter.
