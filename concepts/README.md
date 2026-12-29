# Concepts

Ways of working with AI that a project adopts one at a time. `core/` holds rules that are always on;
a concept is a setup choice you make per project.

Based on [Boris Cherny's thread on how he uses Claude Code](https://x.com/bcherny/status/2135821781680509089)
(23 December 2026), adapted to the rules in this repo.

| Concept | Gives the project | Adopt when |
| --- | --- | --- |
| [principle-docs.md](principle-docs.md) | `PRODUCT.md`, `DESIGN.md` and `SECURITY.md`, so AI follows your decisions instead of guessing | First. The other concepts lean on it |
| [self-verification.md](self-verification.md) | A project `verify` skill that runs the real app | The app can be started locally |
| [automated-review.md](automated-review.md) | Reviews that run on every change, not when you remember | Changes go through a PR |
| [routines.md](routines.md) | Scheduled maintenance work | Verification and review are in place |
| [bigger-asks.md](bigger-asks.md) | Prompts that state a goal and a measurable target | Any time; no setup |

## How to use

**Only the principle docs:** run `/principle-docs` in the project.

**A quick win in any project:** copy a prompt from [`claude-code-tips.md`](../prompts/claude-code-tips.md).

**New project:** run [`new-project.md`](../prompts/new-project.md). It offers the principle docs. Add the rest
when their "Adopt when" is true.

**Ongoing project:** run [`ongoing-project.md`](../prompts/ongoing-project.md), or paste this:

```text
Read ~/Docs do Nuno/personal-ai-settings/concepts/README.md and compare this project with it.
Read-only. For each concept: in place, partial or missing, with file evidence.
Order the gaps by impact, name the file each change would touch, and stop so I can choose.
```

## Left out on purpose

Running everything in the cloud and using Projects or Tag depend on the tool, the git host and the plan,
so they are a personal choice, not a project setup.
