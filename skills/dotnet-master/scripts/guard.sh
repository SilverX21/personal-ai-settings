#!/usr/bin/env bash
# PreToolUse hook (matcher: Bash|Read|Edit|Write)
#   - Bash: hard-deny clearly destructive commands; ASK before an EF migration to a remote DB.
#   - Read/Edit/Write: deny touching secret-bearing files.
#
# SCOPE NOTE: this is a SAFETY guard, not a .NET analyzer. It only has an opinion inside
# a .NET project (a *.sln, *.slnx, *.csproj, *.fsproj, *.vbproj, Directory.Build.props or
# global.json in the working directory or any parent); elsewhere it
# exits 0 so other projects are untouched. Inside one, the secret-file check applies to every
# file type, because a leaked .pem is a leaked .pem in any language.
# It analyzes nothing and modifies nothing; it only blocks.
#
# Emits a PreToolUse permissionDecision as JSON, or exits 0 (no opinion → normal flow).
set -uo pipefail

command -v jq >/dev/null 2>&1 || exit 0   # fail open: never break the session

INPUT="$(cat)"
TOOL="$(printf '%s' "$INPUT" | jq -r '.tool_name // empty')"

# Only guard .NET projects: no opinion unless cwd or a parent holds a solution, a project
# file or a .NET root marker. Solution roots often hold only *.slnx, with projects in src/*/.
CWD="$(printf '%s' "$INPUT" | jq -r '.cwd // empty')"
DIR="${CWD:-$PWD}"
IS_DOTNET=0
while :; do
  if compgen -G "$DIR/*.sln" >/dev/null \
     || compgen -G "$DIR/*.slnx" >/dev/null \
     || compgen -G "$DIR/*.csproj" >/dev/null \
     || compgen -G "$DIR/*.fsproj" >/dev/null \
     || compgen -G "$DIR/*.vbproj" >/dev/null \
     || [ -f "$DIR/Directory.Build.props" ] \
     || [ -f "$DIR/global.json" ]; then
    IS_DOTNET=1
    break
  fi
  if [ "$DIR" = "/" ] || [ -z "$DIR" ]; then break; fi
  DIR="$(dirname "$DIR")"
done
[ "$IS_DOTNET" -eq 1 ] || exit 0

deny() { jq -n --arg r "$1" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'; exit 0; }
ask()  { jq -n --arg r "$1" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask", permissionDecisionReason:$r}}'; exit 0; }

# ----------------------------- Customize these -----------------------------
# Connection-string / host hints that mean "not a local dev database".
REMOTE_DB_PATTERN='Production|amazonaws\.com|\.rds\.|database\.azure\.com|neon\.tech|supabase\.co'
# Files that carry real secrets and must never be read or written in-session.
SECRET_PATTERN='(^|/)\.env($|\.local$|\.production$|\.prod$)|\.pem$|\.pfx$|\.p12$|\.key$|(^|/)id_rsa|(^|/)secrets\.json$'
# Templates that only document which variables exist — safe and often necessary to read.
SECRET_ALLOW_PATTERN='\.(example|sample|template|dist)$|(^|/)\.env\.example$'
# rm arguments that wipe a root-ish location: /, /*, a top-level dir (/usr), ~, $HOME, *, ./*, ..
RM_ROOTISH_RE='^(/+|/[^/]+/?|~(/\*?)?|\$\{?HOME\}?(/\*?)?|\*|\./\*|\.\.(/\*?)?)$'
# ---------------------------------------------------------------------------

# Split a command line into simple-command segments, so flags and targets are matched
# within one command. Callers read it via process substitution, not a pipe: a pipe would
# run the loop in a subshell and lose its return value.
segments() { printf '%s\n' "$1" | tr ';|&' '\n'; }

unquote() { local t="${1//\"/}"; printf '%s' "${t//\'/}"; }

# True if any segment runs rm with recursive + force flags (short or long, any order or
# position) on a root-ish target. Relative paths like bin/ or ./obj/ stay allowed.
has_destructive_rm() {
  local seg tok name rm_seen r f root
  local -a toks
  while IFS= read -r seg; do
    read -ra toks <<< "$seg"
    [ ${#toks[@]} -gt 0 ] || continue
    rm_seen=0 r=0 f=0 root=0
    for tok in "${toks[@]}"; do
      if [ "$rm_seen" -eq 0 ]; then
        # \rm and "rm" bypass aliases but still run rm.
        name="$(unquote "$tok")"; name="${name//\\/}"
        [ "${name##*/}" = rm ] && rm_seen=1
        continue
      fi
      case "$tok" in
        --recursive) r=1 ;;
        --force) f=1 ;;
        --*) ;;
        -*) [[ "$tok" == *[rR]* ]] && r=1; [[ "$tok" == *f* ]] && f=1 ;;
        *) [[ "$(unquote "$tok")" =~ $RM_ROOTISH_RE ]] && root=1 ;;
      esac
    done
    [ $((r & f & root)) -eq 1 ] && return 0
  done < <(segments "$1")
  return 1
}

# True if a refspec's destination is main or master (src:dst, +dst, refs/heads/dst).
is_protected_ref() {
  local d
  d="$(unquote "$1")"; d="${d#+}"; d="${d##*:}"; d="${d#refs/heads/}"
  [ "$d" = main ] || [ "$d" = master ]
}

# True if any `git push` segment force-pushes main/master: a force flag anywhere in the
# segment (before or after the refspec), or a + refspec, which forces on its own.
has_protected_force_push() {
  local seg tok stage skip force prot
  local -a toks
  while IFS= read -r seg; do
    read -ra toks <<< "$seg"
    [ ${#toks[@]} -gt 0 ] || continue
    stage=0 skip=0 force=0 prot=0
    for tok in "${toks[@]}"; do
      case "$stage" in
        0) [ "$tok" = git ] && stage=1; continue ;;
        1)  # global options between git and push: -C <dir>, -c <k=v>, --no-pager, ...
          if [ "$skip" -eq 1 ]; then skip=0
          elif [ "$tok" = push ]; then stage=2
          elif [ "$tok" = -C ] || [ "$tok" = -c ]; then skip=1
          elif [[ "$tok" != -* ]]; then stage=0
          fi
          continue ;;
      esac
      case "$tok" in
        --force|--force-with-lease|--force-with-lease=*) force=1 ;;
        --*) ;;
        -*) [[ "$tok" == *f* ]] && force=1 ;;
        +*) is_protected_ref "$tok" && return 0 ;;
        *) is_protected_ref "$tok" && prot=1 ;;
      esac
    done
    [ $((force & prot)) -eq 1 ] && return 0
  done < <(segments "$1")
  return 1
}

case "$TOOL" in
  Bash)
    CMD="$(printf '%s' "$INPUT" | jq -r '.tool_input.command // empty')"
    [ -n "$CMD" ] || exit 0

    # Hard deny — recursive force-delete of a root-ish path.
    if has_destructive_rm "$CMD"; then
      deny "Destructive recursive delete blocked by dotnet-master guard: $CMD"
    fi

    # Hard deny — force-push to a protected branch.
    if has_protected_force_push "$CMD"; then
      deny "Force-push to a protected branch blocked by dotnet-master guard: $CMD"
    fi

    # Hard deny — destructive SQL actually being executed (not merely grepped for).
    if printf '%s' "$CMD" | grep -Eqi '(psql|sqlcmd|mysql|dotnet +ef)[^|;]*(DROP +(TABLE|DATABASE|SCHEMA)|TRUNCATE +TABLE)'; then
      deny "Destructive SQL blocked by dotnet-master guard: $CMD"
    fi

    # Ask — EF Core migration or drop against what looks like a remote/production DB.
    if printf '%s' "$CMD" | grep -Eq 'dotnet +ef +database +(update|drop)'; then
      if printf '%s' "$CMD" | grep -Eq "$REMOTE_DB_PATTERN"; then
        ask "This targets what looks like a production/remote database:"$'\n'"$CMD"$'\n'"Apply it?"
      fi
    fi
    exit 0
    ;;

  Read|Edit|Write)
    FILE="$(printf '%s' "$INPUT" | jq -r '.tool_input.file_path // empty')"
    [ -n "$FILE" ] || exit 0
    # Templates first — .env.example documents variable names, it holds no secrets.
    if printf '%s' "$FILE" | grep -Eq "$SECRET_ALLOW_PATTERN"; then
      exit 0
    fi
    if printf '%s' "$FILE" | grep -Eq "$SECRET_PATTERN"; then
      deny "Blocked access to a secret-bearing file: $FILE — use a secret store (User Secrets locally, a managed vault in prod)."
    fi
    exit 0
    ;;

  *)
    exit 0
    ;;
esac
