# personal-ai-settings

One repo for my AI things: core rules, tool adapters, context profiles, skills, agents, hooks, and prompts.
Supports Claude Code (`./install.sh`) plus multi-tool global instruction sync and health checks (`Claude Code`, `Codex`, `Antigravity/Gemini`, `OpenCode`).

```
skills/           skills I wrote (one folder each, SKILL.md inside)
agents/           subagents I wrote (one .md each)
adapters/         tool-specific instruction suffixes and adapter docs (Claude, Codex, Antigravity, OpenCode, Copilot)
profiles/         opt-in context boundaries (professional, personal, travel — never auto-loaded globally)
hooks/            Claude Code PreToolUse file-protection hook (protect-files.sh + protect_files.py)
prompts/          prompts that write a project's AGENTS.md
concepts/         ways of working a project can adopt (principle docs, verification, review, routines) + templates
core/             tool-agnostic rules for working with AI (communication, engineering, workflow, safety, review)
tools/            validators, health checker (check_ai_config.py), multi-tool instruction sync (sync_ai_config.py), tests
tests/            isolated unittest suites (never touch live $HOME)
upstream.md       third-party skills I use (not stored here)
install.sh        link chosen skills/agents into ~/.claude (--antigravity: ~/.gemini/config, --opencode: ~/.config/opencode)
AGENTS.md         short version of the best practices, for any tool
```

## Installation

Link the skills and agents you want from this repo into `~/.claude`. Takes about 5 minutes.
Nothing is copied: each install is a symlink, so editing a file here changes your live setup.

**Needs:** Claude Code, `bash`, `git`. Optional: `python3` (converts Copilot-style agents,
see [Agent front matter](#add-a-skill-agent-or-prompt); without it they link unconverted and
Claude Code ignores their `model:`/`tools:`). Written and tested on macOS: the "which copy is
newer" hint uses BSD `stat` and is unreliable elsewhere.

### Part A: Get the repo

1. Clone it, then open the folder:

   ```sh
   git clone https://github.com/SilverX21/personal-ai-settings.git
   cd personal-ai-settings
   ```

### Part B: See what you can install

2. List everything. This changes nothing in `~/.claude`:

   ```sh
   ./install.sh
   ```

   Expected: a table of `NAME TYPE REQUIRES WORKS-WITH STATUS`, then `target: /Users/<you>/.claude`.
   Fresh machine: every row says `not-installed`.

3. Read the table:

   | Column | Meaning |
   | --- | --- |
   | `TYPE` | `skill` (folder under `skills/`) or `agent` (file under `agents/`) |
   | `REQUIRES` | installed together with it, automatically |
   | `WORKS-WITH` | related, shown only, never installed for you |
   | `STATUS` | see the status table in Part E |

### What you can install

| Name | Type | What it is | Also installs |
| --- | --- | --- | --- |
| `dotnet-master` | skill | .NET / C# standards | nothing (its 5 agents are optional) |
| `aws-master`, `azure-master`, `terraform-master` | skill | cloud and IaC guidance | nothing |
| `plan-master` | skill | plan code, tests and docs with subagents | `plan-explorer`, `plan-code`, `plan-tests`, `plan-docs` |
| `travel-partner` | skill | iCliGo travel partner guide (pt-PT) | nothing |
| `steps` | skill | writes step-by-step guides | nothing |
| `test-affected` | skill | runs only the tests of the changed files, never a full suite | nothing |
| `verify` | skill | builds and runs the real app, tries to break a change, reports what it showed | nothing |
| `principle-docs` | skill | drafts `PRODUCT.md`, `DESIGN.md` and `SECURITY.md` from the project, shows each before saving, then points AI instructions to them | nothing |
| `review-gate` | skill | reviews the final diff for correctness and security with two fresh subagents, returns one verdict and findings table; read-only | nothing |
| `fix-finding` | skill | fixes review findings test-first and updates their Status | `test-affected` |
| `ado-deliver` | skill | commit, push and PR with a work item on Azure DevOps (`az` CLI) | nothing |
| `dotnet-architect`, `-implementer`, `-tester`, `-reviewer`, `-security` | agent | the .NET pipeline | `dotnet-master` |
| `backend-developer`, `frontend-developer`, `api-designer` | agent | build and design for the ASP.NET + React stack | nothing |
| `feature-orchestrator` | agent | runs architect, implement, test and review in a loop | nothing; it calls the agents above, install those too |
| `code-reviewer`, `principal-software-engineer`, `dotnet-self-learning-architect` | agent | review and architecture | nothing |
| `infra-e2e-tester` | agent | infrastructure, Playwright E2E and k6 load tests; never applies or deploys | nothing |
| `ci-monitor-subagent`, `DocsExplorer` | agent | CI status helper (needs the Nx MCP) and docs lookup | nothing |
| `plan-explorer`, `plan-code`, `plan-tests`, `plan-docs` | agent | planning subagents | `plan-explorer` (for the last three) |
| `Explore` | agent | replaces the built-in Explore: read-only code search on Haiku | nothing |

The table above is a snapshot. The live catalog is the output of `./install.sh`.

### Part C: Install

4. Install one or more items by name. The script prints the plan first, then links:

   ```sh
   ./install.sh plan-master
   ./install.sh dotnet-master infra-e2e-tester
   ```

   To install every skill and agent instead: `./install.sh --all`.

   Expected: `plan (target: ...)`, one row per item with the reason (`you asked` or
   `required by <name>`), then `linked N new item(s).`

5. If it prints `STOP: something already exists at the destination`, nothing was linked.
   Go to Part E, then run step 4 again.

6. Use it. A session that is already open picks up new agents on its next turn, so no
   restart is needed. If an agent is still missing, start a new session.

### Part D: Check it worked

7. List again:

   ```sh
   ./install.sh
   ```

   Expected: the items you installed show `linked`.

8. Confirm Claude Code sees the agents (`/agents` no longer exists). Run in a normal terminal:

   ```sh
   claude -p hi --output-format stream-json --verbose --max-turns 1 | grep -o '"agents":\[[^]]*\]'
   ```

   Expected: a list that includes your installed agent names. Or ask Claude "which
   subagents are available?". Skills load by their `description`; ask for one by name to test it.

### Part E: Update, conflicts and removal

9. **Update.** `git pull` is enough for skills and for agents already in Claude format (they
   are live links). After pulling, or after editing a Copilot-style agent, re-run
   `./install.sh`: it rebuilds the converted copies in `.build/agents/`. Running it with no
   name only lists and rebuilds; it never relinks. If a row says `old-link`, run
   `./install.sh <name>` to re-point it.

10. **Conflict.** Read the `STOP` message: it names the path and the status. Then pick one:

    | Status | Meaning | What to do |
    | --- | --- | --- |
    | `copy-same` | real copy, identical to the repo | `rm -r <path>`, then step 4 |
    | `copy-differs` | real copy, edited or outdated | run the printed `diff -r` command, keep what you need, move or delete the copy, then step 4 |
    | `other-link` | link to somewhere else | `rm <path>` (a link, safe), then step 4 |
    | `old-link` | our own link, needs the converted copy | `./install.sh <name>`, no manual step |

    > **Warning:** the script never overwrites or deletes real files. Deleting `<path>`
    > yourself is permanent, so run the `diff` first.

11. **Remove** an item. This deletes only links that point into this repo:

    ```sh
    ./install.sh --remove plan-master
    ```

    Expected: `removed <path>`. Only the names you give are removed, not what they
    required (remove `plan-explorer` etc. yourself). It warns if an installed item still
    `requires` what you removed. Real files are skipped, never deleted.

12. **Try it without touching your setup.** Install into a scratch folder instead of `~/.claude`:

    ```sh
    CLAUDE_CONFIG_DIR=/tmp/claude-test ./install.sh plan-master
    ```

    Clean up with `./install.sh --remove plan-master` using the same variable, then `rm -r /tmp/claude-test`.

**Done when:** `./install.sh` shows `linked` for every item you chose and the step 8 command lists your agents.

`./install.sh --help` prints the script's own usage.

### Antigravity

Put `--antigravity` first and the same commands work on `~/.gemini/config`
(override with `ANTIGRAVITY_CONFIG_DIR`):

```sh
./install.sh --antigravity                  # list
./install.sh --antigravity steps Explore    # install
./install.sh --antigravity --all            # install everything
./install.sh --antigravity --remove steps   # remove
```

Agents are converted to `.build/antigravity/`; re-run after editing one. See
[`adapters/antigravity/`](adapters/antigravity/README.md) for the limits.

### OpenCode

`--opencode` works the same way on `~/.config/opencode` (override with
`OPENCODE_CONFIG_DIR`):

```sh
./install.sh --opencode                  # list
./install.sh --opencode steps Explore    # install
./install.sh --opencode --all            # install everything
./install.sh --opencode --remove steps   # remove
```

Agents are converted to `.build/opencode/`; re-run after editing one. See
[`adapters/opencode/`](adapters/opencode/README.md) for the limits.

## Links between skills and agents

Declared in the file's own frontmatter, one line each:

```yaml
requires: plan-explorer, plan-code      # installed together
works-with: grilling                    # related, not installed for you
```

`skills/` use them under `metadata:`; `agents/` at the top level. `./install.sh` is the
catalog: it prints both columns. Current links:

| Item | Requires | Works with |
| --- | --- | --- |
| `plan-master` (skill) | `plan-explorer`, `plan-code`, `plan-tests`, `plan-docs` | `grilling` (upstream) |
| `plan-code`, `plan-tests`, `plan-docs` | `plan-explorer` (writes the brief they read) | `plan-master` |
| `fix-finding` (skill) | `test-affected` | |
| `review-gate` (skill) | | `fix-finding` |
| `dotnet-master` (skill) | | its 5 agents (optional): `dotnet-architect`, `-implementer`, `-tester`, `-reviewer`, `-security` |
| each `dotnet-*` agent | `dotnet-master` | the neighbouring agents in the pipeline |

## Add a skill, agent or prompt

1. Skill: `skills/<name>/SKILL.md`. Agent: `agents/<name>.md`. Name = folder/file name.
2. If it needs other items, add `requires:` / `works-with:` (see above).
3. `./install.sh <name>`.
4. Check a skill's structure with `python3 -I tools/validate_skills.py skills/<name>` (name matches the folder, a description, every `scripts/...` path it mentions exists).
5. If you changed `install.sh`, `tools/`, a hook script or a `validate_skill.py`, run
   `./tools/test.sh` (see [Testing](#testing)). The same goes for a skill's `scripts/*.py`.

**Agent front matter.** `agents/*.md` can keep Copilot-style `model: [fallback list]` and
`tools: [vscode, execute, ...]`. Claude Code needs one model string and Claude tool names, so
`install.sh` runs `tools/claude-agent.py`: it writes converted copies to `.build/agents/`
(git-ignored) and the link in `~/.claude/agents` points there. Model: first `Claude ...`
entry becomes `claude-<family>-<version>`. Tools: `execute`->Bash, `read`->Read,
`edit`->Edit+Write, `search`->Grep+Glob, `web`->WebFetch+WebSearch, `agent`->Agent,
`todo`->TodoWrite; VS Code/extension tools are dropped. If none map (or the list is `[]`),
the `tools:` line is kept as written, because an agent with no `tools:` gets every tool. Agents already in Claude format are
linked directly: Claude tool names, and a `model:` that is a full `claude-...` ID or an alias
(`sonnet`, `opus`, `haiku`, `inherit`). After editing an agent, run `./install.sh` to refresh its converted copy.

The `dotnet-*` agents live in `skills/dotnet-master/agents/` (it is also a plugin); `agents/dotnet-*.md` are symlinks to them so `install.sh` sees them.

Skills `aws-master` and `azure-master` keep their own `agents/`, `hooks/` and `scripts/`
folders: those are reference material inside the skill, not Claude agents, so they are
not installed separately.

Prompts: [`prompts/`](prompts/README.md). Concepts: [`concepts/`](concepts/README.md). Core rules: [`core/`](core/README.md). Tool adapters: [`adapters/`](adapters/README.md). Context profiles: [`profiles/`](profiles/README.md).
Upstream skills: [`upstream.md`](upstream.md), installed with `npx skills` or `/plugin`.

## Sync and check global AI config

Global instructions are composed from root [`AGENTS.md`](AGENTS.md) plus each tool's adapter under [`adapters/`](adapters/README.md) (`claude`, `codex`, `antigravity`, `opencode`). Both tools use Python 3 stdlib only and never print raw config contents, tokens, or secrets.

### 1. Audit drift and health (read-only)

```sh
python3 -IB tools/check_ai_config.py
python3 -IB tools/check_ai_config.py --check kernel-drift --check versions
```

Checks missing Codex trusted paths, global instruction kernel drift across all 4 tools, duplicate skills and broken symlinks, and skill/MCP package version drift. Exit codes: `0` clean, `1` findings, `2` error.

### 2. Check, preview, and sync global instructions

```sh
python3 -IB tools/sync_ai_config.py check                           # read-only parity check
python3 -IB tools/sync_ai_config.py plan                            # dry-run diff + --confirm token
python3 -IB tools/sync_ai_config.py apply --confirm <TOKEN>         # backed-up atomic write
python3 -IB tools/sync_ai_config.py plan --target codex             # single tool only
```

`apply` refuses without the exact `--confirm` token from `plan`, refuses symlink targets, creates a timestamped `0700` backup with `0600` `.bak` copies + `SHA256SUMS` + rollback `README.md` under `~/Backups/AI-Settings/`, and never touches `~/.codex/agents`, `~/.codex/config.toml`, `~/.claude/settings.json`, or installed skill trees.

## Check project guidance

From this checkout on macOS or Linux, run the read-only check with Python 3.9+.
Use physical paths without symlink components, including for the optional snapshot.

```sh
python3 -IB tools/project_guidance.py check "/path/to/project"
```

The check compares root `AGENTS.md` and `CLAUDE.md` with the templates in
`tools/guidance/`. It substitutes this checkout's absolute .NET skill path in memory.
It checks both skill sources and the Claude skill links under
`$CLAUDE_CONFIG_DIR/skills` (default `~/.claude/skills`). It compares just two project
copies with their sources under `skills/`:

- `guidance/dotnet-master/references/error-handling.md`
- `guidance/azure-master/references/networking.md`

To distinguish an outdated copy from local edits, supply a trusted snapshot for
this project and its independently recorded SHA-256 digest. The snapshot's
`expected` object maps exactly the four project-relative paths above to lowercase
SHA-256 digests of the previously deployed bytes. The trial snapshot has no project
identifier, so verify its origin before use. Neither `check` nor `plan` adopts or updates files.

```sh
python3 -IB tools/project_guidance.py check "$PROJECT" --baseline "$SNAPSHOT" --sha256 "$DIGEST"
```

| Exit | Meaning |
|---|---|
| 0 | All four files match and links resolve. This verifies content only, never ownership or runtime selection. |
| 1 | A file is missing or stale. Stale means the project still matches the snapshot while desired content changed. |
| 2 | Check incomplete or conflict. A differing file is unknown without a baseline, or locally changed if it differs from both baseline and desired content. Invalid inputs, unsafe files and incorrect Claude links also return 2. |

Exit 2 takes priority. Inspect conflicts manually. No sign-in, installer or network is needed.

### Preview project guidance changes

```sh
python3 -IB tools/project_guidance.py plan "$PROJECT" --baseline "$SNAPSHOT" --sha256 "$DIGEST"
```

Use the same arguments as `check`. The preview shows the physical project path,
snapshot digest when supplied, proposed actions and SHA-256 changes. It never
prints file contents or writes a plan file. Both commands reject snapshots whose
optional `project_root` differs from the project's absolute physical path.
`unbound` means the snapshot lacks that field. Verify the project association
independently. A path match alone cannot establish ownership.

- **Exit 0** keeps all four files.
- **Exit 1** previews updates to stale files or creation of missing files when
  no baseline was supplied.
- **Exit 2** blocks the entire preview for conflicts or incomplete checks.
  A file missing since the snapshot may have been intentionally deleted.
  Inspect it before considering restoration. Invalid inputs can stop the
  command before it prints any actions.

### Record ownership of one existing reference

`adopt` is separate from synchronization. It can record ownership of **only**
`guidance/dotnet-master/references/error-handling.md`. The two instruction files
and the Azure reference remain under observation. Adoption never edits the project.
Use disposable Git worktrees and a private temporary HOME for evaluation.

Use a physical Git worktree root and spell out option names in full. Choose one evidence route.

#### Historical deployment

For schema 1, supply the snapshot above and the original creation log as
JSON Lines with one
`["relative/path", inode]` pair for each of the four files and five parent
directories beneath the project root. Supply both SHA-256 digests from trusted
records. A newly computed digest alone cannot establish the history of a file.
If either artifact is missing or untrusted, stop for a new review. Never recreate
evidence from the files you are trying to adopt. Records containing both
`identities` and `modes` are reserved for explicit fresh review.

```sh
python3 -IB tools/project_guidance.py adopt "$PROJECT" \
  --manage guidance/dotnet-master/references/error-handling.md \
  --baseline "$SNAPSHOT" --sha256 "$DIGEST" \
  --created "$CREATION_LOG" --created-sha256 "$CREATION_DIGEST"
```

#### Explicit fresh review

When historical proof is unavailable, stop and request a new review. This route
records a present observation. It cannot certify who created a file. Never use a
new digest of an old creation log as historical proof.

1. Independently inspect the intended worktree and all nine paths. Compare the four
   deployed files against known sources and review any difference. Keep the exact
   reviewed JSON bytes outside both worktrees. For a fenced record, use UTF-8 with
   its final LF and omit the fences. Do not reformat the record.
2. Compute SHA-256 over those verified bytes. Have the reviewer retain the digest,
   review date, project and Git identities, sole managed path and fresh-only purpose
   separately in a protected password manager. A checksum stored beside the record
   only detects transcription errors. Retrieve the independent pin for both runs.
3. Obtain explicit authorization to use that digest as **fresh evidence** for
   this project and path. Never mix this option with either creation-log argument.
   The CLI checks the supplied digest, but cannot verify its independent custody.

The JSON object must have exactly the following fields, with no duplicate keys.

| Fields | Required values |
|---|---|
| `project_root`, `git_dir` | Physical absolute worktree root and resolved worktree-specific Git directory |
| `root_id`, `git_id` | Corresponding integer pairs `[device, inode]` |
| `head`, `settings_head` | Full lowercase Git object IDs at review, shown for diagnosis |
| `expected` | The four deployed SHA-256 hashes described above |
| `identities`, `modes` | Two maps over those four paths and their five parent directories below the root. Values are integer pairs and octal strings such as `0o644` or `0o755`, respectively |

Use physical paths without parent traversal. Files must be regular and single-link.
A replaced directory, changed mode, tracking conflict or changed bytes requires
another review. A generic check or plan does not enforce this inventory.

```sh
python3 -IB tools/project_guidance.py adopt "$PROJECT" --fresh-review \
  --manage guidance/dotnet-master/references/error-handling.md \
  --baseline "$REVIEWED_JSON" --sha256 "$INDEPENDENT_PIN"
```

Schema 2 records `fresh-review` provenance and the pinned inventory digest.
It has no creation digest. The pin binds the original observations. Subsequent
transactions retain that provenance while updating the managed deployment.
Rollback and recovery use private state without reopening the reviewed JSON.
Preserve incomplete or inconsistent state for manual review.

#### Preview and confirm either route

1. Review the project, provenance and deployed and desired hashes. This invocation
   only prints a preview. An unbound snapshot requires independent verification
   of which checkout it came from.
2. After explicit approval, repeat the same command with the printed
   `--confirm TOKEN`. The token binds the preview to the inputs. It is not a
   credential. Confirmation rechecks evidence and Git tracking under a directory
   lock and records the **deployed** hash even when the source has advanced.
3. Use `python3 -IB tools/project_guidance.py check "$PROJECT" --receipt` or
   `python3 -IB tools/project_guidance.py plan "$PROJECT" --receipt`.
   Supply no external evidence with this option. An observed file can report
   drift without becoming an update candidate. Exit codes retain the meanings
   above. Adoption returns 0 for preview or successful recording, 2 on refusal.

The private receipt lives at
`~/.local/state/personal-ai-settings/projects/<key>/receipt.json`. The key is
the SHA-256 of the physical project path bytes. Both schemas bind the root and
worktree-specific Git directory to their device and inode numbers. HEAD is
diagnostic. Moving a checkout, changing the managed file identity or mode, or
tracking guidance in Git requires review. A nested worktree or case alias in
the project, index or HEAD blocks ownership. Receipt checks report local changes
even when edited bytes match the latest source. Adoption refuses existing state.
The tool needs POSIX directory locking and hard links in private state. Use an
owner-only application directory (0700) and receipt (0600). Existing permissions
are left alone. Local hashes detect inconsistencies but cannot authenticate
someone with access to the same account.

**Recovery.** If confirmation is interrupted, check the project with
`--receipt` before retrying. An incomplete state directory, including
`receipt.pending`, blocks use. Preserve it for inspection. With all operations
stopped, verify the project and evidence and obtain approval before moving a
damaged directory aside and repeating adoption. Withdrawing a receipt removes
the ownership record only. Project updates and rollback are outside this command.

### Apply and roll back one reference in disposable fixtures

Use an isolated HOME, Claude profile, settings copy and Git worktree for testing.
The commands operate on the project you supply. **A confirmed command writes to
that project.** No live project has been approved for this step.

1. Adopt the existing fixture reference as above. Keep the fixture HOME and
   profile for the whole test. Only a private receipt can authorize updates.
2. Run `python3 -IB tools/project_guidance.py apply "$PROJECT"`. Review the
   physical project, relative destination and before/after hashes. Repeat with
   the printed `--confirm TOKEN` to update only the adopted .NET reference.
3. Check `python3 -IB tools/project_guidance.py check "$PROJECT" --receipt`.
   Confirm all other paths stayed unchanged.
4. Run `python3 -IB tools/project_guidance.py rollback "$PROJECT"`. Review
   the proposed action and repeat with its own `--confirm TOKEN`. Normal rollback
   restores the bytes and mode from the most recent successful apply and records
   the restored file identity. The reference can correctly report stale again.

Both commands return 0 for preview, completion or a no-op, and 2 for refusal.
The confirmation covers the operation, receipt revision and proposed content.
An advisory lock serializes cooperating processes. The tool rechecks the proposal
before capture and verifies the published file, capture and backup on both sides
of receipt replacement. Editors can still write after the last check. Rollback
uses the backup independently of the current source checkout and Claude links.

**Storage and limits.** The state directory and destination must share a
filesystem with hard links, directory locking and directory fsync. The tool
stages bytes in a private transaction directory, saves the old receipt and a
verified backup, and records a pending operation. It moves the original out
of the way before publishing with an exclusive hard link. The destination
can briefly be absent. Avoid running builds or editing guidance during this
window. An editor can still write through an open handle. The captured file
is retained for inspection. Transaction directories are retained without
automatic pruning. Only the latest successful apply is eligible for rollback.

Only regular, singly linked, user-owned files with a compatible group and
ordinary mode bits are supported. The tool rejects detected ACLs and extended
attributes except for system-managed macOS provenance. On macOS metadata
inspection uses the system `ls`. File timestamps and inode numbers can change.
The fixtures exercise process interruptions and conflicts, not physical disk
failure or an attacker controlling the same account.

**Interrupted operations.** Stop other writers and preserve the private state.
Run the rollback preview before retrying an update. With `pending.json` present,
rollback handles recovery first. It can abort an untouched operation, restore
a verified capture into an empty destination, withdraw an uncommitted
replacement, or finalize an already committed receipt. Confirm only the action
shown. Recheck afterwards. Undoing a finalized apply requires a separate
rollback preview. An unexpected file, identity mismatch or damaged backup
requires manual review. Preserve the project copy, receipt, journal and
corresponding `tx-*` directory. Compare hashes against `before.json` and the
journal before deciding what to keep. In the transaction directory, `captured`
holds the original after capture, `stage` holds the proposed bytes before
publication and `withdrawn` holds a replacement removed during recovery.
A save just before capture can leave the edited copy in `captured` and the
project path absent. Preserve that copy for manual review. If the destination
is missing, automatic recovery requires a verified capture and either a verified
stage or a verified withdrawal. The tool records `stage.linking` and
`captured.linking` before attempting publication and restoration respectively.
An unexplained gap after either attempt requires manual review, even if the
link never succeeded. Never force an overwrite or delete the
journal to bypass a conflict.

Run the isolated tests with `python3 -B -m unittest discover -s tests -p test_project_guidance.py`.

## Testing

```sh
./tools/test.sh                      # everything
./tools/test.sh findings ado-remote   # only the named parts
```

Expected: `pass=N fail=0` and exit code 0 (about 20–60 s, depending on machine load; most of it is `install.sh`). Each failure prints a `FAIL` line.
It needs `bash`, `git`, `jq`, `python3` and `rsync`, and it works only in temporary folders and on a
copy of the repo, so your `~/.claude` is never touched. Your `~/.gitconfig` is ignored during the run.

| Part | What it checks |
| --- | --- |
| `dotnet-master` `guard.sh` | .NET project detection (`.sln`, `.slnx`, project files, `Directory.Build.props`, `global.json`), secret files vs `.env.example`, recursive `rm` (with or without `-f`) on root-ish paths vs `bin/`, force-push to `main`/`master` (flag, `+` refspec, wildcard refspec, `HEAD`/`@`, matching `:` / `+:`, bare `git push -f` while on it, tracking it with `push.default=upstream`, under `push.default=matching` or via `remote.<name>.push`, also after `cd` / `( cd`), `-f --all` / `--mirror`, `:main` / `--delete main`, `--prune` with a wildcard or `--all`, `-o<value>` not read as `-f`, a custom `PROTECTED_BRANCHES`; `-f --tags` allowed; `rm -ri` stays denied |
| `tools/claude-agent.py` | model and tools conversion, Windows line endings, `tools:` never dropped |
| `install.sh` | `requires:` resolution (with comments and quotes), links into `.build/agents`, conflicts stop everything, `--remove` (relative links, real files, dependents warning), mtime hint on symlinked sources |
| `skills/*/scripts/validate_skill.py` | each skill's own structure check |
| `tools/check_frontmatter.py` | every skill and agent frontmatter value that strict YAML would reject: an unquoted value that starts like a list and has text after it (`[a] [b]`), or holds `: ` or ` #`. Claude Code may tolerate these, but a parser that rejects the block drops every field, so such values get quoted |
| `tools/validate_skills.py` | the generic check for skills without their own validator (`test-affected`, `fix-finding`, `ado-deliver`, `review-gate`, `principle-docs`): frontmatter name equals the folder, a description, every `scripts/...` path exists, and a bad skill is rejected |
| `test-affected` | `map_tests.py`: runner per file from marker files, spec/test mapping for Nx, vitest, jest, .NET and pytest, lockfile to package manager, unmapped files, never a project-wide or `affected` command, shell-safe quoting, closest same-named test (or unmapped when tied), `.sln`/`.slnx`, `--from-git` with non-ASCII names |
| `findings` | `fix-finding`'s `findings.py`: columns by header name, escaped and backticked pipes, open vs closed Status, one-cell `set-status` (other bytes, CRLF and a symlink kept), duplicate or unknown ids and a missing Status column fail without touching the file |
| `ado-remote` | `ado-deliver`'s `ado_remote.py`: every Azure DevOps URL form parses to one org/project/repo, non-Azure remotes and names with shell characters fail, work item from branch name or commit text (not dates or versions), validated work item id and type, branch slug, Conventional Commit message |
| `patch-benai-mods` | `tools/patch-benai-mods.sh` on made-up mod files: renames only the `/handoff` command (not the mod name or panel ids), a second run changes nothing, an unknown version or missing folder fails and patches nothing |
| `protect-files` | Direct edits to secret env files, lockfiles, Terraform state and migrations in Git HEAD. Covers path aliases, malformed events, missing runtime, templates, staged additions and EF Core snapshots. |
| `check-ai-config` | `tools/check_ai_config.py` in isolated fixtures: missing Codex trusted paths, global instruction kernel drift, duplicate skills and broken symlinks, skill version/hash mismatches, unpinned or mismatched MCP package versions, zero mutations and zero secret leakage |
| `sync-ai-config` | `tools/sync_ai_config.py` in isolated fixtures: composing `AGENTS.md` + `adapters/` suffixes (with `{repo}` expansion), read-only `check`/`plan`, gated `apply` requiring `--confirm`, automatic `0700`/`0600` timestamped backups with `SHA256SUMS`, `--target` filtering, symlink refusal, and zero secret leakage |
| `concepts` | every relative link in `concepts/` resolves, every concept is listed in its README, and both project prompts point to the principle docs |
| `runner` | `tools/test.sh`'s own section filter: unknown section exits 2, named sections run only their checks |

Keep `hooks/protect-files.sh` and `hooks/protect_files.py` together. Register the executable shell script for Claude PreToolUse with matcher `Edit|Write|MultiEdit|NotebookEdit`. It runs Python 3 in isolated mode and uses Git for migration history. Run `./tools/test.sh protect-files` to check both suites in temporary directories.

The hook checks the requested and resolved paths case-insensitively. It allows env templates with example, sample, template or dist suffixes, new migrations and generated `*ModelSnapshot.cs` files. Invalid edit events, unresolved loops and runtime failures block with exit 2. This check covers direct edit tools only. Shell commands, reads and writes by other processes require separate controls.

Add a case when you fix a bug in one of these, so it stays fixed.

`test-affected` emits a .NET filter of the form `FullyQualifiedName~.FooTests.`, stricter than the plain `~FooTests`. The dots make it match the whole class name, so `MyFooTests` and `FooTests2` are not pulled in (without a namespace the leading dot is dropped). The test file must declare a class named like the file, or the file is unmapped: otherwise the filter matches nothing and `dotnet test` exits 0 having run no test. Each .NET command also ends in `--logger 'console;verbosity=minimal'`, which pins the default quiet output even when a repo's runsettings raise it. That option is VSTest's: a repo that opts into Microsoft.Testing.Platform would reject it.

## Conventions

- Technical writing in English; user-facing copy in European Portuguese.
- Never state the same rule twice. `dotnet-master/SKILL.md` is the one source for .NET standards.
