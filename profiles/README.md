# Context Profiles

Context profiles hold domain- or environment-specific rules that **must not** leak into global terminal coding configs (`~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/AGENTS.md`, `~/.config/opencode/AGENTS.md`).

| Profile | Purpose | Load mechanism |
| --- | --- | --- |
| [`professional/`](professional/README.md) | Work projects, trusted destinations, confidential-data boundaries | Opt-in per project or via `claude --settings <file>` |
| [`personal/`](personal/README.md) | Personal software projects and experiments | Opt-in per project |
| [`travel/`](travel/instructions.md) | Travel consultancy & client discovery (pt-PT) | Manual / on-demand in non-terminal AI tools (Cowork, web/desktop chat) |

## Rules

- Never auto-load a profile into global terminal instruction files.
- Never store secrets, client data, internal URLs, or credentials inside tracked profile files.
