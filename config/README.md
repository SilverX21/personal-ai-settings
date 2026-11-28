# Config

Reference copies of the Claude Code settings. **`install.sh` never overwrites these**
onto a machine — they hold absolute paths and live plugin state, so merge by hand:

```sh
diff config/settings.json ~/.claude/settings.json
```

## settings.json

| Key | What it does |
|---|---|
| `model` | Default model: `claude-sonnet-5-5` (full ID, per `claude/model-policy.md`) |
| `hooks.PreToolUse` (Bash) | On a grep/find/rg command, if `graphify-out/graph.json` exists, injects a reminder to read the graph report first. No-op without a graph. |
| `statusLine` | Runs `~/.claude/statusline-command.sh`. The script is not in this repo; it lives on the machine. |
| `enabledPlugins` | 19 enabled, 2 disabled (`superpowers`, `supabase`) |
| `extraKnownMarketplaces` | `ui-ux-pro-max-skill`, `i-have-adhd` |
| `effortLevel` | Default reasoning effort: `medium` |

## settings.local.json

Impeccable's design detector: immediate checks after `Edit`/`Write`/`MultiEdit` on UI
files, full deep pass on `Stop`. Both hooks are guarded by a `[ -f … ]` test, so they
no-op when impeccable isn't installed. Also allows the four Notion MCP read tools.

## Machine-specific values

Anything under `/Users/nunoaraujo/` will not port to another machine:

- `settings.local.json` hook commands — impeccable script path

It degrades gracefully: the impeccable hooks test for the file first, so a fresh
machine works before you fix it. `settings.json` holds no absolute paths; the
status line script (`~/.claude/statusline-command.sh`) must exist on the machine.
