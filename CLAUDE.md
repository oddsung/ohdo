# ohdo

AI 와 대화하며 Windows 프로그램과 웹 작업을 단계별로 자동화하는 데스크톱 앱 (Electron + React 화면, Python 실행기).

> 2026-12-17: 옛 저장소(`ohdo`)에서 지금 앱이 쓰는 코드만 분리했다. 옛 화면(PySide6 `ui/`·`ui_v2/`, PyQt6)과
> `agent/`·`actions/`·`recognition/` 은 옛 저장소와 이 저장소의 이력에만 있다.

## 구조

```
desktop_v3/     화면 (Electron + React). src/main = 창·오버레이·브리지 실행, src/renderer = 화면
api_server/     화면과 core 를 잇는 로컬 서버 (FastAPI, 127.0.0.1 + 토큰)
core/           자동화의 핵심
  app_service.py        요청 → 프롬프트 → AI → 단계 저장·실행
  prompt_builder.py     AI 에 보내는 글 (config/prompts.json 과 함께)
  automation_shim.py    생성 코드에 주입하는 함수 (클릭·입력·표·목록·그림 찾기)
  workflow_engine.py    단계 순서대로 실행, execution_kernel.py / kernel_worker.py 실행 프로세스
  session_manager.py    세션·단계·캡처 저장, 내보내기·가져오기, 휴지통
  picked_codegen.py     고른 요소·캡처한 그림 → 코드 (AI 없이)
  saved_preview.py      저장된 값 확인, failure_masking.py / file_outline.py AI 로 보내는 정보 제한
config/         기본 설정과 프롬프트 (settings.json 은 사용자 것, 커밋 안 함)
tests/          단위 테스트
devloop/        실제 앱을 사용자처럼 돌리는 시험. 기록은 devloop/AI_USER_TEST.md
docs/           BUILD.md(설치본 만들기), ROADMAP.md, handoff.md(과거 결정)
```

## 실행과 시험

```powershell
uv sync --extra dev --extra build
cd desktop_v3; npm install; npm run dev        # 앱 실행

.venv\Scripts\python.exe -m tests.test_runner --suite core      # scenarios · prompt_quality · recording_fixtures
.venv\Scripts\python.exe -m ruff check .
cd desktop_v3; npm run typecheck; npm run build
cd devloop; npx tsx scenarios/ux/ui_check.mts                    # 화면 점검 (창·마우스 안 씀)
.venv\Scripts\python.exe devloop\scenarios\ux\image_check.py     # 그림 찾기 (실제 마우스)
.venv\Scripts\python.exe devloop\scenarios\ux\pick_run.py site_korea   # 실제 사이트 (실제 마우스, AI 사용)
```

실제 마우스를 쓰는 시험 전에는 사용자에게 알리고, 운영 DB·관리자 창이 열려 있으면 시작하지 않는다.

## 지킬 것

- **비밀값**: API 키 등은 화면·로그·커밋·AI 어디에도 내보내지 않는다.
- **AI 로 보내는 정보**는 사용자가 정한 범위만 (README "무엇을 보내나"). 늘리려면 먼저 묻는다.
- **짐작하지 않기**: 주입 함수는 대상을 하나로 정하지 못하면 예외를 낸다. 틀린 값을 저장하고 '완료' 로 끝내지 않는다.
- 시험 사이트 전용 문구를 프롬프트나 core 에 넣지 않는다.
- 주입 함수가 쓰는 라이브러리는 `desktop_v3/build/ohdo-bridge.spec` 에도 있어야 한다 (빌드 때 드러나지 않음 → `frozen_check.py`).
- 범위·우선순위·기술 결정이 바뀌면 `docs/ROADMAP.md` 의 §0 날짜와 §10 변경 로그를 함께 고친다.
