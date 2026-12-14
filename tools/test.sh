#!/usr/bin/env bash
# Smoke tests for the repo's executable parts. Zero dependencies beyond the tools they test.
#
#   ./tools/test.sh
#
# Covers: dotnet-master guard.sh (project detection, secret files, rm, force-push),
# tools/claude-agent.py (model/tools conversion), install.sh (install, links, conflicts,
# --remove) and each skill's scripts/validate_skill.py.
# Works only in mktemp directories and on a copy of the repo: your ~/.claude is never touched.
# Exit 0 = all passed. Requires bash, jq, python3, rsync.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GUARD="$REPO/skills/dotnet-master/scripts/guard.sh"
for c in jq python3 rsync; do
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
for c in 'rm -rf bin/' 'rm -rf ./obj/' 'rm -rf ./tmp/' 'rm -rf bin obj' 'rm -r /' 'rm -f /' \
         'rm -rf /tmp/build' 'echo rm -rf; ls /' 'rm -rf src/*' 'dotnet clean'; do gb allow "$c"; done

# Force-push to main/master: flag before or after the refspec, or a + refspec.
for c in 'git push --force origin main' 'git push origin main --force' 'git push origin main -f' \
         'git push --force-with-lease origin main' 'git push --force-with-lease=main origin master' \
         'git push origin +main' 'git push origin +HEAD:refs/heads/main' 'git push -uf origin main' \
         'git -C repo push origin main --force' 'git fetch && git push origin HEAD:master -f'; do
  gb deny "$c"
done
for c in 'git push origin feature/login' 'git push origin main' 'git push --force origin feature/x' \
         'git push -u origin main' 'git commit -m "push main -f"' 'git push origin +feature/main-ui' \
         'git push --follow-tags origin main'; do gb allow "$c"; done

# Unchanged rules: destructive SQL, remote EF migrations.
gb deny 'psql -c "DROP TABLE users"'
gb ask  'dotnet ef database update --connection "Host=x.rds.amazonaws.com"'

# --- claude-agent.py ----------------------------------------------------------------------
section "claude-agent.py"
C="$W/conv"; mkdir -p "$C/in" "$C/out"
agent() { printf -- '---\nname: %s\nmodel: %s\ntools: %s\n---\nbody\n' "$2" "$3" "$4" > "$C/in/$1.md"; }
agent copilot  a '["Claude Sonnet 5.5 (anthropic)", "GPT-6.2 Sol (copilot)"]' '[vscode, execute, read, search]'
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

rm "$A/plan-code.md"; ln -s "../../repo/agents/plan-code.md" "$A/plan-code.md"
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
