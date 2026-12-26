# Upstream skills I use

Not stored here. Most are installed with `npx skills` (lock file: `~/.agents/.skill-lock.json`).
Listed so `works-with:` links in this repo have somewhere to point. Edit by hand when you add or remove one.
Snapshot 2026-12-11.

## mattpocock/skills (40)

Source: https://github.com/mattpocock/skills (checked at commit 5bcbaba, plugin v1.3.2).
The Claude plugin (`mattpocock-skills`) ships only the 27 marked "yes"; `misc` and
`in-progress` come only via `npx skills`. Don't install both the plugin and `npx skills`
for the same skills: you get each twice.
My lock file has 38 of the 40: missing `perfect-docs` and `software-factory` (both in-progress).

"Uses" = other skills named in its SKILL.md; install those too for it to work fully.

| Skill | Group | In plugin | Uses |
| --- | --- | --- | --- |
| ask-matt | engineering | yes | (most skills; it is the guide) |
| code-review | engineering | yes | setup-matt-pocock-skills, implement |
| codebase-design | engineering | yes |  |
| diagnosing-bugs | engineering | yes |  |
| domain-modeling | engineering | yes |  |
| grill-with-docs | engineering | yes | domain-modeling, grilling |
| implement | engineering | yes | code-review, tdd |
| implement-spec | engineering | yes | research, setup-matt-pocock-skills, code-review, to-tickets, to-spec, implement, tdd |
| improve-codebase-architecture | engineering | yes | domain-modeling, codebase-design, grilling |
| pr | engineering | yes |  |
| prototype | engineering | yes |  |
| research | engineering | yes |  |
| retro | engineering | yes | writing-for-agents |
| setup-matt-pocock-skills | engineering | yes | to-tickets, to-spec, triage, pr |
| tdd | engineering | yes | code-review, codebase-design |
| to-spec | engineering | yes | setup-matt-pocock-skills, triage, prototype |
| to-tickets | engineering | yes | setup-matt-pocock-skills, triage, prototype |
| triage | engineering | yes | domain-modeling, setup-matt-pocock-skills, grilling |
| wayfinder | engineering | yes | research, domain-modeling, setup-matt-pocock-skills, triage, prototype, grilling |
| wizard | engineering | yes |  |
| grill-me | productivity | yes | grilling |
| grilling | productivity | yes |  |
| handoff | productivity | yes |  |
| teach | productivity | yes |  |
| to-questionnaire | productivity | yes |  |
| wait-what | productivity | yes |  |
| writing-for-agents | productivity | yes |  |
| git-guardrails-claude-code | misc | no |  |
| migrate-to-shoehorn | misc | no |  |
| scaffold-exercises | misc | no |  |
| setup-pre-commit | misc | no |  |
| chief-of-staff | in-progress | no | research, to-tickets, to-spec, retro, implement, implement-spec, writing-for-agents |
| claude-handoff | in-progress | no | handoff |
| loop-me | in-progress | no | grilling |
| perfect-docs | in-progress | no |  |
| setup-ts-deep-modules | in-progress | no | codebase-design |
| software-factory | in-progress | no | research, implement |
| writing-beats | in-progress | no |  |
| writing-fragments | in-progress | no | grilling |
| writing-shape | in-progress | no | grilling |

## Other sources

| Repo | Skills |
| --- | --- |
| Leonxlnx/taste-skill | design-taste-frontend |
| ayghri/i-have-adhd | i-have-adhd |
| blader/humanizer | humanizer |
| cloudflare/security-audit-skill | security-audit |
| hashicorp/agent-skills | aws-ami-builder, azure-image-builder, azure-verified-modules, new-terraform-provider, provider-actions, provider-docs, provider-resources, provider-test-patterns, push-to-registry, refactor-module, terraform-search-import, terraform-stacks, terraform-style-guide, terraform-test |
| microsoft/azure-skills | airunway-aks-setup, appinsights-instrumentation, azure-ai, azure-aigateway, azure-app-onboard, azure-app-onboard-prereq, azure-appservice-deploy, azure-cloud-migrate, azure-compliance, azure-compute, azure-deploy, azure-diagnostics, azure-enterprise-infra-planner, azure-kubernetes, azure-kusto, azure-messaging, azure-prepare, azure-quotas, azure-reliability, azure-resource-lookup, azure-resource-visualizer, azure-storage, azure-upgrade, azure-validate, discover-azure-skills, entra-agent-id, entra-app-registration, microsoft-foundry |
| pbakaus/impeccable | impeccable |
| supabase/agent-skills | supabase-postgres-best-practices |
| tt-a1i/archify | archify |
| vercel-labs/agent-skills | vercel-composition-patterns, vercel-react-best-practices, vercel-react-native-skills, vercel-react-view-transitions, web-design-guidelines |
| vercel-labs/skills | find-skills |

Not in the lock file: `graphify` (own install), `caveman` (plugin marketplace), `web-design-guidelines` (installed outside `npx skills`; Vercel-authored, source repo unconfirmed).

## Claude Code plugins

Installed with `/plugin` from these marketplaces (checked 2026-12-21). Ben AI mods have their own section below.

| Plugin | Marketplace repo | Version | What it is |
| --- | --- | --- | --- |
| caveman | JuliusBrussee/caveman | | Caveman skills and agents |
| humanizer | blader/humanizer | 5.0.0 | Same skill as the `npx skills` one (duplicate, see below) |
| i-have-adhd | ayghri/i-have-adhd | 0.5.0 | Same skill as the `npx skills` one (duplicate, see below) |
| next-steps | anthropics/claude-plugins-community | 1.0.0 | Hook, not a skill: suggests up to three next prompts after each turn |
| ui-ux-pro-max | nextlevelbuilder/ui-ux-pro-max-skill | 2.15.0 | UI/UX design skill: styles, palettes, font pairings, UX guidelines |

Duplicates: `humanizer` and `i-have-adhd` are installed both as a plugin and with `npx skills`,
so each loads twice (`humanizer` and `humanizer:humanizer`). Keep one install of each.

## Agents

Third-party agents kept in `agents/`. Sources confirmed by comparing the body text with the upstream file (2026-12-11). Front matter was changed locally (Copilot-style `model:`/`tools:`).

| Agent | Source | Upstream file | Licence |
| --- | --- | --- | --- |
| ci-monitor-subagent | nrwl/nx-ai-agents-config | `agents/ci-monitor-subagent.md` | MIT |
| principal-software-engineer | github/awesome-copilot | `agents/principal-software-engineer.agent.md` | MIT |
| dotnet-self-learning-architect | github/awesome-copilot | `agents/dotnet-self-learning-architect.agent.md` | MIT |

`dotnet-self-learning-architect`: body differs from upstream in 4 lines only (list numbering: steps 2-5 renumbered to `1.`). Measured 2026-12-14 against `github/awesome-copilot`, ignoring front matter.

`ci-monitor-subagent` has no tool limit here. Upstream limits it to two Nx MCP tools with `allowed-tools:` (Claude Code ignores that key for agents), and a `tools:` limit makes Claude Code refuse to spawn it when the Nx plugin is missing (tested). The body tells it to use only the Nx MCP tools and to reply `UNAVAILABLE` if they are absent.

## Ben AI mods

Nine Claude Code mods by Ben AI, from the "Claude Code Mods Pack" that comes with his video
"9 Insane Claude Mods I Already Can't live Without" (https://www.youtube.com/watch?v=bTqizdva04g).
Download: `benai-mods.zip` on https://benai.notion.site/Claude-Code-Mods-Pack-3ff1124570fe8169adabc87194ec89fd
(checked 2026-12-16). No GitHub repo from the author.

Not stored here: the zip states no license (only `replay-theater`, Anthropic's sample, is Apache 2.0),
and this repo is public. To add them, first get the author's permission and add a NOTICE crediting him.
GitHub copies by others (`*/benai-mods`, `jz-wilson/claude-mods`, `joel/skill-marketplace`) are not the source.

- Installed from the unzipped folder `~/.claude/benai-mods` as a directory marketplace, so nothing updates by itself.
- Installed (2026-12-26): brain-dump, helper-desk, cache-clock, handoff, reflect, chat-inventory, screen-share, mods.
  Skipped: replay-theater, because Anthropic's original is already installed from `claude-code-playground`.
- Local change: the handoff mod's `/handoff` command is `/handoff-now`, so it doesn't clash with the
  `handoff` skill (from the `mattpocock-skills` plugin). Applied by `tools/patch-benai-mods.sh`
  to the unzipped folder and the installed copy. Re-run it after unzipping a new version, then `/reload-plugins`.
- Buttons don't react to clicks (`/mods` pane, cache clock)? Mouse clicks only work in the fullscreen renderer: run
  `/tui fullscreen` (`/tui default` goes back; fix confirmed in Rex on 2026-12-26). Keyboard alternative in the normal renderer: `Ctrl+X` then `Tab` to
  focus the pane, `Tab` or arrows to move, `Enter` to press, `Esc` to return to the prompt.
