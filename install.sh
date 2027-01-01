#!/usr/bin/env bash
# Link skills and agents from this repo into ~/.claude (or $CLAUDE_CONFIG_DIR),
# with --antigravity into ~/.gemini/config (or $ANTIGRAVITY_CONFIG_DIR),
# or with --opencode into ~/.config/opencode (or $OPENCODE_CONFIG_DIR).
#
#   ./install.sh                  list everything: type, links, status
#   ./install.sh NAME [NAME...]   install them plus everything they `requires:`
#   ./install.sh --all            install every skill and agent
#   ./install.sh --remove NAME... remove links this script made (never real files)
#   ./install.sh --antigravity [NAME... | --all | --remove NAME...]   same, for Antigravity
#   ./install.sh --opencode    [NAME... | --all | --remove NAME...]   same, for OpenCode
#
# Links are declared in each file's frontmatter, one line each, comma separated:
#   requires:   installed together with it (resolved recursively)
#   works-with: related, shown but not installed
# Installing = a symlink into this repo, so editing here changes the live setup.
# Agents in Copilot format (model: [list], tools: [vscode, ...]) are converted to Claude
# Code format by tools/claude-agent.py into .build/agents/; the link points there.
# Re-run ./install.sh after editing such an agent to refresh the converted copy.
# Existing files are never overwritten: any conflict stops everything, nothing is linked.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL=claude
case "${1:-}" in --antigravity|--opencode) TOOL="${1#--}"; shift;; esac
case "$TOOL" in
  antigravity) DEST="${ANTIGRAVITY_CONFIG_DIR:-$HOME/.gemini/config}"; CMD="./install.sh --antigravity";;
  opencode)    DEST="${OPENCODE_CONFIG_DIR:-$HOME/.config/opencode}"; CMD="./install.sh --opencode";;
  *)           DEST="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"; CMD="./install.sh";;
esac

# --- repo layout -----------------------------------------------------------------
# skills/<name>/  ->  $DEST/skills/<name>
# agents/<name>.md -> $DEST/agents/<name>.md
# Antigravity: same for skills; agents/<name>.md -> $DEST/agents/<name>/ (holds agent.md)
# OpenCode: same paths as Claude Code, linked to the converted copy in .build/opencode
src_of() {
  if [ -d "$REPO/skills/$1" ]; then echo "$REPO/skills/$1"
  elif [ -f "$REPO/agents/$1.md" ]; then echo "$REPO/agents/$1.md"
  else return 1; fi
}
# Agents that need conversion get a generated copy in .build/agents; the others link to the source.
# python3 is optional: without it, or if conversion fails, agents link to their sources
# (Claude Code then ignores Copilot-style model/tools) and install still works.
BUILD_FAILED=""   # Antigravity and OpenCode: install() refuses agents, everything else still works
build_agents() {
  if [ "$TOOL" != claude ]; then
    local skill_dirs=()
    [ "$TOOL" != opencode ] || skill_dirs=("$DEST/skills" "$REPO/skills")
    # No fallback to the sources: they cannot load an unconverted agent.
    python3 -I "$REPO/tools/$TOOL-agent.py" "$REPO/agents" "$REPO/.build/$TOOL" ${skill_dirs[@]+"${skill_dirs[@]}"} ||
      { BUILD_FAILED=1; echo "warning: agent conversion for $TOOL failed, see the message above; installed agents keep their previous tools and permissions" >&2; }
  elif ! command -v python3 >/dev/null 2>&1; then
    rm -rf "$REPO/.build/agents"
    echo "warning: python3 not found, agents are linked unconverted (model/tools ignored by Claude Code)" >&2
  elif ! python3 -I "$REPO/tools/claude-agent.py" "$REPO/agents" "$REPO/.build/agents"; then
    rm -rf "$REPO/.build/agents"
    echo "warning: agent conversion failed, agents are linked unconverted" >&2
  fi
}
target_of() { # <name> <src>: what the installed link should point to
  if [ "$(kind_of "$2")" = agent ] && [ "$TOOL" = antigravity ]; then echo "$REPO/.build/antigravity/$1"
  elif [ "$(kind_of "$2")" = agent ] && [ "$TOOL" = opencode ]; then echo "$REPO/.build/opencode/$1.md"
  elif [ "$(kind_of "$2")" = agent ] && [ -f "$REPO/.build/agents/$1.md" ]; then echo "$REPO/.build/agents/$1.md"
  else echo "$2"; fi
}
kind_of() { case "$1" in "$REPO"/skills/*) echo skill;; *) echo agent;; esac; }
dst_of() {
  case "$(kind_of "$2")" in
    skill) echo "$DEST/skills/$1";;
    agent) if [ "$TOOL" = antigravity ]; then echo "$DEST/agents/$1"; else echo "$DEST/agents/$1.md"; fi;;
  esac
}
frontmatter() {
  local f="$1"; [ -d "$f" ] && f="$f/SKILL.md"
  awk '{sub(/\r$/, "")} NR==1 && $0!="---" {exit} NR>1 && $0=="---" {exit} NR>1' "$f"
}
# links <src> <key> -> space separated names
# Strips inline `# comments` and both quote styles, which YAML allows and README examples use.
links() { frontmatter "$1" | sed -n "s/^[[:space:]]*$2:[[:space:]]*//p" | head -1 | sed 's/[[:space:]]*#.*//' | tr -d "\"'" | tr ',' ' ' | tr -s ' ' | sed 's/^ //;s/ $//'; }
# Only real items: skills/<name>/SKILL.md and agents/<name>.md. Stray files are ignored.
all_names() {
  local f
  for f in "$REPO"/skills/*/SKILL.md; do [ -e "$f" ] && basename "$(dirname "$f")"; done
  for f in "$REPO"/agents/*.md; do [ -e "$f" ] || continue; f="$(basename "$f" .md)"; [ "$f" = README ] || echo "$f"; done
  return 0
}
# A skill and an agent must not share a name: src_of could only ever reach the skill.
check_unique() {
  local dup; dup="$(all_names | sort | uniq -d)"
  [ -z "$dup" ] || { echo "error: name used by both a skill and an agent: $dup" >&2; exit 1; }
}

# What a real (non-link) entry at the destination is compared with. Antigravity agents are
# folders, and OpenCode needs the converted file, so only the converted copy can match.
ref_of() { if [ "$TOOL" != claude ]; then target_of "$1" "$2"; else echo "$2"; fi; }

# --- status of one item in $DEST -----------------------------------------------
status_of() { # <name>  -> not-installed | linked | old-link | other-link | copy-same | copy-differs
  local src dst tgt; src="$(src_of "$1")"; dst="$(dst_of "$1" "$src")"; tgt="$(target_of "$1" "$src")"
  if [ -L "$dst" ]; then
    if [ "$dst" -ef "$tgt" ]; then echo linked
    elif [ "$dst" -ef "$src" ]; then echo old-link   # our own link, now needs the converted copy
    else echo other-link; fi
  elif [ -e "$dst" ]; then
    if diff -rq "$(ref_of "$1" "$src")" "$dst" >/dev/null 2>&1; then echo copy-same; else echo copy-differs; fi
  else echo not-installed; fi
}

# Which side of a differing copy was touched last? Local mtimes only, no network.
# A hint, not proof: a fresh clone or copy resets mtimes.
# -L: agents/dotnet-*.md are symlinks; without it find sees a link, not a file, and returns nothing.
newest() { find -L "$1" -type f -exec stat -f %m {} + 2>/dev/null | sort -n | tail -1; }
newer_side() { # <src> <dst> -> "repo is newer" | "installed copy is newer" | "same age"
  local a b; a="$(newest "$1")"; b="$(newest "$2")"; a="${a:-0}"; b="${b:-0}"
  if [ "$a" -gt "$b" ]; then echo "repo is newer"
  elif [ "$b" -gt "$a" ]; then echo "installed copy is newer"
  else echo "same age"; fi
}

# --- list ------------------------------------------------------------------------
list() {
  printf '%-18s %-6s %-46s %-14s %s\n' NAME TYPE REQUIRES WORKS-WITH STATUS
  local n s st updates=""
  for n in $(all_names); do
    s="$(src_of "$n")"; st="$(status_of "$n")"
    printf '%-18s %-6s %-46s %-14s %s\n' "$n" "$(kind_of "$s")" "$(links "$s" requires | tr ' ' ,)" \
      "$(links "$s" works-with | tr ' ' ,)" "$st"
    [ "$st" = copy-differs ] && updates="$updates  $n: $(newer_side "$s" "$(dst_of "$n" "$s")")"$'\n'
  done
  if [ -n "$updates" ]; then
    printf '\ncopies that differ from the repo (by file mtime):\n%s' "$updates"
  fi
  cat <<EOF

target: $DEST
status: not-installed | linked (ok) | old-link (ours, re-run install to point at the converted copy) |
        other-link (points elsewhere) | copy-same (real copy, identical) | copy-differs (real copy, outdated or edited)
EOF
}

# --- install ---------------------------------------------------------------------
PLAN=""   # lines "name|why", dependencies resolved depth-first, each name once
SEEN=" "
collect() { # <name> <why>
  case "$SEEN" in *" $1 "*) return;; esac   # marks before recursing, so cycles end
  local src; src="$(src_of "$1")" || { echo "unknown item: $1 ($2)" >&2; exit 1; }
  SEEN="$SEEN$1 "
  PLAN="$PLAN$1|$2"$'\n'
  local r; for r in $(links "$src" requires); do collect "$r" "required by $1"; done
}

install() {
  local n why line src dst st conflicts="" count=0
  for n in "$@"; do collect "$n" "you asked"; done
  if [ -n "$BUILD_FAILED" ]; then
    for n in $SEEN; do
      [ "$(kind_of "$(src_of "$n")")" = skill ] ||
        { echo "error: agents cannot be installed until the conversion works. Nothing was linked." >&2; exit 1; }
    done
  fi

  echo "plan (target: $DEST)"
  while IFS='|' read -r n why; do
    [ -n "$n" ] || continue
    src="$(src_of "$n")"; dst="$(dst_of "$n" "$src")"; st="$(status_of "$n")"
    printf '  %-18s %-6s %-22s %s\n' "$n" "$(kind_of "$src")" "$why" "$st"
    case "$st" in
      not-installed|linked|old-link) ;;
      *) conflicts="$conflicts$n|$src|$dst|$st"$'\n';;
    esac
  done <<< "$PLAN"

  if [ -n "$conflicts" ]; then
    echo; echo "STOP: something already exists at the destination. Nothing was linked." >&2
    while IFS='|' read -r n src dst st; do
      [ -n "$n" ] || continue
      echo "  $n [$st] $dst" >&2
      case "$st" in
        copy-differs) echo "    $(newer_side "$src" "$dst") (by file mtime)" >&2
                      echo "    see the difference:  diff -r \"$(ref_of "$n" "$src")\" \"$dst\"" >&2;;
        other-link)   echo "    it is a link to:     $(readlink "$dst")$([ -e "$dst" ] || echo " (missing target)")" >&2
                      echo "    remove the link:     rm \"$dst\"" >&2;;
      esac
      echo "    to replace it, move or delete it yourself, then run again." >&2
    done <<< "$conflicts"
    exit 1
  fi

  while IFS='|' read -r n why; do
    [ -n "$n" ] || continue
    src="$(src_of "$n")"; dst="$(dst_of "$n" "$src")"
    st="$(status_of "$n")"
    [ "$st" = linked ] && continue
    [ "$st" = old-link ] && rm "$dst"
    mkdir -p "$(dirname "$dst")"
    ln -s "$(target_of "$n" "$src")" "$dst"; count=$((count + 1))
  done <<< "$PLAN"
  echo; echo "linked $count new item(s)."

  # Related items that were not part of the install.
  while IFS='|' read -r n why; do
    [ -n "$n" ] || continue
    local w; for w in $(links "$(src_of "$n")" works-with); do
      case "$SEEN" in *" $w "*) continue;; esac
      if src_of "$w" >/dev/null; then echo "  note: $n works with $w (not installed: $CMD $w)"
      else echo "  note: $n works with $w (upstream skill, not in this repo: see upstream.md)"; fi
    done
  done <<< "$PLAN"
}

# --- remove ----------------------------------------------------------------------
remove() {
  local n src dst tgt
  for n in "$@"; do src_of "$n" >/dev/null || { echo "unknown item: $n. Nothing removed." >&2; exit 1; }; done
  for n in "$@"; do
    src="$(src_of "$n")"
    dst="$(dst_of "$n" "$src")"
    tgt="$(target_of "$n" "$src")"
    # Same test as status_of (-ef), so relative links and links via another path to the repo
    # count as ours; the readlink prefix still catches dangling links into .build/agents.
    if [ -L "$dst" ] && { [ "$dst" -ef "$tgt" ] || [ "$dst" -ef "$src" ] || [[ "$(readlink "$dst")" == "$REPO"/* ]]; }; then
      rm "$dst"; echo "removed $dst"
    elif [ -e "$dst" ] || [ -L "$dst" ]; then
      echo "skipped $n: $dst is not a link into this repo; remove it yourself." >&2
    else
      echo "skipped $n: not installed."
    fi
  done
  # Warn about installed items that still need what was removed.
  local m r
  for m in $(all_names); do
    [ "$(status_of "$m")" = linked ] || continue
    for r in $(links "$(src_of "$m")" requires); do
      for n in "$@"; do [ "$r" = "$n" ] && echo "warning: $m is still installed and requires $n"; done
    done
  done
  return 0
}

check_unique
build_agents
case "${1:-}" in
  "")        list;;
  -h|--help) sed -n '2,/^# Existing files/p' "$0" | sed 's/^# \{0,1\}//';;
  --remove)  shift; [ $# -gt 0 ] || { echo "usage: ./install.sh --remove NAME..." >&2; exit 2; }; remove "$@";;
  --all)     [ $# -eq 1 ] || { echo "usage: $CMD --all" >&2; exit 2; }; install $(all_names);;
  -*)        echo "unknown option: $1 (try --help)" >&2; exit 2;;
  *)         install "$@";;
esac
