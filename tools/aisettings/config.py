"""Resolve the locations the tooling inspects. Pure computation: nothing is created."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

STATE_DIR_ENV = "PERSONAL_AI_SETTINGS_STATE_DIR"
# Overrides the per-user coordination directory (profile locks and state bindings). A
# test-only seam: do not set it for real use (tools/README.md, docs/adr/0013 item 6).
COORD_DIR_ENV = "PERSONAL_AI_SETTINGS_COORD_DIR"
CLAUDE_DIR_ENV = "CLAUDE_CONFIG_DIR"
APP_NAME = "personal-ai-settings"


@dataclass(frozen=True)
class Paths:
    repo: Path
    claude: Path
    agents: Path
    state: Path
    # Per-user lock and binding location; never derived from --state-dir or --repo. None only
    # when it cannot be located (coordination_error says why): read-only commands still report,
    # every write is refused.
    coordination: Path | None
    # A relative CLAUDE_CONFIG_DIR value that was set but ignored.
    ignored_claude_dir: str | None = None
    coordination_error: str | None = None

    def __post_init__(self) -> None:
        # A relative coordination directory would put locks wherever the process runs, so
        # two writers could miss each other. Fail at construction instead.
        if self.coordination is None:
            if not self.coordination_error:
                raise ValueError("an unknown coordination directory needs a reason")
        elif not self.coordination.is_absolute():
            raise ValueError(f"coordination directory must be absolute, got {str(self.coordination)!r}")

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


class AccountHomeError(ValueError):
    """The account home cannot be determined; nothing that coordinates writers can run."""


def account_home() -> Path:
    """The account's home directory from the password database, not $HOME.

    Two writers of the same account that see different $HOME values must still meet at
    the same coordination directory, so on POSIX a missing or unusable entry is refused
    rather than replaced with $HOME. Windows has no password database; there the profile
    directory comes from the platform (Path.home()), and lifecycle writes are disabled
    anyway (docs/adr/0013).
    """
    try:
        import pwd  # noqa: PLC0415  (POSIX only)
    except ImportError:
        return Path.home()
    try:
        home = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        raise AccountHomeError(f"user id {os.getuid()} has no password-database entry, so the "
                               "account home (and the coordination directory below it) is unknown") from None
    if not home or not os.path.isabs(home):
        raise AccountHomeError(f"the password-database home for user id {os.getuid()} is {home!r}, "
                               "not an absolute path")
    return Path(home)


def default_repo() -> Path:
    return Path(__file__).resolve().parents[2]


def default_coordination_dir(platform: str, home: Path) -> Path:
    """Stable per-user location for profile locks and bindings, below the account home.

    Deliberately ignores $HOME, XDG_STATE_HOME, LOCALAPPDATA and --state-dir: two
    invocations that see different values must still meet at the same lock.
    """
    if platform == "win32":
        base = home / "AppData" / "Local"
    elif platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = home / ".local" / "state"
    return base / APP_NAME / "coordination"


def resolve_paths(repo: str | None = None, claude: str | None = None, agents: str | None = None,
                  state: str | None = None, *, environ=None, platform: str | None = None,
                  home: Path | None = None, account_home_dir: Path | None = None) -> Paths:
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    repo_path = Path(repo) if repo else default_repo()
    claude_path = Path(claude) if claude else (_absolute_env(environ, CLAUDE_DIR_ENV) or home / ".claude")
    agents_path = Path(agents) if agents else home / ".agents"
    state_path = Path(state) if state else (_absolute_env(environ, STATE_DIR_ENV)
                                            or default_state_dir(platform, environ, home))
    # The account home, never $HOME: see default_coordination_dir.
    coord_path, coord_error = _absolute_env(environ, COORD_DIR_ENV), None
    if coord_path is None:
        try:
            account = account_home() if account_home_dir is None else account_home_dir
            coord_path = default_coordination_dir(platform, account)
        except AccountHomeError as exc:
            coord_error = f"coordination directory unknown: {exc}"
    # An explicit option replaces the variable, so the variable was not ignored.
    raw_claude = environ.get(CLAUDE_DIR_ENV)
    ignored = raw_claude if raw_claude and not claude and _absolute_env(environ, CLAUDE_DIR_ENV) is None else None
    return Paths(repo=repo_path.absolute(), claude=claude_path.absolute(), agents=agents_path.absolute(),
                 state=state_path.absolute(),
                 coordination=coord_path.absolute() if coord_path is not None else None,
                 ignored_claude_dir=ignored, coordination_error=coord_error)


def relative_claude_dir_message(paths: Paths) -> str | None:
    """Actionable message when a relative CLAUDE_CONFIG_DIR was ignored, else None.

    install.sh rejects a relative value outright, so a silent fallback here would let
    the two disagree about which directory is meant.
    """
    value = paths.ignored_claude_dir
    if value is None:
        return None
    shown = value if len(value) <= 80 else value[:77] + "..."
    return (f"relative value {shown!r} ignored; using {paths.claude}. "
            f"Set an absolute path or unset {CLAUDE_DIR_ENV}")


def overlaps(a: Path, b: Path) -> bool:
    """Equal, or one contains the other, after resolving links."""
    a, b = Path(os.path.realpath(a)), Path(os.path.realpath(b))
    return a == b or a in b.parents or b in a.parents


def overlap_problem(location: Path, label: str, providers) -> str | None:
    """The one rule for tool-owned directories versus provider directories, used when paths are
    chosen and again when a recorded binding is read, so a value accepted once is never refused
    later (and the reverse)."""
    for provider in providers:
        if overlaps(location, provider):
            return f"{label} {location} overlaps provider-owned directory {provider}"
    return None


def state_dir_problem(paths: Paths) -> str | None:
    """The state directory must neither live inside nor contain a provider-owned directory."""
    return overlap_problem(paths.state, "state directory", paths.provider_dirs())


def native_dir_problem(paths: Paths) -> str | None:
    """The native directory must stay clear of the configuration root."""
    return overlap_problem(paths.agents, "native directory", (paths.claude,))


def coordination_dir_problem(paths: Paths) -> str | None:
    """The coordination directory must be known and stay clear of provider-owned directories."""
    if paths.coordination is None:
        return paths.coordination_error
    return overlap_problem(paths.coordination, "coordination directory", paths.provider_dirs())
