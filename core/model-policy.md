# Model policy

Cross-tool model tiers and agent assignments. Kernel rules (`AGENTS.md`) stay model-agnostic;
this file governs `agents/*.md`, `skills/*/agents/*.md`, and interactive tool defaults.

Last checked: 2026-12-14 (Anthropic & OpenAI via Copilot/Codex catalogs; Gemini 4 verified
against Google AI Studio & Cloud docs). Confirm before bumping.

**Claude Code session default: Claude Sonnet 5.5** (`claude-sonnet-5-5`), set in `~/.claude/settings.json`.
Never switch the session default or self-upgrade an agent to a pricier tier on your own — ask first.

---

## Intelligence tiers across providers

| Tier | Claude 5.5 (Anthropic) | GPT-6 (OpenAI / Codex) | Gemini 4 (Google / Antigravity) | When to use |
| --- | --- | --- | --- | --- |
| **Frontier** | **Opus 5.5** (`claude-opus-5-5`) | **GPT-6.2 Astra** (`gpt-6.2-astra`) | **Gemini 4 Carbon** (`gemini-4-carbon`, $4/$20 per 1M) | Deep architecture, multi-agent orchestration, API contract design, and security/code audits where missed flaws cost more than tokens. Opt-in everywhere else. |
| **Balanced (default)** | **Sonnet 5.5** (`claude-sonnet-5-5`) | **GPT-6.2 Sol** (`gpt-6.2-sol`) | **Gemini 4 Neon** (`gemini-4-neon`, $3/$15 per 1M) | Default for interactive coding, implementation, testing, documentation lookup, and planning subagents. |
| **Fast** | **Haiku 5.5** (`claude-haiku-5-5`) | **GPT-6 Luna** (`gpt-6-luna`, ~$0.10/$0.50 per 1M) | **Gemini 4 Hydrogen** (`gemini-4-hydrogen`, $1.50/$7.50 per 1M) | Narrow read-only context gathering and single-call CI/status helpers. |

Superseded models (do not use in new configs): `GPT-5.6`, `GPT-6.1 Sol`, `Gemini 3.x`, and `Gemini 4 Argon` (Google docs migrate `gemini-4-argon` → `gemini-4-carbon`). Gemini CLI does not support Gemini 4; use Antigravity, Copilot, or Google AI Studio/Vertex BYOK.

---

## Agent assignments in this repo

- **Frontier** (`Opus 5.5` · `GPT-6.2 Astra` · `Gemini 4 Carbon`): `principal-software-engineer`, `dotnet-self-learning-architect`, `api-designer`, `code-reviewer`, `feature-orchestrator`.
- **Balanced** (`Sonnet 5.5` · `GPT-6.2 Sol` · `Gemini 4 Neon`): `backend-developer`, `frontend-developer`, `infra-e2e-tester`, `DocsExplorer`, `plan-code`, `plan-tests`, `plan-docs`, plus the five `dotnet-master` plugin agents (`dotnet-architect`, `dotnet-implementer`, `dotnet-tester`, `dotnet-reviewer`, `dotnet-security`).
- **Fast** (`Haiku 5.5` · `GPT-6 Luna` · `Gemini 4 Hydrogen`): `plan-explorer`, `ci-monitor-subagent`.

### Frontmatter format & platform limits

1. **`agents/*.md` (multi-tool source):** Uses Copilot-compatible fallback arrays ordered Claude → OpenAI → Gemini, pairing each model's BYOK vendor ID (`anthropic`, `openai`, `gemini`) with `(copilot)`:
   ```yaml
   model: ["Claude Sonnet 5.5 (anthropic)", "Claude Sonnet 5.5 (copilot)", "GPT-6.2 Sol (copilot)", "GPT-6.2 Sol (openai)", "Gemini 4 Neon (copilot)", "Gemini 4 Neon (gemini)"]
   ```
   `./install.sh` runs `tools/claude-agent.py` to compile single-ID Anthropic frontmatter (`model: claude-sonnet-5-5`) into `.build/agents/*.md` for Claude Code, because Claude Code subagents accept only Anthropic model IDs (full ID, alias, or `inherit`). Use full IDs, never aliases, so behavior doesn't shift silently when an alias moves.
2. **`skills/dotnet-master/agents/*.md` (Claude plugin):** Must stay a single string (`model: claude-sonnet-5-5`). When `dotnet-master` loads as a Claude Code plugin from `~/.claude/skills/dotnet-master/`, Claude reads those files directly without `.build/agents/`.

---

## Keeping it current

When Anthropic, OpenAI, or Google ships a new model generation, update this file and every `model:` line in `agents/` and `skills/*/agents/` in one change, then run `./install.sh` to refresh `.build/agents/`:

```sh
grep -rn "^model:" agents skills .build/agents
```

Propose the bump; don't apply it unasked.
