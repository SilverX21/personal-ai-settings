# Tool Adapters

Each folder under `adapters/` holds the tool-specific layer built on top of the shared root kernel ([`AGENTS.md`](../AGENTS.md)).

## How composition works

| Tool | Adapter | Global instruction target | Composition |
| --- | --- | --- | --- |
| Claude Code | [`claude/`](claude/README.md) | `~/.claude/CLAUDE.md` | Exact `AGENTS.md` (no suffix) |
| Codex | [`codex/`](codex/README.md) | `~/.codex/AGENTS.md` | `AGENTS.md` + `codex/AGENTS.suffix.md.in` (`{repo}` expanded) |
| Antigravity / Gemini | [`antigravity/`](antigravity/README.md) | `~/.gemini/config/AGENTS.md` + `~/AGENTS.md` | `AGENTS.md` + `antigravity/AGENTS.suffix.md` |
| OpenCode | [`opencode/`](opencode/README.md) | `~/.config/opencode/AGENTS.md` | `AGENTS.md` + `opencode/AGENTS.suffix.md` |
| GitHub Copilot | [`copilot/`](copilot/README.md) | Project `.github/copilot-instructions.md` | Source format of `agents/*.md` |

## Rules

- Keep shared engineering, communication, workflow, and safety rules in root `AGENTS.md` (never duplicate them inside an adapter).
- Use `{repo}` in `.in` templates whenever an adapter references paths inside this checkout so the repo stays portable across machines.
- Never store secrets, tokens, or account-specific config files here.
