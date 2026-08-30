from __future__ import annotations

import os
import shutil
from pathlib import Path

from .errors import SubAntigravityError


def find_agy(explicit: str | os.PathLike[str] | None = None) -> Path:
    """Locate the official AGY executable without reading its credentials."""

    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())

    for key in ("SUB_ANTIGRAVITY_AGY_PATH", "AGY_PATH"):
        if value := os.environ.get(key):
            candidates.append(Path(value).expanduser())

    if found := shutil.which("agy"):
        candidates.append(Path(found))
    if os.name == "nt" and (found := shutil.which("agy.exe")):
        candidates.append(Path(found))

    local_app_data = os.environ.get("LOCALAPPDATA")
    if os.name == "nt" and local_app_data:
        candidates.append(Path(local_app_data) / "agy" / "bin" / "agy.exe")

    seen: set[str] = set()
    for candidate in candidates:
        normalized = candidate.resolve(strict=False)
        key = os.path.normcase(str(normalized))
        if key in seen:
            continue
        seen.add(key)
        if normalized.is_file():
            return normalized

    raise SubAntigravityError(
        "AGY_NOT_FOUND",
        "Could not find the official `agy` executable. Install it or set "
        "SUB_ANTIGRAVITY_AGY_PATH to its full path.",
    )

