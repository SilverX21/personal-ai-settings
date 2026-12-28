# Claude Code workflow audit — 2026-12-14

Scope: `~/.claude` config, this repo, IoT-Platform config, 3,450 prompts / 308 sessions
(2026-07-10 → 2026-12-14, `~/.claude/history.jsonl`), 91 surviving main transcripts (+ subagent files).
Docs: code.claude.com/docs/en/{best-practices, costs, memory, commands, interactive-mode,
settings, model-config, checkpointing, skills, sub-agents, hooks-guide, agent-teams, headless}.
From truncated doc pages (model summary, not verbatim — verify before relying on exact numbers): 1% skill-listing
budget, writer/reviewer pattern, Stop-hook examples, skill preloading into subagents.

Order: smallest fix → biggest change. Each item: **Finding → Why → Fix**.

## Status — checked 2026-12-16

Legend: ✅ done · 🟡 partly done · ⬜ to do · 🔁 habit (can't be checked from files) · ⛔ won't do.

**Still to do:**

| Item | What's left |
|---|---|
| 4.6 | Quieter commands done in `test-affected` and `ado-deliver`. Open, only if big outputs keep showing up: a `tail` hook, or big test suites in a subagent |
| 4.7 | Decide on the plan-tool threshold |
| 5 | Try `review-gate` on a real branch. Build `whats-next`. Run the Part C eval. Try `/ado-deliver` on a throwaway branch (Part B steps 6–7) |
| 6 | Extract the shared text of `new-project.md` / `ongoing-project.md` into one file |
| 7 | `ui-verifier`, protect-files hook, auto-format hook, post-compaction context hook |

---

## 0. The 20% that gives 80%

| # | Do this | Effort | Section | Status |
|---|---|---|---|---|
| 1 | Load the kernel rules in every project (today they're **not loaded** in IoT-Platform, where 55% of your prompts happen) | 5 min | 1.1 | ✅ |
| 2 | Set `attribution` to empty in settings: stop typing "no AI attribution" | 1 min | 1.2 | ✅ |
| 3 | Give Claude a check to run (test/command/screenshot) in every task prompt, and ask for the evidence | habit | 2.1 | 🔁 |
| 4 | Turn IoT-Platform `.github/instructions/*` into `.claude/rules/*` with `paths:`, so they auto-load by file | 1 h | 4.1 | ✅ |
| 5 | Build 3 skills: `ado-deliver`, `fix-finding`, `test-affected` + use the prompt templates | 2–3 h | 5, 6 | 🟡 4 skills installed; 1 to build; templates ✅ |

---

## 1. One-line config fixes (minutes each)

### 1.1 ✅ Kernel rules don't load in IoT-Platform — **Critical**

> **Done:** `install.sh` links `AGENTS.md` → `~/.claude/rules/kernel.md` (a symlink, not a copy: edit the repo file, not the link). IoT `CLAUDE.md` starts with `@AGENTS.md`. `~/AGENTS.md` holds only graphify; "sacrifice grammar" is gone.
>
> **Update (2026-12-28):** the `kernel.md` link and its `install.sh` step are removed. `~/.claude/CLAUDE.md` now holds the same rules, so the link loaded them twice.

- **Finding:** IoT-Platform has a `CLAUDE.md`. Claude Code reads `AGENTS.md` **only when no CLAUDE.md exists** in the
  working directory or above (memory docs). Checked the last 5 IoT-Platform transcripts: `~/AGENTS.md` and this
  repo's kernel `AGENTS.md` were loaded **0 times**. `~/.claude/CLAUDE.md` holds only the graphify note.
  `install.sh` doesn't deploy the kernel anywhere.
- **Why:** Communication, "never commit", review table, PT-PT rules — none of it applies where you work most.
- **Fix:** put the kernel in a user-level rules file (user rules in `~/.claude/rules/` load in every project).

Part A: Install the kernel
1. Run: `mkdir -p ~/.claude/rules`
2. Run: `cp "$HOME/Docs do Nuno/personal-ai-settings/AGENTS.md" ~/.claude/rules/kernel.md`
   (copy, not symlink: the Edit tool refuses writes through symlinks).
3. Add the same copy step to `install.sh` so it survives re-installs.
4. Keep this repo's `AGENTS.md` as the single source (other tools — Codex, Copilot, Cursor — read AGENTS.md).
   Move the communication line from `~/AGENTS.md` into it, and resolve the conflict "sacrifice grammar" vs
   "clarity beats concision" (see 4.5) while you're there.

Part B: Check
5. Open a new session in `~/Projects/IoT-Platform`.
6. Run `/context all` → expected: `~/.claude/rules/kernel.md` listed under memory files.

**Done when:** `/context all` in IoT-Platform lists `kernel.md`.

Also (project level): put `@AGENTS.md` as the first line of IoT-Platform `CLAUDE.md` — `prompts/README.md` step 6
already says to do this, it just wasn't done there.

Alt: `/config` → *Project instructions* → `claude-md-and-agents-md` loads both files everywhere.

### 1.2 ✅ "No AI attribution" typed by hand — 24 prompts

> **Done:** `attribution` empty in `~/.claude/settings.json` and IoT `.claude/settings.json`.

- **Finding:** 24 prompts mention attribution ("no AI attribution trailer" etc.). The rule also lives in IoT CLAUDE.md and
  copilot-instructions. CLAUDE.md is guidance; the harness still injects a `Co-Authored-By` instruction.
- **Fix (deterministic):** settings key `attribution` (`includeCoAuthoredBy` is deprecated).

1. Open `~/Projects/IoT-Platform/.claude/settings.json`.
2. Add at top level: `"attribution": { "commit": "", "pr": "" }`
3. If you want it everywhere, add it to `~/.claude/settings.json` instead.
4. Commit something small in a new session → expected: no `Co-Authored-By` line in `git log -1`.

### 1.3 ✅ Transcripts auto-deleted after 30 days

> **Done:** `cleanupPeriodDays: 180` in `~/.claude/settings.json`.

- **Finding:** 308 sessions in history, only 91 main transcripts left (oldest ≈ 2026-11-11). `cleanupPeriodDays`
  unset → 30-day default. Same retention sweeps
  `/rewind` file snapshots.
- **Fix:** add `"cleanupPeriodDays": 180` to `~/.claude/settings.json`. Lets `/insights`, `/usage` and audits like
  this one see the full half-year.

### 1.4 ✅ Custom `/plan` shadows the built-in `/plan`

> **Done:** `~/.claude/commands/plan.md` deleted. Step 2 ⛔ won't do (decided 2026-12-16): `code-review` is Matt Pocock's upstream skill (`~/.agents/.skill-lock.json`), shared with Grok and Junie and called by name from his `implement`, `implement-spec`, `ask-matt` and `tdd` skills, so it keeps its name. Step 3 done (2026-12-16): IoT `.claude/skills/security-review` → `iot-security-review` (folder and `name:`), with the local `CLAUDE.md` and `.claude/skills/prepare-pr` updated and a note in `CLAUDE.md` mapping the `security-review` named in `AGENTS.md` and repo docs to it. Local only: `.claude/` and `CLAUDE.md` are gitignored; the team's `.github/skills/security-review` is unchanged. The local copy was then rebuilt from the team's current version (2026-12-16), since the old one pointed at a missing `.github/rules/` folder; only `name:` differs now.

- **Finding:** `~/.claude/commands/plan.md` defines `/plan`. Built-in `/plan [description]` enters plan mode.
  You also have `plan-master` (same content). Same story for skills named `code-review` and `security-review`
  (in `~/.claude/skills` **and** IoT `.claude/skills`) vs bundled `/code-review` and `/security-review`.
- **Why:** you can't tell which one runs; docs/behaviour drift.
- **Fix:**
  1. Delete `~/.claude/commands/plan.md` (keep `/plan-master`).
  2. Rename your `code-review` skill folder → `review-standards-spec` (it does Standards+Spec, a different job
     than the bundled one).
  3. Rename IoT `.claude/skills/security-review` → `iot-security-review`, or delete it if the bundled one is enough.

### 1.5 ✅ `/steps` can't be used by Claude

> **Done:** `disable-model-invocation` removed.

- **Finding:** `skills/steps/SKILL.md` has `disable-model-invocation: true`, so `steps` isn't in Claude's skill
  list. When you write "use the /steps skill" inside a prompt, Claude can't load it (this report applies its format
  by hand).
- **Fix:** remove that line. It has no side effects; manual-only is meant for deploy/commit-type skills.

### 1.6 🔁 `/reload-skills` used 23×, `/reload-plugins` 40×

- **Finding:** skill edits under skill dirs are picked up live (skills docs). `/reload-skills` is only needed for
  new folders/renames.
- **Fix:** stop running it after editing a SKILL.md body.

### 1.7 ⛔ Cap session size before quality drops

> **Won't do** (decided 2026-12-16): no `autoCompactWindow` cap. Manage size by hand (see 2.3).

- **Finding:** p90 peak context 230k, max 739k (see 2.3). 1M window means auto-compaction kicks in very late.
- **Fix:** `/autocompact 300k` (or `"autoCompactWindow"` in settings) so long sessions compact before they degrade.

### 1.8 ✅ `/model` typed 69×, `/effort` 18×

> **Done:** `fix-finding` has `effort: high`, `test-affected` has `model: sonnet` (installed 2026-12-16).

- **Fix:** put `model:` / `effort:` in the frontmatter of the skills that need them (e.g. `fix-finding` →
  `effort: high`; `test-affected` → `model: sonnet`). Mid-prompt switch: **Option+P** (model), **Option+O** (fast).
- Docs guidance for effort: `medium` = default, clear-scope daily work. `high` = bug fixes in existing code,
  edge cases. `max` = only hard unattended problems (overthinks on ordinary tasks). Your default `medium` is right;
  bump to `high` for security fixes and hard bugs only.

---

## 2. Habits (free, biggest quality lever)

### 2.1 🔁 Give Claude a check — Anthropic's #1 practice

Docs: *"Give Claude a check to run. If it has no pass/fail check, 'looks done' is all it has."*
Your prompts already do this well in IoT ("write the failing test first and show it red"). Extend it:
- Always end task prompts with **how to verify** + **ask for evidence** (command output, screenshot), not "tests pass".
- UI work (136 prompts with screenshots you pasted): let Claude take its own screenshots — `/run` + `/verify`, or
  Playwright MCP. You paste only when it disagrees with reality.

### 2.2 🔁 Two failed corrections → `/clear`, not a third

Docs: *"`/clear` plus one new prompt that folds in what you learned works better almost every time."*
Your `/clear` count (145) is good. Add the rule: after 2 misses, `/clear` + rewritten prompt.
Alt: **Esc Esc** (empty input) → `/rewind` → "Restore code and conversation" to the last good point.

### 2.3 🔁 Watch session size

> **Done (files):** step 3 done 2026-12-16: IoT `CLAUDE.md` (local, gitignored) ends with a `# Compact instructions` section: keep work item id, branch, goal, files changed, failing tests, decisions and gate status; drop file dumps and logs. The rest is habit.

- **Finding:** peak context per session p50 61k, **p90 230k, max 739k**; 21 sessions over 200k.
  Every turn re-sends the whole conversation. Long mixed sessions lower adherence.
- **Fix:**
  1. One task per session. `/rename <task>` at start → resume later with `claude --resume <task>`.
  2. Run `/context` when a session feels slow; over ~150k → `/compact keep <what matters>` or `/clear`.
  3. Add a `# Compact instructions` section to IoT CLAUDE.md (read during compaction), e.g. "keep work item id,
     branch, failing test names, decisions".
  4. Side questions → `/btw` (not added to history). You used it 10× — use it more.

### 2.4 🔁 Batch approvals — ~120 "yes / go / continue" prompts

- **Finding:** ~120 one-word confirmations ("yes", "go", "yes, please :)", "you can continue").
  Each is a full turn re-sending context.
- **Fix:** state the stop points up front: *"Do A, B, C. Stop only before push."* For long work use `/goal <done
  condition>` so Claude keeps going until the condition holds.

### 2.5 ✅ Kernel "Never commit" vs reality

> **Done:** kernel now says "Commit only when asked. Never push or open a PR without asking."

- **Finding:** kernel says "Never commit". You ask for commits constantly (323 prompts mention commit; 34
  `caveman-commit` runs; many "commit X, then ask before pushing").
- **Fix:** change the kernel rule to what you actually want: *"Commit only when asked. Never push or open a PR without
  asking."* Contradictory rules cost turns and make Claude second-guess.

### 2.6 🔁 Prompt style: drop old tricks

Docs list as obsolete: IMPORTANT / ALL CAPS, "think hard", "be thorough", "don't be lazy", describing architecture in
CLAUDE.md. If a rule keeps getting missed, it belongs in a **hook or deny rule**, not more emphasis.
Use "be ambitious" when you want broader scope (default is conservative).

---

## 3. Built-in commands you're under-using

Used by you: `/clear` 145, `/code-review` 53, `/security-review` 19, `/btw` 10, `/context` **1**, `/usage` 7.

| Command / key | What for | When |
|---|---|---|
| `/context` | what's eating context (memory files, skills, MCP) | weekly + when slow |
| `/usage` | tokens by skill, subagent, plugin, MCP; press `f` for fixes | weekly |
| `/insights` | HTML report on recent sessions | monthly (after 1.3) |
| `/doctor prompt-audit` | finds outdated / conflicting / missing-file instructions | after any CLAUDE.md change |
| `/doctor` | unused skills + their context cost | monthly |
| `/rewind`, **Esc Esc** | restore code / conversation / both; "Summarize from here" | wrong turn |
| `/branch`, `/fork` | try an alternative without losing the current line | design choices |
| `/goal <condition>` | keep working until condition true | long tasks (replaces "continue") |
| `/compact <focus>` | targeted compaction | >150k context |
| `/code-review high --fix` | review + apply fixes; levels `low…max`, `ultra` (cloud) | before PR |
| `/simplify` | reuse/simplification pass (no bug hunting) | after feature green |
| `/verify`, `/run` | launch app, check the change for real | UI / API changes |
| `/batch <change>` | large mechanical change split into 5–30 units, worktrees + PRs | migrations, renames |
| `/fewer-permission-prompts` | builds allowlist from your transcripts | once per repo |
| `/recap`, `/diff` | one-line summary; view pending diff | returning to a session |
| `/background`, **Ctrl+B** | detach session / background a running command | long test runs |
| `claude -w <name>` | parallel session in its own worktree | 2 tasks at once |
| **Ctrl+G** | write long prompts in your editor | prompts > 3 lines |
| **Ctrl+R** | search prompt history | reuse past prompts |
| `!cmd` | run shell, output lands in context | `!az login`, quick checks |

---

## 4. Cleanup (hours) — less noise, faster sessions

### 4.1 ✅ IoT-Platform: Copilot rules → Claude rules

> **Done:** 16 `.claude/rules/*.md` with `paths:`, generated by `.claude/scripts/sync-claude-rules.mjs` (with a test) on a SessionStart hook instead of pre-commit. `CLAUDE.md` is 198 lines and no longer says "open the instructions file yourself". Not checked: `/doctor prompt-audit`, `/context all`.

- **Finding:** IoT CLAUDE.md tells Claude to **manually open** `.github/instructions/<area>.instructions.md`
  (16 files, path-scoped via `applyTo:`). It often won't. CLAUDE.md is also 231 lines / 14k chars (docs: keep
  under 200 lines; longer lowers adherence).
- **Fix:** `.claude/rules/*.md` with `paths:` frontmatter load automatically when Claude touches matching files.

Part A: Generate rules from the Copilot files (one source of truth)
1. Write `tools/sync-claude-rules.sh` in IoT-Platform: for each `.github/instructions/*.instructions.md`, write
   `.claude/rules/<name>.md` with frontmatter `paths:` = the file's `applyTo:` globs, body = `@` import of the
   source file (or a copy).
2. Run it; commit the generated `.claude/rules/`.
3. Add it to a pre-commit hook (or CI check) so the two never drift.

Part B: Shrink CLAUDE.md
4. Delete the "open the matching instructions file yourself" paragraph.
5. Move procedures (delivery closure, PR steps) into skills; keep only facts needed every session.
6. Target < 200 lines. Check: `wc -l CLAUDE.md`.
7. Run `/doctor prompt-audit` → fix what it flags.

Part C: Check
8. New session → ask Claude to edit a file under `apps/web/` → `/context all` lists
   `frontend-react-and-vite.md`.

**Done when:** rules load by path without being asked; CLAUDE.md < 200 lines.

### 4.2 ✅ Hooks firing on every tool call for tools you may not use

> **Done (updated 2026-12-26):** `~/.claude/settings.json` has 4 hooks left: graphify (`PreToolUse`), impeccable
> (`PostToolUse` and `Stop`) and Rex (`SessionStart`). The Orca, herdr and iTerm2 `cc-status` leftovers were removed.
> The finding below describes the state at audit time.

- **Finding:** every tool call runs 2 PreToolUse + 2 PostToolUse hooks: iTerm2 `cc-status` (async) and the
  **Orca** hook (synchronous) — Orca isn't running now. With Orca off the script exits fast, so the cost is one
  shell spawn per tool call: small, but pointless. Orca hooks cover 15 events. Also a `herdr`
  SessionStart hook (herdr not running) and a Rex SessionStart hook. You're on Rex now: 4 terminal integrations.
- **Fix:**
  1. Decide which terminal tool you keep (Rex? iTerm2? Orca? herdr?).
  2. `/hooks` → remove entries of the ones you dropped (or edit `~/.claude/settings.json` → `hooks`).
  3. Back up first: `cp ~/.claude/settings.json ~/.claude/settings.json.bak-$(date +%Y%m%d)`.

### 4.3 ✅ Skill sprawl

> **Partly done:** 31 user skills, 27 IoT skills, 0 duplicated; `skillOverrides` down to 9 + 15 (user) and 5 (IoT). Handoff (2026-12-16): both kept on purpose; the mod's command renamed `/handoff` → `/handoff-now` by `tools/patch-benai-mods.sh` so they no longer clash (see `upstream.md`). `/doctor` run on 2026-12-17. Applied: the 5 Copilot-format agents (`DocsExplorer`, `plan-*`) re-linked to their converted copies in `.build/agents/`, because the old links pointed at the sources, whose `model:` list Claude Code can't read, so they ran on Opus (now `plan-explorer` Haiku, the rest Sonnet); 3 frontmatter values quoted (`ado-deliver`, `fix-finding` `argument-hint`; `Explore` description), with `tools/check_frontmatter.py` to catch more; `skillOverrides: off` for `humanizer` (the plugin copy stays), `rex`, 3 unused `vercel-*` skills and `web-design-guidelines`; `travel-partner@synced` and `plan-master@synced` disabled (the repo versions stay); the graphify note in `~/.claude/CLAUDE.md` removed and `~/AGENTS.md`'s graphify rules made conditional on a `graphify-out/` folder. ⛔ Won't do: turning off the manual-only `ask-matt`, `chief-of-staff`, `wayfinder`. Left to the user: `claude update` (2.1.349 → 2.1.351; background updates are off).

- **Finding:** 78 user skills + 64 IoT project skills; **38 duplicated** in both places; ~70 entries in two
  `skillOverrides: off` lists; 10 benai mods; 3 handoff tools (`handoff`, `claude-handoff`, handoff mod).
  The model invoked the Skill tool only 21× in the retained transcripts (~last month). Skill descriptions share a listing budget of 1% of
  context; least-used ones get dropped first.
- **Fix:**
  1. One home per skill: generic → `~/.claude/skills` (via this repo + `install.sh`); IoT-only → IoT `.claude/skills`.
     Delete the other copy.
  2. Delete skills you've turned `off` and never use, instead of overriding them.
  3. For skills you only run by hand, add `disable-model-invocation: true` (description leaves context).
  4. Keep one handoff tool.
  5. Run `/doctor` → remove what it lists as unused.

### 4.4 ✅ Agent sprawl

> **Partly done (2026-12-16):** `Explore` agent added in the repo (`agents/Explore.md`, linked by `install.sh` to `~/.claude/agents/Explore.md`; `model: haiku`, tools `Read, Grep, Glob, Bash`, read-only prompt; `tools/claude-agent.py` now keeps model aliases instead of dropping them); `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` lowered 20 → 8 (backup: `~/.claude/settings.json.bak-20261216`). ⛔ Won't do (decided 2026-12-16): step 1 (archive unused agents) and step 2 (enforced `tools:` on reviewers), because they're not needed.

- **Finding:** 14 user agents + plugin dotnet agents + same agents in `agents/` and `skills/dotnet-master/agents/`.
  Real use in retained transcripts (~last month only — check `/usage` before archiving): `general-purpose` 41, `web-fetch` 15, `infra-e2e-tester` 8, everything else ≤3.
  `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=20` lets a fan-out burn tokens fast.
- **Fix:**
  1. Keep: `plan-*` set, `code-reviewer`, `infra-e2e-tester`, one .NET set (plugin version). Archive the rest.
  2. Read-only reviewers: `tools: Read, Grep, Glob` (enforced) — not just "don't edit" in the prompt.
  3. Cheap explorer: add `~/.claude/agents/Explore.md` with `model: haiku` (docs-supported override).
  4. Lower `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` to 5–8.

### 4.5 ✅ Overlapping style layers

> **Done:** "sacrifice grammar" removed; `outputStyle: Concise` set. ⛔ Won't do (decided 2026-12-16): `caveman` and `i-have-adhd` stay enabled, because they're used a lot.

- **Finding:** `outputStyle: Concise` + caveman plugin (`/caveman` 93×) + i-have-adhd + kernel "be concise" +
  AGENTS.md "sacrifice grammar". Five sources for one preference; they cost context and can conflict
  ("clarity beats concision" vs "sacrifice grammar").
- **Fix:** keep one (kernel rule + `outputStyle`), drop the rest or use caveman only on demand.

### 4.6 🟡 Big tool outputs

> **Partly done (2026-12-16):** fix 1 (quieter commands). `test-affected` emits every .NET command with `--logger 'console;verbosity=minimal'`: plain `dotnet test` is already minimal (762 characters for one IoT test class with 16 tests, the same with and without the flag; `normal` gives 3,382), so the flag only matters where runsettings or `VSTestVerbosity` raise it. A filter that matches nothing still prints "No test matches". It is a VSTest option, so a repo on Microsoft.Testing.Platform would reject it. `ado-deliver` asks `az` for only the fields it needs (`--query … -o tsv`, or `-o none` when only success matters). It uses `az`'s own `--query`, not `| jq`: a pipe reports jq's exit code, so a failed `az` would look like a success, and `jq` isn't in the skill's `allowed-tools`. The PR query (`pullRequestId`, `repository.webUrl`) is untested until the first real `/ado-deliver` run (section 5, Part B). `grep ERROR` on logs isn't used: no skill reads logs yet. Build output from `dotnet test` still prints (about 400 characters). Open: the `tail` hook and running big suites in a subagent, only if big outputs keep showing up.


- **Finding:** 106 tool results > 20k chars (test runs, logs, `az` JSON). Default inline Bash cap is 30k chars.
- **Fix:** PreToolUse hook (docs pattern) that rewrites test commands to pipe through `tail -n 100`; or tell skills
  to use `dotnet test --logger "console;verbosity=minimal"`, `jq` filters on `az` output, `grep ERROR` on logs.
  Run verbose suites in a subagent so only a summary returns.

### 4.7 ⬜ helper-desk plan tool overhead

- **Finding:** `mcp__helper-desk__plan` = 1,132 of ~5,400 tool calls (~21%). Each is a round-trip.
- **Fix:** raise its threshold to tasks with 4+ steps, or accept it as the price of the progress bar.

---

## 5. 🟡 New skills (from your repeated prompts)

> **Partly done:** #1–3 written and installed with `./install.sh` on 2026-12-16 (links in `~/.claude/skills`). `test-affected` is in Claude's skill list; `ado-deliver` and `fix-finding` are manual-only (`disable-model-invocation`), so they only show in the `/` menu. Not yet tried on a real branch. #4 `review-gate` written and installed on 2026-12-28, tried only on a small test repo. #5 not started.

Format for all: `SKILL.md` < 500 lines, key use case first in `description`, scripts in `scripts/`.

| # | Skill | Evidence | What it does | Frontmatter |
|---|---|---|---|---|
| 1 🟡 | `ado-deliver` | 97 Bash calls hand-building `TOKEN=$(az …)` + `ORG=…`; "create the WI, commit with #wiid, push, create PR" | create/show work item, branch `<type>/<desc>`, commit `type(scope): #wiid msg`, push, PR with WI link | `disable-model-invocation: true`, `allowed-tools: Bash(az *) Bash(git add *) Bash(git commit *) Bash(git checkout *)` (push stays gated) |
| 2 🟡 | `fix-finding` | "Fix code-review finding #2 … failing test first … re-run affected tests" (dozens) | `/fix-finding <ids>`: read findings table → per id: failing test (show red) → fix → green → affected tests only → update Status column | `argument-hint: [finding ids]`, `effort: high` |
| 3 🟡 | `test-affected` | "run X tests only", `NX_PARALLEL=1`, `nx affected -t test` soft-denied | map changed files → Nx projects / .NET test filters; print exact commands; run them with trimmed output | `model: sonnet`, `!`git diff --name-only`` injection |
| 4 🟡 | `review-gate` | "re-run /security-review and /code-review on the final diff" | run both on the branch diff in parallel subagents, scoped "correctness, skip style", output kernel review table | none: `context: fork` was dropped because the skill starts its own two subagents |
| 5 ⬜ | `whats-next` | "what's next?", "what's missing?", "merged! what's next?" | read `docs/plan/*.md` / RESUME.md + open WIs + branch state → next 3 actions | read-only |

Step guide — build skill #1 (pattern for the rest):

Part A: Scaffold
1. Run: `mkdir -p "$HOME/Docs do Nuno/personal-ai-settings/skills/ado-deliver/scripts"`
2. Create `SKILL.md` with `name`, `description` ("Create Azure DevOps work items, commit with #id, push and open a
   PR…"), `disable-model-invocation: true`, `argument-hint: [wi-id or "new"]`.
3. Write `scripts/ado.sh` with subcommands `wi-show`, `wi-create`, `pr-create`. Token once (the exact command from
   your transcripts):
   `az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 --query accessToken -o tsv`.
   Keep org/project in variables at the top (config, not hardcoded in prose).
4. In SKILL.md: steps (check branch ≠ main → commit → **ask before push** → push → PR), link the script.

Part B: Install + test
5. Run `install.sh` (or symlink like `steps`).
6. In IoT-Platform: `/ado-deliver 54328` on a throwaway branch.
7. Check the PR in Azure DevOps has the WI linked and no attribution trailer.

Part C: Eval
8. Use `anthropic-skills:skill-creator` to run 3 test prompts and tune the description.

**Done when:** one command takes you from staged changes to a linked PR.

---

## 6. 🟡 New prompts (copy-paste templates)

> **Partly done:** `prompts/templates.md` has all 5 templates. Shared-text extraction of `new-project.md` / `ongoing-project.md` still open.

Put these in `prompts/templates.md`. They encode the docs' rules: specific files, a check to run, explicit stop points.

**6.1 Task skeleton (any change)**
```text
Goal: <one sentence>.
Where: <files / folders>.
Done when: <command> passes and <observable result>. Show me the output.
Stop points: stop only before <push / migration / deleting X>.
Out of scope: <what not to touch>.
```

**6.2 Fix review finding (test-first)**
```text
Fix finding #<n> from <review file>: <one line>.
1. Write the failing test in <test file>; run it and show it red.
2. Fix at the root cause; show it green.
3. Run only <affected suites>. Don't run the full suite.
4. Update the finding's Status column. Don't commit.
```

**6.3 Read-only investigation**
```text
Read-only, change nothing. Find where <X> comes from / why <symptom>.
Look at <places>. Answer with file:line evidence and your confidence.
If you'd need to run something with side effects, ask first.
```

**6.4 Commit + PR with work item**
```text
Commit <files> as `<type>(<scope>): #<wi> <message>` on branch <type>/<desc>.
Then stop and ask before pushing. After I say go: push and open the PR linked to #<wi>.
```

**6.5 Spec interview (new feature)**
```text
Interview me about <feature> one question at a time until you can write SPEC.md
(scope, edge cases, acceptance checks, out of scope). Then write it and stop.
I'll start a fresh session to build from it.
```

Existing `prompts/new-project.md` (540 lines) and `ongoing-project.md` (611 lines): fine as one-off pasted prompts
(they're not loaded every session). The README notes they share ~80% of text — extract the shared part into one file
both reference, so they can't drift.

---

## 7. 🟡 New agents / hooks

> **Partly done:** push guard is in `~/.claude/settings.json` (`ask`); `Explore` override added. The rest is open.

| Item | Type | Why | Status |
|---|---|---|---|
| `Explore` override, `model: haiku` | agent | cheap codebase sweeps | ✅ |
| `ui-verifier` (Playwright MCP, `tools:` browser + Read) | agent | stops you pasting screenshots; returns a pass/fail + screenshot | ⬜ |
| Protect-files hook (`.env`, `*.lock`, migrations already applied) | PreToolUse, exit 2 | rules that must never break → hooks, not CLAUDE.md | ✅ `hooks/protect-files.sh` (35 checks), wired into `~/.claude/settings.json` under `hooks.PreToolUse` (2026-12-17). "Already applied" is approximated as "committed". |
| Auto-format after edit (`dotnet format` on `.cs`, prettier on `.ts/.tsx`) | PostToolUse `Edit\|Write` | removes "fix formatting" turns | ⬜ |
| Re-inject context after compaction (`git branch --show-current; git log -5 --oneline; cat .claude/RESUME.md`) | SessionStart matcher `compact` | keeps branch/WI after compaction | ⬜ |
| Push guard (`Bash(git push *)` → ask) | permission `ask` rule | matches your real rule, deterministic | ✅ |

Skip a Stop-hook "run all tests" gate for now: it runs every turn end and costs tokens; use `review-gate` on demand.

---

## 8. Bigger workflow upgrades

### 8.1 🔁 Writer / reviewer split
Docs pattern: one session writes, a **fresh** session reviews without having seen the writing. Today you review in the
same session (reviewer has the author's bias). Do: finish feature → `/clear` (or `claude -w review`) →
`/code-review high` → paste findings back → `/fix-finding`.

### 8.2 🔁 Spec-first for features
Docs: have Claude interview you and write `SPEC.md`, then build in a **new** session from the spec. You have
`grilling` / `to-spec` already — make the flow fixed: `/grilling` → `to-spec` → `/clear` → `/plan-master SPEC.md`
→ implement.

### 8.3 ✅ Parallel work with worktrees

> **Done** (2026-12-16): IoT `.worktreeinclude` copies the local Claude setup into each worktree Claude creates: `/CLAUDE.md`, `/.claude/settings.json`, `/.claude/settings.local.json`, `/.claude/rules/**`, `/.claude/skills/**`, `/.claude/scripts/**`, `/.env`. It's local only (in `.git/info/exclude`), like the files it copies. Checked with three throwaway worktrees; the last one matched the main checkout in full.
> - Patterns are anchored with `/`: a bare `CLAUDE.md` also matched `.claude/tmp/backup-*/CLAUDE.md`.
> - `.claude/` isn't listed whole, because worktrees live in `.claude/worktrees/` and would get copied into each other.
> - Symlinks aren't copied. `.claude/skills/pr` was the only one (a link to `.agents/skills/pr`), so it's now a real copy like the other skills (2026-12-16). If you update `.agents/skills/pr`, copy it over again.
> - `/.env` added 2026-12-16 so a worktree can run the app. Gitignored files don't count as changes when a worktree is removed, so edits to a worktree's `.env` are lost: copy them back first.

`claude -w <task>` per independent task (you already have `.claude/worktrees` in IoT). Add needed gitignored files
(`.env`) to `.worktreeinclude`. Use `/batch` for mechanical repo-wide changes.

### 8.4 🔁 Headless for repetitive chores
`claude -p "…" --allowedTools "…" --max-turns 20 --max-budget-usd 2 --output-format json` for things like
"update docs/platform/e2e-feature-coverage.md from specs". Run on 3 items first, fix the prompt, then the rest.

### 8.5 Agent teams — not yet
Experimental, ~7× tokens in plan mode. Only for parallel review/debugging with competing hypotheses. Subagents cover
your current needs.

---

## Data appendix

| Metric | Value |
|---|---|
| Prompts / sessions (6 mo) | 3,450 / 308 |
| By project | IoT-Platform 1,913 · home 633 · personal-ai-settings 432 · BQGConnector 200 · setup-helper 181 |
| Median prompt length | 99 chars (p90 261) |
| Model turns | Sonnet 5.5 5,827 · Opus 5.5 3,489 · Haiku 114 |
| Tokens | cache read 1.72B · cache write 36M · output 8.9M |
| Peak context / session | p50 61k · p90 230k · max 739k |
| Tool calls | Bash 2,940 · plan tool 1,132 · Edit 604 · Read 235 · Agent 90 · Skill 21 |
| Tool results > 20k chars | 106 |
| Top slash commands | /clear 145 · /caveman 93 · /model 69 · /code-review 53 · /prepare-pr 42 · /reload-plugins 40 |

Limits: transcripts older than 30 days are deleted (1.3), so tool/token stats cover 91 main sessions (+ their subagent
files) from ~the last month; prompt stats cover all 308.
