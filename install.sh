#!/usr/bin/env bash
# Legacy installer, safe mode. Links first-party skills and agents into the Claude
# configuration directory as symlinks to this repo.
#
#   ./install.sh            preview: print what would happen, change nothing
#   ./install.sh --apply    create links that are missing; enable the repo git hooks
#
# It never replaces, moves or removes anything that already exists (real directories,
# files, symlinks pointing elsewhere, dangling symlinks): those are reported as
# conflicts and left alone. It never writes native lock files and never installs
# third-party components; those belong to their native managers (docs/adr/0004).
# Adopting existing installs needs ownership tooling that does not exist yet
# (docs/adr/0003). For a read-only report, run: python3 tools/manage.py status
#
# Exit codes: 0 no conflicts · 1 conflicts reported · 2 usage error (including a
# relative CLAUDE_CONFIG_DIR).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"

# Prints the header from line 2 through the `--apply` usage line, so editing the
# header text does not break --help.
usage() { sed -n '2,/^#   \.\/install\.sh --apply/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

APPLY=0
case "$#:${1:-}" in
  0:) ;;
  1:--apply) APPLY=1 ;;
  1:-h|1:--help) usage; exit 0 ;;
  1:--link-only)
    echo "install.sh: --link-only was removed. Third-party installs are no longer performed," >&2
    echo "so plain './install.sh' (preview) or './install.sh --apply' already skip the network." >&2
    exit 2 ;;
  *) usage >&2; exit 2 ;;
esac

# A relative value would resolve against the cwd, and tools/manage.py ignores it, so the
# two would disagree about the target. Fail fast instead of guessing.
case "$CLAUDE" in
  /*) ;;
  *) echo "install.sh: CLAUDE_CONFIG_DIR must be an absolute path (got '$CLAUDE')." >&2; exit 2 ;;
esac

info()     { printf '  %-9s %s\n' "$1" "$2"; }
CONFLICTS=0
conflict() { CONFLICTS=$((CONFLICTS + 1)); printf '  %-9s %s  (%s)\n' "conflict" "$1" "$2"; }

# Link src -> dest only when nothing exists at dest. Anything already there is reported.
link() {
  local src="${1%/}" dest="$2" current
  if [ -L "$dest" ]; then
    current="$(readlink "$dest")"
    # Earlier versions of this script linked "<src>/" with a trailing slash.
    if [ "${current%/}" = "$src" ]; then info "ok" "$dest"; return; fi
    if [ -e "$dest" ]; then conflict "$dest" "symlink points elsewhere: $current"
    else conflict "$dest" "dangling symlink: $current"; fi
    return
  fi
  if [ -d "$dest" ]; then conflict "$dest" "existing directory, not replaced"; return; fi
  if [ -e "$dest" ]; then conflict "$dest" "existing file, not replaced"; return; fi

  if [ "$APPLY" -eq 0 ]; then info "would link" "$dest"; return; fi
  mkdir -p "$(dirname "$dest")"
  # Re-check right before linking: `ln -s src dir` would create a link INSIDE dir.
  if [ -e "$dest" ] || [ -L "$dest" ]; then conflict "$dest" "appeared during run, not replaced"; return; fi
  ln -s "$src" "$dest"
  info "linked" "$dest"
}

if [ "$APPLY" -eq 1 ]; then echo "==> Applying (only missing links are created)"
else echo "==> Preview only — nothing will change. Re-run with --apply to create missing links."; fi

echo "==> First-party skills -> $CLAUDE/skills"
for skill in "$REPO"/skills/*/; do
  [ -d "$skill" ] || continue
  link "$skill" "$CLAUDE/skills/$(basename "$skill")"
done

echo "==> First-party agents -> $CLAUDE/agents"
for agent in "$REPO"/agents/*.md; do
  [ -f "$agent" ] || continue
  link "$agent" "$CLAUDE/agents/$(basename "$agent")"
done

echo "==> Repo git hooks"
if [ -d "$REPO/.git" ]; then
  hooks="$(git -C "$REPO" config --get core.hooksPath || true)"
  if [ "$hooks" = ".githooks" ]; then info "ok" "core.hooksPath -> .githooks"
  elif [ -n "$hooks" ]; then conflict "core.hooksPath" "already set to '$hooks', not changed"
  elif [ "$APPLY" -eq 1 ]; then git -C "$REPO" config core.hooksPath .githooks; info "set" "core.hooksPath -> .githooks"
  else info "would set" "core.hooksPath -> .githooks"; fi
else
  info "skipped" "not a git checkout"
fi

cat <<EOF

==> Not done by this script (deliberately)

  third-party    Skills: use the native skills CLI (npx skills ...). Plugins: use
                 /plugin in Claude Code. Desired state: third-party/manifest.json.
                 This script never writes ~/.agents/.skill-lock.json.
  settings.json  Never written. Compare by hand: diff config/settings.json "$CLAUDE/settings.json"
  conflicts      Never resolved automatically. Inspect with: python3 tools/manage.py status

EOF

if [ "$CONFLICTS" -gt 0 ]; then
  echo "$CONFLICTS conflict(s) reported; nothing was replaced."
  exit 1
fi
echo "Done."
