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
# Branches that must never be force-pushed or deleted on a remote (space-separated names).
PROTECTED_BRANCHES='main master'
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

is_protected_name() {
  local p
  for p in $PROTECTED_BRANCHES; do [ "$1" = "$p" ] && return 0; done
  return 1
}

# True if a refspec's destination is or can match a protected branch (src:dst, +dst,
# refs/heads/dst, or a wildcard dst such as refs/heads/* or refs/*).
is_protected_ref() {
  local d p
  d="$(unquote "$1")"; d="${d#+}"; d="${d##*:}"
  if [[ "$d" == *'*'* ]]; then
    for p in $PROTECTED_BRANCHES; do
      # shellcheck disable=SC2053 # $d is a refspec pattern, matched as a glob on purpose
      [[ "refs/heads/$p" == $d || "$p" == $d ]] && return 0
    done
    return 1
  fi
  is_protected_name "${d#refs/heads/}"
}

# Make a dir from the command (relative to the hook's cwd) absolute. Fails when unknown (`cd -`).
abs_dir() {
  [ -n "$1" ] || return 1
  if [[ "$1" == /* ]]; then printf '%s' "$1"; else printf '%s/%s' "${CWD:-$PWD}" "$1"; fi
}

# The branch checked out in <dir>. Fails on detached HEAD, no repo, no git or an unknown dir,
# so every check built on it fails open.
current_branch() {
  local d
  d="$(abs_dir "$1")" || return 1
  git -C "$d" symbolic-ref --short -q HEAD 2>/dev/null
}

# True if a refspec that is forced (by + or a force flag) can update main/master from <dir>:
# a main/master or wildcard destination, HEAD/@ while main/master is checked out, or `:`,
# which pushes every branch that exists on both sides, main included.
forced_ref_hits_protected() {
  local s
  s="$(unquote "$1")"; s="${s#+}"
  case "$s" in
    :) return 0 ;;
    HEAD|@) is_protected_name "$(current_branch "$2")" ;;
    *) is_protected_ref "$s" ;;
  esac
}

# True if a push with no refspec, run in <dir>, updates main/master by force. git picks the
# refspecs like this:
#   1. remote.<remote>.push, if set: each entry forced by + or by <force>=1 is checked, and
#      with <prune>=1 so is each wildcard entry (prune deletes what it matches, forced or not);
#   2. otherwise push.default (<pdef> from `git -c` wins over the repo config), only when
#      <force>=1: main/master checked out; matching (every shared branch, main included);
#      upstream/tracking with branch.<b>.merge set to main/master.
# <remote> is the remote named in the command, if any; else the one git would use.
bare_push_hits_protected() {
  local d force="$2" pdef="$3" r="$4" prune="${5:-0}" b s specs m
  d="$(abs_dir "$1")" || return 1
  git -C "$d" rev-parse -q --git-dir >/dev/null 2>&1 || return 1
  b="$(current_branch "$d")"    # empty when detached: matching and remote.*.push still apply
  if [ -z "$r" ]; then
    [ -n "$b" ] && r="$(git -C "$d" config --get "branch.$b.pushRemote" 2>/dev/null)"
    [ -n "$r" ] || r="$(git -C "$d" config --get remote.pushDefault 2>/dev/null)"
    [ -n "$r" ] || { [ -n "$b" ] && r="$(git -C "$d" config --get "branch.$b.remote" 2>/dev/null)"; }
    r="${r:-origin}"
  fi
  specs="$(git -C "$d" config --get-all "remote.$r.push" 2>/dev/null)"
  if [ -n "$specs" ]; then
    while IFS= read -r s; do
      [ "$prune" -eq 1 ] && [[ "$s" == *'*'* ]] && is_protected_ref "$s" && return 0
      [[ "$s" == +* ]] || [ "$force" -eq 1 ] || continue
      forced_ref_hits_protected "$s" "$d" && return 0
    done <<< "$specs"
    return 1
  fi
  [ "$force" -eq 1 ] || return 1
  is_protected_name "$b" && return 0
  [ -n "$pdef" ] || pdef="$(git -C "$d" config --get push.default 2>/dev/null)"
  case "$pdef" in
    matching) return 0 ;;
    upstream|tracking)
      [ -n "$b" ] || return 1
      m="$(git -C "$d" config --get "branch.$b.merge" 2>/dev/null)" || return 1
      is_protected_name "${m#refs/heads/}" ;;
    *) return 1 ;;
  esac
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

# True if one `git push` segment, run with working dir <wd>, force-pushes or deletes a
# protected branch. The tokens follow <wd>.
#   - a force flag anywhere (before or after the refspec) plus a protected refspec (wildcards
#     included), the matching refspec `:`, or HEAD/@ while a protected branch is checked out;
#   - a + refspec, which forces on its own (+main, +HEAD, +@, +:, +refs/heads/*:...);
#   - no refspec at all: see bare_push_hits_protected (remote.<name>.push, push.default);
#     --tags or --all/--branches mean git pushes those refs instead, so it is not bare;
#   - an empty-source refspec (:main) or --delete/-d with a protected branch, which delete it;
#   - --prune with a wildcard refspec that can match a protected branch, or with --all: git
#     deletes every remote branch that has no local counterpart;
#   - --all/--branches with a force flag, or --mirror, which force-updates every branch.
# `git -C <dir>` moves the dir further.
push_segment_hits_protected() {
  local wd="$1" tok u s c stage=0 skip=0 force=0 prot=0 wild=0 npos=0 cur=0 del=0 all=0 tags=0 prune=0
  local dir="$1" pdef="" remote=""
  shift
  for tok in "$@"; do
    tok="${tok#(}"; tok="${tok%)}"
    [ -n "$tok" ] || continue                   # a lone ( or ), not a remote or refspec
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
      --force|--force-with-lease|--force-with-lease=*|--force-if-includes) force=1 ;;
      --delete) del=1 ;;
      --all|--branches) all=1 ;;
      --tags) tags=1 ;;
      --prune) prune=1 ;;
      --mirror) return 0 ;;
      --push-option|--repo|--receive-pack|--exec) skip=1 ;;
      --*) ;;
      -*) # short flags, clustered (-uf); -o takes the rest of the word or the next one as its
          # value, so -oforce is a push option, not -f.
        s="${u#-}"
        while [ -n "$s" ]; do
          c="${s:0:1}" s="${s:1}"
          case "$c" in
            f) force=1 ;;
            d) del=1 ;;
            o) [ -n "$s" ] || skip=1; s="" ;;
          esac
        done ;;
      *)
        npos=$((npos + 1))
        [ "$npos" -eq 1 ] && { remote="$u"; continue; }
        case "$u" in
          +*) forced_ref_hits_protected "$u" "$dir" && return 0 ;;
          :) prot=1 ;;                          # matching: protected branches included
          :*) is_protected_ref "$u" && return 0 ;;
          HEAD|@) cur=1 ;;
          *) if is_protected_ref "$u"; then prot=1; [[ "$u" == *'*'* ]] && wild=1; fi ;;
        esac ;;
    esac
  done
  [ "$stage" -eq 2 ] || return 1
  [ $((del & prot)) -eq 1 ] && return 0
  [ $((prune & (wild | all))) -eq 1 ] && return 0
  [ $((force & (prot | all))) -eq 1 ] && return 0
  if [ "$npos" -le 1 ] && [ $((tags | all)) -eq 0 ]; then
    bare_push_hits_protected "$dir" "$force" "$pdef" "$remote" "$prune"
  elif [ $((force & cur)) -eq 1 ]; then
    # HEAD pushes to the same name, not to the upstream.
    is_protected_name "$(current_branch "$dir")"
  else
    return 1
  fi
}

# True if any `git push` segment of <command> force-pushes or deletes a protected branch.
# Walks the segments and tracks the dir each one runs in: the hook's cwd, moved by any earlier
# `cd`/`pushd` (also as `( cd` or `{ cd`). push_segment_hits_protected judges each push.
has_protected_push() {
  local seg tok u wd=. i ns=0 closes=0
  local -a toks saved
  while IFS= read -r seg; do
    # A ( … ) subshell's cd ends at its ): restore the dir saved when it opened. { … } runs in
    # the current shell, so its cd carries on. Closes apply after the segment that holds them.
    while [ "$closes" -gt 0 ] && [ "$ns" -gt 0 ]; do ns=$((ns - 1)) closes=$((closes - 1)); wd="${saved[$ns]}"; done
    closes=0
    read -ra toks <<< "$seg"
    [ ${#toks[@]} -gt 0 ] || continue
    for tok in "${toks[@]}"; do
      [[ "$tok" == '('* ]] && { saved[$ns]="$wd"; ns=$((ns + 1)); }
      [[ "$tok" == *')' ]] && closes=$((closes + 1))
    done
    # A lone ( or { opens a group; the command is the next word.
    i=0
    while [ "$i" -lt ${#toks[@]} ] && { [ "${toks[$i]}" = '(' ] || [ "${toks[$i]}" = '{' ]; }; do i=$((i + 1)); done
    [ "$i" -lt ${#toks[@]} ] || continue
    u="${toks[$i]#(}"
    if [ "$u" = cd ] || [ "$u" = pushd ]; then
      tok=""
      for u in "${toks[@]:$((i + 1))}"; do
        u="${u%)}"
        [[ "$u" == -?* ]] && continue    # -P, -L; a lone - is a target
        tok="$u"; break
      done
      wd="$(join_dir "$wd" "${tok:-~}")"
      continue
    fi
    push_segment_hits_protected "$wd" "${toks[@]}" && return 0
  done < <(segments "$1")
  return 1
}

case "$TOOL" in
  Bash)
    CMD="$(printf '%s' "$INPUT" | jq -r '.tool_input.command // empty')"
    [ -n "$CMD" ] || exit 0

    # Hard deny — recursive delete (with or without -f) of a root-ish path.
    if has_destructive_rm "$CMD"; then
      deny "Destructive recursive delete blocked by dotnet-master guard: $CMD"
    fi

    # Hard deny — force-push, delete or prune of a protected branch.
    if has_protected_push "$CMD"; then
      deny "Force-push or delete of a protected branch ($PROTECTED_BRANCHES) blocked by dotnet-master guard: $CMD"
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
