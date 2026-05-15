"""JSON save / load for :class:`AFPMConfig` presets.

The on-disk schema is exactly :meth:`AFPMConfig.to_dict` / `.from_dict`;
unknown keys are silently dropped on load so old presets keep working
after schema growth.
"""

from __future__ import annotations

import json
from pathlib import Path

from afpm_studio.geometry import AFPMConfig


def save_preset(cfg: AFPMConfig, path: Path | str) -> None:
    """Write *cfg* to *path* as indented JSON (UTF-8)."""
    Path(path).write_text(
        json.dumps(cfg.to_dict(), indent=2),
        encoding="utf-8",
    )


def load_preset(path: Path | str) -> AFPMConfig:
    """Load and validate an :class:`AFPMConfig` from a JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Preset {path!s} is not a JSON object")
    return AFPMConfig.from_dict(raw)
