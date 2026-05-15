# AFPM-Studio 사용 가이드

축방향 자속 영구자석(AFPM) 모터 실시간 3D 시뮬레이터. 본 문서는
현재 단계(Step 1~2 + 1.5/1.7/1.8 사전작업)에서 **실제로 동작하는**
기능만 다룹니다. 미구현 기능은 §12에 별도 명시.

---

## 1. 무엇이 되고 무엇이 안 되는지

### 지금 가능

- **5개 AFPM 토폴로지**의 파라메트릭 3D 형상 렌더링
  (YASA / SSSR / TORUS-NS / TORUS-NN / Coreless)
- **실시간 물리 시뮬레이션** (별도 QThread에서 구동)
  - 해석 AFPM 토크 모델 (코깅 + 6θe/12θe 고조파 포함)
  - FOC 외측 토크 PI + 동기좌표 고조파 리플 보상기
  - 강체 로터 동역학 J·ω̇ = T_em - T_load - B·ω
- **파라미터 라이브 편집**: 트리 값을 바꾸면 시뮬레이션에 즉시 반영
- **JSON 프리셋 저장/로드** (YASA-15kW, TORUS-5kW, Coreless-2kW 샘플 동봉)
- **4채널 스코프 패널** (ω/T_em/i_q/θ_m 등 7개 신호 중 선택)
- **상태바**: 회전속도 [rpm], 전자기 토크 [N·m], UI FPS

### 아직 안 되는 것 (해당 Step에서 합류)

| 기능 | 합류 시점 |
|---|---|
| Bezier 슬롯 프로파일 에디터 + 증분 리메시 | Step 3 |
| 2D 축대칭 자기정역학 FEM (case A) | Step 4 |
| 2.5D Maxwell stress 토크 (case B) | Step 5 |
| 비이상 인버터 / 데드타임 / 스위칭 손실 | Step 6 |
| 철손 / 동손 / LPTN 열 모델 | Step 7 |
| 필드 오버레이 / 스트림라인 / 프로브 | Step 8 |
| 드라이브 사이클 / DOE 스윕 / 효율맵 | Step 9 |
| 검증 스위트 (cases A~E) | Step 10 |

---

## 2. 실행

### 빌드된 단일 실행파일

```
dist/AFPM-Studio.exe        # Windows
```

더블클릭 또는 명령행에서:

```powershell
.\dist\AFPM-Studio.exe
```

### 개발자 모드 (소스에서 직접)

```powershell
py -m afpm_studio
```

### CLI 옵션

```
--log-level {DEBUG,INFO,SUCCESS,WARNING,ERROR}   기본 INFO
--preset PATH                                     시작 시 프리셋 자동 로드
--no-gpu                                          GPU 가속 비활성화 (현재는 영향 없음)
--version                                         버전 출력 후 종료
```

예시:

```powershell
py -m afpm_studio --log-level DEBUG --preset data/presets/yasa-15kW.json
```

---

## 3. 화면 구성

```
+--------------------------------------------------------------+
| File   Simulation   View   Help                              |  메뉴바
+--------------------------------------------------------------+
| [New] [Open] [Save] | [Run] [Pause] [Stop] | [Export]        |  툴바
+----------------+--------------------------+------------------+
| Topology: ▼ ▼  |                          | ch [speed rpm] ▼ |
|                |                          |  ╱╲╱╲╱╲╱╲╱       |
| ▶ Geometry     |    3D 뷰포트            +------------------+
| ▶ Slot         |    (마우스로 회전·줌)    | ch [T_em Nm] ▼   |
| ▶ Winding      |                          |  ─~──~──~──~     |
| ▶ Magnet       |    [stator / rotor /     +------------------+
| ▶ Electrical   |     magnets / shaft]     | ch [i_q A] ▼     |
| ▶ Thermal      |                          |  ━━━━━━━         |
| ▶ Drive        |                          +------------------+
|                |                          | ch [theta_m deg] |
|                |                          |  /│/│/│/│/│      |
+----------------+--------------------------+------------------+
| Running  ω: 239.8 rpm  T_em: +0.500 Nm   UI: 58.4 FPS         |  상태바
+--------------------------------------------------------------+
```

각 도크는 **드래그로 이동/플로팅 가능**. 닫은 도크는 View 메뉴에서 복귀.

---

## 4. 기본 워크플로우 (3분 안내)

1. 앱 실행 → 기본 **YASA** 토폴로지 형상이 중앙 뷰포트에 표시됨
2. 좌측 트리에서 **Drive** 그룹 펼침
3. 메뉴 **Simulation → Run** (또는 **F5**, 또는 툴바 [Run])
4. 로터가 가속하면서 약 2.5초 안에 **약 240 rpm**에 도달
5. 우측 스코프에서 speed/T_em/i_q/θ_m 4채널이 실시간으로 그려짐
6. 트리에서 **Drive / T_ref** 값을 0.5 → 1.0으로 더블클릭 편집 → 엔터
7. ω가 즉시 **약 478 rpm**으로 가속
8. **Ctrl+R**: 리플 보상기 ON/OFF 토글 — T_em 채널 파형의 리플이 펼/평탄해짐
9. **F7** (Stop): 로터 정지 + θ_m=0 리셋 + 스코프 클리어
10. 창 닫기 → 물리 스레드 깨끗하게 종료 (`shutdown()` join)

---

## 5. 토폴로지 (좌측 상단 콤보박스)

| 표시 이름 | 형상 (위→아래) | 사용처 |
|---|---|---|
| **YASA** (yokeless, 2 stators + 1 rotor) | 위 스테이터 톱니 / 자석 / 아래 스테이터 톱니 | 고토크밀도 EV, 항공 추진 |
| **SSSR** (single-stator single-rotor) | 스테이터 / 에어갭 / 자석 / 로터 백아이언 | 입문용, 단순 구조 |
| **TORUS-NS** (NS magnet alignment) | 위 로터 / 토로이달 스테이터 / 아래 로터 (자석 같은 방향) | 축방향 자속 사용 |
| **TORUS-NN** (NN magnet alignment) | TORUS-NS와 동일 형상, 아래 로터 극성 반전 | 원주방향 자속 사용 |
| **Coreless** (zero-cogging) | 자석 로터 2개 + 중앙 코일 묶음 (철심 없음) | 무코깅, 저진동 |

토폴로지를 바꾸면 **즉시** 형상이 재생성됩니다 (회전 중에도 가능 — 회전각 유지).

---

## 6. 파라미터 편집 방법

### 편집 절차

1. 좌측 트리에서 그룹(▶) 클릭하여 펼침
2. **Value 열 더블클릭** (또는 행 선택 후 **F2**) → 인라인 편집기 활성화
3. 숫자 입력 → **Enter**
4. 잘못된 입력(비숫자)이면 자동으로 이전 값으로 되돌림 + 상태바에 경고

### 그룹별 항목

#### Geometry (형상)
| 항목 | 단위 | 기본값 | 형상 반영 | 물리 반영 |
|---|---|---|---|---|
| Outer diameter D_o | mm | 240 | ✓ | (Step 4 FEM에서) |
| Inner diameter D_i | mm | 150 | ✓ | (Step 4) |
| Axial length L_axial | mm | 60 | ✓ | (Step 4) |
| Airgap g | mm | 1.0 | ✓ (×6 과장 표시) | (Step 4) |
| Magnet thickness h_m | mm | 6.0 | ✓ | (Step 4) |
| Pole-arc ratio alpha_p | - | 0.78 | ✓ (자석 폭) | (Step 4) |
| **Pole pairs p** | - | 8 | ✓ | **✓** (K_t = 1.5·p·λ, 코깅 차수) |
| **Slot count Q_s** | - | 24 | ✓ (톱니 수) | **✓** (코깅 차수 N_lcm) |
| Slots/pole/phase q | - | 0.5 | - | (Step 6) |
| Stator yoke h_yoke | mm | 8.0 | ✓ | (Step 4) |
| Rotor back h_rotor_back | mm | 6.0 | ✓ | (Step 4) |
| Shaft diameter D_shaft | mm | 30.0 | ✓ | - |
| Tooth fill ratio | - | 0.55 | ✓ | (Step 3 Bezier) |

#### Slot (슬롯 프로파일)
Step 3 Bezier 에디터 도착 전까지는 모두 placeholder. 편집은 가능하지만 형상에 영향 없음.

#### Winding (권선)
Step 6 회로 모델 도착 전까지는 placeholder. 편집 가능 하지만 시뮬레이션에 영향 없음.

#### Magnet (자석)
| 항목 | 단위 | 기본값 | 물리 반영 |
|---|---|---|---|
| Br at 20 degC | T | 1.32 | (Step 4) |
| Mu_r | - | 1.05 | (Step 4) |
| alpha_Br | 1/K | -0.0012 | (Step 7 열) |
| Skew angle | deg | 0.0 | (Step 3) |
| **lambda_PM** | Wb | 0.08 | **✓** (K_t = 1.5·p·λ) |
| **T_cog amplitude** | Nm | 0.05 | **✓** (코깅 진폭) |
| **h6 ratio** | - | 0.04 | **✓** (6θe 리플 진폭) |
| **h12 ratio** | - | 0.015 | **✓** (12θe 리플 진폭) |

#### Electrical (전기)
Step 6 인버터 미구현. 편집 가능하지만 영향 없음.

#### Thermal (열)
Step 7 LPTN 미구현. 편집 가능하지만 영향 없음.

#### Drive (실시간 동작점) — **모두 즉시 반영**
| 항목 | 단위 | 기본값 | 의미 |
|---|---|---|---|
| **T_ref** | Nm | 0.5 | 외측 토크 PI 기준값 |
| **T_load** | Nm | 0.0 | 일정 부하 토크 |
| **J inertia** | kg·m² | 0.01 | 로터+감속부 합산 관성 |
| **B_visc** | Nm·s | 0.02 | 점성 댐핑 계수 |
| **Ripple comp** | - | 0 | 1 = 리플 보상기 ON, 0 = OFF (메뉴 Ctrl+R도 동등) |

**정상상태 식**: ω_steady = (T_ref − T_load) / B_visc, 시정수 τ = J / B_visc.

---

## 7. 시뮬레이션 제어

| 동작 | 메뉴 / 단축키 | 효과 |
|---|---|---|
| Run | Simulation → Run / **F5** | 물리 스레드 timeout 시작 → 적분 진행 (33 ms 주기, 330 sub-step @ dt=1e-4 s) |
| Pause | Simulation → Pause / **F6** | 적분 동결 (θ_m, ω, i_q 상태 보존) |
| Stop | Simulation → Stop / **F7** | 적분 정지 + 모든 상태 0 리셋 + 스코프 클리어 |
| Toggle Ripple Comp | Simulation → Toggle Ripple Compensator / **Ctrl+R** | 리플 보상기 ON ↔ OFF |
| Validation Suite | Simulation → Run Validation Suite | (Step 10에서 cases A~E 자동 검증) |

---

## 8. 3D 뷰포트 조작

| 동작 | 마우스 |
|---|---|
| 회전 (orbit) | **좌 드래그** |
| 팬 (pan) | **Shift + 좌 드래그** 또는 **중간 드래그** |
| 줌 | **휠** 또는 **우 드래그** |

| 메뉴 동작 | 효과 |
|---|---|
| View → Reset View | 카메라를 iso 뷰로 복귀 |
| View → Toggle X-Ray | 모든 액터의 불투명도 0.35 ↔ 1.0 |

색 코드:
- **빨강** = N극 자석, **파랑** = S극 자석
- 회색 톤 = 스테이터 톱니/요크
- 갈색 톤 = 로터 백아이언
- 진회색 원기둥 = 샤프트
- 주황 (coreless 전용) = 코일 묶음

---

## 9. 스코프 패널 (우측, 4채널)

각 채널 상단 **콤보박스**로 표시 신호 선택 (총 7개 신호):

| 콤보 라벨 | 단위 | 출처 |
|---|---|---|
| omega_m [rad/s] | rad/s | 물리 엔진 |
| speed [rpm] | rpm | omega_m × 60/2π |
| theta_m [deg] | deg | 기계각 (0~360, wrap) |
| theta_e [deg] | deg | p_pairs × theta_m (wrap) |
| T_em [Nm] | N·m | 해석 AFPM 토크 |
| T_ref [Nm] | N·m | Drive 그룹의 설정값 |
| i_q [A] | A | TorqueLoop 출력 |

샘플링: 30 Hz (UI 틱). 링 버퍼 깊이 4096 → 약 136초 분량 유지.

---

## 10. 프리셋 (JSON)

### 동봉된 샘플 (`data/presets/`)

| 파일 | 토폴로지 | 주요 사양 |
|---|---|---|
| `yasa-15kW.json` | YASA | D_o=240, D_i=150, L=60, p=8, Q=24, h_m=6 mm |
| `torus-5kW.json` | TORUS-NS | D_o=200, D_i=110, L=50, p=6, Q=18 |
| `coreless-2kW.json` | Coreless | D_o=180, D_i=90, L=40, p=5, Q=15, h_m=8 mm |

### 로드

1. **File → Open Preset...**
2. `data/presets/` 폴더에서 .json 선택
3. 트리·뷰포트·엔진 모두 새 설정으로 갱신 (시뮬레이션 자동 정지)

### 저장

1. **File → Save Preset...**
2. 파일 이름 입력 → 현재 트리 상태가 JSON으로 저장됨
3. 알 수 없는 키는 로드 시 자동 무시 → 향후 스키마 확장 호환

---

## 11. 키보드 단축키 정리

| 키 | 동작 |
|---|---|
| F2 | 선택한 트리 행의 Value 편집 |
| F5 | Run |
| F6 | Pause |
| F7 | Stop |
| Ctrl+R | Toggle Ripple Compensator |
| Ctrl+N | File → New (기본값 복귀) |
| Ctrl+O | File → Open Preset |
| Ctrl+S | File → Save Preset |
| Ctrl+Q | Exit |

---

## 12. 권장 실습 시나리오

### 시나리오 1 — 기본 가속 곡선 관찰
1. **F5** → 약 2.5초간 ω 가속 관찰 (시정수 τ = J/B = 0.01/0.02 = 0.5 s)
2. ch.1 (speed [rpm]) 곡선이 약 240 rpm으로 수렴
3. ch.2 (T_em) → 처음에는 큰 양수(가속), steady state에서 약 0.5 N·m (= T_ref)
4. ch.3 (i_q) → T_ref/(1.5·p·λ_PM) = 0.5/(1.5·8·0.08) ≈ **0.52 A**로 수렴

### 시나리오 2 — 부하 토크 효과
1. 시나리오 1 steady state 유지
2. Drive → T_load 를 0 → 0.2로 편집
3. ω가 (T_ref − T_load)/B = 0.3/0.02 = **15 rad/s = 143 rpm**로 감속
4. i_q는 그대로 0.52 A (모든 토크가 T_em으로 공급되어야 함)

### 시나리오 3 — 토폴로지 비교
1. **F7** (Stop)
2. Topology 콤보를 YASA → SSSR → TORUS-NS → Coreless 순차 클릭
3. 각 토폴로지의 z축 적층 구조 비교
4. SSSR은 자석이 한 쪽만, YASA는 자석 중앙, TORUS/Coreless는 자석 두 쪽

### 시나리오 4 — 리플 보상 비교
1. Magnet → T_cog amplitude를 0.05 → 0.0으로 (코깅 제거, 순수 6θe/12θe만)
2. Drive → T_ref를 0.5 → 2.0으로 (리플 진폭이 T_ref 비례)
3. **F5** (Run) → 약 3초 대기 (steady state 도달)
4. ch.2 (T_em) 파형 확인: 60 rad/s 부근에서 6θe/12θe 리플 보임
5. **Ctrl+R** (Ripple ON) → 리플 진폭이 약 1/10로 감소 (>20 dB 감쇠)
6. 시각적 확인이 어려우면 `examples/ripple_compensation_demo.py` 별도 실행

### 시나리오 5 — 프리셋 비교
1. **F7** (Stop)
2. **Ctrl+O** → `data/presets/yasa-15kW.json` 로드
3. 트리에서 p_pairs=8, Q_s=24, lambda_PM=0.08 확인
4. **F5** → 동작 확인
5. **Ctrl+O** → `data/presets/coreless-2kW.json` 로드
6. 톱니가 사라지고 주황색 코일 묶음으로 바뀜, p_pairs=5로 자석 10개

---

## 13. 알려진 제약 / 주의점

| 항목 | 설명 |
|---|---|
| 비주얼 앨리어싱 | ω > ~300 rpm 시 30 Hz 렌더링으로 자석이 거꾸로 도는 것처럼 보일 수 있음 (wagon-wheel 효과). 실제 ω는 상태바·스코프에서 확인. |
| 시각화 에어갭 과장 | g 값을 6배 과장해서 그려서 슬롯과 자석이 명확히 보이게 함. 실제 g는 트리 값. |
| 시뮬레이션 ↔ 실시간 비율 | 현재 1:1 (실시간). 가속 시뮬은 Step 8에서 추가. |
| 모든 파라미터가 물리 반영은 아님 | §6의 표에서 "물리 반영" 컬럼이 ✓인 항목만 실제 시뮬레이션에 영향. 나머지는 해당 Step에서 합류. |
| FEM·필드 시각화 | Step 4 도착 전 = placeholder만 표시. 필드 오버레이 메뉴는 Step 8에서 활성화. |

---

## 14. 문제 해결

| 증상 | 원인 / 해결 |
|---|---|
| 빌드된 .exe가 즉시 닫힘 | 콘솔 트레이스백 미표시 (--windowed). `py build_exe.py --debug`로 재빌드 후 콘솔에서 traceback 확인. |
| 3D 뷰포트가 흰 화면 / 검정 화면 | GPU 드라이버 / OpenGL 컨텍스트 문제. 다른 PyVista 예제로 OpenGL 확인. Intel 내장 그래픽에서는 드라이버 업데이트 권장. |
| 회전이 너무 빨라서 안 보임 | Drive → T_ref 줄이거나 B_visc 늘려서 ω를 낮춤. 또는 Pause로 정지 후 ω 값(상태바)만 확인. |
| 파라미터 편집 후 Enter 눌렀는데 반응 없음 | 비숫자 입력이거나 단위 변환 실패. 상태바의 경고 로그 확인. |
| F5 눌렀는데 회전 안 함 | 이전 F7 직후라면 트리 값이 reset 되었는지 확인 (Drive/T_ref가 0이 아닌지). |
| 스코프 채널이 비어 있음 | 보고 있는 신호 키가 엔진에서 emit 되지 않음. 콤보박스에서 다른 신호 선택. |
| 종료 시 "QThread destroyed" 경고 | `closeEvent`에서 `engine.shutdown()`이 호출되지 않음. 정상 경로면 발생하지 않음 — 발생 시 버그 리포트. |

---

## 15. 더 알아보기

- **README.md** — 빌드/CI/저장소 구조 요약
- **CLAUDE.md** — 프로젝트 컨텍스트 (AI 협업용)
- **PROMPT.md** (저장소에 동봉 안 됨, 최초 작업 지시서) — 전체 10 단계 사양
- **참고문헌** (코드 docstring에서 인용):
  - Pyrhönen et al., *Design of Rotating Electrical Machines*, 2014
  - Gieras, Wang, Kamper, *Axial Flux PM Brushless Machines*, Springer
  - Aydin et al., "Axial Flux PM Disc Machines: A Review", 2004
  - Woolmer, McCulloch, "Analysis of the YASA Machine", 2007
  - Mellor, Roberts, Turner, "Lumped Parameter Thermal Model", 1991
  - Bertotti, *Hysteresis in Magnetism*, 1998
  - Mattavelli, "Synchronous-frame harmonic control", IEEE TIA 2001
  - Aström, Hägglund, *PID Controllers*, 2nd ed., 1995
