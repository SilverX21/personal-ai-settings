"""Read native registries and repository manifests. Never writes, never caches.

Native registries belong to their managers (docs/adr/0004). Their entries are treated
as evidence of what a manager believes, not as proof that files are intact.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from . import fsinspect

MAX_JSON_BYTES = 16 * 1024 * 1024
DocStatus = Literal["ok", "missing", "unreadable", "malformed", "unexpected-shape", "not-a-file"]
# Lock format whose skillFolderHash semantics were checked against skills CLI 1.9.0.
KNOWN_LOCK_VERSION = 3
HashKind = Literal["missing", "invalid", "unrecognized", "git-tree", "content-sha256"]
HashComparison = Literal["same", "different", "not-comparable", "no-pin", "not-recorded"]
PluginsStatus = Literal["ok", "absent", "invalid", "unknown"]
_GIT_TREE_RE = re.compile(r"[0-9a-fA-F]{40}")
_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}")


@dataclass
class JsonDoc:
    path: Path
    status: DocStatus
    data: dict = field(default_factory=dict)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def read_json_object(path: Path) -> JsonDoc:
    info = fsinspect.inspect_path(path)
    if info.kind == "missing":
        return JsonDoc(path, "missing")
    if info.kind == "unreadable":
        return JsonDoc(path, "unreadable", error=info.error)
    if info.kind == "symlink" and not info.target_exists:
        return JsonDoc(path, "missing", error="dangling symlink")
    if info.kind not in ("file", "symlink"):
        return JsonDoc(path, "not-a-file", error=info.kind)
    try:
        # Registries may legitimately be symlinks (dotfiles), so links are followed here,
        # but only to a regular file: a link to a FIFO would otherwise block forever.
        raw = fsinspect.read_prefix(path, MAX_JSON_BYTES, follow_links=True)
    except fsinspect.NotRegularFile:
        return JsonDoc(path, "not-a-file", error="link target is not a regular file")
    except OSError as exc:
        return JsonDoc(path, "unreadable", error=f"{type(exc).__name__}: {exc.strerror or exc}")
    if len(raw) > MAX_JSON_BYTES:
        return JsonDoc(path, "unreadable", error="file too large")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError as exc:
        # str(exc) quotes the offending byte; the position is enough.
        return JsonDoc(path, "malformed", error=f"not valid UTF-8 at byte {exc.start}")
    except RecursionError:
        return JsonDoc(path, "malformed", error="nested too deeply")
    except ValueError as exc:  # JSONDecodeError, and integers over the digit limit
        return JsonDoc(path, "malformed", error=str(exc).split(";")[0])
    if not isinstance(data, dict):
        return JsonDoc(path, "unexpected-shape", error=f"top level is {type(data).__name__}, expected object")
    return JsonDoc(path, "ok", data=data)


def _dict_field(doc: JsonDoc, key: str) -> JsonDoc:
    """Keep the document only if `key` holds an object; otherwise flag the shape."""
    if doc.ok and not isinstance(doc.data.get(key), dict):
        return JsonDoc(doc.path, "unexpected-shape", error=f"'{key}' is not an object")
    return doc


def folder_hash_kind(value: object) -> HashKind:
    """Classify a skills CLI folder hash by format.

    skills CLI 1.9.0 (dist/_chunks/remove.mjs) stores either the git tree SHA-1 of the
    skill folder upstream (40 hex) or its own SHA-256 over paths and LF-normalized file
    contents (64 hex). Both describe the upstream folder when the lock was written,
    never the files on disk.
    """
    if value is None or value == "":
        return "missing"
    if not isinstance(value, str):
        return "invalid"
    if _GIT_TREE_RE.fullmatch(value):
        return "git-tree"
    if _SHA256_RE.fullmatch(value):
        return "content-sha256"
    return "unrecognized"


def compare_folder_hashes(pin: object, observed: object) -> HashComparison:
    """Values are comparable only when both have the same recognized format."""
    pin_kind, observed_kind = folder_hash_kind(pin), folder_hash_kind(observed)
    if pin_kind == "missing":
        return "no-pin"
    if observed_kind in ("missing", "invalid"):
        return "not-recorded"
    if pin_kind != observed_kind or pin_kind in ("invalid", "unrecognized"):
        return "not-comparable"
    return "same" if str(pin).lower() == str(observed).lower() else "different"


@dataclass
class SkillLock:
    doc: JsonDoc

    @property
    def names(self) -> set[str]:
        """Every entry name, including entries whose value has the wrong type."""
        return set(self.doc.data["skills"]) if self.doc.ok else set()

    @property
    def skills(self) -> dict[str, dict]:
        if not self.doc.ok:
            return {}
        return {k: v for k, v in self.doc.data["skills"].items() if isinstance(v, dict)}

    @property
    def malformed(self) -> list[str]:
        return sorted(self.names - set(self.skills))

    @property
    def version(self) -> object:
        return self.doc.data.get("version") if self.doc.ok else None


def read_skill_lock(path: Path) -> SkillLock:
    return SkillLock(_dict_field(read_json_object(path), "skills"))


def read_installed_plugins(path: Path) -> tuple[JsonDoc, set[str]]:
    doc = _dict_field(read_json_object(path), "plugins")
    return doc, set(doc.data["plugins"]) if doc.ok else set()


def read_known_marketplaces(path: Path) -> tuple[JsonDoc, set[str]]:
    doc = read_json_object(path)
    return doc, set(doc.data) if doc.ok else set()


@dataclass(frozen=True)
class PluginValues:
    """Plugin name -> explicit true/false, plus the names whose value is anything else.

    Never coerce: bool("false") is True. A name with an invalid value is still listed;
    only its enabled state is unknown.
    """
    explicit: dict[str, bool] = field(default_factory=dict)
    invalid: tuple[str, ...] = ()

    @classmethod
    def from_raw(cls, raw: dict) -> PluginValues:
        explicit = {k: v for k, v in raw.items() if isinstance(v, bool)}
        return cls(explicit, tuple(sorted(k for k in raw if k not in explicit)))

    @property
    def names(self) -> set[str]:
        return set(self.explicit) | set(self.invalid)


@dataclass
class SettingsView:
    """Only the keys status needs. Other settings (env, permissions, ...) are never kept.

    plugins_status: ok (an object) · absent (no file or no key, so nothing is specified)
    · invalid (not an object) · unknown (the file could not be read or parsed).
    """
    doc_status: DocStatus
    error: str | None
    model: str | None
    plugins_status: PluginsStatus
    plugins: PluginValues = field(default_factory=PluginValues)


def read_settings_view(path: Path) -> SettingsView:
    doc = read_json_object(path)
    if not doc.ok:
        # A dangling link is "missing" with an error: something is configured but unreadable.
        state: PluginsStatus = "absent" if doc.status == "missing" and not doc.error else "unknown"
        return SettingsView(doc.status, doc.error, None, state)
    model = doc.data.get("model")
    model = model if isinstance(model, str) else None
    if "enabledPlugins" not in doc.data:
        return SettingsView(doc.status, doc.error, model, "absent")
    plugins = doc.data["enabledPlugins"]
    if not isinstance(plugins, dict):
        return SettingsView(doc.status, doc.error, model, "invalid")
    return SettingsView(doc.status, doc.error, model, "ok", PluginValues.from_raw(plugins))


@dataclass
class DesiredThirdParty:
    doc: JsonDoc
    skills: dict[str, object]  # name -> pinned folder hash, as written (see folder_hash_kind)
    plugins: PluginValues
    marketplaces: set[str]


def _desired_shape_error(data: dict) -> str | None:
    skills = data.get("skills", [])
    if not isinstance(skills, list):
        return "'skills' is not a list"
    if any(not (isinstance(item, dict) and isinstance(item.get("name"), str)) for item in skills):
        return "a 'skills' item has no string 'name'"
    for key in ("plugins", "marketplaces"):
        if not isinstance(data.get(key, {}), dict):
            return f"'{key}' is not an object"
    return None


def read_desired_third_party(path: Path) -> DesiredThirdParty:
    doc = read_json_object(path)
    problem = _desired_shape_error(doc.data) if doc.ok else None
    if problem:
        doc = JsonDoc(doc.path, "unexpected-shape", error=problem)
    if not doc.ok:
        return DesiredThirdParty(doc, {}, PluginValues(), set())
    skills = {item["name"]: item.get("pinnedFolderHash") for item in doc.data.get("skills", [])}
    plugins = PluginValues.from_raw(doc.data.get("plugins", {}))
    return DesiredThirdParty(doc, skills, plugins, set(doc.data.get("marketplaces", {})))
