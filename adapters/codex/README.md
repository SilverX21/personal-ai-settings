# Codex Adapter

## Managed surfaces

| Surface | Target | Source / Mechanism |
| --- | --- | --- |
| Global instructions | `~/.codex/AGENTS.md` | Root `AGENTS.md` + `AGENTS.suffix.md.in` (`{repo}` expanded to physical checkout path) |
| Config health | `~/.codex/config.toml` | Checked read-only by `tools/check_ai_config.py` (never overwritten by repo scripts) |

## Path-safety constraint (18 cloud & Terraform agents)

- All 18 `~/.codex/agents/{aws,azure,terraform}-*.agent.toml` definitions point into `~/.codex/skills/{aws,azure,terraform}-master/agents/`.
- **Do not delete or move `~/.codex/skills/{aws,azure,terraform}-master`** without migrating those 18 agent definitions first.
- Routing Codex to the repository master skills via `~/.codex/AGENTS.md` keeps all 18 agent paths intact while ensuring Codex reads the up-to-date repository skills and references.
