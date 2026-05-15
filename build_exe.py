"""PyInstaller spec generator + builder for AFPM-Studio.

Produces a one-file, windowed executable on Windows, Linux, and macOS::

    python build_exe.py            # full build into dist/
    python build_exe.py --debug    # console window kept for tracebacks
    python build_exe.py --clean    # nuke build/ dist/ first

The output goes to ``dist/AFPM-Studio[.exe]`` (Windows) or
``dist/AFPM-Studio`` elsewhere.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
ENTRY = ROOT / "afpm_studio" / "__main__.py"
DATA_DIR = ROOT / "data"


def _collect_data_args() -> list[str]:
    """Build ``--add-data`` flags for bundled presets / material CSVs."""
    if not DATA_DIR.exists():
        return []
    sep = ";" if os.name == "nt" else ":"
    return [f"--add-data={DATA_DIR}{sep}data"]


def _collect_hidden_imports() -> list[str]:
    """Subpackages PyInstaller's analyser sometimes misses."""
    return [
        f"--hidden-import={mod}"
        for mod in (
            "pyvistaqt",
            "vtk",
            "vtkmodules.all",
            "vtkmodules.util.numpy_support",
            "vtkmodules.qt",
            "scipy.sparse.csgraph._validation",
            "scipy.special.cython_special",
            "numba",
        )
    ]


def _collect_collect_all() -> list[str]:
    """Packages whose data/binaries must be picked up wholesale."""
    return [f"--collect-all={pkg}" for pkg in ("pyvista", "vtk", "pyvistaqt", "magpylib", "skfem")]


def build(debug: bool = False, clean: bool = False) -> int:
    if clean:
        for d in (ROOT / "build", ROOT / "dist"):
            if d.exists():
                print(f"[build_exe] removing {d}")
                shutil.rmtree(d)
        for spec in ROOT.glob("*.spec"):
            spec.unlink()

    if not ENTRY.exists():
        print(f"ERROR: entrypoint not found at {ENTRY}", file=sys.stderr)
        return 2

    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--name=AFPM-Studio",
        f"--paths={ROOT}",
    ]
    cmd += ["--console"] if debug else ["--windowed"]
    cmd += _collect_data_args()
    cmd += _collect_hidden_imports()
    cmd += _collect_collect_all()
    cmd += [str(ENTRY)]

    print("[build_exe] running:")
    print("  " + " ".join(cmd))
    return subprocess.call(cmd, cwd=ROOT)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true", help="Keep console window.")
    ap.add_argument("--clean", action="store_true", help="Remove build/ dist/ first.")
    args = ap.parse_args(argv)
    return build(debug=args.debug, clean=args.clean)


if __name__ == "__main__":
    raise SystemExit(main())
