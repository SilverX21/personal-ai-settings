"""Resolve the locations the tooling inspects. Pure computation: nothing is created."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

STATE_DIR_ENV = "PERSONAL_AI_SETTINGS_STATE_DIR"
CLAUDE_DIR_ENV = "CLAUDE_CONFIG_DIR"
APP_NAME = "personal-ai-settings"


@dataclass(frozen=True)
class Paths:
    repo: Path
    claude: Path
    agents: Path
    state: Path
    # (variable, value) pairs that were set but ignored because they were relative.
    ignored_env: tuple[tuple[str, str], ...] = ()

    @property
    def claude_skills(self) -> Path:
        return self.claude / "skills"

    @property
    def claude_agents(self) -> Path:
        return self.claude / "agents"

    @property
    def native_skills(self) -> Path:
        return self.agents / "skills"

    @property
    def native_lock(self) -> Path:
        return self.agents / ".skill-lock.json"

    @property
    def plugins_registry(self) -> Path:
        return self.claude / "plugins" / "installed_plugins.json"

    @property
    def marketplaces_registry(self) -> Path:
        return self.claude / "plugins" / "known_marketplaces.json"

    @property
    def live_settings(self) -> Path:
        return self.claude / "settings.json"

    def provider_dirs(self) -> tuple[Path, ...]:
        return (self.claude, self.agents)


def _absolute_env(environ, name: str) -> Path | None:
    value = environ.get(name)
    if value and os.path.isabs(value):
        return Path(value)
    return None


def default_state_dir(platform: str, environ, home: Path) -> Path:
    """Platform convention for per-user application state, outside provider directories."""
    if platform == "win32":
        base = _absolute_env(environ, "LOCALAPPDATA") or home / "AppData" / "Local"
    elif platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        # XDG: relative values must be ignored.
        base = _absolute_env(environ, "XDG_STATE_HOME") or home / ".local" / "state"
    return base / APP_NAME


def resolve_paths(repo: str | None = None, claude: str | None = None, agents: str | None = None,
                  state: str | None = None, *, environ=None, platform: str | None = None,
                  home: Path | None = None) -> Paths:
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    repo_path = Path(repo) if repo else Path(__file__).resolve().parents[2]
    claude_path = Path(claude) if claude else (_absolute_env(environ, CLAUDE_DIR_ENV) or home / ".claude")
    agents_path = Path(agents) if agents else home / ".agents"
    state_path = Path(state) if state else (_absolute_env(environ, STATE_DIR_ENV)
                                            or default_state_dir(platform, environ, home))
    # An explicit option replaces the variable, so the variable was not ignored.
    ignored = tuple((name, environ[name]) for name, explicit in ((CLAUDE_DIR_ENV, claude), (STATE_DIR_ENV, state))
                    if not explicit and environ.get(name) and _absolute_env(environ, name) is None)
    return Paths(repo=repo_path.absolute(), claude=claude_path.absolute(),
                 agents=agents_path.absolute(), state=state_path.absolute(), ignored_env=ignored)


def ignored_env_messages(paths: Paths) -> list[tuple[str, str]]:
    """(variable, actionable message) for each relative value that was ignored."""
    used = {CLAUDE_DIR_ENV: paths.claude, STATE_DIR_ENV: paths.state}
    messages = []
    for name, value in paths.ignored_env:
        shown = value if len(value) <= 80 else value[:77] + "..."
        messages.append((name, f"relative value {shown!r} ignored; using {used[name]}. "
                               f"Set an absolute path or unset {name}"))
    return messages


def state_dir_problem(paths: Paths) -> str | None:
    """The state directory must not live inside a provider-owned directory."""
    state = Path(os.path.realpath(paths.state))
    for provider in paths.provider_dirs():
        resolved = Path(os.path.realpath(provider))
        if state == resolved or resolved in state.parents:
            return f"state directory is inside provider-owned directory {provider}"
    return None
