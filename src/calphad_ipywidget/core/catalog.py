"""Database sources: file, URL, in-memory content and JSON catalogs.

Accepted shapes for a catalog (file, URL, text or ``dict``)::

    {"databases": [{"name": "Fe demo", "url": "fe.tdb", "description": "..."}]}
    [{"name": "Fe demo", "url": "https://example.org/fe.tdb"}]
    {"Fe demo": "https://example.org/fe.tdb", "Al": {"path": "al.tdb"}}

Relative links are resolved against the location of the catalog itself.
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

MAX_BYTES = 50 * 1024 * 1024
TIMEOUT_SECONDS = 30
_SOURCE_KEYS = ("url", "path", "location", "content")
_ENTRY_KEYS = {"name", "format", "description", *_SOURCE_KEYS}


class CatalogError(ValueError):
    pass


def is_url(text: str) -> bool:
    return text.strip().lower().startswith(("http://", "https://"))


def normalize_url(url: str) -> str:
    """Replaces GitHub page links (``/blob/``) with the link to the file."""
    parts = urlsplit(url.strip())
    segments = parts.path.split("/")
    if parts.netloc.lower() == "github.com" and len(segments) > 4 and segments[3] == "blob":
        path = "/".join(segments[:3] + segments[4:])
        return urlunsplit(("https", "raw.githubusercontent.com", path, parts.query, ""))
    return url.strip()


def decode(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # common in old TDBs
    return normalize_newlines(text)


def normalize_newlines(text: str) -> str:
    """pycalphad's TDB reader expects Unix-style line breaks only."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_location(location: str) -> str:
    """Reads the text of a local path or an http(s) URL."""
    if is_url(location):
        request = urllib.request.Request(
            normalize_url(location), headers={"User-Agent": "calphad-ipywidget"}
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = response.read(MAX_BYTES + 1)
    else:
        with open(os.path.expanduser(location), "rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise CatalogError(f"File larger than {MAX_BYTES // 1024 // 1024} MB: {location}")
    return decode(data)


def _file_name(location: str) -> str:
    path = unquote(urlsplit(location).path) if is_url(location) else location.replace("\\", "/")
    return PurePosixPath(path).name or location


def guess_format(name: str) -> str:
    return "dat" if _file_name(name).lower().endswith(".dat") else "tdb"


@dataclass(frozen=True)
class DatabaseSource:
    """Where a database comes from. Nothing is read until ``read`` is called."""

    name: str
    location: str | None = None  # local path or URL
    content: str | None = None  # text already in memory
    obj: Any = None  # already loaded object (e.g. pycalphad.Database)
    fmt: str = "tdb"
    description: str = ""

    @classmethod
    def from_location(
        cls, location: str, name: str = "", fmt: str = "", description: str = ""
    ) -> DatabaseSource:
        return cls(
            name=name or _file_name(location),
            location=location,
            fmt=fmt or guess_format(location),
            description=description,
        )

    @property
    def origin(self) -> str:
        if self.location:
            return self.location
        return "Python object" if self.obj is not None else "in-memory content"

    def read(self) -> str | None:
        if self.obj is not None:
            return None
        if self.content is not None:
            return normalize_newlines(self.content)
        return read_location(self.location)


class DatabaseCatalog:
    def __init__(self, sources=()):
        self.sources: list[DatabaseSource] = list(sources)

    def __iter__(self) -> Iterator[DatabaseSource]:
        return iter(self.sources)

    def __len__(self) -> int:
        return len(self.sources)

    @classmethod
    def from_any(cls, spec: Any, base: str | None = None) -> DatabaseCatalog:
        """Interprets any of the shapes accepted by the widget constructor."""
        if spec is None:
            return cls()
        if isinstance(spec, DatabaseCatalog):
            return cls(spec.sources)
        if isinstance(spec, DatabaseSource):
            return cls([spec])
        if isinstance(spec, os.PathLike):
            spec = os.fspath(spec)
        if isinstance(spec, str):
            return cls._from_string(spec, base)
        if isinstance(spec, Mapping):
            return cls._from_mapping(spec, base)
        if isinstance(spec, (list, tuple)):
            return cls(source for item in spec for source in cls.from_any(item, base))
        if all(hasattr(spec, attr) for attr in ("elements", "species", "phases")):
            return cls([DatabaseSource(name="Database (Python object)", obj=spec)])
        raise CatalogError(f"Cannot interpret a database of type {type(spec).__name__}.")

    @classmethod
    def _from_string(cls, text: str, base: str | None) -> DatabaseCatalog:
        stripped = text.strip()
        if stripped.startswith(("{", "[")):
            return cls.from_json(stripped, base)
        if "\n" in stripped:
            return cls([DatabaseSource(name="Database (text)", content=text)])
        location = _resolve(stripped, base)
        if _file_name(location).lower().endswith(".json"):
            return cls.from_json(read_location(location), _base_of(location))
        return cls([DatabaseSource.from_location(location)])

    @classmethod
    def from_json(cls, text: str, base: str | None = None) -> DatabaseCatalog:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise CatalogError(f"Invalid JSON catalog: {error}") from error
        if not isinstance(data, (dict, list)):
            raise CatalogError("The JSON catalog must be an object or a list.")
        return cls.from_any(data, base)

    @classmethod
    def _from_mapping(cls, spec: Mapping, base: str | None) -> DatabaseCatalog:
        if "databases" in spec:
            return cls.from_any(spec["databases"], base)
        has_link = any(isinstance(spec.get(key), str) for key in _SOURCE_KEYS)
        if has_link or ("name" in spec and set(spec) <= _ENTRY_KEYS):
            return cls([_source_from_entry(spec, base)])
        sources = []
        for name, value in spec.items():
            if isinstance(value, Mapping):
                sources.append(_source_from_entry({"name": name, **value}, base))
            elif isinstance(value, (str, os.PathLike)):
                location = _resolve(os.fspath(value), base)
                sources.append(DatabaseSource.from_location(location, name))
            else:
                found = cls.from_any(value, base).sources
                sources.extend(replace(source, name=name) for source in found)
        return cls(sources)


def _source_from_entry(entry: Mapping, base: str | None) -> DatabaseSource:
    name = str(entry.get("name", ""))
    fmt = str(entry.get("format", "")).lower()
    description = str(entry.get("description", ""))
    if "content" in entry:
        return DatabaseSource(
            name or "Database (text)",
            content=entry["content"],
            fmt=fmt or "tdb",
            description=description,
        )
    location = entry.get("url") or entry.get("path") or entry.get("location")
    if not location:
        raise CatalogError(f"Catalog entry without 'url' or 'path': {dict(entry)}")
    return DatabaseSource.from_location(_resolve(os.fspath(location), base), name, fmt, description)


def _base_of(location: str) -> str:
    return location if is_url(location) else str(Path(location).expanduser().parent)


def _resolve(location: str, base: str | None) -> str:
    if base is None or is_url(location):
        return location
    if is_url(base):
        # A remote catalog cannot point to files on the user's machine.
        resolved = urljoin(normalize_url(base), location)
        if not is_url(resolved):
            raise CatalogError(f"A remote catalog can only reference http(s) URLs: {location}")
        return resolved
    return str(Path(base) / Path(location).expanduser())
