# tools

Repository management tooling ([ADR 0008](../docs/adr/0008-management-tooling.md)).
Python standard library only; no packages to install.

Three **read-only** commands exist (`status` and `doctor` from Phase 1, `validate` from Phase 2). Nothing installs, adopts, repairs or
removes components yet; that needs ownership tooling planned in
[`../docs/roadmap.md`](../docs/roadmap.md).

```sh
python3 tools/manage.py status   # repo components vs what is installed
python3 tools/manage.py doctor   # prerequisites and platform capabilities
python3 tools/manage.py validate # each skill's own validators (see below)
```

On Windows, use the launcher you have (`py tools\manage.py status` or `python ...`).

## Supported Python

**3.11 or newer.** 3.11 is the oldest branch still receiving security fixes; 3.10 reached
end of life on 2026-10-01. Source: <https://devguide.python.org/versions/>, checked
2026-11-28; the 3.11 end-of-life date (2027-10) is scheduled and may move. Re-check the
floor when 3.11 reaches end of life. CI tests the floor (3.11) and the newest stable
release (3.15).

## Options

`status` and `doctor` accept the same options (`validate` takes its own, below). Explicit options win over environment variables.

| Option | Default |
|---|---|
| `--repo DIR` | this checkout |
| `--claude-dir DIR` | `$CLAUDE_CONFIG_DIR`, else `~/.claude` |
| `--agents-dir DIR` | `~/.agents` (the `skills` CLI's global directory) |
| `--state-dir DIR` | `$PERSONAL_AI_SETTINGS_STATE_DIR` (absolute values only), else the platform state directory |

Platform state directories, all outside provider-owned directories:

| Platform | Default state directory |
|---|---|
| macOS | `~/Library/Application Support/personal-ai-settings` |
| Linux | `$XDG_STATE_HOME/personal-ai-settings` (absolute values only), else `~/.local/state/personal-ai-settings` |
| Windows | `%LOCALAPPDATA%\personal-ai-settings` |

Read-only commands never create the state directory. A state directory inside the
Claude or native skills directory is reported as an error.

## status

Compares every first-party skill (`skills/<name>/SKILL.md`) and agent (`agents/*.md`)
with its install location, and reports:

- missing installs, real directories and files (identical, line-endings-only or
  divergent copies), symlinks to this repo, symlinks pointing elsewhere, dangling
  symlinks, reparse points (junctions), unreadable paths;
- name collisions: with the native skills lock, with the native skills directory, and
  names differing only by case;
- other installed skills and agents: externally managed (linked into the native skills
  directory and listed in its lock), listed in the native lock, or of unknown ownership;
- third-party drift: desired state (`third-party/manifest.json`) vs observed state (the
  native skills lock, plugin registry, marketplace registry, and the `enabledPlugins`
  key of live settings);
- model drift: repo reference default vs live default, and installed agent copies whose
  `model:` line differs from the repo or is missing;
- registry availability and parse errors;
- a relative `CLAUDE_CONFIG_DIR`, which is ignored (`~/.claude` is used instead) while
  `install.sh` rejects it; `doctor` reports it too. A relative
  `PERSONAL_AI_SETTINGS_STATE_DIR` is also ignored, but not reported: only the installer
  and the tooling share `CLAUDE_CONFIG_DIR`.

**Skill revisions.** `pinnedFolderHash` in the manifest is copied verbatim from the
lock's `skillFolderHash` (`third-party/refresh-manifest.py`). In skills CLI 1.9.0 that
value is either the upstream git tree SHA-1 of the skill folder (40 hex) or the CLI's own
SHA-256 over file paths and LF-normalized contents (64 hex). Status compares values only
when both have the same recognized format and the lock is version 3. A match means "same
recorded upstream revision", not that the installed files are intact; a mismatch is drift
at lock level; mixed, unrecognized or missing values are reported as unverified.

**Plugin state.** Each plugin is explicitly enabled (`true`), explicitly disabled
(`false`), unspecified (no entry), or unknown (settings unreadable or `enabledPlugins`
not an object). Values other than `true`/`false` are reported, never coerced; the plugin
still counts as listed, only its enabled state is unknown. A missing
entry is not treated as disabled: Claude Code's default for it was not verified, and only
user-scope settings (`settings.json` in the Claude directory) are read, not project,
local or managed settings.

Ownership is **never inferred**. Matching content, matching names or a symlink into
this repo do not make a component repository-managed; without ownership records every
first-party install is "ownership unknown". A divergent copy is not necessarily an
unauthorized change. Native registry entries are evidence, not proof that files are
intact.

From live settings only `model` and `enabledPlugins` are read; other keys are never
printed. The home directory is shown as `~`.

| Exit code | Meaning |
|---|---|
| 0 | Nothing needs attention |
| 1 | At least one item needs attention (marked `!`) |
| 2 | Usage error, or `--repo` is not a repository root |

## doctor

Groups checks into Required, Component-specific, Optional integrations, Locations and
Capabilities. Tools are only located on `PATH`, never executed, except `git` (version
and read-only `ls-files`). Symlink support is never probed by creating a link: on
Windows it is inferred from Developer Mode and elevation (read-only) and reported as
likely, unlikely or unknown.

A missing optional or component-specific tool is reported without failing the command.

| Exit code | Meaning |
|---|---|
| 0 | All required prerequisites present |
| 1 | A required prerequisite is missing (Python 3.11+, git, a valid repo root, a state directory outside provider directories) |
| 2 | Usage error |

## validate

```sh
python3 tools/manage.py validate                       # every skill
python3 tools/manage.py validate aws-master            # one skill
python3 tools/manage.py validate --strict              # stale references fail
python3 tools/manage.py validate --standalone          # also check each skill as a lone copy
python3 tools/manage.py validate --require-validators  # skipped or unavailable checks fail (exit 1)
python3 tools/manage.py validate --as-of 2026-12-09 --timeout 30
```

Runs, per skill under `skills/`, the scripts at two fixed paths and aggregates the
results. It holds no domain rules; each skill owns its checks
([ADR 0002](../docs/adr/0002-component-independence-and-domain-ownership.md)).

| Path inside the skill | Contract |
|---|---|
| `scripts/validate_skill.py` | exit 0 valid, 1 invalid, anything else is an error |
| `hooks/reference-freshness.py` | [ADR 0005](../docs/adr/0005-reference-freshness.md): accepts `--strict` and `--as-of` |

Scripts run with the current Python, an explicit argument list (no shell), the skill as
working directory, no bytecode writing and a per-script timeout (default 60 s). A script
that is a symlink leaving its skill is not executed, and a skill directory that is itself a
symlink resolving outside `skills/` is neither run nor scanned (`--standalone` fails it). Only `skills/` of the given
repository is read; installed components and third-party files are never run. The
timeout stops the script's own process; a grandchild it spawned may outlive it.

| Status | Meaning |
|---|---|
| `PASS` | ran and succeeded |
| `WARN` | stale references (default mode), or a known standalone exception |
| `FAIL` | exit other than 0, a timeout, a script that would not start, or a standalone finding |
| `SKIP` | not run because a prerequisite check did not pass or does not exist |
| `UNAVAILABLE` | the skill has no such script. Never reported as a pass; the summary says the run is incomplete |

By default an incomplete run still exits 0, so a script cannot tell it from a full pass.
`--require-validators` makes any `SKIP` or `UNAVAILABLE` check exit 1, for CI that must
not pass when checks did not run. Stale-reference warnings do not count as incomplete.

Stale references are told apart from a pass by running the freshness script twice
(default, then `--strict`), using only the contract's exit codes.

`--standalone` adds, for each skill: `SKILL.md` with a matching name and a description,
links that stay inside the skill and resolve, no escaping or dangling symlinks, no
machine-specific paths (`/Users/<name>/`, `/home/<name>/`, `C:\Users\`; each distinct path is its own finding), no dependency on
repository-root agents that the skill does not bundle (matched as whole names, quoted or not), no undeclared
Python package, and the skill's own validator re-run on a copy in a temporary directory. Links inside fenced code
blocks are ignored.

A Python import is declared when its top-level module name is in the standard library, is a module or directory
bundled in the skill, or appears in backticks in a `## Requirements` section of `SKILL.md`. List the import name,
not the distribution name (`yaml`, not `PyYAML`). Relative imports are skipped. Shell scripts are not checked:
the commands they call cannot be found reliably. A `.py` file that does not parse is skipped; the skill's own
validator or tests report it.
Three recorded architectural exceptions (`tools/aisettings/known_exceptions.json`; each
entry has `skill`, `kind`, `subject` and `reason`, and an unknown kind or missing field
stops the tool at start) are reported as `WARN known exception`:
`plan-master` (root `plan-*` agents), `travel-partner` (an intentional machine-specific
path, two spellings of the same directory) and `dotnet-master` (a README link to `claude/model-policy.md`). A different
problem in those skills still fails.

| Exit code | Meaning |
|---|---|
| 0 | No check failed. By default, warnings, skipped and unavailable checks do not fail the command |
| 1 | At least one check failed, or (with `--require-validators`) any check was skipped or unavailable |
| 2 | Usage error (unknown skill, bad option, no skills found) |

Not implemented: `--changed` (deferred, see the roadmap) and model-policy checks (Phase 9).

## Safety properties

- Only `lstat`, `readlink`, `scandir`, `realpath` and reads. No writes, caches, locks or
  temporary files; Python bytecode caching is disabled for these commands. (Running the
  test suite does create `__pycache__/` folders; they are gitignored.)
- Symlinks and reparse points are recorded, never traversed; directory walks are capped
  at 20,000 entries and report "comparison incomplete" beyond that. On POSIX each
  directory is opened with `O_NOFOLLOW` before it is scanned, so one swapped for a link
  after `lstat` is reported as unreadable instead of entered. Windows has no such flag
  and scans by path.
- Only targeted locations are listed (one level of the install and native directories);
  there is no broad scan of the home directory.
- Malformed, oversized (>16 MiB), too deeply nested or wrongly shaped JSON is reported,
  never repaired. Parse errors give a position, never file content.
- Files are opened only if they are regular files: on POSIX with `O_NONBLOCK` (a FIFO
  cannot block the command) and `O_NOFOLLOW` where `lstat` already saw a file, then
  checked with `fstat`. Registries and live settings may be symlinks, but only to a
  regular file. Windows has neither flag; its named pipes are not filesystem entries.
- Files over 64 MiB are not hashed; agent front matter is read from the first 1 MiB.
- A comparison is "identical" only when every entry was read. Special files, reparse
  points, entries that vanish mid-walk, unreadable or oversized files make it
  "incomplete", even when both sides look the same.

## Legacy installer

`install.sh` (POSIX only) stays until Phase 3 replaces it. Preview is the default;
`--apply` creates only missing links and never replaces, moves or removes anything.

Filesystem trust assumptions:

| Path | Trusted? | Behavior |
|---|---|---|
| Configuration root (`$CLAUDE_CONFIG_DIR`, else `~/.claude`) and its ancestors | Yes, as given | Symlinks and platform aliases (`/var` → `/private/var` on macOS) are followed. A dangling link or a non-directory at the root stops all linking. A missing root is created on `--apply`. |
| `skills/`, `agents/` below the root | No | Must be real directories. A symlink (unexpected redirection), dangling link or file is a conflict, and that section is skipped ([ADR 0011](../docs/adr/0011-symlinked-install-directories-are-conflicts.md)). A missing one is created with plain `mkdir`. |
| Each link destination | No | Created with `symlinkat(2)` relative to the parent opened `O_DIRECTORY \| O_NOFOLLOW`, through `python3 -I -S`. Anything that appears at the name, or a parent swapped for a link, is reported and left alone. |

What this does not protect against: a writer that controls the root or its ancestors,
or one that swaps them during the run; those are trusted. Without a `python3` that has
`symlinkat` and `O_NOFOLLOW`, `--apply` stops before any change (exit 2), because no
portable `ln` flag avoids linking *inside* a directory that appears at the destination
(BSD `ln` has no `-T`). Preview needs only Bash. See
[ADR 0010](../docs/adr/0010-python-for-legacy-installer-apply.md) for the decision.

Git side effect of `--apply`: `core.hooksPath=.githooks` is written to this repo's own
`.git/config` (`--local`), only when no value is set at any scope. A different local
value, or any global or system value, is reported as a conflict and kept, because a
local value would override it. `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`,
`GIT_CONFIG` and `GIT_INDEX_FILE` are unset for these calls, so an inherited value cannot
redirect the write. Missing git, an unreadable config or a failed write is reported as an
error after the links, never silently skipped. A checkout whose `.git` is a file
(worktree, submodule) is skipped.

## Tests

```sh
python3 -m unittest discover -s tests -t . -v
```

Every test runs against temporary fixtures with spaces and non-ASCII characters in their
paths; none touches the real home directory. Platform-specific tests skip with a reason
when the capability is genuinely unavailable (for example, real junctions only exist on
Windows; the legacy `install.sh` tests are POSIX-only). CI runs the suite on Linux and
Windows × Python 3.11 and 3.15 (`.github/workflows/tests.yml`). macOS is tested by
running the suite locally before each commit: hosted macOS runners kept queuing or
getting cancelled before starting ([ADR 0012](../docs/adr/0012-platform-support-without-hosted-macos-ci.md)). On Windows,
the `install.sh` tests (POSIX-only), the POSIX-permission tests, the named-pipe tests (no
FIFOs in the Windows filesystem) and the `O_NOFOLLOW` tree-walk test skip by design; CI
run 46176609042 (2026-11-28) confirmed these skips before the tree-walk test was added.
Installer race tests are deterministic: shims on `PATH` change the filesystem right before
`python3` creates a link. The same shims also wrap `ln`, so a regression back to
`ln -s` would be caught by the same tests.
