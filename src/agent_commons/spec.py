"""The agent spec: pydantic-ai's `AgentSpec` shape, read strictly, with `backend` added.

A spec is a YAML (or JSON) mapping. `name` and `instructions` are required. `backend` names what
runs the agent and defaults to `pydantic-ai`, which is what a spec written for pydantic-ai's
`Agent.from_file` means. `capabilities` is a list of one-key mappings, each key the capability's
kind (`MCP`, `Skills`) and its value that capability's settings. `options` holds whatever the
backend itself needs; the spec doesn't look inside it. pydantic-ai's other fields (`model_settings`,
`retries`, `end_strategy`, `tool_timeout`, `metadata`, `$schema` and the schemas) are kept in
`extra`, unread, for the backend that understands them. An unknown top-level key is refused, since
a misspelt one would otherwise be ignored in silence.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

DEFAULT_BACKEND = "pydantic-ai"

OWN_KEYS = frozenset(
    {"name", "backend", "model", "description", "instructions", "capabilities", "options"}
)
# The rest of pydantic-ai's AgentSpec, passed through to a backend that reads them. `$schema` is
# how a spec file names its JSON schema; `json_schema_path` is the same field's Python name.
PASSTHROUGH_KEYS = frozenset(
    {
        "$schema",
        "json_schema_path",
        "deps_schema",
        "output_schema",
        "model_settings",
        "retries",
        "end_strategy",
        "tool_timeout",
        "metadata",
    }
)
KNOWN_KEYS = OWN_KEYS | PASSTHROUGH_KEYS


class SpecError(ValueError):
    """A spec that can't be used, and why."""


@dataclass(frozen=True)
class Capability:
    """One capability: its kind and the settings under it, as the spec wrote them."""

    kind: str
    settings: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class AgentSpec:
    """One agent, as its file describes it."""

    name: str
    instructions: str
    backend: str = DEFAULT_BACKEND
    model: str | None = None
    description: str | None = None
    capabilities: tuple[Capability, ...] = ()
    options: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    extra: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    path: Path | None = None

    @property
    def folder(self) -> Path | None:
        """The folder the spec was read from, which relative paths in it are against."""
        return self.path.parent if self.path is not None else None


def _text(data: Mapping[str, Any], key: str, *, required: bool) -> str | None:
    value = data.get(key)
    if value is None:
        if required:
            raise SpecError(f"the spec has no {key!r}")
        return None
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{key!r} must be a non-empty string")
    return value


def _mapping(value: object, what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SpecError(f"{what} must be a mapping")
    for key in value:
        if not isinstance(key, str):
            raise SpecError(f"{what} has a key that isn't a string: {key!r}")
    return MappingProxyType(dict(value))


def _capability(item: object, position: int) -> Capability:
    where = f"capabilities[{position}]"
    if isinstance(item, str):
        return Capability(item)
    mapping = _mapping(item, where)
    if len(mapping) != 1:
        raise SpecError(f"{where} must have one key, the capability's kind")
    kind, settings = next(iter(mapping.items()))
    if settings is None:
        return Capability(kind)
    return Capability(kind, _mapping(settings, f"{where}.{kind}"))


def parse_spec(data: object, *, path: Path | None = None) -> AgentSpec:
    """Build a spec from parsed YAML or JSON. Raises `SpecError` for anything it can't use."""
    mapping = _mapping(data, "the spec")
    unknown = sorted(set(mapping) - KNOWN_KEYS)
    if unknown:
        raise SpecError(f"the spec has keys this package doesn't know: {', '.join(unknown)}")
    name = _text(mapping, "name", required=True)
    instructions = _text(mapping, "instructions", required=True)
    assert name is not None
    assert instructions is not None
    backend = _text(mapping, "backend", required=False) or DEFAULT_BACKEND
    capabilities_data = mapping.get("capabilities") or []
    if not isinstance(capabilities_data, list):
        raise SpecError("'capabilities' must be a list")
    capabilities = tuple(_capability(item, i) for i, item in enumerate(capabilities_data))
    options = _mapping(mapping.get("options") or {}, "'options'")
    extra = MappingProxyType({k: mapping[k] for k in sorted(PASSTHROUGH_KEYS) if k in mapping})
    return AgentSpec(
        name=name,
        instructions=instructions,
        backend=backend,
        model=_text(mapping, "model", required=False),
        description=_text(mapping, "description", required=False),
        capabilities=capabilities,
        options=options,
        extra=extra,
        path=path,
    )


def read_spec(path: str | Path) -> AgentSpec:
    """Read a spec file. YAML and JSON both parse, since JSON is YAML."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as error:
        raise SpecError(f"can't read {file}: {error}") from error
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise SpecError(f"{file} isn't valid YAML: {error}") from error
    try:
        return parse_spec(data, path=file.resolve())
    except SpecError as error:
        raise SpecError(f"{file}: {error}") from error
