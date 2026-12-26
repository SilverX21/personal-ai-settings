#!/usr/bin/env bash
# Re-apply my local changes to Ben AI's mods (see upstream.md, "Ben AI mods").
# The mods aren't stored in this repo: they come from a zip and have no license.
#
#   ./tools/patch-benai-mods.sh            patch the unzipped mods and their installed copy
#   ./tools/patch-benai-mods.sh DIR...     patch these handoff mod folders instead
#
# Change: the handoff mod's /handoff command becomes /handoff-now, so it no longer clashes
# with the handoff skill in ~/.claude/skills. /refresh, the panel and cache-clock's
# "Hand off" button are unchanged.
# Safe to re-run. If a folder doesn't look like the version this was written for
# (handoff 0.2.0), nothing is patched anywhere. Re-unzipping the mods undoes the change.
# Run /reload-plugins in open chats afterwards.
set -euo pipefail

NEW_NAME="handoff-now"
CLAUDE="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"

if [ $# -gt 0 ]; then
  dirs=("$@")
else
  dirs=("$CLAUDE/benai-mods/plugins/handoff")
  for d in "$CLAUDE"/plugins/cache/benai-mods/handoff/*/; do [ -d "$d" ] && dirs+=("${d%/}"); done
fi

REGISTER_OLD="name: 'handoff', description:"
REGISTER_NEW="name: '$NEW_NAME', description:"
HANDLER_OLD="{ command: 'handoff' }"
HANDLER_NEW="{ command: '$NEW_NAME' }"

count() { grep -cF -- "$1" "$2" || true; }

# Check every folder before changing any, so a half-patched setup can't happen.
todo=()
for d in "${dirs[@]}"; do
  f="$d/hooks/register.tsx"
  [ -f "$f" ] || { echo "error: $f not found" >&2; exit 1; }
  if [ "$(count "$REGISTER_NEW" "$f")" = 1 ] && [ "$(count "$HANDLER_NEW" "$f")" = 1 ]; then
    echo "already patched: $d"
  elif [ "$(count "$REGISTER_OLD" "$f")" = 1 ] && [ "$(count "$HANDLER_OLD" "$f")" = 1 ]; then
    todo+=("$f")
  else
    echo "error: $d doesn't match handoff 0.2.0; nothing was patched. Rename the command by hand." >&2
    exit 1
  fi
done

for f in ${todo[@]+"${todo[@]}"}; do
  # -i.bak works on both BSD (macOS) and GNU sed.
  sed -i.bak -e "s/$REGISTER_OLD/$REGISTER_NEW/" -e "s/$HANDLER_OLD/$HANDLER_NEW/" "$f"
  rm -f "$f.bak"
  echo "patched: ${f%/hooks/register.tsx} (/handoff -> /$NEW_NAME)"
done
