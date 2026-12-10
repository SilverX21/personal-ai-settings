# 0012 — Platform support without hosted macOS CI

**Status:** Accepted (owner, 2026-12-09). Supersedes [0007](0007-platform-support-and-ci.md).

## Context

[ADR 0007](0007-platform-support-and-ci.md) required GitHub Actions tests on macOS, Linux and
Windows. On 2026-12-09, hosted macOS jobs often waited 5 to 15 minutes for a runner or were
cancelled after 15 minutes without starting, while Linux and Windows jobs started within
seconds. Pinning `macos-15`, a `concurrency` block and one macOS job per push did not fix it.
Each stuck job needed a manual rerun, which sometimes got stuck too.

## Decision

1. Official support targets stay macOS, Linux and Windows.
2. Repository-management portability stays separate from AI-provider runtime capabilities (unchanged from 0007).
3. Support for a platform is claimed only after it has been tested there (unchanged).
4. Automated tests run on GitHub Actions on Linux and Windows only.
5. macOS is tested by running the full suite locally on the owner's Mac before each
   commit. The repository is developed on macOS.

## Alternatives considered

- **Keep hosted macOS CI.** Rejected: waits and cancellations cost more time than the coverage was worth.
- **macOS only on a schedule or manual runs.** Not chosen: a stuck job still needs a manual
  rerun, and the result arrives after the commit is already pushed.
- **Paid larger macOS runners.** Rejected: cost.

## Rationale

Developing on macOS already exercises it daily. CI stays the repeatable check for the
platforms the owner does not use daily, which was the rationale of 0007.

## Consequences

- A macOS regression is caught only if the local run happens. Nothing in CI enforces it.
- Only the locally installed macOS version is tested, on one Python version, not the 3.11/3.15 matrix.
- Re-adding macOS to CI needs only a matrix entry, if the hosted queue improves.
