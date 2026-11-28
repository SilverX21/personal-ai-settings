#!/usr/bin/env bash
# Legacy installer, safe mode. Links first-party skills and agents into the Claude
# configuration directory as symlinks to this repo.
#
#   ./install.sh            preview: print what would happen, change nothing
#   ./install.sh --apply    create links that are missing; set this repo's core.hooksPath
#
# It never replaces, moves or removes anything that already exists (real directories,
# files, symlinks pointing elsewhere, dangling symlinks): those are reported as
# conflicts and left alone. It never writes native lock files and never installs
# third-party components; those belong to their native managers (docs/adr/0004).
# Adopting existing installs needs ownership tooling that does not exist yet
# (docs/adr/0003). For a read-only report, run: python3 tools/manage.py status
#
# Filesystem trust (see tools/README.md, "Legacy installer"):
# - The configuration root ($CLAUDE_CONFIG_DIR, else ~/.claude) and its ancestors are
#   trusted as given, symlinks and platform aliases included.
# - skills/ and agents/ below the root must be real directories. A symlink, dangling
#   link or file there is reported and that section is skipped.
# - --apply creates each link with symlinkat(2) inside the parent opened with
#   O_NOFOLLOW, through `python3 -I -S`. It fails if anything appears at the name or
#   the parent is swapped. Without a usable python3, --apply stops before any change.
#
# Side effect of --apply: sets core.hooksPath=.githooks in this repo's own .git/config,
# only when no value is set at any scope. Existing values are reported, never changed.
#
# Exit codes: 0 no problems · 1 conflicts or errors reported · 2 usage error (including
# a relative CLAUDE_CONFIG_DIR, or --apply without a usable python3).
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

# `ln -s src dest` links INSIDE dest when dest is a directory, and no portable ln flag
# prevents that (BSD ln has no -T), so a check-then-ln always leaves a race. symlink(2)
# never does: it fails if anything exists at the name. The parent is opened with
# O_NOFOLLOW so a parent swapped for a symlink is refused, not followed.
# Exit: 0 created · 3 name exists · 4 parent not a plain directory · 5 other error.
IFS= read -r -d '' LINK_HELPER <<'PY' || true
import errno, os, sys
src, parent, name = sys.argv[1:4]
try:
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
except OSError as exc:
    print(exc.strerror, file=sys.stderr)
    sys.exit(4 if exc.errno in (errno.ELOOP, errno.ENOTDIR, errno.ENOENT) else 5)
try:
    os.symlink(src, name, dir_fd=fd)
except FileExistsError:
    sys.exit(3)
except OSError as exc:
    print(exc.strerror, file=sys.stderr)
    sys.exit(5)
finally:
    os.close(fd)
PY
PYTHON=""
if [ "$APPLY" -eq 1 ]; then
  PROBE='import os, sys; sys.exit(0 if os.symlink in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW") else 1)'
  if ! PYTHON="$(command -v python3)" || ! "$PYTHON" -I -S -c "$PROBE" >/dev/null 2>&1; then
    echo "install.sh: --apply needs python3 with symlinkat and O_NOFOLLOW to create links safely." >&2
    echo "Nothing was changed. Preview (./install.sh) works without it." >&2
    exit 2
  fi
fi

info()    { printf '  %-12s %s\n' "$1" "$2"; }
PROBLEMS=0
problem() { PROBLEMS=$((PROBLEMS + 1)); printf '  %-12s %s  (%s)\n' "$1" "$2" "$3"; }
conflict() { problem "conflict" "$1" "$2"; }

# The root is trusted as given; follows links on purpose (dotfiles, /var on macOS).
root_ready() {
  if [ -d "$CLAUDE" ]; then return 0; fi
  if [ -L "$CLAUDE" ]; then conflict "$CLAUDE" "dangling symlink; nothing linked"; return 1; fi
  if [ -e "$CLAUDE" ]; then conflict "$CLAUDE" "not a directory; nothing linked"; return 1; fi
  if [ "$APPLY" -eq 0 ]; then info "would create" "$CLAUDE"; return 0; fi
  local err
  if ! err="$(mkdir -p "$CLAUDE" 2>&1)"; then conflict "$CLAUDE" "could not create: $err"; return 1; fi
  info "created" "$CLAUDE"
}

# skills/ and agents/ below the root must be real directories, never redirected.
section_ready() {
  local dir="$1" err
  if [ -L "$dir" ]; then
    if [ -e "$dir" ]; then conflict "$dir" "symlinked directory (unexpected redirection); section skipped"
    else conflict "$dir" "dangling symlink; section skipped"; fi
    return 1
  fi
  if [ -d "$dir" ]; then return 0; fi
  if [ -e "$dir" ]; then conflict "$dir" "not a directory; section skipped"; return 1; fi
  if [ "$APPLY" -eq 0 ]; then info "would create" "$dir"; return 0; fi
  # Plain mkdir: fails if anything appeared meanwhile, instead of reusing it.
  if ! err="$(mkdir "$dir" 2>&1)"; then conflict "$dir" "could not create: $err; section skipped"; return 1; fi
  info "created" "$dir"
}

# Link src -> dest only when nothing exists at dest. Anything already there is reported.
link() {
  local src="${1%/}" dest="$2" current err rc=0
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
  err="$("$PYTHON" -I -S -c "$LINK_HELPER" "$src" "$(dirname "$dest")" "$(basename "$dest")" 2>&1)" || rc=$?
  case "$rc" in
    0) info "linked" "$dest" ;;
    3) conflict "$dest" "appeared during run, not replaced" ;;
    4) conflict "$dest" "parent directory changed during run ($err); not linked" ;;
    *) problem "error" "$dest" "could not create link: ${err:-exit $rc}" ;;
  esac
}

if [ "$APPLY" -eq 1 ]; then echo "==> Applying (only missing links are created)"
else echo "==> Preview only — nothing will change. Re-run with --apply to create missing links."; fi

ROOT_OK=0
root_ready && ROOT_OK=1

echo "==> First-party skills -> $CLAUDE/skills"
if [ "$ROOT_OK" -eq 1 ] && section_ready "$CLAUDE/skills"; then
  for skill in "$REPO"/skills/*/; do
    [ -d "$skill" ] || continue
    link "$skill" "$CLAUDE/skills/$(basename "$skill")"
  done
fi

echo "==> First-party agents -> $CLAUDE/agents"
if [ "$ROOT_OK" -eq 1 ] && section_ready "$CLAUDE/agents"; then
  for agent in "$REPO"/agents/*.md; do
    [ -f "$agent" ] || continue
    link "$agent" "$CLAUDE/agents/$(basename "$agent")"
  done
fi

# Only this checkout's own config: inherited variables that redirect git to another
# repository or config file are dropped (GIT_CONFIG redirects `git config` writes).
repo_git() (
  unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_CONFIG GIT_INDEX_FILE
  exec git -C "$REPO" "$@"
)

hooks_path() {
  local out rc=0 effective
  if [ ! -d "$REPO/.git" ]; then info "skipped" "no .git directory (not a plain checkout); core.hooksPath not checked"; return; fi
  if ! command -v git >/dev/null 2>&1; then problem "error" "core.hooksPath" "git not found on PATH; not checked"; return; fi
  # Exit 1 means "not set"; anything else is a real failure (e.g. an invalid config file).
  out="$(repo_git config --local --get core.hooksPath 2>&1)" || rc=$?
  if [ "$rc" -gt 1 ]; then problem "error" "core.hooksPath" "could not read this repo's git config: $out"; return; fi
  [ "$rc" -eq 0 ] || out=""
  if [ "$out" = ".githooks" ]; then info "ok" "core.hooksPath -> .githooks"; return; fi
  if [ -n "$out" ]; then conflict "core.hooksPath" "already set to '$out', not changed"; return; fi
  effective="$(repo_git config --get core.hooksPath 2>/dev/null)" || effective=""
  if [ "$effective" = ".githooks" ]; then info "ok" "core.hooksPath -> .githooks (global or system config)"; return; fi
  if [ -n "$effective" ]; then
    conflict "core.hooksPath" "set to '$effective' outside this repo's local config; a local value would override it, so it was not set"
    return
  fi
  if [ "$APPLY" -eq 0 ]; then info "would set" "core.hooksPath -> .githooks (this repo's .git/config)"; return; fi
  rc=0
  out="$(repo_git config --local core.hooksPath .githooks 2>&1)" || rc=$?
  if [ "$rc" -ne 0 ]; then problem "error" "core.hooksPath" "could not set: $out"; return; fi
  info "set" "core.hooksPath -> .githooks (this repo's .git/config)"
}

echo "==> Repo git hooks"
hooks_path

cat <<EOF

==> Not done by this script (deliberately)

  third-party    Skills: use the native skills CLI (npx skills ...). Plugins: use
                 /plugin in Claude Code. Desired state: third-party/manifest.json.
                 This script never writes ~/.agents/.skill-lock.json.
  settings.json  Never written. Compare by hand: diff config/settings.json "$CLAUDE/settings.json"
  conflicts      Never resolved automatically. Inspect with: python3 tools/manage.py status

EOF

if [ "$PROBLEMS" -gt 0 ]; then
  echo "$PROBLEMS problem(s) reported; nothing was replaced."
  exit 1
fi
echo "Done."
