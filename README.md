# AFPM-Studio

Real-time 3D simulator for Axial Flux Permanent Magnet (AFPM) motors.

> **Status: Step 1 of 10 - UI scaffold complete.**
> The runnable Qt + PyVista shell is in place. Physics (FEM, circuit,
> thermal, losses), validation, and packaging land in Steps 2-10.

---

## What works today (Step 1)

- `python -m afpm_studio` launches the Qt main window with:
  - Dockable **parameter tree** populated with the full AFPM design schema
    (geometry, slot, winding, magnet, electrical, thermal).
  - Embedded **PyVista 3D viewport** with placeholder stator/rotor geometry,
    dark theme, axes, X-ray toggle.
  - **Scope panel** (4 oscilloscope channels) streaming synthetic signals at
    ~30 Hz - real signals attach in Step 8.
  - Menu, toolbar, status bar with FPS counter, dark Fusion palette,
    high-DPI scaling.
- Logging via `loguru` (stderr + rotating file) with a Qt status-bar sink.
- Unit-conversion layer (SI internal / user-preferred display).
- PyInstaller one-file build script: `python build_exe.py`.
- CI workflow (Win + Linux, Python 3.11 / 3.12) running ruff + pytest +
  offscreen Qt smoke test.

## What is **not** built yet

| Step | Scope                                                   | Status  |
|------|---------------------------------------------------------|---------|
| 2    | Parametric AFPM geometry + topology builders            | pending |
| 3    | Bezier slot editor + incremental remesh                 | pending |
| 4    | Axisymmetric magnetostatic FEM (validation case A)      | pending |
| 5    | 2.5D slot stitching + Maxwell stress (case B)           | pending |
| 6    | Circuit + dq controller + SVPWM inverter                | pending |
| 7    | Losses (Bertotti, AC copper) + LPTN thermal (case D)    | pending |
| 8    | Real-time loop, live field overlay, probe tool          | pending |
| 9    | Drive cycles, parameter sweep, efficiency map           | pending |
| 10   | Packaging, installer, docs, validation suite (A-E)      | pending |

Subpackages for each (`geometry/`, `mesh/`, `fem/`, `circuit/`, `thermal/`,
`losses/`, `viz/`, `io/`, `materials/`, `validation/`) exist as importable
stubs with docstrings naming the references and equations they will
implement.

## Quick start

```bash
# 1. clone and create a venv
python -m venv .venv
. .venv/bin/activate     # Windows: .venv\Scripts\activate

# 2. install (dev extras pull in pytest, ruff, mypy, pyinstaller)
pip install -e ".[dev]"

# 3. run
python -m afpm_studio
# or after installing:
afpm-studio
```

### CLI flags

```
afpm-studio --help
afpm-studio --log-level DEBUG --preset data/presets/yasa-15kW.json
afpm-studio --no-gpu          # force CPU paths
```

### Headless / CI

```
QT_QPA_PLATFORM=offscreen AFPM_HEADLESS=1 pytest
```

### Build single-file executable

```
python build_exe.py            # dist/AFPM-Studio[.exe]
python build_exe.py --debug    # keep a console for tracebacks
python build_exe.py --clean    # nuke build/ dist/ first
```

## Tech stack

| Layer          | Library                                                     |
|----------------|-------------------------------------------------------------|
| GUI            | PySide6 (Qt 6), pyvistaqt                                   |
| 3D rendering   | PyVista + VTK                                               |
| Scope plots    | pyqtgraph                                                   |
| FEM (planned)  | scikit-fem (axisymmetric) - FEniCSx considered when wheels  |
|                | are available on Windows                                    |
| Numerics       | NumPy, SciPy, numba                                         |
| Analytical PM  | magpylib (validation case A)                                |
| Packaging      | PyInstaller (--onefile --windowed)                          |
| Logging        | loguru                                                      |
| Config         | pydantic                                                    |

## Layout

```
afpm-studio/
  afpm_studio/
    app.py                    # entrypoint (python -m afpm_studio)
    constants.py              # SI constants + validation tolerances
    units.py                  # SI / user-unit conversion
    logging_config.py         # loguru sinks + Qt status-bar adapter
    ui/                       # MainWindow, viewport, dock widgets
    geometry/  mesh/  fem/    # Step 2-5 placeholders
    circuit/                  # Step 6
    thermal/   losses/        # Step 7
    viz/                      # Step 4/8
    io/        materials/     # Step 2/9/10
    validation/               # Step 10 (cases A-E)
  build_exe.py                # PyInstaller wrapper
  tests/                      # pytest suite + smoke test
  data/                       # presets, materials, drive cycles, benchmarks
  docs/                       # mkdocs site (Step 10)
  .github/workflows/ci.yml
```

## References (used by docstrings throughout)

- Pyrhonen, Jokinen, Hrabovcova. *Design of Rotating Electrical Machines*,
  2nd ed., Wiley, 2014.
- Gieras, Wang, Kamper. *Axial Flux Permanent Magnet Brushless Machines*,
  Springer.
- Aydin, Huang, Lipo. "Axial Flux Permanent Magnet Disc Machines: A
  Review", 2004.
- Woolmer, McCulloch. "Analysis of the Yokeless and Segmented Armature
  Machine", 2007.
- Mellor, Roberts, Turner. "Lumped Parameter Thermal Model for Electrical
  Machines", 1991.
- Bertotti. *Hysteresis in Magnetism*, Academic Press, 1998.

## License

MIT.
