"""Read native registries and repository manifests. Never writes, never caches.

Native registries belong to their managers (docs/adr/0004). Their entries are treated
as evidence of what a manager believes, not as proof that files are intact.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from . import fsinspect

MAX_JSON_BYTES = 16 * 1024 * 1024
DocStatus = Literal["ok", "missing", "unreadable", "malformed", "unexpected-shape", "not-a-file"]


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


@dataclass
class SkillLock:
    doc: JsonDoc

    @property
    def skills(self) -> dict[str, dict]:
        if not self.doc.ok:
            return {}
        return {k: v for k, v in self.doc.data["skills"].items() if isinstance(v, dict)}


def read_skill_lock(path: Path) -> SkillLock:
    return SkillLock(_dict_field(read_json_object(path), "skills"))


def read_installed_plugins(path: Path) -> tuple[JsonDoc, set[str]]:
    doc = _dict_field(read_json_object(path), "plugins")
    return doc, set(doc.data["plugins"]) if doc.ok else set()


def read_known_marketplaces(path: Path) -> tuple[JsonDoc, set[str]]:
    doc = read_json_object(path)
    return doc, set(doc.data) if doc.ok else set()


@dataclass
class SettingsView:
    """Only the keys status needs. Other settings (env, permissions, ...) are never kept."""
    doc_status: DocStatus
    error: str | None
    model: str | None
    enabled_plugins: dict[str, bool]


def read_settings_view(path: Path) -> SettingsView:
    doc = read_json_object(path)
    model = doc.data.get("model") if doc.ok else None
    plugins = doc.data.get("enabledPlugins") if doc.ok else None
    enabled = {k: bool(v) for k, v in plugins.items()} if isinstance(plugins, dict) else {}
    return SettingsView(doc.status, doc.error, model if isinstance(model, str) else None, enabled)


@dataclass
class DesiredThirdParty:
    doc: JsonDoc
    skills: dict[str, str | None]  # name -> pinned folder hash
    plugins: dict[str, bool]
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
        return DesiredThirdParty(doc, {}, {}, set())
    skills: dict[str, str | None] = {}
    for item in doc.data.get("skills", []):
        pinned = item.get("pinnedFolderHash")
        skills[item["name"]] = pinned if isinstance(pinned, str) else None
    plugins = {k: bool(v) for k, v in doc.data.get("plugins", {}).items()}
    return DesiredThirdParty(doc, skills, plugins, set(doc.data.get("marketplaces", {})))
