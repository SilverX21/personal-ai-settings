# .NET Master for Claude Code

`SKILL.md` and `references/` contain the .NET standards. This directory also includes
five optional specialist agents, a `scaffold-feature` workflow and plugin hook definitions.
Which components are available depends on how Claude Code loads the directory.

## Scope — .NET only

These standards apply to .NET projects. A .NET repo legitimately contains TypeScript,
SQL, YAML, Dockerfiles and Terraform; those are read when they explain how the .NET
project builds or deploys, and are **never** analyzed, formatted, or linted under these
standards.

| Layer                                | Boundary                                                                                                                                                                           |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SKILL.md`                           | Declares in-scope artifacts and the modification boundary                                                                                                                          |
| `format.sh` · `lint-antipatterns.sh` | C# source only, via `is_csharp_source()` — also excludes `bin/`, `obj/`, `node_modules/`, and generated `*.g.cs` / `*.Designer.cs`                                                 |
| `guard.sh`                           | **File-type-wide inside a .NET repo; exits 0 outside one.** A .NET repo is any folder (or parent) with `*.sln`/`*.slnx`, `*.csproj`/`*.fsproj`/`*.vbproj`, `Directory.Build.props` or `global.json`. It is a safety guard, not a .NET analyzer — a leaked `.pem` is a leaked `.pem` in any language. It only blocks; it never reads, analyzes, or modifies. |
| Agents                               | Scan with `-prune` on directory names and `--include` on .NET globs                                                                                                                |

Exclusions match **directory segments**, never substrings — `grep -v "bin\|obj\|Tests"`
silently drops `WebinarService.cs` and `ProtestsController.cs`.

## Repository links and plugin names

- **Repository links.** The repository installer links `~/.claude/skills/dotnet-master`
  to this directory. The skill declares `dotnet-master`. The five role cards request that
  bare name in their frontmatter. The installer treats each agent as a separate item.
- **Plugin discovery.** A session may list namespaced entries such as
  `dotnet-master:scaffold-feature` or `dotnet-master:dotnet-master`. Use the names
  actually listed in that session. A bare skill and a namespaced workflow can coexist.

The manifest describes the bundle. Check the active session separately for agent
availability, hook registration and the source of the skill that ran.

## Design principle — one source of truth

All coding standards (stack, versions, C# style, naming, async, EF Core, error handling,
logging, security defaults, anti-patterns) live in **one place**: the `dotnet-master` skill.

Each specialist requests the same standards through its frontmatter.

```yaml
skills:
  - dotnet-master
```

Keep role-specific steps in the agent files. Put shared decisions in the skill or
its references so a change applies to all five roles.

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

When the workflow and all five agents are available, invoke the listed `scaffold-feature` entry with a feature description.

## Hooks — deterministic enforcement

When the plugin hooks are active, `hooks/hooks.json` runs the following scripts
from `scripts/` via `${CLAUDE_PLUGIN_ROOT}`.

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

> Active hooks respond to their configured events independently of skill invocation.
> `format.sh` and `lint-antipatterns.sh` gate on `is_csharp_source()`, so they
> no-op on every other language and on generated/build output. All three fail open: a
> missing `jq` exits 0 rather than breaking the session.

## Install layout

```
~/.claude/skills/dotnet-master/        ← repository link
├── .claude-plugin/
│   └── plugin.json                     # plugin manifest
├── SKILL.md                            # standards skill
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
│       └── SKILL.md                    # optional workflow
└── README.md
```

## Maintenance

Edit shared defaults in `SKILL.md` and detailed examples in `references/`. Keep the
reference index in sync. Run the focused checks from the repository root.

```sh
python3 -B -m unittest discover -s tests -p test_dotnet_standards.py -v
```

## Fresh-session verification

1. Start a fresh Claude Code session outside this repository. Record the advertised
   skill names and available agents. For a plugin installation, inspect the enabled
   components separately. Only try the pipeline if all five specialists are available.
2. Ask for the loaded skill path and the reference used. Compare the resolved path
   with the intended source. If the runtime exposes no path, record selection as
   unverified. A matching answer alone cannot identify a copy.
3. Try these read-only probes with registered agents. Ask them to describe their
   approach without modifying files.

- Ask `dotnet-implementer` how it would handle a .NET 8 project using C# 12.
  Expect it to preserve the target and avoid C# 14 features.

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

If a probe fails, check the selected copy, the agent’s skill declaration and
project-specific instructions before changing any registration.
