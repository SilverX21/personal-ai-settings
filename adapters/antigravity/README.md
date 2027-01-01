# Antigravity / Gemini Adapter

## Managed surfaces

| Surface | Target | Source / Mechanism |
| --- | --- | --- |
| Global instructions (Antigravity) | `~/.gemini/config/AGENTS.md` | Root `AGENTS.md` + `AGENTS.suffix.md` (Graphify workflow rules) |
| Home hierarchy fallback | `~/AGENTS.md` | Root `AGENTS.md` + `AGENTS.suffix.md` (for tools walking up to `$HOME`) |
| Skills | `~/.gemini/config/skills/<name>/` | `./install.sh --antigravity`, symlink to `skills/<name>` |
| Agents | `~/.gemini/config/agents/<name>/agent.md` | Same, symlink to a copy converted by `tools/antigravity-agent.py` |

## Agent conversion

- Tools map to Antigravity names; `disallowedTools` are subtracted.
- `Agent`, `TodoWrite`, `Skill` and `MCPSearch` have no mapping and are dropped, so delegating agents may not delegate.
- A `disallowedTools` entry the converter does not know fails the conversion. Until it is fixed, agents cannot be installed; skills, listing and `--remove` still work.
- Model: Haiku to `flash`, Opus to `pro`, everything else `inherit`.

## Skill paths

Antigravity does not replace `${CLAUDE_SKILL_DIR}`. A skill that runs its own files names the folder once as `<skill>`, with the fallback "the folder that holds this SKILL.md", and uses `<skill>/...` in commands.

## Notes

- Antigravity's directory discovery stops at `.git` and does not walk up to `~`; `~/.gemini/config/AGENTS.md` ensures the kernel rules load globally across all workspaces and no-workspace sessions.
- Keep both targets project-neutral and free of work-specific or travel-consultancy rules.
- Full Graphify notes live in [`core/graphify.md`](../../core/graphify.md).
