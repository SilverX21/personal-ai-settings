# tools

Repository management tooling ([ADR 0008](../docs/adr/0008-management-tooling.md)).
Python standard library only; no packages to install.

Phase 1 provides two **read-only** commands. Nothing installs, adopts, repairs or
removes components yet; that needs ownership tooling planned in
[`../docs/roadmap.md`](../docs/roadmap.md).

```sh
python3 tools/manage.py status   # repo components vs what is installed
python3 tools/manage.py doctor   # prerequisites and platform capabilities
```

On Windows, use the launcher you have (`py tools\manage.py status` or `python ...`).

## Supported Python

**3.11 or newer.** 3.11 is the oldest branch still receiving security fixes; 3.10 reached
end of life on 2026-10-01. Source: <https://devguide.python.org/versions/>, checked
2026-11-28; the 3.11 end-of-life date (2027-10) is scheduled and may move. Re-check the
floor when 3.11 reaches end of life. CI tests the floor (3.11) and the newest stable
release (3.15).

## Options

Both commands accept the same options. Explicit options win over environment variables.

| Option | Default |
|---|---|
| `--repo DIR` | this checkout |
| `--claude-dir DIR` | `$CLAUDE_CONFIG_DIR`, else `~/.claude` |
| `--agents-dir DIR` | `~/.agents` (the `skills` CLI's global directory) |
| `--state-dir DIR` | `$PERSONAL_AI_SETTINGS_STATE_DIR`, else the platform state directory |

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
- registry availability and parse errors.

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

## Safety properties

- Only `lstat`, `readlink`, `scandir`, `realpath` and reads. No writes, caches, locks or
  temporary files; Python bytecode caching is disabled for these commands. (Running the
  test suite does create `__pycache__/` folders; they are gitignored.)
- Symlinks and reparse points are recorded, never traversed; directory walks are capped
  at 20,000 entries and report "comparison incomplete" beyond that.
- Only targeted locations are listed (one level of the install and native directories);
  there is no broad scan of the home directory.
- Malformed, oversized (>16 MiB) or wrongly shaped JSON is reported, never repaired.

## Tests

```sh
python3 -m unittest discover -s tests -t . -v
```

Every test runs against temporary fixtures with spaces and non-ASCII characters in their
paths; none touches the real home directory. Platform-specific tests skip with a reason
when the capability is genuinely unavailable (for example, real junctions only exist on
Windows; the legacy `install.sh` tests are POSIX-only). CI runs the suite on macOS,
Linux and Windows × Python 3.11 and 3.15 (`.github/workflows/tests.yml`); all six jobs
passed on 2026-11-28. On Windows the 13 `install.sh` tests and 2 POSIX-permission tests
skip by design.
