"""Allow `python -m afpm_studio` *and* the PyInstaller-bundled exe to launch the GUI.

Uses an absolute import (``from afpm_studio.app import main``) rather
than a relative one because PyInstaller runs this file as a standalone
script without a package context, which breaks ``from .app import main``
with ``ImportError: attempted relative import with no known parent
package``. The absolute form works in both modes:

* ``python -m afpm_studio`` -- ``afpm_studio`` package is on
  ``sys.path``, so ``afpm_studio.app`` resolves.
* ``AFPM-Studio.exe`` -- PyInstaller bundles the package and adds it to
  ``sys.path``, so the same import resolves.
"""

from __future__ import annotations

from afpm_studio.app import main

if __name__ == "__main__":
    raise SystemExit(main())
