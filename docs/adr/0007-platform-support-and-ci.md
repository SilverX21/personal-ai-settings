# 0007 — Platform support and CI

**Status:** Superseded by [0012](0012-platform-support-without-hosted-macos-ci.md)

## Context

The repository is developed on macOS. The legacy scripts are Bash. Presets and
templates use 41 git symlinks, which Windows checks out as plain text files unless
symlink support is enabled. On Windows, Claude Code runs Bash hooks through Git Bash,
or through PowerShell when Git Bash is not installed.

## Decision

1. Official support targets are macOS, Linux and Windows.
2. Repository-management portability (installing, inspecting, validating) is kept
   separate from AI-provider runtime capabilities (how a given tool runs hooks or loads
   skills).
3. Support for a platform is claimed only after it has been tested there.
4. Automated tests run on GitHub Actions on macOS, Linux and Windows.

## Alternatives considered

- **macOS and Linux only.** Rejected by the owner.
- **Manual testing on a Windows machine only.** Rejected: not repeatable.

## Rationale

CI is the only repeatable way to test platforms the owner does not use daily.

## Consequences

- A workflow existing is not the same as support being verified; results must be
  observed before support is claimed.
- Known Windows gaps (git symlinks in presets, Bash-only hooks and legacy scripts) are
  tracked in [`../roadmap.md`](../roadmap.md).
