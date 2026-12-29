# Antigravity / Gemini Adapter

## Managed surfaces

| Surface | Target | Source / Mechanism |
| --- | --- | --- |
| Global instructions (Antigravity) | `~/.gemini/config/AGENTS.md` | Root `AGENTS.md` + `AGENTS.suffix.md` (Graphify workflow rules) |
| Home hierarchy fallback | `~/AGENTS.md` | Root `AGENTS.md` + `AGENTS.suffix.md` (for tools walking up to `$HOME`) |

## Notes

- Antigravity's directory discovery stops at `.git` and does not walk up to `~`; `~/.gemini/config/AGENTS.md` ensures the kernel rules load globally across all workspaces and no-workspace sessions.
- Keep both targets project-neutral and free of work-specific or travel-consultancy rules.
- Full Graphify notes live in [`core/graphify.md`](../../core/graphify.md).
