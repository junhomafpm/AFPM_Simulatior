# AFPM-Studio — Project Context for Claude

> **사용법**
> 이 문서는 두 가지 용도로 작동합니다.
> 1. **자동 로드**: 작업 디렉토리에 `CLAUDE.md`로 두면 Claude Code가 매 세션 시작 시 자동으로 컨텍스트에 포함합니다.
> 2. **수동 붙여넣기**: 다른 Claude (웹/모바일) 대화에서는 아래 전체 내용을 첫 메시지에 붙여넣고 “계속 작업해줘” 식으로 이어가면 됩니다.

---

## 1. 프로젝트 한 줄 요약

**AFPM-Studio** — Python + PySide6 + PyVista 기반의 **축방향 자속 영구자석(AFPM) 모터 실시간 3D 시뮬레이터** 데스크톱 앱.
MATLAB/Simulink + Simscape Electrical + PDE Toolbox 수준의 EM + 열 + 기계 결합 해석을 단일 실행 파일로 제공하는 것이 최종 목표.

## 2. 현재 진행 상태 (2026-05-16 기준)

- **Step 1 완료** — Qt + PyVista UI 스캐폴드 + 편집 가능 파라미터 트리.
- **Step 1.7 / 1.8 완료** — `PhysicsEngine`이 자체 `QThread`에서 10 kHz sub-step
  으로 돌면서 FOC 외부 토크 PI + 동기좌표계 고조파(6·12차) 리플 보상기를
  구동. 분석 토크 플랜트(`AnalyticalAFPM`) + 강체 로터(`RotorMechanical`)와
  결합. 시그널은 `state_changed`로 UI(33 ms tick)에 큐드 전달.
- **Step 2 완료** — 파라메트릭 `AFPMConfig` + 5 토폴로지 빌더(SSSR / YASA /
  TORUS-NS / TORUS-NN / CORELESS) + JSON 프리셋(`data/presets/*.json`) +
  토폴로지 콤보 / 뷰포트 즉시 재생성.
- **코깅 토크 (지오메트리 유도)** — `sim/cogging.py`가 Zhu-Howe (2000) 식으로
  `α_p / Q_s / g / h_m / B_r` 조합에서 1·2차 코깅 진폭을 닫힌 형태로 계산.
  파라미터 트리는 `Magnet/Cogging scale K_cog` 보정 승수만 노출하고,
  지오메트리/`B_r` 편집 시 `engine.apply_geometry(cfg)`가 새 진폭을 라이브로
  반영. Step 4 FEM open-circuit sweep으로 대체될 예정.
- **PyInstaller 패키징** — `build_exe.py` --onefile (2.9 GB → 207 MB),
  `--windowed`에서 `sys.stderr=None` 가드 (커밋 `16dbcab`).
- Step 3 / 4 / 5 / 7 / 9 / 10 (Bezier 슬롯 / 축대칭 FEM / Maxwell stress 2.5D /
  손실+열 / 드라이브 사이클 / 검증 스위트): **미구현**, 해당 서브패키지에
  docstring 명세만 존재.

## 3. 빌드된 환경

| 항목 | 값 |
|---|---|
| OS | Windows 11 Pro (win32) |
| Python | 3.13.5 via `py` launcher (`python` PATH alias 없음) |
| 설치된 deps | PySide6, pyvista, pyvistaqt, vtk, numpy, scipy, loguru, pyqtgraph, platformdirs |
| 미설치 deps | pydantic, magpylib, skfem, numba (필요해지면 `py -m pip install ...`) |
| Git | 초기화 완료, root commit `1f0903d` (Step 1) — 이후 작업 미커밋 |

## 4. 실행 방법

```powershell
# 앱 실행
py -m afpm_studio
py -m afpm_studio --log-level DEBUG

# 테스트
py -m pytest -m "not gui and not validation"

# 단일 실행 파일 빌드 (PyInstaller 필요)
py build_exe.py
```

## 5. 저장소 구조

```
c:\Users\user\AFPM_CLD\
├── afpm_studio/
│   ├── __init__.py / __main__.py / app.py          # 엔트리포인트
│   ├── constants.py                                 # SI 상수 + 검증 허용오차
│   ├── units.py                                     # SI ↔ 사용자 단위
│   ├── logging_config.py                            # loguru + Qt status-bar sink
│   ├── ui/
│   │   ├── main_window.py                           # QMainWindow, 메뉴/툴바
│   │   ├── viewport.py                              # PyVista 3D + 로터 회전
│   │   ├── parameter_tree.py                        # 편집 가능한 파라미터 트리
│   │   └── scope_panel.py                           # pyqtgraph 4채널 스코프
│   ├── geometry/ mesh/ fem/                         # Step 2~5 (docstring만)
│   ├── circuit/ thermal/ losses/                    # Step 6~7 (docstring만)
│   ├── viz/ io/ materials/ validation/              # Step 8~10 (docstring만)
├── tests/test_smoke.py                              # 버전/단위/스키마/MainWindow 스모크
├── data/{presets,materials,drive_cycles,benchmarks}/  # 빈 폴더
├── build_exe.py                                     # PyInstaller --onefile 래퍼
├── pyproject.toml / requirements.txt
├── .github/workflows/ci.yml                         # Win+Linux, 3.11/3.12
├── README.md
└── CLAUDE.md                                        # ← 이 파일
```

## 6. 핵심 파일과 그 역할

| 파일 | 핵심 심볼 / 기능 |
|---|---|
| `afpm_studio/app.py` | `main()` — argparse → loguru → 다크 Fusion 팔레트 → `MainWindow` 생성 |
| `afpm_studio/ui/main_window.py` | `MainWindow` — 도크 3개(파라미터/스코프) + 중앙 뷰포트, 메뉴/툴바/상태바, **Run/Pause/Stop → `viewport.start_rotation`/`stop_rotation`**, **`parameter_changed` → 지오메트리 재생성** |
| `afpm_studio/ui/viewport.py` | `_annular_sector()` 헬퍼 (사각형 페이스로 직접 빌드, vtk 폴리곤 삼각화 의존 안 함), `ViewportWidget.show_placeholder(params)` — 슬롯 톱니/요크/N·S 자석/백아이언/샤프트, `start_rotation`/`stop_rotation`/`_on_rotate_tick` |
| `afpm_studio/ui/parameter_tree.py` | `ParamDef` 데이터클래스, `_schema()` (Geometry/Slot/Winding/Magnet/Electrical/Thermal), `_ValueColumnDelegate` (Value 열만 편집), `parameter_changed` 시그널, `current_geom_params()` → SI dict |
| `afpm_studio/ui/scope_panel.py` | 4채널 pyqtgraph 스코프 + 합성 신호 30Hz (Step 8에서 실제 신호로 교체) |
| `afpm_studio/units.py` | `Quantity` 데이터클래스, `to_si`/`from_si` (m/mm/in, rad/deg, rpm, kW/hp, degC/K …) |
| `afpm_studio/constants.py` | `MU_0`, `RHO_CU_20C`, `ALPHA_CU`, `DT_INVERTER=1e-5`, `DT_EM_CIRCUIT=1e-4`, `DT_THERMAL=1e-2`, `VALIDATION_TOL` 딕셔너리 (case A~E) |

## 7. PROMPT.md 기준 10단계 로드맵

| Step | 범위 | 상태 |
|---|---|---|
| 1 | 스캐폴드 + Qt/PyVista 셸 | **DONE** (+ 편집/회전, 코깅 클로즈드폼) |
| 2 | 파라메트릭 AFPM 지오메트리 + 토폴로지(SSSR/TORUS-NS/TORUS-NN/YASA/coreless) | **DONE** |
| 3 | Bezier 슬롯 에디터 + 증분 리메시 | TODO |
| 4 | 축대칭 자기정역학 FEM (`scikit-fem`) — magpylib 대비 1 % (case A) | TODO |
| 5 | 2.5D 슬롯 stitching + Maxwell 응력 (Aydin 2004 case B) | TODO |
| 6 | dq 회로 + PI 제어기 + SVPWM 인버터 (FOC 기본) | **PARTIAL** (FOC 외부 PI + 동기좌표계 리플 보상기, dq 인덕턴스/SVPWM 미구현) |
| 7 | 손실 (Bertotti, AC copper) + LPTN 열 (Mellor 1991 case D) | TODO |
| 8 | 실시간 3-스레드 루프 + 라이브 필드 오버레이 + 프로브 | TODO |
| 9 | 드라이브 사이클 + DOE/Sobol 스윕 + 효율 맵 | TODO |
| 10 | 패키징 + 검증 스위트 (A~E) + 문서 | TODO |

## 8. 코딩 표준 (PROMPT.md & Step 1에서 확정)

- **타입 힌트 필수** (mypy strict 설정, `pyproject.toml` 참조).
- **Docstring**: NumPy 스타일. **물리 함수는 식 번호와 출처 인용** (`Pyrhonen, eq. 2.137`, `Mellor 1991`, `Bertotti 1998` 등).
- **단위**: 내부는 항상 **SI**. UI 변환은 `afpm_studio/units.py` 경유.
- **상수**: 모든 매직넘버는 `afpm_studio/constants.py`로.
- **로깅**: `from loguru import logger`. 사용자 가시 메시지는 Qt 상태바 싱크가 받음.
- **파일 작성 규칙**:
  - 새 의존성 추가 시 `pyproject.toml` *과* `requirements.txt` 둘 다 갱신.
  - 새 서브패키지에 `__init__.py` 추가 시 그 안의 docstring에 **계획된 모듈 목록과 인용할 참고문헌**을 기재.
  - 코멘트는 **why**만. **what**은 안 씀.
- **테스트**: `pytest -m "not gui and not validation"`이 항상 통과해야 함. GUI/Validation 마커는 별도.

## 9. 절대 하면 안 되는 것

- 회전 애니메이션(`viewport.py::_on_rotate_tick`)을 실제 물리 회전으로 착각해서 거기에 토크/전류를 붙이지 말 것. **시각화 스텁**이며 Step 8에서 물리 루프로 교체됨.
- `show_placeholder()`의 도형을 Step 4 전에 “실제 FEM 메시”라고 사용하지 말 것. 시연용 형상.
- 백워드 호환 hack(`_old_*`, 미사용 변수 잔존 등)을 도입하지 말 것 — Step 단위로 깨끗하게 교체.
- 새 GUI 위젯을 만들 때 메인 스레드 외부에서 Qt 객체에 직접 접근하지 말 것. 시그널/슬롯으로 마샬링.
- 검증 케이스(A~E)의 허용오차를 코드 내에서 임의로 완화하지 말 것. `VALIDATION_TOL`은 PROMPT.md 사양과 묶여 있음.

## 10. 인용할 참고문헌 (docstring/주석에 자주 등장)

- Pyrhönen, Jokinen, Hrabovcová — *Design of Rotating Electrical Machines*, 2nd ed., Wiley, 2014.
- Gieras, Wang, Kamper — *Axial Flux Permanent Magnet Brushless Machines*, Springer.
- Aydin, Huang, Lipo — “Axial Flux Permanent Magnet Disc Machines: A Review”, 2004 (case B).
- Woolmer, McCulloch — “Analysis of the YASA Machine”, 2007 (case C).
- Mellor, Roberts, Turner — “Lumped Parameter Thermal Model for Electrical Machines”, 1991 (case D).
- Bertotti — *Hysteresis in Magnetism*, Academic Press, 1998 (철손).
- FEMM 4.2 — `pyfemm`로 자동 비교 (case E, Windows 한정).

## 11. 새 세션에서 작업을 이어받는 방법

1. 위 “2. 현재 진행 상태”로 어느 Step까지 됐는지 확인.
2. `py -m afpm_studio`로 실제 실행해서 동작 확인 (배경 실행, 로그 파일은
   `C:\Users\user\AppData\Local\AFPM-Studio\afpm-studio\Logs\afpm-studio.log`).
3. `py -c "import ast,pathlib; [ast.parse(p.read_text(encoding='utf-8')) for p in pathlib.Path('afpm_studio').rglob('*.py')]"` 로 신택스 무결성 확인.
4. 다음 Step의 PROMPT.md 명세 (Implementation Order 섹션)에 따라 진행.
   각 Step은 별도 커밋이 원칙.
5. 검증 케이스가 있는 Step (4·5·7·10)은 해당 케이스가 통과될 때까지 완료로 보지 않음.

## 12. 즉시 사용 가능한 후속 프롬프트 템플릿

새 Claude 대화에 그대로 붙여넣기 (이 CLAUDE.md를 함께 첨부):

```
첨부한 CLAUDE.md를 먼저 읽고 AFPM-Studio 프로젝트를 파악해줘.
현재 Step 1/10 완료 상태이며, 다음으로 [Step 2: 파라메트릭 AFPM
지오메트리 + 토폴로지 빌더]를 진행하려 해. PROMPT.md의 Step 2
명세에 따라 다음 일을 해줘:

1. afpm_studio/geometry/ 안에 AFPMConfig (pydantic 또는 dataclass)와
   토폴로지별 빌더 (SSSR / TORUS-NS / TORUS-NN / YASA / coreless)
   를 구현.
2. ui/viewport.py::show_placeholder를 새 빌더 출력으로 교체.
3. data/presets/yasa-15kW.json, torus-5kW.json, coreless-2kW.json
   샘플 프리셋 생성 + File→Open Preset에서 로드되도록 io/presets.py
   추가.
4. 테스트 추가 (tests/test_geometry.py).

코딩 표준(타입힌트, SI 내부, Pyrhonen 식 번호 인용, 로그)은
CLAUDE.md 8절을 따라. 완료 후 한 번에 커밋.
```

Step만 바꿔서 동일한 형식으로 Step 3~10 진행 가능.
