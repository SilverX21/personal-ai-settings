"""Read native registries and repository manifests. Never writes, never caches.

Native registries belong to their managers (docs/adr/0004). Their entries are treated
as evidence of what a manager believes, not as proof that files are intact.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .fsinspect import inspect_path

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
    info = inspect_path(path)
    if info.kind == "missing":
        return JsonDoc(path, "missing")
    if info.kind == "unreadable":
        return JsonDoc(path, "unreadable", error=info.error)
    if info.kind == "symlink" and not info.target_exists:
        return JsonDoc(path, "missing", error="dangling symlink")
    if info.kind not in ("file", "symlink"):
        return JsonDoc(path, "not-a-file", error=info.kind)
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_JSON_BYTES + 1)
    except OSError as exc:
        return JsonDoc(path, "unreadable", error=f"{type(exc).__name__}: {exc.strerror or exc}")
    if len(raw) > MAX_JSON_BYTES:
        return JsonDoc(path, "unreadable", error="file too large")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return JsonDoc(path, "malformed", error=str(exc))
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


def read_desired_third_party(path: Path) -> DesiredThirdParty:
    doc = read_json_object(path)
    skills: dict[str, str | None] = {}
    plugins: dict[str, bool] = {}
    markets: set[str] = set()
    if doc.ok:
        for item in doc.data.get("skills") or []:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                pinned = item.get("pinnedFolderHash")
                skills[item["name"]] = pinned if isinstance(pinned, str) else None
        raw_plugins = doc.data.get("plugins")
        if isinstance(raw_plugins, dict):
            plugins = {k: bool(v) for k, v in raw_plugins.items()}
        raw_markets = doc.data.get("marketplaces")
        if isinstance(raw_markets, dict):
            markets = set(raw_markets)
    return DesiredThirdParty(doc, skills, plugins, markets)
