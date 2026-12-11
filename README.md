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

## Choose what to install

```sh
./install.sh                    # list everything, what it needs, installed or not
./install.sh plan-master        # install it AND what it requires (shows the plan first)
./install.sh dotnet-master aws-master
./install.sh --remove plan-master
```

Install = a symlink into this repo. Edit a file here and the live setup changes;
`git diff` shows it. The script never overwrites anything: if the destination already
exists (e.g. an older copy in `~/.claude`), it stops, links nothing, and prints the
`diff` command so you can decide.

Status column: `linked` ok · `not-installed` · `other-link` points elsewhere ·
`copy-same` / `copy-differs` a real copy already there. For `copy-differs`, the list and the
conflict message say which side is newer by file mtime (local only, a hint: a fresh clone resets mtimes).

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
| `dotnet-master` (skill) | | its 5 agents (optional): `dotnet-architect`, `-implementer`, `-tester`, `-reviewer`, `-security` |
| each `dotnet-*` agent | `dotnet-master` | the neighbouring agents in the pipeline |

## Add a skill, agent or prompt

1. Skill: `skills/<name>/SKILL.md`. Agent: `agents/<name>.md`. Name = folder/file name.
2. If it needs other items, add `requires:` / `works-with:` (see above).
3. `./install.sh <name>`.

The `dotnet-*` agents live in `skills/dotnet-master/agents/` (it is also a plugin); `agents/dotnet-*.md` are symlinks to them so `install.sh` sees them.

Skills `aws-master` and `azure-master` keep their own `agents/`, `hooks/` and `scripts/`
folders: those are reference material inside the skill, not Claude agents, so they are
not installed separately.

Prompts: [`prompts/`](prompts/README.md). Best practices: [`best-practices/`](best-practices/README.md).
Upstream skills: [`upstream.md`](upstream.md), installed with `npx skills` or `/plugin`.

## Conventions

- Technical writing in English; user-facing copy in European Portuguese.
- Never state the same rule twice. `dotnet-master/SKILL.md` is the one source for .NET standards.
