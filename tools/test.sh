#!/usr/bin/env bash
# Smoke tests for the repo's executable parts. Zero dependencies beyond the tools they test.
#
#   ./tools/test.sh
#
# Covers: dotnet-master guard.sh (project detection, secret files, rm in command position,
# force-push and deletes of main/master: refspecs, wildcards, :, @/HEAD, --all/--mirror/--tags,
# cd before the push, push.default, remote.<name>.push),
# tools/claude-agent.py (model/tools conversion), install.sh (install, links, conflicts,
# --remove) and each skill's scripts/validate_skill.py.
# Works only in mktemp directories and on a copy of the repo: your ~/.claude is never touched.
# Exit 0 = all passed. Requires bash, git, jq, python3, rsync.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GUARD="$REPO/skills/dotnet-master/scripts/guard.sh"
for c in git jq python3 rsync; do
  command -v "$c" >/dev/null || { echo "error: $c not found" >&2; exit 2; }
done

W="$(mktemp -d)"
trap 'rm -rf "$W"' EXIT
pass=0 fail=0

t() { # <name> <condition, evaluated>
  if eval "$2"; then pass=$((pass + 1)); else fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; fi
}
section() { printf '%s\n' "$1"; }

# --- guard.sh -----------------------------------------------------------------------------
section "guard.sh"
decision() { # <cwd> <tool> <input-key> <value> -> deny | ask | allow
  local d
  d="$(jq -n --arg c "$1" --arg t "$2" --arg k "$3" --arg v "$4" \
        '{tool_name:$t, cwd:$c, tool_input:{($k):$v}}' | "$GUARD" \
        | jq -r '.hookSpecificOutput.permissionDecision // empty' 2>/dev/null)"
  printf '%s' "${d:-allow}"
}
NET="$W/net"; PLAIN="$W/plain"; mkdir -p "$NET" "$PLAIN"; touch "$NET/App.slnx"
# Your own ~/.gitconfig (push.default, ...) must not change what the guard sees.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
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

# --- claude-agent.py ----------------------------------------------------------------------
section "claude-agent.py"
C="$W/conv"; mkdir -p "$C/in" "$C/out"
agent() { printf -- '---\nname: %s\nmodel: %s\ntools: %s\n---\nbody\n' "$2" "$3" "$4" > "$C/in/$1.md"; }
agent copilot  a '["Claude Sonnet 5.5 (anthropic)", "GPT-6.2 Sol (copilot)", "Gemini 4 Neon (copilot)", "Gemini 4 Neon (gemini)"]' '[vscode, execute, read, search]'
agent empty    b 'claude-sonnet-5-5' '[]'
agent unmapped c '["Claude Sonnet 5.5 (anthropic)"]' '[vscode, github/foo]'
agent claude   d 'claude-sonnet-5-5' 'Read, mcp__srv__do'
printf -- '---\r\nname: e\r\nmodel: ["Claude Haiku 5.5 (anthropic)"]\r\ntools: [read]\r\n---\r\nbody\r\n' > "$C/in/crlf.md"
python3 -I "$REPO/tools/claude-agent.py" "$C/in" "$C/out" 2>"$C/err"
t "Copilot model -> first Claude entry"  'grep -qx "model: claude-sonnet-5-5" "$C/out/copilot.md"'
t "Copilot tools -> Claude tools"        'grep -qx "tools: Bash, Read, Grep, Glob" "$C/out/copilot.md"'
t "CRLF agent converted"                 'grep -qx "model: claude-haiku-5-5" "$C/out/crlf.md"'
t "tools: [] kept (omitting = all tools)" '! [ -e "$C/out/empty.md" ]'
t "unmapped tools line kept, not dropped" 'grep -qx "tools: \[vscode, github/foo\]" "$C/out/unmapped.md"'
t "unmapped tools warns"                 'grep -q "tools line kept as is" "$C/err"'
t "Claude-format agent (mcp__) not written" '! [ -e "$C/out/claude.md" ]'

# --- install.sh ---------------------------------------------------------------------------
section "install.sh"
R="$W/repo"; export CLAUDE_CONFIG_DIR="$W/claude"; A="$CLAUDE_CONFIG_DIR/agents"
rsync -a --exclude .git --exclude graphify-out --exclude .build "$REPO/" "$R/"
printf -- '---\nname: zz-test\ndescription: test\nrequires: plan-explorer, '\''plan-code'\'' # installed together\n---\nbody\n' \
  > "$R/agents/zz-test.md"
cd "$R"
./install.sh zz-test >/dev/null 2>&1
t "requires: with # comment and quotes"   '[ -L "$A/zz-test.md" ] && [ -L "$A/plan-explorer.md" ] && [ -L "$A/plan-code.md" ]'
t "list shows linked"                     './install.sh | grep -Eq "^zz-test .* linked$"'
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

# --- validate_skill.py --------------------------------------------------------------------
section "validate_skill.py"
for v in "$REPO"/skills/*/scripts/validate_skill.py; do
  s="$(basename "$(dirname "$(dirname "$v")")")"
  t "$s validates" 'python3 -I "$v" >"$W/v.out" 2>&1 || { cat "$W/v.out"; false; }'
done

echo "pass=$pass fail=$fail"
[ "$fail" -eq 0 ]
