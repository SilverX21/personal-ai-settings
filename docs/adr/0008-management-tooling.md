# 0008 — Management tooling and state directory

**Status:** Accepted (Python approved in principle; scope grows phase by phase)

## Context

The legacy tooling is Bash: unavailable on Windows without Git Bash, hard to test safely.
Python is already required by `third-party/refresh-manifest.py` and every skill validator.

## Decision

1. Management tooling is Python, standard library only, entry point `tools/manage.py`.
2. Modules are split by responsibility, not by size. No framework, plugin system or
   dependency-injection layer without a demonstrated need.
3. All locations are configurable: repository root, Claude configuration directory,
   native third-party skill directory, and management state directory.
4. The management state directory lives **outside provider-owned directories**
   (`~/.claude`, `~/.agents`). Read-only commands never create it.
5. The tooling may depend on the components it manages; components must not depend on
   the tooling.

## Alternatives considered

- **Bash with platform adapters.** Rejected: no Windows support without Git Bash, and
  weak testability for filesystem safety.
- **PowerShell 7.** Rejected: adds a runtime not otherwise required.
- **Node.** Rejected: a second language for one tool.

## Rationale

Python is already a prerequisite, its standard library covers safe filesystem
inspection on all three platforms, and `unittest` with temporary directories gives
isolated tests without new dependencies.

## Consequences

- Supported Python versions: [`../../tools/README.md`](../../tools/README.md). Phase 1
  delivers the read-only `status` and `doctor` commands; Phase 2 adds the read-only
  `validate` command. Phase 3A adds `install`, `recover` and `rebind`
  ([ADR 0013](0013-ownership-receipts-and-recoverable-install.md)); nothing adopts or
  removes components yet.
