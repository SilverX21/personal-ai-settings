# 0004 — Third-party lifecycle through native managers

**Status:** Accepted

## Context

Third-party skills are managed on the machine by the `skills` CLI, which owns
`~/.agents/.skill-lock.json` and `~/.agents/skills/`. Plugins are managed by Claude
Code's plugin manager (`~/.claude/plugins/`). The legacy installer copied the
repository's snapshot of the skill lock over the live lock and cloned third-party
repositories itself, at their latest commit, ignoring the recorded hashes. The snapshot
was stale in both directions: it listed entries the live lock no longer had and missed
most of the entries the live lock had.

## Decision

1. Native managers own third-party installation, updates and removal. Repository
   tooling never writes native lock files or registries, never merges entries into
   them, and never infers ownership from entry counts.
2. **Desired state** (what the owner wants installed: `third-party/manifest.json`) is
   kept separate from **observed state** (what native registries report on a machine).
   Tooling compares the two and reports differences.
3. Components are classified as managed by this repository, externally managed (listed
   by a native manager), or unmanaged (unknown ownership).
4. Nothing is updated, adopted or removed automatically. Updates happen through native
   commands, after the owner approves them.
5. Reproducibility is claimed only where installed content can actually be verified.

## Alternatives considered

- **Own clone-and-copy installer (previous behavior).** Rejected: competes with the
  native manager, ignores pins, and leaves folders the native lock does not know about.
- **Merge repository lock entries into the live lock.** Rejected: brings back removed
  entries and rewrites metadata the repository does not own.
- **Custom plugin manager.** Rejected: the native manager already exists.

## Rationale

Upstream ownership and native tooling are respected; the repository records intent and
reports drift, which is the part only it can do.

## Consequences

- `install.sh` no longer installs third-party components.
- `third-party/skill-lock.json` is a historical snapshot of observed state. No tooling
  reads or writes it. Its removal is a separate, deferred decision.
- Native registry entries are evidence, not proof that installed files are intact.
