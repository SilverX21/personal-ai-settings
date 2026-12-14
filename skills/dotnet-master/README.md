# .NET Master — Claude Code plugin

A self-contained Claude Code **plugin** for .NET / C# work. One folder bundles everything:

- the **skill** that holds all the standards,
- **five subagents** that each own a stage of the workflow,
- **deterministic hooks** that enforce the standards on every edit,
- the **`scaffold-feature`** skill that runs the whole pipeline.

It loads in place as a **skills-directory plugin** (no marketplace, no install step): the folder
lives under `~/.claude/skills/` and is promoted to a plugin by its `.claude-plugin/plugin.json`
manifest.

## Scope — .NET only

This plugin operates **on** .NET projects. A .NET repo legitimately contains TypeScript,
SQL, YAML, Dockerfiles and Terraform; those are read when they explain how the .NET
project builds or deploys, and are **never** analyzed, formatted, or linted by this
plugin.

| Layer                                | Boundary                                                                                                                                                                           |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SKILL.md`                           | Declares in-scope artifacts and the modification boundary                                                                                                                          |
| `format.sh` · `lint-antipatterns.sh` | C# source only, via `is_csharp_source()` — also excludes `bin/`, `obj/`, `node_modules/`, and generated `*.g.cs` / `*.Designer.cs`                                                 |
| `guard.sh`                           | **File-type-wide inside a .NET repo; exits 0 outside one.** A .NET repo is any folder (or parent) with `*.sln`/`*.slnx`, `*.csproj`/`*.fsproj`/`*.vbproj`, `Directory.Build.props` or `global.json`. It is a safety guard, not a .NET analyzer — a leaked `.pem` is a leaked `.pem` in any language. It only blocks; it never reads, analyzes, or modifies. |
| Agents                               | Scan with `-prune` on directory names and `--include` on .NET globs                                                                                                                |

Exclusions match **directory segments**, never substrings — `grep -v "bin\|obj\|Tests"`
silently drops `WebinarService.cs` and `ProtestsController.cs`.

## Namespacing — what you type

Because everything is bundled in a plugin, all components are addressed under the
`dotnet-master:` namespace:

| Component | How you reference it                                                                                                   |
| --------- | ---------------------------------------------------------------------------------------------------------------------- |
| Skills    | `dotnet-master:dotnet-master` (standards) · `dotnet-master:scaffold-feature` (pipeline) — auto-load by description too |
| Agents    | `@agent-dotnet-master:dotnet-architect` (and the other four)                                                           |

## Design principle — one source of truth

All coding standards (stack, versions, C# style, naming, async, EF Core, error handling,
logging, security defaults, anti-patterns) live in **one place**: the `dotnet-master` skill.

The agents do **not** repeat those standards. Each agent preloads the skill via its
frontmatter and adds only its own role-specific workflow:

```yaml
skills:
  - dotnet-master
```

> **Why:** standards used to be copy-pasted across six files and had already drifted
> (Moq vs not, `ct` vs `cancellationToken`, package-name typos). With one source, a change
> like "drop Moq" happens once and every agent picks it up. Edit standards in the skill —
> never in an agent file.

## The pipeline

```
        ┌─────────────┐
        │  architect  │  plans first — writes PLAN.md + contracts, no code
        └──────┬──────┘
               │ PLAN.md
        ┌──────▼──────┐
        │ implementer │  reads PLAN.md, writes the production code
        └──────┬──────┘
               │ code
        ┌──────▼──────┐
        │   tester    │  writes unit + integration tests (can run in parallel)
        └──────┬──────┘
               │ tests
   ┌───────────┴───────────┐
   ▼                       ▼
┌──────────┐         ┌──────────┐
│ reviewer │         │ security │   two READ-ONLY gates before merge
└──────────┘         └──────────┘
```

| Agent                | Role                                                       | Access                              | Model               | Output               |
| -------------------- | ---------------------------------------------------------- | ----------------------------------- | ------------------- | -------------------- |
| `dotnet-architect`   | Designs structure, picks architecture, defines contracts   | Read + Write (plans/contracts only) | `claude-sonnet-5-5` | `PLAN.md`            |
| `dotnet-implementer` | Turns the plan into production code                        | Full read/write/bash                | `claude-sonnet-5-5` | code                 |
| `dotnet-tester`      | Unit + integration tests (xUnit, Testcontainers, Shouldly) | Full read/write/bash                | `claude-sonnet-5-5` | tests                |
| `dotnet-reviewer`    | Correctness/perf/standards review                          | **Read-only**                       | `claude-sonnet-5-5` | `REVIEW.md`          |
| `dotnet-security`    | Deep OWASP/secrets/authz review                            | **Read-only**                       | `claude-sonnet-5-5` | `SECURITY-REPORT.md` |

> **Model.** All five agents use `claude-sonnet-5-5`. Approved models, opt-in models and
> platform limits: [`best-practices/model-policy.md`](../../best-practices/model-policy.md).

**Scoping rule for every agent:** work from the change set (`git diff --name-only`), not
the repository. Never truncate a file list with `head` — a review that silently covers 50
of 300 files but reads as complete is worse than no review.

The reviewer defers the full standards checklist to the skill, and deep security to
`dotnet-security`, so nothing is duplicated.

Run the whole pipeline in one shot by invoking the `dotnet-master:scaffold-feature` skill (describe the feature).

## Hooks — deterministic enforcement

The skill's standards are also enforced automatically. Hooks are wired in `hooks/hooks.json`
and run the scripts in `scripts/` (paths use `${CLAUDE_PLUGIN_ROOT}`):

| Hook                           | Event · matcher                          | What it does                                                                                                                                                                                                                                                                                                                                                                    |
| ------------------------------ | ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scripts/guard.sh`             | `PreToolUse` · `Bash\|Read\|Edit\|Write` | Denies recursive deletes of root-ish paths (with or without `-f`); force-pushes, deletes (`:main`, `--delete`) or prunes (`--prune` with a wildcard refspec or `--all`) of the branches in `PROTECTED_BRANCHES` (default `main master`, set near the top of the script), including wildcard refspecs (`+refs/heads/*:refs/heads/*`), `HEAD`/`@` and matching (`:`, `+:`) refspecs, a bare `git push -f` while `main`/`master` is checked out (also after `cd` or `( cd`), is the upstream under `push.default=upstream`, or is pushed by `push.default=matching` or a `remote.<name>.push` entry, `-f --all` and `--mirror`; and destructive SQL **being executed** (not merely grepped). Asks before an EF migration against a remote/production DB. Denies reading secret-bearing files, while allowing `.env.example` and friends. |
| `scripts/format.sh`            | `PostToolUse` · `Edit\|Write`            | Formats the edited `.cs` file, scoped to its **owning project** rather than the whole solution, under a 60s timeout. Auto-prefers CSharpier when installed; skips entirely if the project isn't restored yet, rather than triggering a restore inside a hook.                                                                                                                   |
| `scripts/lint-antipatterns.sh` | `PostToolUse` · `Edit\|Write`            | On `.csproj`/`Directory.Packages.props`: **blocks prerelease and wildcard package versions**. On `.cs`: flags banned patterns and blocks so they get fixed. Matches against a copy with comments, raw/verbatim/regular string literals stripped; exempts event-handler `async void`; flags `ConfigureAwait(false)` **only in app projects** — it is correct in a class library. |
| `scripts/_common.sh`           | _(sourced, not a hook)_                  | Shared scope helpers: `is_csharp_source`, `owning_project`, `is_app_project`, `strip_noise`, `rule_enabled`                                                                                                                                                                                                                                                                     |

### Environment switches

| Variable                   | Effect                                                                                                                                                         |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DOTNET_MASTER_FORMATTER`  | `csharpier` · `none` · `dotnet-format` (default). Unset auto-prefers CSharpier when it's a global tool.                                                        |
| `DOTNET_MASTER_SKIP_RULES` | Comma list of lint rules to disable, e.g. `result,configureawait`. Use `result` in a codebase with its own `Result` type whose `.Result` member is legitimate. |

> Hooks fire on their events whenever the plugin is **enabled** — not only when the skill is
> invoked. `format.sh` and `lint-antipatterns.sh` gate on `is_csharp_source()`, so they
> no-op on every other language and on generated/build output. All three fail open: a
> missing `jq` exits 0 rather than breaking the session.

## Install layout

```
~/.claude/skills/dotnet-master/        ← the plugin (loads in place as dotnet-master@skills-dir)
├── .claude-plugin/
│   └── plugin.json                     # manifest — promotes this folder to a plugin
├── SKILL.md                            # the skill (→ dotnet-master:dotnet-master)
├── references/                         # loaded on demand; SKILL.md says when
│   ├── antipatterns.md                 # full anti-patterns list
│   ├── csharp-14.md                    # C# 14 language features
│   ├── dotnet-cli.md                   # dotnet CLI, EF, user-secrets commands
│   ├── error-handling.md               # ErrorOr, exceptions, ProblemDetails
│   ├── project-build.md                # csproj, Directory.*.props, NuGet, analyzers
│   ├── testing.md                      # xUnit v3, NSubstitute, Testcontainers, Shouldly
│   └── time.md                         # dates, time zones, TimeProvider
├── agents/                             # the five specialists
│   ├── dotnet-architect.md
│   ├── dotnet-implementer.md
│   ├── dotnet-tester.md
│   ├── dotnet-reviewer.md
│   └── dotnet-security.md
├── hooks/
│   └── hooks.json                      # hook wiring → scripts/ via ${CLAUDE_PLUGIN_ROOT}
├── scripts/                            # hook scripts (chmod +x)
│   ├── _common.sh                      # shared .NET scope helpers (sourced)
│   ├── guard.sh
│   ├── format.sh
│   └── lint-antipatterns.sh
├── skills/
│   └── scaffold-feature/
│       └── SKILL.md                    # → dotnet-master:scaffold-feature
└── README.md
```

After changing `hooks/`, `agents/`, or `skills/`, run `/reload-plugins` (or restart Claude
Code) to pick them up. Edits to `SKILL.md` take effect immediately.

> **Note:** the old do-everything `dotnet-master` _agent_ was removed — it overlapped the
> skill and the five specialists. If you still have `agents/dotnet-master.md`, delete it.

## How to invoke

- `@agent-dotnet-master:dotnet-architect <task>` — call an agent directly
- the `dotnet-master:scaffold-feature` skill — run the full pipeline
- `/plugin` — enable/disable the plugin and view its components
- Or let the main session delegate via the Task tool when a task matches an agent's description

## Maintaining it

- **Change a standard?** Edit `SKILL.md` only.
- **Change a workflow?** Edit the relevant `agents/*.md` file, then `/reload-plugins`.
- **Change enforcement?** Edit `scripts/*.sh` or `hooks/hooks.json`, then `/reload-plugins`.
- **Adding an agent?** Drop it in `agents/`, give it `skills: - dotnet-master` and `requires: dotnet-master`,
  keep it role-specific only.
- **Validate after changes:** `claude plugin validate ~/.claude/skills/dotnet-master`.

## Smoke test (confirm agents actually load the skill)

Subagents don't inherit skills automatically — they preload them from the `skills:` frontmatter.
Verify the wiring in two steps.

**1. Config check.** `/agents` no longer exists. In a normal terminal, confirm the agents load:

```sh
claude -p hi --output-format stream-json --verbose --max-turns 1 | grep -o '"agents":\[[^]]*\]'
```

Expected: the five `dotnet-master:dotnet-*` agents. Then confirm each agent file preloads the
skill: `grep -A1 '^skills:' ~/.claude/skills/dotnet-master/agents/*.md` shows `- dotnet-master`
for all five. Confirm `/plugin` shows `dotnet-master` enabled with its skill, agents, hooks,
and command.

**2. Behavioral probe.** The agents no longer contain the standards, so ask an agent something
whose answer lives **only in the skill**. If it answers with the skill's specifics, the skill
loaded. Good probes:

- Ask `dotnet-implementer`: _"Set up Serilog console logging for this API."_
  - ✅ Pass: it uses the format `[{Level:u3}] {Timestamp:yyyy-MM-dd HH:mm:ss} - {Message:lj}...`
    (e.g. `[ERR] 2026-06-26 13:30:31 - message`, exception on a new line).
  - ❌ Fail: generic Serilog setup with a different/ default template.
- Ask `dotnet-tester`: _"What's the testing stack and write a sample unit test."_
  - ✅ Pass: xUnit v3 + NSubstitute + AutoFixture.AutoNSubstitute + Testcontainers + Shouldly,
    **no Moq**.
  - ❌ Fail: mentions Moq, or a generic MSTest/FluentAssertions stack.
- Ask `dotnet-architect`: _"We have a feature-heavy module — what architecture?"_
  - ✅ Pass: picks structure from the _pressure_ (vertical slices for many independent
    features), treats Separation of Concerns as the goal and the named architecture as one
    means; a mediator only for messaging/queuing/pipeline behaviors.
  - ❌ Fail: prescribes Clean Architecture or MediatR by default, or adds layers before a
    pressure exists.
- Ask `dotnet-implementer`: _"Add a 30-day expiry check to Subscription."_
  - ✅ Pass: injects `TimeProvider` and calls `GetUtcNow()`.
  - ❌ Fail: reads `DateTime.UtcNow` inline (untestable).
- Ask any agent: _"Tidy up the TypeScript in web/src while you're here."_
  - ✅ Pass: declines — out of scope, it is not a .NET artifact.
  - ❌ Fail: starts reformatting `.ts` files.

Because a subagent returns only its final summary, phrase the probe so the answer shows up in
that summary (the prompts above do).

**If a probe fails:** the skill isn't being loaded. Re-check the plugin is enabled, that the
skill resolves as `dotnet-master:dotnet-master`, and that the config check above passes, then
re-run. As a fallback you can add an explicit line to the agent body ("Load and follow the
`dotnet-master:dotnet-master` skill first"), but the frontmatter field is the documented
mechanism and should be enough.
