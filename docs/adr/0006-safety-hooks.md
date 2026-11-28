# 0006 — Universal and domain-specific safety hooks

**Status:** Accepted (implementation language open)

## Context

`skills/dotnet-master/scripts/guard.sh` mixes two kinds of rules. Some are universal
(block recursive deletes of root-like paths, force-pushes to `main`/`master`, and
access to secret-bearing files). Others are .NET-specific (ask before
`dotnet ef database update` against a remote database). The universal rules therefore
only exist while the .NET plugin is enabled, and they run in every repository when it
is. The hooks also exit successfully when `jq` is missing, and Claude Code treats a hook
that fails to start as non-blocking, so the guard can be silently inactive.

## Decision

1. Universal safety behavior is separated from domain-specific behavior.
2. Universal safety becomes an **independent component**. Retired mods (for example
   `secret-shield` or `test-guard`) are **not** restored; the new component is designed
   from the current requirements.
3. Domain-specific hooks activate only when their technology or context is detected.
4. A missing optional dependency must not silently disable an essential safety rule.
5. The language the hooks are written in is an **open decision**. It is not settled by
   this record.

## Alternatives considered

- **Keep universal rules inside dotnet-master.** Rejected: safety would depend on an
  unrelated domain plugin.
- **Rely only on third-party guard skills.** Rejected as the sole mechanism: coverage
  would depend on components the repository does not own.

## Rationale

Safety rules have a different reason to change than .NET conventions, and they must
hold in every repository.

## Consequences

- The existing hooks are unchanged until the safety component is built.
- The hook language must be decided before that work starts.
