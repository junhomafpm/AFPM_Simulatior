"""Common pydantic base for AFPM-Studio configuration models.

Every config model inherits :class:`BaseConfig`, which fixes:

* ``extra = "forbid"`` -- unknown JSON keys raise rather than silently drop,
* ``validate_assignment = True`` -- runtime field assignments re-run validators
  (lets the UI mutate fields and trust the constraints),
* ``populate_by_name = True`` -- aliases work both ways for JSON IO.
"""

from __future__ import annotations

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T", bound="BaseConfig")


class BaseConfig(BaseModel):
    """Strict-validation base for AFPM-Studio configuration models."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        populate_by_name=True,
        frozen=False,
    )

    def to_json_file(self, path: Path | str) -> None:
        """Serialise this config to *path* as indented JSON."""
        Path(path).write_text(self.model_dump_json(indent=2), encoding="utf-8")

    @classmethod
    def from_json_file(cls: type[T], path: Path | str) -> T:
        """Load and validate a JSON config from *path*."""
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
