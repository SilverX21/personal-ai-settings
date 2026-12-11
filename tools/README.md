# tools

Repository management tooling ([ADR 0008](../docs/adr/0008-management-tooling.md)).
Python standard library only; no packages to install.

Three **read-only** commands (`status` and `doctor` from Phase 1, `validate` from Phase 2)
and two lifecycle commands from Phase 3A (`install` and `recover`). The lifecycle commands
preview by default and change nothing without `--apply`
([ADR 0013](../docs/adr/0013-ownership-receipts-and-recoverable-install.md)). Nothing
updates, uninstalls, adopts or repairs components yet; those are 3B and 3C in
[`../docs/roadmap.md`](../docs/roadmap.md).

```sh
python3 tools/manage.py status   # repo components vs what is installed
python3 tools/manage.py doctor   # prerequisites and platform capabilities
python3 tools/manage.py validate # each skill's own validators (see below)
python3 tools/manage.py install skill aws-master --mode copy   # preview; add --apply to install
python3 tools/manage.py recover                                # preview; add --apply to recover
python3 tools/manage.py rebind --state-dir DIR                 # preview; add --apply to move the binding
```

On Windows, use the launcher you have (`py tools\manage.py status` or `python ...`).

## Supported Python

**3.11 or newer.** 3.11 is the oldest branch still receiving security fixes; 3.10 reached
end of life on 2026-10-01. Source: <https://devguide.python.org/versions/>, checked
2026-11-28; the 3.11 end-of-life date (2027-10) is scheduled and may move. Re-check the
floor when 3.11 reaches end of life. CI tests the floor (3.11) and the newest stable
release (3.15).

## Options

`status`, `doctor`, `install`, `recover` and `rebind` accept the same options (`validate` takes its own, below). Explicit options win over environment variables.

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

Read-only commands and previews never create the state directory. A state directory inside the
Claude or native skills directory is reported as an error, and `install --apply` refuses it.

The **coordination directory** holds one writer lock and one state binding per provider
profile. It is fixed per user account and does not follow `$HOME`, `--state-dir`,
`--repo`, `XDG_STATE_HOME` or `LOCALAPPDATA`. Two invocations that disagree about those
must still meet at the same lock. On macOS and Linux, `~` below means the account's home
in the password database, not `$HOME`. If the account has no usable entry there, the
coordination directory is unknown and never replaced by `$HOME`: `status` and `doctor`
still report (and say so), and every `--apply` is blocked with exit 1.

| Platform | Coordination directory |
|---|---|
| macOS | `~/Library/Application Support/personal-ai-settings/coordination` |
| Linux | `~/.local/state/personal-ai-settings/coordination` |
| Windows | `%USERPROFILE%\AppData\Local\personal-ai-settings\coordination` |

`$PERSONAL_AI_SETTINGS_COORD_DIR` (absolute values only) overrides it, for isolated tests.
It is a documented **test-only seam**: do not set it for real use.

Every writer also takes a second non-blocking kernel lock on the configuration root
directory itself. The root is opened read-only and nothing is written into it. Writers
with a different `$HOME` or override therefore still cannot run at the same time.

What a different override can still do: after a crash, a writer using a different
coordination directory does not see the other's pending record or binding. It cannot
overwrite or lose anything:
- install publishes only into a vacant slot;
- a published but uncommitted object is an occupied, unmanaged slot;
- recovery acts only on objects whose identity and content match its own journal.

It can, though, leave the two namespaces disagreeing about what is managed.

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
this repo do not make a component repository-managed. Only a committed lifecycle receipt
does (see [install](#install)); without one, a first-party install is "ownership
unknown". A divergent copy is not necessarily an unauthorized change. Native registry
entries are evidence, not proof that files are intact.

With receipts, `status` reports each managed component as:

| Report | Meaning |
|---|---|
| `managed copy (copy intact)` | The installed object is the one installed, with the same strict fingerprint |
| `managed copy, drift` | The copy was edited, or entries were added or removed (line endings and the executable bit count) |
| `managed symlink (link intact); source drift` | The link is untouched; the content of the checkout it points to changed since install (whatever `--repo` names now). Expected for symlinks |
| `managed …, conflict` | The object was replaced or the link pointed elsewhere, or `skills/`/`agents/` is not a plain directory |
| `managed …, missing` | The receipt exists, the object does not |
| `managed …, not verified` | The object could not be read completely |

The **Lifecycle state** section reports a pending transaction (with its operation ID),
corrupt or unsupported state, a `--state-dir` that differs from the profile's binding
(receipts are then read from the bound directory), a state document that changed while
it was read, and receipts whose component is no longer in the repo. `status` reads an
atomic snapshot and never takes the writer lock.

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
The coordination directory is listed too; when it is unknown or overlaps a provider
directory it is a warning (lifecycle writes are blocked), not a failure.

| Exit code | Meaning |
|---|---|
| 0 | All required prerequisites present |
| 1 | A required prerequisite is missing (Python 3.11+, git, a valid repo root, a state directory that does not overlap provider directories) |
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

## install

```sh
python3 tools/manage.py install skill aws-master --mode copy             # preview
python3 tools/manage.py install skill aws-master --mode copy --apply     # install
python3 tools/manage.py install agent plan-code.md --mode symlink --apply
```

Installs **one** repository component (`skills/<name>/` or `agents/<name>.md`) to
`<claude>/skills/<name>` or `<claude>/agents/<name>.md`. `--mode` is required: `copy` is
independent of this checkout; `symlink` follows it. There is no fallback between modes:
when symlinks cannot be created, the install fails ([ADR 0003](../docs/adr/0003-installation-modes-and-unmanaged-components.md)).

It installs only into a **vacant** slot. Each of these blocks the install, and nothing
is changed:

- anything already at the destination without a receipt, even an identical copy, a link
  into this repo, an empty directory or a dangling link;
- a receipt whose object is missing, replaced, pointed elsewhere or drifted, or that records
  the other mode (mode conversion is not supported);
- a name the native manager owns (listed in the skills lock, or present in the native
  skills directory), compared case-insensitively. A missing lock is fine, but an
  unreadable or malformed one blocks, because native ownership cannot be ruled out. So
  does a `~/.agents` that is a file or a link to one, which would otherwise look absent;
- an entry that differs from the name only by case or Unicode form, in the install
  directory or the repo;
- a `skills/` or `agents/` that is a link or not a directory ([ADR 0011](../docs/adr/0011-symlinked-install-directories-are-conflicts.md));
- a source with links, junctions, hard-linked files, special files or unreadable
  entries;
- corrupt, unsupported or differently bound state, or a pending transaction;
- a platform without the required capabilities (see below).

A retry of a successful install is a no-op ("nothing to do") while the receipt, mode and
installed object still match. The request must match too: for a symlink the link text, for a
copy the source fingerprint. Installing from another checkout, or after the source changed,
is blocked rather than reported as "nothing to do", because replacing a managed object is an
update (Phase 3B). A copy includes every file in the source, including
Finder's `.DS_Store`, and sets modes to 0644, or 0755 for directories and owner-executable
files. Editing an installed copy is reported as drift.

| Exit code | Meaning |
|---|---|
| 0 | Installed, already installed (no-op), or preview ready |
| 1 | Blocked or refused (reasons listed); nothing was changed, or a pending transaction was kept for `recover` |
| 2 | Usage error (unknown component, missing `--mode`, not a repo root) |

### State and trust boundaries

| Location | Trusted? | Behavior |
|---|---|---|
| Configuration root and its ancestors | Yes, as given | Links followed. Must already exist; install never creates it. |
| `skills/`, `agents/` below the root | No | Must be plain directories. Created (0755) when missing and left in place afterwards. Opened `O_NOFOLLOW` and pinned by descriptor. Rechecked before publication and verified after it. |
| Destination name | No | Published with a rename that refuses any existing name, relative to the pinned directory. |
| State directory | Owner-selected | `<state>/profiles/<profile>/state.json` plus `staging/`. Must neither lie inside nor contain a provider directory, and must be on the same filesystem as the configuration root (checked by the preview too). |
| Coordination directory | Fixed per user account (test override only) | `<profile>.lock` (never deleted) and `<profile>.json` (binding). |
| Configuration root (as a lock) | Yes, as given | Opened read-only and locked with `flock` by every writer; never written. |

The **profile** is the configuration root's filesystem identity (device and inode). A
symlinked, case-variant or otherwise aliased spelling of the same root uses the same
lock and binding. The first apply that is about to write binds the profile to the
state directory and native directory in use, after every check has passed. A blocked or
refused apply binds nothing. A later apply with a different `--state-dir` or
`--agents-dir` is refused and points to `rebind` (below). A second checkout uses the
same lock, binding and pending transaction.

The binding is validated on every read with the same rule that is applied before it is
written (`config.overlap_problem`), so a layout accepted once is never refused later. Its
state and native directories must be normalized absolute paths, recorded resolved (so
aliases of one directory agree). The state directory must not overlap the configuration
root or the native directory, in either direction, and the native directory must not
overlap the configuration root. A binding that fails this "cannot be trusted": `status` reports
it, and every install, recover and rebind is refused, so a hand-edited binding can never
point the tool at a provider directory. Fix or remove the file by hand.

The **state document** is versioned and validated field by field. Unknown fields or
versions, a destination that differs from the one derived from the component key, a
malformed identity, or a receipt whose recorded profile (key and canonical configuration
root) is not this profile block every write. A receipt copied from another profile's state
can never authorize anything. A missing document means no receipts: every
installed object is then unmanaged.

**Apply sequence** (under the lock):

1. Re-run every check, including that the state directory is on the destination
   filesystem. Bind the profile only once they pass.
2. Record `staging`. Copy or link into staging, then verify the staged object and
   re-verify the source.
3. Record `intent` with the expected identities.
4. Recheck the destination, native ownership and the install directory.
5. Publish.
6. Verify, then commit the receipt atomically.
7. Remove staging and clear the record.

Files, directories and the state document are flushed in that order.

**Capabilities.** Before the first write, apply probes the exclusive rename in the
staging area against an empty directory and a dangling link, and probes symlink creation
in symlink mode. If a probe fails, apply stops before the destination is touched.

| Platform | Exclusive rename | Writes |
|---|---|---|
| macOS | `renameatx_np(RENAME_EXCL)` through `ctypes` | Enabled; verified locally |
| Linux | `renameat2(RENAME_NOREPLACE)` through `ctypes` (glibc 2.28+) | Enabled; validated by CI (run 48763656176, 2026-12-11, Python 3.11 and 3.15) |
| Others | — | Disabled until the acceptance suite has passed there (`fsops.VALIDATED_WRITE_PLATFORMS`). The test-only `PERSONAL_AI_SETTINGS_VALIDATE_WRITES=1` lets the suite run to collect that evidence; never set it for real use |
| Windows | not implemented | **Not implemented in 3A.** Apply refuses with a clear reason. The guard (`fsops.windows_dir_guard`), the lock, reparse rejection and exclusive `os.rename` exist and are tested, but the staging, state and publish path is POSIX-only. Preview, `status` and the `recover` preview work |

Only local filesystems are supported. The acceptance target is process interruption;
durability after a system crash is not claimed.

## recover

```sh
python3 tools/manage.py recover          # preview: what is pending and what recovery would do
python3 tools/manage.py recover --apply
```

| Phase recorded | Observed | Recovery |
|---|---|---|
| `staging` | anything | Discard staging. Nothing was published. |
| `intent` | staged object intact | Discard staging. Never published. |
| `intent` | destination holds exactly the recorded object | Move it back to staging (exclusive rename), then discard. The slot is vacant again and no receipt is written. |
| `intent` | the object is gone from both places | Clear the record. |
| `rolling-back` | the object back in staging and still the recorded one, or still only at the destination | Resume the rollback. Identity and content are rechecked right before the move: an object edited since it was observed stays at the destination and recovery stops. An edit in the remaining instant before the rename ends up in staging, preserved, and recovery stops. |
| `removing` | an interrupted delete of the verified staged object | Finish the delete. |
| `committed` | receipt present | Keep object and receipt; remove transaction leftovers only. |
| any | foreign or edited object, replaced `skills/`, unreadable entries | **Blocked**: everything is preserved, the pending record is kept, and the operation ID and locations are printed. |

A `skills/` or `agents/` directory that the install created stays after a rollback,
empty; removing it is left to the owner, since another tool may have started using it.

Repeating `recover` after another interruption converges. Exit 0 means nothing was
pending, or recovery finished or rolled back; exit 1 means blocked.

## rebind

```sh
python3 tools/manage.py rebind --state-dir NEW_DIR           # preview
python3 tools/manage.py rebind --state-dir NEW_DIR --apply
```

Moves the profile's binding to the given `--state-dir` and `--agents-dir`, under the
writer lock. A changed state directory is refused while the currently bound state holds
receipts or a pending transaction, or cannot be read. Rebinding would hide them, and
moving receipts is not supported. Run `recover` first, with the old `--state-dir`. A
change of the native directory alone is always allowed: the receipts stay where they are.
The old state directory is left as it is. Preview notes when the new directory already
holds state for this profile.

| Exit code | Meaning |
|---|---|
| 0 | Rebound, nothing bound yet, already bound to these directories, or preview ready |
| 1 | Blocked (reasons listed); the binding is unchanged |
| 2 | Usage error |

### Recovery walkthrough (fixture-safe)

Run in a throwaway directory. Nothing touches your real `~/.claude`:

```sh
T=$(mktemp -d); mkdir -p "$T/claude"
export PERSONAL_AI_SETTINGS_COORD_DIR="$T/coord"
O=(--claude-dir "$T/claude" --agents-dir "$T/agents" --state-dir "$T/state")
python3 tools/manage.py install skill aws-master --mode copy "${O[@]}"           # preview
python3 tools/manage.py install skill aws-master --mode copy --apply "${O[@]}"   # install
python3 tools/manage.py status "${O[@]}"                # "managed copy (copy intact)"
echo edit >> "$T/claude/skills/aws-master/SKILL.md"
python3 tools/manage.py status "${O[@]}"                # "managed copy, drift"
```

To see recovery, interrupt an apply with Ctrl-C or `kill -9`. Then `status` shows
`pending transaction <id>`, and any install is blocked until you run
`recover` (preview) and `recover --apply`. The tests interrupt at each step with a
test-only barrier (`PERSONAL_AI_SETTINGS_TEST_BARRIER`, inert unless its directory and
an `arm-<point>` file exist).

## Safety properties

These describe `status`, `doctor`, `validate` and the `install`/`recover`/`rebind` previews. For the
writes made by `--apply`, see [install](#install) and [recover](#recover).

- Only `lstat`, `readlink`, `scandir`, `realpath` and reads. No writes, caches, locks or
  temporary files; Python bytecode caching is disabled for these commands. Previews read
  the state binding and document but never create the state directory, the coordination
  directory or a lock file. (Running the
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

`install.sh` (POSIX only) stays until Phase 3C replaces it with a migration entry point. Preview is the default;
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

Lifecycle tests (`tests/test_lifecycle_*.py`) run the real CLI in subprocesses against
fixture repo, provider, native, state and coordination directories. `HOME` is pointed at
the fixture and `CLAUDE_CONFIG_DIR`, `XDG_STATE_HOME`, `LOCALAPPDATA` and the state
override are removed. A class-level guard fails the run if the real default state or
coordination directory changes. Interruptions use real `SIGKILL` at named barriers, and
contention uses real kernel locks between processes. On macOS and Linux the
Windows-only tests skip (gate, guard, junction, Windows rename and `st_nlink`). On
Windows the lifecycle write tests skip because the write path is not implemented there. The gate,
guard, lock, junction and preview tests still run.
