# Core Rules

Tool-agnostic rules for working with AI. They apply to every project and every tool.
Stack-specific standards live in a skill (`../skills/`), not here.

| File | Holds | Load when |
| --- | --- | --- |
| [communication-style.md](./communication-style.md) | How to write chat, commits, PRs, docs | Every response |
| [engineering-principles.md](./engineering-principles.md) | SOLID/SoC/KISS/YAGNI/DRY, the ladder before writing code, root-cause fixes | Start of any coding task |
| [workflow.md](./workflow.md) | Plan (code + tests + docs), affected-suite tests, docs in the same change | Start of any coding task |
| [code-review.md](./code-review.md) | Review process, findings table, severity scale | Reviewing code |
| [collaboration.md](./collaboration.md) | Handoff format, scope boundaries, commit conventions | Handoff, scope decisions |
| [safety.md](./safety.md) | Untrusted content, secrets hygiene, execution boundaries, honest completion claims | Every session |
| [model-policy.md](./model-policy.md) | Cross-provider model tiers (Claude, GPT, Gemini) and agent assignments | Choosing a model |
| [graphify.md](./graphify.md) | Knowledge-graph navigation. Only when `graphify-out/` exists | Opt-in per project |

One concern per file, small enough to link from anywhere.
Use them in a project by linking or copying the file you need, or let a prompt in
[`../prompts/`](../prompts/README.md) do it.
