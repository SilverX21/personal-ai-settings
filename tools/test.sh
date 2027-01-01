#!/usr/bin/env bash
# Smoke tests for the repo's executable parts. Zero dependencies beyond the tools they test.
#
#   ./tools/test.sh [section...]   # no argument runs everything
#
# Covers: hooks/protect-files.sh (env files, lockfiles, committed migrations), dotnet-master guard.sh (project detection, secret files, rm in command position,
# force-push and deletes of main/master: refspecs, wildcards, :, @/HEAD, --all/--mirror/--tags,
# cd before the push, push.default, remote.<name>.push),
# tools/claude-agent.py (model/tools conversion), tools/antigravity-agent.py and
# install.sh --antigravity (section antigravity), install.sh (install, links, conflicts,
# --remove), each skill's scripts/validate_skill.py, the test-affected, fix-finding and
# ado-deliver helper scripts (sections test-affected, findings, ado-remote), tools/patch-benai-mods.sh
# (made-up fixtures, never the real mods), links and listings in concepts/, and this
# script's own section filter (section runner).
# Works only in mktemp directories and on a copy of the repo: your ~/.claude is never touched.
# Exit 0 = all passed. Requires bash, git, jq, python3, rsync.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GUARD="$REPO/skills/dotnet-master/scripts/guard.sh"
PROTECT="$REPO/hooks/protect-files.sh"
for c in git jq python3 rsync; do
  command -v "$c" >/dev/null || { echo "error: $c not found" >&2; exit 2; }
done

W="$(mktemp -d)"
trap 'rm -rf "$W"' EXIT
pass=0 fail=0
# Your own ~/.gitconfig (push.default, ...) must not change what the tests see.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

t() { # <name> <condition, evaluated>
  if eval "$2"; then pass=$((pass + 1)); else fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; fi
}
section() { printf '%s\n' "$1"; }

# Section filter: ./tools/test.sh [section...]. No arguments runs everything.
SQ="'"
SECTIONS="guard.sh protect-files claude-agent.py antigravity opencode install.sh validate_skill.py check-ai-config sync-ai-config test-affected findings ado-remote patch-benai-mods concepts runner"
for a in "$@"; do
  case " $SECTIONS " in *" $a "*) ;; *) echo "error: unknown section '$a' (known: $SECTIONS)" >&2; exit 2 ;; esac
done
ARGS=" $* "
run_section() { [ -z "${ARGS// /}" ] || case "$ARGS" in *" $1 "*) ;; *) return 1 ;; esac; }
begin() { run_section "$1" && section "$1"; }  # run the section if selected, and print its name

# --- guard.sh -----------------------------------------------------------------------------
if begin "guard.sh"; then
decision() { # <cwd> <tool> <input-key> <value> -> deny | ask | allow
  local d
  d="$(jq -n --arg c "$1" --arg t "$2" --arg k "$3" --arg v "$4" \
        '{tool_name:$t, cwd:$c, tool_input:{($k):$v}}' | "$GUARD" \
        | jq -r '.hookSpecificOutput.permissionDecision // empty' 2>/dev/null)"
  printf '%s' "${d:-allow}"
}
NET="$W/net"; PLAIN="$W/plain"; mkdir -p "$NET" "$PLAIN"; touch "$NET/App.slnx"
g()  { want="$1"; got="$(decision "$2" "$3" "$4" "$5")"; t "$want: $3 $5 (got $got)" '[ "$got" = "$want" ]'; }
gb() { g "$1" "$NET" Bash command "$2"; }

# Project detection: only .NET trees are guarded; a marker in any parent counts.
g deny  "$NET"   Read file_path "$NET/.env"
g allow "$NET"   Read file_path "$NET/.env.example"
g allow "$PLAIN" Read file_path "$PLAIN/.env"
g allow "$PLAIN" Bash command   "rm -rf /"
for m in App.sln App.csproj App.fsproj App.vbproj Directory.Build.props global.json; do
  d="$W/marker-$m"; mkdir -p "$d/src/x"; touch "$d/$m"
  g deny "$d/src/x" Read file_path "$d/.env"
done

# rm: recursive + force on a root-ish target is denied; build folders are not.
for c in 'rm -rf /' 'rm -rf ~' 'rm -rf *' 'rm -rf ./*' 'rm --recursive --force $HOME' 'rm -fr ~/' \
         'rm -r -f /*' 'rm -rf "$HOME"' 'rm -rf ${HOME}/*' 'rm -rf ..' 'cd x && rm -rf /' \
         'sudo rm -rf /usr/' 'rm -rf bin -- /' '/bin/rm -Rf /etc' 'find . | xargs rm -rf /' \
         '\rm -rf /' '"rm" -rf /' "'rm' -rf ~"; do gb deny "$c"; done
for c in 'rm -rf bin/' 'rm -rf ./obj/' 'rm -rf ./tmp/' 'rm -rf bin obj' 'rm -f /' \
         'rm -rf /tmp/build' 'echo rm -rf; ls /' 'rm -rf src/*' 'dotnet clean' 'rm -r bin/'; do gb allow "$c"; done
# Recursive without -f: no TTY means no prompt, and BSD rm has no --preserve-root.
for c in 'rm -r /' 'rm -R ~' 'rm --recursive $HOME' 'rm -r *'; do gb deny "$c"; done
# rm counts only where it runs as a command, including behind wrappers and find -exec.
for c in 'sudo -u root rm -r /' 'sudo -n rm -rf /' 'env FOO=1 rm -r /' 'FOO=1 rm -r ~' 'nice -n 5 rm -rf ~' \
         'time rm -r /' '(rm -rf /)' '( rm -r / )' 'if true; then rm -r /; fi' "bash -c 'rm -rf /'" \
         'find . -exec rm -rf / \;' 'xargs -I {} rm -r /' 'exec -a x rm -r ~' 'eval rm -rf /'; do gb deny "$c"; done
for c in 'git rm -r *' 'git rm -r --cached *' 'git rm -rf /' 'echo rm -r ~' 'printf "%s" rm -rf /' \
         'grep -r rm /' 'find . -name rm -r /'; do gb allow "$c"; done

# Force-push to main/master: flag before or after the refspec, or a + refspec.
for c in 'git push --force origin main' 'git push origin main --force' 'git push origin main -f' \
         'git push --force-with-lease origin main' 'git push --force-with-lease=main origin master' \
         'git push origin +main' 'git push origin +HEAD:refs/heads/main' 'git push -uf origin main' \
         'git push --force-if-includes origin main' 'git push origin main --force-if-includes' \
         'git -C repo push origin main --force' 'git fetch && git push origin HEAD:master -f'; do
  gb deny "$c"
done
for c in 'git push origin feature/login' 'git push origin main' 'git push --force origin feature/x' \
         'git push -u origin main' 'git commit -m "push main -f"' 'git push origin +feature/main-ui' \
         'git push --follow-tags origin main'; do gb allow "$c"; done

# Deleting main/master with an empty-source refspec.
for c in 'git push origin :main' 'git push origin :refs/heads/master' 'git push origin +:main' \
         'git push origin ":main"' 'git push origin feature/x :master'; do gb deny "$c"; done
for c in 'git push origin :feature/x' 'git push origin :main-ui'; do gb allow "$c"; done

# Bare force-push (no refspec, or HEAD) depends on the checked-out branch.
gitrepo() { mkdir -p "$1"; touch "$1/App.slnx"; git -C "$1" init -q; git -C "$1" symbolic-ref HEAD "refs/heads/$2"; }
ONMAIN="$W/on-main"; ONFEAT="$W/on-feature"; gitrepo "$ONMAIN" main; gitrepo "$ONFEAT" feature/x
for c in 'git push -f' 'git push --force' 'git push -f origin' 'git push --force-with-lease origin' \
         'git push -f origin HEAD' 'git push origin +HEAD' 'git push -o ci.skip -f origin' \
         'git -c push.default=current push -f'; do g deny "$ONMAIN" Bash command "$c"; done
for c in 'git push' 'git push origin' 'git push -f origin feature/x' 'git push -u origin HEAD'; do
  g allow "$ONMAIN" Bash command "$c"
done
for c in 'git push -f' 'git push -f origin HEAD' 'git push origin +HEAD'; do g allow "$ONFEAT" Bash command "$c"; done
gb deny  "git -C $ONMAIN push -f"
gb allow "git -C $ONFEAT push -f"
gb allow 'git push -f'   # not a git repo: fail open

# Deleting main/master with --delete / -d.
for c in 'git push origin --delete main' 'git push --delete origin master' 'git push -d origin main' \
         'git push origin --delete refs/heads/main' 'git push origin -d feature/x main'; do gb deny "$c"; done
for c in 'git push origin --delete feature/x' 'git push -d origin main-ui'; do gb allow "$c"; done

# --all/--branches force every branch with -f; --mirror forces on its own.
for c in 'git push -f --all' 'git push --force origin --all' 'git push --all -f origin' \
         'git push --branches -f' 'git push --mirror' 'git push --mirror origin'; do gb deny "$c"; done
for c in 'git push --all' 'git push --all origin' 'git push --tags -f origin'; do gb allow "$c"; done

# cd/pushd before the push: the branch is read where the push runs, not in the hook's cwd.
MONO="$W/mono"; mkdir -p "$MONO"; touch "$MONO/App.slnx"; gitrepo "$MONO/api" main
for c in "cd $ONMAIN && git push -f" "cd $ONMAIN; git push --force origin" "(cd $ONMAIN && git push -f)" \
         "pushd $ONMAIN && git push -f" "cd -P $ONMAIN && git push -f origin HEAD" \
         "cd $ONFEAT && cd $ONMAIN && git push -f"; do gb deny "$c"; done
g deny  "$MONO" Bash command 'cd api && git push -f'
g deny  "$MONO" Bash command 'cd "api" || exit 1; git push -f'
g deny  "$MONO" Bash command 'git -C api push -f'
g allow "$MONO" Bash command 'cd api && cd .. && git push -f'
g allow "$MONO" Bash command 'cd api && git push origin main'
g allow "$ONMAIN" Bash command "cd $ONFEAT && git push -f"
g allow "$ONMAIN" Bash command 'cd - && git push -f'   # unknown dir: fail open
HOME="$PLAIN" g allow "$ONMAIN" Bash command 'cd && git push -f'   # cd alone goes to $HOME
HOME="$ONMAIN" g deny "$NET" Bash command 'cd ~ && git push -f'

# Wildcard refspecs whose destination can match main/master, forced by + or a flag.
for c in "git push origin '+refs/heads/*:refs/heads/*'" 'git push origin +refs/heads/*:refs/heads/*' \
         "git push -f origin 'refs/heads/*:refs/heads/*'" "git push origin '+refs/heads/*'" \
         "git push origin '+refs/*:refs/*'" "git push origin '+refs/heads/m*:refs/heads/m*'" \
         "git push --force origin 'refs/heads/*:refs/heads/ma*'"; do gb deny "$c"; done
for c in "git push origin 'refs/heads/*:refs/heads/*'" "git push origin '+refs/tags/*:refs/tags/*'" \
         "git push origin '+refs/heads/feature/*:refs/heads/feature/*'" "git push -f origin 'refs/heads/*:refs/heads/x/*'"; do
  gb allow "$c"
done

# push.default=upstream (or tracking): a bare push sends the branch to its upstream.
ONUP="$W/on-up"; gitrepo "$ONUP" feat; git -C "$ONUP" config branch.feat.merge refs/heads/main
up() { g "$1" "$ONUP" Bash command "$2"; }
up allow 'git push -f'                                    # push.default unset (simple): same name
up deny  'git -c push.default=upstream push -f'
up deny  'git -c Push.Default=tracking push --force origin'
git -C "$ONUP" config push.default upstream
for c in 'git push -f' 'git push --force origin' 'git push --force-with-lease' "cd $ONUP && git push -f"; do up deny "$c"; done
for c in 'git push' 'git push -f origin HEAD' 'git push -f origin feat' 'git -c push.default=current push -f'; do up allow "$c"; done
git -C "$ONUP" config branch.feat.merge refs/heads/feature/y
up allow 'git push -f'

# Groups with a space: `( cd …` and `{ cd …` still move the dir the push runs in.
for c in "( cd $ONMAIN && git push -f )" "{ cd $ONMAIN; git push -f; }" "( cd $ONMAIN; git push --force origin )"; do
  g deny "$ONFEAT" Bash command "$c"
done
g allow "$ONMAIN" Bash command "( cd $ONFEAT && git push -f )"
# A ( … ) subshell's cd ends at its ); a { … } group's cd carries on.
for c in "( cd $ONFEAT ) && git push -f" "(cd $ONFEAT) && git push -f" "( cd $ONFEAT && true ); git push -f" \
         "( cd $ONFEAT && ( cd $ONFEAT ) ); git push -f"; do g deny "$ONMAIN" Bash command "$c"; done
g allow "$ONMAIN" Bash command "{ cd $ONFEAT; } && git push -f"
g deny  "$ONFEAT" Bash command "{ cd $ONMAIN; } && git push -f"

# @ is HEAD.
for c in 'git push -f origin @' 'git push origin +@' 'git push origin @ --force'; do g deny "$ONMAIN" Bash command "$c"; done
for c in 'git push -f origin @' 'git push origin +@'; do g allow "$ONFEAT" Bash command "$c"; done
g allow "$ONMAIN" Bash command 'git push origin @'

# The matching refspec `:` updates every branch that exists on both sides, main included.
for c in 'git push -f origin :' 'git push origin +:' "git push origin '+:'" 'git push origin : --force'; do gb deny "$c"; done
gb allow 'git push origin :'                              # matching without force: fast-forward only
for c in 'git -c push.default=matching push -f' 'git -c push.default=matching push --force origin'; do
  g deny "$ONFEAT" Bash command "$c"
done
g allow "$ONFEAT" Bash command 'git -c push.default=matching push'
ONMATCH="$W/on-match"; gitrepo "$ONMATCH" feat; git -C "$ONMATCH" config push.default matching
g deny  "$ONMATCH" Bash command 'git push -f'
g allow "$ONMATCH" Bash command 'git push'
g allow "$ONMATCH" Bash command 'git -c push.default=simple push -f'   # -c wins over the repo

# remote.<name>.push replaces push.default for a push with no refspec.
ONRP="$W/on-rp"; gitrepo "$ONRP" feat; git -C "$ONRP" config remote.origin.push 'refs/heads/*:refs/heads/*'
rp() { g "$1" "$ONRP" Bash command "$2"; }
for c in 'git push -f' 'git push -f origin' "cd $ONRP && git push --force"; do rp deny "$c"; done
for c in 'git push' 'git push -f other' 'git push -f origin feat'; do rp allow "$c"; done
git -C "$ONRP" config remote.other.push '+refs/heads/main:refs/heads/main'
rp deny 'git push other'                                  # + in the config forces without -f
git -C "$ONRP" config branch.feat.pushRemote other
rp deny 'git push'                                        # branch.<b>.pushRemote picks the remote
ONRPM="$W/on-rp-main"; gitrepo "$ONRPM" main; git -C "$ONRPM" config remote.origin.push 'refs/heads/feat:refs/heads/feat'
g allow "$ONRPM" Bash command 'git push -f'               # the config pushes feat only, not main
g deny  "$ONRPM" Bash command 'git push -f origin HEAD'

# --tags pushes only tags, so -f --tags leaves the remote main alone (observed with git 2.56.1).
for c in 'git push -f --tags' 'git push --tags -f origin' 'git push --force --tags origin'; do g allow "$ONMAIN" Bash command "$c"; done
for c in 'git push -f --tags origin HEAD' 'git push -f --tags origin main'; do g deny "$ONMAIN" Bash command "$c"; done

# Short flags are read one by one; -o takes the rest of the word (or the next word) as a value.
for c in 'git push -oforce origin main' 'git push -oxd origin main' 'git push -uo ci.skip origin main' \
         'git push -ofoo -u origin main'; do gb allow "$c"; done
for c in 'git push -fo ci.skip origin main' 'git push -uf -oci.skip origin main' 'git push -do x origin main'; do
  gb deny "$c"
done

# --prune deletes remote branches with no local counterpart (observed with git 2.56.1).
for c in "git push --prune origin 'refs/heads/*:refs/heads/*'" 'git push --prune origin refs/heads/*:refs/heads/*' \
         'git push --prune --all origin' "git push origin --prune 'refs/*:refs/*'"; do gb deny "$c"; done
for c in "git push --prune origin 'refs/heads/feature/*:refs/heads/feature/*'" 'git push --prune origin main' \
         "git push --prune origin 'refs/tags/*:refs/tags/*'"; do gb allow "$c"; done
# A bare --prune uses the remote.<name>.push wildcard from config the same way.
ONPR="$W/on-prune"; gitrepo "$ONPR" feat; git -C "$ONPR" config remote.origin.push 'refs/heads/*:refs/heads/*'
for c in 'git push --prune' 'git push --prune origin'; do g deny "$ONPR" Bash command "$c"; done
g allow "$ONPR" Bash command 'git push'
git -C "$ONPR" config remote.origin.push 'refs/heads/feature/*:refs/heads/feature/*'
g allow "$ONPR" Bash command 'git push --prune'

# Review 001 Finding #4, rm -i: deliberately not allowed on a root-ish target, because
# `yes | rm -ri /` answers every prompt and the guard can't see the pipe. These pin that decision.
for c in 'rm -ri /' 'yes | rm -ri /' 'rm -rif /' 'rm -rI ~' 'rm --interactive -r ~'; do gb deny "$c"; done
# ...but on a safe relative target it is allowed, like any other rm there.
gb allow 'rm -ri bin'

# `git -c` can set what a push sends, where it goes and which remote it uses, like repo config.
# remote.<name>.push adds to the repo's entries; git keeps every value.
for c in 'git -c remote.origin.push=+refs/heads/main:refs/heads/main push' \
         'git -c remote.origin.push=refs/heads/main:refs/heads/main push -f' \
         'git -c Remote.origin.Push=refs/heads/main:refs/heads/main push --force' \
         "git -c 'remote.origin.push=refs/heads/*:refs/heads/*' push --prune" \
         'git -c remote.other.push=+refs/heads/main:refs/heads/main push other'; do g deny "$ONFEAT" Bash command "$c"; done
for c in 'git -c remote.origin.push=refs/heads/main:refs/heads/main push' \
         'git -c remote.origin.push=refs/heads/feat:refs/heads/feat push -f' \
         'git -c remote.other.push=+refs/heads/main:refs/heads/main push' \
         'git -c remote.Origin.push=+refs/heads/main:refs/heads/main push' \
         'git -c remote.origin.push push -f'; do g allow "$ONFEAT" Bash command "$c"; done
g deny "$ONRPM" Bash command 'git -c remote.origin.push=refs/heads/main:refs/heads/main push -f'   # repo has feat only
# branch.<b>.pushRemote, branch.<b>.remote and remote.pushDefault pick the remote of a bare push.
ONCFG="$W/on-cfg"; gitrepo "$ONCFG" feat; git -C "$ONCFG" config remote.other.push '+refs/heads/main:refs/heads/main'
cf() { g "$1" "$ONCFG" Bash command "$2"; }
cf allow 'git push'                                       # origin has no push entry
for c in 'git -c branch.feat.pushRemote=other push' 'git -c Branch.feat.PushRemote=other push' \
         'git -c branch.feat.remote=other push' 'git -c remote.pushDefault=other push' \
         'git -c remote.pushdefault=other push' "cd $ONCFG && git -c remote.pushDefault=other push"; do cf deny "$c"; done
for c in 'git -c branch.main.pushRemote=other push' 'git -c remote.pushDefault=other push origin' \
         'git -c branch.feat.pushRemote=origin -c remote.pushDefault=other push'; do cf allow "$c"; done
git -C "$ONCFG" config remote.pushDefault other
cf deny  'git push'
cf allow 'git -c remote.pushDefault=origin push'          # -c wins over the repo config
cf allow 'git -c branch.feat.pushRemote=origin push'

# A $(…) inside ( … ) opens and closes its own level, so it cannot end the group early.
for c in "( cd $ONMAIN && echo \$(pwd) && git push -f )" "( cd $ONMAIN && echo \$(git rev-parse HEAD) && git push -f )" \
         "( cd $ONMAIN && echo \"\$(pwd)\" && git push -f )" "echo \$(pwd) && cd $ONMAIN && git push -f"; do
  g deny "$ONFEAT" Bash command "$c"
done
g allow "$ONMAIN" Bash command "( cd $ONFEAT && echo \$(pwd) && git push -f )"
g deny  "$ONMAIN" Bash command "( cd $ONFEAT && echo \$(pwd) ) && git push -f"   # the ) of the group still ends it

# Parens in quotes or escaped are text: they neither end nor open a group.
for c in "( cd $ONMAIN && echo \")\" && git push -f )" "( cd $ONMAIN && echo \"x )\" && git push -f )" \
         "( cd $ONMAIN && echo ')' && git push -f )" "( cd $ONMAIN && echo \\) && git push -f )" \
         "( cd $ONMAIN && echo \"x; )\" && git push -f )" "( cd $ONMAIN && echo \"(\" && git push -f )"; do
  g deny "$ONFEAT" Bash command "$c"                       # quoted ) must not restore the dir early
done
for c in "( cd $ONFEAT && echo \"(\" ) && git push -f" "( cd $ONFEAT && echo ')' ) && git push -f" \
         "( cd $ONFEAT && echo \"x; (\" ) && git push -f" "( cd $ONFEAT && echo \")\" ) && git push -f"; do
  g deny "$ONMAIN" Bash command "$c"                       # the real ) ends the group; the push runs in main
done
for c in "( cd $ONFEAT && echo \")\" && git push -f )" "( cd $ONFEAT && echo \"(\" && git push -f )" \
         "( cd $ONFEAT && echo 'a ) b' && git push -f )"; do
  g allow "$ONMAIN" Bash command "$c"                      # push runs in feat, whatever the quotes hold
done

# $'…' and a $( or backtick inside "…" flip the scan's quote state: fail closed, judge every dir seen.
g deny "$ONMAIN" Bash command "( cd $ONFEAT && echo \$'\\'' ) && git push -f"
g deny "$ONFEAT" Bash command "( cd $ONMAIN && echo \"\$(echo \")\")\" && git push -f )"
g deny "$ONMAIN" Bash command "( cd $ONFEAT && echo \"\`echo )\`\" ) && git push -f"
g allow "$ONFEAT" Bash command "( cd $ONFEAT && echo \$'x' ) && git push -f"   # no protected dir seen

# A # comment is ignored by bash: a quote in it must not hide the ) on the next line.
g deny  "$ONMAIN" Bash command "$(printf '( cd %s # it\47s\n) && git push -f' "$ONFEAT")"
g deny  "$ONMAIN" Bash command "$(printf '( cd %s # a ( b\n) && git push -f' "$ONFEAT")"
g deny  "$ONMAIN" Bash command "( cd $ONFEAT # note
 git push -f )"   # fail closed: start dir is judged too
g deny  "$ONMAIN" Bash command "$(printf '( cd %s && (# it\47s\n) ) && git push -f' "$ONFEAT")"   # # right after (
g deny  "$ONMAIN" Bash command "$(printf '( cd %s && (true)# it\47s\n) && git push -f' "$ONFEAT")"   # # right after )
# A ) that closes no group (case pattern, ${x:-)}) must not restore the dir: fail closed.
g deny  "$ONFEAT" Bash command "( cd $ONMAIN && case x in a) true;; esac; git push -f )"
g deny  "$ONFEAT" Bash command "( cd $ONMAIN && echo \${x:-)} && git push -f )"
g deny  "$ONFEAT" Bash command "( cd $ONMAIN && echo \"\${x:-)}\" && git push -f )"
g allow "$ONFEAT" Bash command "( cd $ONFEAT && case x in a) true;; esac; git push -f )"   # no protected dir seen
# After an unsure subshell the dir is unknown, so a relative cd applies to every dir that could be current.
gitrepo "$W/outer" main; gitrepo "$W/outer/inner" feature/y
g deny  "$W/outer/inner" Bash command "( cd $ONFEAT && echo \$'\\'' ) && cd .. && git push -f"   # real dir: outer, on main
g allow "$ONFEAT" Bash command "( cd $ONFEAT && echo \$'x' ) && cd .. && git push -f"   # no protected dir reachable
g allow "$ONMAIN" Bash command "echo a#b && git push origin feature"   # # inside a word is not a comment

# PROTECTED_BRANCHES is the one list of protected names; the deny message names them.
sed "s/^PROTECTED_BRANCHES=.*/PROTECTED_BRANCHES='main master release'/" "$GUARD" > "$W/guard-release.sh"
chmod +x "$W/guard-release.sh"
for c in 'git push -f origin release' 'git push origin :release' "git push --prune origin 'refs/heads/rel*'"; do
  GUARD="$W/guard-release.sh" gb deny "$c"
done
GUARD="$W/guard-release.sh" gb deny 'git push -f origin main'
# One name check serves every refspec form: bare, refs/heads/<name>, + and wildcard.
for c in 'git push -f origin refs/heads/release' 'git push origin +refs/heads/release' \
         "git push -f origin 'refs/heads/rel*'" 'git push origin +HEAD:refs/heads/release'; do
  GUARD="$W/guard-release.sh" gb deny "$c"
done
gb allow 'git push -f origin refs/heads/release'

# Each push flag reaches the verdict on its own, and flags from one push never leak into the next.
for c in 'git push --delete origin main' 'git push -d origin master' 'git push --prune --all' \
         'git push --mirror' 'git push --all -f' 'git push origin :main'; do gb deny "$c"; done
for c in 'git push --delete origin feature' 'git push --prune origin feature' 'git push --tags' \
         'git push --all' 'git push -d origin feature && git push origin main' \
         'git push -f origin feature && git push origin main'; do gb allow "$c"; done
gb allow 'git push -f origin release'
reason="$(jq -n --arg c "$NET" '{tool_name:"Bash",cwd:$c,tool_input:{command:"git push origin :main"}}' | "$GUARD" \
          | jq -r '.hookSpecificOutput.permissionDecisionReason')"
t "deny message names delete and the branches (got $reason)" '[[ "$reason" == "Force-push or delete of a protected branch (main master)"* ]]'

# Unchanged rules: destructive SQL, remote EF migrations.
gb deny 'psql -c "DROP TABLE users"'
gb ask  'dotnet ef database update --connection "Host=x.rds.amazonaws.com"'

fi

# --- protect-files ------------------------------------------------------------------------
if begin "protect-files"; then
PF="$W/pf"; mkdir -p "$PF/src/Migrations" "$PF/new"
git -C "$PF" init -q
touch "$PF/src/Migrations/20240101_Init.cs" "$PF/src/Migrations/Snapshot.cs" "$PF/src/Other.cs"
git -C "$PF" add src/Migrations/20240101_Init.cs src/Other.cs
git -C "$PF" -c user.name=Fixture -c user.email=test@example.invalid -c core.hooksPath=/dev/null commit -qm "Initial migration" || exit 1
touch "$PF/src/Migrations/20990101_Untracked.cs"
pf() { # <tool> <key> <path> -> exit code of the hook
  jq -n --arg t "$1" --arg k "$2" --arg v "$3" --arg c "$PF" '{tool_name:$t, cwd:$c, tool_input:{($k):$v}}' \
    | "$PROTECT" >"$W/pf.out" 2>"$W/pf.err"
  echo $?
}
pfw() { want="$1"; got="$(pf "$2" "$3" "$4")"; t "$want: $2 ${4#$PF/} (got $got)" '[ "$got" = "$want" ]'; }
for f in .env .env.local .env.production sub/.env app/.env.development; do pfw 2 Edit file_path "$PF/$f"; done
for f in .env.example .env.sample .env.template .env.dist; do pfw 0 Edit file_path "$PF/$f"; done
for f in package-lock.json pnpm-lock.yaml yarn.lock bun.lockb Cargo.lock poetry.lock Gemfile.lock composer.lock packages.lock.json; do pfw 2 Write file_path "$PF/$f"; done
pfw 0 Edit file_path "$PF/package.json"
pfw 0 Edit file_path "$PF/src/lockdown.cs"
pfw 0 Edit file_path "$PF/src/Other.cs"
# Migrations: committed ones are applied history; a new or still-untracked one may be edited.
pfw 2 Edit file_path "$PF/src/Migrations/20240101_Init.cs"
pfw 2 Write file_path "$PF/src/Migrations/20240101_Init.cs"
pfw 0 Edit file_path "$PF/src/Migrations/20990101_Untracked.cs"
pfw 0 Write file_path "$PF/src/Migrations/20990202_New.cs"
pfw 0 Edit file_path "$PF/src/MigrationsHelper.cs"
# Other write tools and tool names.
pfw 2 MultiEdit file_path "$PF/.env"
pfw 2 NotebookEdit notebook_path "$PF/.env"
pfw 0 Read file_path "$PF/.env"
pfw 0 Bash command "cat $PF/.env"
# The message goes to stderr, names the file and tells Claude to ask the user.
pf Edit file_path "$PF/.env" >/dev/null
t "denial names the file on stderr"  'grep -q "\.env" "$W/pf.err"'
t "denial tells Claude to ask you"   'grep -qi "ask the user" "$W/pf.err"'
t "empty input blocks" 'printf "" | "$PROTECT" >/dev/null 2>&1; [ "$?" = 2 ]'
t "garbage input blocks" 'printf "not json" | "$PROTECT" >/dev/null 2>&1; [ "$?" = 2 ]'
t "file policy regression suite" 'python3 -B "$REPO/tests/test_protect_files.py"'
t "README testing table lists protect-files" 'grep -q "^| .protect-files. |" "$REPO/README.md"'
fi

# --- claude-agent.py ----------------------------------------------------------------------
if begin "claude-agent.py"; then
C="$W/conv"; mkdir -p "$C/in" "$C/out"
agent() { printf -- '---\nname: %s\nmodel: %s\ntools: %s\n---\nbody\n' "$2" "$3" "$4" > "$C/in/$1.md"; }
agent copilot  a '["Claude Sonnet 5.5 (anthropic)", "GPT-6.2 Sol (copilot)", "Gemini 4 Neon (copilot)", "Gemini 4 Neon (gemini)"]' '[vscode, execute, read, search]'
agent empty    b 'claude-sonnet-5-5' '[]'
agent unmapped c '["Claude Sonnet 5.5 (anthropic)"]' '[vscode, github/foo]'
agent claude   d 'claude-sonnet-5-5' 'Read, mcp__srv__do'
agent alias    f 'haiku' 'Read, Grep, Glob, Bash'
agent inherit  g 'inherit' 'Read'
printf -- '---\r\nname: e\r\nmodel: ["Claude Haiku 5.5 (anthropic)"]\r\ntools: [read]\r\n---\r\nbody\r\n' > "$C/in/crlf.md"
python3 -I "$REPO/tools/claude-agent.py" "$C/in" "$C/out" 2>"$C/err"
t "Copilot model -> first Claude entry"  'grep -qx "model: claude-sonnet-5-5" "$C/out/copilot.md"'
t "Copilot tools -> Claude tools"        'grep -qx "tools: Bash, Read, Grep, Glob" "$C/out/copilot.md"'
t "CRLF agent converted"                 'grep -qx "model: claude-haiku-5-5" "$C/out/crlf.md"'
t "tools: [] kept (omitting = all tools)" '! [ -e "$C/out/empty.md" ]'
t "unmapped tools line kept, not dropped" 'grep -qx "tools: \[vscode, github/foo\]" "$C/out/unmapped.md"'
t "unmapped tools warns"                 'grep -q "tools line kept as is" "$C/err"'
t "model alias (haiku) agent not written" '! [ -e "$C/out/alias.md" ]'
t "model: inherit agent not written"     '! [ -e "$C/out/inherit.md" ]'
t "model alias doesn't warn"             '! grep -q "model line dropped" "$C/err"'
t "Claude-format agent (mcp__) not written" '! [ -e "$C/out/claude.md" ]'

fi

# --- antigravity -------------------------------------------------------------------------
if begin "antigravity"; then
G="$W/agy"; mkdir -p "$G/in"
printf -- '---\nname: full\ndescription: d\nmodel: ["Claude Opus 5.5 (anthropic)"]\ntools: [read, edit, execute, agent]\n---\nbody\n' > "$G/in/full.md"
printf -- '---\nname: ro\ndescription: d\nmodel: haiku\ndisallowedTools: Write, Edit, Bash\n---\nbody\n' > "$G/in/ro.md"
printf -- '---\nname: cm\ndescription: d\ndisallowedTools: Write, Edit, Bash # read-only\n---\nbody\n' > "$G/in/cm.md"
printf -- '---\nname: cml\ndescription: d\ndisallowedTools: [Write, Edit] # x\n---\nbody\n' > "$G/in/cml.md"
python3 -I "$REPO/tools/antigravity-agent.py" "$G/in" "$G/out" 2>"$G/err"
t "comment does not weaken the deny list" 'grep -qx "tools: \[read_file, search_web\]" "$G/out/cm/agent.md" && grep -qx "tools: \[read_file, run_command, manage_task, search_web\]" "$G/out/cml/agent.md"'
t "tools and opus tier converted"         'grep -qx "tools: \[read_file, edit_file, write_file, run_command, manage_task\]" "$G/out/full/agent.md" && grep -qx "model: pro" "$G/out/full/agent.md"'
t "disallowedTools are honoured"          'grep -qx "tools: \[read_file, search_web\]" "$G/out/ro/agent.md" && grep -qx "model: flash" "$G/out/ro/agent.md"'
t "dropped tool is reported"              'grep -q "full: no Antigravity tool for Agent" "$G/err"'
mkdir -p "$G/deny"
printf -- '---\nname: pat\ndescription: d\ndisallowedTools: Bash(rm *)\n---\nbody\n' > "$G/deny/pat.md"
t "unknown deny entry fails conversion"   '! python3 -I "$REPO/tools/antigravity-agent.py" "$G/deny" "$G/deny-out" 2>"$G/deny.err" && grep -qF "pat: unknown disallowedTools entry: Bash(rm *)" "$G/deny.err" && ! [ -e "$G/deny-out" ]'

rsync -a --exclude .git --exclude .build "$REPO/" "$G/repo/"
agy() { ANTIGRAVITY_CONFIG_DIR="$G/cfg" CLAUDE_CONFIG_DIR="$G/claude" "$G/repo/install.sh" --antigravity "$@" 2>/dev/null; }
agy steps Explore >/dev/null
t "skill and agent linked"                '[ -f "$G/cfg/skills/steps/SKILL.md" ] && [ -f "$G/cfg/agents/Explore/agent.md" ]'
t "list shows both linked"                '[ "$(agy | grep -Ec "^(steps|Explore) .* linked$")" = 2 ]'
t "Claude folder untouched"               '! [ -e "$G/claude" ]'
agy --remove steps Explore >/dev/null
t "--remove removes both"                 '! [ -L "$G/cfg/skills/steps" ] && ! [ -L "$G/cfg/agents/Explore" ]'
mkdir -p "$G/cfg/agents/Explore"
t "existing folder stops the install"     '! agy Explore >/dev/null && ! [ -L "$G/cfg/agents/Explore" ]'
agy plan-docs >/dev/null
printf -- '---\nname: zz-bad\n---\nbody\n' > "$G/repo/agents/zz-bad.md"
t "bad agent fails, installed ones stay"  '! agy plan-docs >/dev/null && [ -f "$G/cfg/agents/plan-docs/agent.md" ]'
t "bad agent blocks agent installs only"  'agy >/dev/null && agy --help >/dev/null && agy verify >/dev/null && [ -L "$G/cfg/skills/verify" ] && agy --remove plan-docs >/dev/null && ! [ -L "$G/cfg/agents/plan-docs" ]'
rm "$G/repo/agents/zz-bad.md"
agy >/dev/null
mkdir -p "$G/cfg/agents" && cp -R "$G/repo/.build/antigravity/DocsExplorer" "$G/cfg/agents/DocsExplorer"
t "real copy of converted agent is same"  'agy | grep -Eq "^DocsExplorer .* copy-same$"'
echo x >> "$G/cfg/agents/DocsExplorer/agent.md"
t "diff hint names the converted copy"    'ANTIGRAVITY_CONFIG_DIR="$G/cfg" "$G/repo/install.sh" --antigravity DocsExplorer 2>&1 | grep -q "diff -r \".*/\.build/antigravity/DocsExplorer\""'
rm -rf "$G/cfg" "$G/claude"
agy --all >/dev/null
CLAUDE_CONFIG_DIR="$G/claude" "$G/repo/install.sh" --all >/dev/null 2>&1
t "--all links everything for Antigravity"  '[ -n "$(agy)" ] && ! agy | grep -q " not-installed$"'
t "--all links everything for Claude Code"  '! CLAUDE_CONFIG_DIR="$G/claude" "$G/repo/install.sh" 2>/dev/null | grep -q " not-installed$" && [ -L "$G/claude/skills/steps" ]'
t "--all refuses extra names"               '! agy --all steps >/dev/null'
# Antigravity leaves ${CLAUDE_SKILL_DIR} as written, so skills need the <skill> fallback.
for s in ado-deliver fix-finding principle-docs review-gate test-affected; do
  f="$G/repo/skills/$s/SKILL.md"
  t "$s names its folder once, with fallback" '[ "$(grep -c "CLAUDE_SKILL_DIR" "$f")" = 1 ] && grep -q "use the folder that holds this SKILL.md" "$f"'
  agy "$s" >/dev/null
  for p in $(grep -oE '<skill>/[A-Za-z0-9_./-]+' "$f" | sed 's/^<skill>//'); do
    t "$s: $p resolves through the link"  '[ -f "$G/cfg/skills/$s$p" ]'
  done
done
fi

# --- opencode ----------------------------------------------------------------------------
if begin "opencode"; then
O="$W/oc"; mkdir -p "$O/in"
agent() { printf -- '---\nname: %s\ndescription: d\n%b\n---\nbody\n' "$1" "$2" > "$O/in/$1.md"; }
agent full 'model: haiku\ntools: Read, Grep, Glob, Edit, Write, Bash, WebFetch, WebSearch, Agent, Skill'
agent ro 'disallowedTools: Write, NotebookEdit, Bash # read-only'
agent both 'tools: Read, Bash\ndisallowedTools: Bash'
agent sk 'tools: Read\nskills:\n  - dotnet-master'
agent free ''
python3 -I "$REPO/tools/opencode-agent.py" "$O/in" "$O/out" /sk 2>"$O/err"
rules() { awk -F'"' '/- action:/{a=$2} /resource:/{r=$2} /effect:/{sub(/.*effect: /,""); printf "%s:%s:%s ", a, r, $0}' "$O/out/$1.md"; }
ENV='read:*.env:ask read:*.env.*:ask read:*.env.example:allow'
t "every tool maps to its action" '[ "$(rules full)" = "*:*:deny read:*:allow grep:*:allow glob:*:allow edit:*:ask shell:*:ask webfetch:*:ask websearch:*:allow subagent:*:allow skill:*:allow $ENV external_directory:*:ask external_directory:/sk/*:allow " ]'
t "changes and fetches never auto-run" '! grep -hA2 -E "action: \"(shell|edit|webfetch)\"" "$O"/out/*.md | grep -q "effect: allow"'
ASK='edit:*:ask shell:*:ask webfetch:*:ask'
t "no tools: asks, then deny rules" '[ "$(rules ro)" = "$ASK edit:*:deny shell:*:deny " ]'
t "deny comes after allow"        '[ "$(rules both)" = "*:*:deny read:*:allow shell:*:ask $ENV external_directory:*:ask external_directory:/sk/*:allow shell:*:deny " ]'
t "agent skills are allowed"      'rules sk | grep -qF "skill:dotnet-master:allow" && grep -qF "load these skills with the skill tool: \`dotnet-master\`" "$O/out/sk.md"'
t "no model, only asks for free"  '! grep -q "^model:" "$O/out/full.md" && [ "$(rules free)" = "$ASK " ] && grep -qx "mode: subagent" "$O/out/free.md"'
for bad in 'disallowedTools: Bash(rm *)' 'disallowedTools : Write' '"disallowedTools": Write' "'tools': Read"; do
  mkdir -p "$O/deny"; printf -- '---\nname: pat\ndescription: d\n%s\n---\nbody\n' "$bad" > "$O/deny/pat.md"
  t "refuses: $bad" '! python3 -I "$REPO/tools/opencode-agent.py" "$O/deny" "$O/deny-out" 2>/dev/null && ! [ -e "$O/deny-out" ]'
done

mkdir -p "$O/real/skills"; ln -s "$O/real" "$O/via"; REAL="$(cd "$O/real" && pwd -P)"
(cd "$O" && python3 -I "$REPO/tools/opencode-agent.py" in out-rel via/skills/ 2>/dev/null)
t "skill folder path is normalised" 'grep -qF "\"$REAL/skills/*\"" "$O/out-rel/full.md"'

rsync -a --exclude .git --exclude .build "$REPO/" "$O/repo/"
oc() { OPENCODE_CONFIG_DIR="$O/cfg" CLAUDE_CONFIG_DIR="$O/claude" "$O/repo/install.sh" --opencode "$@" 2>/dev/null; }
oc steps Explore >/dev/null
t "skill folders are allowed"     'grep -qF "\"$(cd "$O" && pwd -P)/cfg/skills/*\"" "$O/repo/.build/opencode/Explore.md"'
t "skill and agent linked"        '[ -f "$O/cfg/skills/steps/SKILL.md" ] && [ "$(readlink "$O/cfg/agents/Explore.md")" = "$O/repo/.build/opencode/Explore.md" ]'
t "list shows both linked"        '[ "$(oc | grep -Ec "^(steps|Explore) .* linked$")" = 2 ]'
t "Claude folder untouched"       '! [ -e "$O/claude" ]'
oc --remove steps Explore >/dev/null
t "--remove removes both"         '! [ -L "$O/cfg/skills/steps" ] && ! [ -L "$O/cfg/agents/Explore.md" ]'
oc --all >/dev/null
t "--all links everything"        '[ -n "$(oc)" ] && ! oc | grep -q " not-installed$"'
rm -rf "$O/cfg"
printf -- '---\nname: zz-bad\ndescription: d\ndisallowedTools: Nope\n---\nbody\n' > "$O/repo/agents/zz-bad.md"
t "bad agent blocks agent installs only" '! oc Explore >/dev/null && ! [ -e "$O/cfg/agents/Explore.md" ] && oc verify >/dev/null && [ -L "$O/cfg/skills/verify" ]'
t "warns that old permissions stay"       'OPENCODE_CONFIG_DIR="$O/cfg" "$O/repo/install.sh" --opencode 2>&1 >/dev/null | grep -q "installed agents keep their previous tools and permissions"'
fi

# --- install.sh ---------------------------------------------------------------------------
if begin "install.sh"; then
R="$W/repo"; export CLAUDE_CONFIG_DIR="$W/claude"; A="$CLAUDE_CONFIG_DIR/agents"
rsync -a --exclude .git --exclude graphify-out --exclude .build "$REPO/" "$R/"
printf -- '---\nname: zz-test\ndescription: test\nrequires: plan-explorer, '\''plan-code'\'' # installed together\n---\nbody\n' \
  > "$R/agents/zz-test.md"
cd "$R"
./install.sh zz-test >/dev/null 2>&1
t "requires: with # comment and quotes"   '[ -L "$A/zz-test.md" ] && [ -L "$A/plan-explorer.md" ] && [ -L "$A/plan-code.md" ]'
t "list shows linked"                     './install.sh | grep -Eq "^zz-test .* linked$"'
# ~/.claude/CLAUDE.md already holds the kernel; anything in rules/ would load it twice.
t "install adds nothing to rules/"        '! [ -e "$CLAUDE_CONFIG_DIR/rules" ]'
./install.sh plan-master >/dev/null 2>&1
t "skill install pulls in its requires"   '[ -L "$CLAUDE_CONFIG_DIR/skills/plan-master" ] && [ -L "$A/plan-tests.md" ]'
./install.sh backend-developer >/dev/null 2>&1
t "Copilot agent links to .build copy"    '[ "$(readlink "$A/backend-developer.md")" = "$R/.build/agents/backend-developer.md" ]'

rm "$A/plan-code.md"; ln -s "../../repo/.build/agents/plan-code.md" "$A/plan-code.md"
t "relative link counts as linked"        './install.sh | grep -Eq "^plan-code .* linked$"'
t "--remove removes a relative link"      './install.sh --remove plan-code 2>&1 | grep -q "^removed" && ! [ -L "$A/plan-code.md" ]'
t "--remove warns about dependents"       './install.sh --remove plan-explorer 2>&1 | grep -q "zz-test is still installed and requires plan-explorer"'
rm -f "$A/plan-docs.md"; echo real > "$A/plan-docs.md"
t "--remove never deletes a real file"    './install.sh --remove plan-docs 2>&1 | grep -q "not a link into this repo" && [ -f "$A/plan-docs.md" ]'

# Symlinked source (agents/dotnet-*.md) vs an older edited real copy.
cp agents/dotnet-architect.md "$A/dotnet-architect.md"; echo edit >> "$A/dotnet-architect.md"
touch -t 202001010000 "$A/dotnet-architect.md"
t "newest() follows symlinked sources"    './install.sh | grep -q "dotnet-architect: repo is newer"'
t "conflict stops, nothing linked"        '! ./install.sh dotnet-architect dotnet-tester >/dev/null 2>&1 && ! [ -e "$A/dotnet-tester.md" ]'
cd "$W"

fi

# --- validate_skill.py --------------------------------------------------------------------
if begin "validate_skill.py"; then
t "README testing table lists tools/validate_skills.py" 'grep -q "^| .tools/validate_skills.py. |" "$REPO/README.md"'
t "README add-a-skill steps mention tools/validate_skills.py" 'sed -n "/^## Add a skill/,/^\*\*Agent front matter/p" "$REPO/README.md" | grep -q "tools/validate_skills.py"'
for sk in test-affected fix-finding ado-deliver review-gate principle-docs; do
  t "$sk validates (tools/validate_skills.py)" 'python3 -I "$REPO/tools/validate_skills.py" "$REPO/skills/$sk" >"$W/v.out" 2>&1 || { cat "$W/v.out"; false; }'
done
t "validate_skills.py rejects a bad skill" 'mkdir -p "$W/bad skill" && printf "%s\n" "---" "name: other" "---" "run \`\${CLAUDE_SKILL_DIR}/scripts/nope.py\`" > "$W/bad skill/SKILL.md" && ! python3 -I "$REPO/tools/validate_skills.py" "$W/bad skill" >/dev/null 2>&1'
CFM="$REPO/tools/check_frontmatter.py"
t "no skill or agent frontmatter value breaks YAML (tools/check_frontmatter.py)" 'python3 -I "$CFM" "$REPO"/skills/*/SKILL.md "$REPO"/agents/*.md >"$W/v.out" 2>&1 || { cat "$W/v.out"; false; }'
mkdir -p "$W/fm"
printf "%s\n" "---" "argument-hint: [a] [b]" "---" > "$W/fm/list-then-text.md"
printf "%s\n" "---" "description: Pick breadth: medium" "---" > "$W/fm/colon.md"
printf "%s\n" "---" "description: a # b" "---" > "$W/fm/hash.md"
printf "%s\n" "---" "argument-hint: \"[a] [b]\"" "description: 'Pick breadth: medium'" "model: [\"x, y\", z]" "tools: Read, Grep" "---" > "$W/fm/ok.md"
for c in list-then-text colon hash; do t "check_frontmatter.py rejects $c" '! python3 -I "$CFM" "$W/fm/$c.md" >/dev/null 2>&1'; done
t "check_frontmatter.py accepts quoted values and a whole flow list" 'python3 -I "$CFM" "$W/fm/ok.md"'
t "check_frontmatter.py names the file and line" 'python3 -I "$CFM" "$W/fm/colon.md" 2>&1 | grep -q "colon.md:2"'
t "README testing table lists tools/check_frontmatter.py" 'grep -q "^| .tools/check_frontmatter.py. |" "$REPO/README.md"'
for v in "$REPO"/skills/*/scripts/validate_skill.py; do
  s="$(basename "$(dirname "$(dirname "$v")")")"
  t "$s validates" 'python3 -I "$v" >"$W/v.out" 2>&1 || { cat "$W/v.out"; false; }'
done
fi

# --- test-affected -------------------------------------------------------------------------
if begin "test-affected"; then
MAP_TESTS="$REPO/skills/test-affected/scripts/map_tests.py"
R="$W/ta root"; mkdir -p "$R"
mkfile() { mkdir -p "$R/$(dirname -- "$1")"; printf '%s\n' "${2:-x}" > "$R/$1"; }
# a .NET test file: optional namespace, then the class named like the file
mkcs() { mkfile "$1" "${3:+namespace $3;}
public class $2 { }"; }
map_tests() { python3 -I "$MAP_TESTS" --root "$R" "$@"; }
cmds() { map_tests "$@" | jq -r '.commands[].cmd'; }
unm()  { map_tests "$@" | jq -r '.unmapped[].file'; }
# Nx workspace with pnpm
mkfile nx.json '{}'; mkfile pnpm-lock.yaml; mkfile libs/demo/project.json '{"name":"demo"}'
mkfile libs/demo/src/a.ts; mkfile libs/demo/src/a.spec.ts; mkfile libs/demo/src/b.ts; mkfile README.md
t "nx: source -> its spec, one project"   '[ "$(cmds libs/demo/src/a.ts)" = "pnpm nx test demo -- libs/demo/src/a.spec.ts" ]'
t "nx: spec maps to itself"               '[ "$(cmds libs/demo/src/a.spec.ts)" = "pnpm nx test demo -- libs/demo/src/a.spec.ts" ]'
t "nx: no spec -> unmapped, no command"   '[ -z "$(cmds libs/demo/src/b.ts)" ] && [ "$(unm libs/demo/src/b.ts)" = "libs/demo/src/b.ts" ]'
skp()  { map_tests "$@" | jq -r '.skipped[].file'; }
t "md file -> skipped, not unmapped"      '[ -z "$(cmds README.md)" ] && [ -z "$(unm README.md)" ] && [ "$(skp README.md)" = "README.md" ]'
t "deleted file -> skipped, not unmapped" '[ -z "$(cmds libs/demo/src/gone.ts)" ] && [ -z "$(unm libs/demo/src/gone.ts)" ] && [ "$(skp libs/demo/src/gone.ts)" = "libs/demo/src/gone.ts" ]'
t "skipped entries carry a reason"        'map_tests README.md libs/demo/src/gone.ts | jq -e "[.skipped[].reason | length > 0] | all" >/dev/null'
t "code with no test stays unmapped, not skipped" '[ -z "$(skp libs/demo/src/b.ts)" ] && [ "$(unm libs/demo/src/b.ts)" = "libs/demo/src/b.ts" ]'
t "README explains the .NET filter shape" 'grep -q "FullyQualifiedName~" "$REPO/README.md" && grep -q "whole class name" "$REPO/README.md"'
t "SKILL.md says skipped files are not reported" 'grep -q "skipped" "$REPO/skills/test-affected/SKILL.md"'
t "dedupes the same command"              '[ "$(cmds libs/demo/src/a.ts libs/demo/src/a.spec.ts | wc -l | tr -d " ")" = 1 ]'
mkfile libs/pkg/project.json '{}'; mkfile libs/pkg/package.json '{"name":"@demo/pkg"}'; mkfile libs/pkg/x.test.ts; mkfile libs/pkg/x.ts
t "nx: name falls back to package.json"   '[ "$(cmds libs/pkg/x.ts)" = "pnpm nx test @demo/pkg -- libs/pkg/x.test.ts" ]'
# vitest / jest, other package managers, __tests__
mkfile v/vitest.config.ts; mkfile v/yarn.lock; mkfile v/m.ts; mkfile v/m.spec.ts
t "vitest + yarn.lock"                    '[ "$(cmds v/m.ts)" = "yarn vitest run v/m.spec.ts --no-coverage" ]'
# a vitest config nearer the file must not beat the Nx project that owns it
mkfile libs/demo/src/deep/vitest.config.ts; mkfile libs/demo/src/deep/d.ts; mkfile libs/demo/src/deep/d.spec.ts
t "nx project beats a nearer vitest config" '[ "$(cmds libs/demo/src/deep/d.ts)" = "pnpm nx test demo -- libs/demo/src/deep/d.spec.ts" ]'
mkfile j/package.json '{"jest":{}}'; mkfile j/package-lock.json; mkfile j/__tests__/k.test.js; mkfile j/k.js
t "jest key + __tests__ + npm"            '[ "$(cmds j/k.js)" = "npx jest j/__tests__/k.test.js" ]'
# a helper under __tests__ is not a test; a plain-named file there is one only when it sits beside the source it tests
mkfile j/__tests__/util.js; mkfile j/__tests__/k2.js; mkfile j/k2.js
t "__tests__ helper -> unmapped, no command" '[ -z "$(cmds j/__tests__/util.js)" ] && [ "$(unm j/__tests__/util.js)" = "j/__tests__/util.js" ]'
t "__tests__ file named like its source maps to itself" '[ "$(cmds j/__tests__/k2.js)" = "npx jest j/__tests__/k2.js" ]'
t "__tests__ *.test file maps to itself"  '[ "$(cmds j/__tests__/k.test.js)" = "npx jest j/__tests__/k.test.js" ]'
mkfile bare/app.ts; mkfile bare/app.spec.ts
t "no runner marker -> unmapped"          '[ -z "$(cmds bare/app.ts)" ] && [ "$(unm bare/app.ts)" = "bare/app.ts" ]'
# .NET
mkfile dn/src/Foo.csproj; mkfile dn/src/FooService.cs; mkfile dn/src/ProtestService.cs
mkfile "dn/tests/Foo.Tests/Foo.Tests.csproj"; mkcs dn/tests/Foo.Tests/FooServiceTests.cs FooServiceTests; mkfile "dn/tests/Foo.Tests/Helpers.cs"
t "dotnet: source -> FooServiceTests filter (no namespace)" '[ "$(cmds dn/src/FooService.cs)" = "dotnet test dn/tests/Foo.Tests/Foo.Tests.csproj --filter ${SQ}FullyQualifiedName~FooServiceTests.${SQ} --logger ${SQ}console;verbosity=minimal${SQ}" ]'
t "dotnet: test file maps to itself"      '[ "$(cmds dn/tests/Foo.Tests/FooServiceTests.cs)" = "dotnet test dn/tests/Foo.Tests/Foo.Tests.csproj --filter ${SQ}FullyQualifiedName~FooServiceTests.${SQ} --logger ${SQ}console;verbosity=minimal${SQ}" ]'
t "dotnet: ProtestService.cs is not a test" '[ -z "$(cmds dn/src/ProtestService.cs)" ] && [ "$(unm dn/src/ProtestService.cs)" = "dn/src/ProtestService.cs" ]'
t "dotnet: helper in test project unmapped" '[ -z "$(cmds dn/tests/Foo.Tests/Helpers.cs)" ]'
# the filter names the whole class: MyBarServiceTests and BarServiceTests2 are not pulled in
mkfile dn/src/BarService.cs; mkcs dn/tests/Foo.Tests/BarServiceTests.cs BarServiceTests Foo.Tests
t "dotnet: namespaced class -> .Class. filter" '[ "$(cmds dn/src/BarService.cs)" = "dotnet test dn/tests/Foo.Tests/Foo.Tests.csproj --filter ${SQ}FullyQualifiedName~.BarServiceTests.${SQ} --logger ${SQ}console;verbosity=minimal${SQ}" ]'
# the file name must match a class in it, or the filter matches nothing and dotnet exits 0
mkfile dn/src/Qux.cs; mkfile dn/tests/Foo.Tests/QuxTests.cs 'namespace Foo.Tests;
public class SomethingElse { }'
t "dotnet: no class named like the file -> unmapped" '[ -z "$(cmds dn/src/Qux.cs)" ] && map_tests dn/src/Qux.cs | jq -r ".unmapped[0].reason" | grep -q "no class QuxTests"'
# names that only end in the letters "test" are not test classes (the stem rule is case-sensitive)
mkfile dn/src/Latest.cs; mkfile dn/src/Contest/Round.cs
t "dotnet: Latest.cs is not a test"       '[ -z "$(cmds dn/src/Latest.cs)" ] && [ "$(unm dn/src/Latest.cs)" = "dn/src/Latest.cs" ] && map_tests dn/src/Latest.cs | jq -r ".unmapped[0].reason" | grep -q "no LatestTests.cs"'
t "dotnet: a Contest/ folder is not a test project" '! map_tests dn/src/Contest/Round.cs | jq -r ".unmapped[0].reason" | grep -q "test project"'
# a class name from a file name stays one shell word
mkfile 'dn/src/Q$(id).cs'; mkcs 'dn/tests/Foo.Tests/Q$(id)Tests.cs' 'Q$(id)Tests' Foo.Tests
t "dotnet: \$() in a file name is quoted"  '[ "$(cmds "dn/src/Q\$(id).cs")" = "dotnet test dn/tests/Foo.Tests/Foo.Tests.csproj --filter '"'"'FullyQualifiedName~.Q\$(id)Tests.'"'"' --logger '"'"'console;verbosity=minimal'"'"'" ]'
t "dotnet: logger value is quoted (its ; would split the command)" 'cmds dn/src/FooService.cs | grep -qF -- "--logger ${SQ}console;verbosity=minimal${SQ}"'
t "README explains the quiet dotnet logger" 'grep -q "verbosity=minimal" "$REPO/README.md" && grep -q "VSTest" "$REPO/README.md"'
# several equally close test files: say so, never guess
mkfile amb/Zed.cs; mkcs amb/t1/ZedTests.cs ZedTests; mkfile amb/t1/T.csproj; mkcs amb/t2/ZedTests.cs ZedTests; mkfile amb/t2/T.csproj
t "dotnet: equally close tests -> unmapped" '[ -z "$(cmds amb/Zed.cs)" ] && map_tests amb/Zed.cs | jq -r ".unmapped[0].reason" | grep -q "equally close"'
mkfile near/a/Y.cs; mkcs near/a/tests/YTests.cs YTests; mkfile near/a/tests/T.csproj; mkcs far/b/YTests.cs YTests; mkfile far/b/T.csproj
t "dotnet: the closest same-named test wins" '[ "$(cmds near/a/Y.cs)" = "dotnet test near/a/tests/T.csproj --filter ${SQ}FullyQualifiedName~YTests.${SQ} --logger ${SQ}console;verbosity=minimal${SQ}" ]'
# solution files count when no project sits above the test
mkfile sl/App.sln; mkfile sl/src/Wid.cs; mkcs sl/tests/WidTests.cs WidTests; mkfile sx/App.slnx; mkfile sx/Gad.cs; mkcs sx/GadTests.cs GadTests
t "dotnet: .sln marker"                   '[ "$(cmds sl/src/Wid.cs | cut -d" " -f3)" = "sl/App.sln" ]'
t "dotnet: .slnx marker"                  '[ "$(cmds sx/Gad.cs | cut -d" " -f3)" = "sx/App.slnx" ]'
# pytest
mkfile py/pyproject.toml; mkfile py/pkg/foo.py; mkfile py/tests/test_foo.py; mkfile py/pkg/bar.py; mkfile py/tests/baz_test.py
t "pytest: source -> test_<name>.py"      '[ "$(cmds py/pkg/foo.py)" = "python3 -m pytest py/tests/test_foo.py" ]'
t "pytest: *_test.py maps to itself"      '[ "$(cmds py/tests/baz_test.py)" = "python3 -m pytest py/tests/baz_test.py" ]'
t "pytest: no test -> unmapped"           '[ -z "$(cmds py/pkg/bar.py)" ] && [ "$(unm py/pkg/bar.py)" = "py/pkg/bar.py" ]'
mkfile 'py/pkg/a$(x).py'; mkfile 'py/tests/test_a$(x).py'
t "pytest: \$() in a file name is quoted"  '[ "$(cmds "py/pkg/a\$(x).py")" = "python3 -m pytest '"'"'py/tests/test_a\$(x).py'"'"'" ]'
mkfile -x/pyproject.toml; mkfile -x/m.py; mkfile -x/test_m.py
t "path starting with - gets ./ and needs --" '[ "$(map_tests -- -x/m.py | jq -r ".commands[0].cmd")" = "python3 -m pytest ./-x/test_m.py" ]'
t "path starting with - without -- is an option error" '! map_tests -x/m.py >/dev/null 2>&1'
# mixed repo: each file gets its own runner
t "mixed repo: one command per file"      '[ "$(cmds libs/demo/src/a.ts py/pkg/foo.py v/m.ts | wc -l | tr -d " ")" = 3 ]'
# never widen
ALL="$(map_tests libs/demo/src/a.ts libs/demo/src/b.ts v/m.ts j/k.js dn/src/FooService.cs dn/src/ProtestService.cs py/pkg/foo.py py/pkg/bar.py README.md)"
# Every emitted command must match one narrow shape (one project + one file, or one filter); anything else fails.
narrow() { grep -Evx '(pnpm|yarn|npx|bunx) nx test [^ ]+ -- [^ ]+\.[A-Za-z]+|(pnpm exec|yarn|npx|bunx) vitest run [^ ]+\.[A-Za-z]+ --no-coverage|(pnpm exec|yarn|npx|bunx) jest [^ ]+\.[A-Za-z]+|dotnet test [^ ]+\.(csproj|sln|slnx) --filter [^ ]+ --logger '"'"'console;verbosity=minimal'"'"'|python3 -m pytest [^ ]+\.py' >/dev/null && return 1; return 0; }
for c in 'pnpm nx affected -t test' 'pnpm nx run-many -t test' 'pnpm run lint' 'dotnet test x.csproj' "dotnet test x.csproj --filter 'X.'" 'python3 -m pytest' 'python3 -m pytest tests' 'npx vitest run' 'pnpm exec vitest run --no-coverage' 'npm test' 'npx jest' 'pnpm nx test demo' 'yarn vitest run a.spec.ts --no-coverage && rm -rf x'; do
  t "narrow() rejects: $c"                '! printf "%s\n" "$c" | narrow'
done
t "narrow() accepts a real command"       'printf "%s\n" "pnpm nx test demo -- libs/demo/src/a.spec.ts" | narrow'
t "every emitted command is narrow"       '[ "$(printf "%s" "$ALL" | jq -r ".commands[].cmd" | wc -l | tr -d " ")" -ge 5 ] && printf "%s" "$ALL" | jq -r ".commands[].cmd" | narrow'
t "unmapped files carry no command"       '[ "$(printf "%s" "$ALL" | jq "[.unmapped[] | has(\"cmd\")] | any")" = false ]'
# explicit paths must stay under the root
t "path outside the root (../) -> unmapped" '[ -z "$(cmds ../outside.py)" ] && [ "$(unm ../outside.py)" = "../outside.py" ] && map_tests ../outside.py | jq -r ".unmapped[0].reason" | grep -q "outside the root"'
t "absolute path outside the root -> unmapped" '[ -z "$(cmds /etc/hosts.py)" ] && map_tests /etc/hosts.py | jq -r ".unmapped[0].reason" | grep -q "outside the root"'
t "absolute path inside the root still maps" '[ "$(cmds "$R/py/pkg/foo.py")" = "python3 -m pytest py/tests/test_foo.py" ]'
t "sneaky a/../../x -> unmapped"          '[ -z "$(cmds py/../../x.py)" ]'
# --from-git: changed + untracked, in a repo path with spaces
G="$W/ta git"; mkdir -p "$G"; git -C "$G" init -q
mkdir -p "$G/src"; echo a > "$G/src/a.py"; echo '[tool]' > "$G/pyproject.toml"; echo t > "$G/test_a.py"
git -C "$G" add -A; git -C "$G" -c user.name=t -c user.email=t@example.com commit -qm init
echo b >> "$G/src/a.py"; echo n > "$G/test_new.py"
t "--from-git: modified + untracked"      '[ "$(cd "$G" && python3 -I "$MAP_TESTS" --from-git | jq -r ".commands[].cmd" | sort | tr "\n" ";")" = "python3 -m pytest test_a.py;python3 -m pytest test_new.py;" ]'
mkdir -p "$G/pkg"; echo '[tool]' > "$G/pkg/pyproject.toml"; echo a > "$G/pkg/ação.py"; echo t > "$G/pkg/test_ação.py"
t "--from-git: non-ASCII names are not mangled" '[ "$(cd "$G" && python3 -I "$MAP_TESTS" --from-git | jq -r ".commands[].cmd" | grep -c "test_ação.py")" = 1 ] && ! (cd "$G" && python3 -I "$MAP_TESTS" --from-git) | grep -q "deleted or missing"'
t "--from-git from a subdir uses the repo top" '[ "$(cd "$G/pkg" && python3 -I "$MAP_TESTS" --from-git | jq -r ".commands | length")" = 3 ]'
t "--from-git --root subdir uses the repo top" '[ "$(python3 -I "$MAP_TESTS" --from-git --root "$G/pkg" | jq -r ".commands | length")" = 3 ]'
# a repo with no commit yet: staged and unstaged edits of indexed files both show up
N="$W/no head"; mkdir -p "$N"; git -C "$N" init -q
printf '[tool.pytest]\n' > "$N/pyproject.toml"; printf 'x\n' > "$N/a.py"; printf 'x\n' > "$N/test_a.py"
git -C "$N" add -A; printf 'y\n' >> "$N/a.py"
t "--from-git without HEAD maps indexed files" '[ "$(cd "$N" && python3 -I "$MAP_TESTS" --from-git | jq -r ".commands[].cmd")" = "python3 -m pytest test_a.py" ]'
t "--from-git outside a repo exits 2"     '(cd "$W" && python3 -I "$MAP_TESTS" --from-git >/dev/null 2>&1; [ $? -eq 2 ])'
t "needs paths or --from-git"             '! python3 -I "$MAP_TESTS" >/dev/null 2>&1'
fi

# --- findings (fix-finding) ----------------------------------------------------------------
if begin "findings"; then
FINDINGS_PY="$REPO/skills/fix-finding/scripts/findings.py"
F="$W/fi dir"; mkdir -p "$F"
findings_py() { python3 -I "$FINDINGS_PY" "$@"; }
cat > "$F/r.md" <<'MD'
# Review 001

Intro text with a | pipe and a table below.

| Item | Note |
|------|------|
| a | b |

| Effort | # | Status | Criticality | Type | Finding | File:line |
|--------|---|--------|-------------|------|---------|-----------|
| S | #1 | Fixed | Critical | security | Open redirect in `a\|b` | src/A.cs:1 |
| M | 2 |  | High | general bug | Null deref \| crash | src/B.cs:2 |
| S | 3 | open | Medium | style/best practice | Dead code | src/C.cs:3 |
| S | 4 | in progress | Low | performance | Slow loop | src/D.cs:4 |
| S | 5 | fixed (no test: config only) | Low | style/best practice | Typo | src/E.cs:5 |
| S | 6 |  wontfix  | Low | style/best practice | Naming | src/F.cs:6 |
| S | 7 | Won't fix | Low | style/best practice | Naming 2 | src/G.cs:7 |
| S | 8 | Done | Low | style/best practice | Done one | src/H.cs:8 |

Trailing text | not a row.
MD
t "open ids: empty, open, in progress"   '[ "$(findings_py list-open "$F/r.md" --ids | jq -c .)" = "[\"2\",\"3\",\"4\"]" ]'
t "columns found by header name"          '[ "$(findings_py list-open "$F/r.md" | jq -r ".[0] | [.id,.criticality,.type,.location,.effort] | join(\"/\")")" = "2/High/general bug/src/B.cs:2/M" ]'
t "escaped pipe stays in the cell"        '[ "$(findings_py list-open "$F/r.md" | jq -r ".[0].finding")" = "Null deref \\| crash" ]'
printf '%s\n' '| # | Criticality | Finding | Status |' '|---|---|---|---|' '| 1 | High | Pipe in `a|b` here |  |' '| 2 | Low | Stray ` tick | open |' '| 3 | Low | After | |' > "$F/bt.md"
t "backticked pipe does not split"        '[ "$(findings_py list-open "$F/bt.md" | jq -r ".[0].finding")" = "Pipe in \`a|b\` here" ] && [ "$(findings_py list-open "$F/bt.md" | jq -r ".[0].status")" = "" ]'
t "unbalanced backtick does not break the file" '[ "$(findings_py list-open "$F/bt.md" --ids | jq -c .)" = "[\"1\",\"2\",\"3\"]" ] && [ "$(findings_py list-open "$F/bt.md" | jq -r ".[1].status")" = open ]'
t "other tables and text ignored"         '[ "$(findings_py list-open "$F/r.md" | jq length)" = 3 ]'
t "all-resolved lists what is open"       '[ "$(findings_py all-resolved "$F/r.md")" = "open: 2 3 4" ]'
cp "$F/r.md" "$F/w.md"
findings_py set-status "$F/w.md" '#2' 'fixed (no test: example)'
t "set-status changes exactly one line"   '[ "$(diff "$F/r.md" "$F/w.md" | grep -c "^>")" = 1 ] && grep -q "^| M | 2 | fixed (no test: example) | High" "$F/w.md"'
t "set-status: row now closed"            '[ "$(findings_py list-open "$F/w.md" --ids | jq -c .)" = "[\"3\",\"4\"]" ]'
findings_py set-status "$F/w.md" 3 'a|b'
t "set-status escapes a pipe"             'grep -q "| a\\\\|b |" "$F/w.md"'
# a symlinked review file stays a symlink and the target is updated
mkdir -p "$F/real"; cp "$F/r.md" "$F/real/r.md"; ln -s real/r.md "$F/link.md"
findings_py set-status "$F/link.md" 3 Fixed
t "set-status writes through a symlink"   '[ -L "$F/link.md" ] && grep -q "^| S | 3 | Fixed |" "$F/real/r.md"'
# CRLF kept
sed 's/$/\r/' "$F/r.md" > "$F/crlf.md"; cp "$F/crlf.md" "$F/crlf2.md"
findings_py set-status "$F/crlf2.md" 3 Fixed
t "CRLF preserved"                        '[ "$(grep -c $"\r$" "$F/crlf2.md")" = "$(wc -l < "$F/crlf2.md" | tr -d " ")" ] && [ "$(diff "$F/crlf.md" "$F/crlf2.md" | grep -c "^>")" = 1 ]'
# errors leave the file untouched
sum0="$(cksum < "$F/r.md")"
t "unknown id: error, file unchanged"     '! findings_py set-status "$F/r.md" 99 Fixed 2>/dev/null && [ "$(cksum < "$F/r.md")" = "$sum0" ]'
sed 's/^| S | 3 |/| S | 2 |/' "$F/r.md" > "$F/dup.md"; sumd="$(cksum < "$F/dup.md")"
t "duplicate ids: error, file unchanged"  '! findings_py set-status "$F/dup.md" 2 Fixed 2>/dev/null && ! findings_py list-open "$F/dup.md" >/dev/null 2>&1 && [ "$(cksum < "$F/dup.md")" = "$sumd" ]'
printf '| # | Criticality | Finding |\n|---|---|---|\n| 1 | High | x |\n' > "$F/nostatus.md"
printf '%s\n' '| # | Criticality | Finding | Status |' '|---|---|---|---|' '| 1 | High | a|b | open |' > "$F/extra.md"; sumx="$(cksum < "$F/extra.md")"
t "extra cells (unescaped pipe): error, file unchanged" '! findings_py set-status "$F/extra.md" 1 Fixed 2>/dev/null && ! findings_py list-open "$F/extra.md" >/dev/null 2>&1 && [ "$(cksum < "$F/extra.md")" = "$sumx" ]'
printf '%s\n' '| # | Criticality | Finding | Status |' '|---|---|---|---|' '| 1 | High | a | fixedup |' '| 2 | High | b | doneness |' '| 3 | High | c | wontfixed |' '| 4 | High | d | unfixed |' > "$F/prefix.md"
t "closed means Status starts with the word (fixedup, doneness, wontfixed)" '[ "$(findings_py list-open "$F/prefix.md" --ids | jq -c .)" = "[\"4\"]" ]'
t "missing Status column: error"          '! findings_py list-open "$F/nostatus.md" >/dev/null 2>&1'
printf '| # | Criticality | Status |\n|---|---|---|\n' > "$F/empty.md"
t "0 rows: empty list, not resolved"      '[ "$(findings_py list-open "$F/empty.md" | jq length)" = 0 ] && ! findings_py all-resolved "$F/empty.md" >/dev/null'
printf '| # | Criticality | Status |\n|---|---|---|\n| 1 | High | Fixed |\n' > "$F/done.md"
t "all closed: all-resolved exits 0"      'findings_py all-resolved "$F/done.md" >/dev/null'
t "missing file: error"                   '! findings_py list-open "$F/none.md" >/dev/null 2>&1'
t "bad usage exits 2"                     'findings_py >/dev/null 2>&1; [ $? -eq 2 ]'
fi

# --- ado-remote (ado-deliver) --------------------------------------------------------------
if begin "ado-remote"; then
ADO_REMOTE_PY="$REPO/skills/ado-deliver/scripts/ado_remote.py"
ado_remote() { python3 -I "$ADO_REMOTE_PY" "$@"; }
WANT='{"org_url":"https://dev.azure.com/example-org","project":"Sample Project","repo":"demo-repo"}'
for u in 'https://dev.azure.com/example-org/Sample%20Project/_git/demo-repo' \
         'https://someone@dev.azure.com/example-org/Sample%20Project/_git/demo-repo/' \
         'https://dev.azure.com/example-org/Sample%20Project/_git/demo-repo.git' \
         'git@ssh.dev.azure.com:v3/example-org/Sample%20Project/demo-repo' \
         'ssh://git@ssh.dev.azure.com:22/v3/example-org/Sample%20Project/demo-repo' \
         'example-org@vs-ssh.visualstudio.com:v3/example-org/Sample Project/demo-repo' \
         'https://example-org.visualstudio.com/Sample%20Project/_git/demo-repo' \
         'https://example-org.visualstudio.com/DefaultCollection/Sample%20Project/_git/demo-repo'; do
  t "parse $u" '[ "$(ado_remote parse "$u" | jq -cS .)" = "$(printf "%s" "$WANT" | jq -cS .)" ]'
done
t "project defaults to repo when URL has no project" '[ "$(ado_remote parse https://dev.azure.com/example-org/_git/demo-repo | jq -r .project)" = demo-repo ]'
t "GitHub URL: exit 2, empty stdout"      '[ -z "$(ado_remote parse https://github.com/example/demo.git 2>/dev/null)" ] && ! ado_remote parse https://github.com/example/demo.git >/dev/null 2>&1'
t "error hides credentials"               '! ado_remote parse https://user:secret@github.com/a/b 2>&1 | grep -q secret'
t "garbage URL: exit 2"                   '! ado_remote parse "" >/dev/null 2>&1'
t "non-ASCII project name parses"         '[ "$(ado_remote parse "https://dev.azure.com/example-org/Gest%C3%A3o/_git/demo-repo" | jq -r .project)" = "Gestão" ]'
t "non-ASCII repo name parses"            '[ "$(ado_remote parse "git@ssh.dev.azure.com:v3/example-org/Sample%20Project/Café" | jq -r .repo)" = "Café" ]'
# names reach shell arguments, so shell characters in a URL are refused
for u in 'https://dev.azure.com/org$(id)/P/_git/r' 'https://dev.azure.com/o/P%3Bls/_git/r' 'https://dev.azure.com/o/P/_git/r%60x%60' \
         'https://dev.azure.com/o/-P/_git/r' 'git@ssh.dev.azure.com:v3/o/P/r%20%26%20x'; do
  t "parse refuses $u" '[ -z "$(ado_remote parse "$u" 2>/dev/null)" ] && ! ado_remote parse "$u" >/dev/null 2>&1'
done
# the SKILL feeds `git remote get-url origin` (the fetch URL) to parse; the push URL may differ and is not an Azure DevOps URL here
GR="$W/ado repo"; mkdir -p "$GR"; git -C "$GR" init -q
git -C "$GR" remote add origin 'https://dev.azure.com/example-org/Sample%20Project/_git/demo-repo'
git -C "$GR" remote set-url --push origin "$W/bare.git"
t "fetch URL of origin parses to the expected triple" '[ "$(ado_remote parse "$(git -C "$GR" remote get-url origin)" | jq -cS .)" = "$(printf "%s" "$WANT" | jq -cS .)" ]'
t "push URL differs and is not parsed"    '[ "$(git -C "$GR" remote get-url --push origin)" = "$W/bare.git" ] && ! ado_remote parse "$(git -C "$GR" remote get-url --push origin)" >/dev/null 2>&1'
# work item from branch
for pair in 'feature/AB#12-x:12' 'release/2024/wi-77:77' 'fix/#2024-x:2024' 'fix/wi_5-login:5' 'wi-9:9'; do
  t "wi-from-branch ${pair%%:*}"          '[ "$(ado_remote wi-from-branch "${pair%%:*}")" = "${pair##*:}" ]'
done
# only #N and wi-N count: a bare number or a task-/bug-/pbi- prefix is a guess, not an id
for b in main release/2024-01-15 release/2024-01 v1.2.3 release/1.2 hotfix/20240115 feature/login release/2024 2.0-beta us-2fa my-bug2fa \
         fix/1234-login-bug feature/task-77-x users/me/55 bug_9_crash fix/2045-login feature/12-update-2024-01 wi-7a; do
  t "wi-from-branch ignores $b"           '! ado_remote wi-from-branch "$b" >/dev/null && [ -z "$(ado_remote wi-from-branch "$b")" ]'
done
# SKILL step order: nothing remote is written before the one confirmation, and git runs at the repo root
SK="$REPO/skills/ado-deliver/SKILL.md"
line() { grep -n "$1" "$SK" | head -1 | cut -d: -f1; }
t "work item is created after the confirmation" '[ -n "$(line "Confirm once")" ] && [ -n "$(line "az boards work-item create")" ] && [ "$(line "Confirm once")" -lt "$(line "az boards work-item create")" ]'
t "confirmation names the work item to create" 'grep -A1 "Confirm once" "$SK" | grep -q "work item"'
t "repo root before the prepare-pr check" '[ -n "$(line "git rev-parse --show-toplevel")" ] && [ "$(line "git rev-parse --show-toplevel")" -lt "$(line ".claude/skills/prepare-pr")" ]'
# work item from commit text on stdin
t "wi-from-commits finds #N"              '[ "$(printf "fix: #88 thing\n\nbody\n" | ado_remote wi-from-commits)" = 88 ]'
t "wi-from-commits ignores html entities and words" '! printf "a &#39; b\nissue 12\nabc#5\n" | ado_remote wi-from-commits >/dev/null'
# id and type reach shell arguments: validated, not trusted
t "wi-id accepts digits and #"            '[ "$(ado_remote wi-id "#4321")" = 4321 ] && [ "$(ado_remote wi-id 7)" = 7 ]'
for v in '' 'abc' '12;ls' '$(id)' '12345678' '1 2'; do t "wi-id rejects '$v'" '! ado_remote wi-id "$v" >/dev/null 2>&1'; done
for v in Task Bug 'User Story'; do t "wi-type accepts $v" '[ "$(ado_remote wi-type "$v")" = "$v" ]'; done
for v in 'Task; ls' '$(id)' 'task' '' 'Epic' 'Feature' 'Issue' 'Requirement' 'Product Backlog Item'; do t "wi-type rejects '$v'" '! ado_remote wi-type "$v" >/dev/null 2>&1'; done
# branch and commit names
t "slug"                                  '[ "$(ado_remote slug fix "Handle Null User!")" = "fix/handle-null-user" ]'
t "slug is capped near 40 chars"          '[ "$(ado_remote slug feat "a very long description of the sample change that goes on and on" | wc -c)" -le 46 ]'
t "slug keeps a word that ends exactly at 40 chars" '[ "$(ado_remote slug fix "aaaaaaaaaa bbbbbbbbbb cccccccccc ddddddd eeee")" = "fix/aaaaaaaaaa-bbbbbbbbbb-cccccccccc-ddddddd" ]'
t "slug drops only a partial word"        '[ "$(ado_remote slug fix "aaaaaaaaaa bbbbbbbbbb cccccccccc dddddddddd")" = "fix/aaaaaaaaaa-bbbbbbbbbb-cccccccccc" ]'
t "slug rejects a bad type"               '! ado_remote slug nope x >/dev/null 2>&1'
t "slug rejects empty text"               '! ado_remote slug fix "!!!" >/dev/null 2>&1'
t "commit-msg full"                       '[ "$(ado_remote commit-msg feat api 42 "add thing")" = "feat(api): #42 add thing" ]'
t "commit-msg without scope and wi"       '[ "$(ado_remote commit-msg docs "" "" "update notes")" = "docs: update notes" ]'
t "commit-msg accepts #42"                '[ "$(ado_remote commit-msg fix core "#42" "x")" = "fix(core): #42 x" ]'
t "commit-msg keeps \$ and backticks verbatim" '[ "$(ado_remote commit-msg fix core 42 '"'"'use $(x) and `y`'"'"')" = '"'"'fix(core): #42 use $(x) and `y`'"'"' ]'
t "commit-msg rejects bad scope"          '! ado_remote commit-msg fix "a b" 42 x >/dev/null 2>&1'
t "commit-msg rejects bad type"           '! ado_remote commit-msg feature api 42 x >/dev/null 2>&1'
t "commit-msg rejects multi-line"         '! ado_remote commit-msg fix api 42 "$(printf "a\nb")" >/dev/null 2>&1'
t "commit-msg rejects bad wi"             '! ado_remote commit-msg fix api abc x >/dev/null 2>&1'
t "usage exits 2"                         'ado_remote >/dev/null 2>&1; [ $? -eq 2 ]'
ADO_SKILL="$REPO/skills/ado-deliver/SKILL.md"
t "ado-deliver: prepare-pr check comes before the confirmation" '[ "$(grep -n "^[0-9]*\. \*\*Check for a PR hand-off" "$ADO_SKILL" | cut -d: -f1)" -lt "$(grep -n "^[0-9]*\. \*\*Confirm once" "$ADO_SKILL" | cut -d: -f1)" ]'
t "ado-deliver: PR title is the commit subject, defined once" 'grep -q "^[0-9]*\. \*\*Commit\.\*\*.*<subject>" "$ADO_SKILL" && grep -q "^[0-9]*\. \*\*PR\.\*\*.*--title .<subject>." "$ADO_SKILL" && ! grep -q "^[0-9]*\. \*\*PR\.\*\*.*--title .<message>." "$ADO_SKILL"'
t "collaboration.md records that typing /ado-deliver is the request to commit" 'grep -q "/ado-deliver" "$REPO/core/collaboration.md"'
t "ado-deliver cites collaboration.md for the commit decision" 'grep -q "request to commit.*collaboration.md" "$ADO_SKILL"'
t "ado-deliver: step references point at the check" 'n=$(grep "^[0-9]*\. \*\*Check for a PR hand-off" "$ADO_SKILL" | cut -d. -f1); grep -q "Unless step $n found" "$ADO_SKILL" && ! grep -q "check for it now" "$ADO_SKILL"'
t "ado-deliver: every az call in the steps prints only what it needs" '[ -z "$(sed -n "/^## Steps/,/^## Why/p" "$ADO_SKILL" | grep -o "\`az [^\`]*\`" | grep -v "az login\|az extension add\|az devops configure\|^.az repos.$" | grep -v -- "--query\|-o none")" ]'
t "ado-deliver: new work item id read with --query id -o tsv" 'grep -q "az boards work-item create .*--query id -o tsv" "$ADO_SKILL"'
t "allowed-tools never pre-approves git commit" '! sed -n "/^allowed-tools:/p" "$REPO/skills/ado-deliver/SKILL.md" | grep -q "git commit"'
fi

# --- patch-benai-mods ---------------------------------------------------------------------
if begin "patch-benai-mods"; then
PB="$W/pb"; PATCH="$REPO/tools/patch-benai-mods.sh"
mod() { # <dir>: a made-up stand-in for the handoff mod's register.tsx
  mkdir -p "$1/hooks"
  printf '%s\n' "const NAME = 'handoff'" \
    "await \$.command.register({ name: 'handoff', description: 'Write it now' })" \
    "on('command.run', { command: 'handoff' }, async \$ => {})" \
    "on('ui.press', { plugin: 'handoff', element: 'copy' }, f)" > "$1/hooks/register.tsx"
}
mod "$PB/a"; mod "$PB/b"
"$PATCH" "$PB/a" "$PB/b" >"$PB/out" 2>&1; rc=$?
t "patch exits 0"                         '[ $rc -eq 0 ]'
t "command registered as handoff-now"     'grep -q "name: .handoff-now., description" "$PB/a/hooks/register.tsx" && grep -q "name: .handoff-now." "$PB/b/hooks/register.tsx"'
t "command handler renamed"               'grep -q "{ command: .handoff-now. }" "$PB/a/hooks/register.tsx"'
t "mod name and ui plugin id untouched"   'grep -q "^const NAME = .handoff.$" "$PB/a/hooks/register.tsx" && grep -q "plugin: .handoff., element" "$PB/a/hooks/register.tsx"'
cp "$PB/a/hooks/register.tsx" "$PB/a.before"
"$PATCH" "$PB/a" >"$PB/out2" 2>&1; rc=$?
t "second run: no change, says already patched" '[ $rc -eq 0 ] && cmp -s "$PB/a.before" "$PB/a/hooks/register.tsx" && grep -q "already patched" "$PB/out2"'
mod "$PB/c"; mkdir -p "$PB/d/hooks"; echo "something else" > "$PB/d/hooks/register.tsx"; cp "$PB/c/hooks/register.tsx" "$PB/c.before"
"$PATCH" "$PB/c" "$PB/d" >/dev/null 2>"$PB/err"; rc=$?
t "unknown mod version: exits 1, names it" '[ $rc -eq 1 ] && grep -q "$PB/d" "$PB/err"'
t "unknown mod version: nothing patched"   'cmp -s "$PB/c.before" "$PB/c/hooks/register.tsx"'
t "missing folder fails"                  '! "$PATCH" "$PB/none" >/dev/null 2>&1'
t "no leftover sed backups"               '[ -z "$(find "$PB" -name "*.bak")" ]'
fi

# --- check-ai-config ----------------------------------------------------------------------
if begin "check-ai-config"; then
t "check_ai_config isolated suite" 'python3 -IB -m unittest discover -s "$REPO/tests" -p test_check_ai_config.py'
t "README testing table lists check-ai-config" 'grep -q "^| .check-ai-config. |" "$REPO/README.md"'
fi

# --- sync-ai-config -----------------------------------------------------------------------
if begin "sync-ai-config"; then
t "sync_ai_config isolated suite" 'python3 -IB -m unittest discover -s "$REPO/tests" -p test_sync_ai_config.py'
t "README testing table lists sync-ai-config" 'grep -q "^| .sync-ai-config. |" "$REPO/README.md"'
fi

# --- concepts -----------------------------------------------------------------------------
if begin "concepts"; then
CON="$REPO/concepts"
broken_links() { # prints every relative link target under <dir> that does not exist
  local f l
  find "$1" -name '*.md' | while IFS= read -r f; do
    grep -oE '\]\([^)#]+' "$f" | sed 's/^](//' | grep -vE '^https?:' | while IFS= read -r l; do
      [ -e "$(dirname "$f")/$l" ] || printf '%s -> %s\n' "$f" "$l"
    done
  done
}
mkdir -p "$W/con"; printf '[x](missing.md)\n' > "$W/con/a.md"
t "a broken link is detected"             '[ -n "$(broken_links "$W/con")" ]'
t "relative links resolve"                '[ -z "$(broken_links "$CON")" ] || { broken_links "$CON"; false; }'
for f in "$CON"/*.md; do
  n="$(basename "$f")"; [ "$n" = README.md ] && continue
  t "concepts/README.md lists $n"         'grep -qF "]($n)" "$CON/README.md"'
done
for p in new-project ongoing-project; do
  t "$p.md points to the principle docs"  'grep -qF "personal-ai-settings/concepts/principle-docs.md" "$REPO/prompts/$p.md"'
done
fi

# --- runner (this script's section filter) -------------------------------------------------
if begin "runner"; then
"$REPO/tools/test.sh" no-such-section >/dev/null 2>"$W/runner.err"; rc=$?
t "unknown section exits 2 and names it"  '[ $rc -eq 2 ] && grep -q "unknown section .no-such-section." "$W/runner.err"'
"$REPO/tools/test.sh" ado-remote findings >"$W/runner.out" 2>&1
t "named sections run only their checks"  'grep -qx "ado-remote" "$W/runner.out" && grep -qx "findings" "$W/runner.out" && ! grep -Eqx "guard.sh|install.sh|test-affected|runner" "$W/runner.out"'
t "named sections still pass"             'grep -q "fail=0" "$W/runner.out"'
fi

echo "pass=$pass fail=$fail"
[ "$fail" -eq 0 ]
