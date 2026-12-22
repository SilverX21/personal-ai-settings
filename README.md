# personal-ai-settings

One repo for my AI things: skills, agents, prompts and best practices.
Claude Code only. No other tooling.

```
skills/           skills I wrote (one folder each, SKILL.md inside)
agents/           subagents I wrote (one .md each)
prompts/          prompts that write a project's AGENTS.md
best-practices/   rules for working with AI, tool-agnostic
upstream.md       third-party skills I use (not stored here)
install.sh        link chosen skills/agents into ~/.claude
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

Prompts: [`prompts/`](prompts/README.md). Best practices: [`best-practices/`](best-practices/README.md).
Upstream skills: [`upstream.md`](upstream.md), installed with `npx skills` or `/plugin`.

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
| `tools/validate_skills.py` | the generic check for skills without their own validator (`test-affected`, `fix-finding`, `ado-deliver`): frontmatter name equals the folder, a description, every `scripts/...` path exists, and a bad skill is rejected |
| `test-affected` | `map_tests.py`: runner per file from marker files, spec/test mapping for Nx, vitest, jest, .NET and pytest, lockfile to package manager, unmapped files, never a project-wide or `affected` command, shell-safe quoting, closest same-named test (or unmapped when tied), `.sln`/`.slnx`, `--from-git` with non-ASCII names |
| `findings` | `fix-finding`'s `findings.py`: columns by header name, escaped and backticked pipes, open vs closed Status, one-cell `set-status` (other bytes, CRLF and a symlink kept), duplicate or unknown ids and a missing Status column fail without touching the file |
| `ado-remote` | `ado-deliver`'s `ado_remote.py`: every Azure DevOps URL form parses to one org/project/repo, non-Azure remotes and names with shell characters fail, work item from branch name or commit text (not dates or versions), validated work item id and type, branch slug, Conventional Commit message |
| `patch-benai-mods` | `tools/patch-benai-mods.sh` on made-up mod files: renames only the `/handoff` command (not the mod name or panel ids), a second run changes nothing, an unknown version or missing folder fails and patches nothing |
| `protect-files` | Direct edits to secret env files, lockfiles, Terraform state and migrations in Git HEAD. Covers path aliases, malformed events, missing runtime, templates, staged additions and EF Core snapshots. |
| `runner` | `tools/test.sh`'s own section filter: unknown section exits 2, named sections run only their checks |

Keep `hooks/protect-files.sh` and `hooks/protect_files.py` together. Register the executable shell script for Claude PreToolUse with matcher `Edit|Write|MultiEdit|NotebookEdit`. It runs Python 3 in isolated mode and uses Git for migration history. Run `./tools/test.sh protect-files` to check both suites in temporary directories.

The hook checks the requested and resolved paths case-insensitively. It allows env templates with example, sample, template or dist suffixes, new migrations and generated `*ModelSnapshot.cs` files. Invalid edit events, unresolved loops and runtime failures block with exit 2. This check covers direct edit tools only. Shell commands, reads and writes by other processes require separate controls.

Add a case when you fix a bug in one of these, so it stays fixed.

`test-affected` emits a .NET filter of the form `FullyQualifiedName~.FooTests.`, stricter than the plain `~FooTests`. The dots make it match the whole class name, so `MyFooTests` and `FooTests2` are not pulled in (without a namespace the leading dot is dropped). The test file must declare a class named like the file, or the file is unmapped: otherwise the filter matches nothing and `dotnet test` exits 0 having run no test. Each .NET command also ends in `--logger 'console;verbosity=minimal'`, which pins the default quiet output even when a repo's runsettings raise it. That option is VSTest's: a repo that opts into Microsoft.Testing.Platform would reject it.

## Conventions

- Technical writing in English; user-facing copy in European Portuguese.
- Never state the same rule twice. `dotnet-master/SKILL.md` is the one source for .NET standards.
