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
        )
        # numba intentionally absent: it's an optional accel path and
        # PyInstaller adds heavy LLVM machinery when it sees the import.
        # Re-add once we genuinely numba-@njit a hot path.
    ]


def _collect_collect_all() -> list[str]:
    """Packages whose data/binaries must be picked up wholesale.

    NOTE: magpylib and skfem are excluded from --collect-all because they
    are Step-4+ deps and pulling them in transitively dragged PyTorch,
    OpenCV, and other multi-GB stowaways into the bundle. They will be
    added back in Step 4 once the FEM solver actually uses them, with
    proper module-graph hygiene.
    """
    return [f"--collect-all={pkg}" for pkg in ("pyvista", "vtk", "pyvistaqt")]


def _collect_excludes() -> list[str]:
    """Packages we never use; PyInstaller's discovery sometimes pulls them.

    Each is a multi-100-MB to multi-GB stowaway when bundled. Excluding
    them shrinks the one-file exe from ~3 GB to ~300 MB.
    """
    return [
        f"--exclude-module={mod}"
        for mod in (
            "torch", "torchvision", "torchaudio",
            "cv2",
            "tensorflow", "keras",
            "sympy",
            "plotly", "dash",
            "jupyter", "notebook", "IPython", "ipykernel",
            "sklearn",
            "pandas",
            "dask",
            "xarray",
            "statsmodels",
            "seaborn",
            "tkinter",       # PyInstaller's tk rthook is heavy; we use Qt only.
            "test",          # stdlib test package
            # NOTE: do NOT exclude 'unittest' -- pyvista.testing /
            # vtkmodules.test reach into it at import time; bundling
            # without unittest makes the viewport silently fall back
            # to a placeholder label at startup.
        )
    ]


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
    cmd += _collect_excludes()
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
