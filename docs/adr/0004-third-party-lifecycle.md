# 0004 — Third-party lifecycle through native managers

**Status:** Accepted

## Context

The `skills` CLI owns `~/.agents/.skill-lock.json` and `~/.agents/skills/`; Claude Code's
plugin manager owns `~/.claude/plugins/`. The legacy installer copied the repository's
lock snapshot over the live lock and cloned third-party repositories at their latest
commit, ignoring recorded hashes. The snapshot was stale both ways.

## Decision

1. Native managers own third-party installation, updates and removal. Repository tooling
   never writes or merges into native locks or registries, nor infers ownership from them.
2. **Desired state** (`third-party/manifest.json`) is kept separate from **observed
   state** (what native registries report). Tooling compares them and reports drift.
3. Components are repo-managed, externally managed (native registry), or unmanaged.
4. Nothing is updated, adopted or removed automatically. Updates go through native
   commands, after owner approval.
5. Reproducibility is claimed only where installed content can actually be verified.

## Alternatives considered

- **Own clone-and-copy installer (previous).** Rejected: competes with the native
  manager, ignores pins, leaves folders the native lock does not know.
- **Merge repository lock entries into the live lock.** Rejected: restores removed
  entries and rewrites metadata the repository does not own.
- **Custom plugin manager.** Rejected: the native one already exists.

## Rationale

Native tooling stays in charge; the repository records intent and reports drift.

## Consequences

- `install.sh` no longer installs third-party components. Registry entries are evidence,
  not proof that installed files are intact.
- `third-party/skill-lock.json` is an unused historical snapshot; removal is deferred.
