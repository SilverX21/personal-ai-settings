# Claude Code Adapter

## Managed surfaces

| Surface | Target | Source / Mechanism |
| --- | --- | --- |
| Global instructions | `~/.claude/CLAUDE.md` | Exact copy of root `AGENTS.md` |
| Kernel rule link | `~/.claude/rules/kernel.md` | Symlink to `AGENTS.md` (managed by `./install.sh`) |
| Skills | `~/.claude/skills/<name>` | Symlinks to `skills/<name>` (managed by `./install.sh`) |
| Agents | `~/.claude/agents/<name>.md` | Symlinks to `agents/<name>.md` or `.build/agents/<name>.md` via `tools/claude-agent.py` |
| File-protection hook | `~/.claude/settings.json` (`PreToolUse`) | Direct path to `hooks/protect-files.sh` |

## Notes

- Keep `AGENTS.md`, `skills/`, `agents/`, `.build/agents/`, and `hooks/protect-files.sh` at their repo-root paths so existing live symlinks and hook registrations never break.
- Work-specific `autoMode` rules are ignored by Claude Code in project `.claude/settings*.json`; use a separate user-owned file with `claude --settings <path>` when needed.
