# Model policy

Claude Code only. Kernel rules do not assign models.

Last checked: 2026-12-11 via third-party trackers, not vendor docs. Confirm before bumping.

**Default: Claude Sonnet 5.5** (`claude-sonnet-5-5`). Set in `~/.claude/settings.json`.
Never switch the default to a newer model on your own — ask first.

| Model | ID | Use |
| --- | --- | --- |
| Sonnet 5.5 | `claude-sonnet-5-5` | Default. Approved for agents and skills. |
| Haiku 5.5 | `claude-haiku-5-5` | Approved. Cheap read-only work (context gathering). |
| Opus 5.5 | `claude-opus-5-5` | Opt-in only, when explicitly asked. |

Never "upgrade" an agent to an opt-in model because a task looks hard.

## Other tools

Not usable in Claude Code agents (they take Anthropic models only). Use them inside their
own tool. All names below come from third-party sources, not the vendors' own docs.

| Tool | Model | Use |
| --- | --- | --- |
| Codex | GPT-6.2 Sol (`gpt-6.2-sol`) | Default. Everyday coding, writing, multistep work. |
| Codex | GPT-6.2 Astra (`gpt-6.2-astra`) | Harder projects: changes and tests across an existing codebase. Pricier. |
| Codex | GPT-6 Luna (`gpt-6-luna`) | Cheap, high-volume focused tasks. About $0.10 in / $0.50 out per million tokens. |
| Antigravity | Gemini 4 Neon | Default for new conversations. Between Carbon and Hydrogen. |
| Antigravity | Gemini 4 Hydrogen | Fast everyday coding. |
| Antigravity | Gemini 4 Carbon / Argon | Long-horizon work / frontier flagship. Paid plans. |

Gemini CLI does not support Gemini 4. Use Antigravity for it. Older models seen in
trackers (GPT-5.6, GPT-6.1 Sol, Gemini 3.x) are superseded.

Claude Code subagents accept only Anthropic models in `model:` (alias, full ID or
`inherit`). Use full IDs, not aliases, so the choice doesn't shift when an alias moves.

## Keeping it current

When Anthropic ships a model, update this file and every `model:` line in `agents/` and
`skills/*/agents/` in one change:

```sh
grep -rn "^model:" agents skills
```

Propose the bump; don't apply it unasked.
