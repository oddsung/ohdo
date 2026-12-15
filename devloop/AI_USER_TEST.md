# AI 사용자 테스트 (AI-as-User) — 인계 노트

> 작성: 2026-12-15 (Claude 앱 세션에서 작성, Claude Code 로 이어서 작업하기 위한 인계)
> 대상: 설치본 ohdo v0.1.3 (`%LOCALAPPDATA%\Programs\ohdo`, desktop_v3 빌드) / 소스 작업 기준은 `desktop_v3/`
> 새 세션 첫 입력 예: "devloop/AI_USER_TEST.md 읽고 결함 A·B·C 수정부터 이어서 진행해줘"

## 1. 목적

기존 devloop 시나리오(고정 스크립트 회귀 테스트)와 별개로, **AI 가 실제 사용자처럼 ohdo 를 조작**해
"자연어 요청 → 코드 생성 → 실행 → 실제 결과"가 끝까지 되는지 검증한다.
사람이 하나하나 클릭·확인하던 사용자 테스트를 자동화해, 최종적으로는 야간 무인 루프
(테스트 PC 에서 AI 사용자 테스트 → 결함 보고서 → 개발 PC 에서 수정 → push → 재테스트)로 확장한다.

## 2. 테스트 원칙 (반드시 지킬 것)

1. **사용자처럼만 조작**: ohdo 화면(세션 생성, 채팅 입력, 전송, 전체 실행, 요소 선택, 녹화)으로만 진행.
   테스트 중에 ohdo 소스를 읽어 우회하거나, 생성 코드를 직접 고쳐 통과시키지 않는다.
2. **판정은 실제 산출물로**: ohdo 의 `성공`/`completed` 표시는 믿지 않는다(아래 결함 C).
   파일 존재·내용, 대상 앱 화면 값, 웹 DOM 등으로 판정한다.
3. **증거 보존**: 요청 프롬프트, 생성 코드(session.json), 콘솔 로그, 실행 전후 스크린샷을 남긴다.
4. **사용자 작업물 격리**: 테스트 PC 에 사용자 문서가 열려 있으면 안 된다(결함 A 참고).
   같은 PC 에서 돌릴 땐 테스트 전 메모장/엑셀 등 대상 앱을 모두 닫는다.

## 3. 환경 메모 (이 PC: LT-24-013-PC)

- 모니터 3대·배율 상이 → Windows-MCP 좌표/창 찾기가 헷갈림(App switch 가 "ohdo not found").
  **좌표 대신 UI 요소 이름(접근성 트리)으로 클릭**할 것. Electron(ohdo) 은 접근성 트리로 버튼·입력창이 잘 잡힌다.
- 보안: Defender 꺼짐, **Kaspersky Endpoint Security** 동작. 서명 없는 exe 첫 실행이 붙잡힐 수 있음(아래 4-0).
- AI 엔진 설정: `Agy CLI (구 Gemini)`. 단계당 코드 생성 약 45초.
- 세션 데이터: `%APPDATA%\ohdo\data\sessions\<id>\session.json` (생성 코드·step status 확인용).
- Claude Code 에서 화면 조작: `claude mcp add --scope user windows-mcp -- uvx windows-mcp` 후 `claude mcp list` 확인.
  Windows-MCP 는 **실제 마우스·키보드를 움직이므로** 테스트 중 PC 사용 금지, ohdo·대상 앱은 Claude Code 창과
  다른 모니터에 둘 것(붙여넣기가 VS Code/터미널로 들어갈 위험).

## 4. 시나리오 S1 — 메모장 입력 후 바탕화면 저장

절차(사용자 조작 그대로):
1. ohdo 실행 → `새 세션 만들기` → 이름 "테스트 S1 메모장 저장" → `생성`
2. 채팅 요청 3개를 순서대로 전송
   - "메모장을 열어줘"
   - "메모장에 '안녕하세요 ohdo 테스트입니다' 라고 입력해줘"
   - "바탕화면에 ohdo_s1_test.txt 라는 이름으로 저장해줘"
3. `전체 실행`
4. 판정: `C:\Users\doosung.oh\Desktop\ohdo_s1_test.txt` 존재 + 내용 == "안녕하세요 ohdo 테스트입니다"

결과(2026-12-15 21:13~21:20): **ohdo 콘솔은 "3/3 성공, 파일을 저장했습니다: ...ohdo_s1_test.txt" 였으나
실제 파일 없음 → 실패(거짓 성공)**. 이후 사용자가 수동으로 다시 해 보니 동작함 → 환경(열린 창·포커스) 의존적 비결정 실패.

### 4-0. (시작 전 발견) 설치본 첫 실행 무반응

- 첫 실행 시 ohdo.exe·ohdo-bridge.exe 프로세스는 떴지만 브리지가 CPU 0초·스레드 1개로 정지, 8765 미리슨,
  창이 50초 이상 안 뜸. 이후 재실행(시작 메뉴)은 5초 만에 정상. 브리지 단독 실행도 정상(READY 5초 이내).
- 추정: Kaspersky 가 서명 없는 exe 를 그날 첫 실행 시 붙잡음(당일 04:01 HIPS 정책 재적용 로그). 차단 로그는 없어 미확정.
- 제품 개선점: 브리지 대기 중 **창이 아예 안 보임**(main 이 `startPythonBridge()` 를 await 한 뒤 `createWindow()`,
  `desktop_v3/src/main/index.ts`). → 창/스플래시를 먼저 띄우고 "엔진 시작 중…" + 타임아웃 시 원인·재시도 표시.
  코드 서명 도입 시 보안 제품 지연도 줄어듦.

## 5. 발견 결함 (S1)

| # | 심각도 | 결함 | 원인 / 위치 | 수정 방향 |
|---|---|---|---|---|
| A | 높음 | 사용자가 이미 열어 둔 메모장(`wy-db-setup-gpo.ps1`)에 연결해 사용 | step1 생성 코드가 `connect(title_re=r".*메모장", found_index=0)` 로 아무 메모장에나 붙음. 프롬프트 가이드가 "재사용"을 유도 | 가이드에 "대상 앱은 새로 실행하거나(새 창/새 탭), 이번 세션이 띄운 창 핸들만 사용. 사용자 기존 문서 창 재사용 금지" 추가. 헬퍼로 `launch_fresh_notepad()` 류 제공 검토 |
| B | 높음 | 입력 대상 창 확인 없이 Ctrl+V / 단축키 전송 → 다른 창으로 입력이 갈 수 있음 | step2: `SetForegroundWindow` 후 확인 없이 `pyautogui.hotkey('ctrl','v')`. `core/workflow_engine.py` `save_as_to_path()`(1057행~)도 다이얼로그가 안 열려도 Ctrl+A → 붙여넣기 → Enter 를 **현재 foreground 창에 그대로 전송** | 입력 전 `GetForegroundWindow()==대상 hwnd` 검증(실패 시 재시도 후 raise). `save_as_to_path` 는 `_dlg != _before` 및 다이얼로그 클래스(`#32770`) 확인 후에만 진행, 아니면 raise. 가능하면 pywinauto UIA `set_edit_text`/`type_keys`로 대상 요소에 직접 입력 |
| C | 높음 | 거짓 성공 — 파일 미생성인데 "저장했습니다" 출력, step `completed` | `save_as_to_path()` 가 결과 검증 없음 + 가이드 #3 "try/except 강제"로 예외 삼킴(기존 devloop #6b 와 동일 뿌리) | `save_as_to_path()` 끝에 `os.path.exists(path)` 대기·검증, 실패 시 raise. 가이드 #3 의 except 는 print 후 **raise** 로(멱등 폴백 except 와 구분). 실행 결과를 산출물 검증으로 보강 |
| D | 중간 | 사용자 클립보드 덮어씀 | 한글 입력을 pyperclip 복사 + Ctrl+V 로 처리 | 원래 클립보드 백업 → 입력 후 복원 헬퍼 |
| E | 낮음 | 새 세션 기본 이름이 UTC 시각("12-15 12:13", 실제 21:13) | desktop_v3 세션 생성 다이얼로그 기본값 | 로컬 시간대로 표시 |
| F | 낮음 | 전체 실행 중에도 step 카드가 계속 `pending` | 실행 완료 후 refetch 로만 갱신 | 실행 WS 이벤트로 step 별 running/completed/failed 즉시 반영 |

참고: 하단 상태 표시 "bridge v0.2.0" 과 앱 버전 0.1.3 이 다름 — 의도된 별도 버전인지 확인.

## 6. 다음 작업

1. 결함 A·B·C 수정 (`config/prompts.json` 가이드는 `json.load → 수정 → json.dump(ensure_ascii=False)` 로 편집,
   `core/workflow_engine.py` 헬퍼) + `tests/test_core.py` 회귀 테스트 추가 → `python -m tests.test_runner --suite core`
2. S1 재실행으로 검증(대상 앱 모두 닫은 상태 / 사용자 메모장 열린 상태 두 가지 모두)
3. 시나리오 확장: 계산기(요소 선택 포함), 엑셀 A열 → 웹폼, 녹화 기반 시나리오, 비개발자식 모호한 프롬프트 버전
4. 테스트 결과 보고서 형식 고정(시나리오 / 프롬프트 / 생성 코드 / 콘솔 / 스크린샷 / 산출물 판정 / 결함)
5. 통과 시나리오는 devloop 고정 스크립트로 전환(토큰 없이 회귀)
6. 별도 테스트 PC 구성(Claude Code + Windows-MCP, 자동 로그인·잠금/절전 해제, 사용자 작업물 없음) → 야간 루프
