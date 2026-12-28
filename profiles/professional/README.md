# Professional Profile

Boundary notes for work repositories and enterprise environments.

- Keep work-specific trust rules, deployment targets, and confidential-data boundaries out of global `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/AGENTS.md`, and `~/.config/opencode/AGENTS.md`.
- For Claude Code `autoMode`: project `.claude/settings*.json` files ignore `autoMode` by design; keep `~/.claude/settings.json` project-neutral and pass a separate local file via `claude --settings <path>` when work-specific auto-mode rules are needed.
- Store project-specific conventions inside each work repository's own `AGENTS.md` / `.github/copilot-instructions.md` (or local ignored `CLAUDE.md`), never in this public/personal settings repo.
