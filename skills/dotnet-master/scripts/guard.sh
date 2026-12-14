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

# True if any segment runs a recursive rm (short or long flag, any order or position) on a
# root-ish target. -f is not required: without a TTY, as in an agent session, rm -r does not
# prompt, and BSD/macOS rm has no --preserve-root. Relative paths like bin/ or ./obj/ stay allowed.
# rm counts only where it runs as a command: first word, after VAR=val, after a wrapper that
# runs its arguments (sudo, xargs, env, bash -c, then, ...), or after find -exec. So
# `git rm -r *` and `echo rm -r ~` are not rm runs.
has_destructive_rm() {
  local seg tok name rm_seen r root incmd skipnext vals
  local -a toks
  while IFS= read -r seg; do
    read -ra toks <<< "$seg"
    [ ${#toks[@]} -gt 0 ] || continue
    rm_seen=0 r=0 root=0 incmd=1 skipnext=0 vals=""
    for tok in "${toks[@]}"; do
      if [ "$rm_seen" -eq 1 ]; then
        case "$tok" in
          --recursive) r=1 ;;
          --*) ;;
          -*) [[ "$tok" == *[rR]* ]] && r=1 ;;
          *) name="$(unquote "$tok")"; [[ "${name%)}" =~ $RM_ROOTISH_RE ]] && root=1 ;;
        esac
        continue
      fi
      # \rm, "rm" and (rm bypass aliases or open a subshell but still run rm.
      name="$(unquote "$tok")"; name="${name//\\/}"; name="${name#(}"; name="${name#\{}"
      if [ "$incmd" -eq 0 ]; then
        case "$name" in -exec|-execdir|-ok|-okdir) incmd=1 vals="" ;; esac
        continue
      fi
      if [ "$skipnext" -eq 1 ]; then skipnext=0; continue; fi
      [ -n "$name" ] || continue                       # a lone ( or {
      [[ "$name" == [A-Za-z_]*=* ]] && continue        # VAR=value prefix
      if [ -n "$vals" ] && [[ "$name" == -* ]]; then   # a wrapper's own option
        [[ "$vals" == *" $name "* ]] && skipnext=1
        continue
      fi
      # Wrappers, each with its options that take a separate value.
      case "$name" in
        sudo|doas) vals=' -u -g -C -h -p -U -r -t -D -R ' ;;
        xargs) vals=' -I -n -P -L -s -E -d -a ' ;;
        env) vals=' -u -C -S ' ;;
        nice) vals=' -n ' ;;
        exec) vals=' -a ' ;;
        sh|bash|zsh|dash|ksh) vals=' -o -O ' ;;        # -c 'rm ...': the quote is stripped above
        time|nohup|command|builtin|eval|then|do|else|if|while|until|'!') vals=' ' ;;
        *) [ "${name##*/}" = rm ] && rm_seen=1 || incmd=0 ;;
      esac
    done
    [ $((r & root)) -eq 1 ] && return 0
  done < <(segments "$1")
  return 1
}

# True if a refspec's destination is or can match main/master (src:dst, +dst,
# refs/heads/dst, or a wildcard dst such as refs/heads/* or refs/*).
is_protected_ref() {
  local d p
  d="$(unquote "$1")"; d="${d#+}"; d="${d##*:}"
  if [[ "$d" == *'*'* ]]; then
    for p in refs/heads/main refs/heads/master main master; do
      # shellcheck disable=SC2053 # $d is a refspec pattern, matched as a glob on purpose
      [[ "$p" == $d ]] && return 0
    done
    return 1
  fi
  d="${d#refs/heads/}"
  [ "$d" = main ] || [ "$d" = master ]
}

# True if a push from the repo at <dir> (relative to the hook's cwd) lands on main/master:
# main/master is checked out, or, for a push with no refspec (<bare>=1), push.default is
# upstream/tracking and the branch's upstream is main/master. <pdef> is a push.default given
# with `git -c`, which wins over the repo's config.
# Detached HEAD, no repo, no git or an unknown dir (after `cd -`): false, so the guard fails open.
on_protected_branch() {
  local d="$1" bare="${2:-0}" pdef="${3:-}" b m
  [ -n "$d" ] || return 1
  [[ "$d" == /* ]] || d="${CWD:-$PWD}/$d"
  b="$(git -C "$d" symbolic-ref --short -q HEAD 2>/dev/null)" || return 1
  { [ "$b" = main ] || [ "$b" = master ]; } && return 0
  [ "$bare" -eq 1 ] || return 1
  [ -n "$pdef" ] || pdef="$(git -C "$d" config --get push.default 2>/dev/null)"
  case "$pdef" in upstream|tracking) ;; *) return 1 ;; esac
  m="$(git -C "$d" config --get "branch.$b.merge" 2>/dev/null)" || return 1
  m="${m#refs/heads/}"
  [ "$m" = main ] || [ "$m" = master ]
}

# Resolve a cd/-C target against <base>. Prints "" when it can't be known (cd -).
join_dir() {
  local base="$1" t
  t="$(unquote "$2")"
  case "$t" in
    -) printf '' ; return ;;
    '~'|'$HOME'|'${HOME}') t="$HOME" ;;
    '~/'*) t="$HOME/${t#\~/}" ;;
    '$HOME/'*) t="$HOME/${t#\$HOME/}" ;;
    '${HOME}/'*) t="$HOME/${t#\$\{HOME\}/}" ;;
  esac
  [ -n "$base" ] || { [[ "$t" == /* ]] && printf '%s' "$t"; return; }
  if [[ "$t" == /* ]]; then printf '%s' "$t"; else printf '%s/%s' "$base" "$t"; fi
}

# True if any `git push` segment force-pushes or deletes main/master:
#   - a force flag anywhere in the segment (before or after the refspec) plus a main/master
#     refspec (wildcards included), or plus no refspec / HEAD while main/master is checked
#     out (bare `git push -f`), or plus no refspec when push.default=upstream sends the
#     branch to an upstream main/master;
#   - a + refspec, which forces on its own;
#   - an empty-source refspec (:main) or --delete/-d with main/master, which delete the branch;
#   - --all/--branches with a force flag, or --mirror, which force-updates every branch.
# The checked-out branch is read in the dir the push runs in: the hook's cwd, moved by any
# earlier `cd`/`pushd` segment, then by `git -C <dir>`.
has_protected_force_push() {
  local seg tok u stage skip force prot npos cur dir wd=. del all pdef
  local -a toks
  while IFS= read -r seg; do
    read -ra toks <<< "$seg"
    [ ${#toks[@]} -gt 0 ] || continue
    u="${toks[0]#(}"
    if [ "$u" = cd ] || [ "$u" = pushd ]; then
      tok=""
      for u in "${toks[@]:1}"; do
        u="${u%)}"
        [[ "$u" == -?* ]] && continue    # -P, -L; a lone - is a target
        tok="$u"; break
      done
      wd="$(join_dir "$wd" "${tok:-~}")"
      continue
    fi
    stage=0 skip=0 force=0 prot=0 npos=0 cur=0 del=0 all=0 dir="$wd" pdef=""
    for tok in "${toks[@]}"; do
      tok="${tok#(}"; tok="${tok%)}"
      case "$stage" in
        0) [ "$tok" = git ] && stage=1 dir="$wd" pdef=""; continue ;;
        1)  # global options between git and push: -C <dir>, -c <k=v>, --no-pager, ...
          if [ "$skip" -eq 2 ]; then skip=0 dir="$(join_dir "$dir" "$tok")"
          elif [ "$skip" -eq 1 ]; then
            skip=0 u="$(unquote "$tok")"
            # config keys are case-insensitive: -c Push.Default=upstream counts too.
            [[ "$(printf '%s' "${u%%=*}" | tr '[:upper:]' '[:lower:]')" == push.default ]] && pdef="${u#*=}"
          elif [ "$tok" = push ]; then stage=2
          elif [ "$tok" = -C ]; then skip=2
          elif [ "$tok" = -c ]; then skip=1
          elif [[ "$tok" != -* ]]; then stage=0
          fi
          continue ;;
      esac
      # push options that take a separate value: the value is not a remote or refspec.
      if [ "$skip" -eq 1 ]; then skip=0; continue; fi
      u="$(unquote "$tok")"
      case "$u" in
        --force|--force-with-lease|--force-with-lease=*) force=1 ;;
        --delete) del=1 ;;
        --all|--branches) all=1 ;;
        --mirror) return 0 ;;
        -o|--push-option|--repo|--receive-pack|--exec) skip=1 ;;
        --*) ;;
        -*) [[ "$u" == *f* ]] && force=1; [[ "$u" == *d* ]] && del=1 ;;
        *)
          npos=$((npos + 1))
          [ "$npos" -eq 1 ] && continue          # the remote
          case "$u" in
            +*) is_protected_ref "$u" && return 0
                [ "$u" = +HEAD ] && on_protected_branch "$dir" && return 0 ;;
            :*) is_protected_ref "$u" && return 0 ;;
            HEAD) cur=1 ;;
            *) is_protected_ref "$u" && prot=1 ;;
          esac ;;
      esac
    done
    [ "$stage" -eq 2 ] || continue
    [ $((del & prot)) -eq 1 ] && return 0
    [ "$force" -eq 1 ] || continue
    [ $((prot | all)) -eq 1 ] && return 0
    if [ "$npos" -le 1 ]; then
      on_protected_branch "$dir" 1 "$pdef" && return 0
    elif [ "$cur" -eq 1 ]; then
      on_protected_branch "$dir" && return 0   # HEAD pushes to the same name, not upstream
    fi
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
