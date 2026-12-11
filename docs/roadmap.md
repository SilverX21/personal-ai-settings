# Roadmap

Safety first: nothing that can change a live installation ships before the tooling can
prove ownership and undo the change. Accepted decisions live in [`adr/`](adr/README.md);
everything below that is not marked done is a **proposal**, not established
architecture.

## Phases

| Phase | Name | Status | Depends on |
|---|---|---|---|
| 0 | Architecture governance (ADRs, this roadmap) | Implemented, pending owner review | — |
| 1 | Legacy installer safety; read-only `status` and `doctor`; cross-platform CI | Implemented; CI passes on macOS, Linux and Windows × Python 3.11/3.15 (run 46169772523, 2026-11-28). `install.sh` is POSIX-only and skipped on Windows. Phase 1.1 hardening (link race, parent trust, git scope, diagnostic accuracy) passes CI on all 6 jobs (run 46176609042, 2026-11-28); review fixes pass CI on all 6 jobs (run 48271874705, 2026-12-09) | 0 |
| 2 | Validation orchestration and the freshness contract | Done; closed by the owner 2026-12-09. CI passes on Linux and Windows × Python 3.11/3.15 at `024a60d` (run 48375405797, 2026-12-09); macOS is tested locally ([ADR 0012](adr/0012-platform-support-without-hosted-macos-ci.md)). The last 6-job run with macOS passed at `6688e72` (run 48299801289) | 1 |
| 3 | Ownership records and install lifecycle (install, uninstall, update, backup, restore, recovery) | 3A committed (`969467a`, 2026-12-11). Writes validated on macOS (local) and Linux (CI run 48763656176, Python 3.11/3.15); the Windows CI jobs of that run fail on test-side issues, still open ([ADR 0013](adr/0013-ownership-receipts-and-recoverable-install.md)). 3B and 3C proposed | 1 |
| 4 | Live reconciliation, one component at a time | Proposed | 3 |
| 5 | Universal safety component (hook language decided first) | Proposed | Hook-language decision |
| 6 | dotnet-master v1/v2 reconciliation and progressive disclosure | Proposed | Owner review of v1-only content |
| 7 | plan-master self-contained (bundle its agents) | Proposed | 3 |
| 8 | Presets without git symlinks (Windows) | Proposed | 3 |
| 9 | Model and AI-convention checks | Proposed | 2 |

### Phase 2 — Validation orchestration and freshness contract

Repository-level runner that discovers each skill's own validators and freshness script
and runs them, with no domain logic. Shared contract test cases enforce
[ADR 0005](adr/0005-reference-freshness.md) without a shared runtime library. Includes
standalone validation of each skill copied to a temporary directory.

Delivered: `manage.py validate [SKILL] [--strict] [--standalone] [--require-validators] [--as-of] [--timeout]`,
the ADR 0005 freshness contract in all three scripts with shared contract tests (fenced
example lines are not metadata), Azure NestJS coverage in its validator, a standalone
check for undeclared non-stdlib Python imports (declared under `## Requirements` in
`SKILL.md`; shell scripts are not checked), known exceptions kept as data in
`tools/aisettings/known_exceptions.json`, and a CI step. `--changed` is deferred: with six
skills that validate in about a second, a Git baseline (untracked files, multi-component
changes) is complexity without a demonstrated need. Model-policy checks stay in Phase 9.

CI follow-up (2026-12-09): hosted macOS runners often queued 5 to 15 minutes or were
cancelled before starting. Pinning `macos-15` and a `concurrency` block did not help in
three test runs each, so both were dropped. Running macOS on Python 3.11 only on push
(`d994dd7`) did not help either: the job was cancelled unassigned twice. macOS was then
removed from CI and is tested locally
([ADR 0012](adr/0012-platform-support-without-hosted-macos-ci.md)).

### Phase 3 — Ownership records and install lifecycle

Ownership receipts with content hashes, selective install and uninstall in copy and
symlink modes, explicit adoption, backups, restore, interruption recovery and
concurrency control. Required before any tool may replace or remove an installed
component. The owner approved three slices on 2026-12-10: one component per
command, explicit apply, and no automatic mode conversion.

- **3A, ownership and recoverable install: implemented, pending review.**
  `manage.py install {skill,agent} NAME --mode {copy,symlink} [--apply]`, `manage.py recover
  [--apply]`, `manage.py rebind [--apply]` and receipt-aware `status` ([ADR 0013](adr/0013-ownership-receipts-and-recoverable-install.md)).
  Writes are enabled on macOS and Linux, each validated by the acceptance suite (Linux in
  CI run 48763656176). The Windows write path is not implemented, and Windows apply refuses. Its guard, lock and reparse rejection exist and are tested.
  Still owed:
  - Green Windows CI. In run 48763656176, 7 lifecycle tests fail on Windows: tests that
    need POSIX writes are not all skipped there, and one asserts a POSIX path.
  - The Windows write path itself, with a real Windows copy and symlink success on a
    capable host.
- **3B, update, uninstall and restore: proposal.** Reuse the journal. Keep a verified backup
  before any replacement or removal, and restore by backup ID.
- **3C, explicit adoption and installer replacement: proposal.** Exact-match adoption only.
  `install.sh` becomes a migration entry point, Git hook setup becomes documented opt-in,
  and `third-party/skill-lock.json` is removed (owner decision 2026-12-10).

### Phase 4 — Live reconciliation

Per-component owner decisions (version, mode), each with backup, verification and
rollback. Unmanaged components stay reported until the owner classifies them.

### Phase 5 — Universal safety component

Independent component per [ADR 0006](adr/0006-safety-hooks.md). The implementation
language must be decided first. Retired mods are not restored.

### Phase 6 — dotnet-master reconciliation

Section-by-section merge of v1 and v2 approved by the owner, with a smaller core
`SKILL.md` and on-demand references. Live v1 stays untouched until then
([ADR 0009](adr/0009-live-dotnet-master-v1-retained.md)).

### Phase 7 — plan-master

Bundle the `plan-*` agents inside the skill so it installs alone
([ADR 0002](adr/0002-component-independence-and-domain-ownership.md)).

### Phase 8 — Presets on Windows

Replace git symlinks in `presets/` and `templates/` with an assembly step so a Windows
checkout produces working presets.

### Phase 9 — Model and convention checks

Read-only checks for model IDs against `claude/model-policy.md`, repository agents
without a `model:` line, and a periodic review of provider conventions against official
docs. Phase 1 `status` already reports installed agents whose `model:` is missing or
differs from the repository copy.
Discovering a new model never changes the default.

## Open decisions

| Decision | Needed before |
|---|---|
| Hook implementation language | Phase 5 |
| Fate of `third-party/skill-lock.json`: decided 2026-12-10, removed in 3C (provenance stays in Git history) | 3C |
| Windows directory junction support | Deferred (ADR 0003) |
| `install.sh --no-git-hooks` (opt out of the `core.hooksPath` side effect of `--apply`) | Proposal; owner decides |
| Verify installed third-party files against their lock hash (needs the skills CLI hashing rules). Deferred out of Phase 3 by the owner, 2026-12-10 | Deferred |
| `third-party/refresh-manifest.py` honors `CLAUDE_CONFIG_DIR` | Third-party lifecycle work |

## Deferred (no demonstrated need yet)

Per-component manifest files · NestJS preset · machine-readable validator output ·
third-party update-review UI · semantic versioning for every skill.
