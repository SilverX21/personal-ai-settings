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

# True if a branch name, bare or as refs/heads/<name>, is protected.
is_protected_name() {
  local name="${1#refs/heads/}" p
  for p in $PROTECTED_BRANCHES; do [ "$name" = "$p" ] && return 0; done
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
  is_protected_name "$d"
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

# True if a refspec that is forced (by + or a force flag) can update a protected branch from
# <dir>: a protected or wildcard destination, HEAD/@ while a protected branch is checked out,
# or `:`, which pushes every branch that exists on both sides, protected ones included.
forced_ref_hits_protected() {
  local s
  s="$(unquote "$1")"; s="${s#+}"
  case "$s" in
    :) return 0 ;;
    HEAD|@) is_protected_name "$(current_branch "$2")" ;;
    *) is_protected_ref "$s" ;;
  esac
}

lc() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

# Record one `git -c key=value` that changes where a push goes, as a line "kind|name|value" in
# PUSH_CONFIG. Section and variable names are case-insensitive in git config; the remote and
# branch names are not. push.default has its own variable.
#   remote.<name>.push -> push | branch.<b>.pushRemote -> pushremote
#   branch.<b>.remote -> remote | remote.pushDefault -> pushdefault
note_push_config() {
  local key val head tail name="" kind
  [[ "$1" == *=* ]] || return 0
  key="${1%%=*}" val="${1#*=}"
  head="$(lc "${key%%.*}")" tail="$(lc "${key##*.}")"
  if [[ "$key" == *.*.* ]]; then
    name="${key#*.}" name="${name%.*}"
    case "$head.$tail" in
      remote.push) kind=push ;;
      branch.pushremote) kind=pushremote ;;
      branch.remote) kind=remote ;;
      *) return 0 ;;
    esac
  else
    case "$head.$tail" in
      push.default) PUSH_DEFAULT="$val"; return 0 ;;
      remote.pushdefault) kind=pushdefault ;;
      *) return 0 ;;
    esac
  fi
  PUSH_CONFIG="${PUSH_CONFIG}${kind}|${name}|${val}"$'\n'
}

# The `git -c` values recorded for <kind> and <name>, one per line.
push_config() {
  local k n v
  while IFS='|' read -r k n v; do
    [ "$k" = "$1" ] && [ "$n" = "$2" ] && printf '%s\n' "$v"
  done <<< "$PUSH_CONFIG"
}

# A single-valued push setting: the last `git -c` value wins over the repo config.
# <dir> <kind> <name> <git config key>
push_setting() {
  local v
  v="$(push_config "$2" "$3" | tail -n 1)"
  [ -n "$v" ] || v="$(git -C "$1" config --get "$4" 2>/dev/null)"
  printf '%s' "$v"
}

# True if the push parsed into PUSH_* has no refspec and updates a protected branch by force.
# git picks the refspecs like this:
#   1. remote.<remote>.push, if set: each entry forced by + or by PUSH_FORCE is checked, and
#      with PUSH_PRUNE so is each wildcard entry (prune deletes what it matches, forced or not);
#   2. otherwise push.default (PUSH_DEFAULT from `git -c` wins over the repo config), only when
#      PUSH_FORCE: a protected branch checked out; matching (every shared branch, protected
#      ones included); upstream/tracking with branch.<b>.merge set to one.
# PUSH_REMOTE is the remote named in the command, if any; else the one git would use.
# `git -c` settings (PUSH_CONFIG) count like repo config: remote.<name>.push adds to the
# entries of the repo (git keeps every value), the single-valued ones override it.
bare_push_hits_protected() {
  local dir remote="$PUSH_REMOTE" push_default="$PUSH_DEFAULT" branch spec specs cfg_specs upstream_ref
  dir="$(abs_dir "$PUSH_DIR")" || return 1
  git -C "$dir" rev-parse -q --git-dir >/dev/null 2>&1 || return 1
  branch="$(current_branch "$dir")"    # empty when detached: matching and remote.*.push still apply
  if [ -z "$remote" ]; then
    [ -n "$branch" ] && remote="$(push_setting "$dir" pushremote "$branch" "branch.$branch.pushRemote")"
    [ -n "$remote" ] || remote="$(push_setting "$dir" pushdefault "" remote.pushDefault)"
    [ -n "$remote" ] || { [ -n "$branch" ] && remote="$(push_setting "$dir" remote "$branch" "branch.$branch.remote")"; }
    remote="${remote:-origin}"
  fi
  specs="$(git -C "$dir" config --get-all "remote.$remote.push" 2>/dev/null)"
  cfg_specs="$(push_config push "$remote")"
  [ -z "$cfg_specs" ] || specs="${specs:+$specs$'\n'}$cfg_specs"
  if [ -n "$specs" ]; then
    while IFS= read -r spec; do
      $PUSH_PRUNE && [[ "$spec" == *'*'* ]] && is_protected_ref "$spec" && return 0
      [[ "$spec" == +* ]] || $PUSH_FORCE || continue
      forced_ref_hits_protected "$spec" "$dir" && return 0
    done <<< "$specs"
    return 1
  fi
  $PUSH_FORCE || return 1
  is_protected_name "$branch" && return 0
  [ -n "$push_default" ] || push_default="$(git -C "$dir" config --get push.default 2>/dev/null)"
  case "$push_default" in
    matching) return 0 ;;
    upstream|tracking)
      [ -n "$branch" ] || return 1
      upstream_ref="$(git -C "$dir" config --get "branch.$branch.merge" 2>/dev/null)" || return 1
      is_protected_name "$upstream_ref" ;;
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

# Parsed state of one `git push` segment, set by parse_push_segment. Flags are the words
# true/false, so `$PUSH_FORCE && $PUSH_PROTECTED` reads as it means.
PUSH_SEEN=false PUSH_HIT=false PUSH_DIR="" PUSH_DEFAULT="" PUSH_CONFIG="" PUSH_REMOTE="" PUSH_NPOS=0
PUSH_FORCE=false PUSH_DELETE=false PUSH_ALL=false PUSH_TAGS=false PUSH_PRUNE=false
PUSH_PROTECTED=false PUSH_WILDCARD=false PUSH_HEAD=false

# Parse one segment into PUSH_*, run with working dir <wd>; the other args are its tokens.
#   PUSH_SEEN: it is a `git push`; PUSH_HIT: a single refspec already proves a hit (a +
#   refspec, an empty-source one like :main, or --mirror). `git -C <dir>` moves PUSH_DIR and
#   `git -c <key>=<value>` fills PUSH_DEFAULT and PUSH_CONFIG (see note_push_config).
#   PUSH_PROTECTED/PUSH_WILDCARD/PUSH_HEAD: a refspec names a protected branch, a wildcard
#   that can match one, or HEAD/@. PUSH_NPOS counts positionals (remote + refspecs).
parse_push_segment() {
  local wd="$1" tok arg flags flag stage=0 skip=0
  shift
  PUSH_SEEN=false PUSH_HIT=false PUSH_DIR="$wd" PUSH_DEFAULT="" PUSH_CONFIG="" PUSH_REMOTE="" PUSH_NPOS=0
  PUSH_FORCE=false PUSH_DELETE=false PUSH_ALL=false PUSH_TAGS=false PUSH_PRUNE=false
  PUSH_PROTECTED=false PUSH_WILDCARD=false PUSH_HEAD=false
  for tok in "$@"; do
    tok="${tok#(}"; tok="${tok%)}"
    [ -n "$tok" ] || continue                   # a lone ( or ), not a remote or refspec
    case "$stage" in
      0) [ "$tok" = git ] && stage=1 PUSH_DIR="$wd" PUSH_DEFAULT="" PUSH_CONFIG=""; continue ;;
      1)  # global options between git and push: -C <dir>, -c <k=v>, --no-pager, ...
        if [ "$skip" -eq 2 ]; then skip=0 PUSH_DIR="$(join_dir "$PUSH_DIR" "$tok")"
        elif [ "$skip" -eq 1 ]; then
          skip=0
          note_push_config "$(unquote "$tok")"
        elif [ "$tok" = push ]; then stage=2
        elif [ "$tok" = -C ]; then skip=2
        elif [ "$tok" = -c ]; then skip=1
        elif [[ "$tok" != -* ]]; then stage=0
        fi
        continue ;;
    esac
    # push options that take a separate value: the value is not a remote or refspec.
    if [ "$skip" -eq 1 ]; then skip=0; continue; fi
    arg="$(unquote "$tok")"
    case "$arg" in
      --force|--force-with-lease|--force-with-lease=*|--force-if-includes) PUSH_FORCE=true ;;
      --delete) PUSH_DELETE=true ;;
      --all|--branches) PUSH_ALL=true ;;
      --tags) PUSH_TAGS=true ;;
      --prune) PUSH_PRUNE=true ;;
      --mirror) PUSH_HIT=true ;;
      --push-option|--repo|--receive-pack|--exec) skip=1 ;;
      --*) ;;
      -*) # short flags, clustered (-uf); -o takes the rest of the word or the next one as its
          # value, so -oforce is a push option, not -f.
        flags="${arg#-}"
        while [ -n "$flags" ]; do
          flag="${flags:0:1}" flags="${flags:1}"
          case "$flag" in
            f) PUSH_FORCE=true ;;
            d) PUSH_DELETE=true ;;
            o) [ -n "$flags" ] || skip=1; flags="" ;;
          esac
        done ;;
      *)
        PUSH_NPOS=$((PUSH_NPOS + 1))
        [ "$PUSH_NPOS" -eq 1 ] && { PUSH_REMOTE="$arg"; continue; }
        case "$arg" in
          +*) forced_ref_hits_protected "$arg" "$PUSH_DIR" && PUSH_HIT=true ;;
          :) PUSH_PROTECTED=true ;;              # matching: protected branches included
          :*) is_protected_ref "$arg" && PUSH_HIT=true ;;
          HEAD|@) PUSH_HEAD=true ;;
          *) if is_protected_ref "$arg"; then PUSH_PROTECTED=true; [[ "$arg" == *'*'* ]] && PUSH_WILDCARD=true; fi ;;
        esac ;;
    esac
  done
  [ "$stage" -eq 2 ] && PUSH_SEEN=true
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
push_segment_hits_protected() {
  parse_push_segment "$@"
  $PUSH_SEEN || return 1
  $PUSH_HIT && return 0
  $PUSH_DELETE && $PUSH_PROTECTED && return 0
  $PUSH_PRUNE && { $PUSH_WILDCARD || $PUSH_ALL; } && return 0
  $PUSH_FORCE && { $PUSH_PROTECTED || $PUSH_ALL; } && return 0
  if [ "$PUSH_NPOS" -le 1 ] && ! $PUSH_TAGS && ! $PUSH_ALL; then
    bare_push_hits_protected
  elif $PUSH_FORCE && $PUSH_HEAD; then
    # HEAD pushes to the same name, not to the upstream.
    is_protected_name "$(current_branch "$PUSH_DIR")"
  else
    return 1
  fi
}

# The ( and ) of one segment that are not quoted or escaped, in order, set in PARENS. Text in
# quotes is not shell syntax, so a quoted paren must not open or close a group. segments() cuts
# at ; | & even inside quotes, so the quote state in PAREN_QUOTE carries over to the next
# segment: the caller sets it to "" before the first one. Two forms this scan does not model
# flip the quote state: $'…', a $( or backtick inside "…", and a # comment. A ${…} can hold a literal ).
# They set PAREN_UNSURE=1 and the caller then stops trusting its dir tracking.
unquoted_parens() {
  local text="$1" i=0 c n
  PARENS=""
  while [ "$i" -lt "${#text}" ]; do
    c="${text:$i:1}"
    if [ "$PAREN_QUOTE" = "'" ]; then          # no escapes inside single quotes
      [ "$c" = "'" ] && PAREN_QUOTE=""
    elif [ "$c" = '\' ]; then
      i=$((i + 1))                              # skip the escaped character
    elif [ -n "$PAREN_QUOTE" ]; then
      n="${text:$((i + 1)):1}"
      if [ "$c" = "$PAREN_QUOTE" ]; then PAREN_QUOTE=""
      elif [ "$c" = '`' ] || { [ "$c" = '$' ] && { [ "$n" = '(' ] || [ "$n" = '{' ]; }; }; then PAREN_UNSURE=1
      fi
    else
      [ "$c" = '$' ] && [ "${text:$((i + 1)):1}" = "'" ] && PAREN_UNSURE=1
      # ${…} can hold a literal ), as in ${x:-)}: it is not a group close.
      [ "$c" = '$' ] && [ "${text:$((i + 1)):1}" = '{' ] && PAREN_UNSURE=1
      # A # at the start of a word (also right after a ( or )) begins a comment: bash ignores the rest of the line, so a quote
      # or paren in it is not syntax. Stop here, and do not trust the dir tracking.
      if [ "$c" = '#' ] && { [ "$i" -eq 0 ] || [[ "${text:$((i - 1)):1}" == [[:space:]\(\)] ]]; }; then
        PAREN_UNSURE=1; break
      fi
      case "$c" in
        "'"|'"') PAREN_QUOTE="$c" ;;
        '('|')') PARENS="$PARENS$c" ;;
      esac
    fi
    i=$((i + 1))
  done
}

# True if any `git push` segment of <command> force-pushes or deletes a protected branch.
# Walks the segments and tracks the dir each one runs in: the hook's cwd, moved by any earlier
# `cd`/`pushd` (also as `( cd` or `{ cd`). push_segment_hits_protected judges each push.
has_protected_push() {
  local seg tok u wd=. i ns=0 closes=0 parens d nd
  local -a toks saved seen=(.)
  PAREN_QUOTE=""
  PAREN_UNSURE=""
  while IFS= read -r seg; do
    # A ( … ) subshell's cd ends at its ): restore the dir saved when it opened. { … } runs in
    # the current shell, so its cd carries on. Closes apply after the segment that holds them.
    while [ "$closes" -gt 0 ] && [ "$ns" -gt 0 ]; do ns=$((ns - 1)) closes=$((closes - 1)); wd="${saved[$ns]}"; done
    closes=0
    read -ra toks <<< "$seg"
    [ ${#toks[@]} -gt 0 ] || continue
    # Every unquoted ( and ) counts, so $(…) opens and closes its own level and cannot end the
    # ( … ) group around it early, and a quoted paren cannot end or open one at all.
    unquoted_parens "$seg"
    # A case pattern like `a)` has a ) that closes no group, and the scan cannot tell it apart.
    for tok in "${toks[@]}"; do [ "$tok" = case ] && PAREN_UNSURE=1; done
    parens="$PARENS"
    while [ -n "$parens" ]; do
      if [ "${parens:0:1}" = '(' ]; then saved[$ns]="$wd"; ns=$((ns + 1)); else closes=$((closes + 1)); fi
      parens="${parens:1}"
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
      if [ -n "$PAREN_UNSURE" ]; then
        # wd may be wrong, so a relative target must apply to every dir that could be current.
        for d in "${seen[@]}"; do
          nd="$(join_dir "$d" "${tok:-~}")"
          [ -n "$nd" ] && [[ " ${seen[*]} " != *" $nd "* ]] && seen+=("$nd")
        done
        # Each cd can double the set; past a sane size the command is too ambiguous to trust.
        [ "${#seen[@]}" -le 256 ] || return 0
      fi
      [ -n "$wd" ] && [[ " ${seen[*]} " != *" $wd "* ]] && seen+=("$wd")
      continue
    fi
    push_segment_hits_protected "$wd" "${toks[@]}" && return 0
    # Quote state is unreliable, so the dir may be wrong: fail closed, judge every dir seen.
    if [ -n "$PAREN_UNSURE" ]; then
      for d in "${seen[@]}"; do push_segment_hits_protected "$d" "${toks[@]}" && return 0; done
    fi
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
