# personal-ai-settings

Nuno's AI coding setup, centralized. Skills, agents, rules and project presets in one
place, so a new machine is one clone and a new project is one command.

**This repo is the source of truth.** `install.sh --apply` symlinks it into `~/.claude` —
editing a linked file here changes the live setup, and git sees every change. It only
creates links where nothing exists yet; `python3 tools/manage.py status` shows what is
actually installed. Architecture decisions: [`docs/adr/`](docs/adr/README.md) ·
plan: [`docs/roadmap.md`](docs/roadmap.md).

---

## Layout

```
rules/          tool-agnostic kernel — communication, principles, workflow, review, handoff
claude/         Claude Code adapter extras (model policy)
cursor/         Cursor adapter extras shared across presets (pointer today)
copilot/        Copilot adapter extras shared across presets (pointer today)
skills/         skills I wrote or own outright (dotnet-master, plan-master, travel-partner, ...)
agents/         subagents I wrote (DocsExplorer, plan-* agents used by plan-master)
config/         reference copies of settings.json / settings.local.json
third-party/    manifest of everything installed from upstream — not vendored
presets/        drop-in bundles per stack (native files per tool)
prompts/        one-off prompts that generate or update a project's AGENTS.md
templates/      copy-ready CLAUDE.md / Cursor / Copilot adapters (symlinks to cursor/, copilot/)
AGENTS.md       kernel condensation (Agents.md spec). Tool extras live in adapters.
docs/           architecture decision records (adr/) and the roadmap
tools/          read-only management tooling (manage.py status / doctor / validate)
tests/          isolated unit tests for tools/ and install.sh
.github/        CI: the tests on Linux and Windows
.githooks/      versioned git hooks (cspell gate on staged Markdown)
install.sh      link this repo's skills and agents into ~/.claude (preview by default)
use.sh          drop a preset into a project
```

**Set up a project's agent rules** (alternative to presets):

- [`prompts/`](prompts/README.md) — two prompts that write a project's `AGENTS.md`: `new-project.md` for empty repos, `ongoing-project.md` for repos with existing rules.
- [`templates/`](templates/README.md) — thin per-tool adapters (`CLAUDE.md`, Cursor, Copilot) with copy commands; they only point to `AGENTS.md`.

**Vendored vs referenced.** Only what I authored lives here in full. Third-party skills
and plugins are recorded in `third-party/manifest.json` (desired state) with their
upstream repos — no stale forks to maintain. They are installed and updated with their
native managers: the `skills` CLI (`npx skills …`) for skills, `/plugin` in Claude Code
for plugins. Nothing in this repo writes `~/.agents/.skill-lock.json`
([ADR 0004](docs/adr/0004-third-party-lifecycle.md)). `third-party/skill-lock.json` is
a historical snapshot and is not read by any tooling.

---

## New machine

```sh
git clone <this repo> ~/Projects/personal-ai-settings
cd ~/Projects/personal-ai-settings
python3 tools/manage.py doctor   # prerequisites
./install.sh                     # preview: prints what would happen, changes nothing
./install.sh --apply             # create the missing links
```

`--apply` symlinks each skill in `skills/` and each agent in `agents/` into
`~/.claude` (or `$CLAUDE_CONFIG_DIR`) **only where nothing exists yet**, and sets this
repo's local `core.hooksPath` to `.githooks` if no value is set at any scope. Anything
already there — a real directory, a file, a symlink pointing elsewhere, a dangling
symlink, a redirected `skills/` or `agents/` directory — is reported as a conflict and
left alone; the script exits 1. `--apply` needs `python3` to create links safely
(details: [`tools/README.md`](tools/README.md#legacy-installer)). There is no adoption or replacement yet
([ADR 0003](docs/adr/0003-installation-modes-and-unmanaged-components.md)). It never
touches native lock files and never installs third-party components: install those
with `npx skills` and `/plugin`, guided by `third-party/manifest.json`. `settings.json`
is left alone — see `config/README.md`. The script is POSIX-only (Bash + symlinks).

The hook spellchecks staged Markdown with cspell and blocks the commit on an unknown
word. It uses `npx` when cspell is not installed, and skips itself when neither is
available.

## New project

```sh
./use.sh                                  # list presets
./use.sh dotnet-react ~/Projects/newapp   # drop it in
```

Copies `CLAUDE.md`, `AGENTS.md`, `.claude/`, `.cursor/` and
`.github/copilot-instructions.md` into the target as **real files** — symlinks
are dereferenced, so the project is self-contained and safe to commit. Then fill
in the `<PLACEHOLDERS>` it prints. Refuses if those paths already exist
(`.github/` itself is left alone; only the Copilot file is checked).

| Preset         | For                                       |
| -------------- | ----------------------------------------- |
| `base`         | Any stack. Rules only.                    |
| `dotnet-api`   | Backend-only .NET 10 / Clean Architecture |
| `dotnet-react` | .NET 10 API + React 19 / Vite monorepo    |
| `nextjs-web`   | Next.js App Router + Tailwind/shadcn      |

Presets stay DRY by symlinking into `rules/`, `claude/`, `cursor/`, `copilot/`
and `skills/`. Edit the file once, every preset follows.

---

## Existing projects

`use.sh` is for empty targets. Projects that already have `CLAUDE.md` / `AGENTS.md`
were never installed that way — do not re-run it there (it would refuse, or you
would have to move local edits aside).

When you name a repo, update **additively**:

1. Leave `CLAUDE.md` and `AGENTS.md` alone. Do not overwrite local edits.
2. Copy any missing kernel file (`rules/workflow.md`, and `claude/model-policy.md`
   if the project uses Claude) into the docs tree that project already uses
   (`docs/rules/`, `docs/references/`, …).
3. Add one pointer in the docs hub / `CLAUDE.md` so the new file is loaded.
   Do not paste the file’s contents.
4. If the project already has its own workflow doc, keep it. Point at the kernel
   file for the shared bits; leave local differences (e.g. who commits) in place.
5. Cursor / Copilot / Claude adapters: copy them from [`templates/`](templates/README.md)
   (copy commands there), only if those paths are free. For a project with existing
   rules, run `prompts/ongoing-project.md` first.

---

## Keeping it current

| Change                                       | Do                                                                |
| -------------------------------------------- | ----------------------------------------------------------------- |
| Edit a rule or skill                         | Just edit it here — `~/.claude` is symlinked, `git diff` shows it |
| Install/remove a third-party skill or plugin | Use `npx skills` / `/plugin`, then `python3 third-party/refresh-manifest.py`, commit the diff |
| Check installed state or drift               | `python3 tools/manage.py status` (read-only)                      |
| Validate skills (own checks, freshness)      | `python3 tools/manage.py validate` (read-only; [usage](tools/README.md#validate)) |
| Change settings.json                         | Copy it into `config/` by hand and note why in `config/README.md` |

---

## Conventions

- Rules are stack-agnostic and tool-agnostic; stack standards live in skills;
  tool extras live in the adapter (`claude/`, `cursor/`, `copilot/` — never in
  `rules/` or `AGENTS.md`). Never state the same rule twice.
- One concern per rule file.
- `dotnet-master/SKILL.md` is the single source of truth for .NET standards.
- Technical writing in English; user-facing copy in European Portuguese.
