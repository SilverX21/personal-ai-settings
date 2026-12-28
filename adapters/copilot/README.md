# GitHub Copilot Adapter

## How this repo maps to Copilot

| Asset | Repo location | Notes |
| --- | --- | --- |
| Custom agents | `agents/*.md` | Source frontmatter (`model: [...]`, `tools: [vscode, execute, ...]`) is Copilot-native; `tools/claude-agent.py` converts it to Claude Code format into `.build/agents/` |
| Project instructions | `prompts/new-project.md`, `prompts/ongoing-project.md` | Project-scoped `.github/copilot-instructions.md` and `AGENTS.md` stay inside each target repo |

## Notes

- Keep global Copilot approvals narrow; avoid saving broad approvals for general-purpose interpreters (`python3`, `node`, `docker`, `xargs`).
- Do not overwrite project-local `.github/skills/` or `.github/copilot-instructions.md` from global sync scripts.
