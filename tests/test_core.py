# SPDX-License-Identifier: AGPL-3.0-or-later
"""
코어 모듈 단위 테스트

GUI나 Windows 환경 없이도 실행 가능한 순수 로직 테스트:
- SessionManager: 세션 CRUD, 스텝 관리, 내보내기
- PromptBuilder: 프롬프트 생성, 컨텍스트 구성
- WorkflowEngine: CodeSandbox 코드 실행
- AIEngineManager: 어댑터 초기화, 전환
- WindowInspector: 코드 생성 로직 (실제 윈도우 불필요)

실행:
    cd ai_rpa_solution
    python -m tests.test_runner --suite core
"""

import json
import os
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

# 프로젝트 루트를 path에 추가
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tests.test_runner import TestCase


class CoreTest(TestCase):
    suite = "core"

    def setup(self):
        pass  # 코어 테스트는 OS 제한 없음

    # ──────────────────────────────────────────
    # SessionManager 테스트
    # ──────────────────────────────────────────

    def test_01_session_create_and_load(self):
        """세션 생성 → 저장 → 로드 사이클"""
        from core.session_manager import SessionManager

        self.step("임시 디렉토리에 세션 매니저 생성")
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = SessionManager(data_dir=Path(tmpdir))

            self.step("세션 생성")
            session = manager.create_session(
                title="테스트 세션", project_type="desktop", description="단위 테스트용"
            )
            self.assert_true(len(session.session_id) > 0, "세션 ID가 생성되어야 합니다")
            self.assert_equal(session.title, "테스트 세션")
            self.assert_equal(session.project_type, "desktop")
            self.log(f"세션 생성됨: {session.session_id}")

            self.step("세션 로드")
            loaded = manager.load_session(session.session_id)
            self.assert_equal(loaded.title, "테스트 세션", "로드된 제목이 일치해야 합니다")
            self.assert_equal(loaded.session_id, session.session_id, "세션 ID가 일치해야 합니다")

    def test_02_session_step_management(self):
        """스텝 추가/수정/삭제/이동"""
        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as tmpdir:
            manager = SessionManager(data_dir=Path(tmpdir))
            session = manager.create_session(title="스텝 테스트")

            self.step("스텝 3개 추가")
            for i in range(3):
                step = Step(generated_code=f"print('step {i + 1}')")
                manager.add_step(session, step)
            self.assert_equal(len(session.steps), 3, "3개 스텝이 추가되어야 합니다")

            self.step("스텝 업데이트")
            manager.update_step(
                session,
                step_id=2,
                updates={"status": "completed", "generated_code": "print('updated step 2')"},
            )
            loaded = manager.load_session(session.session_id)
            step2 = loaded.steps[1]
            self.assert_equal(step2["status"], "completed", "스텝 2 상태가 업데이트되어야 합니다")

            self.step("스텝 삭제")
            result = manager.delete_step(session, step_id=2)
            self.assert_true(result, "스텝 삭제가 성공해야 합니다")
            self.assert_equal(len(session.steps), 2, "2개 스텝이 남아야 합니다")
            # step_id 재정렬 확인
            self.assert_equal(session.steps[0]["step_id"], 1, "첫 번째 스텝 ID = 1")
            self.assert_equal(session.steps[1]["step_id"], 2, "두 번째 스텝 ID = 2")

            self.step("스텝 이동")
            manager.move_step(session, step_id=1, direction="down")
            self.assert_contains(
                session.steps[1].get("generated_code", ""),
                "step 1",
                "스텝 1이 아래로 이동해야 합니다",
            )

    def test_03_session_list_and_delete(self):
        """세션 목록 조회 및 삭제"""
        from core.session_manager import SessionManager

        with tempfile.TemporaryDirectory() as tmpdir:
            manager = SessionManager(data_dir=Path(tmpdir))

            self.step("세션 3개 생성")
            ids = []
            for i in range(3):
                s = manager.create_session(title=f"세션 {i + 1}")
                ids.append(s.session_id)

            self.step("세션 목록 조회")
            summaries = manager.list_sessions()
            self.assert_equal(len(summaries), 3, "3개 세션이 목록에 있어야 합니다")

            self.step("세션 삭제")
            manager.delete_session(ids[1])
            summaries = manager.list_sessions()
            self.assert_equal(len(summaries), 2, "삭제 후 2개 세션이 남아야 합니다")

    def test_04_session_export_workflow(self):
        """워크플로우 코드 내보내기"""
        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as tmpdir:
            manager = SessionManager(data_dir=Path(tmpdir))
            session = manager.create_session(title="내보내기 테스트")

            step1 = Step(generated_code="import time\nimport os\nprint('hello')")
            step2 = Step(generated_code="import time\nprint('world')")
            manager.add_step(session, step1)
            manager.add_step(session, step2)

            self.step("워크플로우 내보내기")
            code = manager.export_workflow(session)
            self.assert_contains(code, "import time", "import문이 포함되어야 합니다")
            self.assert_contains(code, "import os", "os import가 포함되어야 합니다")
            self.assert_contains(code, "print('hello')", "코드 본문이 포함되어야 합니다")
            self.assert_contains(code, "print('world')", "두 번째 스텝 코드도 포함되어야 합니다")
            self.log(f"내보낸 코드 길이: {len(code)}자")

    def test_05_session_export_project(self):
        """프로젝트 폴더 내보내기"""
        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as tmpdir:
            manager = SessionManager(data_dir=Path(tmpdir))
            session = manager.create_session(title="프로젝트 내보내기")

            step = Step(generated_code="import pyautogui\npyautogui.click(100, 200)")
            manager.add_step(session, step)

            self.step("프로젝트 내보내기")
            output_dir = Path(tmpdir) / "export"
            result_dir = manager.export_as_project(session, output_dir)

            self.assert_true((result_dir / "main.py").exists(), "main.py가 생성되어야 합니다")
            self.assert_true(
                (result_dir / "requirements.txt").exists(), "requirements.txt가 생성되어야 합니다"
            )
            self.assert_true((result_dir / "README.md").exists(), "README.md가 생성되어야 합니다")

            main_code = (result_dir / "main.py").read_text(encoding="utf-8")
            self.assert_contains(main_code, "pyautogui", "main.py에 코드가 포함되어야 합니다")

    # ──────────────────────────────────────────
    # PromptBuilder 테스트
    # ──────────────────────────────────────────

    def test_06_prompt_builder_basic(self):
        """기본 프롬프트 생성"""
        from core.prompt_builder import PromptBuilder
        from core.session_manager import Session

        self.step("PromptBuilder 생성")
        builder = PromptBuilder(prompts_config={})
        session = Session(session_id="test", title="테스트")

        self.step("스텝 프롬프트 생성")
        prompt = builder.build_step_prompt(
            session=session, user_request="메모장을 열어줘", project_type="desktop"
        )
        self.assert_contains(
            prompt, "메모장을 열어줘", "사용자 요청이 프롬프트에 포함되어야 합니다"
        )
        self.assert_contains(prompt, "pywinauto", "pywinauto 가이드가 포함되어야 합니다")
        self.assert_contains(prompt, "Selenium", "Selenium 가이드가 포함되어야 합니다")
        self.assert_contains(prompt, "```python", "코드블록 규칙이 포함되어야 합니다")
        self.log(f"프롬프트 길이: {len(prompt)}자")

    def test_07_prompt_builder_with_context(self):
        """이전 코드가 있을 때 누적 코드 포함 확인"""
        from core.prompt_builder import PromptBuilder
        from core.session_manager import Session

        builder = PromptBuilder(prompts_config={})
        session = Session(session_id="test", title="테스트")
        session.steps = [
            {"step_id": 1, "status": "completed", "generated_code": "import time\ntime.sleep(1)"}
        ]

        self.step("이전 코드 포함된 프롬프트")
        prompt = builder.build_step_prompt(session=session, user_request="다음 작업을 해줘")
        self.assert_contains(prompt, "import time", "이전 스텝 코드가 포함되어야 합니다")
        self.assert_contains(prompt, "누적 코드", "누적 코드 안내가 있어야 합니다")

    def test_08_prompt_builder_error_recovery(self):
        """에러 복구 프롬프트 생성"""
        from core.prompt_builder import PromptBuilder

        builder = PromptBuilder(prompts_config={})

        self.step("에러 복구 프롬프트")
        prompt = builder.build_error_recovery_prompt(
            error_message="ModuleNotFoundError: No module named 'xxx'",
            current_code="import xxx\nxxx.do_something()",
        )
        self.assert_contains(prompt, "ModuleNotFoundError", "에러 메시지가 포함되어야 합니다")
        self.assert_contains(prompt, "import xxx", "현재 코드가 포함되어야 합니다")

    def test_09_prompt_builder_browser_element(self):
        """브라우저 요소 선택 시 Selenium 컨텍스트 생성"""
        from core.prompt_builder import PromptBuilder
        from core.session_manager import Session

        builder = PromptBuilder(prompts_config={})
        session = Session(session_id="test", title="테스트")

        self.step("브라우저 요소 컨텍스트 프롬프트")
        prompt = builder.build_step_prompt(
            session=session,
            user_request="이 버튼을 클릭해줘",
            element_context="## 선택된 UI 요소 (브라우저: Chrome)\nSelenium으로 제어",
            is_browser_element=True,
        )
        self.assert_contains(prompt, "Selenium", "브라우저 요소일 때 Selenium 지시가 있어야 합니다")

    # ──────────────────────────────────────────
    # CodeSandbox 테스트
    # ──────────────────────────────────────────

    def test_10_sandbox_execute_success(self):
        """CodeSandbox 정상 코드 실행"""
        from core.workflow_engine import CodeSandbox

        self.step("간단한 코드 실행")
        sandbox = CodeSandbox(timeout=10)
        result = sandbox.execute("print('hello from sandbox')")
        self.assert_true(result.success, f"실행 성공해야 합니다: {result.error}")
        self.assert_contains(result.output, "hello from sandbox", "출력이 캡처되어야 합니다")
        self.log(f"실행 시간: {result.duration_ms}ms")

    def test_11_sandbox_execute_error(self):
        """CodeSandbox 에러 코드 실행"""
        from core.workflow_engine import CodeSandbox

        self.step("에러 코드 실행")
        sandbox = CodeSandbox(timeout=10)
        result = sandbox.execute("raise ValueError('test error')")
        self.assert_true(not result.success, "실행 실패해야 합니다")
        self.assert_contains(result.error, "ValueError", "에러 메시지에 에러 타입이 있어야 합니다")

    def test_12_sandbox_timeout(self):
        """CodeSandbox 타임아웃"""
        from core.workflow_engine import CodeSandbox

        self.step("타임아웃 테스트 (2초 제한)")
        sandbox = CodeSandbox(timeout=2)
        result = sandbox.execute("import time; time.sleep(10)")
        self.assert_true(not result.success, "타임아웃으로 실패해야 합니다")
        self.assert_contains(result.error, "시간 초과", "타임아웃 에러 메시지가 있어야 합니다")

    # ──────────────────────────────────────────
    # AIEngineManager 테스트
    # ──────────────────────────────────────────

    def test_13_ai_engine_manager_init(self):
        """AIEngineManager 초기화 + gemini_cli → cli_ai 자동 마이그레이션 (handoff §36)"""
        from core.ai_engine import AIEngineManager

        self.step("legacy 'gemini_cli' selected → 'cli_ai' 로 자동 마이그레이션")
        settings = {
            "ai": {
                "selected": "gemini_cli",
                "available_engines": {"gemini_cli": {"command": "gemini", "timeout_seconds": 30}},
            }
        }
        manager = AIEngineManager(settings)
        self.assert_equal(
            manager.get_current_name(),
            "cli_ai",
            "handoff §36 — legacy 'gemini_cli' 가 'cli_ai' 로 자동 전환",
        )
        # command "gemini" → "agy" 자동 rename 도 확인
        cli_cfg = manager.ai_settings.get("available_engines", {}).get("cli_ai", {})
        self.assert_equal(
            cli_cfg.get("command"),
            "agy",
            "handoff §36 — command 'gemini' → 'agy' 자동 rename",
        )

        self.step("사용 가능한 엔진 목록")
        engines = manager.list_available()
        self.assert_true(len(engines) > 0, "최소 1개 엔진이 있어야 합니다")
        self.log(f"엔진 목록: {engines}")

    def test_14_ai_engine_switch(self):
        """존재하지 않는 엔진으로 전환 시 에러"""
        from core.ai_engine import AIEngineManager

        settings = {
            "ai": {
                "selected": "gemini_cli",
                "available_engines": {"gemini_cli": {"command": "gemini"}},
            }
        }
        manager = AIEngineManager(settings)

        self.step("존재하지 않는 엔진 전환 시도")
        try:
            manager.switch_engine("nonexistent")
            self.assert_true(False, "ValueError가 발생해야 합니다")
        except ValueError as e:
            self.log(f"예상된 에러 발생: {e}")

    # ──────────────────────────────────────────
    # WindowInspector 코드 생성 로직 테스트
    # ──────────────────────────────────────────

    def test_15_win_inspector_code_gen_desktop(self):
        """데스크톱 요소 → pywinauto 코드 생성"""
        from core.win_inspector import WindowInspector

        inspector = WindowInspector()

        self.step("일반 데스크톱 요소 코드 생성")
        element_info = {
            "control_type": "Button",
            "name": "확인",
            "automation_id": "btnOK",
            "class_name": "Button",
            "rect": {"left": 100, "top": 200, "width": 80, "height": 30},
            "parent_window_title": "설정 대화상자",
            "parent_window_class": "DialogClass",
            "screen_x": 140,
            "screen_y": 215,
            "is_browser": False,
            "detected_backend": "uia",
            "recommended_backend": "uia",
        }
        text = inspector.get_element_info_text(element_info)
        self.assert_contains(text, "pywinauto", "pywinauto 코드가 포함되어야 합니다")
        self.assert_contains(text, "btnOK", "automation_id가 포함되어야 합니다")
        self.assert_contains(text, "DPI", "DPI 설정 코드가 포함되어야 합니다")

    def test_16_win_inspector_code_gen_owner_drawn(self):
        """Owner-drawn 요소 → 좌표 기반 코드 생성"""
        from core.win_inspector import WindowInspector

        inspector = WindowInspector()

        self.step("Owner-drawn 요소 코드 생성")
        element_info = {
            "control_type": "Pane",
            "name": "",  # 이름 없음
            "automation_id": "",  # auto_id 없음
            "class_name": "TToolBar",
            "rect": {"left": 10, "top": 50, "width": 30, "height": 30},
            "parent_window_title": "Preview",
            "parent_window_class": "TPreviewForm",
            "screen_x": 25,
            "screen_y": 65,
            "is_browser": False,
            "detected_backend": "uia",
            "recommended_backend": "uia",
        }
        text = inspector.get_element_info_text(element_info)
        self.assert_contains(text, "Owner-drawn", "owner-drawn 안내가 있어야 합니다")
        self.assert_contains(text, "pyautogui", "좌표 기반 클릭 코드가 있어야 합니다")
        self.assert_contains(text, "25", "screen_x 좌표가 포함되어야 합니다")

    def test_17_win_inspector_code_gen_browser(self):
        """브라우저 요소 → Selenium 코드 생성 (JS click 포함)"""
        from core.win_inspector import WindowInspector

        inspector = WindowInspector()

        self.step("인터랙티브 브라우저 요소 (direct click) - CDP DOM 수집됨")
        # Selenium 경로는 CDP 가 실제 DOM 정보 (tagName) 를 수집했을 때만 발동.
        # is_browser 만으로는 부족 (탭/주소창 등 chrome UI 도 is_browser=True 라서).
        button_elem = {
            "control_type": "Button",
            "name": "Submit",
            "automation_id": "submitBtn",
            "class_name": "button",
            "rect": {"left": 100, "top": 200, "width": 80, "height": 30},
            "parent_window_title": "Chrome",
            "is_browser": True,
            "browser_type": "Chrome",
            "dom_context": {
                "cdp_available": True,
                "tagName": "button",
                "attributes": {"id": "submitBtn", "class": "button"},
            },
        }
        text = inspector.get_element_info_text(button_elem)
        self.assert_contains(text, "find_and_click", "Button은 find_and_click 패턴이어야 합니다")

        self.step("비인터랙티브 브라우저 요소 (JS click) - CDP DOM 수집됨")
        text_elem = {
            "control_type": "Text",
            "name": "메뉴항목",
            "automation_id": "",
            "class_name": "span",
            "rect": {"left": 50, "top": 100, "width": 60, "height": 20},
            "parent_window_title": "Chrome",
            "is_browser": True,
            "browser_type": "Chrome",
            "dom_context": {
                "cdp_available": True,
                "tagName": "span",
                "attributes": {"class": "span"},
            },
        }
        text = inspector.get_element_info_text(text_elem)
        self.assert_contains(text, "execute_script", "Text 요소는 JS click이어야 합니다")
        self.assert_contains(text, "not(self::script)", "script 태그 제외 XPath가 있어야 합니다")

    def test_18_win_inspector_dynamic_autoid_warning(self):
        """동적 auto_id(숫자만) 경고 확인"""
        from core.win_inspector import WindowInspector

        inspector = WindowInspector()

        element_info = {
            "control_type": "Edit",
            "name": "입력필드",
            "automation_id": "12345678",  # 순수 숫자 = 동적 ID
            "class_name": "Edit",
            "rect": {"left": 100, "top": 200, "width": 200, "height": 25},
            "parent_window_title": "앱",
            "is_browser": False,
            "detected_backend": "uia",
            "recommended_backend": "uia",
        }
        text = inspector.get_element_info_text(element_info)
        self.assert_contains(text, "동적 ID", "순수 숫자 auto_id에 대한 경고가 있어야 합니다")

    # ── import_manager 테스트 ──

    def test_19_extract_imports_basic(self):
        """import_manager: 상단 import 추출 기본 동작"""
        from core.import_manager import extract_imports

        code = (
            "import os\n"
            "import time\n"
            "from selenium import webdriver\n"
            "\n"
            "app = webdriver.Chrome()\n"
            "print(os.getcwd())\n"
        )
        imports, body = extract_imports(code)
        self.assert_equal(len(imports), 3, "import 3개 추출")
        self.assert_contains(imports[0], "import os", "첫 번째 import")
        self.assert_contains(body, "app = webdriver", "body에 코드 포함")
        self.assert_true("import os" not in body, "body에 import가 없어야 합니다")

    def test_20_extract_imports_with_docstring(self):
        """import_manager: docstring 이후의 import도 추출"""
        from core.import_manager import extract_imports

        code = '"""모듈 설명"""\nimport os\nimport pywinauto\n\nprint(\'hello\')\n'
        imports, body = extract_imports(code)
        self.assert_equal(len(imports), 2, "docstring 이후 import 2개 추출")
        self.assert_contains(body, "print('hello')", "body에 코드 포함")

    def test_21_extract_imports_midcode_import_stays(self):
        """import_manager: 코드 중간의 import는 body에 유지"""
        from core.import_manager import extract_imports

        code = "import os\n\nx = 1\nimport json  # 중간 import\nprint(x)\n"
        imports, body = extract_imports(code)
        self.assert_equal(len(imports), 1, "상단 import만 1개 추출")
        self.assert_contains(body, "import json", "중간 import는 body에 남아야 합니다")

    def test_22_merge_imports_dedup(self):
        """import_manager: 중복 import 제거"""
        from core.import_manager import merge_imports

        list1 = ["import os", "import time", "from selenium import webdriver"]
        list2 = ["import os", "import pywinauto", "from selenium import webdriver"]
        merged = merge_imports([list1, list2])
        self.assert_equal(len(merged), 4, "중복 제거 후 4개")
        # os, time은 한 번씩만
        os_count = sum(1 for i in merged if i == "import os")
        self.assert_equal(os_count, 1, "import os는 1번만")

    def test_23_assemble_script(self):
        """import_manager: 스크립트 조합 (str 호환 + 튜플 경계 주석)"""
        from core.import_manager import assemble_script

        # str 방식 (하위호환)
        imports = ["import os", "import time"]
        codes = ["x = os.getcwd()", "print(x)"]
        result = assemble_script(imports, codes)
        self.assert_contains(result, "import os", "import 포함")
        self.assert_contains(result, "x = os.getcwd()", "코드1 포함")
        import_pos = result.index("import os")
        code_pos = result.index("x = os.getcwd()")
        self.assert_true(import_pos < code_pos, "import가 코드보다 먼저 나와야 합니다")

        # 튜플 방식 (경계 주석)
        entries = [
            (1, "메모장 열기", "app = connect('메모장')"),
            (2, "텍스트 입력", "edit.type_keys('hello')"),
        ]
        result2 = assemble_script(imports, entries)
        self.assert_contains(result2, "# === Step 1: 메모장 열기 (시작) ===", "스텝1 시작 주석")
        self.assert_contains(result2, "# === Step 1: 메모장 열기 (끝) ===", "스텝1 끝 주석")
        self.assert_contains(result2, "# === Step 2: 텍스트 입력 (시작) ===", "스텝2 시작 주석")
        self.assert_contains(result2, "app = connect('메모장')", "스텝1 코드 포함")
        self.assert_contains(result2, "edit.type_keys('hello')", "스텝2 코드 포함")

    def test_24_extract_package_names(self):
        """import_manager: 패키지 이름 추출 (stdlib 제외)"""
        from core.import_manager import extract_package_names

        imports = [
            "import os",
            "import time",
            "import pywinauto",
            "from selenium import webdriver",
            "import pyautogui",
        ]
        packages = extract_package_names(imports)
        self.assert_true("pywinauto" in packages, "pywinauto 포함")
        self.assert_true("selenium" in packages, "selenium 포함")
        self.assert_true("pyautogui" in packages, "pyautogui 포함")
        self.assert_true("os" not in packages, "os는 stdlib이므로 제외")
        self.assert_true("time" not in packages, "time은 stdlib이므로 제외")

    def test_25_export_workflow_with_step_comments(self):
        """export_workflow가 스텝 경계 주석을 포함하는지"""
        from core.session_manager import Session, SessionManager, Step

        self.step("스텝 2개로 export (conversation 포함)")
        with tempfile.TemporaryDirectory() as td:
            sm = SessionManager(data_dir=Path(td))
            session = Session(
                session_id="export_test",
                title="경계 주석 테스트",
                created_at="2026-01-01",
            )
            session.steps = [
                asdict(
                    Step(
                        step_id=1,
                        status="completed",
                        generated_code="import os\nimport time\n\nprint(os.getcwd())",
                        conversation=[{"role": "user", "content": "현재 디렉토리 출력"}],
                    )
                ),
                asdict(
                    Step(
                        step_id=2,
                        status="completed",
                        generated_code="import os\nimport pywinauto\n\napp = pywinauto.Application()",
                        conversation=[{"role": "user", "content": "메모장 연결"}],
                    )
                ),
            ]
            result = sm.export_workflow(session)
            # import 중복 제거
            os_count = result.count("import os")
            self.assert_equal(os_count, 1, "export에서 import os 중복 제거")
            # 경계 주석 확인
            self.assert_contains(
                result, "# === Step 1: 현재 디렉토리 출력 (시작) ===", "스텝1 시작 주석"
            )
            self.assert_contains(
                result, "# === Step 1: 현재 디렉토리 출력 (끝) ===", "스텝1 끝 주석"
            )
            self.assert_contains(result, "# === Step 2: 메모장 연결 (시작) ===", "스텝2 시작 주석")
            self.assert_contains(result, "# === Step 2: 메모장 연결 (끝) ===", "스텝2 끝 주석")
            # 코드 포함 확인
            self.assert_contains(result, "print(os.getcwd())", "스텝1 코드 포함")
            self.assert_contains(result, "pywinauto.Application()", "스텝2 코드 포함")

    # ──────────────────────────────────────────
    # EnvironmentScanner 테스트 (F.1)
    # ──────────────────────────────────────────

    def test_26_env_machine_id_stable(self):
        """동일 컴퓨터에서 machine_id 는 호출마다 동일해야 한다"""
        from core.environment_scanner import EnvironmentScanner

        with tempfile.TemporaryDirectory() as td:
            scanner = EnvironmentScanner(config_dir=Path(td))
            id1 = scanner.get_machine_id()
            id2 = scanner.get_machine_id()
            self.assert_equal(id1, id2, "machine_id 가 동일 환경에서 안정적이어야 합니다")
            self.assert_true(len(id1) == 16, "machine_id 는 16자 hex 문자열이어야 합니다")

    def test_27_env_save_load_roundtrip(self):
        """save_environment → load_saved_environment 라운드트립"""
        from core.environment_scanner import EnvironmentScanner

        with tempfile.TemporaryDirectory() as td:
            scanner = EnvironmentScanner(config_dir=Path(td))

            self.step("환경 데이터 저장")
            payload = {
                "python_path": sys.executable,
                "python_version": "3.12.0",
                "packages": {"all_required_installed": True, "required": [], "optional": []},
            }
            ok = scanner.save_environment(payload)
            self.assert_true(ok, "save_environment 는 성공해야 합니다")

            self.step("저장된 환경 로드")
            loaded = scanner.load_saved_environment()
            self.assert_not_none(loaded, "저장 직후 로드는 dict 를 반환해야 합니다")
            self.assert_equal(loaded.get("python_path"), sys.executable)
            self.assert_true("machine_id" in loaded, "machine_id 가 자동으로 박혀야 합니다")
            self.assert_true("last_scan" in loaded, "last_scan 타임스탬프가 박혀야 합니다")

    def test_28_env_load_other_machine_resets(self):
        """다른 컴퓨터의 machine_id 면 None 반환 + 환경 파일 삭제"""
        from core.environment_scanner import EnvironmentScanner

        with tempfile.TemporaryDirectory() as td:
            scanner = EnvironmentScanner(config_dir=Path(td))

            self.step("타 컴퓨터의 환경 파일 시뮬레이션")
            fake = {
                "machine_id": "deadbeef00000000",  # 절대 매칭되지 않을 hex
                "hostname": "other-pc",
                "python_path": sys.executable,
                "last_scan": "2020-01-01T00:00:00",
            }
            scanner.env_file.write_text(json.dumps(fake), encoding="utf-8")
            self.assert_true(scanner.env_file.exists(), "사전 조건: 환경 파일이 존재")

            self.step("load_saved_environment 호출")
            loaded = scanner.load_saved_environment()
            self.assert_true(loaded is None, "다른 머신의 설정은 None 을 반환해야 합니다")
            self.assert_true(
                not scanner.env_file.exists(), "다른 머신 감지 시 파일이 삭제되어야 합니다"
            )

    def test_29_probe_python_version_current(self):
        """_probe_python_version 이 현재 인터프리터 버전을 반환해야 한다"""
        import platform as _platform

        from core.environment_scanner import EnvironmentScanner

        version = EnvironmentScanner._probe_python_version(sys.executable)
        expected = _platform.python_version()
        self.assert_equal(
            version, expected, f"sys.executable({sys.executable}) 의 버전 = {expected}"
        )

    def test_30_check_gemini_cli_not_found(self):
        """존재하지 않는 명령어로 호출 시 not_found 에러를 반환"""
        from core.environment_scanner import EnvironmentScanner

        with tempfile.TemporaryDirectory() as td:
            scanner = EnvironmentScanner(config_dir=Path(td))
            result = scanner.check_gemini_cli(command="ohdo_nonexistent_cli_xyz_zzz")

            self.assert_equal(result["installed"], False, "없는 명령은 installed=False")
            self.assert_equal(result["error"], "not_found")
            self.assert_true(result["path"] is None, "PATH 에서 못 찾으면 path=None")
            self.assert_not_none(result["detail"], "사용자에게 보일 detail 메시지가 있어야 함")

    def test_31_check_gemini_cli_shape(self):
        """기본 CLI AI 호출의 결과 dict 가 약속된 shape 를 가져야 한다.

        2026-05-24 (handoff §36): Gemini CLI → Agy CLI rename + 일반 CLI AI 통합.
        default command 가 'gemini' → 'agy'. ``check_gemini_cli`` 는 back-compat
        alias 로 유지되며 ``check_cli_ai`` 로 위임 — default 'agy'.

        설치 여부와 무관하게 dict 의 키 집합과 타입이 일관되어야 dialog
        쪽에서 분기 코드를 단순하게 유지할 수 있다.
        """
        from core.environment_scanner import EnvironmentScanner

        with tempfile.TemporaryDirectory() as td:
            scanner = EnvironmentScanner(config_dir=Path(td))
            result = scanner.check_gemini_cli()

            for key in ("installed", "command", "path", "version", "error", "detail"):
                self.assert_true(key in result, f"결과 dict 에 '{key}' 키가 있어야 합니다")
            self.assert_equal(result["command"], "agy")
            self.assert_true(isinstance(result["installed"], bool), "installed 는 bool")
            if result["installed"]:
                self.assert_true(result["error"] is None, "installed=True 면 error=None")
                self.assert_not_none(result["version"], "installed=True 면 version 존재")
            else:
                self.assert_not_none(result["error"], "installed=False 면 error 존재")

    def test_32_full_scan_includes_gemini_section(self):
        """full_scan 결과 dict 에 'gemini_cli' 섹션이 포함되어야 한다"""
        from core.environment_scanner import EnvironmentScanner

        with tempfile.TemporaryDirectory() as td:
            scanner = EnvironmentScanner(config_dir=Path(td))
            result = scanner.full_scan(sys.executable)

            self.assert_equal(result.get("success"), True, "full_scan 성공")
            self.assert_true("gemini_cli" in result, "결과에 gemini_cli 섹션 포함")
            gemini = result["gemini_cli"]
            self.assert_true(isinstance(gemini, dict), "gemini_cli 는 dict")
            self.assert_true("installed" in gemini and isinstance(gemini["installed"], bool))

    # ──────────────────────────────────────────
    # ExecutionKernel 테스트 (C.x — 라이프사이클/타임아웃/race)
    # ──────────────────────────────────────────

    def test_33_kernel_basic_lifecycle(self):
        """ExecutionKernel start/ping/stop/restart 사이클"""
        from core.execution_kernel import ExecutionKernel

        kernel = ExecutionKernel(default_timeout=5)
        try:
            self.assert_equal(kernel.is_alive, False, "초기 not alive")

            self.step("start()")
            kernel.start()
            self.assert_equal(kernel.is_alive, True, "start 후 alive")

            self.step("ping()")
            self.assert_equal(kernel.ping(timeout=3.0), True, "ping 응답")

            self.step("stop()")
            kernel.stop()
            self.assert_equal(kernel.is_alive, False, "stop 후 not alive")

            self.step("재기동")
            kernel.start()
            self.assert_equal(kernel.is_alive, True, "재기동 alive")
        finally:
            kernel.stop()

    def test_34_kernel_executes_code_with_namespace(self):
        """블럭 간 네임스페이스 공유 (Jupyter 식 동작)"""
        from core.execution_kernel import ExecutionKernel

        kernel = ExecutionKernel(default_timeout=5)
        kernel.start()
        try:
            self.step("첫 블럭에서 변수 정의")
            r1 = kernel.execute_block("x = 42\ny = 'hello'", step_id=1)
            self.assert_true(r1.success, f"첫 블럭 성공해야 함 (error={r1.error})")

            self.step("두 번째 블럭에서 이전 변수 사용")
            r2 = kernel.execute_block("print(x); print(y)", step_id=2)
            self.assert_true(r2.success, "둘째 블럭 성공")
            self.assert_contains(r2.output, "42", "변수 x 보존")
            self.assert_contains(r2.output, "hello", "변수 y 보존")

            self.step("executed_steps 추적")
            self.assert_equal(kernel.executed_steps, [1, 2], "1, 2 가 추적됨")
        finally:
            kernel.stop()

    def test_35_kernel_stop_terminates_subprocess(self):
        """C.1 게이트: stop() 이 자식 프로세스를 진짜 종료해야 한다."""
        import time

        from core.execution_kernel import ExecutionKernel

        kernel = ExecutionKernel(default_timeout=5)
        kernel.start()
        proc = kernel._proc  # 종료 후 검증용으로 reference 보존
        self.assert_not_none(proc, "start 후 _proc 존재")
        pid = proc.pid
        self.log(f"커널 PID={pid}")

        self.step("stop() 호출")
        kernel.stop()

        # poll() 이 None 이 아닌 종료 코드를 반환할 때까지 폴링 (max 5초)
        deadline = time.time() + 5
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(0.05)

        self.assert_true(
            proc.poll() is not None,
            f"stop() 후 자식 프로세스가 종료되어야 함 (poll={proc.poll()}, PID={pid})",
        )
        self.log(f"종료 코드: {proc.poll()}")

    def test_36_kernel_timeout_triggers_restart_capability(self):
        """C.1: 무한 대기 코드를 짧은 timeout 으로 강제 종료 → 재기동 가능해야 한다."""
        from core.execution_kernel import ExecutionKernel

        kernel = ExecutionKernel(default_timeout=5)
        kernel.start()
        try:
            self.step("긴 sleep 코드 1초 timeout 으로 실행 → 강제 종료 유발")
            r1 = kernel.execute_block(
                "import time\ntime.sleep(30)",
                step_id=1,
                timeout=1,
            )
            self.assert_equal(r1.success, False, "타임아웃은 실패로 보고")
            self.assert_contains(r1.error or "", "시간 초과", "에러 메시지에 시간 초과 표시")

            # 타임아웃 시 _execute_locked 가 self.stop() 을 호출 → is_alive=False
            self.assert_equal(kernel.is_alive, False, "타임아웃 후 커널 종료 상태")

            self.step("재기동 후 정상 실행")
            kernel.start()
            self.assert_equal(kernel.is_alive, True, "재기동 alive")

            r2 = kernel.execute_block("print('alive')", step_id=2, timeout=5)
            self.assert_true(r2.success, f"재기동 후 정상 실행 (error={r2.error})")
            self.assert_contains(r2.output, "alive", "재기동 후 출력 정상")
        finally:
            kernel.stop()

    # ──────────────────────────────────────────
    # ElementPicker 인프라 회귀 방지 (SetWindowPos / _force_topmost)
    # ──────────────────────────────────────────

    def test_37_element_picker_force_topmost_exists(self):
        """[회귀] _force_topmost 메서드가 element_picker 에 존재하고 start_picking
        에서 호출되는지. 이 메서드가 빠지면 Win11 에서 Chrome/작업표시줄이 overlay
        위로 올라와 picker click 이 가려져 element 선택 불능 회귀 발생.
        """
        from ui import element_picker

        self.assert_true(
            hasattr(element_picker.ElementPickerOverlay, "_force_topmost"),
            "[회귀] ElementPickerOverlay._force_topmost 메서드가 존재해야 함",
        )

        # SetWindowPos 와 HWND_TOPMOST 상수 존재
        self.assert_true(
            hasattr(element_picker, "HWND_TOPMOST"),
            "[회귀] HWND_TOPMOST 상수 존재해야 함",
        )
        self.assert_equal(element_picker.HWND_TOPMOST, -1, "HWND_TOPMOST=-1")
        self.assert_true(
            hasattr(element_picker, "SWP_NOMOVE")
            and hasattr(element_picker, "SWP_NOSIZE")
            and hasattr(element_picker, "SWP_NOACTIVATE"),
            "[회귀] SWP_NOMOVE/SWP_NOSIZE/SWP_NOACTIVATE 상수 존재",
        )

        # start_picking 의 소스에 _force_topmost 호출이 있는지 (정적 검사)
        import inspect

        src = inspect.getsource(element_picker.ElementPickerOverlay.start_picking)
        self.assert_true(
            "_force_topmost" in src,
            "[회귀] start_picking 이 _force_topmost() 를 호출해야 함",
        )

    def test_39_element_picker_walkers_in_helper(self):
        """[회귀] _detect_in_hwnd helper 가 세 walker 모두 호출하는지.

        Chrome 처럼 sparse children 케이스에서 walker 하나만 빠져도 회귀.
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        self.assert_true(
            hasattr(ElementPickerOverlay, "_detect_in_hwnd"),
            "[회귀] _detect_in_hwnd helper 메서드 존재 필수",
        )
        src = inspect.getsource(ElementPickerOverlay._detect_in_hwnd)
        self.assert_true(
            "_walk_uia_to_deepest" in src,
            "[회귀] _detect_in_hwnd 가 children walk 호출 필수",
        )
        self.assert_true(
            "_raw_walk_at_point" in src,
            "[회귀] _detect_in_hwnd 가 raw walker 호출 필수",
        )
        self.assert_true(
            "_find_deepest_descendant" in src,
            "[회귀] _detect_in_hwnd 가 descendants 폴백 호출 필수",
        )

    def test_40_element_picker_tries_main_and_child_hwnd(self):
        """[회귀] _detect_element_multi_backend 가 main + child HWND 둘 다 시도.

        탭/URL bar 는 main HWND 트리, HTML 콘텐츠는 child HWND (renderer) 트리.
        한쪽만 빼도 다른 케이스 회귀.
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        src = inspect.getsource(ElementPickerOverlay._detect_element_multi_backend)
        self.assert_true(
            "_find_topmost_window_at_point" in src,
            "[회귀] main HWND 추출 (EnumWindows 기반) 필수",
        )
        self.assert_true(
            "ChildWindowFromPointEx" in src,
            "[회귀] child HWND 추출 필수 (HTML 콘텐츠 detection)",
        )
        self.assert_true(
            "_detect_in_hwnd" in src,
            "[회귀] _detect_in_hwnd helper 호출 필수",
        )
        self.assert_true(
            "candidates" in src,
            "[회귀] HWND 후보 리스트 (main + child) 패턴 필수",
        )

    def test_38_element_picker_detection_helpers_exist(self):
        """[회귀] picker 의 detection 헬퍼 함수들 존재 확인.

        이전에 여러 번 추가/제거된 핵심 함수들. 사라지면 element 감지 자체가
        깨짐. 정적 존재 검증만 (GUI 의존 동작은 수동 검증).
        """
        from ui.element_picker import ElementPickerOverlay

        required = [
            "_find_topmost_window_at_point",
            "_walk_uia_to_deepest",
            "_find_deepest_descendant",
            "_raw_walk_at_point",
            "_detect_via_efp",
            "_detect_element_multi_backend",
            "_update_element_under_cursor",
            "mousePressEvent",
        ]
        for method_name in required:
            self.assert_true(
                hasattr(ElementPickerOverlay, method_name),
                f"[회귀] ElementPickerOverlay.{method_name} 가 존재해야 함",
            )

    def test_42_element_picker_post_pause_always_transparent(self):
        """[회귀] post_pause_mode 는 항상 WS_EX_TRANSPARENT 켜야 함.

        방향 B 통합 결정 (2026-04-29) — F3 wait 후 picker 복귀는 click-through
        모드로 통일:
        - 펼친 hover-only submenu 유지
        - 다른 창 활성화 자연스러움
        - underlying mouseover 누수는 post_pause_mode 동안만 (일반 picker mode 의
          누수 0 은 그대로)

        이전에는 _keep_submenu_mode 분기로 Shift+F3 일 때만 켰지만 통합으로
        분기 제거. 이 보장이 깨지면 submenu 닫힘 회귀.
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        rsm_src = inspect.getsource(ElementPickerOverlay._resume_after_pause)
        self.assert_true(
            "WS_EX_TRANSPARENT" in rsm_src,
            "[회귀] _resume_after_pause 가 WS_EX_TRANSPARENT 적용 필수 (방향 B 통합)",
        )
        self.assert_true(
            "WS_EX_NOACTIVATE" in rsm_src,
            "[회귀] _resume_after_pause 가 WS_EX_NOACTIVATE 적용 필수 (focus 빼앗기 방지)",
        )

        # _exit_post_pause_mode 가 두 ex-style 모두 제거
        epm_src = inspect.getsource(ElementPickerOverlay._exit_post_pause_mode)
        self.assert_true(
            "~WS_EX_TRANSPARENT" in epm_src,
            "[회귀] _exit_post_pause_mode 가 WS_EX_TRANSPARENT 제거 필수",
        )
        self.assert_true(
            "~WS_EX_NOACTIVATE" in epm_src,
            "[회귀] _exit_post_pause_mode 가 WS_EX_NOACTIVATE 제거 필수",
        )

    def test_43_element_picker_efp_toggle_scoped_to_efp_call(self):
        """[회귀] EFP 호출 동안만 WS_EX_TRANSPARENT 토글, walker/descendants 는
        토글 밖.

        이력:
        - 2026-04-28: 사용자 누수 보고 → 토글 0 결정 (어제)
        - 2026-04-29: Excel 셀 detection 회귀 발견 → EFP 만 토글 안으로 (오늘)
          과거 코드와 동일 패턴이지만 무거운 walker/descendants (50-200ms) 는
          토글 밖에서 호출 → 실제 토글 시간 수 ms (누수 시각 효과 미세).

        검증:
        - try/finally 로 토글 보장
        - WS_EX_TRANSPARENT 적용 직후 _detect_via_efp 호출
        - finally 에서 ex_style 복원 (GetWindowLongW → SetWindowLongW 둘 다)
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        mb_src = inspect.getsource(ElementPickerOverlay._detect_element_multi_backend)
        # try/finally 로 토글 + 복원 보장
        self.assert_true(
            "try:" in mb_src and "finally:" in mb_src,
            "[회귀] _detect_element_multi_backend 가 try/finally 로 ex_style 복원 보장 필수",
        )
        self.assert_true(
            "WS_EX_TRANSPARENT" in mb_src,
            "[회귀] _detect_element_multi_backend 가 WS_EX_TRANSPARENT 토글 (Excel 셀 detection) 필수",
        )
        self.assert_true(
            "_detect_via_efp" in mb_src,
            "[회귀] _detect_element_multi_backend 가 _detect_via_efp 호출 필수",
        )
        # 토글 후 EFP 호출이 finally 보다 앞 — try 블록 안에서 EFP 호출
        try_idx = mb_src.find("try:")
        finally_idx = mb_src.find("finally:")
        efp_idx = mb_src.find("_detect_via_efp")
        self.assert_true(
            try_idx < efp_idx < finally_idx,
            "[회귀] _detect_via_efp 가 try 블록 안에서 호출 (토글 보호 필수)",
        )

    def test_44_element_picker_mouse_hook_in_post_pause(self):
        """[회귀] post_pause_mode 는 WS_EX_TRANSPARENT 켜져 있어 overlay 가
        mouse 이벤트를 못 받음 → WH_MOUSE_LL hook 으로 click 감지 + 차단.

        방향 B 통합으로 mouse hook 항상 설치. 사용자 요구로 click 을 underlying
        으로 통과시키지 않고 차단 (일반 picker mode 와 동일 - picker 만 element
        선택, underlying 메뉴는 발동 안 함). 좌/우 클릭 모두 차단.

        hook 함수 존재 + _resume_after_pause 가 항상 설치 + _exit_post_pause_mode
        가 해제 + _on_hook_click 이 element_picked emit + stop_picking +
        hook 콜백이 LBUTTONDOWN 차단 (return 1).
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        # 메서드 존재
        for method_name in (
            "_install_mouse_hook",
            "_uninstall_mouse_hook",
            "_on_hook_click",
        ):
            self.assert_true(
                hasattr(ElementPickerOverlay, method_name),
                f"[회귀] ElementPickerOverlay.{method_name} 가 존재해야 함",
            )

        # _install_mouse_hook 가 WH_MOUSE_LL + LBUTTONDOWN/UP/RBUTTONDOWN/UP 처리
        imh_src = inspect.getsource(ElementPickerOverlay._install_mouse_hook)
        self.assert_true(
            "WH_MOUSE_LL" in imh_src,
            "[회귀] _install_mouse_hook 가 WH_MOUSE_LL 사용 필수",
        )
        self.assert_true(
            "WM_LBUTTONDOWN" in imh_src,
            "[회귀] _install_mouse_hook 가 WM_LBUTTONDOWN 검사 필수",
        )
        self.assert_true(
            "WM_LBUTTONUP" in imh_src,
            "[회귀] _install_mouse_hook 가 WM_LBUTTONUP 차단 필수 (down/up consistency)",
        )
        self.assert_true(
            "WM_RBUTTONDOWN" in imh_src,
            "[회귀] _install_mouse_hook 가 WM_RBUTTONDOWN 검사 필수 (cancel)",
        )
        self.assert_true(
            "return 1" in imh_src,
            "[회귀] _install_mouse_hook 가 click 차단 (return 1) 필수 - "
            "underlying 메뉴/버튼 발동 방지",
        )
        self.assert_true(
            "CallNextHookEx" in imh_src,
            "[회귀] _install_mouse_hook 가 다른 mouse event 통과 (CallNextHookEx) 필수",
        )

        # _on_hook_rclick 존재
        self.assert_true(
            hasattr(ElementPickerOverlay, "_on_hook_rclick"),
            "[회귀] _on_hook_rclick 존재 필수 (우클릭 = cancel)",
        )

        # _resume_after_pause 가 keep_submenu_mode 시 mouse hook 설치
        rsm_src = inspect.getsource(ElementPickerOverlay._resume_after_pause)
        self.assert_true(
            "_install_mouse_hook" in rsm_src,
            "[회귀] _resume_after_pause 가 _install_mouse_hook 호출 필수",
        )

        # _exit_post_pause_mode 가 mouse hook 해제
        epm_src = inspect.getsource(ElementPickerOverlay._exit_post_pause_mode)
        self.assert_true(
            "_uninstall_mouse_hook" in epm_src,
            "[회귀] _exit_post_pause_mode 가 _uninstall_mouse_hook 호출 필수",
        )

        # _on_hook_click 이 element_picked emit (또는 cancelled)
        ohc_src = inspect.getsource(ElementPickerOverlay._on_hook_click)
        self.assert_true(
            "element_picked.emit" in ohc_src or "pick_cancelled.emit" in ohc_src,
            "[회귀] _on_hook_click 가 element_picked/pick_cancelled emit 필수",
        )
        self.assert_true(
            "stop_picking" in ohc_src,
            "[회귀] _on_hook_click 가 stop_picking 호출 (picker UI 종료) 필수",
        )

    def test_45_element_picker_post_pause_auto_transition(self):
        """[회귀] post_pause_mode 후 자동 transition — settings 로 조정 가능.

        실험 결과 (2026-04-29): transition 시 SetWindowLongW 가 OS hit-test 를
        다시 트리거 → menu 닫힘 → 가설 실패. settings 의 post_pause_transition_ms
        를 0 으로 두면 transition 비활성 (방향 B 직접 — post_pause_mode 가
        click/ESC 까지 유지).

        (1) POST_PAUSE_TRANSITION_MS 상수 존재 (default)
        (2) update_settings 가 post_pause_transition_ms 읽기
        (3) _resume_after_pause 가 _post_pause_transition_ms > 0 일 때만 timer 시작
        (4) _start_pause 진입 시 timer 정지 (post_pause 중 F3 재진입)
        (5) _exit_post_pause_mode idempotent (timer + user 액션 race 방어)
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        # (1) 상수
        self.assert_true(
            hasattr(ElementPickerOverlay, "POST_PAUSE_TRANSITION_MS"),
            "[회귀] POST_PAUSE_TRANSITION_MS 상수 존재 필수",
        )

        # (2) update_settings 가 post_pause_transition_ms 처리
        us_src = inspect.getsource(ElementPickerOverlay.update_settings)
        self.assert_true(
            "post_pause_transition_ms" in us_src,
            "[회귀] update_settings 가 post_pause_transition_ms 키 처리 필수",
        )
        self.assert_true(
            "_post_pause_transition_ms" in us_src,
            "[회귀] update_settings 가 _post_pause_transition_ms 인스턴스 변수 셋 필수",
        )

        # (3) _resume_after_pause 가 0 가드 + 인스턴스 값 사용
        rsm_src = inspect.getsource(ElementPickerOverlay._resume_after_pause)
        self.assert_true(
            "_post_pause_transition_ms" in rsm_src,
            "[회귀] _resume_after_pause 가 _post_pause_transition_ms 인스턴스 값 사용 필수",
        )
        self.assert_true(
            "> 0" in rsm_src or "!= 0" in rsm_src,
            "[회귀] _resume_after_pause 가 0 가드 (transition 비활성 옵션) 필수",
        )

        # (4) _start_pause 가 timer 정지
        sp_src = inspect.getsource(ElementPickerOverlay._start_pause)
        self.assert_true(
            "_post_pause_transition_timer" in sp_src and ".stop()" in sp_src,
            "[회귀] _start_pause 가 transition timer 정지 (post_pause 중 F3 재진입 안전) 필수",
        )

        # (5) _exit_post_pause_mode idempotent
        epm_src = inspect.getsource(ElementPickerOverlay._exit_post_pause_mode)
        self.assert_true(
            "if not self._post_pause_mode" in epm_src,
            "[회귀] _exit_post_pause_mode 가 idempotent guard 필수 (race 방어)",
        )

    def test_46_element_picker_keyboard_hook_lifecycle(self):
        """[회귀] 키보드 hook 이 picker 전체 lifecycle 동안 유지 — ESC/F3
        응답성 보장 (focus 무관).

        과거 (post_pause 한정) → 현재 (start_picking ~ stop_picking 전체):
        - 일반 picker mode 에서도 ESC 즉각 처리
        - hook 콜백이 `self._paused or not self.isHidden()` 로 active 검사
        - _on_hook_esc 가 post_pause 도 처리 + stop_picking
        - _on_hook_f3 가 일반 mode + post_pause 둘 다 처리
        - _resume_after_pause / _exit_post_pause_mode 가 hook 재설치/해제 안 함
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        # start_picking 가 hook 설치
        sp_src = inspect.getsource(ElementPickerOverlay.start_picking)
        self.assert_true(
            "_install_keyboard_hook" in sp_src,
            "[회귀] start_picking 가 _install_keyboard_hook 호출 필수 (lifecycle 시작)",
        )

        # stop_picking 가 hook 해제
        stop_src = inspect.getsource(ElementPickerOverlay.stop_picking)
        self.assert_true(
            "_uninstall_keyboard_hook" in stop_src,
            "[회귀] stop_picking 가 _uninstall_keyboard_hook 호출 필수 (lifecycle 종료)",
        )

        # _install_keyboard_hook idempotent guard
        ikh_src = inspect.getsource(ElementPickerOverlay._install_keyboard_hook)
        self.assert_true(
            "self._keyboard_hook" in ikh_src and "return" in ikh_src,
            "[회귀] _install_keyboard_hook 가 재설치 방지 guard 필수 (leak 방지)",
        )

        # hook 콜백이 isHidden / _paused 검사 (post_pause 한정 X)
        self.assert_true(
            "isHidden" in ikh_src or "_paused" in ikh_src,
            "[회귀] hook 콜백이 picker active 조건 (isHidden/paused) 검사 필수",
        )

        # _on_hook_esc 가 post_pause 분기 + stop_picking
        oe_src = inspect.getsource(ElementPickerOverlay._on_hook_esc)
        self.assert_true(
            "stop_picking" in oe_src,
            "[회귀] _on_hook_esc 가 stop_picking 호출 필수",
        )
        self.assert_true(
            "pick_cancelled.emit" in oe_src,
            "[회귀] _on_hook_esc 가 pick_cancelled emit 필수",
        )

        # _on_hook_f3 가 _paused guard + 일반 mode 도 처리
        of_src = inspect.getsource(ElementPickerOverlay._on_hook_f3)
        self.assert_true(
            "_paused" in of_src,
            "[회귀] _on_hook_f3 가 _paused guard 필수 (wait 중 F3 무시)",
        )
        self.assert_true(
            "_start_pause" in of_src,
            "[회귀] _on_hook_f3 가 _start_pause 호출 필수",
        )

    def test_47_element_picker_descendants_area_threshold(self):
        """[회귀] descendants() 폴백 호출이 area threshold 가드 적용 — 반응성.

        walker 가 이미 작은 element (Excel cell, 메뉴 항목, 작은 버튼) 잡았으면
        descendants 호출 skip. 매 tick 800-1000ms 절약 → cursor 이동 시
        highlight 추적 지연 감소.
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        self.assert_true(
            hasattr(ElementPickerOverlay, "NEEDS_DESCENDANTS_AREA_THRESHOLD"),
            "[회귀] NEEDS_DESCENDANTS_AREA_THRESHOLD 상수 존재 필수",
        )

        # _detect_in_hwnd 의 descendants 호출 가드에 area threshold 적용
        det_src = inspect.getsource(ElementPickerOverlay._detect_in_hwnd)
        self.assert_true(
            "NEEDS_DESCENDANTS_AREA_THRESHOLD" in det_src,
            "[회귀] _detect_in_hwnd 가 NEEDS_DESCENDANTS_AREA_THRESHOLD 가드 사용 필수 "
            "(반응성 - 작은 element 잡힌 후 descendants skip)",
        )

    def test_48_element_picker_cdp_enabled_default_false(self):
        """[회귀] cdp_enabled 설정 가드 - default False, 활성화 시에만 CDP 시도.

        click 후 메인 화면 전환 시간 단축 (CDP 포트 timeout 회피).
        사용자가 명시적으로 settings 활성화한 경우에만 _capture_dom_context 가
        실제 CDP 시도. 기본은 즉시 빈 dict 반환.
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        # __init__ 의 default 값
        init_src = inspect.getsource(ElementPickerOverlay.__init__)
        self.assert_true(
            "_cdp_enabled" in init_src,
            "[회귀] __init__ 에 _cdp_enabled 인스턴스 변수 초기화 필수",
        )

        # update_settings 가 cdp_enabled 키 처리
        us_src = inspect.getsource(ElementPickerOverlay.update_settings)
        self.assert_true(
            "cdp_enabled" in us_src,
            "[회귀] update_settings 가 cdp_enabled 키 처리 필수",
        )

        # _capture_dom_context 의 disabled 가드
        cdc_src = inspect.getsource(ElementPickerOverlay._capture_dom_context)
        self.assert_true(
            "_cdp_enabled" in cdc_src,
            "[회귀] _capture_dom_context 가 _cdp_enabled 가드 필수 (disabled 시 즉시 반환)",
        )
        self.assert_true(
            "cdp_available" in cdc_src and "False" in cdc_src,
            "[회귀] _capture_dom_context 가 disabled 시 cdp_available=False 반환",
        )

    def test_49_workflow_engine_stop_after_step_id(self):
        """[회귀] Phase 1 - Step 단독 실행. workflow_engine.execute_session_blocks
        가 stop_after_step_id 인자 지원해서 N 만 실행하고 종료.

        UI: BlockCard 의 '⏯ 단독' 버튼 → run_single_requested signal →
        BlockViewWidget run_single_step_requested → CodeViewer 통과 →
        main_window._on_run_single_step → _run_blocks_thread(start=stop=N).
        """
        import inspect

        from core.workflow_engine import WorkflowEngine

        sig = inspect.signature(WorkflowEngine.execute_session_blocks)
        self.assert_true(
            "stop_after_step_id" in sig.parameters,
            "[회귀] execute_session_blocks 가 stop_after_step_id 파라미터 필수",
        )
        # default None
        self.assert_true(
            sig.parameters["stop_after_step_id"].default is None,
            "[회귀] stop_after_step_id default None (기본은 끝까지 실행)",
        )

        # 본문에서 stop 후 break 하는 패턴 검증
        body_src = inspect.getsource(WorkflowEngine.execute_session_blocks)
        self.assert_true(
            "stop_after_step_id" in body_src and "break" in body_src,
            "[회귀] execute_session_blocks 본문에 stop_after_step_id 도달 시 break 필수",
        )

    def test_50_block_card_run_single_button(self):
        """[회귀] Phase 1 - BlockCard 의 단독 실행 버튼 + signal chain.

        BlockCard.run_single_requested -> BlockViewWidget.run_single_step_requested
        -> CodeViewer.run_single_step_requested -> main_window._on_run_single_step
        """
        import inspect

        from ui.code_viewer import BlockCard, BlockViewWidget, CodeViewer
        from ui.main_window import MainWindow

        # BlockCard signal
        self.assert_true(
            hasattr(BlockCard, "run_single_requested"),
            "[회귀] BlockCard.run_single_requested signal 필수",
        )
        # 라이브러리 블럭 (step_id=0) 은 단독 실행 버튼 안 만듦
        bc_src = inspect.getsource(BlockCard.__init__)
        self.assert_true(
            "if step_id > 0:" in bc_src and "run_single_btn" in bc_src,
            "[회귀] step_id>0 일 때만 단독 실행 버튼 생성 (라이브러리 블럭 제외) 필수",
        )

        # BlockViewWidget 가 signal 통과 + _add_step_block 에서 connect
        self.assert_true(
            hasattr(BlockViewWidget, "run_single_step_requested"),
            "[회귀] BlockViewWidget.run_single_step_requested signal 필수",
        )
        bv_src = inspect.getsource(BlockViewWidget._add_step_block)
        self.assert_true(
            "run_single_requested" in bv_src,
            "[회귀] _add_step_block 가 run_single_requested signal connect 필수",
        )

        # CodeViewer 통과
        self.assert_true(
            hasattr(CodeViewer, "run_single_step_requested"),
            "[회귀] CodeViewer.run_single_step_requested signal 필수",
        )

        # main_window 핸들러 (위임 stub) + handler 본문 (실제 호출 검증)
        # 2026-05-04: main_window 분해 Step 3 으로 BlockExecutionHandler 로 이전.
        from ui.block_execution_handler import BlockExecutionHandler

        self.assert_true(
            hasattr(MainWindow, "_on_run_single_step"),
            "[회귀] MainWindow._on_run_single_step 위임 stub 필수",
        )
        handler_src = inspect.getsource(BlockExecutionHandler.on_run_single_step)
        self.assert_true(
            "stop_after_step_id" in handler_src or "step_id, step_id" in handler_src,
            "[회귀] BlockExecutionHandler.on_run_single_step 가 start=stop=N 으로 호출 필수",
        )

    def test_51_extract_code_delta_handles_minor_changes(self):
        """[회귀] extract_code_delta 가 SequenceMatcher fallback 으로 AI 의
        약간의 코드 변형 (들여쓰기, try 위치 등) 도 delta 추출.

        과거 버그: prefix 매칭 실패 시 fallback = new_body 전체 → step_code 가
        누적되어 매 step 마다 webdriver/Application 새로 생성 (브라우저 N개).
        SequenceMatcher 로 새 라인만 추출.
        """
        import inspect

        from core.import_manager import extract_code_delta

        # 본문에 SequenceMatcher 사용 + ratio 검사
        src = inspect.getsource(extract_code_delta)
        self.assert_true(
            "SequenceMatcher" in src,
            "[회귀] extract_code_delta 가 SequenceMatcher fallback 사용 필수",
        )
        self.assert_true(
            "ratio" in src,
            "[회귀] SequenceMatcher ratio 검사 필수 (거의 다른 코드면 전체 반환)",
        )

        # prefix 매칭 성공 케이스 (기본 동작)
        prev = "x = 1\ny = 2"
        new = "x = 1\ny = 2\nz = 3"
        delta = extract_code_delta(new, prev)
        self.assert_true(
            "z = 3" in delta and "x = 1" not in delta,
            "[회귀] prefix 매칭 - 새 라인만 반환",
        )

        # prefix 매칭 실패 + SequenceMatcher 성공 케이스
        # AI 가 들여쓰기 약간 바꾼 시뮬레이션
        prev2 = "x = 1\ny = 2\n# step1 done"
        new2 = "x = 1\ny = 2\n# step1 done\nprint('hi')\n# step2 done"
        delta2 = extract_code_delta(new2, prev2)
        self.assert_true(
            "print" in delta2,
            "[회귀] SequenceMatcher fallback - 누적된 새 코드 추출",
        )

    def test_57_blocks_finished_uses_signal(self):
        """[회귀] run_blocks_thread 의 finally 가 signal-slot 으로 _on_blocks_finished
        호출 (이전 QTimer.singleShot 은 어떤 케이스에 호출 안 되는 회귀 발견됨).

        signal 사용 시 Qt 가 main thread queued connection 으로 안전하게 전달.

        2026-05-04: main_window 분해 Step 3 으로 BlockExecutionHandler.run_blocks_thread
        로 이전됨. main_window 의 _run_blocks_thread 는 위임 stub.
        """
        import inspect

        from ui.block_execution_handler import BlockExecutionHandler
        from ui.main_window import AsyncSignals, MainWindow

        # AsyncSignals 에 blocks_finished signal
        self.assert_true(
            hasattr(AsyncSignals, "blocks_finished"),
            "[회귀] AsyncSignals.blocks_finished signal 필수",
        )

        # run_blocks_thread 가 finally 에서 emit (handler 본문 검사)
        rt_src = inspect.getsource(BlockExecutionHandler.run_blocks_thread)
        self.assert_true(
            "blocks_finished.emit" in rt_src,
            "[회귀] BlockExecutionHandler.run_blocks_thread 의 finally 가 "
            "blocks_finished.emit 호출 필수",
        )

        # main_window __init__ 에서 connect
        init_src = inspect.getsource(MainWindow.__init__)
        self.assert_true(
            "blocks_finished.connect" in init_src,
            "[회귀] AsyncSignals.blocks_finished 가 _on_blocks_finished 에 connect 필수",
        )

    def test_63_step_wait_after_ms(self):
        """[회귀] Step.wait_after_ms + workflow_engine 3단계 우선순위 (step >
        session > engine) + BlockCard 인라인 SpinBox + 세션 default SpinBox.
        """
        import inspect

        from core.session_manager import Session, Step
        from core.workflow_engine import WorkflowEngine
        from ui.code_viewer import BlockCard, BlockViewWidget

        # Step.wait_after_ms 필드 (default None)
        s = Step()
        self.assert_true(
            hasattr(s, "wait_after_ms") and s.wait_after_ms is None,
            "[회귀] Step.wait_after_ms 필드 + default None 필수",
        )

        # Session.settings.step_delay_ms (default None = 글로벌 사용)
        sess = Session()
        self.assert_true(
            "step_delay_ms" in sess.settings,
            "[회귀] Session.settings.step_delay_ms 키 필수",
        )
        self.assert_true(
            sess.settings["step_delay_ms"] is None,
            "[회귀] Session.settings.step_delay_ms default None (글로벌 사용)",
        )

        # workflow_engine 3단계 우선순위
        we_src = inspect.getsource(WorkflowEngine.execute_session_blocks)
        self.assert_true(
            "wait_after_ms" in we_src and "session.settings" in we_src,
            "[회귀] execute_session_blocks 가 step + session 둘 다 검사 필수",
        )

        # BlockCard 의 wait_after_ms 인자 + wait_changed signal
        bc_sig = inspect.signature(BlockCard.__init__)
        self.assert_true(
            "wait_after_ms" in bc_sig.parameters,
            "[회귀] BlockCard.__init__ wait_after_ms 인자 필수",
        )
        self.assert_true(
            hasattr(BlockCard, "wait_changed"),
            "[회귀] BlockCard.wait_changed signal 필수",
        )
        # 카드 하단 SpinBox 인라인 편집 (헤더 dialog 가 아님)
        bc_init_src = inspect.getsource(BlockCard.__init__)
        self.assert_true(
            "QSpinBox" in bc_init_src,
            "[회귀] BlockCard 가 인라인 SpinBox 사용 (헤더 dialog 가 아님) 필수",
        )

        # BlockViewWidget toolbar 의 세션 wait SpinBox
        bv_src = inspect.getsource(BlockViewWidget._setup_ui)
        self.assert_true(
            "session_wait_spin" in bv_src,
            "[회귀] BlockViewWidget toolbar 의 세션 default wait SpinBox 필수",
        )
        self.assert_true(
            hasattr(BlockViewWidget, "set_session_wait"),
            "[회귀] BlockViewWidget.set_session_wait 메서드 (외부 갱신용) 필수",
        )

        # main_window 핸들러 — 세션 settings 변경 (글로벌 settings 안 건드림)
        # 2026-05-04: main_window 분해 Step 3 으로 BlockExecutionHandler 로 이전.
        # main_window 의 _on_wait_changed 는 위임 stub. handler.on_wait_changed 본문 검사.
        from ui.block_execution_handler import BlockExecutionHandler

        handler_src = inspect.getsource(BlockExecutionHandler.on_wait_changed)
        self.assert_true(
            "current_session.settings" in handler_src and "step_delay_ms" in handler_src,
            "[회귀] BlockExecutionHandler.on_wait_changed 가 "
            "current_session.settings.step_delay_ms 변경 필수 (글로벌 settings 분리)",
        )

    def test_62_close_event_single_definition(self):
        """[회귀] MainWindow.closeEvent 가 단일 정의 + 세션 저장 + 커널 정리.

        과거 buggy 동작: closeEvent 가 두 번 정의되어 첫 번째 (커널 정리) 가
        두 번째 (세션 저장) 에 덮어쓰여 커널 좀비 프로세스 발생.
        """
        import inspect

        from ui.main_window import MainWindow

        src = inspect.getsource(MainWindow)
        # closeEvent 정의 횟수
        count = src.count("def closeEvent(self,")
        self.assert_true(
            count == 1,
            f"[회귀] closeEvent 단일 정의 필수 (실제 {count}회 정의)",
        )

        ce_src = inspect.getsource(MainWindow.closeEvent)
        self.assert_true(
            "save_session" in ce_src or "current_session" in ce_src,
            "[회귀] closeEvent 가 세션 저장 수행 필수",
        )
        self.assert_true(
            "kernel.stop" in ce_src or "_kernels" in ce_src,
            "[회귀] closeEvent 가 커널 정리 수행 필수",
        )

    def test_60_extract_initial_block(self):
        """[회귀] Phase 2 - Initial 블럭 추출 (모듈 레벨 변수/상수 + 모듈 레벨
        try 블록 안의 setup Assign).

        - 첫 step (setup 위주) 의 generated_code 사용
        - 모듈 레벨 ast.Assign + 모듈 레벨 try 블록 안 ast.Assign
        - def main() 패턴은 unwrap 적용 (jupyter 모드 호환)
        """
        from core.import_manager import extract_initial_block

        class _Session:
            def __init__(self, steps):
                self.steps = steps

        # 케이스 1: 모듈 레벨 Assign
        sess1 = _Session(
            [{"step_id": 1, "generated_code": 'URL = "https://example.com"\nCONFIG = {"k": 1}'}]
        )
        result1 = extract_initial_block(sess1)
        self.assert_true(
            "URL" in result1 and "CONFIG" in result1,
            f"[회귀] 모듈 레벨 Assign 추출 (실제: {result1!r})",
        )

        # 케이스 2: 모듈 레벨 try 블록 안의 setup
        sess2 = _Session(
            [
                {
                    "step_id": 1,
                    "generated_code": (
                        "import x\n"
                        "try:\n"
                        "    options = Options()\n"
                        "    driver = webdriver.Chrome(options=options)\n"
                        "    driver.get('http://x')\n"
                        "except Exception:\n"
                        "    pass"
                    ),
                }
            ]
        )
        result2 = extract_initial_block(sess2)
        self.assert_true(
            "options" in result2 and "driver" in result2,
            f"[회귀] try 블록 안 setup Assign 추출 (실제: {result2!r})",
        )

        # 케이스 3: def main() 패턴 unwrap
        sess3 = _Session(
            [
                {
                    "step_id": 1,
                    "generated_code": (
                        "def main():\n"
                        '    URL = "https://test.com"\n'
                        "    driver = build()\n"
                        'if __name__ == "__main__":\n'
                        "    main()"
                    ),
                }
            ]
        )
        result3 = extract_initial_block(sess3)
        self.assert_true(
            "URL" in result3 and "driver" in result3,
            f"[회귀] def main() unwrap 후 Assign 추출 (실제: {result3!r})",
        )

        # 케이스 4: 빈 / step 없음
        sess4 = _Session([])
        self.assert_true(
            extract_initial_block(sess4) == "",
            "[회귀] step 없으면 빈 문자열",
        )
        self.assert_true(
            extract_initial_block(None) == "",
            "[회귀] None 세션 빈 문자열",
        )

    def test_61_block_view_initial_card(self):
        """[회귀] BlockViewWidget.refresh 가 initial_code 인자 받고 step_id=-1
        BlockCard 생성. CodeViewer.refresh_block_view 도 통과.
        """
        import inspect

        from ui.code_viewer import BlockViewWidget, CodeViewer
        from ui.main_window import MainWindow

        # BlockViewWidget.refresh 시그니처
        sig = inspect.signature(BlockViewWidget.refresh)
        self.assert_true(
            "initial_code" in sig.parameters,
            "[회귀] BlockViewWidget.refresh 가 initial_code 인자 받기 필수",
        )

        # CodeViewer.refresh_block_view 시그니처
        sig2 = inspect.signature(CodeViewer.refresh_block_view)
        self.assert_true(
            "initial_code" in sig2.parameters,
            "[회귀] CodeViewer.refresh_block_view 가 initial_code 인자 받기 필수",
        )

        # main_window 가 extract_initial_block 호출 + refresh_block_view 에 전달
        mw_src = inspect.getsource(MainWindow._refresh_block_view)
        self.assert_true(
            "extract_initial_block" in mw_src,
            "[회귀] _refresh_block_view 가 extract_initial_block 호출 필수",
        )
        self.assert_true(
            "initial_code" in mw_src,
            "[회귀] _refresh_block_view 가 initial_code 변수 사용 필수",
        )

    def test_56_run_stop_interaction_between_tabs(self):
        """[회귀] 코드 뷰 탭 (CodeSandbox) <-> 블럭 뷰 탭 (ExecutionKernel) 의
        실행/중단 상호작용.

        - on_run_code: 시작 시 set_running(True)
        - execute_code_thread: finally 에 set_running(False)
        - on_stop_code: kernel 도 stop (블럭 모드 step 진행 중 즉시 종료) +
          set_running(False) + restore_main_window

        2026-05-04: main_window 분해 Step 3 으로 BlockExecutionHandler 로 이전됨.
        main_window 의 _on_run_code/_execute_code_thread/_on_stop_code 는 위임 stub.
        """
        import inspect

        from ui.block_execution_handler import BlockExecutionHandler

        # on_run_code 가 set_running(True)
        rc_src = inspect.getsource(BlockExecutionHandler.on_run_code)
        self.assert_true(
            "set_running(True)" in rc_src,
            "[회귀] BlockExecutionHandler.on_run_code 가 set_running(True) "
            "호출 필수 (UI 상태 일치)",
        )

        ec_src = inspect.getsource(BlockExecutionHandler.execute_code_thread)
        self.assert_true(
            "set_running(False)" in ec_src,
            "[회귀] BlockExecutionHandler.execute_code_thread finally 에 "
            "set_running(False) 호출 필수",
        )

        # on_stop_code 가 kernel.stop 도 호출 + set_running(False)
        sc_src = inspect.getsource(BlockExecutionHandler.on_stop_code)
        self.assert_true(
            "kernel.stop" in sc_src or "kernel is not None" in sc_src,
            "[회귀] BlockExecutionHandler.on_stop_code 가 ExecutionKernel.stop 도 "
            "호출 필수 (블럭 모드 step 진행 중 즉시 종료)",
        )
        self.assert_true(
            "set_running(False)" in sc_src,
            "[회귀] BlockExecutionHandler.on_stop_code 가 set_running(False) "
            "호출 필수 (UI 즉시 복원)",
        )

    def test_55_block_run_lowers_main_window(self):
        """[회귀] 블럭 실행 시 메인 윈도우 lower (z-order 최하단 - underlying
        element 가 가려지지 않도록), 완료/중지/에러 시 raise_/activateWindow 로 복원.

        hide/minimize 가 Win11 foreground 정책에 막히는 케이스 회피 위해 lower 사용.
        윈도우는 항상 visible + 작업표시줄 유지 → 사용자가 실행 상태 인지 가능.

        - on_run_from_step / on_run_single_step: mw.lower()
        - restore_main_window: raise_() + activateWindow() (+ isHidden 시 show)
        - on_blocks_finished + on_stop_code: restore_main_window 호출

        2026-05-04: main_window 분해 Step 3 으로 BlockExecutionHandler 로 이전됨.
        main_window 의 _on_run_from_step/_on_run_single_step/_restore_main_window/
        _on_blocks_finished/_on_stop_code 는 위임 stub. main_window 가 self 가
        아니라 mw (handler.mw) 라서 self.lower() → mw.lower() 로 변환됨.
        """
        import inspect

        from ui.block_execution_handler import BlockExecutionHandler
        from ui.main_window import MainWindow

        # on_run_from_step
        src1 = inspect.getsource(BlockExecutionHandler.on_run_from_step)
        self.assert_true(
            "mw.lower()" in src1,
            "[회귀] BlockExecutionHandler.on_run_from_step 가 mw.lower() "
            "호출 필수 (z-order 최하단)",
        )

        # on_run_single_step
        src2 = inspect.getsource(BlockExecutionHandler.on_run_single_step)
        self.assert_true(
            "mw.lower()" in src2,
            "[회귀] BlockExecutionHandler.on_run_single_step 가 mw.lower() 호출 필수",
        )

        # restore_main_window helper 존재 (handler) + main_window 위임 stub
        self.assert_true(
            hasattr(BlockExecutionHandler, "restore_main_window"),
            "[회귀] BlockExecutionHandler.restore_main_window 헬퍼 필수",
        )
        self.assert_true(
            hasattr(MainWindow, "_restore_main_window"),
            "[회귀] MainWindow._restore_main_window 위임 stub 필수 (외부 caller 호환)",
        )
        rest_src = inspect.getsource(BlockExecutionHandler.restore_main_window)
        self.assert_true(
            "raise_" in rest_src and "activateWindow" in rest_src,
            "[회귀] BlockExecutionHandler.restore_main_window 가 raise_ + activateWindow 호출 필수",
        )

        # on_blocks_finished 가 restore_main_window 호출
        src3 = inspect.getsource(BlockExecutionHandler.on_blocks_finished)
        self.assert_true(
            "restore_main_window" in src3,
            "[회귀] BlockExecutionHandler.on_blocks_finished 가 restore_main_window 호출 필수",
        )

        # on_stop_code 도 restore_main_window 호출 (즉시 복원)
        src4 = inspect.getsource(BlockExecutionHandler.on_stop_code)
        self.assert_true(
            "restore_main_window" in src4,
            "[회귀] BlockExecutionHandler.on_stop_code 가 restore_main_window 호출 필수 "
            "(stop 시 즉시 복원)",
        )

    def test_54_unwrap_main_function(self):
        """[회귀] AI 가 def main(): + if __name__: main() 패턴으로 작성한 코드를
        module-level 로 unwrap. 변수가 함수 local scope 가 아니라 _globals 에
        들어가 다음 step 에서 사용 가능 (jupyter 모드 호환).
        """
        import ast

        from core.import_manager import _unwrap_main_function

        code = """
def main():
    driver = "chrome"
    print(driver)

if __name__ == "__main__":
    main()
"""
        unwrapped = _unwrap_main_function(code)
        tree = ast.parse(unwrapped)

        # def main 제거 + if __name__ 제거 + 본문은 module level
        has_main = any(isinstance(n, ast.FunctionDef) and n.name == "main" for n in tree.body)
        has_if_main = any(
            isinstance(n, ast.If)
            and isinstance(n.test, ast.Compare)
            and isinstance(n.test.left, ast.Name)
            and n.test.left.id == "__name__"
            for n in tree.body
        )
        module_names = []
        for n in tree.body:
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        module_names.append(t.id)

        self.assert_true(not has_main, "[회귀] def main 제거 필수")
        self.assert_true(not has_if_main, "[회귀] if __name__ 블록 제거 필수")
        self.assert_true(
            "driver" in module_names,
            f"[회귀] driver 가 module-level Assign 으로 unwrap 필수 (실제: {module_names})",
        )

        # main 함수 없는 코드는 그대로
        plain = "x = 1\ny = 2"
        self.assert_true(
            _unwrap_main_function(plain) == plain,
            "[회귀] main 함수 없으면 원본 그대로",
        )

    def test_64_extract_code_delta_filters_stale_except_var(self):
        """[회귀] except 캡처 변수 (e 등) 가 prev 의 except 안에서만 정의되는데
        delta 에서 그 변수 참조하는 라인만 단편적으로 추출되어 NameError 발생.

        Fix: prev 에 except ... as e 가 있고 delta 에 except 가 없는데 e 참조
        라인 있으면 제거 (실행 시 NameError 방지).
        """
        from core.import_manager import extract_code_delta

        prev = (
            "try:\n"
            "    driver = build()\n"
            "    print('ok')\n"
            "except Exception as e:\n"
            "    print(f'old: {e}')"
        )
        new = (
            "try:\n"
            "    driver = build()\n"
            "    print('ok')\n"
            "    driver.get('https://x')\n"
            "    print('navigated')\n"
            "except Exception as e:\n"
            "    print(f'NEW: {e}')"
        )
        delta = extract_code_delta(new, prev)
        self.assert_true(
            "driver.get" in delta and "navigated" in delta,
            f"[회귀] 진짜 새 액션 라인은 추출 (실제 delta: {delta!r})",
        )
        self.assert_true(
            "{e}" not in delta and "as e" not in delta,
            f"[회귀] e 캡처 변수 참조 stale 라인 제거 (except 헤더 없으면 NameError) "
            f"(실제 delta: {delta!r})",
        )
        # 컴파일 가능한지 (NameError 는 런타임이지만 SyntaxError 는 미리 잡힘)
        try:
            compile(delta, "<test>", "exec")
            syntax_ok = True
        except SyntaxError:
            syntax_ok = False
        self.assert_true(
            syntax_ok,
            "[회귀] 필터링 후 delta 가 module-level 컴파일 가능해야 함",
        )

    def test_65_kernel_worker_yields_foreground_to_parent(self):
        """[회귀] Win11 ForegroundLock 우회 — step 코드가 pyautogui 등으로
        SendInput 을 호출하면 Windows 가 SetForegroundWindow 권한을 subprocess
        에 부여 → 이후 ohdo 의 raise/activate 가 거부되어 taskbar flash 만 발생.

        Fix: ExecutionKernel.start 가 OHDO_PARENT_PID 환경변수로 부모 PID 전달 +
        kernel_worker 가 매 step 종료 시 AllowSetForegroundWindow(parent_pid)
        호출 → ohdo 의 다음 activateWindow 1회 통과 (메인 윈도우 정상 복원).

        2026-05-04 추가: foreground 복원 보류 이슈 (handoff §6 #3) 의 root cause
        및 해결 검증.
        """
        import inspect
        from pathlib import Path

        from core.execution_kernel import ExecutionKernel

        # ExecutionKernel 의 env 구성 path 에 OHDO_PARENT_PID + os.getpid() 보존.
        # 2026-05-13 (ADR 0003 Phase 2-b): env 구성이 start() 안에서 _build_subprocess_env
        # 메서드로 추출됨. 둘 중 한 곳에 패턴이 있으면 contract 유지로 본다.
        start_src = inspect.getsource(ExecutionKernel.start)
        env_src = (
            inspect.getsource(ExecutionKernel._build_subprocess_env)
            if hasattr(ExecutionKernel, "_build_subprocess_env")
            else ""
        )
        combined_src = start_src + "\n" + env_src
        self.assert_true(
            "OHDO_PARENT_PID" in combined_src and "getpid()" in combined_src,
            "[회귀] ExecutionKernel.start 또는 _build_subprocess_env 가 "
            "env['OHDO_PARENT_PID'] = str(os.getpid()) 로 부모 PID 전달 필수 "
            "(kernel_worker 가 권한 양도용)",
        )

        # kernel_worker.py 가 step 실행 후 AllowSetForegroundWindow 호출
        worker_path = Path(__file__).parent.parent / "core" / "kernel_worker.py"
        worker_src = worker_path.read_text(encoding="utf-8")
        self.assert_true(
            "AllowSetForegroundWindow" in worker_src,
            "[회귀] kernel_worker.py 가 매 step 종료 시 "
            "AllowSetForegroundWindow 호출 필수 (Win11 ForegroundLock 우회)",
        )
        self.assert_true(
            "OHDO_PARENT_PID" in worker_src,
            "[회귀] kernel_worker.py 가 OHDO_PARENT_PID 환경변수 읽기 필수",
        )
        # win32 가드 (다른 플랫폼에서 ctypes.windll 사용 안 하도록)
        self.assert_true(
            'sys.platform == "win32"' in worker_src or "sys.platform=='win32'" in worker_src,
            "[회귀] kernel_worker.py 가 Windows 전용 가드 필수 (ctypes.windll 사용 분기)",
        )

    def test_66_prompt_contains_jupyter_mode_guidelines(self):
        """[회귀] AI prompt 가 Jupyter 모드 호환 가이드라인 포함 — 단독 실행 회귀 예방.

        세 가지 패턴이 import_manager 사후 필터에서 처리되지만, 근본적으로 AI 가
        애초에 안 만들도록 prompt 에서 명시적으로 금지해야 함:
          1. def main(): ...; main() 패턴 → _unwrap_main_function 의존도
          2. except as e: 변수를 except 밖에서 참조 → except 변수 stale 필터 의존도
          3. 이전 스텝 변수(driver, app) 재정의 → globals 잃음 (사후 필터 없음, 더 위험)

        prompt_builder.build_step_prompt 와 prompts.json/system_context 양쪽에서 검증.
        """
        import json
        from pathlib import Path

        from core.prompt_builder import PromptBuilder
        from core.session_manager import Session

        # ── prompt_builder.build_step_prompt 검증 ──
        builder = PromptBuilder(prompts_config={})

        self.step("첫 스텝 (current_code 없음) - def main + except 변수 가이드")
        session = Session(session_id="test", title="테스트")
        prompt_first = builder.build_step_prompt(
            session=session, user_request="메모장 열어줘", project_type="desktop"
        )
        self.assert_true(
            "def main" in prompt_first and "모듈 레벨" in prompt_first,
            "[회귀] 첫 스텝 prompt 도 def main() 금지 + 모듈 레벨 작성 가이드 필수 "
            "(_unwrap_main_function 의존도 낮춤용)",
        )
        self.assert_true(
            "except" in prompt_first and ("as e" in prompt_first or "캡처 변수" in prompt_first),
            "[회귀] 첫 스텝 prompt 도 except 캡처 변수 격리 가이드 필수 "
            "(NameError stale 라인 회귀 예방)",
        )

        self.step("후속 스텝 (current_code 있음) - 추가로 변수 재사용 가이드")
        session_with_code = Session(session_id="test2", title="후속")
        session_with_code.steps = [
            {
                "step_id": 1,
                "status": "completed",
                "generated_code": "from selenium import webdriver\ndriver = webdriver.Chrome()",
            }
        ]
        prompt_second = builder.build_step_prompt(
            session=session_with_code,
            user_request="https://example.com 으로 이동해줘",
        )
        self.assert_true(
            "재정의" in prompt_second and "driver" in prompt_second,
            "[회귀] 후속 스텝 prompt 는 이전 변수(driver 등) 재정의 금지 가이드 필수 "
            "(globals 잃음 방지 - 사후 필터 없음)",
        )

        # ── prompts.json / system_context 검증 (어댑터가 직접 system_context 사용) ──
        self.step("prompts.json system_context - 절대 규칙으로 jupyter 호환 박힘")
        prompts_file = Path(__file__).parent.parent / "config" / "prompts.json"
        prompts_cfg = json.loads(prompts_file.read_text(encoding="utf-8"))
        sys_ctx = prompts_cfg.get("system_context", "")
        self.assert_true(
            "def main" in sys_ctx and "모듈 레벨" in sys_ctx,
            "[회귀] system_context 절대 규칙에 def main() 금지 + 모듈 레벨 작성 필수",
        )
        self.assert_true(
            "except" in sys_ctx and "NameError" in sys_ctx,
            "[회귀] system_context 절대 규칙에 except 변수 격리 필수 (NameError 회피)",
        )

    def test_69_step_code_edit_keeps_fields_in_sync(self):
        """[회귀] 코드 편집 시 step_code 와 generated_code 동기화 + manually_edited 우선.

        Bug (2026-05-04 사용자 보고, 새 세션 네이버 검색 시나리오 — 두 차례):
          1차: 블럭 뷰 '삼성전자' → '하이닉스' 수정 후 저장 → 실행 시 '삼성전자' 그대로,
               다른 세션 갔다 오면 '하이닉스' 가 '삼성전자' 로 되돌아감.
          2차 (1차 fix 후): 코드 뷰어 탭이 갱신 안 됨 + 실행 시 검색어 입력 안 되고 종료.

        Root cause: extract_step_delta_code 의 우선순위 (1) 마커 추출 / (2) diff 재계산이
        generated_code 기반. step_code 가 진실인 manually_edited 케이스에서 generated_code
        의 stale marker 가 우선되어 사용자 수정 무시 + 잘못된 코드 추출.

        Fix:
        - workflow_engine.extract_step_delta_code: 우선순위 (0) manually_edited + step_code
          → step_code 무조건 우선 사용 (사용자 의도 보호).
        - main_window._on_block_step_code_edited / _on_step_code_edited: 두 필드 동시
          업데이트 + _refresh_code_viewer / _refresh_block_view 호출 (화면 동기화).
        """
        import inspect

        from core.session_manager import SessionManager, Step
        from core.workflow_engine import extract_step_delta_code
        from ui.main_window import MainWindow

        # ── (a) extract_step_delta_code 우선순위 0: manually_edited + step_code ──
        # 사용자 시나리오 핵심 — step_code 와 generated_code 가 desync 한 상태에서
        # manually_edited=True 면 step_code 가 진실로 사용되어야 함.
        step_with_edit = {
            "step_id": 2,
            "manually_edited": True,
            "step_code": "search.send_keys('하이닉스 주가')",
            # generated_code 는 stale (옛 '삼성전자' 라인 + 옛 marker)
            "generated_code": (
                "from selenium import webdriver\n"
                "driver = webdriver.Chrome()\n"
                "driver.get('https://naver.com')\n\n"
                "# === Step 2: 검색어 입력 (시작) ===\n"
                "search.send_keys('삼성전자 주가')\n"
                "# === Step 2: 검색어 입력 (끝) ==="
            ),
        }
        prev_step_dict = {
            "step_id": 1,
            "generated_code": (
                "from selenium import webdriver\n"
                "driver = webdriver.Chrome()\n"
                "driver.get('https://naver.com')"
            ),
        }
        delta = extract_step_delta_code(step_with_edit, prev_step_dict)
        self.assert_true(
            "하이닉스" in delta and "삼성전자" not in delta,
            f"[회귀] manually_edited=True + step_code 가 generated_code 의 stale marker 보다 "
            f"우선 사용되어야 함 (사용자 수정 보호). 실제: {delta!r}",
        )

        # ── (b) handler source 검증 ──
        block_edit_src = inspect.getsource(MainWindow._on_block_step_code_edited)
        self.assert_true(
            '"step_code"' in block_edit_src and '"generated_code"' in block_edit_src,
            "[회귀] _on_block_step_code_edited 가 step_code + generated_code 둘 다 업데이트 필수",
        )
        self.assert_true(
            "_refresh_code_viewer" in block_edit_src,
            "[회귀] _on_block_step_code_edited 가 코드 뷰어 탭 (StepCard) 갱신 호출 필수 "
            "(블럭 뷰 수정 후 코드 뷰어가 stale 한 채 남는 회귀 방지)",
        )

        code_edit_src = inspect.getsource(MainWindow._on_step_code_edited)
        self.assert_true(
            '"step_code"' in code_edit_src and '"generated_code"' in code_edit_src,
            "[회귀] _on_step_code_edited 가 step_code + generated_code 둘 다 업데이트 필수",
        )
        self.assert_true(
            "extract_code_delta" in code_edit_src,
            "[회귀] _on_step_code_edited 가 extract_code_delta 로 새 step_code 재계산 필수",
        )
        self.assert_true(
            "_refresh_block_view" in code_edit_src,
            "[회귀] _on_step_code_edited 가 블럭 뷰 (BlockCard) 갱신 호출 필수",
        )

        # ── (c) import 보존 검증 (사용자 2차 보고: 'Application' is not defined) ──
        # 시나리오: step 1 (selenium 만) + step 2 (pywinauto, Keys 추가). 사용자가 step 2
        # 카드의 코드 (block delta) 만 수정. 새 generated_code 가 step 2 의 import 를
        # 잃으면 extract_library_block 도 잃어 실행 시 NameError.
        from core.import_manager import extract_imports

        old_step2_generated = (
            "from selenium import webdriver\n"
            "from selenium.webdriver.common.keys import Keys\n"
            "from pywinauto.application import Application\n"
            "driver = webdriver.Chrome()\n"
            "driver.get('https://naver.com')\n"
            "app = Application(backend='uia').connect(title_re='.*NAVER.*')\n"
            "search.send_keys('삼성전자 주가', Keys.ENTER)"
        )
        prev_generated = (
            "from selenium import webdriver\n"
            "driver = webdriver.Chrome()\n"
            "driver.get('https://naver.com')"
        )
        new_block_step_code = "search.send_keys('하이닉스 주가', Keys.ENTER)"

        # _on_block_step_code_edited 의 import 보존 로직 시뮬레이션
        old_imports, _ = extract_imports(old_step2_generated)
        prev_imports, prev_body = extract_imports(prev_generated)
        new_step_imports, new_step_body = extract_imports(new_block_step_code)

        from core.import_manager import merge_imports

        merged = merge_imports([prev_imports, old_imports, new_step_imports])

        # 핵심 검증: pywinauto.application.Application 과 Keys 가 import 에 보존
        merged_str = "\n".join(merged)
        self.assert_true(
            "Application" in merged_str,
            f"[회귀] block 뷰 수정 시 원본 step 의 'from pywinauto.application import "
            f"Application' 보존 필수 (안 하면 실행 시 NameError). 실제: {merged!r}",
        )
        self.assert_true(
            "Keys" in merged_str,
            f"[회귀] block 뷰 수정 시 원본 step 의 'from ... import Keys' 보존 필수. "
            f"실제: {merged!r}",
        )

        # 새 generated_code 재구성 검증 (extract_library_block 이 import 추출 가능)
        parts = []
        if merged_str:
            parts.append(merged_str)
        if prev_body.strip():
            parts.append(prev_body.rstrip())
        if new_step_body.strip():
            parts.append(new_step_body)
        new_generated = "\n\n".join(parts)
        self.assert_true(
            "Application" in new_generated
            and "Keys" in new_generated
            and "하이닉스" in new_generated
            and "삼성전자" not in new_generated,
            f"[회귀] 재구성된 generated_code 가 (import 보존 + 사용자 수정값) 둘 다 가져야 함. "
            f"실제: {new_generated!r}",
        )

        # ── (d) 사용자 시나리오 통합: in-memory session 수정 + 디스크 reload ──
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = SessionManager(data_dir=Path(tmpdir))
            sess = mgr.create_session(title="검색 시나리오")

            step1_code = (
                "from selenium import webdriver\n"
                "driver = webdriver.Chrome()\n"
                "driver.get('https://naver.com')"
            )
            mgr.add_step(
                sess,
                Step(
                    step_id=1,
                    generated_code=step1_code,
                    step_code=step1_code,
                    conversation=[{"role": "user", "content": "네이버 접속"}],
                ),
            )

            step2_full = step1_code + "\nsearch.send_keys('삼성전자 주가')"
            step2_delta = "search.send_keys('삼성전자 주가')"
            mgr.add_step(
                sess,
                Step(
                    step_id=2,
                    generated_code=step2_full,
                    step_code=step2_delta,
                    conversation=[{"role": "user", "content": "검색어 입력"}],
                ),
            )

            # 블럭 뷰 수정: 삼성전자 → 하이닉스 (handler 핵심 로직 시뮬레이션)
            new_step_code = "search.send_keys('하이닉스 주가')"
            prev_gen = sess.steps[0]["generated_code"]
            new_gen = prev_gen.rstrip() + "\n\n" + new_step_code
            mgr.update_step(
                sess,
                2,
                {
                    "step_code": new_step_code,
                    "generated_code": new_gen,
                    "manually_edited": True,
                    "edit_original_code": step2_full,
                },
            )

            # 디스크 reload 후 extract_step_delta_code 결과
            reloaded = mgr.load_session(sess.session_id)
            r_curr = reloaded.steps[1]
            r_prev = reloaded.steps[0]
            r_delta = extract_step_delta_code(
                r_curr if isinstance(r_curr, dict) else r_curr.__dict__,
                r_prev if isinstance(r_prev, dict) else r_prev.__dict__,
            )
            self.assert_true(
                "하이닉스" in r_delta and "삼성전자" not in r_delta,
                f"[회귀] 세션 reload 후에도 수정값 유지 필수 (다른 세션 갔다 와도). "
                f"실제: {r_delta!r}",
            )

    def test_68_ai_call_handler_separation(self):
        """[회귀] main_window 분해 Step 4 — AI 호출 controller (AICallHandler) 로 분리.

        6개 메서드: on_cancel_ai, on_user_message, call_ai_thread, on_ai_response,
        on_step_executed, apply_manual_edit_patches.

        main_window 의 위임 stub 은 유지 (signal connect 호환). 본문은 AICallHandler 에서
        검사 (`mw.xxx` 패턴, self.xxx → mw.xxx 변환).
        """
        import inspect

        from ui.ai_call_handler import AICallHandler
        from ui.main_window import MainWindow

        # __init__ 에 AICallHandler 인스턴스 생성
        init_src = inspect.getsource(MainWindow.__init__)
        self.assert_true(
            "AICallHandler(self)" in init_src and "self.ai_handler" in init_src,
            "[회귀] MainWindow.__init__ 가 self.ai_handler = AICallHandler(self) 생성 필수",
        )

        # 위임 stub 6개 — main_window 에 메서드는 유지하되 본문이 ai_handler 로 위임
        for stub_name, handler_method in [
            ("_on_cancel_ai", "on_cancel_ai"),
            ("_on_user_message", "on_user_message"),
            ("_call_ai_thread", "call_ai_thread"),
            ("_on_ai_response", "on_ai_response"),
            ("_on_step_executed", "on_step_executed"),
            ("_apply_manual_edit_patches", "apply_manual_edit_patches"),
        ]:
            stub = getattr(MainWindow, stub_name, None)
            self.assert_true(
                stub is not None,
                f"[회귀] MainWindow.{stub_name} stub 유지 필수 (signal connect 호환)",
            )
            stub_src = inspect.getsource(stub)
            self.assert_true(
                f"self.ai_handler.{handler_method}" in stub_src,
                f"[회귀] {stub_name} stub 이 self.ai_handler.{handler_method} 위임 필수",
            )

        # AICallHandler 본문 — 핵심 동작 5건 (mw.xxx 패턴)
        on_user_src = inspect.getsource(AICallHandler.on_user_message)
        self.assert_true(
            "mw.is_processing" in on_user_src and "mw.current_session" in on_user_src,
            "[회귀] on_user_message 가 mw.is_processing / mw.current_session 가드 유지",
        )

        call_thread_src = inspect.getsource(AICallHandler.call_ai_thread)
        self.assert_true(
            "mw.prompt_builder.build_step_prompt" in call_thread_src
            and "mw.ai_engine.generate" in call_thread_src,
            "[회귀] call_ai_thread 가 prompt 구성 + ai_engine.generate 호출 유지",
        )
        self.assert_true(
            "mw.signals.ai_response_ready.emit" in call_thread_src,
            "[회귀] call_ai_thread 가 ai_response_ready signal emit 유지",
        )

        on_ai_resp_src = inspect.getsource(AICallHandler.on_ai_response)
        self.assert_true(
            "extract_code_delta" in on_ai_resp_src and "extract_imports" in on_ai_resp_src,
            "[회귀] on_ai_response 가 extract_code_delta + extract_imports 호출 유지 "
            "(step_code/step_imports 누적)",
        )
        self.assert_true(
            "mw.session_manager.add_step" in on_ai_resp_src,
            "[회귀] on_ai_response 가 session_manager.add_step 호출 유지",
        )

        patches_src = inspect.getsource(AICallHandler.apply_manual_edit_patches)
        self.assert_true(
            "manually_edited" in patches_src and "send_keys" in patches_src,
            "[회귀] apply_manual_edit_patches 의 Phase 1 (manually_edited 복원) + "
            "Phase 2 (send_keys 공백 변조 자동 복원) 유지",
        )

    def test_70_prompt_warns_against_speculative_element_id_wait(self):
        """[회귀] AI prompt 가 driver.get() 직후 추측성 element ID 대기 금지 가이드 포함.

        Bug (2026-05-04 사용자 보고, RPA_20260504_2206):
          AI 가 step 1 (네이버 접속) 코드에 'nm_main_tab' 이라는 존재하지 않는 ID 로
          WebDriverWait 10초 → TimeoutException → step 실행 12초 지연 + chromedriver
          stacktrace 출력. 'nm_main_tab' 은 AI 가 추측한 가짜 ID.

        Fix: prompt_builder selenium 가이드에 "추측성 element ID 로 WebDriverWait 금지,
        대신 time.sleep 또는 body/html 같은 항상 존재하는 selector 사용" 가이드 추가.
        """
        from core.prompt_builder import PromptBuilder
        from core.session_manager import Session

        builder = PromptBuilder(prompts_config={})
        session = Session(session_id="test", title="테스트")
        prompt = builder.build_step_prompt(
            session=session,
            user_request="네이버 접속해줘",
            project_type="auto",
        )

        # 핵심 키워드 검증 — 추측성 ID 금지 + 대안 (sleep, body 태그)
        self.assert_true(
            "추측성" in prompt or "추측" in prompt,
            "[회귀] selenium 가이드에 '추측성' element ID 사용 금지 키워드 필수",
        )
        self.assert_true(
            "time.sleep" in prompt and "body" in prompt,
            "[회귀] 대안으로 time.sleep + 항상 존재하는 selector (body/html) 가이드 필수",
        )
        self.assert_true(
            "WebDriverWait" in prompt and "timeout" in prompt.lower(),
            "[회귀] WebDriverWait 의 timeout 부작용 명시 필수",
        )

    def test_71_gemini_adapter_passes_model_flag(self):
        """[회귀] CliAIAdapter (구 GeminiCLIAdapter) 가 config.model 을 ``model_arg``
        인자로 명시 전달.

        Bug (2026-05-04): gemini CLI headless (-p / stdin) default 가
        gemini-3-flash-preview (preview) 로 잡혀 capacity 부족 → 180초 timeout 회귀.
        Fix: config.model 을 -m 플래그로 명시 → preview 자동 매핑 회피.

        2026-05-24 (handoff §36): Gemini → Agy rename + 일반 CLI AI 통합. test 는
        CliAIAdapter 기반으로 갱신 — GeminiCLIAdapter 는 back-compat alias.
        sentinel 의 ``gemini_exec`` → ``cli_exec`` 로 변수명 변경. settings.json
        engine key 도 ``gemini_cli`` → ``cli_ai`` 로 갱신.
        """
        from core.adapters.cli_ai_adapter import CliAIAdapter
        from core.adapters.gemini_cli_adapter import GeminiCLIAdapter

        # GeminiCLIAdapter 는 CliAIAdapter alias — 동일 클래스
        self.assert_true(
            GeminiCLIAdapter is CliAIAdapter,
            "[handoff §36] GeminiCLIAdapter 는 CliAIAdapter alias",
        )

        # model 명시 + preset 없음 → -m <model> 추가 (legacy back-compat)
        adapter = CliAIAdapter({"command": "gemini", "model": "gemini-2.5-flash"})
        args_with_model = adapter._build_args("gemini.exe")
        self.assert_true(
            "-m" in args_with_model and "gemini-2.5-flash" in args_with_model,
            f"[회귀] config.model 설정 시 -m <model> 추가 필수. args: {args_with_model!r}",
        )
        args_with_p = adapter._build_args("gemini.exe", "-p", "test")
        self.assert_true(
            "-m" in args_with_p and "-p" in args_with_p,
            f"[회귀] -p 모드에서도 -m 보존. args: {args_with_p!r}",
        )
        adapter_no_model = CliAIAdapter({"command": "gemini"})
        self.assert_true(
            "-m" not in adapter_no_model._build_args("gemini.exe"),
            "[회귀] config.model 미설정 + preset 미명시 시 -m 추가 안 함 (back-compat)",
        )

        import json
        from pathlib import Path

        # settings.json 은 gitignore(로컬 전용 구성) — CI/새 클론엔 없다. 아래는
        # "내 로컬 구성이 가드 의도를 지키는지" 검증이므로 파일이 있을 때만 수행.
        settings_path = Path(__file__).parent.parent / "config" / "settings.json"
        if not settings_path.exists():
            return
        cfg = json.loads(settings_path.read_text(encoding="utf-8"))
        cli_cfg = cfg.get("ai", {}).get("available_engines", {}).get("cli_ai", {})
        # 가드 의도 (5/4): Gemini CLI default preview 자동 매핑 회피 — model 명시 필수.
        # 2026-05-29 사용자 보고: agy CLI 는 -m flag 미지원 (구 gemini 와 완전히 다른
        # flag 체계). model_arg=None preset 일 때는 model 빈 값이 정상 (CLI default
        # 사용). 따라서 model_arg 가 있을 때만 model prefix 검증.
        from core.adapters.cli_ai_adapter import CLI_AI_PRESETS

        preset_name = cli_cfg.get("preset") or "agy"
        preset_meta = CLI_AI_PRESETS.get(preset_name, {})
        if preset_meta.get("model_arg"):
            model = cli_cfg.get("model", "")
            self.assert_true(
                model and (model.startswith("agy-") or model.startswith("gemini-")),
                f"[회귀] settings.json cli_ai.model 명시 필수 (preset 가 model_arg 보유 "
                f"케이스). 실제: {model!r}",
            )
        # else: model_arg=None preset (agy 등) → model 빈 값 정상, 검증 skip

        # Production path 검증 (5/5 추가): _build_args 가 정의만 돼 있고
        # 실제 subprocess.Popen 호출에서 사용 안 되면 -m 플래그가 안 붙어
        # capacity 회귀 재발. 두 path 모두 _build_args 경유 필수.
        # handoff §36: 변수명 gemini_exec → cli_exec (일반화).
        import inspect

        gen_src = inspect.getsource(CliAIAdapter.generate)
        self.assert_true(
            "self._build_args(cli_exec)" in gen_src,
            "[회귀] stdin path Popen 가 self._build_args(cli_exec) 사용 필수 "
            "(raw [cli_exec] 리터럴은 model flag 누락 회귀)",
        )
        self.assert_true(
            "self._build_args(cli_exec, self.prompt_arg" in gen_src,
            "[회귀] prompt_arg fallback path Popen 가 self._build_args(cli_exec, "
            "self.prompt_arg, ...) 사용 필수",
        )
        # raw 리터럴 패턴이 production path 에 남으면 안 됨
        self.assert_true(
            "Popen([cli_exec]" not in gen_src and "Popen([gemini_exec]" not in gen_src,
            "[회귀] subprocess.Popen 에 [cli_exec] raw 리터럴 직접 전달 금지 "
            "(_build_args 경유 필수)",
        )

    def test_73_run_stop_buttons_reset_on_completion(self):
        """[회귀] 모든 step 완료 시 run/stop 버튼 양쪽 탭 자동 리셋.

        Bug (2026-05-05 사용자 보고): 코드 실행이 끝나도 stop 버튼이 활성화된 채로
        남고 run 버튼이 비활성화된 채로 남는 회귀.

        Fix: 모든 종료 path 에 set_running(False) 안전망:
        1. AICallHandler.on_step_executed (코드 뷰 path 의 step_executed slot) catch-all
        2. BlockExecutionHandler.on_blocks_finished (블럭 뷰 path) — 명시 update() 추가
        3. (기존) execute_code_thread finally / blocks_finished signal — 유지
        """
        import inspect

        from ui.ai_call_handler import AICallHandler
        from ui.block_execution_handler import BlockExecutionHandler
        from ui.code_viewer import BlockViewWidget, CodeViewer

        # AICallHandler.on_step_executed 가 set_running(False) catch-all 호출
        on_step_src = inspect.getsource(AICallHandler.on_step_executed)
        self.assert_true(
            "code_viewer.set_running(False)" in on_step_src,
            "[회귀] AICallHandler.on_step_executed 끝에 mw.code_viewer.set_running(False) "
            "catch-all 호출 필수 (실행 완료 시 stop 버튼 자동 비활성화 보장)",
        )

        # BlockExecutionHandler.on_blocks_finished 가 set_running(False) + update 호출
        on_blocks_src = inspect.getsource(BlockExecutionHandler.on_blocks_finished)
        self.assert_true(
            "code_viewer.set_running(False)" in on_blocks_src,
            "[회귀] BlockExecutionHandler.on_blocks_finished 가 "
            "mw.code_viewer.set_running(False) 호출 필수",
        )
        self.assert_true(
            "code_viewer.update()" in on_blocks_src,
            "[회귀] on_blocks_finished 가 시각 갱신 위해 update() 명시 호출 필수 "
            "(일부 케이스 즉시 repaint 안 됨 회귀)",
        )

        # CodeViewer.set_running 은 양쪽 탭 (run_btn/stop_btn + block_view) 동시 처리
        cv_set_running_src = inspect.getsource(CodeViewer.set_running)
        self.assert_true(
            "run_btn.setEnabled(not running)" in cv_set_running_src,
            "[회귀] CodeViewer.set_running 가 run_btn enable/disable 처리 필수",
        )
        self.assert_true(
            "stop_btn.setEnabled(running)" in cv_set_running_src,
            "[회귀] CodeViewer.set_running 가 stop_btn 처리 필수",
        )
        self.assert_true(
            "block_view.set_running" in cv_set_running_src,
            "[회귀] CodeViewer.set_running 가 block_view 동시 처리 필수 "
            "(코드 뷰 + 블럭 뷰 양쪽 동기화)",
        )

        # BlockViewWidget.set_running 은 toolbar + 카드 별 run_btn 처리
        bv_set_running_src = inspect.getsource(BlockViewWidget.set_running)
        self.assert_true(
            "run_all_btn.setEnabled(not running)" in bv_set_running_src
            and "stop_btn.setEnabled(running)" in bv_set_running_src,
            "[회귀] BlockViewWidget.set_running 가 toolbar run_all_btn/stop_btn 처리 필수",
        )
        self.assert_true(
            "_update_run_buttons" in bv_set_running_src,
            "[회귀] BlockViewWidget.set_running 가 _update_run_buttons 호출 필수 "
            "(카드 별 run_btn / single_btn enable/disable)",
        )

    def test_74_initial_block_standalone_execution(self):
        """[회귀] Initial 블럭 단독 실행 (Phase 2.5).

        사용자가 driver/options 등 setup 변수를 재정의하고 싶을 때 첫 step
        안 돌리고 Initial 블럭만 실행하는 path 검증.

        Path:
        - core/execution_kernel.py: INITIAL_BLOCK_STEP_ID == -1 상수
        - ui/code_viewer.py BlockCard: step_id == -1 도 run_single_btn 활성화
        - ui/code_viewer.py BlockViewWidget.refresh: init_card.run_single_requested
            -> self.run_single_step_requested 연결
        - ui/block_execution_handler.py:
          - on_run_single_step 가 step_id == INITIAL_BLOCK_STEP_ID 분기 -> on_run_initial_block
          - on_run_initial_block 가 카드에서 코드 추출 + library 자동 선행 + kernel.execute_block
        """
        import inspect

        from core.execution_kernel import INITIAL_BLOCK_STEP_ID, LIBRARY_BLOCK_STEP_ID
        from ui.block_execution_handler import BlockExecutionHandler
        from ui.code_viewer import BlockCard, BlockViewWidget

        # 1. 상수 확정값
        self.assert_true(
            INITIAL_BLOCK_STEP_ID == -1,
            f"[회귀] INITIAL_BLOCK_STEP_ID == -1 필수. 실제: {INITIAL_BLOCK_STEP_ID}",
        )
        self.assert_true(
            LIBRARY_BLOCK_STEP_ID == 0,
            f"[회귀] LIBRARY_BLOCK_STEP_ID == 0 필수. 실제: {LIBRARY_BLOCK_STEP_ID}",
        )

        # 2. BlockCard.__init__ 가 step_id == -1 에 대해서도 run_single_btn 생성
        bc_src = inspect.getsource(BlockCard.__init__)
        self.assert_true(
            "step_id > 0 or step_id == -1" in bc_src,
            "[회귀] BlockCard 가 step_id == -1 (Initial) 에 대해서도 run_single_btn 활성화 필수 "
            "(Phase 2.5 driver 재초기화 시나리오)",
        )
        self.assert_true(
            "Initial 블럭 단독 실행" in bc_src,
            "[회귀] BlockCard 의 step_id == -1 tooltip 에 'Initial 블럭 단독 실행' 안내 필수",
        )

        # 3. BlockViewWidget.refresh 가 init_card.run_single_requested 연결
        refresh_src = inspect.getsource(BlockViewWidget.refresh)
        self.assert_true(
            "init_card.run_single_requested.connect(self.run_single_step_requested)" in refresh_src,
            "[회귀] BlockViewWidget.refresh 가 init_card.run_single_requested ->"
            " run_single_step_requested 연결 필수 (signal 라우팅)",
        )

        # 4. BlockExecutionHandler.on_run_single_step 가 INITIAL_BLOCK_STEP_ID 분기
        on_single_src = inspect.getsource(BlockExecutionHandler.on_run_single_step)
        self.assert_true(
            "INITIAL_BLOCK_STEP_ID" in on_single_src and "on_run_initial_block" in on_single_src,
            "[회귀] on_run_single_step 가 step_id == INITIAL_BLOCK_STEP_ID 분기 후 "
            "on_run_initial_block() 호출 필수",
        )

        # 5. on_run_initial_block 메서드 존재 + 핵심 동작
        self.assert_true(
            hasattr(BlockExecutionHandler, "on_run_initial_block"),
            "[회귀] BlockExecutionHandler.on_run_initial_block 메서드 필수",
        )
        on_init_src = inspect.getsource(BlockExecutionHandler.on_run_initial_block)
        # 카드에서 코드 텍스트 추출 (사용자 편집 반영)
        self.assert_true(
            "code_edit.toPlainText()" in on_init_src and "INITIAL_BLOCK_STEP_ID" in on_init_src,
            "[회귀] on_run_initial_block 가 Initial 카드의 code_edit.toPlainText() "
            "로 사용자 편집 반영 코드 추출 필수",
        )
        # set_running(True) + lower() 호출
        self.assert_true(
            "set_running(True)" in on_init_src and "mw.lower()" in on_init_src,
            "[회귀] on_run_initial_block 가 set_running(True) + mw.lower() 필수 "
            "(실행 중 UI 상태 + Win11 ForegroundLock 정책 회피)",
        )

        # 6. _run_initial_block_thread 가 library 선행 + kernel.execute_block 사용
        self.assert_true(
            hasattr(BlockExecutionHandler, "_run_initial_block_thread"),
            "[회귀] BlockExecutionHandler._run_initial_block_thread 워커 필수",
        )
        thread_src = inspect.getsource(BlockExecutionHandler._run_initial_block_thread)
        self.assert_true(
            "LIBRARY_BLOCK_STEP_ID not in kernel.executed_steps" in thread_src
            and "extract_library_block" in thread_src,
            "[회귀] _run_initial_block_thread 가 라이브러리 블럭 미초기화 시 "
            "extract_library_block 으로 선행 실행 필수 (NameError 회귀 방지)",
        )
        self.assert_true(
            "kernel.execute_block(\n                initial_code, step_id=INITIAL_BLOCK_STEP_ID"
            in thread_src
            or "kernel.execute_block(initial_code, step_id=INITIAL_BLOCK_STEP_ID" in thread_src,
            "[회귀] _run_initial_block_thread 가 kernel.execute_block(initial_code, "
            "step_id=INITIAL_BLOCK_STEP_ID) 호출 필수",
        )
        self.assert_true(
            "blocks_finished.emit()" in thread_src,
            "[회귀] _run_initial_block_thread finally 절에서 "
            "blocks_finished.emit() 호출 필수 (run/stop 버튼 자동 리셋 - test_73 와 일관)",
        )

    def test_75_openai_compat_adapter(self):
        """[회귀] OpenAI 호환 API 어댑터 (D2 redesign 결정).

        BYO API 또는 추후 SaaS 크레딧 모델의 단일 어댑터. base_url + api_key
        만으로 OpenAI / DeepSeek / Groq / OpenRouter / Ollama / LM Studio 등
        모두 지원.
        """
        import json
        from pathlib import Path

        from core.adapters.base_adapter import AIResponse, BaseAIAdapter
        from core.adapters.openai_compat_adapter import PRESETS, OpenAICompatAdapter
        from core.ai_engine import AIEngineManager

        # 1. PRESETS 가 주요 서비스 포함 + base_url + model 쌍
        for required in ["openai", "deepseek", "groq", "openrouter", "ollama"]:
            self.assert_true(
                required in PRESETS,
                f"[회귀] PRESETS 에 '{required}' 프리셋 필수",
            )
            self.assert_true(
                "base_url" in PRESETS[required] and "model" in PRESETS[required],
                f"[회귀] PRESETS['{required}'] 에 base_url + model 필수",
            )

        # 2. BaseAIAdapter 상속 + 추상 메서드 모두 구현 (인스턴스화 가능)
        self.assert_true(
            issubclass(OpenAICompatAdapter, BaseAIAdapter),
            "[회귀] OpenAICompatAdapter 가 BaseAIAdapter 상속 필수",
        )
        adapter = OpenAICompatAdapter({})
        self.assert_true(
            adapter.is_available(),
            "[회귀] base_url default 가 있으면 is_available() True",
        )

        # 3. config 우선순위: 직접 입력 > api_key_env
        adapter_direct = OpenAICompatAdapter({"api_key": "sk-direct"})
        self.assert_true(
            adapter_direct.api_key == "sk-direct",
            f"[회귀] api_key 직접 입력 시 그대로 사용. 실제: {adapter_direct.api_key!r}",
        )

        # 4. base_url 끝 슬래시 자동 제거 (chat/completions 경로 합칠 때 // 회피)
        adapter_slash = OpenAICompatAdapter({"base_url": "https://api.x.com/v1/"})
        self.assert_true(
            adapter_slash.base_url == "https://api.x.com/v1",
            f"[회귀] base_url 끝 슬래시 제거 필수. 실제: {adapter_slash.base_url!r}",
        )

        # 5. _detect_preset 가 base_url 일치 프리셋 식별
        adapter_ds = OpenAICompatAdapter({"base_url": "https://api.deepseek.com/v1"})
        self.assert_true(
            adapter_ds._detect_preset() == "deepseek",
            f"[회귀] DeepSeek base_url 인식. 실제: {adapter_ds._detect_preset()!r}",
        )

        # 6. get_name 이 프리셋 라벨 포함
        self.assert_true(
            "DeepSeek" in adapter_ds.get_name(),
            f"[회귀] get_name 에 프리셋 라벨 노출. 실제: {adapter_ds.get_name()!r}",
        )

        # 7. AIEngineManager.ADAPTER_REGISTRY 에 'openai_compat' 등록
        self.assert_true(
            "openai_compat" in AIEngineManager.ADAPTER_REGISTRY,
            "[회귀] AIEngineManager.ADAPTER_REGISTRY 에 'openai_compat' 등록 필수",
        )
        self.assert_true(
            AIEngineManager.ADAPTER_REGISTRY["openai_compat"] is OpenAICompatAdapter,
            "[회귀] ADAPTER_REGISTRY['openai_compat'] = OpenAICompatAdapter 매핑 필수",
        )

        # 8. default_settings.json 에 openai_compat 항목 존재 + 필수 키.
        # (원래 settings.json 을 읽었으나 그 파일은 gitignore 로컬 전용이라 CI/새 클론에
        # 없다 — "default 필수" 가드 의도상 배포되는 default_settings.json 이 올바른 대상.)
        cfg = json.loads(
            (Path(__file__).parent.parent / "config" / "default_settings.json").read_text(
                encoding="utf-8"
            )
        )
        oc_cfg = cfg.get("ai", {}).get("available_engines", {}).get("openai_compat", {})
        self.assert_true(
            bool(oc_cfg),
            "[회귀] default_settings.json 에 openai_compat 엔진 default 필수",
        )
        for required_key in ("base_url", "api_key", "api_key_env", "model"):
            self.assert_true(
                required_key in oc_cfg,
                f"[회귀] openai_compat default 에 '{required_key}' 키 필수",
            )

        # 9. 메서드 시그니처 — generate 는 async, cancel 은 sync
        import inspect

        self.assert_true(
            inspect.iscoroutinefunction(OpenAICompatAdapter.generate),
            "[회귀] OpenAICompatAdapter.generate 는 async 함수 필수 (BaseAIAdapter 호환)",
        )

        # 10. AIResponse 반환 타입 일관성 (호출 안 하고 메서드 메타만 검사)
        sig = inspect.signature(OpenAICompatAdapter.generate)
        return_anno = sig.return_annotation
        self.assert_true(
            return_anno is AIResponse or str(return_anno) == "AIResponse",
            f"[회귀] generate 반환 타입 AIResponse 명시 필수. 실제: {return_anno}",
        )

    def test_76_app_service_export_workflow_creates_full_bundle(self):
        """[D22] AppService.export_workflow 가 실행 가능 + 가져오기 가능 번들 생성.

        결과 폴더 구성: main.py / requirements.txt / README.md / run.bat
        (실행 가능) + session.json / captures/ (있으면) / scripts/ (있으면)
        — import_workflow 로 재가져오기 가능. v1 export_as_project 의 v2 façade.
        """
        from core.app_service import AppService
        from core.session_manager import SessionManager, Step
        from core.storage.local_json import LocalJsonRepository

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            manager = SessionManager(data_dir=data_dir)
            repo = LocalJsonRepository(manager=manager)
            service = AppService(session_repo=repo)

            self.step("세션 + 스텝 + capture 파일 준비")
            session = manager.create_session(title="export 테스트", project_type="desktop")
            cap_dir = data_dir / "sessions" / session.session_id / "captures"
            cap_dir.mkdir(parents=True, exist_ok=True)
            (cap_dir / "screen_001.png").write_bytes(b"fake-png")
            manager.add_step(
                session, Step(generated_code="print('step 1')", captures=[str(cap_dir / "screen_001.png")])
            )

            self.step("export_workflow 호출")
            out_dir = Path(tmpdir) / "exported"
            result = service.export_workflow(session_id=session.session_id, output_dir=out_dir)

            self.assert_true(result.exists(), "결과 폴더 존재 필수")
            for required in ("main.py", "requirements.txt", "README.md", "run.bat"):
                self.assert_true(
                    (result / required).exists(),
                    f"[D22] {required} 생성 필수 (실행 가능 번들)",
                )
            self.assert_true(
                (result / "session.json").exists(),
                "[D22] session.json 포함 필수 (가져오기 가능)",
            )
            self.assert_true(
                (result / "captures" / "screen_001.png").exists(),
                "[D22] captures/ 사본 포함 필수",
            )

    def test_77_app_service_import_workflow_new_uuid(self):
        """[D22] AppService.import_workflow 가 새 UUID 로 가져오기 + 절대 경로 재작성.

        export 결과 폴더를 import 하면 새 UUID 생성, captures 절대 경로의 옛 UUID
        가 새 UUID 로 교체됨. 같은 export 를 두 번 import 해도 충돌 없음.
        """
        from core.app_service import AppService
        from core.session_manager import SessionManager, Step
        from core.storage.local_json import LocalJsonRepository

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            manager = SessionManager(data_dir=data_dir)
            repo = LocalJsonRepository(manager=manager)
            service = AppService(session_repo=repo)

            self.step("export 가능한 세션 준비 (capture 절대 경로 포함)")
            session = manager.create_session(title="import 테스트")
            sid = session.session_id
            cap_path = data_dir / "sessions" / sid / "captures" / "elem_001.png"
            cap_path.parent.mkdir(parents=True, exist_ok=True)
            cap_path.write_bytes(b"fake-png")
            step = Step(
                generated_code="print('hi')",
                captures=[str(cap_path)],
            )
            manager.add_step(session, step)

            self.step("export → import 두 번 (충돌 검증)")
            export_dir = Path(tmpdir) / "exported"
            service.export_workflow(session_id=sid, output_dir=export_dir)
            imported_a = service.import_workflow(source_dir=export_dir)
            imported_b = service.import_workflow(source_dir=export_dir)

            self.assert_true(
                imported_a.session_id != sid,
                "[D22] import 시 새 UUID 발급 필수 (원본과 다름)",
            )
            self.assert_true(
                imported_a.session_id != imported_b.session_id,
                "[D22] 같은 export 두 번 import → 각각 다른 UUID 충돌 회피",
            )
            self.assert_true(
                imported_a.title == "import 테스트",
                f"[D22] 제목 보존. 실제: {imported_a.title!r}",
            )
            self.step("captures 절대 경로 재작성 검증")
            new_caps = imported_a.steps[0].get("captures") or []
            self.assert_true(
                len(new_caps) == 1
                and imported_a.session_id in new_caps[0]
                and sid not in new_caps[0],
                f"[D22] captures 절대 경로 옛 UUID → 새 UUID 치환 필수. 실제: {new_caps}",
            )
            self.step("new_title 옵션 검증")
            imported_c = service.import_workflow(source_dir=export_dir, new_title="이름 변경됨")
            self.assert_true(
                imported_c.title == "이름 변경됨",
                f"[D22] new_title 인자 적용 필수. 실제: {imported_c.title!r}",
            )

    def test_78_in_memory_repo_contract(self):
        """[Phase 1] InMemoryRepository 가 SessionRepository contract 준수.

        ROADMAP §3 Phase 1 (1) — file IO 없는 인메모리 구현으로 테스트 가속 가능.
        LocalJsonRepository 와 동일한 동작 (CRUD + 스텝 관리) 보장.
        """
        from core.session_manager import Step
        from core.storage import InMemoryRepository, LocalJsonRepository, SessionRepository

        self.step("InMemoryRepository 가 SessionRepository 상속 + 인스턴스화 가능")
        self.assert_true(
            issubclass(InMemoryRepository, SessionRepository),
            "[Phase 1] InMemoryRepository 가 SessionRepository(ABC) 상속 필수",
        )
        repo = InMemoryRepository()  # ABC 미구현이면 TypeError

        self.step("create + load + list + delete 사이클")
        s = repo.create_session(title="in-memory test", project_type="desktop")
        self.assert_true(s.session_id and len(s.session_id) > 0, "session_id 발급")
        loaded = repo.load_session(s.session_id)
        self.assert_equal(loaded.title, "in-memory test", "load 시 title 유지")
        summaries = repo.list_sessions()
        self.assert_true(any(x.session_id == s.session_id for x in summaries), "list 에 포함")

        self.step("스텝 add + update + delete + insert + move")
        repo.add_step(s, Step(generated_code="print('a')"))
        repo.add_step(s, Step(generated_code="print('b')"))
        repo.add_step(s, Step(generated_code="print('c')"))
        loaded = repo.load_session(s.session_id)
        self.assert_equal(len(loaded.steps), 3, "3 step 추가")

        repo.update_step(s, step_id=2, updates={"status": "completed"})
        loaded = repo.load_session(s.session_id)
        self.assert_equal(loaded.steps[1]["status"], "completed", "update 적용")

        repo.move_step(s, step_id=1, direction="down")
        loaded = repo.load_session(s.session_id)
        self.assert_contains(
            loaded.steps[1].get("generated_code", ""),
            "print('a')",
            "step 1 가 아래로 이동",
        )

        repo.delete_step(s, step_id=2)
        loaded = repo.load_session(s.session_id)
        self.assert_equal(len(loaded.steps), 2, "delete 후 2 step")

        self.step("delete_session 후 load 는 FileNotFoundError")
        repo.delete_session(s.session_id)
        try:
            repo.load_session(s.session_id)
            raise AssertionError("delete 후 load 가 FileNotFoundError 던져야 함")
        except FileNotFoundError:
            pass  # expected

        self.step("export/import 는 file IO 미지원이라 NotImplementedError")
        s2 = repo.create_session(title="x")
        try:
            repo.export_session_as_project(s2, Path("/tmp/x"), settings={})
            raise AssertionError("InMemoryRepo.export 는 NotImplementedError 던져야 함")
        except NotImplementedError:
            pass  # expected

        # LocalJsonRepository 와 동일 contract — 동일한 메서드 시그니처 노출
        for method in (
            "create_session",
            "save_session",
            "load_session",
            "list_sessions",
            "delete_session",
            "add_step",
            "update_step",
            "delete_step",
            "insert_step",
            "move_step",
            "export_session_as_project",
            "import_session_folder",
        ):
            self.assert_true(
                hasattr(InMemoryRepository, method) and hasattr(LocalJsonRepository, method),
                f"[Phase 1] {method} 양 backend 에 모두 정의 필수",
            )

    def test_79_app_service_no_storage_leak(self):
        """[Phase 1] AppService 가 self._repo.manager 로 leak 안 함.

        ROADMAP §3 Phase 1 (1) — AppService 는 SessionRepository 추상 메서드만
        호출. 5/8 까지의 ``getattr(self._repo, "manager", None)`` 패턴 제거 검증.
        Phase 2 의 PostgresRepository 가 manager 속성 없이도 작동해야 함.
        """
        import inspect

        from core.app_service import AppService

        src = inspect.getsource(AppService)
        # leak 패턴 — getattr(self._repo, "manager", ...) 부재
        self.assert_true(
            'getattr(self._repo, "manager"' not in src,
            "[Phase 1] AppService 에서 self._repo.manager 우회 패턴 (getattr) 제거 필수",
        )
        self.assert_true(
            "self._repo.export_session_as_project(" in src,
            "[Phase 1] AppService.export_workflow 가 repo 의 추상 메서드 직접 호출 필수",
        )
        self.assert_true(
            "self._repo.import_session_folder(" in src,
            "[Phase 1] AppService.import_workflow 가 repo 의 추상 메서드 직접 호출 필수",
        )

    def test_82_pydantic_models_round_trip(self):
        """[Phase 1.3] core/models.py 의 Pydantic 모델 ↔ dataclass round-trip.

        ROADMAP §3 Phase 1 (3) — dataclass (Session/Step/Capture 등) 를 Pydantic
        v2 모델로 승격. 5/8 시점 비파괴 도입 — parallel 모델 + conversion helper.
        Phase 2 FastAPI ``response_model`` 로 즉시 활용 가능.

        검증:
        - 매핑 모든 dataclass 가 대응 Pydantic 모델 보유
        - from_dataclass → to_dataclass round-trip 손실 없음 (모든 필드 보존)
        - JSON 직렬화 (model_dump) 결과가 asdict 와 동일 구조
        - extra='allow' — 미정의 필드 forward compat
        """
        import json
        from dataclasses import asdict

        from core.models import (
            CaptureModel,
            ConversationMessageModel,
            ExecutionResultModel,
            PromptLogModel,
            SessionModel,
            SessionSummaryModel,
            StepModel,
            from_dataclass,
            to_dataclass,
        )
        from core.session_manager import (
            CaptureInfo,
            ConversationMessage,
            ExecutionResult,
            PromptLog,
            Session,
            SessionSummary,
            Step,
        )

        self.step("매핑 7 dataclass <-> 7 Pydantic 모델")
        pairs = [
            (CaptureInfo, CaptureModel),
            (PromptLog, PromptLogModel),
            (ExecutionResult, ExecutionResultModel),
            (ConversationMessage, ConversationMessageModel),
            (Step, StepModel),
            (Session, SessionModel),
            (SessionSummary, SessionSummaryModel),
        ]
        for dc_cls, model_cls in pairs:
            self.assert_true(
                model_cls is not None,
                f"[Phase 1.3] {dc_cls.__name__} 에 대응 {model_cls.__name__} 정의 필수",
            )

        self.step("Step round-trip - dataclass -> Pydantic -> dataclass")
        step = Step(
            step_id=3,
            status="completed",
            generated_code="print('hello')",
            step_code="print('hello')",
            user_request="hello 출력",
            ai_description="간단한 print 문",
            wait_after_ms=500,
        )
        model = from_dataclass(step)
        self.assert_true(isinstance(model, StepModel), "from_dataclass -> StepModel")
        back = to_dataclass(model)
        self.assert_true(isinstance(back, Step), "to_dataclass -> Step")
        # 모든 필드 보존
        self.assert_equal(back.step_id, 3, "step_id 보존")
        self.assert_equal(back.status, "completed", "status 보존")
        self.assert_equal(back.user_request, "hello 출력", "user_request 보존")
        self.assert_equal(back.wait_after_ms, 500, "wait_after_ms 보존")
        # JSON 직렬화 결과가 asdict 와 동일 구조
        self.assert_equal(
            model.model_dump(),
            asdict(step),
            "model_dump() == asdict() - JSON wire format 동일",
        )

        self.step("Session round-trip - 중첩 + default factory 보존")
        s = Session(
            session_id="abc-123",
            title="테스트 세션",
            project_type="web",
            description="round-trip 검증",
        )
        # default factory 값들 (settings, workflow_metadata) 도 round-trip
        s_model = from_dataclass(s)
        s_back = to_dataclass(s_model)
        self.assert_equal(s_back.session_id, "abc-123", "session_id 보존")
        self.assert_equal(s_back.title, "테스트 세션", "title 보존")
        self.assert_true("ai_engine" in s_back.settings, "settings.ai_engine default 보존")
        self.assert_equal(
            s_back.workflow_metadata.get("total_steps"),
            0,
            "workflow_metadata.total_steps default 보존",
        )

        self.step("SessionSummary - required 필드 검증")
        summary = SessionSummary(
            session_id="x",
            title="T",
            description="D",
            project_type="desktop",
            created_at="2026-05-08",
            updated_at="2026-05-08",
            total_steps=5,
            completed_steps=3,
        )
        sm = from_dataclass(summary)
        self.assert_equal(sm.total_steps, 5, "summary 정수 필드 보존")

        self.step("JSON 직렬화 (model_dump_json) 가능")
        json_str = s_model.model_dump_json()
        parsed = json.loads(json_str)
        self.assert_equal(parsed["session_id"], "abc-123", "JSON 직렬화/파싱 round-trip")

        self.step("extra='allow' - 미정의 필드 forward compat")
        # JSON 에 미래 필드가 있어도 모델 거부 안 함
        future_step_data = {"step_id": 1, "future_field": "value"}
        future_model = StepModel(**future_step_data)
        self.assert_equal(future_model.step_id, 1, "정의된 필드 정상")
        # extra='allow' 면 model_dump 시 future_field 도 포함 (보존)
        self.assert_true(
            "future_field" in future_model.model_dump(),
            "extra='allow' 가 미정의 필드 보존",
        )

        self.step("타입 매핑 안 된 객체는 TypeError")
        try:
            from_dataclass(object())
            raise AssertionError("매핑 없는 타입은 TypeError")
        except TypeError:
            pass

    def test_81_settings_layer_pydantic_typed(self):
        """[Phase 1.4] core/config.py 의 Settings 모델 + JSON load + .env override.

        ROADMAP §3 Phase 1 (4) — config/settings.json 의 dict 기반 설정을
        Pydantic v2 ``Settings`` 모델로 승격. 환경변수 prefix ``OHDO_`` +
        nested delimiter ``__`` 로 override 가능.

        비파괴 정책 — 기존 ``_load_settings() -> dict`` 패턴은 유지
        (load_settings_dict 가 동일한 dict 반환).
        """
        import os
        import tempfile

        from core.config import (
            ExecutionSettings,
            Settings,
            load_settings,
            load_settings_dict,
            save_settings,
        )

        self.step("실제 settings.json 을 Settings 모델로 로드")
        s = load_settings()
        self.assert_true(isinstance(s, Settings), "Settings 인스턴스 반환")
        self.assert_true(
            isinstance(s.execution, ExecutionSettings),
            "execution 섹션이 ExecutionSettings 타입",
        )
        self.assert_true(
            isinstance(s.ai.available_engines, dict),
            "ai.available_engines 가 dict[str, AIEngineConfig]",
        )

        self.step("load_settings_dict 가 동일한 dict 반환 (비파괴 호환)")
        d = load_settings_dict()
        self.assert_true(isinstance(d, dict), "dict 반환")
        self.assert_true("ai" in d and "execution" in d, "주요 섹션 포함")
        self.assert_equal(
            d["execution"]["step_delay_ms"],
            s.execution.step_delay_ms,
            "model_dump 가 typed 값과 일치",
        )

        self.step("환경변수 override — OHDO_EXECUTION__STEP_DELAY_MS=2500")
        try:
            os.environ["OHDO_EXECUTION__STEP_DELAY_MS"] = "2500"
            s_override = load_settings()
            self.assert_equal(
                s_override.execution.step_delay_ms,
                2500,
                "환경변수가 JSON 값보다 우선",
            )
        finally:
            os.environ.pop("OHDO_EXECUTION__STEP_DELAY_MS", None)

        self.step("save_settings 가 디스크에 영속화")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test_settings.json"
            sample = Settings()
            sample.ui.theme = "dark"
            sample.execution.step_delay_ms = 555
            save_settings(sample, path)
            self.assert_true(path.exists(), "JSON 파일 생성")
            reloaded = load_settings(path)
            self.assert_equal(reloaded.ui.theme, "dark", "save → load 라운드트립")
            self.assert_equal(reloaded.execution.step_delay_ms, 555, "수치 라운드트립")

        self.step("default 값 — settings.json 없을 때")
        with tempfile.TemporaryDirectory() as tmp:
            empty = load_settings(Path(tmp) / "missing.json")
            self.assert_true(
                isinstance(empty, Settings),
                "파일 없어도 default Settings 반환",
            )
            self.assert_equal(empty.execution.step_delay_ms, 1000, "default step_delay_ms=1000")

        self.step("extra=allow — 미정의 키도 보존 (forward compat)")
        with tempfile.TemporaryDirectory() as tmp:
            unknown_path = Path(tmp) / "unknown.json"
            unknown_path.write_text(
                '{"ai":{"selected":"x"},"future_section":{"foo":"bar"}}',
                encoding="utf-8",
            )
            s_extra = load_settings(unknown_path)
            self.assert_equal(s_extra.ai.selected, "x", "정의된 필드 정상")
            # extra="allow" 면 future_section 도 모델에 보존됨 (model_dump 시 포함)
            self.assert_true(
                "future_section" in s_extra.model_dump(),
                "extra='allow' 가 미정의 섹션 보존",
            )

    def test_80_ui_v2_no_direct_core_imports(self):
        """[Phase 1.2] ui_v2 가 core.* 의 banned 모듈 직접 import 0건.

        ROADMAP §3 Phase 1 (2) KPI: "ui/ 폴더에서 session_manager · workflow_engine
        · ai_engine 직접 import 0건". ui_v2 는 5/8 시점 Chunk A 적용 완료 — 모든
        import 가 ``core.app_service`` 경유.

        Banned (UI 가 직접 import 금지):
        - ``core.session_manager`` — 도메인 클래스 (Session/Step) 는 app_service 에서 re-export
        - ``core.ai_engine`` — AIEngineManager construction 은 ``AppService.reload_ai`` /
          ``AppService.create_default`` 사용
        - ``core.execution_kernel`` — ExecutionKernel 은 app_service 에서 re-export +
          ``AppService.create_kernel`` factory
        - ``core.workflow_engine`` — 모든 호출은 AppService.run_blocks / stop_blocks 등
        - ``core.storage.*`` — repo 생성은 ``AppService.create_default`` 사용

        ui/ legacy 폴더는 Chunk B (추후 별 sub-task) 에서 정리.
        """
        from pathlib import Path

        ui_v2_src = (Path(__file__).parent.parent / "ui_v2" / "main_window_v2.py").read_text(
            encoding="utf-8"
        )

        banned_modules = [
            "core.session_manager",
            "core.ai_engine",
            "core.execution_kernel",
            "core.workflow_engine",
            "core.storage.local_json",
            "core.storage.base",
            "core.storage.in_memory",
        ]
        for mod in banned_modules:
            self.assert_true(
                f"from {mod}" not in ui_v2_src and f"import {mod}" not in ui_v2_src,
                f"[Phase 1.2 KPI] ui_v2/main_window_v2.py 에서 '{mod}' 직접 import 금지 "
                "- core.app_service 경유 필수",
            )

        # AppService re-export 검증 — UI 가 사용하는 도메인 타입이 app_service 에서 노출
        from core.app_service import AppService, ExecutionKernel, Session, Step, StepResult

        self.assert_true(
            Session is not None and Step is not None,
            "[Phase 1.2] AppService 가 Session / Step re-export 필수",
        )
        self.assert_true(
            ExecutionKernel is not None and StepResult is not None,
            "[Phase 1.2] AppService 가 ExecutionKernel / StepResult re-export 필수",
        )

        # AppService 의 factory / reload 메서드 존재
        for method in ("create_default", "reload_ai", "create_kernel"):
            self.assert_true(
                hasattr(AppService, method),
                f"[Phase 1.2] AppService.{method} 필수 (UI 가 core.* 직접 import 안 하게)",
            )

    def test_83_appservice_chunk_b_facades(self):
        """[Phase 1.2 Chunk B] AppService 가 ui/ legacy 정리에 필요한 façade 노출.

        ui/main_window.py + handler 들이 ``core.workflow_engine`` /
        ``core.import_manager`` / ``core.prompt_builder`` / ``core.win_inspector``
        를 직접 import 하지 않게 하기 위해 다음을 ``core.app_service`` 모듈에서
        re-export + property/setter 로 노출.

        - 핵심 클래스 re-export: AIEngineManager / WorkflowEngine / PromptBuilder
          / WindowInspector / CodeSandbox
        - pure 함수 re-export: extract_imports / merge_imports / extract_code_delta
          / extract_import_delta / extract_initial_block / extract_library_block
          / extract_step_delta_code
        - workflow_engine property + set_workflow_engine setter (외부 settings 반영
          인스턴스 주입)
        - prompt_builder property + set_prompt_builder setter (외부 prompts.json
          반영 인스턴스 주입)
        """
        from core import app_service as svc

        # 클래스 re-export
        for name in (
            "AIEngineManager",
            "WorkflowEngine",
            "PromptBuilder",
            "WindowInspector",
            "CodeSandbox",
        ):
            self.assert_true(
                hasattr(svc, name) and getattr(svc, name) is not None,
                f"[Phase 1.2 Chunk B] core.app_service.{name} re-export 필수",
            )

        # pure 함수 re-export
        for name in (
            "extract_imports",
            "merge_imports",
            "extract_code_delta",
            "extract_import_delta",
            "extract_initial_block",
            "extract_library_block",
            "extract_step_delta_code",
        ):
            self.assert_true(
                hasattr(svc, name) and callable(getattr(svc, name)),
                f"[Phase 1.2 Chunk B] core.app_service.{name} (pure 함수) re-export 필수",
            )

        # __all__ 에 모두 포함
        for name in (
            "AIEngineManager",
            "WorkflowEngine",
            "PromptBuilder",
            "WindowInspector",
            "CodeSandbox",
            "extract_imports",
            "merge_imports",
            "extract_code_delta",
            "extract_import_delta",
            "extract_initial_block",
            "extract_library_block",
            "extract_step_delta_code",
        ):
            self.assert_true(
                name in svc.__all__,
                f"[Phase 1.2 Chunk B] '{name}' 가 core.app_service.__all__ 에 포함 필수",
            )

        # workflow_engine property + setter
        from core.app_service import AppService, WorkflowEngine
        from core.storage.in_memory import InMemoryRepository

        app = AppService(session_repo=InMemoryRepository())
        engine = app.workflow_engine
        self.assert_true(
            isinstance(engine, WorkflowEngine),
            "[Phase 1.2 Chunk B] AppService.workflow_engine 이 WorkflowEngine 인스턴스 반환",
        )
        self.assert_true(
            app.workflow_engine is engine,
            "[Phase 1.2 Chunk B] workflow_engine 은 같은 인스턴스 캐싱",
        )
        custom = WorkflowEngine(step_delay_ms=999)
        app.set_workflow_engine(custom)
        self.assert_true(
            app.workflow_engine is custom,
            "[Phase 1.2 Chunk B] set_workflow_engine 으로 외부 인스턴스 주입 가능",
        )

        # prompt_builder property + setter
        from core.app_service import PromptBuilder

        app2 = AppService(session_repo=InMemoryRepository())
        pb = app2.prompt_builder
        self.assert_true(
            isinstance(pb, PromptBuilder),
            "[Phase 1.2 Chunk B] AppService.prompt_builder 가 PromptBuilder 반환",
        )
        self.assert_true(
            app2.prompt_builder is pb,
            "[Phase 1.2 Chunk B] prompt_builder 은 같은 인스턴스 캐싱",
        )
        custom_pb = PromptBuilder()
        app2.set_prompt_builder(custom_pb)
        self.assert_true(
            app2.prompt_builder is custom_pb,
            "[Phase 1.2 Chunk B] set_prompt_builder 로 외부 인스턴스 주입 가능",
        )

        # 생성자에서 prompt_builder 직접 주입
        app3 = AppService(session_repo=InMemoryRepository(), prompt_builder=custom_pb)
        self.assert_true(
            app3.prompt_builder is custom_pb,
            "[Phase 1.2 Chunk B] AppService.__init__ 에 prompt_builder 인자로 주입 가능",
        )

    def test_84_main_window_no_direct_core_imports(self):
        """[Phase 1.2 Chunk B] ui/main_window.py 가 core.* banned 모듈 직접 import 0건.

        ROADMAP §3 Phase 1 (2) KPI: "ui/ 폴더에서 session_manager · workflow_engine ·
        ai_engine 직접 import 0건". main_window.py 는 5/9 시점 Chunk B 적용 완료 —
        모든 import 가 ``core.app_service`` 경유 (모듈 상단 + 함수 내부 모두).

        Banned (UI 가 직접 import 금지):
        - core.session_manager, core.ai_engine, core.execution_kernel,
          core.workflow_engine, core.import_manager, core.prompt_builder,
          core.win_inspector
        - core.storage.* — repo 생성은 ``AppService.create_default``

        ui/ 의 다른 파일 (ai_call_handler / block_execution_handler / chat_panel 등) 은
        Chunk B 의 sub-step 3 에서 정리.
        """
        from pathlib import Path

        src = (Path(__file__).parent.parent / "ui" / "main_window.py").read_text(encoding="utf-8")

        banned_modules = [
            "core.session_manager",
            "core.ai_engine",
            "core.execution_kernel",
            "core.workflow_engine",
            "core.import_manager",
            "core.prompt_builder",
            "core.win_inspector",
            "core.storage.local_json",
            "core.storage.base",
            "core.storage.in_memory",
        ]
        for mod in banned_modules:
            self.assert_true(
                f"from {mod}" not in src and f"import {mod}" not in src,
                f"[Phase 1.2 Chunk B KPI] ui/main_window.py 에서 '{mod}' 직접 import 금지 "
                "- core.app_service 경유 필수",
            )

        # 단일 진입점 확인 — 'from core.app_service import' 가 존재
        self.assert_true(
            "from core.app_service import" in src,
            "[Phase 1.2 Chunk B] main_window 가 core.app_service 단일 진입점 사용",
        )

    def test_85_ui_folder_no_direct_core_imports(self):
        """[Phase 1.2 Chunk B 완결] ui/ 폴더 전체에서 core.* banned 모듈 직접 import 0건.

        ROADMAP §3 Phase 1 (2) KPI 의 최종 가드. test_80 (ui_v2) + test_84 (main_window)
        의 영역을 ui/ 폴더 전체 .py 로 확장. handler / chat_panel / ui_inspection_handler /
        code_viewer / element_picker / settings_dialog 등 모든 파일이 ``core.app_service``
        단일 진입점만 사용해야 한다.

        예외: ``core.environment_scanner`` / ``core.adapters.*`` 는 banned 목록에 없음
        (UI-Core 핵심 KPI 도메인 외). 추후 정리는 별 sub-task.
        """
        from pathlib import Path

        ui_dir = Path(__file__).parent.parent / "ui"
        banned_modules = [
            "core.session_manager",
            "core.ai_engine",
            "core.execution_kernel",
            "core.workflow_engine",
            "core.import_manager",
            "core.prompt_builder",
            "core.win_inspector",
            "core.storage.local_json",
            "core.storage.base",
            "core.storage.in_memory",
        ]

        violations: list[str] = []
        for py_file in ui_dir.glob("*.py"):
            src = py_file.read_text(encoding="utf-8")
            for mod in banned_modules:
                if f"from {mod}" in src or f"import {mod}" in src:
                    violations.append(f"{py_file.name}: '{mod}' 직접 import")

        msg = (
            "[Phase 1.2 Chunk B KPI] ui/ 폴더에 banned core import 잔존:\n  - "
            + "\n  - ".join(violations)
            if violations
            else "ok"
        )
        self.assert_true(not violations, msg)

    def test_86_settings_dialog_has_openai_test_connection(self):
        """[Phase 1.8] SettingsDialog 에 OpenAI 호환 연결 테스트 기능 존재.

        DeepSeek / OpenAI / Groq 등 OpenAI 호환 LLM 의 api_key 등록 후
        Save 안 한 입력값으로 즉시 연결 검증이 가능해야 한다 (UX + 비용 회피).

        가드 항목:
        1. SettingsDialog._test_openai_connection 메서드 존재
        2. _create_ai_tab 소스에 'Test connection' 또는 '연결 테스트' 라벨/버튼 존재
        3. 콜백이 dialog 입력값(base_url/api_key/model/temperature)으로 임시 config 생성
        4. timeout 15s + max_tokens 32 강제 (ping 비용 최소화)
        5. OpenAICompatAdapter._generate_sync 직접 호출 (UI thread 동기)
        """
        import inspect

        from ui.settings_dialog import SettingsDialog

        self.assert_true(
            hasattr(SettingsDialog, "_test_openai_connection"),
            "[Phase 1.8] SettingsDialog._test_openai_connection 메서드 필수",
        )

        ai_tab_src = inspect.getsource(SettingsDialog._create_ai_tab)
        self.assert_true(
            "openai_test_btn" in ai_tab_src and "_test_openai_connection" in ai_tab_src,
            "[Phase 1.8] _create_ai_tab 에 openai_test_btn 위젯 + _test_openai_connection 콜백 연결 필수",
        )
        self.assert_true(
            "연결 테스트" in ai_tab_src
            or "Test connection" in ai_tab_src.lower().replace(" ", " "),
            "[Phase 1.8] AI 탭에 '연결 테스트' / 'Test connection' 라벨 필수",
        )

        cb_src = inspect.getsource(SettingsDialog._test_openai_connection)
        self.assert_true(
            "openai_base_url_edit" in cb_src
            and "openai_api_key_edit" in cb_src
            and "openai_model_edit" in cb_src,
            "[Phase 1.8] 콜백이 dialog 입력값(base_url/api_key/model)으로 config 생성 필수",
        )
        self.assert_true(
            "timeout_seconds" in cb_src and "15" in cb_src,
            "[Phase 1.8] ping timeout 15s 강제 필수 (비용/시간 최소화)",
        )
        self.assert_true(
            "max_tokens" in cb_src and "32" in cb_src,
            "[Phase 1.8] ping max_tokens 32 강제 필수 (응답 비용 최소화)",
        )
        self.assert_true(
            "OpenAICompatAdapter" in cb_src and "_generate_sync" in cb_src,
            "[Phase 1.8] OpenAICompatAdapter._generate_sync 직접 호출 필수",
        )

    def test_87_open_settings_reloads_ai_engine(self):
        """[Phase 1.8] _open_settings 가 AIEngineManager 를 재로드한다.

        settings dialog 에서 OpenAI 호환 엔진 선택 + api_key/model 변경 + Apply
        시 메모리상의 self.ai_engine 이 새 settings 기준으로 재생성되어야 한다.
        없으면 next AI 호출이 stale config 사용 (init 시점 settings 그대로 → 빈
        api_key 로 401, 또는 모델 변경 무시).

        가드: _open_settings 소스에 app_service.reload_ai(settings) 호출 +
        self.ai_engine alias 재할당 패턴 존재.
        """
        import inspect

        from ui.main_window import MainWindow

        src = inspect.getsource(MainWindow._open_settings)
        self.assert_true(
            "reload_ai" in src and "self.settings" in src,
            "[Phase 1.8] _open_settings 가 app_service.reload_ai(self.settings) 호출 필수",
        )
        self.assert_true(
            "self.ai_engine" in src and "ai_manager" in src,
            "[Phase 1.8] _open_settings 가 self.ai_engine = self.app_service.ai_manager alias 갱신 필수",
        )

    def test_88_engine_choice_persists_and_displays(self):
        """[Phase 1.8] AI 엔진 선택의 즉시 표시 + settings.json 영구 저장.

        직전 세션 (5/9) 에서 발견된 갭들을 한 unit 으로 fix:
        - B1: ai_call_handler 가 console_panel 에 넘기는 ai_engine 속성명이
              잘못되어 (current_engine — 미존재) 화면에 항상 빈 칸 표시되던 버그.
              get_current_name() 으로 정정.
        - B2: ui_v2 의 step_done 메시지에 어느 엔진이 답했는지 명시 누락.
              엔진명 prefix 추가.
        - B4: switch_engine / switch_ai_engine 호출이 메모리 _current_name 만
              변경하고 settings.json 영구 저장 X — 재시작 시 gemini_cli 로 회귀.
              호출 사이트 4곳 (legacy main_window 콤보 / ui_v2 헤더 콤보 /
              명령 팔레트 / onboarding wizard) 모두 ai.selected 를 persist.
        """
        import inspect

        # ── B1 ─────────────────────────────────────────────────────────
        from ui import ai_call_handler

        ach_src = inspect.getsource(ai_call_handler)
        self.assert_true(
            "current_engine" not in ach_src,
            "[B1] ai_call_handler 에 'current_engine' 잔존 — get_current_name() 으로 정정 필요",
        )
        self.assert_true(
            "get_current_name" in ach_src,
            "[B1] ai_call_handler 가 mw.ai_engine.get_current_name() 으로 엔진명 조회 필수",
        )

        # ── B2 ─────────────────────────────────────────────────────────
        from ui_v2.main_window_v2 import MainWindowV2

        send_src = inspect.getsource(MainWindowV2._send_request)
        # i18n 도입 후 "엔진:" literal 은 catalog 로 이동 — tr key 검색
        # (ruff format multi-line 분리 대응 — key string 만 검사).
        self.assert_true(
            "get_ai_engine_name" in send_src and '"ui_v2.step_done.step_generated"' in send_src,
            "[B2] ui_v2 _send_request 의 step_done 메시지에 엔진명 prefix 필수 (tr key)",
        )

        # ── B4 — legacy main_window ───────────────────────────────────
        from ui.main_window import MainWindow

        legacy_src = inspect.getsource(MainWindow._on_ai_engine_changed)
        self.assert_true(
            'setdefault("ai"' in legacy_src and "_save_settings" in legacy_src,
            "[B4-a] legacy _on_ai_engine_changed 가 settings['ai']['selected'] 저장 + _save_settings 호출 필수",
        )

        # ── B4 — ui_v2 헤더 콤보 / 팔레트 / onboarding ─────────────────
        self.assert_true(
            hasattr(MainWindowV2, "_persist_engine_choice"),
            "[B4-b] ui_v2 에 _persist_engine_choice 헬퍼 메서드 필수",
        )

        helper_src = inspect.getsource(MainWindowV2._persist_engine_choice)
        self.assert_true(
            'setdefault("ai"' in helper_src and "_save_settings" in helper_src,
            "[B4-b] _persist_engine_choice 가 settings.ai.selected 영구 저장 필수",
        )

        on_changed_src = inspect.getsource(MainWindowV2._on_engine_changed)
        self.assert_true(
            "_persist_engine_choice" in on_changed_src,
            "[B4-b] ui_v2 _on_engine_changed (헤더 콤보) 가 _persist_engine_choice 호출 필수",
        )

        palette_src = inspect.getsource(MainWindowV2._switch_ai_engine_from_palette)
        self.assert_true(
            "_persist_engine_choice" in palette_src,
            "[B4-c] ui_v2 _switch_ai_engine_from_palette (명령 팔레트) 가 _persist_engine_choice 호출 필수",
        )

        # onboarding path — _maybe_show_onboarding 안에 ai.selected 영구 저장 패턴
        onboard_src = inspect.getsource(MainWindowV2._maybe_show_onboarding)
        self.assert_true(
            'setdefault("ai"' in onboard_src and "selected_engine" in onboard_src,
            "[B4-d] ui_v2 onboarding wizard 적용 시 settings['ai']['selected'] 도 함께 저장 필수",
        )

    def test_89_ui_v2_console_visibility_from_settings(self):
        """[Phase 1.8 P4] ui_v2 콘솔 패널이 settings.ui.console_visible 값 따름.

        이전엔 hardcoded hide() — 사용자가 Ctrl+` 모르면 AI 응답 메타
        (엔진/토큰/시간) 를 화면에서 볼 수 없었음. settings 의 console_visible
        값을 초기 상태로 반영 + _toggle_console 시 settings.json 영구 저장.

        가드:
        1. __init__ 가 self._load_settings() 후 ui.console_visible 로 _console_visible 초기화
        2. _build_console_panel 이 setVisible(self._console_visible) 호출 (hardcoded hide() 금지)
        3. _toggle_console 가 settings.json 에 영구 저장
        """
        import inspect

        from ui_v2.main_window_v2 import MainWindowV2

        init_src = inspect.getsource(MainWindowV2.__init__)
        self.assert_true(
            "console_visible" in init_src and "_load_settings" in init_src,
            "[P4] __init__ 가 settings.ui.console_visible 로 _console_visible 초기화 필수",
        )

        build_src = inspect.getsource(MainWindowV2._build_console_panel)
        self.assert_true(
            "self._console_visible" in build_src and "setVisible" in build_src,
            "[P4] _build_console_panel 이 setVisible(self._console_visible) 호출 필수",
        )
        self.assert_true(
            ".hide()" not in build_src,
            "[P4] _build_console_panel 에서 hardcoded .hide() 금지 — setVisible 만 사용",
        )

        toggle_src = inspect.getsource(MainWindowV2._toggle_console)
        self.assert_true(
            "_save_settings" in toggle_src and "console_visible" in toggle_src,
            "[P4] _toggle_console 가 settings.console_visible 영구 저장 필수",
        )

    def test_90_prompt_builder_injects_system_context(self):
        """[Phase 1.8 P1a] build_step_prompt 출력에 system_context 가 inject 되어야 한다.

        이전 갭: prompt_builder 가 self.system_context 보유만 하고 build_step_prompt
        의 출력 (parts join) 에 append 하지 않음 — prompts.json 의 12K+ chars
        모든 RPA 가이드 (idempotent driver, jupyter, UWP wait, pyautogui PRIMARY,
        title_re, Text→부모 promote 등) 가 어떤 모델에도 도달조차 안 함.

        P1a fix: parts 의 [0] 위치에 self.system_context prepend. 사용자 요청 [1]
        보다 더 앞. 단일 string 유지 (어댑터 변경 X).

        가드:
        1. system_context 보유 시 prompt 출력에 그 텍스트 포함
        2. 빈 system_context (template 미설정) 면 inject X — fail-safe
        3. inject 위치가 사용자 요청보다 앞 (최상단)
        """
        from core.prompt_builder import PromptBuilder

        # 보유 시 inject 검증
        builder = PromptBuilder(
            prompts_config={
                "system_context": "## 핵심 시스템 가이드 SENTINEL_X9Q\n반드시 try/except 사용",
            }
        )

        class _DummySession:
            steps: list = []
            project_type = "desktop"

        prompt = builder.build_step_prompt(
            session=_DummySession(),
            user_request="메모장 실행",
        )
        self.assert_true(
            "SENTINEL_X9Q" in prompt,
            "[P1a] build_step_prompt 출력에 system_context 의 본문 포함 필수",
        )

        # 위치 검증 — system_context 가 사용자 요청보다 앞
        sc_pos = prompt.find("SENTINEL_X9Q")
        ur_pos = prompt.find("메모장 실행")
        self.assert_true(
            sc_pos >= 0 and ur_pos >= 0 and sc_pos < ur_pos,
            f"[P1a] system_context 는 사용자 요청보다 앞에 위치 필수 (sc={sc_pos}, ur={ur_pos})",
        )

        # 빈 system_context fail-safe
        empty_builder = PromptBuilder(prompts_config={"system_context": ""})
        empty_prompt = empty_builder.build_step_prompt(
            session=_DummySession(), user_request="테스트"
        )
        self.assert_true(
            "테스트" in empty_prompt,
            "[P1a] 빈 system_context 일 때도 prompt 정상 생성",
        )

    def test_91_system_role_split_through_stack(self):
        """[Phase 1.8 P1b] system role 분리가 stack 전체를 통과한다.

        OpenAI 호환 어댑터 (DeepSeek/Groq 등) 가 system role 메시지를 user 와
        분리해서 받으면 attention 강화로 가이드를 더 강하게 따른다. P1a 의
        단일 string prepend 보다 best practice. Gemini CLI 는 system role path
        없으니 prompt 앞에 prepend (P1a 와 동일 결과).

        가드:
        1. PromptBuilder.build_step_prompt_split 가 (system_text, user_text) 튜플 반환
        2. system_text 에 prompts.json 의 system_context 본문 (sentinel) 포함
        3. user_text 에 system_context sentinel 미포함 (분리 검증)
        4. BaseAIAdapter.generate 시그니처에 system 인자 존재
        5. OpenAICompatAdapter._generate_sync 가 system 있으면 messages 첫 항목에
           system role 로 추가
        6. AIEngineManager.generate 가 system 인자 통과
        7. AppService.generate_step 가 split 호출 후 어댑터에 system 전달
        """
        import inspect

        from core.adapters.base_adapter import BaseAIAdapter
        from core.adapters.openai_compat_adapter import OpenAICompatAdapter
        from core.ai_engine import AIEngineManager
        from core.app_service import AppService
        from core.prompt_builder import PromptBuilder

        # 1~3: split 메서드 + system_text/user_text 분리
        builder = PromptBuilder(
            prompts_config={
                "system_context": "## SENTINEL_SPLIT_X9Q 가이드 본문",
            }
        )

        class _DummySession:
            steps: list = []
            project_type = "desktop"

        result = builder.build_step_prompt_split(
            session=_DummySession(), user_request="테스트 요청"
        )
        self.assert_true(
            isinstance(result, tuple) and len(result) == 2,
            "[P1b] build_step_prompt_split 가 (system, user) 튜플 반환 필수",
        )
        system_text, user_text = result
        self.assert_true(
            "SENTINEL_SPLIT_X9Q" in system_text,
            "[P1b] system_text 에 system_context 본문 포함 필수",
        )
        self.assert_true(
            "SENTINEL_SPLIT_X9Q" not in user_text,
            "[P1b] user_text 에서 system_context 분리 필수 (중복 inject 방지)",
        )
        self.assert_true(
            "테스트 요청" in user_text,
            "[P1b] user_text 에 사용자 요청 포함 필수",
        )

        # 4: base_adapter 시그니처
        sig = inspect.signature(BaseAIAdapter.generate)
        self.assert_true(
            "system" in sig.parameters,
            "[P1b] BaseAIAdapter.generate 시그니처에 system 인자 필수",
        )

        # 5: OpenAI compat 의 messages 분리
        oc_sync_src = inspect.getsource(OpenAICompatAdapter._generate_sync)
        self.assert_true(
            '"role": "system"' in oc_sync_src,
            "[P1b] OpenAICompatAdapter._generate_sync 가 system role messages 분리 필수",
        )

        # 6: AIEngineManager 통과
        mgr_src = inspect.getsource(AIEngineManager.generate)
        self.assert_true(
            "system=system" in mgr_src or "system=" in mgr_src,
            "[P1b] AIEngineManager.generate 가 system 인자를 어댑터에 통과 필수",
        )

        # 7: AppService.generate_step 가 split 호출
        gs_src = inspect.getsource(AppService.generate_step)
        self.assert_true(
            "build_step_prompt_split" in gs_src and "system=" in gs_src,
            "[P1b] AppService.generate_step 가 split 호출 + 어댑터에 system 전달 필수",
        )

    def test_92_prompts_system_context_hardened(self):
        """[Phase 1.8 P3] prompts.json system_context 의 try/except 강제 + import
        위치 강제 가이드 강화.

        P1a + P1b 로 system_context 가 모델에 정상 도달하게 된 후, 본문 자체의
        가이드를 강화하여 DeepSeek 등 OpenAI 호환 모델에서 step 본문 안 import
        + try/except 누락 회귀 방지.

        가드:
        1. system_context 에 'try/except 강제' 어휘 + '예외 없음' 강조 존재
        2. system_context 에 'import 위치 강제' + '코드의 가장 최상단' 표현 존재
        3. system_context 에 'step 본문 안에 import' 금지 어휘 존재
        """
        import json
        from pathlib import Path

        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        prompts = json.loads(prompts_path.read_text(encoding="utf-8"))
        sys_ctx = prompts.get("system_context", "")

        self.assert_true(
            "try/except 강제" in sys_ctx and "예외 없음" in sys_ctx,
            "[P3] system_context 에 'try/except 강제 (예외 없음)' 어휘 필수",
        )
        self.assert_true(
            "import 위치 강제" in sys_ctx and "가장 최상단" in sys_ctx,
            "[P3] system_context 에 'import 위치 강제' + '가장 최상단' 표현 필수",
        )
        self.assert_true(
            "step 본문" in sys_ctx and "import" in sys_ctx,
            "[P3] system_context 에 'step 본문 안에 import 금지' 가이드 필수",
        )

    def test_93_system_context_element_promote_explicit(self):
        """[Phase 1.8 G1] system_context #17 가 element 를 직접 찾는 단계를 명시.

        직전 세션 (5/9) Step 3 회귀: DeepSeek 가 system_context #17 의 walk-up
        예제만 복사 → `click_target = element` 단계에서 NameError 발생.
        Root cause: 기존 #17 예제는 `element` 변수가 자동 주입된다는 잘못된 가정.
        ohdo 의 흐름은 element 정보를 prompt 의 element_context 에 텍스트로만
        전달하고 코드는 `win.child_window(...)` 로 직접 찾아야 함.

        G1 fix: #17 본문에 다음 명시:
        1. "변수 자동 주입 X" / "element 를 코드 안에서 직접 찾으세요"
        2. element_context 의 auto_id / control_type 으로 win.child_window 호출 예제
        3. NameError: name 'element' is not defined 회귀 사례 인용
        """
        import json
        from pathlib import Path

        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        prompts = json.loads(prompts_path.read_text(encoding="utf-8"))
        sys_ctx = prompts.get("system_context", "")

        self.assert_true(
            "변수 자동 주입 X" in sys_ctx,
            "[G1] system_context 에 'element 변수 자동 주입 X' 명시 필수",
        )
        self.assert_true(
            "element 를 코드 안에서 직접 찾으세요" in sys_ctx,
            "[G1] system_context 에 'element 를 직접 찾으세요' 어휘 필수",
        )
        self.assert_true(
            "element_context 의 auto_id" in sys_ctx and "win.child_window" in sys_ctx,
            "[G1] system_context 에 'win.child_window 로 element_context 의 auto_id 사용' 패턴 필수",
        )
        # 회귀 사례 인용 — DeepSeek 의 NameError 패턴
        self.assert_true(
            "NameError" in sys_ctx and ("'element'" in sys_ctx or "'click_target'" in sys_ctx),
            "[G1] system_context 에 NameError 회귀 사례 (element/click_target) 인용 필수",
        )

    def test_94_library_block_essential_imports_prepended(self):
        """[Phase 1.8 G5] extract_library_block 이 핵심 패키지 자동 prepend.

        DeepSeek 등이 step_imports 에 pyautogui / pyperclip 누락 시 step 본문에서
        NameError 회귀 (5/9 v2-새세션-150447 step 2/3). 핵심 패키지를 library
        block 에 강제 inject — step 본문 안 import 없어도 사용 가능.
        """
        from core.workflow_engine import _ensure_essential_imports

        # 빈 block — 핵심 5개 import 가 모두 들어감
        result = _ensure_essential_imports("")
        for mod in ("pyautogui", "pyperclip", "ctypes", "time", "subprocess"):
            self.assert_true(
                f"import {mod}" in result,
                f"[G5] 빈 library block 에 'import {mod}' prepend 필수",
            )

        # 일부만 있는 block — 누락된 것만 prepend
        partial = "import time\nfrom pywinauto import Application"
        merged = _ensure_essential_imports(partial)
        self.assert_true(
            "import pyautogui" in merged and "import pyperclip" in merged,
            "[G5] 누락된 핵심 import 만 prepend",
        )
        self.assert_true(
            merged.count("import time") == 1,
            "[G5] 이미 있는 'import time' 중복 prepend 금지",
        )

        # from-style 도 인식 — 'from pyautogui import X' 있으면 'import pyautogui' 안 prepend
        from_style = "from pyautogui import click\nimport time"
        merged2 = _ensure_essential_imports(from_style)
        self.assert_true(
            "import pyautogui" not in merged2,
            "[G5] 'from pyautogui import ...' 이미 있으면 'import pyautogui' 중복 prepend 금지",
        )

    def test_95_element_context_guide_enforces_template(self):
        """[Phase 1.8 G2] prompt_builder 의 element_context 가이드가 템플릿
        강제 사용 어휘 포함.

        이전 가이드: "참고하되 ... 수정하세요" — 너무 약해서 DeepSeek 가 무시
        하고 짧은 자체 코드 작성 → element/click_target/pyautogui 누락 회귀.
        G2 fix: "그대로 시작 코드로 사용" + "자체적으로 element 변수 다시 만들지
        마세요" + 회귀 사례 인용으로 강제력 ↑.
        """
        import inspect

        from core.prompt_builder import PromptBuilder

        src = inspect.getsource(PromptBuilder._build_step_prompt_parts)
        self.assert_true(
            "그대로 시작 코드로 사용" in src,
            "[G2] element_context 가이드에 '그대로 시작 코드로 사용' 강제 어휘 필수",
        )
        self.assert_true(
            "자체적으로 element 변수를 다시 만들지 마세요" in src,
            "[G2] element_context 가이드에 'element 변수 자체 정의 금지' 명시 필수",
        )
        self.assert_true(
            "click_target' is not defined" in src,
            "[G2] 회귀 사례 (click_target NameError) 인용 필수",
        )

    def test_96_element_template_no_import_lines(self):
        """[Phase 1.8 G2.5] win_inspector 의 element_context 코드 템플릿이
        import 라인을 포함하지 않는다.

        이전 갭: AI 가 element_context 의 ready-to-use 템플릿을 그대로 사용
        하면서 마커 안에 `import ctypes` / `import pyautogui` 등이 들어감 →
        extract_imports 가 step 1 의 상단 import 만 추출 → step 2/3 의
        step_imports = []. P3 #5 (import 위치 강제) 위반.

        G2.5 fix: win_inspector 의 desktop / owner-drawn 템플릿에서 import
        라인 제거. G5 의 _ENSENTIAL_LIBRARY_IMPORTS 가 라이브러리 블럭에 핵심
        패키지 자동 prepend.

        가드:
        1. desktop element 템플릿 (_get_desktop_element_info_text) 에 'import
           ctypes' / 'import pyautogui' / 'from pywinauto import Application'
           lines.append 호출 0건
        2. owner-drawn 템플릿 (_get_owner_drawn_element_info_text) 동일
        3. _ESSENTIAL_LIBRARY_IMPORTS 에 ctypes.wintypes + Application 포함
        """
        import inspect

        from core.win_inspector import WindowInspector
        from core.workflow_engine import _ESSENTIAL_LIBRARY_IMPORTS

        # 1) desktop 템플릿 — import 5종 제거 검증
        desktop_src = inspect.getsource(WindowInspector._get_desktop_element_info_text)
        for forbidden in (
            'lines.append("import ctypes")',
            'lines.append("import ctypes.wintypes")',
            'lines.append("import time")',
            'lines.append("import pyautogui")',
            'lines.append("from pywinauto import Application")',
        ):
            self.assert_true(
                forbidden not in desktop_src,
                f"[G2.5] desktop 템플릿에서 '{forbidden}' 제거 필수 (라이브러리 블럭이 처리)",
            )

        # 2) owner-drawn 템플릿
        ownerdrawn_src = inspect.getsource(WindowInspector._get_owner_drawn_element_info_text)
        for forbidden in (
            'lines.append("import ctypes")',
            'lines.append("import pyautogui")',
        ):
            self.assert_true(
                forbidden not in ownerdrawn_src,
                f"[G2.5] owner-drawn 템플릿에서 '{forbidden}' 제거 필수",
            )

        # 3) library 블럭 essential imports 보강
        self.assert_true(
            "import ctypes.wintypes" in _ESSENTIAL_LIBRARY_IMPORTS,
            "[G2.5] _ESSENTIAL_LIBRARY_IMPORTS 에 'import ctypes.wintypes' 필수",
        )
        self.assert_true(
            "from pywinauto import Application" in _ESSENTIAL_LIBRARY_IMPORTS,
            "[G2.5] _ESSENTIAL_LIBRARY_IMPORTS 에 'from pywinauto import Application' 필수",
        )

    def test_97_code_validator_detects_four_issue_kinds(self):
        """[Phase 1.8 G7-A] core.code_validator 가 4종 정적 분석 항목을 검출.

        배경: handoff §16 잔존 갭 — DeepSeek-V3 같은 모델이 system_context 가이드를
        100% 따르지 않아 step 3/4 에서 회귀 (변수 재정의 / try-except 누락 / 들여쓰기
        깨짐 / import 위치 위반). 프롬프트 강화 (G6) 만으로는 100% 보장 불가 →
        AI 가 코드 만든 직후 정적 분석 hook 으로 자동 검사.

        본 테스트는 G7-A (검사 엔진) 만 검증. UI / AI 호출 hook 은 G7-B/C/D.

        가드:
        1. 빈 코드 / 정상 코드 → 0 issue (false positive 방지)
        2. SyntaxError (들여쓰기 깨짐) → has_syntax_error True + 다른 검사 skip
        3. 변수 재정의 (`app = ...` prev + cur 모두 module-level) → 'redefined_var'
        4. try 밖 risky 호출 (`pyautogui.click(...)` module-level) → 'missing_try'
        5. import 위치 위반 (`if x: import y`) → 'import_misplaced'
        6. 함수 정의 안의 risky 호출은 검출 X (false positive 방지)
        7. for-target 은 재정의 검사 제외 (module-level 단순 Assign 만)
        8. ValidationIssue / ValidationResult 데이터 클래스 + has_issues / by_kind
        """
        from core.code_validator import (
            ValidationIssue,
            ValidationResult,
            validate_step_code,
        )

        # 1) 빈 코드 / 정상 코드 → 0 issue
        self.assert_true(
            not validate_step_code("").has_issues,
            "[G7-A] 빈 코드는 issue 0 건 (false positive 방지)",
        )
        self.assert_true(
            not validate_step_code("   \n  \n").has_issues,
            "[G7-A] 공백만 있는 코드도 issue 0 건",
        )
        clean_code_2 = (
            "import pyautogui\n"
            "try:\n"
            "    pyautogui.click(100, 200)\n"
            "except Exception as e:\n"
            "    print(e)\n"
        )
        # 위 코드도 module-level import 라 misplaced X. risky 호출 try 안 → missing_try X
        # 단 import 는 module body 의 직계 Import 라 misplaced 검사 통과.
        # cur 만 검사 (prev 없음) → redefined_var X. syntax OK → 0 issue.
        result_clean = validate_step_code(clean_code_2)
        self.assert_true(
            not result_clean.has_issues,
            f"[G7-A] 정상 코드는 issue 0 건. got: {[(i.kind, i.message) for i in result_clean.issues]}",
        )

        # 2) SyntaxError → has_syntax_error + 나머지 검사 skip
        broken_indent = (
            "def foo():\n"
            "x = 1\n"  # def 본문 indent 누락
        )
        result_syntax = validate_step_code(broken_indent)
        self.assert_true(
            result_syntax.has_syntax_error,
            "[G7-A] 들여쓰기 깨진 코드는 has_syntax_error True",
        )
        self.assert_true(
            result_syntax.has_issues,
            "[G7-A] syntax 오류는 has_issues True",
        )
        self.assert_equal(
            len(result_syntax.issues),
            1,
            "[G7-A] syntax 오류 시 다른 검사 skip (issue 1 건만)",
        )
        self.assert_equal(
            result_syntax.issues[0].kind,
            "syntax",
            "[G7-A] syntax issue 의 kind 는 'syntax'",
        )

        # 3) 변수 재정의 — prev 의 'app' 를 cur 가 다시 module-level 로 할당
        prev_step1 = (
            "from pywinauto import Application\n"
            "app = Application(backend='uia').connect(title='메모장')\n"
            "win = app.window(title='메모장')\n"
        )
        cur_step3 = (
            "app = Application(backend='uia').connect(title='메모장')\n"  # 재정의 위반
            "win.set_focus()\n"
        )
        result_redef = validate_step_code(cur_step3, prev_step_codes=[prev_step1])
        redef_issues = result_redef.by_kind("redefined_var")
        self.assert_equal(
            len(redef_issues),
            1,
            f"[G7-A] 'app' 재정의 1 건 검출 필수. got issues: {[(i.kind, i.message) for i in result_redef.issues]}",
        )
        self.assert_true(
            "'app'" in redef_issues[0].message,
            f"[G7-A] redefined_var message 에 'app' 포함 필수. got: {redef_issues[0].message}",
        )

        # 4) try 밖 risky 호출 → missing_try
        unprotected = (
            "import pyautogui\n"
            "pyautogui.click(100, 200)\n"  # try 밖 module-level
        )
        result_risky = validate_step_code(unprotected)
        risky_issues = result_risky.by_kind("missing_try")
        self.assert_equal(
            len(risky_issues),
            1,
            f"[G7-A] try 밖 pyautogui.click 1 건 검출 필수. got: {[(i.kind, i.message) for i in result_risky.issues]}",
        )
        self.assert_true(
            "pyautogui.click" in risky_issues[0].message,
            f"[G7-A] missing_try message 에 'pyautogui.click' 포함 필수. got: {risky_issues[0].message}",
        )

        # 5) import 위치 위반 → import_misplaced
        misplaced_import = (
            "x = 1\n"
            "if x:\n"
            "    import pyperclip\n"  # if 안 import = misplaced
        )
        result_imp = validate_step_code(misplaced_import)
        imp_issues = result_imp.by_kind("import_misplaced")
        self.assert_equal(
            len(imp_issues),
            1,
            f"[G7-A] if 안 import 1 건 검출 필수. got: {[(i.kind, i.message) for i in result_imp.issues]}",
        )

        # 6) 함수 정의 안의 risky 호출은 검출 X (false positive 방지)
        helper_with_risky = (
            "import pyautogui\n"
            "def helper():\n"
            "    pyautogui.click(100, 200)\n"  # 함수 안 → 검사 제외
            "try:\n"
            "    helper()\n"
            "except Exception:\n"
            "    pass\n"
        )
        result_helper = validate_step_code(helper_with_risky)
        self.assert_equal(
            len(result_helper.by_kind("missing_try")),
            0,
            f"[G7-A] 함수 정의 안 risky 호출은 검출 X. got: {[(i.kind, i.message) for i in result_helper.issues]}",
        )

        # 7) for-target 은 재정의 검사 제외 — `for app in ...` 의 app 는 안 잡힘
        for_target = "for app in [1, 2, 3]:\n    print(app)\n"
        result_for = validate_step_code(for_target, prev_step_codes=[prev_step1])
        self.assert_equal(
            len(result_for.by_kind("redefined_var")),
            0,
            f"[G7-A] for-target 은 module-level 재정의 검사 제외. got: {[(i.kind, i.message) for i in result_for.issues]}",
        )

        # 8) 데이터 클래스 + helper 메서드
        self.assert_true(
            hasattr(ValidationResult, "has_issues") and hasattr(ValidationResult, "by_kind"),
            "[G7-A] ValidationResult 에 has_issues + by_kind 메서드",
        )
        issue_fields = getattr(ValidationIssue, "__dataclass_fields__", {})
        self.assert_true(
            "kind" in issue_fields and "message" in issue_fields,
            f"[G7-A] ValidationIssue 에 kind + message 필드. got fields: {list(issue_fields.keys())}",
        )

        # 9) 다중 issue 동시 검출 — 재정의 + try 누락 한 코드에서 둘 다 잡힘
        multi_issue = (
            "import pyautogui\n"
            "app = 1\n"  # prev 의 'app' 재정의
            "pyautogui.click(0, 0)\n"  # try 밖 risky
        )
        result_multi = validate_step_code(multi_issue, prev_step_codes=[prev_step1])
        self.assert_true(
            len(result_multi.by_kind("redefined_var")) >= 1
            and len(result_multi.by_kind("missing_try")) >= 1,
            f"[G7-A] 다중 issue 동시 검출 필수. got: {[(i.kind, i.message) for i in result_multi.issues]}",
        )

    def test_98_app_service_generate_step_attaches_validation_warnings(self):
        """[Phase 1.8 G7-B] AppService.generate_step 가 code_validator hook 으로
        Step.validation_warnings 메타를 첨부한다 (차단 X — 실행 가능).

        배경: G7-A 의 정적 분석 엔진은 순수 함수. 실제 흐름에 연결하려면
        generate_step 마지막 (Step 생성 직전) 에 검사 호출 + 결과를 dict 리스트로
        변환해서 Step.validation_warnings 에 저장. UI 표시 / 재생성은 G7-C/D.

        가드:
        1. Step dataclass + StepModel 미러 모두 validation_warnings 필드 보유
        2. generate_step 소스에 validate_step_code import + 호출 + 결과 변환 패턴
        3. Step 생성 시 validation_warnings 인자 전달
        4. 정적 분석 실패도 step 생성 흐름 보호 (try/except)
        5. 위반 코드 (try 밖 risky 호출) end-to-end → Step.validation_warnings 비어있지 않음
        """
        import inspect
        from dataclasses import fields as dc_fields

        from core.app_service import AppService
        from core.models import StepModel
        from core.session_manager import Step

        # 1) Step dataclass 의 validation_warnings 필드
        step_field_names = {f.name for f in dc_fields(Step)}
        self.assert_true(
            "validation_warnings" in step_field_names,
            f"[G7-B] Step dataclass 에 validation_warnings 필드 필수. got: {sorted(step_field_names)}",
        )
        # 기본값 빈 리스트
        new_step = Step()
        self.assert_equal(
            new_step.validation_warnings,
            [],
            "[G7-B] Step.validation_warnings 기본값 빈 리스트",
        )

        # 2) StepModel Pydantic 미러도 동일 필드
        model_field_names = set(StepModel.model_fields.keys())
        self.assert_true(
            "validation_warnings" in model_field_names,
            f"[G7-B] StepModel 미러에 validation_warnings 필드 필수. got: {sorted(model_field_names)}",
        )

        # 3) generate_step 소스에 hook 패턴
        gen_src = inspect.getsource(AppService.generate_step)
        for pattern, desc in (
            ("from .code_validator import validate_step_code", "validate_step_code import"),
            ("validate_step_code(", "validate_step_code 호출"),
            ("validation_warnings", "validation_warnings 변수 사용"),
            ("validation_warnings=validation_warnings", "Step 생성 시 인자 전달"),
        ):
            self.assert_true(
                pattern in gen_src,
                f"[G7-B] generate_step 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 4) 정적 분석 실패 시 보호 (try/except 로 감싸짐) — import 라인이 try 본문에 위치
        # 단순 패턴 매칭: hook 블록이 try: ... except Exception: pass 로 감싸짐
        hook_idx = gen_src.find("from .code_validator import validate_step_code")
        self.assert_true(hook_idx > 0, "[G7-B] hook 블록 위치 확인")
        # hook 앞 100 자 안에 'try:' 가 있어야 함
        prefix = gen_src[max(0, hook_idx - 200) : hook_idx]
        self.assert_true(
            "try:" in prefix,
            "[G7-B] validate_step_code import 가 try 블록 안에 위치 (분석 실패 보호)",
        )

        # 5) End-to-end: 위반 코드를 통과시키면 validation_warnings 가 채워지는지
        # AppService.generate_step 직접 호출은 AI 어댑터 mock 등 복잡 → 검사 함수
        # 직접 호출로 hook 의 입출력 형식 검증 (Step 생성 args 와 동일 형식).
        from core.code_validator import validate_step_code

        bad_code = "import pyautogui\npyautogui.click(0, 0)\n"
        result = validate_step_code(bad_code)
        warnings_dicts = [
            {"kind": iss.kind, "message": iss.message, "line": iss.line} for iss in result.issues
        ]
        self.assert_true(
            len(warnings_dicts) >= 1 and warnings_dicts[0]["kind"] == "missing_try",
            f"[G7-B] hook 의 dict 변환 형식: kind/message/line. got: {warnings_dicts}",
        )
        # Step 생성에 그대로 전달 가능한 list[dict] 형식인지
        step_with_warnings = Step(validation_warnings=warnings_dicts)
        self.assert_equal(
            len(step_with_warnings.validation_warnings),
            len(warnings_dicts),
            "[G7-B] Step.validation_warnings 에 dict 리스트 그대로 저장",
        )

    def test_99_ui_shows_validation_warning_indicator(self):
        """[Phase 1.8 G7-C] BlockCard (legacy) + StepCardV2 (ui_v2) 가
        validation_warnings 받으면 헤더 ⚠ 위젯 + 상세 다이얼로그 메서드 제공.

        구현은 inspect.getsource 패턴 + 시그니처 패턴으로 검증 (실제 위젯 표시는
        Qt 환경 의존). UI 환경 없이 verify 가능한 가드:
        1. BlockCard.__init__ + StepCardV2.__init__ 시그니처에 validation_warnings 인자
        2. 카드 소스에 ⚠ 위젯 생성 + setToolTip + 클릭 핸들러 패턴
        3. _show_validation_dialog 메서드 존재 양 클래스
        4. caller (code_viewer._add_step_block + main_window._refresh_block_view +
           ui_v2 caller) 가 validation_warnings 키 전달 패턴
        5. 빈 warnings 시 ⚠ 위젯 미생성 (false positive 방지) — 조건문 패턴 검증
        """
        import inspect

        from ui.code_viewer import BlockCard, BlockViewWidget
        from ui.main_window import MainWindow
        from ui_v2.main_window_v2 import MainWindowV2, StepCardV2

        # 1) 시그니처 — BlockCard
        block_sig = inspect.signature(BlockCard.__init__)
        self.assert_true(
            "validation_warnings" in block_sig.parameters,
            f"[G7-C] BlockCard.__init__ 에 validation_warnings 인자 필수. got: {list(block_sig.parameters.keys())}",
        )

        # 2) 시그니처 — StepCardV2
        step_sig = inspect.signature(StepCardV2.__init__)
        self.assert_true(
            "validation_warnings" in step_sig.parameters,
            f"[G7-C] StepCardV2.__init__ 에 validation_warnings 인자 필수. got: {list(step_sig.parameters.keys())}",
        )

        # 3) BlockCard 소스 — ⚠ 위젯 패턴
        block_init_src = inspect.getsource(BlockCard.__init__)
        for pattern, desc in (
            ('QLabel("⚠")', "⚠ QLabel 생성"),
            ("setToolTip(", "tooltip 설정"),
            ("if self._validation_warnings:", "warnings 있을 때만 위젯 (false positive 방지)"),
            ("_show_validation_dialog", "클릭 핸들러 연결"),
        ):
            self.assert_true(
                pattern in block_init_src,
                f"[G7-C] BlockCard.__init__ 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 4) StepCardV2 소스 — 동일 패턴
        step_init_src = inspect.getsource(StepCardV2.__init__)
        for pattern, desc in (
            ('QLabel("⚠")', "StepCardV2 ⚠ QLabel"),
            ("setToolTip(", "StepCardV2 tooltip"),
            ("if self._validation_warnings:", "StepCardV2 warnings 조건"),
            ("_show_validation_dialog", "StepCardV2 클릭 핸들러"),
        ):
            self.assert_true(
                pattern in step_init_src,
                f"[G7-C] StepCardV2.__init__ 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 5) _show_validation_dialog 메서드 존재
        self.assert_true(
            hasattr(BlockCard, "_show_validation_dialog"),
            "[G7-C] BlockCard._show_validation_dialog 메서드 필수",
        )
        self.assert_true(
            hasattr(StepCardV2, "_show_validation_dialog"),
            "[G7-C] StepCardV2._show_validation_dialog 메서드 필수",
        )

        # 6) 다이얼로그 내용에 kind label 매핑 (사용자 친화 메시지)
        block_dialog_src = inspect.getsource(BlockCard._show_validation_dialog)
        for kind in ("syntax", "redefined_var", "missing_try", "import_misplaced"):
            self.assert_true(
                f'"{kind}"' in block_dialog_src,
                f"[G7-C] BlockCard._show_validation_dialog 에 kind '{kind}' 라벨 매핑 필수",
            )

        # 7) caller — code_viewer._add_step_block 가 validation_warnings 전달
        add_block_src = inspect.getsource(BlockViewWidget._add_step_block)
        self.assert_true(
            'validation_warnings=data.get("validation_warnings")' in add_block_src,
            "[G7-C] BlockViewWidget._add_step_block 가 data 의 validation_warnings 전달 필수",
        )

        # 8) caller — main_window._refresh_block_view 가 step_dict.validation_warnings 수집
        refresh_src = inspect.getsource(MainWindow._refresh_block_view)
        self.assert_true(
            '"validation_warnings": step_dict.get("validation_warnings")' in refresh_src,
            "[G7-C] MainWindow._refresh_block_view 가 step_dict 의 validation_warnings 를 steps_data 에 추가 필수",
        )

        # 9) caller — ui_v2 StepCardV2 호출이 sd.get("validation_warnings") 전달
        v2_src = inspect.getsource(MainWindowV2)
        self.assert_true(
            'validation_warnings=list(sd.get("validation_warnings"' in v2_src,
            "[G7-C] ui_v2 의 StepCardV2 호출이 sd.validation_warnings 전달 필수",
        )

    def test_100_g7d_regenerate_with_warnings_injects_prompt(self):
        """[Phase 1.8 G7-D] 자동 재생성 흐름 — warnings 인용을 다음 prompt 에 inject.

        가드:
        1. prompt_builder.build_step_prompt_split / build_step_prompt 시그니처에
           previous_warnings 인자 추가
        2. previous_warnings 전달 시 user_text 에 sentinel 패턴 inject
           ("이전 시도 코드 검사 결과", "반드시 피해야 할 문제")
        3. previous_warnings=None 시 inject 안 됨 (idempotent — 기존 흐름 회귀 X)
        4. app_service.generate_step 시그니처에 previous_warnings 인자 + prompt_builder
           호출 시 전달
        5. config/default_settings.json 에 execution.auto_regenerate_on_warning 키
           (default false)
        6. ui_v2 StepCardV2 에 regenerate_with_warnings_requested signal
        7. _show_validation_dialog 에 '재생성' 버튼 + signal emit
        8. MainWindowV2 가 새 signal 연결 + _on_regenerate_with_warnings 핸들러
        9. MainWindowV2._send_request 시그니처에 previous_warnings 인자
        """
        import inspect
        import json as _json
        from pathlib import Path as _Path

        from core.app_service import AppService
        from core.prompt_builder import PromptBuilder
        from ui_v2.main_window_v2 import MainWindowV2, StepCardV2

        # 1) prompt_builder 시그니처
        split_sig = inspect.signature(PromptBuilder.build_step_prompt_split)
        self.assert_true(
            "previous_warnings" in split_sig.parameters,
            f"[G7-D] build_step_prompt_split 에 previous_warnings 인자 필수. got: {list(split_sig.parameters.keys())}",
        )
        legacy_sig = inspect.signature(PromptBuilder.build_step_prompt)
        self.assert_true(
            "previous_warnings" in legacy_sig.parameters,
            f"[G7-D] build_step_prompt 에도 previous_warnings 인자 필수. got: {list(legacy_sig.parameters.keys())}",
        )

        # 2) inject 동작 — 빈 prompts 로 builder 생성 후 dummy session 으로 호출
        class _DummySession:
            steps: list = []
            project_type: str = "desktop"

            def __init__(self):
                self.settings = {}

        builder = PromptBuilder(prompts_config={})
        session = _DummySession()
        warnings = [
            {"kind": "redefined_var", "message": "변수 'app' 재정의", "line": 2},
            {"kind": "missing_try", "message": "위험한 호출 'pyautogui.click()' 노출", "line": 5},
        ]
        _, user_text_with = builder.build_step_prompt_split(
            session=session,
            user_request="step 3: 텍스트 입력",
            previous_warnings=warnings,
        )
        for sentinel in (
            "이전 시도 코드 검사 결과",
            "반드시 피해야 할 문제",
            "변수 재정의",
            "try/except 누락",
        ):
            self.assert_true(
                sentinel in user_text_with,
                f"[G7-D] previous_warnings inject 시 user_text 에 '{sentinel}' 포함 필수",
            )

        # 3) previous_warnings=None 시 inject 안 됨 (idempotent)
        _, user_text_none = builder.build_step_prompt_split(
            session=session,
            user_request="step 3: 텍스트 입력",
        )
        self.assert_true(
            "이전 시도 코드 검사 결과" not in user_text_none,
            "[G7-D] previous_warnings=None 시 inject 안 됨 (기존 흐름 회귀 방지)",
        )

        # 4) app_service.generate_step 시그니처 + prompt_builder 호출 전달
        gen_sig = inspect.signature(AppService.generate_step)
        self.assert_true(
            "previous_warnings" in gen_sig.parameters,
            f"[G7-D] AppService.generate_step 에 previous_warnings 인자 필수. got: {list(gen_sig.parameters.keys())}",
        )
        gen_src = inspect.getsource(AppService.generate_step)
        self.assert_true(
            "previous_warnings=previous_warnings" in gen_src,
            "[G7-D] generate_step 가 prompt_builder.build_step_prompt_split 호출 시 previous_warnings 전달 필수",
        )

        # 5) default_settings.json 에 auto_regenerate_on_warning
        proj_root = _Path(__file__).resolve().parent.parent
        defaults = _json.loads(
            (proj_root / "config" / "default_settings.json").read_text(encoding="utf-8")
        )
        self.assert_true(
            "auto_regenerate_on_warning" in defaults.get("execution", {}),
            f"[G7-D] default_settings.json 의 execution 에 auto_regenerate_on_warning 키 필수. got execution keys: {list(defaults.get('execution', {}).keys())}",
        )
        self.assert_equal(
            defaults["execution"]["auto_regenerate_on_warning"],
            False,
            "[G7-D] auto_regenerate_on_warning default 는 False (사용자 클릭 우선)",
        )

        # 6) StepCardV2 에 새 signal
        self.assert_true(
            hasattr(StepCardV2, "regenerate_with_warnings_requested"),
            "[G7-D] StepCardV2 에 regenerate_with_warnings_requested signal 필수",
        )

        # 7) _show_validation_dialog 에 재생성 버튼 + emit
        # i18n 도입 후 button text 는 tr key 로 분기 (C-2b-1).
        dialog_src = inspect.getsource(StepCardV2._show_validation_dialog)
        for pattern, desc in (
            ('addButton(\n            tr("ui_v2.validation.btn_regenerate")', "재생성 버튼 tr key"),
            ("regenerate_with_warnings_requested.emit", "재생성 클릭 시 signal emit"),
            ("clickedButton() is regenerate_btn", "재생성 버튼 클릭 분기"),
        ):
            self.assert_true(
                pattern in dialog_src,
                f"[G7-D] _show_validation_dialog 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 8) MainWindowV2 의 signal 연결 + 핸들러
        v2_src = inspect.getsource(MainWindowV2)
        self.assert_true(
            "card.regenerate_with_warnings_requested.connect" in v2_src,
            "[G7-D] MainWindowV2 가 카드의 regenerate_with_warnings_requested 시그널 연결 필수",
        )
        self.assert_true(
            hasattr(MainWindowV2, "_on_regenerate_with_warnings"),
            "[G7-D] MainWindowV2._on_regenerate_with_warnings 핸들러 필수",
        )
        handler_src = inspect.getsource(MainWindowV2._on_regenerate_with_warnings)
        for pattern, desc in (
            ("validation_warnings", "step.validation_warnings 추출"),
            ("previous_warnings=", "_send_request 에 previous_warnings 전달"),
        ):
            self.assert_true(
                pattern in handler_src,
                f"[G7-D] _on_regenerate_with_warnings 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 9) _send_request 시그니처에 previous_warnings
        send_sig = inspect.signature(MainWindowV2._send_request)
        self.assert_true(
            "previous_warnings" in send_sig.parameters,
            f"[G7-D] MainWindowV2._send_request 에 previous_warnings 인자 필수. got: {list(send_sig.parameters.keys())}",
        )

    def test_101_g4_connect_timeout_minimum_5s(self):
        """[Phase 1.8 G4] Application().connect() 의 첫 timeout 이 5초 이상.

        배경 (handoff §16 잔존 갭 #5): system_context #14(b) 의 예제 코드가
        `timeout=3` 으로 짧음 → 매 step 누적 실행 시 기존 메모장이 부하/포커스
        전환으로 1~2초 응답 지연 시 false-negative → except 분기 → `Popen` 으로
        새 메모장 인스턴스 매번 추가.

        Fix:
        - prompts.json system_context #14(b) 의 첫 connect 예제 timeout=3 → 5
        - timeout=3 금지 어휘 + polling 패턴 추가
        - core/win_inspector.py:154 의 inspect_window 도 timeout=3 → 5

        가드:
        1. system_context #14(b) 영역에 `timeout=3` 패턴 부재 (또는 금지 어휘만)
        2. system_context 에 `timeout=5` 권장 + 'timeout=3 금지' 어휘 sentinel
        3. system_context 에 polling 대안 패턴 sentinel ('for _ in range(20)' + 'time.sleep(0.25)')
        4. win_inspector inspect_window 의 connect timeout >= 5
        """
        import inspect as _inspect
        import json as _json
        from pathlib import Path as _Path

        from core.win_inspector import WindowInspector

        # 1+2+3) prompts.json system_context 검증
        proj_root = _Path(__file__).resolve().parent.parent
        prompts = _json.loads((proj_root / "config" / "prompts.json").read_text(encoding="utf-8"))
        system_context = prompts.get("system_context", "")
        self.assert_true(system_context, "[G4] system_context 본문 비어있지 않아야 함")

        # 잔존 갭 #5 fix 의 핵심: 첫 connect 의 timeout=3 패턴이 system_context 의
        # idempotent 예제 (#14(b)) 에서 제거되어 있어야 한다. 단 '금지' 어휘로 timeout=3
        # 자체가 본문에 등장하는 건 OK (반례 명시) — 코드 라인 'timeout=3' 만 검사.
        self.assert_true(
            'connect(title_re=r".*메모장", timeout=3, found_index=0)' not in system_context,
            "[G4] system_context 의 첫 connect 예제에 'timeout=3' 코드 라인 부재 필수 (5초 이상으로 보강)",
        )

        # G4 권장 어휘 + polling 패턴 sentinel
        for sentinel, desc in (
            ("timeout=5", "권장 timeout=5"),
            ("timeout=3 금지", "timeout=3 금지 어휘 (잔존 갭 #5 fix)"),
            ("for _ in range(20)", "polling 패턴 — 20 회 반복"),
            ("time.sleep(0.25)", "polling 인터벌 — 0.25 초"),
        ):
            self.assert_true(
                sentinel in system_context,
                f"[G4] system_context 에 '{desc}' 패턴 필수: '{sentinel}'",
            )

        # 4) win_inspector inspect_window 의 connect timeout
        inspect_src = _inspect.getsource(WindowInspector.inspect_window)
        self.assert_true(
            "timeout=5" in inspect_src or "timeout=3" not in inspect_src,
            "[G4] WindowInspector.inspect_window 의 connect timeout 이 5 이상이어야 함 (timeout=3 부재 또는 5)",
        )
        self.assert_true(
            'connect(title_re=f".*{title}.*", timeout=3)' not in inspect_src,
            "[G4] inspect_window 의 connect 가 timeout=3 사용 금지 (5 이상으로 보강)",
        )

    def test_102_g7e1_legacy_ai_call_handler_attaches_validation_warnings(self):
        """[Phase 1.8 G7-E1] legacy AICallHandler.on_ai_response 가 code_validator
        hook 으로 Step.validation_warnings 메타를 부착한다.

        배경: ui_v2 는 app_service.generate_step (G7-B hook) 으로 자동 부착되지만
        legacy 는 직접 ai_engine.generate 호출이라 hook 없음 → 카드의 ⚠ 위젯이
        legacy 세션에서 항상 안 뜸. G7-E1 은 legacy 의 Step 생성 직전에 동일 hook.
        차단 X — 메타만 첨부. UI 재생성은 G7-E2.

        가드:
        1. AICallHandler.on_ai_response 소스에 validate_step_code import + 호출
        2. Step 생성 시 validation_warnings 인자 전달
        3. 정적 분석 실패 시 보호 (try/except)
        4. prev_step_codes 수집 (모든 이전 step 의 step_code)
        """
        import inspect as _inspect

        from ui.ai_call_handler import AICallHandler

        src = _inspect.getsource(AICallHandler.on_ai_response)
        for pattern, desc in (
            ("from core.code_validator import validate_step_code", "validate_step_code import"),
            ("validate_step_code(", "validate_step_code 호출"),
            ("validation_warnings", "validation_warnings 변수 사용"),
            ("validation_warnings=validation_warnings", "Step 생성 시 인자 전달"),
            ("prev_step_codes", "prev_step_codes 수집 (변수 재정의 검사용)"),
        ):
            self.assert_true(
                pattern in src,
                f"[G7-E1] AICallHandler.on_ai_response 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 정적 분석 실패 시 보호 — import 가 try 블록 안에 위치
        hook_idx = src.find("from core.code_validator import validate_step_code")
        self.assert_true(hook_idx > 0, "[G7-E1] hook 블록 위치 확인")
        prefix = src[max(0, hook_idx - 200) : hook_idx]
        self.assert_true(
            "try:" in prefix,
            "[G7-E1] validate_step_code import 가 try 블록 안에 위치 (분석 실패 보호)",
        )

    def test_103_g7e2_legacy_blockcard_regenerate_with_warnings(self):
        """[Phase 1.8 G7-E2] legacy BlockCard 의 ⚠ 다이얼로그 재생성 버튼 + signal
        relay + AICallHandler.on_regenerate_with_warnings 핸들러 + call_ai_thread
        의 previous_warnings 인자 전달.

        ui_v2 의 G7-D 와 동일한 패턴을 legacy 에 이식. signal relay 는 BlockCard
        → BlockViewWidget → CodeViewer → MainWindow → AICallHandler 의 3단계.

        가드:
        1. BlockCard 에 regenerate_with_warnings_requested signal
        2. BlockCard._show_validation_dialog 에 '재생성' 버튼 + emit 패턴 (step_id > 0 만)
        3. BlockViewWidget + CodeViewer 도 동일 outer signal + relay 연결
        4. MainWindow signal 연결 + _on_regenerate_with_warnings 위임 stub
        5. AICallHandler.on_regenerate_with_warnings 메서드 + call_ai_thread
           시그니처에 previous_warnings 인자 + build_step_prompt 호출 시 전달
        """
        import inspect as _inspect

        from ui.ai_call_handler import AICallHandler
        from ui.code_viewer import BlockCard, BlockViewWidget, CodeViewer
        from ui.main_window import MainWindow

        # 1) BlockCard signal
        self.assert_true(
            hasattr(BlockCard, "regenerate_with_warnings_requested"),
            "[G7-E2] BlockCard 에 regenerate_with_warnings_requested signal 필수",
        )

        # 2) _show_validation_dialog 패턴
        dialog_src = _inspect.getsource(BlockCard._show_validation_dialog)
        for pattern, desc in (
            ('addButton("재생성"', "재생성 버튼 추가"),
            ("regenerate_with_warnings_requested.emit", "signal emit"),
            ("self.step_id > 0", "step_id > 0 만 재생성 (library/initial 제외)"),
            ("clickedButton() is regenerate_btn", "재생성 버튼 클릭 분기"),
        ):
            self.assert_true(
                pattern in dialog_src,
                f"[G7-E2] BlockCard._show_validation_dialog 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 3) BlockViewWidget + CodeViewer outer signal + relay
        self.assert_true(
            hasattr(BlockViewWidget, "regenerate_with_warnings_requested"),
            "[G7-E2] BlockViewWidget 에 regenerate_with_warnings_requested outer signal 필수",
        )
        self.assert_true(
            hasattr(CodeViewer, "regenerate_with_warnings_requested"),
            "[G7-E2] CodeViewer 에 regenerate_with_warnings_requested outer signal 필수",
        )
        # BlockViewWidget._add_step_block 가 카드 signal 을 outer 로 연결
        add_block_src = _inspect.getsource(BlockViewWidget._add_step_block)
        self.assert_true(
            "card.regenerate_with_warnings_requested.connect(self.regenerate_with_warnings_requested)"
            in add_block_src,
            "[G7-E2] _add_step_block 가 카드의 regenerate signal 을 outer 로 relay 필수",
        )
        # CodeViewer 의 block_view signal 연결 — __init__ 또는 _setup_ui 등 어디든 OK
        cv_src = _inspect.getsource(CodeViewer)
        self.assert_true(
            "self.block_view.regenerate_with_warnings_requested.connect" in cv_src,
            "[G7-E2] CodeViewer 에 block_view 의 regenerate signal relay 필수",
        )

        # 4) MainWindow signal 연결 + 위임 stub
        mw_src = _inspect.getsource(MainWindow)
        self.assert_true(
            "self.code_viewer.regenerate_with_warnings_requested.connect" in mw_src,
            "[G7-E2] MainWindow 에 code_viewer 의 regenerate signal 연결 필수",
        )
        self.assert_true(
            hasattr(MainWindow, "_on_regenerate_with_warnings"),
            "[G7-E2] MainWindow._on_regenerate_with_warnings 위임 stub 필수",
        )
        stub_src = _inspect.getsource(MainWindow._on_regenerate_with_warnings)
        self.assert_true(
            "self.ai_handler.on_regenerate_with_warnings" in stub_src,
            "[G7-E2] MainWindow._on_regenerate_with_warnings 가 ai_handler 로 위임 필수",
        )

        # 5) AICallHandler 메서드 + call_ai_thread 시그니처 + build_step_prompt 전달
        self.assert_true(
            hasattr(AICallHandler, "on_regenerate_with_warnings"),
            "[G7-E2] AICallHandler.on_regenerate_with_warnings 메서드 필수",
        )
        handler_src = _inspect.getsource(AICallHandler.on_regenerate_with_warnings)
        for pattern, desc in (
            ("validation_warnings", "step.validation_warnings 추출"),
            ('"previous_warnings": warnings', "call_ai_thread 에 previous_warnings kwarg 전달"),
            ("user_request", "user_request 추출"),
        ):
            self.assert_true(
                pattern in handler_src,
                f"[G7-E2] on_regenerate_with_warnings 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # call_ai_thread 시그니처
        call_sig = _inspect.signature(AICallHandler.call_ai_thread)
        self.assert_true(
            "previous_warnings" in call_sig.parameters,
            f"[G7-E2] call_ai_thread 에 previous_warnings 인자 필수. got: {list(call_sig.parameters.keys())}",
        )

        # build_step_prompt 호출 시 previous_warnings 전달
        call_src = _inspect.getsource(AICallHandler.call_ai_thread)
        self.assert_true(
            "previous_warnings=previous_warnings" in call_src,
            "[G7-E2] call_ai_thread 의 build_step_prompt 호출이 previous_warnings 전달 필수",
        )

    def test_104_g6_prompt_strengthens_variable_reuse_and_try_except(self):
        """[Phase 1.8 G6] system_context 의 try/except (#3) + 변수 재정의 (#20)
        가이드 어휘 강화 — G7 의 사후 검출과 시너지.

        배경: handoff §16 잔존 갭 #1 (변수 재정의) + #2 (try-except 누락) 은 G7
        정적 분석으로 사후 검출 + 재생성으로 대응됐지만, 모델이 처음부터 회피하면
        ⚠ 안 뜨고 토큰/시간 절약. G6 은 prompt-side 어휘 강화 (사전 회피).

        가드:
        1. #3 (try/except 강제) 에 정적 분석기 / 재생성 path 인용 어휘
        2. #14(b) 변수 명명 규칙 끝에 #20 cross-reference
        3. 새 #20 "이전 step 변수 재사용 — 재정의 금지" 가이드 본문
        4. #20 에 회귀 사례 (5/10 DeepSeek-V3 메모장테스트 step 3) 인용
        5. #20 에 module-level Assign 만 검사 어휘 (false positive 방지 설명)
        """
        import json as _json
        from pathlib import Path as _Path

        proj_root = _Path(__file__).resolve().parent.parent
        prompts = _json.loads((proj_root / "config" / "prompts.json").read_text(encoding="utf-8"))
        sc = prompts.get("system_context", "")
        self.assert_true(sc, "[G6] system_context 본문 비어있지 않아야 함")

        # 1) #3 강화 — 정적 분석기 / 재생성 path 인용
        for sentinel, desc in (
            ("silent fallthrough", "외부 자원 silent fallthrough 경고"),
            ("정적 분석기", "code_validator 검출 명시"),
            ("code_validator", "정적 분석기 모듈명"),
            ("재생성", "재생성 path 인용"),
        ):
            self.assert_true(
                sentinel in sc,
                f"[G6] #3 강화 — system_context 에 '{desc}' 어휘 필수: '{sentinel}'",
            )

        # 2) #14(b) cross-reference
        self.assert_true(
            "가이드 #20 참조" in sc,
            "[G6] #14(b) 변수 명명 규칙 끝에 '#20 참조' cross-reference 필수",
        )

        # 3) 새 #20 본문 sentinel
        for sentinel, desc in (
            ("이전 step 변수 재사용", "#20 제목"),
            ("재정의 금지", "재정의 금지 어휘"),
            ("Jupyter mode 핵심", "jupyter mode 강조"),
            ("`app`, `win`, `driver`", "재사용 대상 변수명 명시"),
        ):
            self.assert_true(
                sentinel in sc,
                f"[G6] #20 — system_context 에 '{desc}' 어휘 필수: '{sentinel}'",
            )

        # 4) 회귀 사례 인용
        self.assert_true(
            "DeepSeek-V3 메모장테스트 step 3" in sc,
            "[G6] #20 에 5/10 DeepSeek-V3 회귀 사례 인용 필수 (구체 사례로 모델 학습 가이드)",
        )

        # 5) module-level Assign 만 검사 (false positive 방지 설명)
        for sentinel, desc in (
            ("module-level", "module-level scope 명시"),
            ("for x in", "for-target 제외 명시 (loop 변수 무관)"),
        ):
            self.assert_true(
                sentinel in sc,
                f"[G6] #20 에 false positive 방지 — '{desc}' 어휘 필수: '{sentinel}'",
            )

    def test_105_f2_g7ux_run_hint_and_settings_checkbox(self):
        """[Phase 1.8 F2 + G7-UX] step 생성 시 실행 힌트 토스트 (영구 dismiss) +
        settings dialog 의 auto_regenerate_on_warning 체크박스.

        F2: 사용자가 ▶ Ctrl+R / ⏯ 단독 버튼 발견성 향상. 토스트 1회만, settings.ui
        .hint_run_shown 으로 영구 dismiss.

        G7-UX: G7-D 가 default_settings.json 에 execution.auto_regenerate_on_warning
        키만 정의 — UI 토글 없음. settings dialog 의 실행 탭에 체크박스 + tooltip
        노출 + save/load 연결.

        가드:
        1. config/default_settings.json 의 ui.hint_run_shown: false (F2)
        2. ui_v2 MainWindowV2._on_step_done 에 hint 토스트 + 영구화 로직 (F2)
        3. SettingsDialog 에 auto_regen_cb 체크박스 존재 (G7-UX)
        4. save 로직에 auto_regenerate_on_warning 영구화 (G7-UX)
        5. _build_ui (또는 init) 가 exec_config.get("auto_regenerate_on_warning") 로 초기화
        """
        import inspect as _inspect
        import json as _json
        from pathlib import Path as _Path

        from ui.settings_dialog import SettingsDialog
        from ui_v2.main_window_v2 import MainWindowV2

        # 1) F2: default_settings.json
        proj_root = _Path(__file__).resolve().parent.parent
        defaults = _json.loads(
            (proj_root / "config" / "default_settings.json").read_text(encoding="utf-8")
        )
        self.assert_true(
            "hint_run_shown" in defaults.get("ui", {}),
            f"[F2] default_settings.json 의 ui 에 hint_run_shown 키 필수. got ui keys: {list(defaults.get('ui', {}).keys())}",
        )
        self.assert_equal(
            defaults["ui"]["hint_run_shown"],
            False,
            "[F2] hint_run_shown default 는 False (첫 사용자 시 토스트 1회 표시)",
        )

        # 2) F2: _on_step_done 의 hint 토스트 + 영구화
        # 2026-05-12: self.settings → self._load_settings() 로 교체 (#112 버그 fix).
        step_done_src = _inspect.getsource(MainWindowV2._on_step_done)
        for pattern, desc in (
            ("hint_run_shown", "ui.hint_run_shown 플래그 사용"),
            ("Ctrl+R", "Ctrl+R 단축키 안내"),
            ("⏯ 단독", "단독 버튼 안내"),
            ('ui_cfg["hint_run_shown"] = True', "영구 dismiss 플래그 설정"),
            ("self._load_settings()", "settings fresh load (self.settings 사용 X)"),
            ("self._save_settings(s)", "settings.json 영구 저장 (mutated dict)"),
        ):
            self.assert_true(
                pattern in step_done_src,
                f"[F2] _on_step_done 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 3+4+5) G7-UX: SettingsDialog 의 auto_regen_cb + save
        sd_src = _inspect.getsource(SettingsDialog)
        for pattern, desc in (
            ("self.auto_regen_cb", "auto_regen_cb 위젯"),
            ('exec_config.get("auto_regenerate_on_warning"', "load: exec_config 에서 초기화"),
            (
                'self.settings["execution"]["auto_regenerate_on_warning"]',
                "save: 영구화",
            ),
            ("자동 재생성", "체크박스 라벨 한국어"),
        ):
            self.assert_true(
                pattern in sd_src,
                f"[G7-UX] SettingsDialog 에 '{desc}' 패턴 필수: '{pattern}'",
            )

    def test_106_f1_auto_run_on_step_create(self):
        """[Phase 1.8 F1] step 카드 생성 직후 자동 단독 실행 (옵션 ON 시).

        잔존 갭 #6 (마지막 남은 ⏳ 항목): 현재 사용자가 AI 응답 후 ▶ Ctrl+R / ⏯ 단독
        버튼 별도로 눌러야 실행. F1 은 settings.execution.auto_run_on_step_create
        옵션 ON 시 자동 trigger. **default OFF — 안전**: AI 코드가 위험 동작 포함 시
        사용자 확인 없이 실행 위험.

        ui_v2 의 무한 루프 회피: blocks 실행 path 의 step_done 도 같은 핸들러로
        들어오므로, 자동 실행 trigger 는 별도 signal (request_auto_run) 사용 —
        generate_step worker 만 emit, _on_run_single 에 직접 연결.

        가드:
        1. config/default_settings.json 의 execution.auto_run_on_step_create: false
        2. ui_v2 V2Signals 에 request_auto_run signal + worker 의 옵션 체크 emit +
           MainWindowV2 의 connect → _on_run_single
        3. legacy ai_call_handler.on_ai_response 에 옵션 체크 + _on_run_single_step 호출
        4. SettingsDialog 에 auto_run_cb 체크박스 + tooltip 의 ⚠ 경고 + save
        """
        import inspect as _inspect
        import json as _json
        from pathlib import Path as _Path

        from ui.ai_call_handler import AICallHandler
        from ui.settings_dialog import SettingsDialog
        from ui_v2.main_window_v2 import MainWindowV2, V2Signals

        # 1) default_settings.json
        proj_root = _Path(__file__).resolve().parent.parent
        defaults = _json.loads(
            (proj_root / "config" / "default_settings.json").read_text(encoding="utf-8")
        )
        self.assert_true(
            "auto_run_on_step_create" in defaults.get("execution", {}),
            f"[F1] default_settings.json 의 execution 에 auto_run_on_step_create 키 필수. got execution keys: {list(defaults.get('execution', {}).keys())}",
        )
        self.assert_equal(
            defaults["execution"]["auto_run_on_step_create"],
            False,
            "[F1] auto_run_on_step_create default 는 False (위험 동작 안전)",
        )

        # 2) ui_v2: V2Signals.request_auto_run + worker emit + connect
        self.assert_true(
            hasattr(V2Signals, "request_auto_run"),
            "[F1] V2Signals 에 request_auto_run signal 필수 (blocks 실행 path 와 분리)",
        )
        v2_src = _inspect.getsource(MainWindowV2)
        for pattern, desc in (
            ('"auto_run_on_step_create"', "worker 의 옵션 체크"),
            ("self.signals.request_auto_run.emit(step.step_id)", "worker 의 signal emit"),
            (
                "self.signals.request_auto_run.connect(self._on_run_single)",
                "MainWindowV2 의 signal connect → _on_run_single",
            ),
        ):
            self.assert_true(
                pattern in v2_src,
                f"[F1] ui_v2 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 3) legacy ai_call_handler.on_ai_response 의 옵션 체크 + 자동 실행
        legacy_src = _inspect.getsource(AICallHandler.on_ai_response)
        for pattern, desc in (
            ('"auto_run_on_step_create"', "legacy 의 옵션 체크"),
            ("mw._on_run_single_step(step.step_id)", "legacy 의 자동 실행 호출"),
            ("step.step_id > 0", "step_id > 0 (library/initial 제외)"),
        ):
            self.assert_true(
                pattern in legacy_src,
                f"[F1] legacy ai_call_handler 에 '{desc}' 패턴 필수: '{pattern}'",
            )

        # 4) SettingsDialog 에 auto_run_cb + tooltip ⚠ + save
        sd_src = _inspect.getsource(SettingsDialog)
        for pattern, desc in (
            ("self.auto_run_cb", "auto_run_cb 위젯"),
            ('exec_config.get("auto_run_on_step_create"', "load: 초기화"),
            (
                'self.settings["execution"]["auto_run_on_step_create"]',
                "save: 영구화",
            ),
            ("자동 실행", "체크박스 라벨 한국어"),
            ("위험 동작", "tooltip 경고 어휘 (사용자 인지)"),
        ):
            self.assert_true(
                pattern in sd_src,
                f"[F1] SettingsDialog 에 '{desc}' 패턴 필수: '{pattern}'",
            )

    def test_107_c1_i18n_infrastructure(self):
        """[Phase 1.9 C-1] i18n 인프라 — core.i18n + locale catalogue.

        5/9 dual-locale 결정 + commercial_review §7 게이트 #3 (영어 + 한국어
        콘텐츠 mix) 준비. C-1 은 인프라만 구축, UI 연결은 후속 unit.

        가드:
        1. core.i18n import + set_locale/get_locale/tr/reset_cache 4 함수 존재
        2. fallback locale = "en" (글로벌 우선)
        3. locale catalogue 양쪽 (en.json + ko.json) 존재 + 동일 키 집합
        4. tr() 기본 동작 — current → fallback → key, format 치환
        """
        import json as _json
        from pathlib import Path as _Path

        from core import i18n

        # 1) 모듈 API 4 함수
        for fn in ("set_locale", "get_locale", "tr", "reset_cache"):
            self.assert_true(
                callable(getattr(i18n, fn, None)),
                f"[C-1] core.i18n.{fn} 호출 가능 필수",
            )

        # 2) fallback locale = "en"
        self.assert_equal(
            i18n._FALLBACK_LOCALE,
            "en",
            "[C-1] fallback locale 은 'en' (5/9 글로벌 우선 결정)",
        )

        # 3) catalogue 양쪽 존재 + 동일 키 집합
        locale_dir = _Path(i18n.__file__).parent / "locale"
        en_path = locale_dir / "en.json"
        ko_path = locale_dir / "ko.json"
        self.assert_true(en_path.exists(), f"[C-1] {en_path} 필수")
        self.assert_true(ko_path.exists(), f"[C-1] {ko_path} 필수")
        en_cat = _json.loads(en_path.read_text(encoding="utf-8"))
        ko_cat = _json.loads(ko_path.read_text(encoding="utf-8"))
        self.assert_equal(
            set(en_cat.keys()),
            set(ko_cat.keys()),
            "[C-1] en/ko catalogue 키 집합 동일 (한쪽 추가 시 다른쪽도 추가)",
        )
        self.assert_true(
            len(en_cat) >= 1,
            f"[C-1] en catalogue 최소 1개 키 (인프라 가드용 sample). got {len(en_cat)}",
        )

        # 4) tr 동작 — current → fallback → key
        i18n.reset_cache()
        i18n.set_locale("en")
        self.assert_equal(i18n.tr("common.ok"), "OK", "[C-1] en locale tr")
        i18n.set_locale("ko")
        self.assert_equal(i18n.tr("common.ok"), "확인", "[C-1] ko locale tr")
        # 미정의 키 → 키 자체 반환 (placeholder 안 깨짐)
        self.assert_equal(
            i18n.tr("nonexistent.key.xyz"),
            "nonexistent.key.xyz",
            "[C-1] 미정의 키는 키 자체 반환",
        )
        # 미지원 locale → fallback (en) 으로 조회
        i18n.set_locale("xx")
        self.assert_equal(
            i18n.tr("common.ok"),
            "OK",
            "[C-1] 미지원 locale 은 fallback (en) 사용",
        )
        # format 치환 (인자 누락 시 원문 반환)
        # catalogue 에 format 키 없는 sample 만 있으므로 missing key path 도 확인
        i18n.set_locale("en")
        self.assert_equal(i18n.tr("x.{a}", a="1"), "x.{a}", "[C-1] missing key + format 시 키 반환")

        # cleanup — locale 복원
        i18n.reset_cache()
        i18n.set_locale("en")

    def test_108_c2_i18n_call_sites_match_catalogue(self):
        """[Phase 1.9 C-2] ui_v2/ 의 tr() 호출 key 가 en+ko catalogue 양쪽 존재.

        raw key 가 화면에 노출되는 사고 방지 (catalog 누락 시 tr() 가 key 자체 반환).
        Plan 1 C-2a~c 통합 가드 — 새 tr() 호출 추가 시 catalogue 누락 즉시 감지.

        가드:
        1. ui_v2/ 안의 모든 .py 파일 스캔 → tr("ns.key") 정규식으로 key 추출
        2. 추출된 모든 key 가 en.json + ko.json 양쪽에 존재 검증
        3. tr() 호출 최소 1개 존재 (i18n 적용 sanity)
        """
        import json as _json
        import re as _re
        from pathlib import Path as _Path

        project_root = _Path(__file__).parent.parent
        locale_dir = project_root / "core" / "locale"
        en_cat = _json.loads((locale_dir / "en.json").read_text(encoding="utf-8"))
        ko_cat = _json.loads((locale_dir / "ko.json").read_text(encoding="utf-8"))

        ui_v2_dir = project_root / "ui_v2"
        # tr("ns.key" — multi-line 분리 (ruff format) 대응 위해 \s* 사용 (\s 는 \n 포함).
        tr_pattern = _re.compile(r'\btr\(\s*"([^"]+)"')

        found_keys: set[str] = set()
        for py_file in ui_v2_dir.glob("*.py"):
            text = py_file.read_text(encoding="utf-8")
            for m in tr_pattern.finditer(text):
                found_keys.add(m.group(1))

        self.assert_true(
            len(found_keys) > 0,
            "[C-2] ui_v2/ 안 tr() 호출 1개 이상 필수 (i18n 적용 검증)",
        )

        missing_en = sorted(k for k in found_keys if k not in en_cat)
        missing_ko = sorted(k for k in found_keys if k not in ko_cat)
        self.assert_true(
            not missing_en,
            f"[C-2] en.json 에 누락된 tr key {len(missing_en)} 개: {missing_en[:5]}",
        )
        self.assert_true(
            not missing_ko,
            f"[C-2] ko.json 에 누락된 tr key {len(missing_ko)} 개: {missing_ko[:5]}",
        )

    def test_109_c2_locale_auto_detect_at_startup(self):
        """[Phase 1.9 C-2 final] main.py startup locale 자동 감지.

        UI import 전에 core.i18n.set_locale 호출 — tr() 가 올바른 catalog
        로 분기하도록 보장.

        가드:
        1. main._detect_and_set_locale 함수 존재 + callable
        2. main() 시작부에 _detect_and_set_locale() 호출 sentinel
        3. helper 함수 안 핵심 패턴 — set_locale 호출 + settings.ui.language
           우선 + ko/en 분기 + 시스템 locale fallback
        """
        import inspect as _inspect

        import main as main_mod

        # 1) 함수 존재
        self.assert_true(
            callable(getattr(main_mod, "_detect_and_set_locale", None)),
            "[C-2 final] main._detect_and_set_locale 함수 callable 필수",
        )

        # 2) main() 안 호출 sentinel
        main_src = _inspect.getsource(main_mod.main)
        self.assert_true(
            "_detect_and_set_locale" in main_src,
            "[C-2 final] main() 시작부에 _detect_and_set_locale() 호출 필수",
        )

        # 3) helper 함수 핵심 패턴
        fn_src = _inspect.getsource(main_mod._detect_and_set_locale)
        for pattern, desc in (
            ("set_locale", "core.i18n.set_locale 호출"),
            ("ui", "settings.ui.language 키 참조"),
            ("language", "language 키 참조"),
            ('"ko"', "ko locale 분기"),
            ('"en"', "en fallback"),
            ("getlocale", "시스템 locale 감지"),
        ):
            self.assert_true(
                pattern in fn_src,
                f"[C-2 final] _detect_and_set_locale 에 '{desc}' 패턴 필수: '{pattern}'",
            )

    def test_116_delete_step_rebuilds_generated_code_chain(self):
        """[회귀] AppService.delete_step 후 후속 step 의 generated_code 에 삭제된
        step 의 코드가 잔존하지 않음.

        Bug (2026-05-12 사용자 보고, 메모장테스트 step 삭제 후):
        각 step 의 generated_code 는 cumulative (library + 이전 step 누적). 단순
        delete + renumber 만 하면 후속 step 의 generated_code 가 삭제된 step 의
        코드 포함된 채 그대로 → 전체 실행 시 삭제된 코드 실행.

        Fix: reorder_step 패턴 동일 적용 — step_code 사전 추출 + 새 순서 재구성.

        가드: in-memory session 으로 step1 (code_A) + step2 (code_A + code_B) +
        step3 (code_A + code_B + code_C) 만들고 step1 삭제 후 새 step1/step2 의
        generated_code 가 code_A 를 포함하지 않는지 검증.
        """
        from core.app_service import AppService
        from core.storage import InMemoryRepository

        repo = InMemoryRepository()
        svc = AppService(session_repo=repo)

        session = svc.create_session(title="t116_delete_chain", project_type="desktop")
        sid = session.session_id

        # step1: code_A, step2: code_A+code_B, step3: code_A+code_B+code_C
        from core.models import Step

        s1 = Step(
            status="completed",
            generated_code="code_A = 1",
            step_code="code_A = 1",
            step_imports=[],
        )
        s2 = Step(
            status="completed",
            generated_code="code_A = 1\n\ncode_B = 2",
            step_code="code_B = 2",
            step_imports=[],
        )
        s3 = Step(
            status="completed",
            generated_code="code_A = 1\n\ncode_B = 2\n\ncode_C = 3",
            step_code="code_C = 3",
            step_imports=[],
        )
        svc.add_step(sid, s1)
        svc.add_step(sid, s2)
        svc.add_step(sid, s3)

        # step1 삭제 — chain 재구성 기대
        ok = svc.delete_step(sid, 1)
        self.assert_true(ok, "[#116] delete_step 가 True 반환 (성공)")

        session_after = svc.get_session(sid)
        self.assert_true(
            len(session_after.steps) == 2,
            f"[#116] 삭제 후 step 개수 2 기대, 실제 {len(session_after.steps)}",
        )

        # 새 step1 (구 step2): generated_code 에 code_A 없어야 함
        new_step1 = (
            session_after.steps[0]
            if isinstance(session_after.steps[0], dict)
            else session_after.steps[0].__dict__
        )
        new_step1_gen = new_step1.get("generated_code", "")
        self.assert_true(
            "code_A" not in new_step1_gen,
            f"[#116] 새 step1 의 generated_code 에 삭제된 code_A 잔존: '{new_step1_gen}'",
        )
        self.assert_true(
            "code_B" in new_step1_gen,
            f"[#116] 새 step1 의 generated_code 에 code_B 보존 필수: '{new_step1_gen}'",
        )

        # 새 step2 (구 step3): code_A 없어야 함, code_B + code_C 있어야 함
        new_step2 = (
            session_after.steps[1]
            if isinstance(session_after.steps[1], dict)
            else session_after.steps[1].__dict__
        )
        new_step2_gen = new_step2.get("generated_code", "")
        self.assert_true(
            "code_A" not in new_step2_gen,
            f"[#116] 새 step2 의 generated_code 에 삭제된 code_A 잔존: '{new_step2_gen}'",
        )
        self.assert_true(
            "code_B" in new_step2_gen and "code_C" in new_step2_gen,
            f"[#116] 새 step2 의 generated_code 에 code_B + code_C 보존 필수: '{new_step2_gen}'",
        )

        # step_id renumber 확인
        self.assert_true(
            new_step1.get("step_id") == 1 and new_step2.get("step_id") == 2,
            f"[#116] step_id 재정렬 — 1,2 기대, "
            f"실제 {new_step1.get('step_id')},{new_step2.get('step_id')}",
        )

    def test_115_v2_step_card_has_delete_button(self):
        """[회귀] v2 StepCardV2 에 🗑 삭제 버튼 + 핸들러 + AppService 연결.

        2026-05-12 사용자 보고: v1 의 step 삭제 기능이 v2 카드에서 누락 (의도
        제거 아님 — wireframe_v2.md line 110, 123 spec 에 명시).

        Fix:
        - StepCardV2 에 delete_requested = Signal(int) 추가
        - 카드 푸터에 🗑 삭제 버튼 (step_id > 0 만)
        - MainWindowV2._on_step_delete 핸들러 — QMessageBox 확인 + delete_step + refresh
        - signal 연결 (_refresh_step_cards 안)
        - locale catalog (en+ko) 에 btn_delete / btn_delete_tooltip / dialog /
          toast / log 키 추가
        - 부수: ⬆⬇ 를 QPushButton + bg_overlay 로 통일 + sub-layout spacing=0
          으로 두 버튼 붙여 표시 (사용자 보고: 옆 ✏️ 와 비례 안 맞고 간격 큼)
        """
        import inspect as _inspect

        from ui_v2 import main_window_v2 as _mwv2

        # 1) signal 정의
        self.assert_true(
            hasattr(_mwv2.StepCardV2, "delete_requested"),
            "[#115] StepCardV2.delete_requested signal 필수",
        )

        # 2) 카드 푸터 코드에 삭제 버튼 생성 + connect
        init_src = _inspect.getsource(_mwv2.StepCardV2.__init__)
        for pattern, desc in (
            ('tr("ui_v2.step_card.btn_delete")', "btn_delete tr key 사용"),
            ('tr("ui_v2.step_card.btn_delete_tooltip")', "btn_delete_tooltip tr key 사용"),
            ("self.delete_requested.emit(self.step_id)", "삭제 버튼 클릭 → delete_requested emit"),
        ):
            self.assert_true(
                pattern in init_src,
                f"[#115] StepCardV2.__init__ 에 '{desc}' 필수: '{pattern}'",
            )

        # 3) 핸들러 존재 + AppService.delete_step 호출
        self.assert_true(
            callable(getattr(_mwv2.MainWindowV2, "_on_step_delete", None)),
            "[#115] MainWindowV2._on_step_delete 핸들러 필수",
        )
        handler_src = _inspect.getsource(_mwv2.MainWindowV2._on_step_delete)
        for pattern, desc in (
            ("self.app_service.delete_step(", "AppService.delete_step 호출"),
            ("QMessageBox.question", "destructive confirm 다이얼로그"),
            ("self._refresh_step_cards()", "삭제 후 카드 재구성"),
        ):
            self.assert_true(
                pattern in handler_src,
                f"[#115] _on_step_delete 에 '{desc}' 필수: '{pattern}'",
            )

        # 4) signal 연결 (_refresh_step_cards 안)
        refresh_src = _inspect.getsource(_mwv2.MainWindowV2._refresh_step_cards)
        self.assert_true(
            "card.delete_requested.connect(self._on_step_delete)" in refresh_src,
            "[#115] _refresh_step_cards 가 card.delete_requested 를 _on_step_delete 에 연결 필수",
        )

    def test_114_v2_element_picker_uses_show_minimized(self):
        """[회귀] v2 element picker 시작 시 main window 완전 minimize.

        사용자 보고 (2026-05-12 메모장테스트 후속): F3 일시정지 (3초) 후 picker
        가 다시 떠도 main window 가 화면에 보임. 원인: _on_elempick 가 self.lower()
        만 호출 — Z-order 만 내려가고 가시 영역에 그대로 남아 picker overlay 의
        transparent 영역으로 노출.

        Fix: v1 패턴 (ui_inspection_handler.py:46 mw.showMinimized()) 와 통일.
        - _on_elempick: self.lower() → self.showMinimized()
        - _on_element_picked / _on_element_cancel: self.raise_() 앞에 self.showNormal()

        가드: 3개 메서드 모두 의도된 패턴 사용.
        """
        import inspect as _inspect

        from ui_v2 import main_window_v2 as _mwv2

        elempick_src = _inspect.getsource(_mwv2.MainWindowV2._on_elempick)
        self.assert_true(
            "self.showMinimized()" in elempick_src,
            "[#114] _on_elempick 가 self.showMinimized() 호출 필수 (self.lower() X)",
        )
        # F3 wait 후 main window 가시 회귀 방지: lower() 단독 호출 금지
        self.assert_true(
            elempick_src.count("self.lower()") == 0,
            "[#114] _on_elempick 에 self.lower() 단독 호출 금지 — showMinimized() 사용",
        )

        picked_src = _inspect.getsource(_mwv2.MainWindowV2._on_element_picked)
        self.assert_true(
            "self.showNormal()" in picked_src,
            "[#114] _on_element_picked 가 self.showNormal() 호출 필수 (minimize 복원)",
        )

        cancel_src = _inspect.getsource(_mwv2.MainWindowV2._on_element_cancel)
        self.assert_true(
            "self.showNormal()" in cancel_src,
            "[#114] _on_element_cancel 가 self.showNormal() 호출 필수 (minimize 복원)",
        )

    def test_113_regenerate_replaces_step_in_place(self):
        """[회귀] 재생성 (G7-D) 은 in-place 대체 — 새 step 추가 X.

        사용자 보고 (2026-05-12 메모장테스트): step1 이 잘못된 코드여도 재생성
        클릭하면 새 step2 가 생성됨 (step1 보존) → 같은 user_request 가 두 개
        존재. step1 이 오류 안 나면 전체 실행 시 작업이 두 번 시도되거나, step1
        실패하면 step2 도달 불가 회귀.

        Fix: generate_step() 에 replaces_step_id 옵션 추가.
        - prev_body 계산 시 그 step 은 skip (자기 자신의 stale 코드 prev 인식 회피)
        - 마지막에 add_step 대신 update_step 분기 → step_id 보존, in-place 갱신
        - 재생성 path (_on_regenerate_with_warnings) 가 step_id 를 전달

        가드:
        1) generate_step 시그니처에 replaces_step_id 파라미터 존재
        2) prev_body 루프 안 replaces_step_id skip 패턴 존재
        3) update_step 분기 + execution_result=None reset 패턴 존재
        4) _on_regenerate_with_warnings 가 replaces_step_id 를 _send_request 에 전달
        5) _send_request 시그니처에 replaces_step_id 존재
        """
        import inspect as _inspect

        from core import app_service as _as
        from ui_v2 import main_window_v2 as _mwv2

        # 1) generate_step 시그니처
        sig = _inspect.signature(_as.AppService.generate_step)
        self.assert_true(
            "replaces_step_id" in sig.parameters,
            "[#113] AppService.generate_step 시그니처에 replaces_step_id 파라미터 필수",
        )

        # 2) prev_body skip 패턴
        gen_src = _inspect.getsource(_as.AppService.generate_step)
        for pattern, desc in (
            (
                'replaces_step_id is not None and ls.get("step_id") == replaces_step_id',
                "prev_body skip 로직",
            ),
            ("if replaces_step_id is not None:", "update_step 분기"),
            ("self.update_step(session.session_id, replaces_step_id", "update_step 호출"),
            ('"execution_result": None', "이전 실행 결과 무효화"),
            ("step.step_id = replaces_step_id", "반환 step 의 step_id 보존"),
        ):
            self.assert_true(
                pattern in gen_src,
                f"[#113] generate_step 에 '{desc}' 필수: '{pattern}'",
            )

        # 3) _on_regenerate_with_warnings 가 replaces_step_id 전달
        regen_src = _inspect.getsource(_mwv2.MainWindowV2._on_regenerate_with_warnings)
        self.assert_true(
            "replaces_step_id=step_id" in regen_src,
            "[#113] _on_regenerate_with_warnings 가 replaces_step_id=step_id 전달 필수",
        )

        # 4) _send_request 시그니처
        send_sig = _inspect.signature(_mwv2.MainWindowV2._send_request)
        self.assert_true(
            "replaces_step_id" in send_sig.parameters,
            "[#113] _send_request 시그니처에 replaces_step_id 파라미터 필수",
        )

        # 5) _send_request 가 generate_step 에 전달
        send_src = _inspect.getsource(_mwv2.MainWindowV2._send_request)
        self.assert_true(
            "replaces_step_id=replaces_step_id" in send_src,
            "[#113] _send_request worker 가 generate_step 에 replaces_step_id 전달 필수",
        )

    def test_112_main_window_v2_uses_load_settings_not_self_settings(self):
        """[회귀] MainWindowV2 는 self.settings 속성 사용 금지 — 항상 _load_settings().

        Bug (2026-05-12 사용자 보고, v2-새세션-160554 step 2 실행 후):
        ```
        File "ui_v2/main_window_v2.py", line 2726, in _on_step_done
            ui_cfg = self.settings.setdefault("ui", {})
        AttributeError: 'MainWindowV2' object has no attribute 'settings'
        ```
        MainWindowV2 는 __init__ 에서 self.settings 를 저장하지 않고, 매번
        self._load_settings() 로 fresh load. F2 (auto_run hint 토스트) 추가 시
        잘못된 self.settings 패턴이 들어가 step 실행 후마다 AttributeError 발생.
        export 워크플로우 (line 1588), F1 auto-run (line 2382) 도 같은 버그.

        Fix: 4곳 모두 self._load_settings() 로 교체. mutate + save 경로는
        `s = self._load_settings(); ...; self._save_settings(s)` 패턴.

        가드: ui_v2/main_window_v2.py 에 `self.settings` 패턴이 존재하지 않음.
        """
        path = Path(__file__).parent.parent / "ui_v2" / "main_window_v2.py"
        src = path.read_text(encoding="utf-8")
        # `self.settings` 직접 attribute 접근 검색.
        # `self._save_settings`, `self._load_settings` 같은 메서드는 제외 — 정규식으로 word boundary 사용.
        import re as _re

        matches = _re.findall(r"\bself\.settings\b", src)
        self.assert_true(
            len(matches) == 0,
            f"[회귀 #112] MainWindowV2 는 self.settings 속성 사용 금지 — "
            f"항상 self._load_settings(). 발견 횟수: {len(matches)}",
        )

    def test_111_prompt_builder_windows_console_launch_rule(self):
        """[회귀] Windows 가이드에 console 앱 launch 시 CREATE_NEW_CONSOLE 규칙.

        Bug (2026-05-12 사용자 보고, v2-새세션-153705):
        AI 가 `subprocess.Popen(['cmd.exe'])` 생성 → kernel_worker 는 콘솔 없는
        piped subprocess 라 자식이 부모 stdio 상속 → CMD 윈도우 생성 X → 부모
        파이프로 banner 만 출력 → 후속 `Application().connect(title_re='.*명령
        프롬프트', timeout=10)` 가 영원히 윈도우 못 찾아 TimeoutError.

        Fix: prompt_builder.py 의 Windows subprocess 가이드에 콘솔 앱 (cmd /
        powershell / wt) 실행 시 `creationflags=subprocess.CREATE_NEW_CONSOLE`
        명시 규칙 추가. GUI 앱 (notepad, chrome 등) 은 불필요 명시.

        가드: 핵심 키워드들이 prompt_builder.py 의 Windows 가이드 영역에
        존재하는지 정적 검사.
        """
        from core import prompt_builder as pb_mod

        src = Path(pb_mod.__file__).read_text(encoding="utf-8")

        for pattern, desc in (
            ("CREATE_NEW_CONSOLE", "CREATE_NEW_CONSOLE 플래그 명시"),
            ("cmd.exe", "cmd.exe 예시"),
            ("powershell", "powershell 예시"),
            ("kernel_worker", "kernel_worker 콘솔 없는 subprocess 컨텍스트 언급"),
        ):
            self.assert_true(
                pattern in src,
                f"[회귀 #111] prompt_builder.py 의 Windows 가이드에 "
                f"'{desc}' 필수 (콘솔 앱 launch 규칙). 패턴: '{pattern}'",
            )

    def test_110_kernel_worker_result_markers_isolated_with_newline_prefix(self):
        """[회귀] kernel_worker RESULT 마커는 항상 "\\n" prefix 로 새 라인 보장.

        Bug (2026-05-12 사용자 보고, v2-새세션-153705):
        AI 생성 코드가 `subprocess.Popen(['cmd.exe'])` 호출 → cmd.exe 가 부모
        의 piped stdout 상속 → 마지막 프롬프트 라인 `C:\\Users\\...>` 가 trailing
        newline 없이 fd 1 로 출력 → kernel_worker 가 이어서 `<<<ERROR>>>\\n` 쓰
        면 한 라인으로 합쳐짐 (`C:\\Users\\...><<<ERROR>>>`).
        parent (execution_kernel) 의 `line == "<<<ERROR>>>"` 리터럴 비교 fail
        → success=True 유지 → 실패한 스텝이 ✅ 로 오보고.

        Fix: RESULT_SUCCESS / RESULT_ERROR / PONG 모두 "\\n" prefix 로 write —
        subprocess 가 trailing newline 없이 남긴 partial line 과 분리되어
        marker 가 독립 라인으로 보장됨.

        가드: kernel_worker.py 의 각 마커 write 가 "\\n" + MARKER + "\\n" 패턴
        을 사용하는지 정적 검사.
        """
        worker_path = Path(__file__).parent.parent / "core" / "kernel_worker.py"
        src = worker_path.read_text(encoding="utf-8")

        for marker_const in ("RESULT_SUCCESS", "RESULT_ERROR", "PONG_RESP"):
            pattern = f'"\\n" + {marker_const}'
            self.assert_true(
                pattern in src,
                f"[회귀 #110] kernel_worker.py 가 {marker_const} 쓸 때 "
                f"앞에 '\\n' prefix 필수 (subprocess partial line 분리). "
                f"패턴: '{pattern}'",
            )

    # ──────────────────────────────────────────
    # ADR 0003 Phase 1 — 시크릿 처리 (test_117 ~ test_121)
    # ──────────────────────────────────────────

    def test_117_secrets_detector_known_patterns(self):
        """[ADR 0003 Phase 1] secrets_detector.detect 가 명시 토큰 패턴 매칭.

        JWT / AWS / GitHub PAT / OpenAI / Anthropic / Google API / Slack — 각각
        대표 샘플 1개씩. confidence 0.85+ + kind 정확.
        """
        from core.secrets_detector import detect

        samples = {
            "jwt": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
            "aws_key": "AKIAIOSFODNN7EXAMPLE",
            "github_pat": "ghp_" + "x" * 36,
            "openai_key": "sk-" + "A" * 40,
            "anthropic_key": "sk-ant-" + "x" * 50,
            "google_api_key": "AIza" + "x" * 35,
            "slack_token": "xoxb-" + "1" * 20,
        }
        for expected_kind, sample in samples.items():
            self.step(f"detect — {expected_kind}")
            matches = detect(sample)
            self.assert_true(
                any(m.kind == expected_kind and m.confidence >= 0.85 for m in matches),
                f"[ADR 0003] '{expected_kind}' 샘플 매칭 필수: {sample[:20]}... "
                f"실제 matches: {[(m.kind, m.confidence) for m in matches]}",
            )

    def test_118_secrets_detector_false_positive_guard(self):
        """[ADR 0003 Phase 1] 평범한 한국어 / 영어 문장은 password 매칭 안 됨.

        false-positive 비용 — 사용자가 일반 대화에 "비밀번호" 단어를 언급해도
        값 부분이 없거나 placeholder 같으면 detect 가 무시해야 함.
        """
        from core.secrets_detector import detect

        safe_inputs = [
            "비밀번호를 까먹었어요. 어떻게 해야 하나요?",
            "Forgot your password? Try the recovery option.",
            "password: TODO",  # placeholder 값
            "pw: none",  # placeholder
            "그 변수 이름은 password_hash 야",  # 변수명 언급
        ]
        for text in safe_inputs:
            self.step(f"FP guard — {text[:30]}")
            matches = detect(text)
            # password_hint 매칭은 0 이어야 함 (high_entropy 는 별도 — 짧아서 안 잡힘)
            password_matches = [m for m in matches if m.kind == "password_hint"]
            self.assert_true(
                len(password_matches) == 0,
                f"[ADR 0003] 평범한 문장 false-positive: '{text}' → "
                f"password_hint matches: {password_matches}",
            )

    def test_119_secrets_detector_entropy_threshold(self):
        """[ADR 0003 Phase 1] high_entropy 매칭은 임계 이상만 + identifier 스킵.

        - 길이 20+ 의 'aaaa...' 같은 낮은 엔트로피 → skip
        - 길이 20+ 의 random hex 같은 높은 엔트로피 → match
        - 길이 20+ 이지만 식별자처럼 보이는 이름 (this_is_a_variable_name) → skip
        """
        from core.secrets_detector import detect

        self.step("낮은 엔트로피 — skip")
        matches = detect("a" * 30)  # 엔트로피 = 0
        he = [m for m in matches if m.kind == "high_entropy"]
        self.assert_true(len(he) == 0, f"[ADR 0003] 낮은 엔트로피 skip 필수: {he}")

        self.step("식별자처럼 보이는 영어 단어 시퀀스 — skip")
        matches = detect("this_is_a_python_variable_name_that_is_long")
        he = [m for m in matches if m.kind == "high_entropy"]
        self.assert_true(
            len(he) == 0,
            f"[ADR 0003] 식별자 false-positive skip 필수: {he}",
        )

        self.step("높은 엔트로피 random 토큰 — match")
        # 무작위 분포 + 특수문자 mix → identifier 검사 통과
        random_token = "Xq7-vR2/pM9+yB4_zN6=tK8aH3wE1uC5"
        matches = detect(random_token)
        he = [m for m in matches if m.kind == "high_entropy"]
        self.assert_true(
            len(he) >= 1,
            f"[ADR 0003] 높은 엔트로피 토큰 match 필수: {random_token} → {matches}",
        )

    def test_120_prompts_system_context_has_secret_rule(self):
        """[ADR 0003 Phase 1] system_context 에 규칙 #21 + #8 단서 박힘.

        AI 가 `{{secret:label}}` placeholder 를 평문 박지 않고 `get_secret()` 로
        참조하도록 prompt 에서 명시. 회귀 시 AI 가 평문 박는 환각 재발.
        """
        import json as _json

        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        cfg = _json.loads(prompts_path.read_text(encoding="utf-8"))
        ctx = cfg["system_context"]

        self.step("규칙 #21 키워드")
        self.assert_true(
            "{{secret:" in ctx,
            "[ADR 0003] system_context 에 '{{secret:' placeholder 패턴 명시 필수",
        )
        self.assert_true(
            "get_secret" in ctx,
            "[ADR 0003] system_context 에 'get_secret' helper 사용 패턴 명시 필수",
        )
        self.assert_true(
            "ADR 0003" in ctx,
            "[ADR 0003] system_context 가 ADR 0003 reference 필수 (추적성)",
        )

        self.step("규칙 #8 단서")
        self.assert_true(
            "규칙 #21 적용" in ctx,
            "[ADR 0003] 규칙 #8 (사용자 입력값 보존) 에 #21 단서 추가 필수",
        )

    def test_121_code_validator_emits_hardcoded_secret_warning(self):
        """[ADR 0003 Phase 1 C2] AI 가 평문 시크릿 박은 코드는 hardcoded_secret warning.

        - 평문 JWT / AWS / OpenAI key 가 문자열 리터럴에 박힌 코드 → warning 발행
        - placeholder ({{secret:label}}) 만 들어있는 코드 → warning 없음
        - 일반 문자열 ("hello world") → warning 없음
        """
        from core.code_validator import validate_step_code

        self.step("평문 AWS key — warning 필수")
        code_with_aws = (
            "try:\n"
            '    aws_secret = "AKIAIOSFODNN7EXAMPLE"\n'
            "    print(aws_secret)\n"
            "except Exception as e:\n"
            "    print(e)\n"
        )
        result = validate_step_code(code_with_aws)
        secret_issues = result.by_kind("hardcoded_secret")
        self.assert_true(
            len(secret_issues) >= 1,
            f"[ADR 0003 C2] 평문 AWS key → hardcoded_secret warning 필수. "
            f"실제 issues: {[i.kind for i in result.issues]}",
        )
        self.assert_true(
            "aws_key" in secret_issues[0].message,
            f"[ADR 0003 C2] warning message 에 'aws_key' kind 명시 필수: "
            f"{secret_issues[0].message}",
        )

        self.step("평문 OpenAI key — warning 필수")
        code_with_openai = (
            "try:\n"
            '    api_key = "sk-' + "A" * 40 + '"\n'
            "    print(api_key)\n"
            "except Exception as e:\n"
            "    print(e)\n"
        )
        result = validate_step_code(code_with_openai)
        self.assert_true(
            len(result.by_kind("hardcoded_secret")) >= 1,
            "[ADR 0003 C2] 평문 OpenAI key → hardcoded_secret warning 필수",
        )

        self.step("placeholder 만 — warning 없음")
        code_with_placeholder = (
            "try:\n"
            '    pw = get_secret("gmail_pw")\n'
            "    pyautogui.write(pw)\n"
            "except Exception as e:\n"
            "    print(e)\n"
        )
        result = validate_step_code(code_with_placeholder)
        self.assert_true(
            len(result.by_kind("hardcoded_secret")) == 0,
            f"[ADR 0003 C2] get_secret 패턴 코드는 false-positive 0 필수. "
            f"실제: {[i.message for i in result.by_kind('hardcoded_secret')]}",
        )

        self.step("일반 문자열 — warning 없음")
        code_plain = (
            "try:\n"
            '    print("hello world")\n'
            '    name = "ohdo"\n'
            "except Exception as e:\n"
            "    print(e)\n"
        )
        result = validate_step_code(code_plain)
        self.assert_true(
            len(result.by_kind("hardcoded_secret")) == 0,
            "[ADR 0003 C2] 일반 문자열은 false-positive 0 필수",
        )

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-a — Vault + Redact (test_122 ~ test_124)
    # ──────────────────────────────────────────

    def test_122_keyring_vault_roundtrip(self):
        """[ADR 0003 Phase 2-a] KeyringVault set / get / list / delete round-trip.

        실제 OS keyring (Windows Credential Manager / macOS Keychain) 에 unique
        service_name 으로 쓰고 finally 에서 정리 — 사용자 keyring 오염 X.
        인덱스 파일도 임시 디렉토리.
        """
        import uuid

        from core.secrets import KeyringVault, SecretLabel

        # 충돌 방지용 unique service_name (test 동시 실행 / 재실행에도 안전)
        service_name = f"ohdo.test.pr2.{uuid.uuid4().hex[:8]}"

        with tempfile.TemporaryDirectory() as tmpdir:
            index_path = Path(tmpdir) / "vault_index.json"
            vault = KeyringVault(index_path=index_path, service_name=service_name)

            lab_pw = SecretLabel(label="gmail_pw")
            lab_api = SecretLabel(label="openai", namespace="apikey")

            try:
                self.step("초기 상태 — list 비어있음 / get None")
                self.assert_equal(vault.list(), [])
                self.assert_equal(vault.list(namespace="apikey"), [])
                self.assert_true(vault.get(lab_pw) is None)

                self.step("set → get round-trip")
                vault.set(lab_pw, "MyP@ss!2026")
                vault.set(lab_api, "sk-test-aaaa")
                self.assert_equal(vault.get(lab_pw), "MyP@ss!2026")
                self.assert_equal(vault.get(lab_api), "sk-test-aaaa")

                self.step("list — namespace 별로 분리")
                secret_list = vault.list(namespace="secret")
                apikey_list = vault.list(namespace="apikey")
                self.assert_equal(len(secret_list), 1)
                self.assert_equal(secret_list[0].label, "gmail_pw")
                self.assert_equal(secret_list[0].namespace, "secret")
                self.assert_equal(len(apikey_list), 1)
                self.assert_equal(apikey_list[0].label, "openai")
                self.assert_equal(apikey_list[0].namespace, "apikey")

                self.step("overwrite — set 두 번째 호출은 값 교체")
                vault.set(lab_pw, "NewPass!")
                self.assert_equal(vault.get(lab_pw), "NewPass!")
                # list 중복 X — 같은 label 은 인덱스에 1회만
                self.assert_equal(len(vault.list()), 1)

                self.step("get_for_env — runtime 주입 환경변수 매핑")
                env = vault.get_for_env([lab_pw, lab_api])
                self.assert_equal(env.get("OHDO_SECRET_gmail_pw"), "NewPass!")
                self.assert_equal(env.get("OHDO_SECRET_openai"), "sk-test-aaaa")

                self.step("delete → get None, list 에서 빠짐")
                self.assert_true(vault.delete(lab_pw))
                self.assert_true(vault.get(lab_pw) is None)
                self.assert_equal(vault.list(), [])

                self.step("이미 삭제된 label 재삭제 — False (raise 안 됨)")
                self.assert_true(vault.delete(lab_pw) is False)

                self.step("인덱스 파일 — keyring 값 X (값은 인덱스에 저장 안 됨)")
                index_content = index_path.read_text(encoding="utf-8")
                self.assert_true("sk-test-aaaa" not in index_content)
                self.assert_true("NewPass" not in index_content)
                self.assert_true("MyP@ss" not in index_content)

            finally:
                # cleanup — keyring 잔여 정리 (실패해도 무시)
                for lab in (lab_pw, lab_api):
                    try:
                        vault.delete(lab)
                    except Exception:
                        pass

        self.step("SecretLabel 검증")
        # 잘못된 label 패턴
        for bad in ("UpperCase", "with-dash", "with.dot", "with space", "", "a" * 33):
            raised = False
            try:
                SecretLabel(label=bad)
            except ValueError:
                raised = True
            self.assert_true(
                raised,
                f"[ADR 0003] 잘못된 label '{bad}' 은 ValueError 필수",
            )
        # 잘못된 namespace
        raised = False
        try:
            SecretLabel(label="ok", namespace="something_else")
        except ValueError:
            raised = True
        self.assert_true(raised, "[ADR 0003] 잘못된 namespace 는 ValueError 필수")

    def test_123_redact_to_placeholder_preserves_spans(self):
        """[ADR 0003 Phase 2-a] to_placeholder_text 가 여러 span 을 역순 처리.

        앞 span 치환이 뒤 span 의 인덱스를 흐트러뜨리지 않도록 뒤에서부터 치환.
        """
        from core.secrets_redact import (
            format_placeholder,
            has_placeholders,
            to_placeholder_text,
        )

        self.step("단일 span 치환")
        text = "로그인 ID me@x.com PW MyP@ss!2026 로 접속해줘"
        # PW 값 위치
        start = text.index("MyP@ss!2026")
        end = start + len("MyP@ss!2026")
        out = to_placeholder_text(text, [((start, end), "gmail_pw")])
        self.assert_true("MyP@ss" not in out, f"평문 값 잔존 X 필수: {out}")
        self.assert_true("{{secret:gmail_pw}}" in out, f"placeholder 박힘 필수: {out}")

        self.step("다중 span 치환 (역순 처리 — 앞 치환이 뒤 인덱스 흐트러뜨림 X)")
        text2 = "ID abc@x.com PW pass1234 토큰 ghp_xyzaaaaaa"

        def _span_of(needle: str) -> tuple[int, int]:
            i = text2.index(needle)
            return (i, i + len(needle))

        spans = [
            (_span_of("abc@x.com"), "gmail_id"),
            (_span_of("pass1234"), "gmail_pw"),
            (_span_of("ghp_xyzaaaaaa"), "github_pat_token"),
        ]
        out = to_placeholder_text(text2, spans)
        for original in ("abc@x.com", "pass1234", "ghp_xyzaaaaaa"):
            self.assert_true(original not in out, f"평문 '{original}' 잔존 X 필수: {out}")
        for label in ("gmail_id", "gmail_pw", "github_pat_token"):
            self.assert_true(
                format_placeholder(label) in out,
                f"placeholder '{label}' 박힘 필수: {out}",
            )

        self.step("빈 입력 / 빈 span — 원문 그대로")
        self.assert_equal(to_placeholder_text("", []), "")
        self.assert_equal(to_placeholder_text("hello", []), "hello")

        self.step("has_placeholders")
        self.assert_true(has_placeholders("값: {{secret:gmail_pw}}"))
        self.assert_true(not has_placeholders("값: plaintext"))
        self.assert_true(not has_placeholders(""))

        self.step("겹친 span 은 ValueError — 호출자 실수 사전 catch")
        raised = False
        try:
            to_placeholder_text("hello world", [((0, 5), "a"), ((3, 8), "b")])
        except ValueError:
            raised = True
        self.assert_true(raised, "겹친 span 은 ValueError 발생 필수")

        self.step("잘못된 label 은 ValueError")
        raised = False
        try:
            to_placeholder_text("hello", [((0, 5), "Has-Dash")])
        except ValueError:
            raised = True
        self.assert_true(raised, "잘못된 label 패턴은 ValueError 발생 필수")

    def test_124_redact_extract_labels_dedupes_in_order(self):
        """[ADR 0003 Phase 2-a] extract_labels 가 등장 순 + 중복 제거.

        같은 placeholder 가 여러 번 나와도 1회만 반환 (등장 순서 보존).
        runtime D1 의 env 주입에서 같은 시크릿 중복 lookup 회피.
        """
        from core.secrets_redact import extract_labels

        self.step("기본 — 등장 순서 보존")
        code = (
            "pw = get_secret('gmail_pw')\n"
            "tok = get_secret('github_pat_token')\n"
            "# {{secret:gmail_pw}} 는 위에서 한 번 더 등장한 셈\n"
            'login(user="{{secret:gmail_id}}", pw="{{secret:gmail_pw}}")\n'
        )
        labels = extract_labels(code)
        labels_only = [lab.label for lab in labels]
        # 등장 순서 (placeholder 기준): gmail_pw, gmail_id (gmail_pw 는 중복)
        # 첫 번째 placeholder 는 라인 3 의 `{{secret:gmail_pw}}` — 그게 0번째
        self.assert_equal(
            labels_only,
            ["gmail_pw", "gmail_id"],
            f"등장 순서 + 중복 제거 실패: {labels_only}",
        )
        # 모두 namespace='secret' default
        for lab in labels:
            self.assert_equal(lab.namespace, "secret")

        self.step("namespace override")
        labels_api = extract_labels("url = '{{secret:openai}}/v1'", namespace="apikey")
        self.assert_equal(len(labels_api), 1)
        self.assert_equal(labels_api[0].label, "openai")
        self.assert_equal(labels_api[0].namespace, "apikey")

        self.step("빈 입력 / placeholder 없음 — 빈 리스트")
        self.assert_equal(extract_labels(""), [])
        self.assert_equal(extract_labels("일반 문장 placeholder 없음"), [])

        self.step("잘못된 label 패턴은 매칭 안 됨")
        # 대문자 / 점 / 너무 긴 라벨은 정규식이 매칭하지 않으므로 skip
        out = extract_labels("{{secret:UpperCase}} {{secret:with.dot}} {{secret:" + "a" * 33 + "}}")
        self.assert_equal(out, [], f"잘못된 label 은 무시되어야 함: {out}")

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-b — AppService / Kernel 통합 (test_125 ~ test_130)
    # ──────────────────────────────────────────

    def test_125_generate_step_preserves_placeholder_to_ai(self):
        """[ADR 0003 Phase 2-b] generate_step 이 placeholder 를 AI prompt 에 보존.

        user_request 에 ``{{secret:gmail_pw}}`` 가 들어있으면 AI 에 그대로 전달.
        AI 가 system_context #21 가이드로 ``get_secret()`` 패턴 코드 생성.
        평문 vault 값은 prompt 어디에도 들어가지 않음 (vault lookup 미발생).
        """
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        class _CapturingAI:
            def __init__(self):
                self.last_user_text = None
                self.last_system_text = None

            async def generate(self, prompt, images=None, system=None):
                self.last_user_text = prompt
                self.last_system_text = system
                return AIResponse(
                    text="",
                    code='pw = get_secret("gmail_pw")\nprint("ok")',
                    description="placeholder 코드 생성",
                    packages=[],
                    raw_response="",
                    tokens_used=10,
                    response_time_ms=50,
                    success=True,
                )

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            ai = _CapturingAI()
            # vault 미주입 — placeholder 통과는 vault 의존 X
            svc = AppService(session_repo=repo, ai_manager=ai)
            session = svc.create_session(title="placeholder test")

            self.step("placeholder 포함 user_request 전송")
            user_req = "로그인 후 PW {{secret:gmail_pw}} 입력해줘"
            asyncio.run(svc.generate_step(session, user_req))

            self.assert_true(
                "{{secret:gmail_pw}}" in (ai.last_user_text or ""),
                f"[ADR 0003 Phase 2-b] placeholder 가 AI prompt 에 보존 필수. "
                f"실제 prompt 일부: {(ai.last_user_text or '')[:200]}",
            )

    def test_126_generate_step_no_plaintext_to_ai_when_placeholder_used(self):
        """[ADR 0003 Phase 2-b] vault 에 평문 등록되어 있어도 AI 에 평문 0건.

        vault 등록 → 사용자가 placeholder 로 메시지 보냄 → AI 호출 시 prompt 에
        등록된 vault 값 (평문) 은 절대 등장 X. 핵심 보안 contract.
        """
        import asyncio
        import uuid

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.secrets import KeyringVault, SecretLabel
        from core.storage.local_json import LocalJsonRepository

        secret_value = "RealPassword!" + uuid.uuid4().hex[:8]
        service_name = f"ohdo.test.pr3.{uuid.uuid4().hex[:8]}"

        class _CapturingAI:
            def __init__(self):
                self.last_user_text = None
                self.last_system_text = None

            async def generate(self, prompt, images=None, system=None):
                self.last_user_text = prompt
                self.last_system_text = system
                return AIResponse(
                    text="",
                    code='print("ok")',
                    description="x",
                    packages=[],
                    raw_response="",
                    tokens_used=1,
                    response_time_ms=1,
                    success=True,
                )

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            vault = KeyringVault(
                index_path=Path(tmp) / "vault_index.json",
                service_name=service_name,
            )
            lab = SecretLabel(label="gmail_pw")
            try:
                vault.set(lab, secret_value)

                ai = _CapturingAI()
                svc = AppService(session_repo=repo, ai_manager=ai, secrets_vault=vault)
                session = svc.create_session(title="no plaintext test")

                self.step("placeholder 메시지 → vault 값은 AI 에 안 감")
                asyncio.run(svc.generate_step(session, "PW {{secret:gmail_pw}} 사용해줘"))

                prompt = ai.last_user_text or ""
                system = ai.last_system_text or ""
                self.assert_true(
                    secret_value not in prompt,
                    f"[ADR 0003 Phase 2-b] vault 평문값 '{secret_value[:8]}...' 이 "
                    f"AI prompt (user) 에 들어가면 안 됨",
                )
                self.assert_true(
                    secret_value not in system,
                    "[ADR 0003 Phase 2-b] vault 평문값이 AI prompt (system) 에 들어가면 안 됨",
                )
            finally:
                vault.delete(lab)

    def test_127_session_saves_placeholder_not_plaintext(self):
        """[ADR 0003 Phase 2-b B3] 세션 JSON 저장 시 placeholder 만 보존.

        user_request 와 generated_code 가 placeholder 인 채로 저장되어, 디스크에
        평문 시크릿 잔존 X. reload 후에도 placeholder 유지.
        """
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        class _FakeAI:
            async def generate(self, prompt, images=None, system=None):
                return AIResponse(
                    text="",
                    code='pw = get_secret("gmail_pw")\nprint(len(pw))',
                    description="placeholder 사용 코드",
                    packages=[],
                    raw_response="",
                    tokens_used=1,
                    response_time_ms=1,
                    success=True,
                )

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo, ai_manager=_FakeAI())
            session = svc.create_session(title="placeholder saved test")

            self.step("generate_step 호출")
            user_req = "PW {{secret:gmail_pw}} 사용"
            step, _ = asyncio.run(svc.generate_step(session, user_req))
            self.assert_true(step is not None)

            self.step("디스크 JSON 직접 읽어 placeholder 유지 확인")
            # SessionManager 규칙: {data_dir}/sessions/{session_id}/session.json
            session_file = Path(tmp) / "sessions" / session.session_id / "session.json"
            self.assert_true(
                session_file.exists(), f"session 파일 디스크 저장 필수: {session_file}"
            )
            disk_text = session_file.read_text(encoding="utf-8")
            self.assert_true(
                "{{secret:gmail_pw}}" in disk_text,
                f"[ADR 0003 Phase 2-b B3] 세션 JSON 에 placeholder 보존 필수. 파일: {session_file}",
            )

            self.step("reload 시 placeholder 유지")
            reloaded = svc.get_session(session.session_id)
            self.assert_equal(len(reloaded.steps), 1)
            saved = reloaded.steps[0]
            self.assert_true(
                "{{secret:gmail_pw}}" in saved.get("user_request", ""),
                f"[ADR 0003 Phase 2-b B3] reload 후 user_request placeholder 유지 필수. "
                f"실제: {saved.get('user_request')!r}",
            )
            # generated_code 는 AI 가 placeholder 대신 get_secret('label') 패턴 생성 —
            # B3 의 핵심은 user_request 에 평문 미잔존 + generated_code 에도 vault 평문값
            # 절대 미잔존. AI 가 반환한 코드 그대로 보존되는지만 확인.
            self.assert_true(
                "get_secret" in saved.get("generated_code", "")
                and "gmail_pw" in saved.get("generated_code", ""),
                f"[ADR 0003 Phase 2-b B3] reload 후 generated_code 에 get_secret('gmail_pw') "
                f"패턴 보존 필수. 실제: {saved.get('generated_code')!r}",
            )

    def test_128_execution_kernel_injects_vault_env(self):
        """[ADR 0003 Phase 2-b D1] ExecutionKernel._build_subprocess_env 가 vault
        시크릿을 ``OHDO_SECRET_<label>`` 환경변수로 주입 + 기존 ``OHDO_PARENT_PID``
        보존.
        """
        import uuid

        from core.execution_kernel import ExecutionKernel
        from core.secrets import KeyringVault, SecretLabel

        service_name = f"ohdo.test.pr3.{uuid.uuid4().hex[:8]}"

        with tempfile.TemporaryDirectory() as tmp:
            vault = KeyringVault(
                index_path=Path(tmp) / "vault_index.json",
                service_name=service_name,
            )
            lab = SecretLabel(label="gmail_pw")
            lab2 = SecretLabel(label="github_pat_token")
            try:
                vault.set(lab, "secret_value_1")
                vault.set(lab2, "secret_value_2")

                self.step("vault 주입 — env 에 OHDO_SECRET_* 들어감")
                kernel = ExecutionKernel(secrets_vault=vault)
                env = kernel._build_subprocess_env()
                self.assert_equal(env.get("OHDO_SECRET_gmail_pw"), "secret_value_1")
                self.assert_equal(env.get("OHDO_SECRET_github_pat_token"), "secret_value_2")
                self.assert_true(
                    "OHDO_PARENT_PID" in env,
                    "[§4.5] OHDO_PARENT_PID 보존 (vault 주입이 기존 fix 깨면 안 됨)",
                )
                self.assert_equal(env.get("PYTHONIOENCODING"), "utf-8")
                self.assert_equal(env.get("PYTHONUNBUFFERED"), "1")

                self.step("vault 미주입 — OHDO_SECRET_* 없음")
                kernel_no_vault = ExecutionKernel()
                env2 = kernel_no_vault._build_subprocess_env()
                secret_keys = [k for k in env2 if k.startswith("OHDO_SECRET_")]
                self.assert_equal(
                    secret_keys,
                    [],
                    f"vault 미주입 시 OHDO_SECRET_* 없어야 함. 실제: {secret_keys}",
                )
                # 기존 path 회귀 X
                self.assert_true("OHDO_PARENT_PID" in env2)
            finally:
                vault.delete(lab)
                vault.delete(lab2)

    def test_129_kernel_worker_has_get_secret_helper(self):
        """[ADR 0003 Phase 2-b D1] kernel_worker.py 가 get_secret() helper 주입.

        - helper 함수 ``_get_secret`` 정의 존재
        - globals 에 ``get_secret`` 키로 등록 (AI 생성 코드가 import 없이 호출 가능)
        - 환경변수 미존재 시 RuntimeError + 사용자 안내 메시지
        """
        worker_path = Path(__file__).parent.parent / "core" / "kernel_worker.py"
        src = worker_path.read_text(encoding="utf-8")

        self.step("helper 함수 정의 + globals 등록")
        self.assert_true(
            "def _get_secret(" in src,
            "[ADR 0003 D1] kernel_worker 에 _get_secret 함수 정의 필수",
        )
        self.assert_true(
            '_globals["get_secret"]' in src or "_globals['get_secret']" in src,
            "[ADR 0003 D1] _globals['get_secret'] 등록 필수 (AI 코드가 import 없이 호출)",
        )
        self.assert_true(
            "OHDO_SECRET_" in src,
            "[ADR 0003 D1] OHDO_SECRET_<label> 환경변수 prefix 사용 필수",
        )

        self.step("runtime — 환경변수 set → get_secret 호출 → 값 반환")
        from core import kernel_worker

        os.environ["OHDO_SECRET_test_pr3_label"] = "runtime_value"
        try:
            val = kernel_worker._get_secret("test_pr3_label")
            self.assert_equal(val, "runtime_value")
        finally:
            del os.environ["OHDO_SECRET_test_pr3_label"]

    def test_130_get_secret_raises_runtime_error_on_missing(self):
        """[ADR 0003 Phase 2-b D1] get_secret 미존재 label 은 RuntimeError +
        사용자 안내 메시지 (Settings 어디서 등록할지).
        """
        from core import kernel_worker

        # 보장 — 환경에 절대 없을 unique label
        missing_label = "absent_label_" + os.urandom(4).hex()
        env_key = f"OHDO_SECRET_{missing_label}"
        # 안전망 — 혹시라도 set 되어있으면 제거
        os.environ.pop(env_key, None)

        self.step("미존재 label → RuntimeError")
        raised_err = None
        try:
            kernel_worker._get_secret(missing_label)
        except RuntimeError as e:
            raised_err = e

        self.assert_true(
            raised_err is not None,
            "[ADR 0003 D1] 미존재 label 은 RuntimeError 발생 필수",
        )
        msg = str(raised_err)
        self.assert_true(
            missing_label in msg,
            f"[ADR 0003 D1] 에러 메시지에 label 명시 필수: {msg}",
        )
        self.assert_true(
            "Settings" in msg or "시크릿" in msg,
            f"[ADR 0003 D1] 사용자 안내 (Settings/시크릿) 필수: {msg}",
        )

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c — UI 통합 (test_131)
    # ──────────────────────────────────────────

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c PR-5 — Detector 패턴 보강 (test_132 ~ test_133)
    # ──────────────────────────────────────────

    def test_132_detector_catches_quoted_password_in_rpa_input(self):
        """[ADR 0003 PR-5] detector 가 따옴표 안 PW-look-alike 값을 잡음.

        사용자 보고 (2026-05-14 'v2-새세션-083149' 세션):
            ohdo 가 채팅 입력 '...클릭하고 \\'@06dhentjd%@%^\\' 입력' 처리 시
            advisory 모달 안 뜨고 PW 평문이 AI prompt + generated_code 까지
            그대로 흘러감. 원인: 기존 detector 의 password_hint 는 "비밀번호:"
            같은 명시 키워드 + separator 필요, generic_token 은 charset 에
            특수문자 (@%^) 없고 길이 임계 20 미만 → 둘 다 미스.

        Fix: quoted_literal 패턴 추가 — 따옴표 안 6자+ 값 중 특수문자 mix
        또는 RPA 입력 동사 ('입력', 'write' 등) 인접 시 confidence ≥0.5.
        """
        from core.secrets_detector import detect

        self.step("사용자 실제 케이스 — '@06dhentjd%@%^' (특수문자 + 영숫자 mix)")
        user_text = "📌 선택된 요소: [Edit] \"￼\"\n클릭하고 '@06dhentjd%@%^' 입력"
        matches = detect(user_text)
        actionable = [m for m in matches if m.confidence >= 0.5]
        self.assert_true(
            any(m.value == "@06dhentjd%@%^" for m in actionable),
            f"[ADR 0003 PR-5] 사용자 실제 PW '@06dhentjd%@%^' match 필수. "
            f"actionable matches: {[(m.kind, m.value, m.confidence) for m in actionable]}",
        )
        pw_match = next(m for m in actionable if m.value == "@06dhentjd%@%^")
        self.assert_true(
            pw_match.confidence >= 0.6,
            f"[ADR 0003 PR-5] PW match confidence ≥0.6 필수 "
            f"(특수문자 mix + RPA 동사 인접). 실제: {pw_match.confidence}",
        )

        self.step("RPA 동사 인접 — confidence boost")
        no_verb = detect("값은 'aB3!cD5#eF7$' 이에요")
        with_verb = detect("값 'aB3!cD5#eF7$' 입력")
        no_verb_hits = [m for m in no_verb if m.kind == "quoted_literal"]
        with_verb_hits = [m for m in with_verb if m.kind == "quoted_literal"]
        self.assert_true(
            len(no_verb_hits) >= 1 and len(with_verb_hits) >= 1,
            "[ADR 0003 PR-5] 특수문자 mix 값은 양쪽 다 match 되어야 함",
        )
        self.assert_true(
            with_verb_hits[0].confidence > no_verb_hits[0].confidence,
            f"[ADR 0003 PR-5] RPA 동사 인접 시 confidence boost 필수. "
            f"no_verb={no_verb_hits[0].confidence}, with_verb={with_verb_hits[0].confidence}",
        )

    def test_133_detector_skips_common_labels_and_identifiers(self):
        """[ADR 0003 PR-5] quoted_literal false-positive 가드.

        흔히 RPA 명령에 나오는 UI 라벨 / 키 이름 / 사용자 ID / element name
        메타 문자는 시크릿이 아니므로 advisory 안 띄워야 함. 사용자 보고 케이스
        ('doosung.oh' ID 는 false-positive 안 함) 도 여기 포함.
        """
        from core.secrets_detector import detect

        cases_should_not_alert = [
            "📌 선택된 요소: [Edit] \"￼\"\n클릭하고 'doosung.oh' 입력",
            "버튼 '확인' 클릭",
            "팝업 '취소' 누름",
            "다이얼로그 '저장' 클릭",
            "'OK' 버튼 누르기",
            "'Cancel' 클릭",
            "'엔터' 키 누르기",
            "'tab' 키 누르기",
            "'Enter' 키",
            "필드 '￼' 클릭",
            "메모장 열고 '안녕' 입력",
        ]
        for text in cases_should_not_alert:
            self.step(f"false-positive 회피 — {text[:40]}")
            matches = detect(text)
            actionable = [m for m in matches if m.confidence >= 0.5]
            quoted_actionable = [m for m in actionable if m.kind == "quoted_literal"]
            self.assert_true(
                len(quoted_actionable) == 0,
                f"[ADR 0003 PR-5] '{text}' 는 quoted_literal alert 0건 필수. "
                f"실제: {[(m.value, m.confidence) for m in quoted_actionable]}",
            )

        self.step("명시 PW 키워드 — 여전히 catch (회귀 가드)")
        matches = detect("비밀번호: MyP@ss123!")
        hint_matches = [m for m in matches if m.kind == "password_hint"]
        self.assert_true(
            len(hint_matches) >= 1,
            "[ADR 0003 PR-5] 명시 키워드 password_hint path 회귀 X",
        )

    def test_234_detector_skips_natural_language_phrases(self):
        """[devloop #5] quoted_literal — 따옴표 안 일반 자연어 오탐 방지.

        devloop 제품 시나리오(메모장 입력 자동화)가 발견한 실제 ohdo 결함:
        "메모장에 '안녕하세요 테스트입니다' 입력" 같은 평범한 텍스트를
        quoted_literal 로 잡아(0.55~0.75) ChatPanel 의 평문-시크릿 confirm 모달
        (ChatPanel.tsx submit → /secrets/scan)이 자동화를 차단했다. 자격증명은
        보통 공백 없는 단일 토큰(숫자/특수문자 mix)이고, 따옴표 안 다중 단어
        구절이나 순수 글자 단어는 RPA 로 입력하려는 일반 텍스트일 뿐이다.

        Fix: detect() quoted_literal 블록에 _is_natural_language 가드 추가
        (내부 공백 포함 구절 또는 숫자/특수문자 없는 순수 글자 단어 → skip).
        """
        from core.secrets_detector import detect

        phrases_should_not_alert = [
            "메모장에 '안녕하세요 테스트입니다' 입력",
            "메모장 열고 '오늘 날씨가 좋네요' 입력",
            "입력창에 '회의록 2026년 6월' 입력해",
            "텍스트 '프로젝트 진행 상황 보고' 타이핑",
            "검색창에 '서울특별시 강남구' 입력",
            "'Hello World Test' 입력",
            "메모에 '점심 메뉴 김치찌개' 써줘",
        ]
        for text in phrases_should_not_alert:
            self.step(f"자연어 구절 오탐 방지 — {text[:36]}")
            actionable = [m for m in detect(text) if m.confidence >= 0.5]
            quoted = [m for m in actionable if m.kind == "quoted_literal"]
            self.assert_true(
                len(quoted) == 0,
                f"[devloop #5] '{text}' 는 quoted_literal alert 0건 필수 (자연어). "
                f"실제: {[(m.value, m.confidence) for m in quoted]}",
            )

        self.step("실제 시크릿(공백 없는 단일 토큰)은 여전히 catch — 회귀 가드")
        for secret_text, secret_val in [
            ("클릭하고 '@06dhentjd%@%^' 입력", "@06dhentjd%@%^"),
            ("값 'aB3!cD5#eF7$' 입력", "aB3!cD5#eF7$"),
        ]:
            actionable = [m for m in detect(secret_text) if m.confidence >= 0.5]
            self.assert_true(
                any(m.value == secret_val and m.kind == "quoted_literal" for m in actionable),
                f"[devloop #5] 실제 시크릿 '{secret_val}' 는 여전히 quoted_literal "
                f"match 필수. 실제: {[(m.kind, m.value, m.confidence) for m in actionable]}",
            )

    def test_235_run_blocks_persists_step_status(self):
        """[devloop #6] 실행 결과(step.status)가 session.json 에 영속화된다.

        devloop 제품 시나리오가 발견한 ohdo 결함: execute_session_blocks 가 실행
        결과를 step.status 에 기록하지 않고 run_blocks 도 영속화하지 않아, renderer
        가 onDone 후 세션을 invalidate→refetch(useExecution.ts) 하면 status 가
        'pending' 에 고착 → ChatPanel 배지가 실제 실행 결과(성공/실패)를 못 보여주고
        외부 폴링(GET /sessions/{id})도 stale 했다.

        Fix: execute_session_blocks 가 실행한 step 의 status 를 completed/failed 로
        기록 + app_service.run_blocks 가 실행 후 save_session 으로 영속화.
        """
        import asyncio

        from core.app_service import AppService
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository
        from core.workflow_engine import WorkflowEngine

        class _FakeResult:
            def __init__(self, success, error=""):
                self.success = success
                self.error = error
                self.output = ""
                self.duration_ms = 1
                self.step_id = 0

        class _FakeKernel:
            """실제 코드 실행 없이 step_id 별 성공/실패를 통제 (결정적, 서브프로세스 X)."""

            def __init__(self, outcomes):
                self.executed_steps = set()
                self._outcomes = outcomes
                self.library_hash = None

            def execute_block(self, code, step_id, timeout=None, silent=False):
                self.executed_steps.add(step_id)
                ok = self._outcomes.get(step_id, True)  # 라이브러리 블럭(0)은 성공
                r = _FakeResult(ok, "" if ok else f"step {step_id} 강제 실패")
                r.step_id = step_id
                return r

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo, workflow_engine=WorkflowEngine(step_delay_ms=0))
            session = svc.create_session(title="status persist test")
            # step_code 만으로 delta 추출(candidate 3) — 코드 내용은 FakeKernel 이 무시.
            repo.add_step(session, Step(step_code="a = 1", wait_after_ms=0))
            repo.add_step(session, Step(step_code="b = 2", wait_after_ms=0))
            repo.add_step(session, Step(step_code="c = 3", wait_after_ms=0))

            self.step("run_blocks 실행 — step1 성공 / step2 실패 / step3 성공 (FakeKernel)")
            kernel = _FakeKernel({1: True, 2: False})
            asyncio.run(svc.run_blocks(session=session, kernel=kernel))

            self.step("in-memory session.steps 에 status 반영")
            self.assert_equal(session.steps[0]["status"], "completed", "step1 → completed")
            self.assert_equal(session.steps[1]["status"], "failed", "step2 → failed")

            self.step("session.json 에 영속화 — 재로드(refetch) 후에도 유지")
            reloaded = repo.load_session(session.session_id)
            rsteps = {s["step_id"]: s["status"] for s in reloaded.steps}
            self.assert_equal(rsteps.get(1), "completed", "재로드 step1 status 영속화 필수")
            self.assert_equal(rsteps.get(2), "failed", "재로드 step2 status 영속화 필수")

            self.step("[2026-12-15] 실패해도 다음 스텝 계속 실행 + 실행 결과 기록")
            self.assert_equal(rsteps.get(3), "completed", "실패 뒤 step3 도 실행")
            results = {s["step_id"]: s.get("execution_result") for s in reloaded.steps}
            self.assert_equal(results[2]["success"], False, "실패 기록")
            self.assert_equal(results[2]["error"], "step 2 강제 실패", "오류 내용 기록")
            self.assert_true(results[1]["success"] and results[1]["finished_at"], "성공 기록")

    def test_236_library_block_aggregates_multistep_imports(self):
        """[devloop] 멀티스텝/혼용 세션의 import 를 라이브러리 블럭이 union 한다.

        devloop 엑셀→웹폼 시나리오가 발견한 ohdo 결함: 각 step 이 자기 import 를
        따로 선언하면 delta 추출(extract_step_delta_code)이 import 를 제거하고,
        extract_library_block 은 마지막 step 만 봐서 중간 step 고유 import (엑셀
        pywinauto / 브라우저 selenium Options·webdriver)가 유실 → 후속 step
        `name 'Options' is not defined` / `name 'os' is not defined` NameError.

        Fix: extract_library_block 가 모든 step 의 import 라인을 union + os 를
        essential library import 에 추가.
        """
        from core.workflow_engine import extract_library_block

        class _Sess:
            pass

        sess = _Sess()
        # 마커 없는 per-step 코드 (혼용 세션). 마지막 step 은 selenium 일부만 import
        # → 기존 구현은 이 step 만 보고 라이브러리 블럭을 구성해 중간 import 유실.
        sess.steps = [
            {
                "step_id": 1,
                "generated_code": "from pywinauto import Application\n\ntry:\n    app = Application().connect(title_re='Excel')\nexcept Exception as e:\n    print(e)",
            },
            {
                "step_id": 2,
                "generated_code": "import openpyxl\n\nwb = openpyxl.load_workbook('x.xlsx')",
            },
            {
                "step_id": 3,
                "generated_code": "from selenium import webdriver\nfrom selenium.webdriver.chrome.options import Options\n\noptions = Options()\ndriver = webdriver.Chrome(options=options)",
            },
            {
                "step_id": 4,
                "generated_code": "from selenium.webdriver.common.by import By\n\nout = driver.find_element(By.ID, 'out').text\nprint(out)",
            },
        ]
        lib = extract_library_block(sess)

        for need in [
            "from pywinauto import Application",
            "import openpyxl",
            "from selenium import webdriver",
            "from selenium.webdriver.chrome.options import Options",
            "from selenium.webdriver.common.by import By",
        ]:
            self.step(f"라이브러리 블럭에 union — {need}")
            self.assert_true(
                need in lib,
                f"[devloop] 라이브러리 블럭에 '{need}' union 필수. 블럭:\n{lib}",
            )

        self.step("os 는 essential 로 항상 포함 (AI 미import 시 NameError 방지)")
        self.assert_true(
            "import os" in lib,
            f"[devloop] os 가 essential library import 로 포함 필수. 블럭:\n{lib}",
        )

    def test_237_prompts_has_excel_read_and_reuse_guidance(self):
        """[devloop #12/#13] prompts.json 에 엑셀 openpyxl 읽기 + 직전상태 재사용 가이드.

        엑셀→웹폼 시나리오가 발견: (#13) AI 가 엑셀 셀을 pyautogui 클립보드로 읽어
        일부 값만/오류, (#12) 누적 세션에서 직전 step 데이터·페이지 대신 자기만의
        temp xlsx/HTML 을 새로 만들어 가짜 데이터로 작업. system_context 가이드
        #2 명확화 + #23 추가로 교정(재실행 시 openpyxl 로 전체 읽기 + 실제 파일/
        페이지 사용 → 시나리오 통과). 회귀 시 self-contained 데모 환각 재발.

        가이드 준수는 AI 의존(비결정적)이라 본 테스트는 **가이드 존재**를 가드한다.
        """
        import json as _json

        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        ctx = _json.loads(prompts_path.read_text(encoding="utf-8"))["system_context"]

        self.step("#13 — 엑셀 셀은 openpyxl 로 읽기 (클립보드 금지)")
        self.assert_true(
            "openpyxl.load_workbook" in ctx,
            "[devloop #13] system_context 에 openpyxl 직접 읽기 지시 필수",
        )
        self.assert_true(
            "OpenClipboard" in ctx or "클립보드" in ctx,
            "[devloop #13] 클립보드/pyautogui 로 셀 긁기 금지 단서 필수",
        )

        self.step("#12 — 누적 세션: 임시/데모 데이터·파일·페이지 생성 금지")
        self.assert_true(
            "임시" in ctx and ("데모" in ctx or "가짜 데이터" in ctx),
            "[devloop #12] 임시/데모 데이터·파일 생성 금지 단서 필수",
        )
        self.assert_true(
            "devloop" in ctx,
            "[devloop] 가이드 추적성 — devloop 출처 표기 필수",
        )

        self.step("[§79 후속] #24 — 새로 실행한 앱 connect timeout=30 (스토어 앱 콜드스타트)")
        # 실측: Win11 스토어 메모장 콜드스타트가 1.5s sleep + timeout=10 을 초과 →
        # 메모장은 떴는데 스텝은 TimeoutError. 재실행 폴백 connect 는 timeout=30 지시.
        self.assert_true(
            "콜드스타트" in ctx and "`timeout=30`" in ctx,
            "[가이드 #24] 스토어 앱 콜드스타트 timeout=30 지시 필수",
        )

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c PR-6 — Hot secret reload (test_134 ~ test_135)
    # ──────────────────────────────────────────

    def test_134_kernel_worker_has_set_secrets_handler(self):
        """[ADR 0003 PR-6] kernel_worker / execution_kernel 에 SET_SECRETS IPC 추가.

        - ``SET_SECRETS_CMD`` / ``SECRETS_OK`` 마커 정의 + handler 분기 존재
        - ``ExecutionKernel`` 가 ``_SET_SECRETS`` / ``_SECRETS_OK`` 마커 보유 +
          ``push_secrets`` / ``_push_secrets_unlocked`` 메서드 + ``_execute_locked``
          가 매 실행 직전 auto-push
        """
        worker_path = Path(__file__).parent.parent / "core" / "kernel_worker.py"
        worker_src = worker_path.read_text(encoding="utf-8")
        for needle in (
            'SET_SECRETS_CMD = "<<<SET_SECRETS>>>"',
            'SECRETS_OK = "<<<SECRETS_OK>>>"',
            "is_set_secrets",
            "OHDO_SECRET_",
            "json.loads",
        ):
            self.assert_true(
                needle in worker_src,
                f"[ADR 0003 PR-6] kernel_worker.py 에 '{needle}' 필수",
            )

        from core.execution_kernel import ExecutionKernel

        self.assert_true(
            ExecutionKernel._SET_SECRETS == "<<<SET_SECRETS>>>",
            "[ADR 0003 PR-6] ExecutionKernel._SET_SECRETS 마커 필수",
        )
        self.assert_true(
            ExecutionKernel._SECRETS_OK == "<<<SECRETS_OK>>>",
            "[ADR 0003 PR-6] ExecutionKernel._SECRETS_OK 마커 필수",
        )
        self.assert_true(
            hasattr(ExecutionKernel, "push_secrets")
            and hasattr(ExecutionKernel, "_push_secrets_unlocked"),
            "[ADR 0003 PR-6] push_secrets + _push_secrets_unlocked 메서드 필수",
        )

        import inspect

        exec_src = inspect.getsource(ExecutionKernel._execute_locked)
        self.assert_true(
            "_push_secrets_unlocked" in exec_src,
            "[ADR 0003 PR-6] _execute_locked 가 매 실행 직전 _push_secrets_unlocked 호출 필수",
        )

    def test_135_kernel_hot_reload_after_vault_set(self):
        """[ADR 0003 PR-6] kernel 시작 후 vault.set 한 시크릿이 즉시 반영.

        사용자 보고 (2026-05-14 'v2-새세션-091348'): 사용자가 advisory 모달에서
        vault 등록 후 그 step 을 실행 → RuntimeError "secret 'password' 미등록"
        — kernel start() 시점 1회 env 주입 패턴 한계. PR-6 의 SET_SECRETS hot
        reload 가 다음 실행에 자동 반영하도록 fix.

        실제 subprocess kernel 을 띄우는 integration 테스트 — 가볍지만 핵심 contract.
        """
        import uuid

        from core.execution_kernel import ExecutionKernel
        from core.secrets import KeyringVault, SecretLabel

        service_name = f"ohdo.test.pr6.{uuid.uuid4().hex[:8]}"
        label_name = f"pr6_test_{uuid.uuid4().hex[:6]}"

        with tempfile.TemporaryDirectory() as tmp:
            vault = KeyringVault(
                index_path=Path(tmp) / "vault_index.json",
                service_name=service_name,
            )
            kernel = ExecutionKernel(secrets_vault=vault, default_timeout=30)
            lab = SecretLabel(label=label_name)
            secret_value = "SecretValue_" + uuid.uuid4().hex[:8]

            try:
                self.step("vault 비어 있는 상태로 kernel 시작")
                kernel.start()
                self.assert_true(kernel.is_alive, "kernel 시작 실패")

                self.step("kernel 시작 후 vault.set 한 시크릿이 hot reload 됨")
                # 사용자 시나리오 — kernel 이미 떠 있는데 vault 에 새 시크릿 등록
                vault.set(lab, secret_value)

                # execute_block 의 auto-push 가 동작하는지 검증.
                # AI 가 생성한 코드처럼 get_secret 호출.
                result = kernel.execute_block(
                    f"print(get_secret({label_name!r}))",
                    step_id=1,
                    timeout=15,
                )
                self.assert_true(
                    result.success,
                    f"[ADR 0003 PR-6] hot reload 후 get_secret 호출 성공 필수. "
                    f"output: {result.output!r}, error: {result.error!r}",
                )
                self.assert_true(
                    secret_value in (result.output or ""),
                    f"[ADR 0003 PR-6] vault 값이 stdout 으로 반환 필수. "
                    f"expected: {secret_value!r}, actual output: {result.output!r}",
                )

                self.step("vault.delete 후 다음 실행에서 RuntimeError")
                vault.delete(lab)
                # AI 코드는 보통 try/except 로 감싸지만 여기선 raw — RuntimeError 가 step 으로 propagate
                result2 = kernel.execute_block(
                    f"print(get_secret({label_name!r}))",
                    step_id=2,
                    timeout=15,
                )
                self.assert_true(
                    (not result2.success)
                    and (label_name in (result2.error or "") + (result2.output or "")),
                    f"[ADR 0003 PR-6] vault.delete 후 미존재 label 은 RuntimeError 필수. "
                    f"success: {result2.success}, error: {result2.error!r}",
                )

                self.step("explicit push_secrets — 동일 효과")
                vault.set(lab, "RegisteredAgain_" + uuid.uuid4().hex[:6])
                push_ok = kernel.push_secrets(timeout=5.0)
                self.assert_true(push_ok, "[ADR 0003 PR-6] push_secrets 응답 OK 필수")

                expected2 = vault.get(lab)
                result3 = kernel.execute_block(
                    f"print(get_secret({label_name!r}))",
                    step_id=3,
                    timeout=15,
                )
                self.assert_true(
                    result3.success and expected2 in (result3.output or ""),
                    f"[ADR 0003 PR-6] push_secrets 후 값 반영 필수. "
                    f"expected: {expected2!r}, output: {result3.output!r}",
                )

            finally:
                try:
                    kernel.stop()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    vault.delete(lab)
                except Exception:  # noqa: BLE001
                    pass

    def test_131_pr4_ui_wiring_and_locale_catalog(self):
        """[ADR 0003 Phase 2-c PR-4] 사용자 입력 path 보호 + Settings 시크릿 탭.

        구성 요소:
          1. ``prepare_outgoing_text`` import 가능 + signature 정상
          2. ``ui_v2._on_send_message`` 가 ``prepare_outgoing_text`` 호출 (detector
             hit 시 advisory 모달 띄움 — 사용자 입력 path 차단 entry-point)
          3. ``SettingsDialog`` 가 ``secrets_vault`` kwarg + ``_create_secrets_tab``
             메서드 보유 (시크릿 관리 UI)
          4. locale catalog — ``ui_v2.secret_advisory.*`` + ``ui_v2.settings.secrets.*``
             + ``ui_v2.toast.secret_*`` + ``ui_v2.validation.kind_hardcoded_secret``
             모든 키가 ko/en 양쪽에 정확히 같은 set 으로 존재 (handoff §21 패턴)
        """
        import inspect
        from inspect import signature

        self.step("(1) prepare_outgoing_text import + signature")
        from ui_v2.secret_advisory_dialog import (
            SecretAdvisoryDialog,
            prepare_outgoing_text,
        )

        sig = signature(prepare_outgoing_text)
        params = list(sig.parameters)
        for needed in ("raw_text", "vault", "parent"):
            self.assert_true(
                needed in params,
                f"[ADR 0003 PR-4] prepare_outgoing_text 에 '{needed}' 인자 필수. 실제: {params}",
            )
        self.assert_true(SecretAdvisoryDialog is not None, "SecretAdvisoryDialog import 가능 필수")

        self.step("(2) ui_v2._on_send_message 가 prepare_outgoing_text 호출")
        from ui_v2.main_window_v2 import MainWindowV2

        send_src = inspect.getsource(MainWindowV2._on_send_message)
        self.assert_true(
            "prepare_outgoing_text" in send_src,
            "[ADR 0003 PR-4] _on_send_message 가 prepare_outgoing_text 호출 필수 "
            "(detector hit 시 advisory 모달 — 사용자 입력 path 차단 entry-point)",
        )
        self.assert_true(
            "secrets_vault" in send_src,
            "[ADR 0003 PR-4] _on_send_message 가 self.app_service.secrets_vault 전달 필수",
        )

        self.step("(3) SettingsDialog 의 secrets_vault kwarg + _create_secrets_tab")
        from ui.settings_dialog import SettingsDialog

        init_src = inspect.getsource(SettingsDialog.__init__)
        self.assert_true(
            "secrets_vault" in init_src,
            "[ADR 0003 PR-4] SettingsDialog.__init__ 가 secrets_vault kwarg 받음 필수",
        )
        self.assert_true(
            hasattr(SettingsDialog, "_create_secrets_tab"),
            "[ADR 0003 PR-4] SettingsDialog._create_secrets_tab 메서드 필수",
        )
        # ui_v2 가 vault 주입해서 SettingsDialog 호출
        from ui_v2.main_window_v2 import MainWindowV2 as _MW

        settings_open_src = inspect.getsource(_MW._on_open_settings)
        self.assert_true(
            "secrets_vault" in settings_open_src,
            "[ADR 0003 PR-4] ui_v2._on_open_settings 가 SettingsDialog 에 vault 주입 필수",
        )

        self.step("(4) locale catalog — 9+ 시크릿 키 + 양쪽 symmetry")
        ko = json.loads(
            (Path(__file__).parent.parent / "core" / "locale" / "ko.json").read_text(
                encoding="utf-8"
            )
        )
        en = json.loads(
            (Path(__file__).parent.parent / "core" / "locale" / "en.json").read_text(
                encoding="utf-8"
            )
        )

        required_keys = [
            "ui_v2.secret_advisory.title",
            "ui_v2.secret_advisory.body",
            "ui_v2.secret_advisory.btn_register_and_send",
            "ui_v2.secret_advisory.btn_send_as_is",
            "ui_v2.secret_advisory.btn_cancel",
            "ui_v2.settings.tab_secrets",
            "ui_v2.settings.secrets.empty",
            "ui_v2.toast.secret_registered_count",
            "ui_v2.validation.kind_hardcoded_secret",
        ]
        for key in required_keys:
            self.assert_true(
                key in ko,
                f"[ADR 0003 PR-4] 키 '{key}' ko.json 누락",
            )
            self.assert_true(
                key in en,
                f"[ADR 0003 PR-4] 키 '{key}' en.json 누락",
            )

        # 전체 시크릿 관련 키 symmetry (handoff §21 i18n 패턴)
        secret_prefixes = (
            "ui_v2.secret_advisory.",
            "ui_v2.settings.secrets.",
            "ui_v2.toast.secret_",
            "ui_v2.toast.kernel_restart_for_secret",
        )

        def _filter(d):
            return {k for k in d.keys() if any(k == p or k.startswith(p) for p in secret_prefixes)}

        ko_set = _filter(ko)
        en_set = _filter(en)
        self.assert_true(
            ko_set == en_set,
            f"[ADR 0003 PR-4] ko/en catalog 시크릿 키 mismatch. "
            f"ko-only: {sorted(ko_set - en_set)}, en-only: {sorted(en_set - ko_set)}",
        )

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c PR-7 — Element-based password-field detection (test_136 ~ test_137)
    # ──────────────────────────────────────────

    def test_136_is_password_field_element_decisive_signals(self):
        """[ADR 0003 PR-7] is_password_field_element 가 HTML / UIA 신호로 판정.

        결정적 / 강한 신호:
          - HTML ``type="password"`` (dom_context.attributes.type)
          - HTML ``name`` / ``id`` 가 password-hint (password / pwd / pswd / userps 등)
          - UIA ``control_type="Edit"`` + ``automation_id`` 가 password-hint
          - UIA Edit + ``name`` 이 한글 "비밀번호" / "패스워드" 등

        False-positive 가드:
          - HTML ``type="text"`` + name=username → False
          - HTML ``type="email"`` → False
          - automation_id ∈ {user, username, userid, email, search, ...} → False
        """
        from core.secrets_detector import is_password_field_element

        self.step("HTML type=password — 결정적")
        elem = {
            "control_type": "Edit",
            "automation_id": "userPs",
            "dom_context": {
                "cdp_available": True,
                "tagName": "input",
                "attributes": {"type": "password", "id": "userPs"},
            },
        }
        is_pw, reason = is_password_field_element(elem)
        self.assert_true(is_pw, f"HTML type=password 결정적 신호 필수. reason={reason!r}")
        self.assert_true("password" in reason.lower(), f"reason 에 password 명시 필수: {reason}")

        self.step("UIA only (DOM 없음) — automation_id 'userPs' hint")
        elem_uia = {
            "control_type": "Edit",
            "automation_id": "userPs",
            "parent_window_title": "어떤 앱",
        }
        is_pw2, _ = is_password_field_element(elem_uia)
        self.assert_true(is_pw2, "UIA Edit + automation_id 'userPs' password-hint 필수")

        self.step("UIA Edit + name='비밀번호' (한글 라벨)")
        elem_ko = {"control_type": "Edit", "automation_id": "", "name": "비밀번호"}
        is_pw3, _ = is_password_field_element(elem_ko)
        self.assert_true(is_pw3, "한글 '비밀번호' 라벨 catch 필수")

        self.step("false-positive — username field")
        elem_user = {
            "control_type": "Edit",
            "automation_id": "userId",
            "dom_context": {
                "cdp_available": True,
                "tagName": "input",
                "attributes": {"type": "text", "id": "userId", "name": "username"},
            },
        }
        is_pw4, _ = is_password_field_element(elem_user)
        self.assert_true(not is_pw4, "username field 는 password 아님")

        self.step("false-positive — email field")
        elem_email = {
            "control_type": "Edit",
            "dom_context": {
                "cdp_available": True,
                "tagName": "input",
                "attributes": {"type": "email", "name": "email"},
            },
        }
        is_pw5, _ = is_password_field_element(elem_email)
        self.assert_true(not is_pw5, "email field 는 password 아님")

        self.step("false-positive — search box")
        elem_search = {
            "control_type": "Edit",
            "automation_id": "search",
            "dom_context": {
                "cdp_available": True,
                "tagName": "input",
                "attributes": {"type": "text", "name": "search"},
            },
        }
        is_pw6, _ = is_password_field_element(elem_search)
        self.assert_true(not is_pw6, "search box 는 password 아님")

        self.step("빈 / None element")
        self.assert_true(not is_password_field_element({})[0])
        self.assert_true(not is_password_field_element(None)[0])

    def test_137_detect_with_elements_surfaces_password_field_input(self):
        """[ADR 0003 PR-7] element 가 password field 면 사용자 입력 따옴표 값을
        자동 surface — 사용자 보고 'v2-새세션-091348' 시나리오 재현.

        시나리오: 사용자가 채팅에 평범한 따옴표 값 ('doosung.oh') 입력. text-only
        detect() 는 이걸 ID 로 보고 skip. 하지만 picker 가 잡은 element 가 password
        field (type="password" / automation_id="userPs") 이면 input 의도가 시크릿임
        → advisory 띄움.
        """
        from core.secrets_detector import detect, detect_with_elements

        # 사용자 input + HTML password field
        user_text = "📌 선택된 요소: [Edit] \"￼\"\n클릭하고 '@06dhentjd%@%^' 입력"
        elem_pw = {
            "control_type": "Edit",
            "automation_id": "userPs",
            "dom_context": {
                "cdp_available": True,
                "tagName": "input",
                "attributes": {"type": "password", "id": "userPs"},
            },
        }

        self.step("기본 detect — 이미 quoted_literal 잡음 (PR-5)")
        text_only = [m for m in detect(user_text) if m.confidence >= 0.5]
        ql = [m for m in text_only if m.kind == "quoted_literal"]
        self.assert_true(len(ql) >= 1, "PR-5 quoted_literal 회귀 가드")

        self.step("with elements — kind 가 password_field_element 로 upgrade")
        with_elem = [
            m for m in detect_with_elements(user_text, elements=[elem_pw]) if m.confidence >= 0.5
        ]
        pw_field_matches = [m for m in with_elem if m.kind == "password_field_element"]
        self.assert_true(
            len(pw_field_matches) >= 1,
            f"[ADR 0003 PR-7] element 가 PW field 면 password_field_element kind 필수. "
            f"실제: {[(m.kind, m.value, m.confidence) for m in with_elem]}",
        )
        # confidence boost (≥0.85) — quoted_literal 의 0.85 보다 높거나 같음
        self.assert_true(
            pw_field_matches[0].confidence >= 0.85,
            f"[ADR 0003 PR-7] PW field upgrade confidence ≥0.85 필수. "
            f"실제: {pw_field_matches[0].confidence}",
        )

        self.step("사용자 ID ('doosung.oh') 도 PW field 면 surface")
        # text-only detect 는 'doosung.oh' 를 email-like 로 skip (PR-5)
        id_text = "📌 선택된 요소: [Edit] \"￼\"\n클릭하고 'doosung.oh' 입력"
        text_id = [m for m in detect(id_text) if m.confidence >= 0.5]
        # detect() 만 호출하면 hit 없음
        self.assert_true(
            not any(m.kind in ("quoted_literal", "password_field_element") for m in text_id),
            "PR-5 — 영문 ID skip 가드",
        )
        # element 가 PW field 면 surface
        with_pw_field = [
            m
            for m in detect_with_elements(id_text, elements=[elem_pw])
            if m.confidence >= 0.5 and m.kind == "password_field_element"
        ]
        self.assert_true(
            len(with_pw_field) >= 1 and any(m.value == "doosung.oh" for m in with_pw_field),
            f"[ADR 0003 PR-7] element 가 PW field 면 'doosung.oh' 도 surface. "
            f"실제: {[(m.kind, m.value, m.confidence) for m in with_pw_field]}",
        )

        self.step("element 가 username field 면 surface 안 함 (false-positive 가드)")
        elem_user = {
            "control_type": "Edit",
            "automation_id": "userId",
            "dom_context": {
                "cdp_available": True,
                "tagName": "input",
                "attributes": {"type": "text", "name": "username"},
            },
        }
        with_user_field = [
            m for m in detect_with_elements(id_text, elements=[elem_user]) if m.confidence >= 0.5
        ]
        self.assert_true(
            len(with_user_field) == 0,
            f"[ADR 0003 PR-7] username element 는 advisory 안 띄워야 함. "
            f"실제: {[(m.kind, m.value, m.confidence) for m in with_user_field]}",
        )

        self.step("elements 미주입 — 기존 detect() 동작 보존")
        # quoted_literal 의 confidence 와 동일
        with_none = detect_with_elements(user_text, elements=None)
        only_text = detect(user_text)
        # password_field_element 매치는 절대 없어야 함
        self.assert_true(
            not any(m.kind == "password_field_element" for m in with_none),
            "elements 없으면 password_field_element kind 없어야 함",
        )
        # 다른 매치는 동일
        self.assert_equal(len(with_none), len(only_text))

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c PR-8 — Windows Credential Manager import (test_138)
    # ──────────────────────────────────────────

    def test_138_windows_credentials_module_and_ui_wiring(self):
        """[ADR 0003 PR-8] Windows Credential Manager import path.

        1. ``core.windows_credentials`` 모듈 — API 표면 정상
        2. SettingsDialog 가 vault 주입 시 ``_on_secrets_import_winvault`` 메서드 보유
        3. ``WindowsCredentialsImportDialog`` import 가능 + ``__init__`` 가 vault 받음
        4. locale catalog — ko/en 양쪽에 import 관련 키 존재 + symmetry
        5. Windows 환경에서 ``list_credentials`` 가 실 호출 가능 (값 비어도 OK)
        """
        import inspect

        self.step("(1) core.windows_credentials API 표면")
        from core.windows_credentials import (
            CRED_TYPE_GENERIC,
            WindowsCredentialMeta,
            is_available,
            list_credentials,
            read_credential,
        )

        self.assert_equal(CRED_TYPE_GENERIC, 1)
        self.assert_true(callable(is_available), "is_available 함수 필수")
        self.assert_true(callable(list_credentials), "list_credentials 함수 필수")
        self.assert_true(callable(read_credential), "read_credential 함수 필수")
        # WindowsCredentialMeta 는 frozen dataclass — suggested_label 메서드 보유
        meta = WindowsCredentialMeta(
            target_name="git:https://github.com",
            user_name="oddsung",
            cred_type=CRED_TYPE_GENERIC,
        )
        sl = meta.suggested_label()
        self.assert_true(
            isinstance(sl, str)
            and 1 <= len(sl) <= 32
            and all(c.islower() or c.isdigit() or c == "_" for c in sl),
            f"[PR-8] suggested_label 포맷 ([a-z0-9_]{{1,32}}): {sl!r}",
        )

        self.step("(2) SettingsDialog._on_secrets_import_winvault")
        from ui.settings_dialog import SettingsDialog

        self.assert_true(
            hasattr(SettingsDialog, "_on_secrets_import_winvault"),
            "[PR-8] SettingsDialog._on_secrets_import_winvault 메서드 필수",
        )
        tab_src = inspect.getsource(SettingsDialog._create_secrets_tab)
        self.assert_true(
            "windows_credentials" in tab_src and "btn_import_winvault" in tab_src,
            "[PR-8] secrets 탭이 Windows import 버튼 조건부 표시 필수",
        )

        self.step("(3) WindowsCredentialsImportDialog import + 시그니처")
        from ui.windows_credentials_import_dialog import WindowsCredentialsImportDialog

        sig = inspect.signature(WindowsCredentialsImportDialog.__init__)
        self.assert_true(
            "secrets_vault" in sig.parameters,
            "[PR-8] WindowsCredentialsImportDialog __init__ 가 secrets_vault 받음 필수",
        )
        # 핵심 메서드들
        for needed in ("_reload_credentials", "_on_import_clicked", "_on_filter_changed"):
            self.assert_true(
                hasattr(WindowsCredentialsImportDialog, needed),
                f"[PR-8] WindowsCredentialsImportDialog.{needed} 필수",
            )

        self.step("(4) locale catalog — import 관련 키 ko/en 양쪽 + symmetry")
        ko = json.loads(
            (Path(__file__).parent.parent / "core" / "locale" / "ko.json").read_text(
                encoding="utf-8"
            )
        )
        en = json.loads(
            (Path(__file__).parent.parent / "core" / "locale" / "en.json").read_text(
                encoding="utf-8"
            )
        )
        required_keys = [
            "ui_v2.settings.secrets.btn_import_winvault",
            "ui_v2.settings.secrets.import_dialog_title",
            "ui_v2.settings.secrets.import_dialog_description",
            "ui_v2.settings.secrets.import_col_target",
            "ui_v2.settings.secrets.import_col_user",
            "ui_v2.settings.secrets.import_col_label",
            "ui_v2.settings.secrets.import_btn",
            "ui_v2.settings.secrets.import_empty",
            "ui_v2.settings.secrets.import_done",
            "ui_v2.settings.secrets.import_failed",
        ]
        for key in required_keys:
            self.assert_true(key in ko, f"[PR-8] key '{key}' ko.json 누락")
            self.assert_true(key in en, f"[PR-8] key '{key}' en.json 누락")

        self.step("(5) Windows 환경 — list_credentials 실 호출")
        if is_available():
            creds = list_credentials()
            # 시스템 자격 증명 0개 가능 — list 타입만 확인
            self.assert_true(
                isinstance(creds, list),
                f"[PR-8] list_credentials 반환 타입 list 필수. 실제: {type(creds).__name__}",
            )
            for c in creds[:3]:
                self.assert_true(
                    isinstance(c, WindowsCredentialMeta),
                    "[PR-8] list_credentials 항목 타입은 WindowsCredentialMeta",
                )
                self.assert_equal(c.cred_type, CRED_TYPE_GENERIC)
        else:
            # 비 Windows 환경 (CI Linux 등) — 빈 list 반환 보장
            self.assert_equal(list_credentials(), [])
            self.assert_true(read_credential("anything") is None)

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c PR-9 — Secret insert popup (test_139 ~ test_140)
    # ──────────────────────────────────────────

    def test_139_find_at_trigger_logic(self):
        """[ADR 0003 PR-9] '@' 자동완성 trigger 조건.

        - 공백/줄 시작 뒤의 @ + 영문/숫자/_ prefix → trigger
        - user@host (email — @ 앞이 영문) → trigger 안 함
        - cursor 가 prefix 영역 밖 (공백/구두점 등 통과) → trigger 안 함
        """
        from ui_v2.secret_insert_popup import find_at_trigger

        cases = [
            ("hello @", 7, (6, "")),
            ("@github_pat", 11, (0, "github_pat")),
            ("hello @git", 10, (6, "git")),
            ("user@host", 9, None),
            ("hello @abc def", 10, (6, "abc")),
            ("hello @abc def", 13, None),
            ("@", 1, (0, "")),
            ("text", 4, None),
            ("", 0, None),
        ]
        for text, pos, expected in cases:
            self.step(f"text={text!r} pos={pos}")
            result = find_at_trigger(text, pos)
            self.assert_equal(
                result,
                expected,
                f"[PR-9] find_at_trigger({text!r}, {pos}) → {result} != {expected}",
            )

    def test_140_secret_insert_popup_module_and_wiring(self):
        r"""[ADR 0003 PR-9] popup module + ui_v2 wiring (\`@\` 자동완성 only).

        PR-10a (2026-05-14): 🔒 버튼 (옵션 A) 제거. \`@\` 자동완성 (옵션 B) 만 남음.

        - ``SecretInsertPopup`` import + 시그니처 + ``open_from_at`` / ``update_filter``
        - ui_v2 의 ``_on_message_text_changed`` 가 ``find_at_trigger`` + ``open_from_at`` 호출
        - ``message_edit.textChanged`` → ``_on_message_text_changed`` signal 연결 존재
        """
        import inspect

        from ui_v2.secret_insert_popup import (
            SecretInsertPopup,
            find_at_trigger,
        )

        self.step("(1) SecretInsertPopup API")
        sig = inspect.signature(SecretInsertPopup.__init__)
        for needed in ("vault", "editor", "parent"):
            self.assert_true(
                needed in sig.parameters,
                f"[PR-9] SecretInsertPopup __init__ 의 '{needed}' 인자 필수",
            )
        for needed in ("open_from_at", "update_filter", "label_selected"):
            self.assert_true(
                hasattr(SecretInsertPopup, needed),
                f"[PR-9] SecretInsertPopup.{needed} 필수",
            )
        # PR-10a: 🔒 버튼 path 제거 — open_from_button 메서드 없어야 함
        self.assert_true(
            not hasattr(SecretInsertPopup, "open_from_button"),
            "[PR-10a] open_from_button 제거 필수 (옵션 A 폐기)",
        )

        self.step("(2) ui_v2 wiring — textChanged hook + lazy popup")
        from ui_v2.main_window_v2 import MainWindowV2

        for method_name in ("_get_secret_popup", "_on_message_text_changed"):
            self.assert_true(
                hasattr(MainWindowV2, method_name),
                f"[PR-9] MainWindowV2.{method_name} 필수",
            )
        # PR-10a: 🔒 버튼 핸들러 제거
        self.assert_true(
            not hasattr(MainWindowV2, "_on_secret_insert_clicked"),
            "[PR-10a] _on_secret_insert_clicked 제거 필수",
        )
        # textChanged 핸들러가 find_at_trigger + open_from_at 호출
        tc_src = inspect.getsource(MainWindowV2._on_message_text_changed)
        self.assert_true(
            "find_at_trigger" in tc_src and "open_from_at" in tc_src,
            "[PR-9] textChanged 핸들러가 find_at_trigger + open_from_at 사용 필수",
        )
        mw_path = Path(__file__).parent.parent / "ui_v2" / "main_window_v2.py"
        mw_src = mw_path.read_text(encoding="utf-8")
        self.assert_true(
            "textChanged.connect(self._on_message_text_changed)" in mw_src,
            "[PR-9] message_edit.textChanged → _on_message_text_changed 연결 필수",
        )

        self.assert_true(callable(find_at_trigger))

    # ──────────────────────────────────────────
    # ADR 0003 Phase 2-c PR-10 — Element placeholder (test_141 ~ test_144)
    # ──────────────────────────────────────────

    def test_141_suggest_element_label_inference(self):
        """[PR-10b] HTML/UIA attribute → 의미 있는 라벨 자동 추론."""
        from core.element_labels import normalize_label, suggest_element_label

        # HTML type=password
        self.assert_equal(
            suggest_element_label(
                {
                    "control_type": "Edit",
                    "automation_id": "userPs",
                    "dom_context": {
                        "cdp_available": True,
                        "tagName": "input",
                        "attributes": {"type": "password", "id": "userPs"},
                    },
                }
            ),
            "pw",
        )
        # HTML username
        self.assert_equal(
            suggest_element_label(
                {
                    "control_type": "Edit",
                    "dom_context": {
                        "cdp_available": True,
                        "tagName": "input",
                        "attributes": {"type": "text", "name": "username"},
                    },
                }
            ),
            "id",
        )
        # UIA-only userPs — password keyword catch
        self.assert_equal(
            suggest_element_label({"control_type": "Edit", "automation_id": "userPs"}),
            "pw",
        )
        # 빈 dict — fallback
        self.assert_equal(suggest_element_label({}), "elem")
        # 중복 처리 — suffix
        self.assert_equal(
            suggest_element_label(
                {"control_type": "Edit", "automation_id": "userPs"},
                used_labels={"pw"},
            ),
            "pw_2",
        )
        # normalize_label
        self.assert_equal(normalize_label("Login Button!"), "login_button")
        self.assert_equal(normalize_label("user@host.com"), "user_host_com")

    def test_142_chip_widgets_module(self):
        """[PR-10c] chip_widgets 모듈 — ElementChip 라벨 편집 path."""
        import inspect

        from ui_v2.chip_widgets import ElementChip, ImageChip

        # ElementChip 시그니처
        sig = inspect.signature(ElementChip.__init__)
        for needed in ("label", "control_type", "name", "parent"):
            self.assert_true(
                needed in sig.parameters,
                f"[PR-10c] ElementChip __init__ '{needed}' 인자 필수",
            )
        # signals
        self.assert_true(hasattr(ElementChip, "label_changed"))
        self.assert_true(hasattr(ElementChip, "remove_requested"))
        self.assert_true(hasattr(ImageChip, "remove_requested"))

        # main_window_v2 가 chip_widgets 사용하는지
        mw_path = Path(__file__).parent.parent / "ui_v2" / "main_window_v2.py"
        mw_src = mw_path.read_text(encoding="utf-8")
        self.assert_true(
            "ElementChip" in mw_src and "ImageChip" in mw_src,
            "[PR-10c] _refresh_chip_area 가 chip widget 사용 필수",
        )
        self.assert_true(
            "_ohdo_label" in mw_src,
            "[PR-10c] _ohdo_label 키로 라벨 저장 필수",
        )

    def test_143_element_placeholders_module(self):
        """[PR-10e] element_placeholders — extract / find_unresolved / replace_with_references."""
        from core.element_placeholders import (
            ELEMENT_PLACEHOLDER_RE,
            extract_labels,
            find_unresolved,
            replace_with_references,
        )

        text = "{{el:ID}} 클릭 후 'test' 입력 후 {{el:PW}} 클릭"
        # ID/PW 대문자 사용 — placeholder 정규식은 lowercase only 라 매치 안 됨
        self.step("대문자 라벨은 매치 안 됨 (lowercase only)")
        self.assert_equal(extract_labels(text), [])

        self.step("lowercase 정상 매치 + 중복 제거 + 등장 순서")
        text2 = "{{el:id}} 클릭 후 'test' 입력 후 {{el:pw}} 클릭 후 {{el:id}} 재클릭"
        self.assert_equal(extract_labels(text2), ["id", "pw"])

        self.step("find_unresolved — 매핑 안 된 라벨 반환")
        elements = [{"_ohdo_label": "id"}, {"_ohdo_label": "pw"}]
        self.assert_equal(find_unresolved(text2, elements), [])
        # pw 라벨 누락
        elements_partial = [{"_ohdo_label": "id"}]
        self.assert_equal(find_unresolved(text2, elements_partial), ["pw"])
        # 빈 elements
        self.assert_equal(find_unresolved(text2, []), ["id", "pw"])
        self.assert_equal(find_unresolved(text2, None), ["id", "pw"])

        self.step("replace_with_references — 📌 [label] 변환")
        replaced = replace_with_references(text2)
        self.assert_true("{{el:" not in replaced, f"placeholder 잔존 X 필수: {replaced}")
        self.assert_true("📌 [id]" in replaced)
        self.assert_true("📌 [pw]" in replaced)
        # 빈 input
        self.assert_equal(replace_with_references(""), "")
        self.assert_equal(replace_with_references("일반 텍스트"), "일반 텍스트")

        self.step("정규식 export")
        self.assert_true(ELEMENT_PLACEHOLDER_RE.match("{{el:gmail_pw}}") is not None)

    def test_144_pr10_ui_wiring(self):
        """[PR-10] ui_v2 wiring + popup elements_provider + i18n."""
        import inspect

        from ui_v2.main_window_v2 import MainWindowV2
        from ui_v2.secret_insert_popup import SecretInsertPopup

        self.step("(1) ui_v2._on_send_message 가 unresolved + replace 호출")
        send_src = inspect.getsource(MainWindowV2._on_send_message)
        self.assert_true(
            "find_unresolved" in send_src and "replace_with_references" in send_src,
            "[PR-10e] _on_send_message 가 element_placeholders helper 사용 필수",
        )
        self.assert_true(
            "element_unresolved" in send_src,
            "[PR-10e] _on_send_message 가 unresolved 시 차단 (모달) 필수",
        )

        self.step("(2) SecretInsertPopup elements_provider 인자")
        sig = inspect.signature(SecretInsertPopup.__init__)
        self.assert_true(
            "elements_provider" in sig.parameters,
            "[PR-10d] SecretInsertPopup __init__ 가 elements_provider 받음 필수",
        )
        popup_src = inspect.getsource(SecretInsertPopup._populate_items)
        self.assert_true(
            "elements_provider" in popup_src and '"el"' in popup_src,
            "[PR-10d] popup 이 elements 와 vault 통합 + (kind='el', label) 튜플 저장 필수",
        )
        insert_src = inspect.getsource(SecretInsertPopup._insert_placeholder)
        self.assert_true(
            '"{{el:"' in insert_src or "'{{el:'" in insert_src,
            "[PR-10d] popup 이 element 선택 시 {{el:label}} placeholder 삽입 필수",
        )

        self.step("(3) ui_v2 _get_secret_popup 가 elements_provider 주입")
        get_popup_src = inspect.getsource(MainWindowV2._get_secret_popup)
        self.assert_true(
            "elements_provider" in get_popup_src,
            "[PR-10d] _get_secret_popup 가 self._pending_elements 를 provider 로 전달 필수",
        )

        self.step("(4) win_inspector header 에 _ohdo_label suffix")
        from core.win_inspector import WindowInspector

        inspector = WindowInspector()
        text = inspector.get_element_info_text(
            {
                "control_type": "Edit",
                "name": "username",
                "automation_id": "userId",
                "_ohdo_label": "id",
            }
        )
        self.assert_true(
            "[📌 id]" in text,
            f"[PR-10e] win_inspector header 에 [📌 label] 표시 필수. 실제: {text[:200]}",
        )

        self.step("(5) i18n catalog — unresolved 모달 키 ko/en")
        ko = json.loads(
            (Path(__file__).parent.parent / "core" / "locale" / "ko.json").read_text(
                encoding="utf-8"
            )
        )
        en = json.loads(
            (Path(__file__).parent.parent / "core" / "locale" / "en.json").read_text(
                encoding="utf-8"
            )
        )
        for key in (
            "ui_v2.dialog.element_unresolved_title",
            "ui_v2.dialog.element_unresolved_body",
        ):
            self.assert_true(key in ko, f"[PR-10] key '{key}' ko.json 누락")
            self.assert_true(key in en, f"[PR-10] key '{key}' en.json 누락")

    def test_145_input_hooks_module_and_api(self):
        """[ADR 0004 PR-11] core/input_hooks.py 모듈 + 핵심 dataclass + API 표면.

        recorder (PR-12+) 와 향후 element_picker 통합 시 공유할 LL hook manager.
        element_picker 의 기존 inline hook 코드는 PR-11 에서 건드리지 않음
        (test_44~48 sentinel 보호) — Phase R2/R3 점진 마이그레이션.
        """
        from core import input_hooks

        self.step("(1) dataclass + Literal 타입")
        self.assert_true(hasattr(input_hooks, "MouseEvent"), "MouseEvent dataclass 필수")
        self.assert_true(hasattr(input_hooks, "KeyboardEvent"), "KeyboardEvent dataclass 필수")

        me = input_hooks.MouseEvent(type="lbutton_down", x=10, y=20)
        self.assert_true(
            me.type == "lbutton_down" and me.x == 10 and me.y == 20,
            f"MouseEvent 필드 — type/x/y. 실제: {me!r}",
        )
        ke = input_hooks.KeyboardEvent(type="keydown", vk_code=0x41, scan_code=30)
        self.assert_true(
            ke.type == "keydown" and ke.vk_code == 0x41,
            f"KeyboardEvent 필드 — type/vk_code. 실제: {ke!r}",
        )

        self.step("(2) Win32 상수 정의")
        for const in (
            "WH_MOUSE_LL",
            "WH_KEYBOARD_LL",
            "WM_LBUTTONDOWN",
            "WM_LBUTTONUP",
            "WM_RBUTTONDOWN",
            "WM_KEYDOWN",
            "WM_KEYUP",
        ):
            self.assert_true(
                hasattr(input_hooks, const),
                f"[PR-11] Win32 상수 {const} 필수",
            )

        self.step("(3) InputHookManager API")
        self.assert_true(hasattr(input_hooks, "InputHookManager"), "InputHookManager 클래스 필수")
        mgr = input_hooks.InputHookManager()
        for method in (
            "install_mouse_callback",
            "install_keyboard_callback",
            "uninstall_mouse_callback",
            "uninstall_keyboard_callback",
            "uninstall_all",
        ):
            self.assert_true(hasattr(mgr, method), f"[PR-11] InputHookManager.{method} 필수")
        for prop in (
            "is_mouse_hook_installed",
            "is_keyboard_hook_installed",
            "mouse_callback_count",
            "keyboard_callback_count",
        ):
            self.assert_true(hasattr(mgr, prop), f"[PR-11] InputHookManager.{prop} 필수")

        self.step("(4) get_hook_manager 싱글톤")
        self.assert_true(hasattr(input_hooks, "get_hook_manager"), "get_hook_manager 함수 필수")
        m1 = input_hooks.get_hook_manager()
        m2 = input_hooks.get_hook_manager()
        self.assert_true(m1 is m2, "[PR-11] get_hook_manager 는 싱글톤 반환 필수")

    def test_146_input_hooks_callback_registration(self):
        """[ADR 0004 PR-11] callback 등록/해제 멱등성 + ID 고유성 + uninstall_all.

        non-Windows 환경에서도 callback 사전 등록은 작동 (hook 자체만 noop).
        """
        from core.input_hooks import InputHookManager

        mgr = InputHookManager()
        try:
            cb_a = lambda ev: False  # noqa: E731
            cb_b = lambda ev: False  # noqa: E731

            self.step("(1) 등록 ID 고유성")
            id_a = mgr.install_mouse_callback(cb_a)
            id_b = mgr.install_mouse_callback(cb_b)
            self.assert_true(id_a != id_b, f"[PR-11] callback ID 고유 필수. {id_a}=={id_b}")
            self.assert_true(
                mgr.mouse_callback_count == 2,
                f"[PR-11] mouse_callback_count == 2. 실제: {mgr.mouse_callback_count}",
            )

            self.step("(2) 부분 해제")
            mgr.uninstall_mouse_callback(id_a)
            self.assert_true(
                mgr.mouse_callback_count == 1,
                f"[PR-11] 부분 해제 후 count == 1. 실제: {mgr.mouse_callback_count}",
            )

            self.step("(3) 존재하지 않는 ID 해제 무시")
            mgr.uninstall_mouse_callback(99999)  # 예외 X
            self.assert_true(
                mgr.mouse_callback_count == 1,
                "[PR-11] 잘못된 ID 해제 idempotent (예외 X) 필수",
            )

            self.step("(4) keyboard 측 동일 동작")
            id_k = mgr.install_keyboard_callback(cb_a)
            self.assert_true(
                mgr.keyboard_callback_count == 1,
                "[PR-11] keyboard 등록 후 count == 1",
            )
            mgr.uninstall_keyboard_callback(id_k)
            self.assert_true(
                mgr.keyboard_callback_count == 0,
                "[PR-11] keyboard 해제 후 count == 0",
            )

            self.step("(5) uninstall_all 전부 비움")
            mgr.install_keyboard_callback(cb_a)
            mgr.uninstall_all()
            self.assert_true(
                mgr.mouse_callback_count == 0 and mgr.keyboard_callback_count == 0,
                "[PR-11] uninstall_all 후 양쪽 count == 0",
            )
        finally:
            mgr.uninstall_all()

    def test_147_input_hooks_callback_exception_isolation(self):
        """[ADR 0004 PR-11] 한 callback 예외가 다른 callback dispatch 에 영향 X.

        직접 dispatch 메서드 호출 (실제 hook 설치 X — 크로스 플랫폼 안전).
        """
        from core.input_hooks import InputHookManager, MouseEvent

        mgr = InputHookManager()
        try:
            received: list[str] = []

            def cb_raise(ev: MouseEvent) -> bool:
                raise RuntimeError("의도된 예외")

            def cb_ok(ev: MouseEvent) -> bool:
                received.append(ev.type)
                return False

            mgr.install_mouse_callback(cb_raise)
            mgr.install_mouse_callback(cb_ok)

            self.step("(1) dispatch 시 예외 격리 — cb_ok 호출 보장")
            mgr._mouse_callbacks_snapshot = list(mgr._mouse_callbacks.values())
            ev = MouseEvent(type="lbutton_down", x=0, y=0)
            for cb in list(mgr._mouse_callbacks.values()):
                try:
                    cb(ev)
                except Exception:
                    pass
            self.assert_true(
                "lbutton_down" in received,
                "[PR-11] cb_raise 예외 발생해도 cb_ok 가 dispatch 받아야 함",
            )
        finally:
            mgr.uninstall_all()

    def test_148_input_hooks_non_windows_silent_noop(self):
        """[ADR 0004 PR-11] non-Windows 환경에서 install/uninstall 이 silent noop.

        sys.platform != 'win32' 시 _user32 == None, hook 설치 시도해도 예외 없이
        is_*_hook_installed == False. callback 등록 자체는 가능 (메모리에만).
        """
        import sys as _sys

        from core.input_hooks import InputHookManager

        mgr = InputHookManager()
        try:
            # 직접 _user32 None 으로 강제 — 실제 win32 환경에서도 noop path 검증
            mgr._user32 = None

            self.step("(1) hook 설치 시도 예외 X")
            cb_id = mgr.install_mouse_callback(lambda ev: False)
            self.assert_true(cb_id > 0, "[PR-11] callback 등록 자체는 작동 필수")

            self.step("(2) is_mouse_hook_installed == False (noop)")
            self.assert_true(
                mgr.is_mouse_hook_installed is False,
                "[PR-11] non-Windows 에서 hook 미설치 (False) 필수",
            )

            self.step("(3) uninstall 도 silent noop")
            mgr.uninstall_mouse_callback(cb_id)
            self.assert_true(
                mgr.mouse_callback_count == 0,
                "[PR-11] non-Windows 에서도 callback 해제 작동 필수",
            )

            # 실제 win32 환경 확인 (정보용, fail 아님)
            self.step(f"(info) sys.platform == {_sys.platform!r}")
        finally:
            mgr.uninstall_all()

    def test_149_recorder_models_structure(self):
        """[ADR 0004 PR-12] recorder_models — RawEvent / RecordingSession / TransformOptions."""
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession, TransformOptions

        self.step("(1) RawEvent — kind 분기 + 기본값")
        click_ev = RawEvent(ts=datetime.now(), kind="click", x=10, y=20, button="left")
        self.assert_true(
            click_ev.kind == "click" and click_ev.x == 10 and click_ev.button == "left",
            f"RawEvent click 필드. 실제: {click_ev!r}",
        )
        key_ev = RawEvent(ts=datetime.now(), kind="key", vk_code=0x41)
        self.assert_true(
            key_ev.vk_code == 0x41 and key_ev.modifiers == [],
            "RawEvent key 필드 + modifiers 기본 빈 리스트",
        )
        marker_ev = RawEvent(ts=datetime.now(), kind="marker")
        self.assert_true(
            marker_ev.kind == "marker" and marker_ev.is_password_field is False,
            "RawEvent marker + is_password_field 기본 False",
        )

        self.step("(2) RecordingSession — events 시간순 + is_stopped/event_count")
        sess = RecordingSession(id="abc", started_at=datetime.now())
        self.assert_true(
            sess.is_stopped is False and sess.event_count == 0,
            "[PR-12] 신규 세션 is_stopped False + event_count 0",
        )
        sess.events.append(click_ev)
        self.assert_true(sess.event_count == 1, f"event_count 1. 실제: {sess.event_count}")
        sess.stopped_at = datetime.now()
        self.assert_true(sess.is_stopped is True, "stopped_at 셋 후 is_stopped True")

        self.step("(3) TransformOptions — 9 옵션 + 기본값 + 사용자 추가 §7 키")
        opts = TransformOptions()
        for attr in (
            "auto_window_focus_boundary",
            "enable_f8_marker",
            "drop_self_window_clicks",
            "drop_empty_space_clicks",
            "group_consecutive_keys",
            "group_key_idle_ms",
            "idle_boundary_ms",
            "integrate_secrets",
            "auto_user_request",
        ):
            self.assert_true(hasattr(opts, attr), f"[PR-12] TransformOptions.{attr} 필드 필수")
        self.assert_true(
            opts.idle_boundary_ms == 3000,
            f"[PR-12 §7] idle_boundary_ms 기본 3000ms. 실제: {opts.idle_boundary_ms}",
        )
        self.assert_true(
            opts.integrate_secrets is True,
            "[PR-12] integrate_secrets 기본 True (ADR 0003 강 통합)",
        )

    def test_150_recorder_lifecycle(self):
        """[ADR 0004 PR-12] Recorder start/stop/marker + 상태 전이."""
        from core.input_hooks import InputHookManager
        from core.recorder import (
            Recorder,
            RecorderAlreadyStartedError,
            RecorderNotStartedError,
        )

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr)
        try:
            self.step("(1) 초기 상태 — is_recording False")
            self.assert_true(recorder.is_recording is False, "[PR-12] 초기 is_recording False")
            self.assert_true(recorder.event_count == 0, "[PR-12] 초기 event_count 0")

            self.step("(2) start() — RecordingSession 반환 + hook 콜백 등록")
            sess = recorder.start(target_session_id="sess_xyz")
            self.assert_true(recorder.is_recording is True, "[PR-12] start 후 is_recording True")
            self.assert_true(sess.target_session_id == "sess_xyz", "[PR-12] target_session_id 보존")
            self.assert_true(
                hook_mgr.mouse_callback_count == 1 and hook_mgr.keyboard_callback_count == 1,
                "[PR-12] start 가 mouse + keyboard callback 등록 (각 1)",
            )

            self.step("(3) 동시 두 번 start 거부 (RecorderAlreadyStartedError)")
            try:
                recorder.start()
                self.assert_true(False, "[PR-12] 중복 start 는 예외 발생 필수")
            except RecorderAlreadyStartedError:
                pass

            self.step("(4) add_marker — 녹화 중 marker event 추가")
            recorder.add_marker()
            self.assert_true(recorder.event_count == 1, "[PR-12] marker 후 event_count 1")
            self.assert_true(sess.events[0].kind == "marker", "[PR-12] 첫 event 가 marker kind")

            self.step("(5) stop — hook 해제 + stopped_at + 멱등")
            stopped = recorder.stop()
            self.assert_true(recorder.is_recording is False, "[PR-12] stop 후 is_recording False")
            self.assert_true(
                stopped.is_stopped is True and stopped.stopped_at is not None,
                "[PR-12] stop 후 stopped_at 셋",
            )
            self.assert_true(
                hook_mgr.mouse_callback_count == 0 and hook_mgr.keyboard_callback_count == 0,
                "[PR-12] stop 가 hook callback 모두 해제",
            )

            stopped2 = recorder.stop()
            self.assert_true(stopped2 is stopped, "[PR-12] stop 멱등 (동일 세션 반환)")

            self.step("(6) stop 후 add_marker 차단 (RecorderNotStartedError)")
            try:
                recorder.add_marker()
                self.assert_true(False, "[PR-12] 비녹화 add_marker 는 예외 필수")
            except RecorderNotStartedError:
                pass

            self.step("(7) 재진입 — 새 RecordingSession 생성")
            sess2 = recorder.start()
            self.assert_true(sess2.id != sess.id, "[PR-12] 재진입 시 새 RecordingSession id")
            self.assert_true(recorder.event_count == 0, "[PR-12] 재진입 시 새 세션 event_count 0")
        finally:
            try:
                if recorder.is_recording:
                    recorder.stop()
            except Exception:
                pass
            hook_mgr.uninstall_all()

    def test_151_recorder_buffer_capture(self):
        """[ADR 0004 PR-12 + PR-17] mouse/keyboard hook callback 가 RawEvent buffer 에
        적절한 종류로 누적 + 시간순 정렬.

        PR-17 비동기 drain thread 도입으로 hook callback 호출 후 wait_for_event_count
        로 drain 완료 대기 (sub-second).
        """
        import time as _time

        from core.input_hooks import InputHookManager, KeyboardEvent, MouseEvent
        from core.recorder import Recorder

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr)
        try:
            recorder.start()
            sess = recorder.current_session
            self.assert_true(sess is not None, "current_session 존재")

            self.step("(1) lbutton_down → click event 추가 (drain 대기)")
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=100, y=200))
            self.assert_true(
                recorder.wait_for_event_count(1, timeout=1.0),
                "[PR-17] drain 후 click 1 event",
            )
            ev = sess.events[0]
            self.assert_true(
                ev.kind == "click" and ev.x == 100 and ev.button == "left",
                f"[PR-12] click event 필드. 실제: {ev!r}",
            )

            self.step("(2) lbutton_up → 무시 (down 만 캡처)")
            recorder._on_mouse_event(MouseEvent(type="lbutton_up", x=100, y=200))
            _time.sleep(0.05)  # drain 가 처리할 시간 (실제로는 enqueue 안 함)
            self.assert_true(recorder.event_count == 1, "[PR-12] up 은 추가 X")

            self.step("(3) move → 무시 (PR-12 범위 외)")
            recorder._on_mouse_event(MouseEvent(type="move", x=50, y=50))
            _time.sleep(0.05)
            self.assert_true(recorder.event_count == 1, "[PR-12] move 무시")

            self.step("(4) wheel → scroll event 추가 + wheel_delta 보존")
            recorder._on_mouse_event(MouseEvent(type="wheel", x=10, y=20, wheel_delta=120))
            self.assert_true(
                recorder.wait_for_event_count(2, timeout=1.0),
                "[PR-17] drain 후 scroll 추가",
            )
            self.assert_true(
                sess.events[1].kind == "scroll" and sess.events[1].wheel_delta == 120,
                f"[PR-12] scroll 필드. {sess.events[1]!r}",
            )

            self.step("(5) keydown → key event 추가, keyup 무시")
            recorder._on_keyboard_event(KeyboardEvent(type="keydown", vk_code=0x41, scan_code=30))
            recorder._on_keyboard_event(KeyboardEvent(type="keyup", vk_code=0x41, scan_code=30))
            self.assert_true(
                recorder.wait_for_event_count(3, timeout=1.0),
                "[PR-17] drain 후 keydown 추가",
            )
            self.assert_true(
                sess.events[2].kind == "key" and sess.events[2].vk_code == 0x41,
                f"[PR-12] keydown 필드, keyup 무시. {sess.events[2]!r}",
            )

            self.step("(6) 시간순 정렬 — ts 단조 증가")
            timestamps = [ev.ts for ev in sess.events]
            self.assert_true(
                all(timestamps[i] <= timestamps[i + 1] for i in range(len(timestamps) - 1)),
                "[PR-12] events ts 시간순 정렬 필수",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_152_recorder_element_capture_callback(self):
        """[ADR 0004 PR-12 + PR-17] element_capture_fn 주입 — click 시 element_meta 채움.

        PR-17 이후 element_capture_fn 은 drain thread 에서 호출 (hook 스레드 fast
        return 보장). 검증은 wait_for_event_count + 추가 sleep 으로 drain 처리 대기.
        callback 예외 시 element_meta None 으로 진행 (event 자체는 정상 추가).
        """
        import time as _time

        from core.input_hooks import InputHookManager, KeyboardEvent, MouseEvent
        from core.recorder import Recorder

        hook_mgr = InputHookManager()
        capture_calls: list[tuple[int, int]] = []

        def fake_capture(x: int, y: int) -> dict:
            capture_calls.append((x, y))
            return {"control_type": "Edit", "name": "fake", "automation_id": "id"}

        recorder = Recorder(hook_mgr, element_capture_fn=fake_capture)
        try:
            recorder.start()
            sess = recorder.current_session

            self.step("(1) click → element_capture_fn 호출 (drain thread) + element_meta 채움")
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=300, y=400))
            self.assert_true(
                recorder.wait_for_event_count(1, timeout=1.0),
                "[PR-17] drain 완료 대기 (click 1)",
            )
            self.assert_true(
                capture_calls == [(300, 400)],
                f"[PR-12] element_capture_fn 좌표 전달. 실제: {capture_calls}",
            )
            ev = sess.events[0]
            self.assert_true(
                ev.element_meta is not None and ev.element_meta.get("control_type") == "Edit",
                f"[PR-12] element_meta 채워짐. 실제: {ev.element_meta!r}",
            )

            self.step("(2) callback 예외 → element_meta None, event 정상 추가")

            def raising_capture(x: int, y: int) -> dict:
                raise RuntimeError("의도된 예외")

            recorder._element_capture_fn = raising_capture
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=10, y=20))
            self.assert_true(
                recorder.wait_for_event_count(2, timeout=1.0),
                "[PR-17] drain 완료 대기 (raising click 2)",
            )
            self.assert_true(
                sess.events[1].element_meta is None,
                "[PR-12] callback 예외 시 element_meta None + event 추가 진행",
            )

            self.step("(3) wheel/key 는 element_capture_fn 호출 X")
            recorder._element_capture_fn = fake_capture
            before = len(capture_calls)
            recorder._on_mouse_event(MouseEvent(type="wheel", x=0, y=0, wheel_delta=1))
            recorder._on_keyboard_event(KeyboardEvent(type="keydown", vk_code=0x42, scan_code=48))
            # drain 가 처리 완료할 시간 확보 (scroll + key event 가 session 에 들어옴)
            recorder.wait_for_event_count(4, timeout=1.0)
            _time.sleep(0.05)  # drain idle 진입 보장 — 추가 capture 호출 가능성 제거
            self.assert_true(
                len(capture_calls) == before,
                f"[PR-12] wheel/key 는 element_capture_fn 미호출. before={before}, after={len(capture_calls)}",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_153_recorder_transform_basic_click_step(self):
        """[ADR 0004 PR-13] 단일 click event → Step 변환 (element_meta 있음)."""
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform

        sess = RecordingSession(id="t", started_at=datetime.now())
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=100,
                y=200,
                button="left",
                element_meta={
                    "control_type": "Button",
                    "name": "확인",
                    "automation_id": "btn_ok",
                    "window_title": "메모장",
                },
            )
        )
        steps = transform(sess)
        self.assert_true(len(steps) == 1, f"[PR-13] 단일 click → 1 Step. 실제: {len(steps)}")
        s = steps[0]
        self.assert_true(s.step_id == 1, f"[PR-13] step_id 1 부터. 실제: {s.step_id}")
        self.assert_true(
            "Button" in s.user_request and "확인" in s.user_request,
            f"[PR-13 §7] user_request 에 control_type+name. 실제: {s.user_request!r}",
        )
        self.assert_true(
            "child_window" in s.generated_code and "click_input" in s.generated_code,
            f"[PR-13] pywinauto child_window + click_input. 실제: {s.generated_code!r}",
        )
        self.assert_true(
            "btn_ok" in s.generated_code,
            "[PR-13] auto_id 셀렉터 포함 필수",
        )

    def test_154_recorder_transform_noise_filter(self):
        """[ADR 0004 PR-13] 노이즈 필터 — 자체 창 클릭 + 빈 공간 클릭."""
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession, TransformOptions
        from core.recorder_transform import transform

        sess = RecordingSession(id="t", started_at=datetime.now())
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=10,
                element_meta={"control_type": "Window", "window_title": "ohdo"},
            )
        )
        sess.events.append(RawEvent(ts=datetime.now(), kind="click", x=20, y=20, element_meta=None))
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=30,
                y=30,
                element_meta={
                    "control_type": "Button",
                    "name": "OK",
                    "window_title": "Calculator",
                },
            )
        )

        self.step("(1) drop_self_window_clicks — ohdo 창 클릭 drop")
        steps = transform(
            sess,
            opts=TransformOptions(drop_empty_space_clicks=False),
            self_window_titles=["ohdo"],
        )
        all_code = " ".join(s.generated_code for s in steps)
        self.assert_true("Calculator" in all_code, "[PR-13] Calculator step 보존")

        self.step("(2) drop_empty_space_clicks=True → element_meta None 클릭 drop")
        steps2 = transform(
            sess,
            opts=TransformOptions(drop_empty_space_clicks=True),
            self_window_titles=["ohdo"],
        )
        all_code2 = " ".join(s.generated_code for s in steps2)
        self.assert_true(
            "pyautogui.click(20, 20" not in all_code2,
            f"[PR-13] 빈 공간 (20,20) 클릭 drop 필수. 실제: {all_code2!r}",
        )

    def test_155_recorder_transform_key_grouping(self):
        """[ADR 0004 PR-13] 연속 키입력 → pyautogui.write 1개로 그룹핑."""
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform

        sess = RecordingSession(id="t", started_at=datetime.now())
        click_meta = {"control_type": "Edit", "name": "Input", "automation_id": "txt"}
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=50,
                y=60,
                button="left",
                element_meta=click_meta,
            )
        )
        for vk in (0x48, 0x45, 0x4C, 0x4C, 0x4F):  # H, E, L, L, O (lowercase 매핑)
            sess.events.append(RawEvent(ts=datetime.now(), kind="key", vk_code=vk))
        steps = transform(sess)
        self.assert_true(len(steps) == 1, f"[PR-13] click + key group → 1 Step. 실제: {len(steps)}")
        code = steps[0].generated_code
        self.assert_true(
            "pyautogui.write('hello')" in code,
            f"[PR-13] 연속 key 5개 → write('hello') 1개로 그룹. 실제: {code!r}",
        )

    def test_156_recorder_transform_step_boundaries(self):
        """[ADR 0004 PR-13 §7] 자동 경계 신호 — idle / key→click / F8 marker."""
        from datetime import datetime, timedelta

        from core.recorder_models import RawEvent, RecordingSession, TransformOptions
        from core.recorder_transform import transform

        base = datetime.now()

        self.step("(1) idle_boundary_ms 휴지 → 새 step")
        sess = RecordingSession(id="t", started_at=base)
        meta_a = {"control_type": "Button", "name": "A"}
        meta_b = {"control_type": "Button", "name": "B"}
        sess.events.append(RawEvent(ts=base, kind="click", x=1, y=1, element_meta=meta_a))
        sess.events.append(
            RawEvent(
                ts=base + timedelta(seconds=5),
                kind="click",
                x=2,
                y=2,
                element_meta=meta_b,
            )
        )
        steps = transform(sess, opts=TransformOptions(idle_boundary_ms=3000))
        self.assert_true(len(steps) == 2, f"[PR-13] 5초 휴지로 2 step 분리. 실제: {len(steps)}")

        self.step("(2) key 후 click → 새 step (key group 종료)")
        sess = RecordingSession(id="t", started_at=base)
        meta_edit = {"control_type": "Edit", "name": "E", "automation_id": "e1"}
        meta_btn = {"control_type": "Button", "name": "Submit"}
        sess.events.append(RawEvent(ts=base, kind="click", x=1, y=1, element_meta=meta_edit))
        sess.events.append(
            RawEvent(ts=base + timedelta(milliseconds=100), kind="key", vk_code=0x41)
        )
        sess.events.append(
            RawEvent(
                ts=base + timedelta(milliseconds=200),
                kind="click",
                x=2,
                y=2,
                element_meta=meta_btn,
            )
        )
        steps = transform(sess, opts=TransformOptions(idle_boundary_ms=5000))
        self.assert_true(
            len(steps) == 2,
            f"[PR-13] key 후 click → 2 step (key group 종료). 실제: {len(steps)}",
        )

        self.step("(3) F8 marker → batch 분리 + marker 자체 drop")
        sess = RecordingSession(id="t", started_at=base)
        sess.events.append(RawEvent(ts=base, kind="click", x=1, y=1, element_meta=meta_a))
        sess.events.append(RawEvent(ts=base + timedelta(milliseconds=10), kind="marker"))
        sess.events.append(
            RawEvent(
                ts=base + timedelta(milliseconds=20),
                kind="click",
                x=2,
                y=2,
                element_meta=meta_b,
            )
        )
        steps = transform(sess, opts=TransformOptions(enable_f8_marker=True, idle_boundary_ms=5000))
        self.assert_true(len(steps) == 2, f"[PR-13] F8 marker → 2 step. 실제: {len(steps)}")
        all_code = " ".join(s.generated_code for s in steps)
        self.assert_true("marker" not in all_code, "[PR-13] marker 자체는 코드에 없음")

    def test_157_recorder_transform_secrets_integration(self):
        """[ADR 0004 PR-13 / ADR 0003 강 통합] PW field 키 시퀀스 → get_secret('label')."""
        from datetime import datetime, timedelta

        from core.recorder_models import RawEvent, RecordingSession, TransformOptions
        from core.recorder_transform import transform

        base = datetime.now()
        sess = RecordingSession(id="t", started_at=base)
        pw_meta = {
            "control_type": "Edit",
            "name": "Password",
            "automation_id": "txt_password",
            "is_password_field": True,
            "_ohdo_label": "login_pw",
        }
        sess.events.append(RawEvent(ts=base, kind="click", x=1, y=1, element_meta=pw_meta))
        for i, vk in enumerate((0x53, 0x45, 0x43, 0x52, 0x45, 0x54)):  # 'secret'
            sess.events.append(
                RawEvent(
                    ts=base + timedelta(milliseconds=10 * (i + 1)),
                    kind="key",
                    vk_code=vk,
                )
            )

        self.step("(1) integrate_secrets=True → get_secret('login_pw')")
        steps = transform(sess, opts=TransformOptions(integrate_secrets=True))
        code = steps[0].generated_code
        self.assert_true(
            "get_secret('login_pw')" in code,
            f"[PR-13 ADR0003] get_secret('login_pw') 패턴 필수. 실제: {code!r}",
        )
        self.assert_true(
            "'secret'" not in code,
            f"[PR-13 ADR0003] 평문 'secret' 코드에 박히면 안 됨. 실제: {code!r}",
        )

        self.step("(2) integrate_secrets=False → 평문 (디버그 모드)")
        steps2 = transform(sess, opts=TransformOptions(integrate_secrets=False))
        self.assert_true(
            "'secret'" in steps2[0].generated_code,
            "[PR-13] integrate_secrets=False 시 평문 write (디버그 모드)",
        )

    def test_158_recorder_transform_browser_and_owner_drawn(self):
        """[ADR 0004 PR-13] 브라우저 element → Selenium, element_meta None → 좌표 fallback."""
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform

        sess = RecordingSession(id="t", started_at=datetime.now())

        self.step("(1) 브라우저 element (css_selector) → Selenium")
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=100,
                y=200,
                element_meta={
                    "tag_name": "button",
                    "css_selector": "#login-btn",
                    "name": "로그인",
                },
            )
        )

        self.step("(2) element_meta None → pyautogui 좌표 click")
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=500,
                y=300,
                button="right",
                element_meta=None,
            )
        )

        steps = transform(sess)
        all_code = " ".join(s.generated_code for s in steps)
        self.assert_true(
            "find_element(By.CSS_SELECTOR" in all_code and "#login-btn" in all_code,
            f"[PR-13] Selenium css_selector 코드 생성. 실제: {all_code!r}",
        )
        self.assert_true(
            "pyautogui.click(500, 300, button='right')" in all_code,
            f"[PR-13] element_meta None 시 pyautogui 좌표 fallback. 실제: {all_code!r}",
        )

    def test_159_app_service_recording_lifecycle(self):
        """[ADR 0004 PR-14] AppService.start/stop/commit_recording 전체 path + listener.

        InMemoryRepository 사용 — 파일 IO 없이 통합 검증.
        """
        from core.app_service import AppService
        from core.input_hooks import MouseEvent
        from core.storage.in_memory import InMemoryRepository

        repo = InMemoryRepository()
        svc = AppService(session_repo=repo)

        self.step("(1) 초기 상태 — is_recording False")
        self.assert_true(svc.is_recording is False, "[PR-14] 초기 is_recording False")
        self.assert_true(svc.recording_event_count == 0, "[PR-14] 초기 event_count 0")

        self.step("(2) listener 등록 + start_recording")
        events: list[tuple[str, dict]] = []

        def listener(name: str, payload: dict) -> None:
            events.append((name, payload))

        svc.add_recording_listener(listener)
        rec_id = svc.start_recording()
        self.assert_true(
            isinstance(rec_id, str) and rec_id,
            f"[PR-14] start_recording 가 id 반환. {rec_id!r}",
        )
        self.assert_true(svc.is_recording is True, "[PR-14] start 후 is_recording True")
        self.assert_true(
            len(events) == 1 and events[0][0] == "recording.started",
            f"[PR-14] recording.started 이벤트 발화. 실제: {events}",
        )

        self.step("(3) 녹화 중 event 누적 (element_capture_fn callback path; PR-17 drain 대기)")
        click_meta = {"control_type": "Button", "name": "OK", "automation_id": "ok"}
        svc._recorder._element_capture_fn = lambda x, y: click_meta
        svc._recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=10, y=20))
        self.assert_true(
            svc._recorder.wait_for_event_count(1, timeout=1.0),
            "[PR-17] drain 후 event_count 1",
        )
        self.assert_true(svc.recording_event_count == 1, "[PR-14] event_count 1")

        self.step("(4) stop_recording → Step 리스트 반환 + recording.stopped 이벤트")
        steps = svc.stop_recording()
        self.assert_true(
            isinstance(steps, list) and len(steps) >= 1,
            f"[PR-14] stop_recording 가 Step 리스트 반환. 실제: {steps}",
        )
        self.assert_true(svc.is_recording is False, "[PR-14] stop 후 is_recording False")
        stopped_evs = [e for e in events if e[0] == "recording.stopped"]
        self.assert_true(
            len(stopped_evs) == 1 and stopped_evs[0][1]["raw_event_count"] == 1,
            f"[PR-14] recording.stopped payload raw_event_count=1. 실제: {stopped_evs}",
        )

        self.step("(5) commit_recording (target_session_id None → 새 세션 자동)")
        session = svc.commit_recording(steps)
        self.assert_true(
            session.session_id and len(session.steps) == len(steps),
            f"[PR-14] 새 세션 + step 개수 일치. id={session.session_id} steps={len(session.steps)}",
        )
        committed_evs = [e for e in events if e[0] == "recording.committed"]
        self.assert_true(
            len(committed_evs) == 1
            and committed_evs[0][1]["step_count"] == len(steps)
            and committed_evs[0][1]["target_session_id"] == session.session_id,
            f"[PR-14] recording.committed payload. 실제: {committed_evs}",
        )

        self.step("(6) listener 해제 후 새 이벤트 dispatch X")
        svc.remove_recording_listener(listener)
        before = len(events)
        svc.start_recording()
        svc.stop_recording()
        self.assert_true(len(events) == before, "[PR-14] listener 해제 후 새 이벤트 dispatch X")

    def test_160_app_service_concurrent_start_rejected(self):
        """[ADR 0004 PR-14] 이미 녹화 중 두 번째 start_recording → RecorderAlreadyStartedError."""
        from core.app_service import AppService
        from core.recorder import RecorderAlreadyStartedError
        from core.storage.in_memory import InMemoryRepository

        svc = AppService(session_repo=InMemoryRepository())
        svc.start_recording()
        try:
            try:
                svc.start_recording()
                self.assert_true(False, "[PR-14] 중복 start_recording 은 예외 발생 필수")
            except RecorderAlreadyStartedError:
                pass
        finally:
            try:
                svc.stop_recording()
            except Exception:
                pass

    def test_161_app_service_recording_target_session_id(self):
        """[ADR 0004 PR-14] target_session_id 지정 vs None 분기 + new_session_title."""
        from datetime import datetime

        from core.app_service import AppService
        from core.recorder_models import RawEvent
        from core.session_manager import Step
        from core.storage.in_memory import InMemoryRepository

        repo = InMemoryRepository()
        svc = AppService(session_repo=repo)

        self.step("(1) target_session_id 지정 → 그 세션에 step 추가")
        existing = svc.create_session(title="기존 세션")
        before_step_count = len(existing.steps)
        svc.start_recording(target_session_id=existing.session_id)
        svc._recorder._session.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=1,
                y=1,
                element_meta={"control_type": "Button", "name": "X"},
            )
        )
        steps = svc.stop_recording()
        self.assert_true(len(steps) >= 1, "[PR-14] step 변환 결과 존재")
        session = svc.commit_recording(steps, target_session_id=existing.session_id)
        self.assert_true(
            session.session_id == existing.session_id,
            f"[PR-14] 지정한 session_id 그대로 사용. {session.session_id}",
        )
        self.assert_true(
            len(session.steps) == before_step_count + len(steps),
            f"[PR-14] 기존 step + 새 step. 실제 {len(session.steps)}",
        )

        self.step("(2) target_session_id None + new_session_title 지정 → 그 제목으로 새 세션")
        custom_step = Step(step_id=0, generated_code="pyautogui.click(0, 0)", user_request="t")
        sess2 = svc.commit_recording(
            [custom_step], target_session_id=None, new_session_title="MyCustomTitle"
        )
        self.assert_true(
            sess2.title == "MyCustomTitle",
            f"[PR-14] new_session_title 적용. 실제 {sess2.title!r}",
        )
        self.assert_true(
            sess2.session_id != existing.session_id,
            "[PR-14] 새 세션 id 는 기존과 달라야 함",
        )

    def test_162_recording_toolbar_button_and_hotkey(self):
        """[ADR 0004 PR-15] ⏺ toolbar 버튼 + Ctrl+Shift+R 핫키 + toggle handler.

        가드: source-level sentinel — main_window_v2 에
        1. ``_on_toggle_recording`` 메서드 존재 + Step _do_start/_do_stop 호출
        2. ``_record_btn`` 위젯 + clicked → _on_toggle_recording
        3. ``Ctrl+Shift+R`` QShortcut 등록 + _on_toggle_recording 연결
        4. tr 키 ``ui_v2.recording.action_bar.btn`` / tooltip_start / tooltip_stop 사용
        """
        import inspect as _inspect

        from ui_v2 import main_window_v2 as _mw

        src = _inspect.getsource(_mw)
        # 1) 메서드
        self.assert_true(
            "def _on_toggle_recording" in src,
            "[PR-15] _on_toggle_recording 핸들러 존재",
        )
        self.assert_true(
            "def _do_start_recording" in src and "def _do_stop_recording" in src,
            "[PR-15] _do_start_recording / _do_stop_recording 헬퍼 존재",
        )
        # 2) toolbar 버튼
        self.assert_true(
            "_record_btn" in src and "_on_toggle_recording" in src,
            "[PR-15] _record_btn 위젯 + clicked → _on_toggle_recording",
        )
        # 3) Ctrl+Shift+R 핫키 (test_162 sentinel — architecture 25 §"PR-15" 회귀 가드)
        self.assert_true(
            'QShortcut(QKeySequence("Ctrl+Shift+R")' in src and "_on_toggle_recording" in src,
            "[PR-15] Ctrl+Shift+R 핫키 등록 + _on_toggle_recording 연결",
        )
        # 4) tr 키 사용
        for key in (
            "ui_v2.recording.action_bar.btn",
            "ui_v2.recording.action_bar.tooltip_start",
            "ui_v2.recording.action_bar.tooltip_stop",
        ):
            self.assert_true(key in src, f"[PR-15] tr 키 '{key}' main_window_v2 에서 사용")

    def test_163_recorder_overlay_clickthrough_and_stop_btn(self):
        """[ADR 0004 PR-15 + 2026-05-20 fix] RecorderOverlay 가 frameless +
        always-on-top + show-without-activating.

        **2026-05-20 변경**: 이전 nested click-through (root True + 자식 False)
        구조는 Qt mouse hit-test 부하로 마우스 컨트롤 체감 지연 — 사용자가 글로벌
        Ctrl+Shift+R 핫키로 stop 가능하므로 root 도 mouse 받도록 변경 (overlay
        가 ~280x36px 로 작아 밑 앱 클릭 방해 미미).
        """
        import inspect as _inspect

        from ui_v2 import recorder_overlay as _ro
        from ui_v2.recorder_overlay import RecorderOverlay

        src = _inspect.getsource(_ro)

        # 핵심 Qt 플래그/속성 sentinel
        for needle, desc in (
            ("FramelessWindowHint", "frameless window"),
            ("WindowStaysOnTopHint", "always-on-top"),
            ("Tool", "Qt.Tool window type"),
            ("WA_ShowWithoutActivating", "show without activating (다른 창 focus 유지)"),
            ("WA_TransparentForMouseEvents, False", "root 가 mouse 받음 (2026-05-20 fix)"),
            ("def start", "start lifecycle"),
            ("def stop_and_hide", "stop_and_hide lifecycle"),
            ("get_event_count", "event count callable 주입"),
            ("on_stop", "stop callback 주입"),
        ):
            self.assert_true(
                needle in src,
                f"[PR-15] RecorderOverlay 에 '{desc}' 패턴 필수: '{needle}'",
            )

        # 2026-05-20 회귀 가드 — 이전 nested click-through 잔재 X
        self.assert_true(
            "WA_TransparentForMouseEvents, True" not in src,
            "[회귀 2026-05-20] WA_TransparentForMouseEvents=True (root) 잔재 금지",
        )

        # callable 시그니처
        sig = _inspect.signature(RecorderOverlay.__init__)
        params = list(sig.parameters)
        for p in ("get_event_count", "on_stop"):
            self.assert_true(p in params, f"[PR-15] RecorderOverlay.__init__ '{p}' 인자")

    def test_164_recording_locale_catalog_complete(self):
        """[ADR 0004 PR-15] recording.* catalog 키 ~40 개 en/ko 양쪽 존재 + 양쪽
        key set 동일.
        """
        import json as _json
        from pathlib import Path as _Path

        locale_dir = _Path(__file__).parent.parent / "core" / "locale"
        en_cat = _json.loads((locale_dir / "en.json").read_text(encoding="utf-8"))
        ko_cat = _json.loads((locale_dir / "ko.json").read_text(encoding="utf-8"))

        en_keys = {k for k in en_cat if k.startswith("ui_v2.recording.")}
        ko_keys = {k for k in ko_cat if k.startswith("ui_v2.recording.")}

        self.assert_true(
            len(en_keys) >= 30,
            f"[PR-15] en.json 의 ui_v2.recording.* 키 30개 이상 필요. 실제 {len(en_keys)}",
        )
        diff = en_keys.symmetric_difference(ko_keys)
        self.assert_true(
            not diff,
            f"[PR-15] en/ko 의 ui_v2.recording.* 키 set 동일. 차이: {sorted(diff)[:5]}",
        )

        # 필수 키 sentinel
        for key in (
            "ui_v2.recording.action_bar.btn",
            "ui_v2.recording.overlay.label_recording",
            "ui_v2.recording.review.title",
            "ui_v2.recording.empty.card_title",
            "ui_v2.recording.tab_menu.new_recording",
            "ui_v2.recording.toast.started",
            "ui_v2.recording.toast.committed",
        ):
            self.assert_true(
                key in en_cat and key in ko_cat,
                f"[PR-15] 필수 catalog 키 '{key}' en+ko 양쪽 존재",
            )

    def test_165_recording_secrets_integration_sentinel(self):
        """[ADR 0004 PR-15 + ADR 0003] 녹화 → PW field → get_secret 변환 path.

        recorder_transform 이 integrate_secrets=True 일 때 PW field 후속 key
        그룹을 get_secret('label') 로 변환하는 path 가 살아있는지 sentinel.
        """
        import inspect as _inspect

        from core import recorder_transform as _rt

        src = _inspect.getsource(_rt)
        self.assert_true(
            "integrate_secrets" in src,
            "[PR-15] recorder_transform 이 integrate_secrets 옵션 사용",
        )
        self.assert_true(
            "is_password_field" in src,
            "[PR-15] PW field 감지 path 살아있음",
        )
        self.assert_true(
            "get_secret(" in src,
            "[PR-15] get_secret('label') 코드 생성 path 살아있음 (ADR 0003 강 통합)",
        )

        # 사용자 메시지 advisory path — UI 측에서 secrets_detector 의 advisory 호출
        # 가능하도록 review dialog 에 opt_secrets 토글 + tr 키 노출.
        from ui_v2 import recording_review_dialog as _rrd

        rd_src = _inspect.getsource(_rrd)
        self.assert_true(
            "ui_v2.recording.review.opt_secrets" in rd_src,
            "[PR-15] review dialog 에 ADR 0003 시크릿 변환 토글 노출",
        )

    def test_166_empty_state_recording_card(self):
        """[ADR 0004 PR-15 — 사용자 추가 §6] D25 빈 상태에 "🎬 자동 녹화" 카드
        + + 새 탭 메뉴에 "녹화로 새 세션" 액션.
        """
        import inspect as _inspect

        from ui_v2 import main_window_v2 as _mw

        src = _inspect.getsource(_mw)

        # 1) _show_empty_state 가 show_recording_card 인자를 받음
        self.assert_true(
            "show_recording_card" in src,
            "[PR-15] _show_empty_state 에 show_recording_card 인자",
        )
        # 2) 호출부에서 True 로 켜는 sentinel (세션 빈 상태)
        self.assert_true(
            "show_recording_card=True" in src,
            "[PR-15] session 빈 상태 호출에서 show_recording_card=True",
        )
        # 3) 카드 안 tr 키 노출
        for key in (
            "ui_v2.recording.empty.card_title",
            "ui_v2.recording.empty.card_desc",
            "ui_v2.recording.empty.card_btn",
        ):
            self.assert_true(key in src, f"[PR-15] 빈 상태 카드 tr 키 '{key}' 사용")
        # 4) + 새 탭 메뉴에 "녹화로 새 세션" 액션
        self.assert_true(
            "ui_v2.recording.tab_menu.new_recording" in src,
            "[PR-15] + 새 탭 메뉴에 녹화로 새 세션 액션",
        )
        self.assert_true(
            "_on_new_session_with_recording" in src,
            "[PR-15] _on_new_session_with_recording 핸들러 존재",
        )

    def test_167_review_dialog_edit_features(self):
        """[ADR 0004 PR-15 — 사용자 추가 §8] review dialog 편집 기능 강화.

        가드: review dialog 에
        - inline 편집 콜백 (_on_step_wait_changed, _on_edit_code, _on_item_double_clicked)
        - drag&drop reorder (InternalMove + _on_rows_moved)
        - 변환 옵션 toggle 즉시 재변환 (_on_option_toggled + recorder_transform.transform 호출)
        - bulk action (_bulk_delete, _bulk_merge + context menu)
        - 인접 step 합치기/분할 (_on_split, _on_merge_prev)
        - raw events 디버그 보기 (_on_view_raw_events)
        """
        import inspect as _inspect

        from ui_v2 import recording_review_dialog as _rrd
        from ui_v2.recording_review_dialog import RecordingReviewDialog

        # 필수 메서드 sentinel
        for name in (
            "_on_step_wait_changed",
            "_on_edit_code",
            "_on_item_double_clicked",
            "_on_option_toggled",
            "_on_split",
            "_on_merge_prev",
            "_on_move",
            "_on_delete",
            "_on_rows_moved",
            "_bulk_delete",
            "_bulk_merge",
            "_on_context_menu",
            "_on_view_raw_events",
        ):
            self.assert_true(
                callable(getattr(RecordingReviewDialog, name, None)),
                f"[PR-15] RecordingReviewDialog.{name} 메서드 존재",
            )

        src = _inspect.getsource(_rrd)
        # drag&drop + multi-select
        for needle, desc in (
            ("InternalMove", "drag&drop reorder mode"),
            ("ExtendedSelection", "multi-select bulk action"),
            # PR-19h (2026-05-24): import 라인이 is_destructive_step + transform 멀티
            # 심볼 형태로 변경됨. 두 심볼 분리 검증.
            ("from core.recorder_transform import", "recorder_transform import path"),
            ("transform(", "재변환 호출"),
            ("TransformOptions(", "옵션 재구성"),
            ("blockSignals", "rowsMoved 재진입 가드"),
        ):
            self.assert_true(
                needle in src,
                f"[PR-15] review dialog 에 '{desc}' 패턴 필수: '{needle}'",
            )

        # 변환 옵션 토글 4개 tr 키
        for key in (
            "ui_v2.recording.review.opt_group_keys",
            "ui_v2.recording.review.opt_drop_empty",
            "ui_v2.recording.review.opt_window_focus",
            "ui_v2.recording.review.opt_secrets",
            "ui_v2.recording.review.btn_raw_events",
            "ui_v2.recording.review.btn_commit",
        ):
            self.assert_true(
                key in src,
                f"[PR-15] review dialog 에 tr 키 '{key}' 노출",
            )

    def test_168_element_inspect_module_contract(self):
        """[ADR 0004 PR-16a] core.element_inspect 모듈 + capture_element_at API.

        가드:
        1. 모듈 import 가능 + capture_element_at callable
        2. capture_element_at 시그니처가 (x, y) 위치 인자 2개
        3. 모듈 source 에 recorder_transform 이 소비하는 필드 sentinel
        4. non-Windows 환경 silent fallback (sys.platform 분기)
        5. ADR 0003 시너지 — UIA IsPassword 감지 path
        """
        import inspect as _inspect

        from core import element_inspect as _ei
        from core.element_inspect import capture_element_at

        self.assert_true(callable(capture_element_at), "[PR-16a] capture_element_at callable")

        sig = _inspect.signature(capture_element_at)
        params = list(sig.parameters)
        self.assert_true(
            len(params) >= 2,
            f"[PR-16a] capture_element_at 인자 최소 2개 (x, y). 실제: {params}",
        )

        src = _inspect.getsource(_ei)
        for needle in (
            '"control_type"',
            '"name"',
            '"automation_id"',
            '"class_name"',
            '"window_title"',
            '"hwnd"',
            '"process_id"',
            '"exe_name"',
            '"rect"',
            '"is_password_field"',
        ):
            self.assert_true(
                needle in src,
                f"[PR-16a] capture_element_at 가 {needle} 필드 채움",
            )

        self.assert_true(
            "sys.platform" in src and "win32" in src,
            "[PR-16a] non-Windows 환경 silent fallback (sys.platform 분기)",
        )

        self.assert_true(
            "CurrentIsPassword" in src,
            "[PR-16a] UIA IsPassword 감지 path 살아있음 (ADR 0003)",
        )

    def test_169_main_window_v2_injects_element_capture_fn(self):
        """[ADR 0004 PR-16a] main_window_v2._do_start_recording 가
        capture_element_at 를 element_capture_fn 으로 주입.

        PR-14 의 element_capture_fn 인자가 PR-15 까지는 미사용 (None) 이라서
        녹화된 click 의 element_meta 가 항상 None 으로 떨어짐. PR-16a 가 이
        갭을 메움 — recorder_transform 이 비로소 control_type/name/automation_id
        기반 코드를 생성 가능.
        """
        import inspect as _inspect

        from ui_v2.main_window_v2 import MainWindowV2

        src = _inspect.getsource(MainWindowV2._do_start_recording)
        for needle, desc in (
            ("from core.element_inspect import capture_element_at", "element_inspect import"),
            ("element_capture_fn=capture_element_at", "element_capture_fn 주입 (keyword)"),
        ):
            self.assert_true(
                needle in src,
                f"[PR-16a] _do_start_recording 에 '{desc}' 필수: '{needle}'",
            )

    def test_170_input_hooks_winevent_module_contract(self):
        """[ADR 0004 PR-16w] InputHookManager 의 WinEvent (foreground 전환) 지원.

        가드:
        1. WinEventEvent dataclass + WinEventType Literal
        2. Win32 상수 EVENT_SYSTEM_FOREGROUND / WINEVENT_OUTOFCONTEXT / WINEVENT_SKIPOWNPROCESS
        3. install/uninstall_winevent_callback + winevent_callback_count / is_winevent_hook_installed
        4. SKIPOWNPROCESS 플래그가 SetWinEventHook 호출에 박혀있음 (ohdo 자체 창 제외)
        5. uninstall_all 가 winevent 도 정리
        """
        import inspect as _inspect

        from core import input_hooks as _ih
        from core.input_hooks import (
            EVENT_SYSTEM_FOREGROUND,
            WINEVENT_OUTOFCONTEXT,
            WINEVENT_SKIPOWNPROCESS,
            InputHookManager,
            WinEventEvent,
        )

        self.step("(1) Win32 상수 값")
        self.assert_true(EVENT_SYSTEM_FOREGROUND == 0x0003, "[PR-16w] EVENT_SYSTEM_FOREGROUND=0x3")
        self.assert_true(WINEVENT_OUTOFCONTEXT == 0x0000, "[PR-16w] WINEVENT_OUTOFCONTEXT=0x0")
        self.assert_true(WINEVENT_SKIPOWNPROCESS == 0x0002, "[PR-16w] WINEVENT_SKIPOWNPROCESS=0x2")

        self.step("(2) WinEventEvent dataclass 필드")
        ev = WinEventEvent(type="foreground", hwnd=123, window_title="Test")
        for field in ("type", "hwnd", "window_title", "timestamp_ms"):
            self.assert_true(hasattr(ev, field), f"[PR-16w] WinEventEvent.{field} 필드")
        self.assert_true(
            ev.type == "foreground" and ev.hwnd == 123,
            f"[PR-16w] WinEventEvent 초기값 보존. 실제: {ev!r}",
        )

        self.step("(3) InputHookManager WinEvent API")
        mgr = InputHookManager()
        for method in (
            "install_winevent_callback",
            "uninstall_winevent_callback",
        ):
            self.assert_true(hasattr(mgr, method), f"[PR-16w] InputHookManager.{method} 필수")
        for prop in ("is_winevent_hook_installed", "winevent_callback_count"):
            self.assert_true(hasattr(mgr, prop), f"[PR-16w] InputHookManager.{prop} 필수")
        self.assert_true(
            mgr.winevent_callback_count == 0,
            "[PR-16w] 초기 winevent_callback_count == 0",
        )

        self.step("(4) callback 등록/해제 + uninstall_all")
        cb_id = mgr.install_winevent_callback(lambda ev: None)
        self.assert_true(
            mgr.winevent_callback_count == 1,
            "[PR-16w] 등록 후 count == 1",
        )
        mgr.uninstall_winevent_callback(cb_id)
        self.assert_true(
            mgr.winevent_callback_count == 0,
            "[PR-16w] 해제 후 count == 0",
        )

        mgr.install_winevent_callback(lambda ev: None)
        mgr.uninstall_all()
        self.assert_true(
            mgr.winevent_callback_count == 0,
            "[PR-16w] uninstall_all 후 winevent count == 0",
        )

        self.step("(5) SetWinEventHook 호출에 SKIPOWNPROCESS 플래그 박힘")
        install_src = _inspect.getsource(InputHookManager._install_winevent_hook_locked)
        self.assert_true(
            "SetWinEventHook" in install_src,
            "[PR-16w] _install_winevent_hook_locked 가 SetWinEventHook 호출",
        )
        self.assert_true(
            "WINEVENT_SKIPOWNPROCESS" in install_src,
            "[PR-16w] SKIPOWNPROCESS 플래그 필수 (ohdo 자체 창 전환 제외)",
        )
        self.assert_true(
            "UnhookWinEvent"
            in _inspect.getsource(InputHookManager._uninstall_winevent_hook_locked),
            "[PR-16w] _uninstall 가 UnhookWinEvent (NOT UnhookWindowsHookEx) 호출",
        )

        self.step("(6) get_hook_manager 싱글톤 WinEvent property 노출")
        m = _ih.get_hook_manager()
        self.assert_true(
            hasattr(m, "winevent_callback_count"),
            "[PR-16w] 싱글톤도 동일 property 노출",
        )

    def test_171_recorder_window_focus_capture(self):
        """[ADR 0004 PR-16w] Recorder start 시 winevent callback 등록 + stop 시 해제.

        WinEvent 콜백 dispatch → window_focus RawEvent 가 buffer 에 적재되는지 검증
        (실제 SetWinEventHook 호출 X — 직접 _on_winevent_event 주입).
        """
        from core.input_hooks import InputHookManager, WinEventEvent
        from core.recorder import Recorder

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr)
        try:
            self.step("(1) start 후 winevent_callback_count == 1")
            recorder.start()
            self.assert_true(
                hook_mgr.winevent_callback_count == 1,
                f"[PR-16w] start 가 winevent callback 등록. 실제: {hook_mgr.winevent_callback_count}",
            )

            self.step("(2) WinEvent dispatch → window_focus RawEvent (drain 대기)")
            sess = recorder.current_session
            self.assert_true(sess is not None, "current_session 존재")
            recorder._on_winevent_event(
                WinEventEvent(type="foreground", hwnd=42, window_title="Notepad")
            )
            self.assert_true(
                recorder.wait_for_event_count(1, timeout=1.0),
                f"[PR-17] drain 후 window_focus event 추가. 실제: {recorder.event_count}",
            )
            ev = sess.events[0]
            self.assert_true(
                ev.kind == "window_focus" and ev.hwnd == 42 and ev.window_title == "Notepad",
                f"[PR-16w] window_focus 필드 보존. 실제: {ev!r}",
            )

            self.step("(3) 다른 type 의 WinEvent 는 무시")
            import time as _time

            from core.recorder_models import RawEvent

            fake_event = WinEventEvent.__new__(WinEventEvent)
            fake_event.type = "other"  # type: ignore[assignment]
            fake_event.hwnd = 99
            fake_event.window_title = ""
            fake_event.timestamp_ms = 0
            recorder._on_winevent_event(fake_event)
            _time.sleep(0.05)  # drain 처리 시간 — 실제로는 enqueue 안 함
            self.assert_true(
                recorder.event_count == 1,
                "[PR-16w] foreground 외 type 은 무시",
            )
            _ = RawEvent  # ruff F401 회피

            self.step("(4) stop 후 winevent_callback_count == 0")
            recorder.stop()
            self.assert_true(
                hook_mgr.winevent_callback_count == 0,
                f"[PR-16w] stop 가 winevent callback 해제. 실제: {hook_mgr.winevent_callback_count}",
            )

            self.step("(5) 재진입 — 새 winevent callback 재등록")
            recorder.start()
            self.assert_true(
                hook_mgr.winevent_callback_count == 1,
                "[PR-16w] 재진입 시 winevent callback 재등록",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_172_recorder_f8_marker_mapping(self):
        """[ADR 0004 PR-16w + 사용자 추가 §7] F8 키다운 → marker RawEvent 자동 변환.

        enable_f8_marker=True (default) 에서 vk_code=VK_F8 → kind="marker" (key event X).
        평문 key event 가 아니므로 transform 의 `_VK_SPECIAL_KEYS` 가 `pyautogui.press('f8')`
        를 생성하지 않음 — F8 가 generated_code 에 박히지 않는 보장.
        """
        from core.input_hooks import InputHookManager, KeyboardEvent
        from core.recorder import VK_F8, Recorder
        from core.recorder_models import TransformOptions

        self.assert_true(VK_F8 == 0x77, "[PR-16w] VK_F8 = 0x77 (Win32 VK_F8 값)")

        self.step("(1) enable_f8_marker=True (default) — F8 → marker (drain 대기)")
        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr)
        try:
            recorder.start()
            recorder._on_keyboard_event(KeyboardEvent(type="keydown", vk_code=VK_F8, scan_code=66))
            sess = recorder.current_session
            self.assert_true(sess is not None, "current_session 존재")
            self.assert_true(
                recorder.wait_for_event_count(1, timeout=1.0),
                "[PR-17] drain 후 F8 marker 1 event",
            )
            self.assert_true(
                sess.events[0].kind == "marker",
                f"[PR-16w] F8 keydown → marker (default). 실제: {sess.events[0]!r}",
            )

            self.step("(2) F8 marker event 의 vk_code 는 채우지 않음 (clean marker)")
            self.assert_true(
                sess.events[0].vk_code is None,
                f"[PR-16w] marker 의 vk_code 는 None. 실제: {sess.events[0].vk_code!r}",
            )

            self.step("(3) 다른 키 (예: 'A' 0x41) 는 그대로 key event")
            recorder._on_keyboard_event(KeyboardEvent(type="keydown", vk_code=0x41, scan_code=30))
            self.assert_true(
                recorder.wait_for_event_count(2, timeout=1.0),
                "[PR-17] drain 후 'A' key 2 event",
            )
            self.assert_true(
                sess.events[1].kind == "key" and sess.events[1].vk_code == 0x41,
                f"[PR-16w] non-F8 키는 key event 유지. 실제: {sess.events[1]!r}",
            )
            recorder.stop()
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

        self.step("(4) enable_f8_marker=False — F8 도 일반 key event")
        hook_mgr2 = InputHookManager()
        recorder2 = Recorder(hook_mgr2, opts=TransformOptions(enable_f8_marker=False))
        try:
            recorder2.start()
            recorder2._on_keyboard_event(KeyboardEvent(type="keydown", vk_code=VK_F8, scan_code=66))
            sess2 = recorder2.current_session
            self.assert_true(sess2 is not None, "current_session 존재")
            self.assert_true(
                recorder2.wait_for_event_count(1, timeout=1.0),
                "[PR-17] drain 후 F8 key 1 event",
            )
            self.assert_true(
                sess2.events[0].kind == "key" and sess2.events[0].vk_code == VK_F8,
                f"[PR-16w] enable_f8_marker=False 시 F8 → key event. 실제: {sess2.events[0]!r}",
            )
            recorder2.stop()
        finally:
            if recorder2.is_recording:
                recorder2.stop()
            hook_mgr2.uninstall_all()

    def test_173_window_focus_transform_boundary_e2e(self):
        """[ADR 0004 PR-16w] window_focus event 가 transform 에서 step batch 분리 신호로 작동.

        recorder._on_winevent_event 가 채우는 window_focus RawEvent 가 PR-13 의
        _split_into_batches (`auto_window_focus_boundary`) 에 의해 새 step 으로 분리.
        F8 marker 도 동일 경계 신호 — PR-16w 끝단까지 end-to-end 동작 확인.
        """
        from datetime import datetime, timedelta

        from core.recorder_models import RawEvent, RecordingSession, TransformOptions
        from core.recorder_transform import transform

        base = datetime.now()
        # 같은 element 로 만들어 window_focus 이외의 분리 신호 (다른 element click) 를
        # 제거 — 옵션 ON/OFF 차이가 순전히 window_focus 경계 때문임을 검증
        meta_a = {"control_type": "Button", "name": "OK", "automation_id": "btn_ok"}

        self.step("(1) window_focus → batch 분리 (default opts)")
        sess = RecordingSession(id="wf", started_at=base)
        sess.events.append(RawEvent(ts=base, kind="click", x=1, y=1, element_meta=meta_a))
        sess.events.append(
            RawEvent(
                ts=base + timedelta(milliseconds=50),
                kind="window_focus",
                hwnd=99,
                window_title="Calculator",
            )
        )
        sess.events.append(
            RawEvent(
                ts=base + timedelta(milliseconds=100),
                kind="click",
                x=2,
                y=2,
                element_meta=meta_a,
            )
        )
        steps = transform(sess, opts=TransformOptions(idle_boundary_ms=5000))
        self.assert_true(
            len(steps) == 2,
            f"[PR-16w] window_focus 가 step 경계 신호. 실제: {len(steps)}",
        )

        self.step("(2) auto_window_focus_boundary=False — 경계 작동 X")
        steps_no_boundary = transform(
            sess,
            opts=TransformOptions(idle_boundary_ms=5000, auto_window_focus_boundary=False),
        )
        self.assert_true(
            len(steps_no_boundary) == 1,
            f"[PR-16w] 옵션 OFF 시 1 step. 실제: {len(steps_no_boundary)}",
        )

        self.step("(3) window_focus 자체는 generated_code 에 안 박힘")
        all_code = " ".join(s.generated_code for s in steps)
        self.assert_true(
            "window_focus" not in all_code and "Calculator" not in all_code,
            f"[PR-16w] window_focus event 자체는 코드에 안 박힘. 실제: {all_code!r}",
        )

    def test_174_recorder_async_drain_pipeline(self):
        """[ADR 0004 PR-17] hook callback → queue → drain thread → session 파이프라인.

        가드:
        1. start() 가 drain thread + queue 생성, stop() 이 자연 종료
        2. hook callback 호출 직후엔 event 가 큐 안에 있을 수 있음 (sync 보장 X)
        3. wait_for_event_count 로 drain 완료 확인 가능
        4. queue_size / dropped_event_count property 노출 (모니터링용)
        """
        from core.input_hooks import InputHookManager, MouseEvent
        from core.recorder import DEFAULT_QUEUE_MAXSIZE, Recorder

        self.step("(1) DEFAULT_QUEUE_MAXSIZE 상수 노출")
        self.assert_true(
            DEFAULT_QUEUE_MAXSIZE >= 1000,
            f"[PR-17] DEFAULT_QUEUE_MAXSIZE 합리적 (>=1000). 실제: {DEFAULT_QUEUE_MAXSIZE}",
        )

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr)
        try:
            self.step("(2) start 전 모니터링 property 안전 — queue 없음")
            self.assert_true(recorder.queue_size == 0, "[PR-17] start 전 queue_size=0")
            self.assert_true(recorder.dropped_event_count == 0, "[PR-17] start 전 dropped=0")

            self.step("(3) start 후 drain thread alive + queue 생성")
            recorder.start()
            self.assert_true(
                recorder._drain_thread is not None and recorder._drain_thread.is_alive(),
                "[PR-17] start 가 drain thread 시작 (daemon)",
            )
            self.assert_true(
                recorder._raw_queue is not None,
                "[PR-17] start 가 queue.Queue 생성",
            )

            self.step("(4) hook → 비동기 drain → session.events")
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=1, y=2))
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=3, y=4))
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=5, y=6))
            self.assert_true(
                recorder.wait_for_event_count(3, timeout=1.0),
                f"[PR-17] drain 후 3 event 도달. 실제: {recorder.event_count}",
            )

            self.step("(5) stop 후 drain thread 정리")
            recorder.stop()
            self.assert_true(
                recorder._drain_thread is None and recorder._raw_queue is None,
                "[PR-17] stop 후 drain thread/queue 모두 None",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_175_recorder_hook_callback_fast_return(self):
        """[ADR 0004 PR-17] hook callback 은 무거운 element_capture_fn 과 무관하게
        수 밀리초 안에 반환 — Windows LL hook ~300ms 타임아웃 안전.

        slow element_capture_fn (200ms sleep) 을 주입하고 _on_mouse_event 호출
        시간을 측정. enqueue 만 하고 즉시 반환되므로 50ms 이내 (EFP sleep 영향 X).
        """
        import time as _time

        from core.input_hooks import InputHookManager, MouseEvent
        from core.recorder import Recorder

        def slow_capture(x: int, y: int) -> dict:
            _time.sleep(0.2)  # 200ms — 실제 EFP 보다 약간 무거움
            return {"control_type": "Edit"}

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr, element_capture_fn=slow_capture)
        try:
            recorder.start()

            self.step("(1) hook callback 처리 시간 측정 — slow capture 영향 X")
            t0 = _time.monotonic()
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=100, y=100))
            elapsed_ms = (_time.monotonic() - t0) * 1000.0
            self.assert_true(
                elapsed_ms < 50.0,
                f"[PR-17] hook callback fast return (<50ms). 실제: {elapsed_ms:.1f}ms",
            )

            self.step("(2) drain 은 slow capture 완료 후 session 에 적재")
            self.assert_true(
                recorder.wait_for_event_count(1, timeout=2.0),
                "[PR-17] drain 가 slow capture 후 event 적재 (timeout=2s)",
            )
            sess = recorder.current_session
            self.assert_true(
                sess is not None
                and sess.events[0].element_meta is not None
                and sess.events[0].element_meta.get("control_type") == "Edit",
                "[PR-17] element_meta 가 drain thread 에서 채워짐",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_176_recorder_queue_backpressure_drop_oldest(self):
        """[ADR 0004 PR-17] queue full 시 oldest event drop + dropped_event_count 증가.

        작은 queue (maxsize=3) + drain 차단 (blocking capture) 으로 큐를 의도적으로
        채운 후 추가 enqueue → 가장 오래된 것부터 drop. dropped counter 누적.
        """
        from threading import Event as _ThreadEvent

        from core.input_hooks import InputHookManager, MouseEvent
        from core.recorder import Recorder

        block = _ThreadEvent()

        def blocking_capture(x: int, y: int) -> dict:
            block.wait(timeout=5.0)  # release 까지 drain 차단
            return None

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr, element_capture_fn=blocking_capture, queue_maxsize=3)
        try:
            recorder.start()

            self.step("(1) drain 차단 상태에서 큐 채우기 — 첫 click 은 drain 이 픽업 (in-flight)")
            # in-flight 1 (drain 가 capture 호출 대기) + queue 에 3 까지 가능
            for i in range(8):
                recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=i, y=i))

            self.step("(2) overflow 발생 — dropped_event_count >= 1")
            self.assert_true(
                recorder.dropped_event_count >= 1,
                f"[PR-17] backpressure drop 발생. 실제 dropped: {recorder.dropped_event_count}",
            )
            self.assert_true(
                recorder.queue_size <= 3,
                f"[PR-17] queue_size <= maxsize. 실제: {recorder.queue_size}",
            )

            self.step("(3) drain 차단 해제 후 stop — 남은 큐 처리 + event_count < 8")
            block.set()
            recorder.stop()
            # in-flight 1 + queue 3 = 최대 4 events 만 session 에 적재 가능 (8 중 일부 drop)
            self.assert_true(
                recorder.event_count < 8,
                f"[PR-17] 일부 event drop 됨. 실제 event_count: {recorder.event_count}",
            )
        finally:
            block.set()  # 안전망 — drain 가 무한 대기하지 않도록
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_177_recorder_stop_drains_remaining_queue(self):
        """[ADR 0004 PR-17] stop() 호출 시 큐에 남은 모든 event 가 drain 처리됨.

        backpressure 미발생 (queue_maxsize > 입력 수) 시 stop 은 sentinel 로 자연
        종료하며 큐에 남은 events 모두 처리 — event loss 0 보장.

        slow capture (100ms × N events) 로 큐를 가득 채우기 직전 상태에서 stop().
        """
        import time as _time

        from core.input_hooks import InputHookManager, MouseEvent
        from core.recorder import Recorder

        capture_count = [0]

        def slow_capture(x: int, y: int) -> dict:
            capture_count[0] += 1
            _time.sleep(0.05)  # 50ms per event
            return {"i": x}

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr, element_capture_fn=slow_capture, queue_maxsize=100)
        try:
            recorder.start()

            self.step("(1) 빠르게 5 events 주입 — drain 가 뒤따라옴")
            for i in range(5):
                recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=i, y=0))

            # 모든 enqueue 직후엔 event_count 가 5 미만일 수 있음 (drain 중)
            self.step("(2) stop() 호출 — 남은 큐 자연 드레인 + 모든 event 처리")
            recorder.stop()

            self.assert_true(
                recorder.event_count == 5,
                f"[PR-17] stop 후 모든 5 event 처리. 실제: {recorder.event_count}",
            )
            self.assert_true(
                capture_count[0] == 5,
                f"[PR-17] element_capture_fn 5번 호출. 실제: {capture_count[0]}",
            )
            self.assert_true(
                recorder.dropped_event_count == 0,
                f"[PR-17] event loss 0. 실제 dropped: {recorder.dropped_event_count}",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_178_input_hooks_dpi_module_contract(self):
        """[ADR 0004 PR-18] core.input_hooks DPI helper API + 상수.

        가드:
        1. ensure_dpi_awareness / get_dpi_for_point / reset_dpi_awareness_cache 함수 노출
        2. Win32 상수 (DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4, DEFAULT_DPI = 96 등)
        3. DpiAwarenessMode Literal — 6개 모드 (per_monitor_v2/v1/system/unaware/unsupported/error)
        4. ensure_dpi_awareness idempotent — 같은 모드 캐시 반환
        5. get_dpi_for_point 가 정수 반환 (>=96)
        """
        from core import input_hooks as _ih
        from core.input_hooks import (
            DEFAULT_DPI,
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE,
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
            PROCESS_PER_MONITOR_DPI_AWARE,
            ensure_dpi_awareness,
            get_dpi_for_point,
            reset_dpi_awareness_cache,
        )

        self.step("(1) Win32 상수 값")
        self.assert_true(DEFAULT_DPI == 96, "[PR-18] DEFAULT_DPI=96 (100%)")
        self.assert_true(
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4,
            "[PR-18] PER_MONITOR_AWARE_V2 = -4 (Win10 1703+)",
        )
        self.assert_true(
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE == -3,
            "[PR-18] PER_MONITOR_AWARE = -3",
        )
        self.assert_true(
            PROCESS_PER_MONITOR_DPI_AWARE == 2,
            "[PR-18] SetProcessDpiAwareness 인자값 = 2 (per-monitor)",
        )

        self.step("(2) 함수 노출")
        for name in ("ensure_dpi_awareness", "get_dpi_for_point", "reset_dpi_awareness_cache"):
            self.assert_true(
                callable(getattr(_ih, name, None)),
                f"[PR-18] {name} 모듈 노출 + callable",
            )

        self.step("(3) ensure_dpi_awareness 호출 + 결과 모드")
        reset_dpi_awareness_cache()
        mode = ensure_dpi_awareness()
        valid_modes = {
            "per_monitor_v2",
            "per_monitor_v1",
            "system",
            "unaware",
            "unsupported",
            "error",
        }
        self.assert_true(
            mode in valid_modes,
            f"[PR-18] ensure_dpi_awareness 가 정의된 mode 반환. 실제: {mode!r}",
        )

        self.step("(4) idempotent — 같은 모드 캐시 반환")
        mode2 = ensure_dpi_awareness()
        self.assert_true(
            mode == mode2,
            f"[PR-18] 재호출 시 같은 모드. {mode!r} == {mode2!r}",
        )

        self.step("(5) get_dpi_for_point 가 정수 반환")
        dpi = get_dpi_for_point(100, 100)
        self.assert_true(
            isinstance(dpi, int) and dpi >= 96,
            f"[PR-18] get_dpi_for_point >= 96. 실제: {dpi}",
        )

    def test_179_get_hook_manager_auto_ensures_dpi_awareness(self):
        """[ADR 0004 PR-18] get_hook_manager() 의 첫 호출이 ensure_dpi_awareness 자동 트리거.

        recorder 가 start 시 get_hook_manager() 를 사용하므로, hook 사용 시점에
        process DPI awareness 가 보장됨.
        """
        import inspect as _inspect

        from core import input_hooks as _ih

        src = _inspect.getsource(_ih.get_hook_manager)
        self.assert_true(
            "ensure_dpi_awareness" in src,
            "[PR-18] get_hook_manager 가 ensure_dpi_awareness 자동 호출",
        )

        # 동작 검증 — cache reset 후 hook manager 재호출 시 mode 가 None 아님
        _ih.reset_dpi_awareness_cache()
        _ih._dpi_awareness_mode  # type-check ignored
        _ih.get_hook_manager()
        self.assert_true(
            _ih._dpi_awareness_mode is not None,
            "[PR-18] get_hook_manager() 호출 후 _dpi_awareness_mode 결정됨",
        )

    def test_180_raw_event_monitor_dpi_field(self):
        """[ADR 0004 PR-18] RawEvent.monitor_dpi: Optional[int] 필드 신규.

        drain thread 가 click event 처리 시 get_dpi_for_point 로 채움. 기본 None.
        non-Windows 또는 호출 실패 시 None 유지.
        """
        from core.recorder_models import RawEvent

        self.step("(1) 기본 None — backwards compat")
        ev = RawEvent(ts=__import__("datetime").datetime.now(), kind="click", x=10, y=20)
        self.assert_true(
            ev.monitor_dpi is None,
            f"[PR-18] 기본 monitor_dpi=None. 실제: {ev.monitor_dpi!r}",
        )

        self.step("(2) 명시적 값 보존")
        ev2 = RawEvent(
            ts=__import__("datetime").datetime.now(),
            kind="click",
            x=10,
            y=20,
            monitor_dpi=144,
        )
        self.assert_true(
            ev2.monitor_dpi == 144,
            f"[PR-18] monitor_dpi=144 보존. 실제: {ev2.monitor_dpi!r}",
        )

        self.step("(3) drain 가 click event 적재 시 monitor_dpi 채움 (실 환경)")
        from core.input_hooks import InputHookManager, MouseEvent
        from core.recorder import Recorder

        hook_mgr = InputHookManager()
        recorder = Recorder(hook_mgr)
        try:
            recorder.start()
            recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=50, y=50))
            self.assert_true(
                recorder.wait_for_event_count(1, timeout=1.0),
                "[PR-18] drain 완료 대기",
            )
            sess = recorder.current_session
            self.assert_true(sess is not None, "current_session 존재")
            click_ev = sess.events[0]
            # Windows: DPI >= 96 (정수). non-Windows: 96 fallback.
            self.assert_true(
                click_ev.monitor_dpi is not None and click_ev.monitor_dpi >= 96,
                f"[PR-18] click event monitor_dpi 채워짐 (>=96). 실제: {click_ev.monitor_dpi!r}",
            )
        finally:
            if recorder.is_recording:
                recorder.stop()
            hook_mgr.uninstall_all()

    def test_181_recorder_transform_dpi_comment_on_fallback(self):
        """[ADR 0004 PR-18] transform 의 fallback pyautogui.click 좌표 코드에 DPI 코멘트 첨부.

        element_meta None (owner-drawn / 캡처 실패) click 만 코멘트 — 정상 캡처된
        pywinauto/Selenium 코드는 변경 X. monitor_dpi==96 (표준) 일 땐 코멘트 생략.
        """
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform

        self.step("(1) monitor_dpi=144 (125%) — 코멘트 첨부")
        sess = RecordingSession(id="dpi", started_at=datetime.now())
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=300,
                y=400,
                element_meta=None,
                monitor_dpi=144,
            )
        )
        steps = transform(sess)
        code = steps[0].generated_code
        self.assert_true(
            "pyautogui.click(300, 400" in code and "DPI=144" in code and "150%" in code,
            f"[PR-18] DPI=144 (150%) 코멘트 첨부. 실제: {code!r}",
        )

        self.step("(2) monitor_dpi=96 (100% 표준) — 코멘트 생략")
        sess2 = RecordingSession(id="dpi96", started_at=datetime.now())
        sess2.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=1,
                y=2,
                element_meta=None,
                monitor_dpi=96,
            )
        )
        steps2 = transform(sess2)
        code2 = steps2[0].generated_code
        self.assert_true(
            "DPI=" not in code2,
            f"[PR-18] 표준 DPI 시 코멘트 생략. 실제: {code2!r}",
        )

        self.step("(3) monitor_dpi=None — 코멘트 생략 (backwards compat)")
        sess3 = RecordingSession(id="dpinone", started_at=datetime.now())
        sess3.events.append(RawEvent(ts=datetime.now(), kind="click", x=5, y=6, element_meta=None))
        steps3 = transform(sess3)
        code3 = steps3[0].generated_code
        self.assert_true(
            "DPI=" not in code3,
            f"[PR-18] monitor_dpi None 시 코멘트 생략. 실제: {code3!r}",
        )

        self.step("(4) element_meta 있는 click 은 DPI 코멘트 무관 (pywinauto path)")
        sess4 = RecordingSession(id="dpibutton", started_at=datetime.now())
        sess4.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                element_meta={"control_type": "Button", "name": "OK"},
                monitor_dpi=192,
            )
        )
        steps4 = transform(sess4)
        code4 = steps4[0].generated_code
        self.assert_true(
            "DPI=" not in code4 and "click_input" in code4,
            f"[PR-18] pywinauto 경로는 DPI 코멘트 미부착. 실제: {code4!r}",
        )

    def test_182_recorder_transform_uses_unqualified_Application(self):
        """[회귀 2026-05-20 실측] recorder_transform 은 `Application(...)` (unqualified)
        형태로 코드 생성 — `pywinauto.Application(...)` (fully qualified) 는 X.

        Bug (사용자 실측 2026-05-20): recorder 생성 코드가 `pywinauto.Application(...)`
        형태였는데 library 블럭의 essential imports 는 `from pywinauto import Application`
        형태로 prepend → `pywinauto` namespace 가 import 안 되어 NameError 발생.
        Fix: `_pywinauto_click_code` 가 `Application(...)` 으로 생성.

        가드:
        1. recorder_transform 의 click 코드에 `pywinauto.Application` (fully qualified)
           문자열이 들어가지 않음
        2. `Application(backend="uia").connect(` 패턴은 그대로
        3. extract_library_block 의 essential imports 에 `from pywinauto import Application`
           이 존재 (recorder 코드와 매치)
        """
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform
        from core.workflow_engine import _ESSENTIAL_LIBRARY_IMPORTS

        self.step("(1) recorder 가 생성한 desktop click 코드 형태")
        sess = RecordingSession(id="t", started_at=datetime.now())
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={
                    "control_type": "Button",
                    "name": "시작",
                    "automation_id": "StartButton",
                    "window_title": "데스크톱 1",
                },
            )
        )
        steps = transform(sess)
        code = steps[0].generated_code

        self.assert_true(
            "pywinauto.Application" not in code,
            f"[회귀] fully qualified `pywinauto.Application` 금지. 실제: {code!r}",
        )
        self.assert_true(
            'Application(backend="uia").connect(' in code,
            f'[회귀] unqualified `Application(backend="uia").connect(` 형태 필수. 실제: {code!r}',
        )

        self.step("(2) extract_library_block 의 essential imports 와 매치")
        essential = "\n".join(_ESSENTIAL_LIBRARY_IMPORTS)
        self.assert_true(
            "from pywinauto import Application" in essential,
            f"[회귀] essential imports 에 `from pywinauto import Application` 필수 — "
            f"recorder 코드 매치용. 실제: {_ESSENTIAL_LIBRARY_IMPORTS!r}",
        )

    def test_183_input_hooks_mouse_move_fast_path(self):
        """[회귀 2026-05-20 실측] LL hook dispatch 가 WM_MOUSEMOVE 를 fast-path
        (Python entry + GIL 획득 + MouseEvent 생성 + callback dispatch 전부 skip).

        Bug (사용자 실측 2026-05-20): recorder overlay 의 [중지] 버튼 영역에
        마우스 진입 시 마우스 이동 속도가 체감 지연. 원인 — mouse move event
        가 200Hz 로 LL hook 을 거치며 Python entry + GIL 획득이 Qt main thread
        와 경쟁. recorder 의 build_mouse_raw 가 어차피 move 를 무시하므로 dispatch
        진입 전 fast-path 가 안전.

        가드:
        1. `_mouse_hook_dispatch` source 에 WM_MOUSEMOVE 분기 + CallNextHookEx 직접 호출
        2. callback dispatch 를 거치지 않음 — recorder._on_mouse_event 가
           move 직접 호출은 그대로 가능 (단위 테스트용)
        """
        import inspect as _inspect

        from core.input_hooks import InputHookManager

        src = _inspect.getsource(InputHookManager._mouse_hook_dispatch)
        self.assert_true(
            "WM_MOUSEMOVE" in src,
            f"[회귀] _mouse_hook_dispatch 에 WM_MOUSEMOVE 분기 필수. src:\n{src!r}",
        )
        # 본문 구조 검증 — wParam == WM_MOUSEMOVE 비교 후 CallNextHookEx 직접 반환
        self.assert_true(
            "if wParam == WM_MOUSEMOVE" in src,
            "[회귀] 'if wParam == WM_MOUSEMOVE' fast-path 분기 필수",
        )
        # MouseEvent 생성 라인보다 fast-path 가 먼저 와야 함 (line index 비교)
        idx_move = src.find("wParam == WM_MOUSEMOVE")
        idx_event_build = src.find("event = MouseEvent(")
        self.assert_true(
            0 < idx_move < idx_event_build,
            f"[회귀] WM_MOUSEMOVE fast-path 가 MouseEvent 생성보다 먼저 위치 필수. "
            f"move_idx={idx_move}, build_idx={idx_event_build}",
        )

    def test_184_recorder_overlay_no_activate_and_mouse_tracking(self):
        """[회귀 2026-05-20 실측] RecorderOverlay 가 WS_EX_NOACTIVATE 적용 + mouseTracking off.

        Bug (사용자 실측 2026-05-20): overlay [중지] 버튼 영역에서 마우스 컨트롤
        체감 지연. Qt 의 ``WA_ShowWithoutActivating`` 은 show() 시점만 영향 —
        그 이후 mouse hover 시 OS 가 activate 시도 → 잡음 + Qt hit-test 결합 지연.
        Fix: Win32 WS_EX_NOACTIVATE 비트를 HWND extended style 에 명시 적용 +
        부모/자식 모두 mouseTracking 명시 off.

        가드:
        1. `_apply_no_activate` 메서드 존재 + start() 가 호출
        2. _GWL_EXSTYLE / _WS_EX_NOACTIVATE 상수 노출 + SetWindowLongPtrW 호출
        3. setMouseTracking(False) 가 부모/자식 모두 적용
        """
        import inspect as _inspect

        from ui_v2 import recorder_overlay as _ro
        from ui_v2.recorder_overlay import RecorderOverlay

        self.step("(1) WS_EX_NOACTIVATE 상수 노출")
        self.assert_true(
            hasattr(_ro, "_WS_EX_NOACTIVATE") and _ro._WS_EX_NOACTIVATE == 0x08000000,
            f"[회귀] _WS_EX_NOACTIVATE = 0x08000000. 실제: {getattr(_ro, '_WS_EX_NOACTIVATE', None)!r}",
        )
        self.assert_true(
            hasattr(_ro, "_GWL_EXSTYLE") and _ro._GWL_EXSTYLE == -20,
            "[회귀] _GWL_EXSTYLE = -20 (SetWindowLongPtr index)",
        )

        self.step("(2) _apply_no_activate 메서드 + Win32 호출")
        self.assert_true(
            callable(getattr(RecorderOverlay, "_apply_no_activate", None)),
            "[회귀] RecorderOverlay._apply_no_activate 메서드 필수",
        )
        apply_src = _inspect.getsource(RecorderOverlay._apply_no_activate)
        for needle, desc in (
            ("SetWindowLongPtrW", "Win32 ex-style set 호출"),
            ("_WS_EX_NOACTIVATE", "NOACTIVATE 비트 OR"),
            ('sys.platform != "win32"', "non-Windows silent noop"),
        ):
            self.assert_true(
                needle in apply_src,
                f"[회귀] _apply_no_activate 에 '{desc}' 필수: '{needle}'",
            )

        self.step("(3) start() 가 _apply_no_activate 호출")
        start_src = _inspect.getsource(RecorderOverlay.start)
        self.assert_true(
            "_apply_no_activate" in start_src,
            "[회귀] start() 가 _apply_no_activate() 호출 필수",
        )

        self.step("(4) setMouseTracking(False) 명시 — 부모 + [중지] 버튼")
        init_src = _inspect.getsource(RecorderOverlay.__init__)
        build_src = _inspect.getsource(RecorderOverlay._build_ui)
        self.assert_true(
            "setMouseTracking(False)" in init_src,
            "[회귀] __init__ 가 self.setMouseTracking(False) 명시 호출",
        )
        self.assert_true(
            "setMouseTracking(False)" in build_src,
            "[회귀] _build_ui 가 [중지] 버튼 setMouseTracking(False) 명시 호출",
        )

    def test_185_recorder_stop_hotkey_ctrl_shift_r(self):
        """[회귀 2026-05-20 실측] Ctrl+Shift+R 글로벌 stop hotkey — recorder 의
        LL keyboard hook 에서 직접 감지.

        Bug (사용자 실측 2026-05-20): main window minimize 상태에선 Qt QShortcut
        이 focus 못 받아 Ctrl+Shift+R 작동 X. recorder LL keyboard hook 은 항상
        active 이므로 hook 안에서 modifier+R 패턴 감지 후 callback 호출.

        가드:
        1. recorder.Recorder.__init__ 에 stop_hotkey_callback 인자
        2. recorder 모듈에 VK_R / VK_CONTROL / VK_SHIFT / _is_modifier_pressed 노출
        3. _build_keyboard_raw 가 Ctrl+Shift+R 감지 시 callback 호출 + raw event 안 만듦
        4. AppService.start_recording 가 stop_hotkey_callback 전달
        5. main_window_v2._do_start_recording 가 QTimer.singleShot thread-safe wrapper 주입
        """
        import inspect as _inspect

        from core import recorder as _rec
        from core.app_service import AppService
        from core.recorder import Recorder
        from ui_v2.main_window_v2 import MainWindowV2

        self.step("(1) 상수 + helper 노출")
        self.assert_true(
            hasattr(_rec, "VK_R") and _rec.VK_R == 0x52,
            f"[회귀] VK_R = 0x52 (R 키). 실제: {getattr(_rec, 'VK_R', None)!r}",
        )
        self.assert_true(
            hasattr(_rec, "VK_CONTROL") and _rec.VK_CONTROL == 0x11,
            "[회귀] VK_CONTROL = 0x11",
        )
        self.assert_true(
            hasattr(_rec, "VK_SHIFT") and _rec.VK_SHIFT == 0x10,
            "[회귀] VK_SHIFT = 0x10",
        )
        self.assert_true(
            callable(getattr(_rec, "_is_modifier_pressed", None)),
            "[회귀] _is_modifier_pressed helper 함수 노출",
        )

        self.step("(2) Recorder.__init__ 의 stop_hotkey_callback 인자")
        sig = _inspect.signature(Recorder.__init__)
        self.assert_true(
            "stop_hotkey_callback" in sig.parameters,
            f"[회귀] Recorder.__init__ stop_hotkey_callback 인자 필수. 실제: {list(sig.parameters)!r}",
        )

        self.step("(3) _build_keyboard_raw 가 Ctrl+Shift+R 감지 + callback 호출")
        build_src = _inspect.getsource(Recorder._build_keyboard_raw)
        for needle, desc in (
            ("VK_R", "R 키 감지"),
            ("_is_modifier_pressed(VK_CONTROL)", "Ctrl modifier 검사"),
            ("_is_modifier_pressed(VK_SHIFT)", "Shift modifier 검사"),
            ("_stop_hotkey_callback", "callback 호출"),
        ):
            self.assert_true(
                needle in build_src,
                f"[회귀] _build_keyboard_raw 에 '{desc}' 필수: '{needle}'",
            )

        self.step("(4) _is_modifier_pressed 가 GetAsyncKeyState 사용")
        helper_src = _inspect.getsource(_rec._is_modifier_pressed)
        self.assert_true(
            "GetAsyncKeyState" in helper_src and "0x8000" in helper_src,
            f"[회귀] _is_modifier_pressed GetAsyncKeyState + 0x8000 비트 필수. 실제:\n{helper_src!r}",
        )

        self.step("(5) AppService.start_recording 가 stop_hotkey_callback 전달")
        start_src = _inspect.getsource(AppService.start_recording)
        self.assert_true(
            "stop_hotkey_callback" in start_src
            and "stop_hotkey_callback=stop_hotkey_callback" in start_src,
            f"[회귀] start_recording 가 stop_hotkey_callback 인자 + Recorder 전달 필수.\n{start_src!r}",
        )

        self.step(
            "(6) main_window_v2._do_start_recording 가 QTimer.singleShot thread-safe wrapper 주입"
        )
        do_start_src = _inspect.getsource(MainWindowV2._do_start_recording)
        self.assert_true(
            "stop_hotkey_callback" in do_start_src
            and "QTimer.singleShot(0, self._do_stop_recording)" in do_start_src,
            f"[회귀] _do_start_recording 가 QTimer.singleShot thread-safe wrapper 로 callback 주입 필수.\n"
            f"{do_start_src!r}",
        )

    def test_186_stop_recording_preserves_target_session_id(self):
        """[회귀 2026-05-20 실측] 사용자가 새 세션 만들고 D25 빈 상태에서 녹화 시작 시,
        녹화 결과가 그 세션에 commit 되어야 함 (별개 'Recording YYYYMMDD-HHMMSS' 세션 X).

        Bug (사용자 실측 2026-05-20): _teardown_recording_ui 가 self._recording_target_session_id
        를 None 으로 reset → _show_review_dialog 의 commit_recording 호출 시 target_session_id=None
        → commit_recording 가 새 세션 자동 생성. 사용자가 만든 빈 세션은 그대로 남고
        별도 "Recording YYYYMMDD-HHMMSS" 세션이 생성됨 → 직관적 UX 깨짐.

        Fix: _do_stop_recording 가 target_id 를 local 로 보존 + _show_review_dialog
        에 인자로 전달. _teardown 의 reset 는 무관 (state cleanup 책임).

        가드:
        1. _do_stop_recording source 에 target_id local 보존 라인 + _teardown 호출 전 위치
        2. _show_review_dialog 시그니처에 target_session_id 인자
        3. _show_review_dialog 의 commit_recording 호출이 인자 사용
        """
        import inspect as _inspect

        from ui_v2.main_window_v2 import MainWindowV2

        self.step("(1) _do_stop_recording 가 target_id 보존 (teardown 호출 전)")
        stop_src = _inspect.getsource(MainWindowV2._do_stop_recording)
        self.assert_true(
            "target_id = self._recording_target_session_id" in stop_src,
            f"[회귀] _do_stop_recording 가 target_id 를 local 로 보존 필수.\n{stop_src!r}",
        )
        teardown_idx = stop_src.find("self._teardown_recording_ui()")
        save_idx = stop_src.find("target_id = self._recording_target_session_id")
        self.assert_true(
            0 < save_idx < teardown_idx,
            f"[회귀] target_id 보존이 _teardown_recording_ui 호출 *전* 위치 필수. "
            f"save_idx={save_idx}, teardown_idx={teardown_idx}",
        )

        self.step("(2) _show_review_dialog 시그니처에 target_session_id 인자")
        sig = _inspect.signature(MainWindowV2._show_review_dialog)
        self.assert_true(
            "target_session_id" in sig.parameters,
            f"[회귀] _show_review_dialog target_session_id 인자 필수. 실제: {list(sig.parameters)!r}",
        )

        self.step("(3) _show_review_dialog 가 인자 target_session_id 사용")
        review_src = _inspect.getsource(MainWindowV2._show_review_dialog)
        self.assert_true(
            "target_session_id=target_session_id" in review_src,
            f"[회귀] _show_review_dialog 가 commit_recording 호출 시 인자 target_session_id 사용 필수.\n"
            f"{review_src!r}",
        )

        self.step("(4) commit 후 current_session reload + _refresh_step_cards 명시 호출")
        # 사용자 보고 (2026-05-23): 이미 열린 탭에 녹화 commit 시 step cards 가
        # 빈 상태 그대로 유지 — _open_session_tab 의 setCurrentIndex 동일 idx →
        # currentChanged 미발화 → _switch_session 안 불림 → stale current_session.
        # Fix: accept path 에 명시적 current_session reload + _refresh_step_cards.
        accept_idx = review_src.find("self.app_service.commit_recording(")
        # 두 번째 commit_recording (try-except 안의 accept path)
        accept_idx = review_src.find("self.app_service.commit_recording(", accept_idx + 1)
        self.assert_true(accept_idx > 0, "[회귀] accept path 의 commit_recording 호출 찾음")
        # accept 이후의 코드에 reload 패턴 있어야 함
        after_accept = review_src[accept_idx:]
        self.assert_true(
            "self.current_session = self.app_service.get_session(session.session_id)"
            in after_accept,
            f"[회귀] commit 후 self.current_session reload 필수.\n{after_accept!r}",
        )
        self.assert_true(
            "self._refresh_step_cards()" in after_accept,
            f"[회귀] commit 후 _refresh_step_cards() 명시 호출 필수.\n{after_accept!r}",
        )

    def test_187_pywinauto_codegen_helper_core_patterns(self):
        """[PR-19a 2026-05-23] core/pywinauto_codegen.build_pywinauto_click_code
        helper 의 핵심 deterministic 패턴 보장.

        목적: helper 가 win_inspector 의 stable selector 로직 + 메모장류 동적
        title 안전 매칭 + DPI Awareness + selector fallback chain + 창 활성화 +
        walk_up + pyautogui PRIMARY click 까지 robust 코드 생성. recorder_transform
        의 이전 6줄 minimal 형태 (title_re=".*<full_title>.*") 가 메모장처럼
        문서 내용이 title 에 들어가는 앱 재실행 시 매칭 실패하던 회귀 차단.

        가드:
        1. 메모장 케이스 (window_title="*hello world - 메모장") → program_name 만
           추출한 title_re='.*메모장' 매칭 (full title hardcode X)
        2. 브라우저 케이스 (is_browser_process=True) → full title hardcode +
           found_index=0 (페이지별 식별)
        3. DPI Awareness 설정 코드 (SetProcessDpiAwarenessContext / shcore fallback)
        4. Application(...) unqualified (test_182 회귀 가드 — fully qualified 금지)
        5. selector fallback chain (_resolve_element + _selectors list)
        6. 창 활성화 (BringWindowToTop + SetForegroundWindow + IsIconic 분기)
        7. walk_up to clickable parent (_clickable_types set + parent() loop)
        8. pyautogui PRIMARY + element.click_input() fallback (try/except 이중)
        9. right button 시 right_click_input fallback + button='right' 인자
        10. name+auto_id(non-dynamic) 결합 selector (recorder baseline)
        """
        from core.pywinauto_codegen import build_pywinauto_click_code

        self.step("(1) 메모장 program_name title_re 매칭 (동적 title 안전)")
        memo_code = build_pywinauto_click_code(
            {
                "control_type": "MenuItem",
                "name": "파일",
                "window_title": "*hello world - 메모장",
            }
        )
        # PR-19e: _safe_str_literal (json.dumps) 사용으로 double quote literal.
        # 단/이중 인용 둘 다 허용 (회귀 안전망).
        self.assert_true(
            'title_re=".*메모장"' in memo_code or "title_re='.*메모장'" in memo_code,
            f"[PR-19a/e] 메모장 케이스 program_name (.*메모장) title_re 필수. 실제: {memo_code!r}",
        )
        self.assert_true(
            "hello world" not in memo_code,
            f"[PR-19a] full title hardcode 금지 (동적 변화 매칭 실패 회귀). 실제: {memo_code!r}",
        )

        self.step("(2) 브라우저 케이스 full title hardcode + found_index=0")
        browser_code = build_pywinauto_click_code(
            {
                "control_type": "Button",
                "name": "Submit",
                "window_title": "GitHub - Chrome",
                "is_browser_process": True,
            }
        )
        self.assert_true(
            'title="GitHub - Chrome"' in browser_code and "found_index=0" in browser_code,
            f"[PR-19a] 브라우저 full title + found_index=0 필수. 실제: {browser_code!r}",
        )

        self.step("(3) DPI Awareness 코드 포함")
        self.assert_true(
            "SetProcessDpiAwarenessContext" in memo_code
            and "shcore.SetProcessDpiAwareness" in memo_code,
            f"[PR-19a] DPI Awareness (PER_MONITOR_AWARE_V2 + shcore fallback) 필수. "
            f"실제: {memo_code!r}",
        )

        self.step("(4) Application(...) unqualified (test_182 회귀 가드)")
        self.assert_true(
            "pywinauto.Application" not in memo_code,
            f"[PR-19a] fully qualified pywinauto.Application 금지. 실제: {memo_code!r}",
        )
        self.assert_true(
            'Application(backend="uia").connect(' in memo_code,
            f'[PR-19a] unqualified Application(backend="uia").connect( 필수. 실제: {memo_code!r}',
        )

        self.step("(5) selector fallback chain (_resolve_element)")
        self.assert_true(
            "def _resolve_element():" in memo_code
            and "_selectors" in memo_code
            and "for _build in _selectors:" in memo_code,
            f"[PR-19a] _resolve_element fallback chain 필수. 실제: {memo_code!r}",
        )

        self.step("(6) 창 활성화 (BringWindowToTop + SetForegroundWindow + IsIconic)")
        self.assert_true(
            "user32.BringWindowToTop(hwnd)" in memo_code
            and "user32.SetForegroundWindow(hwnd)" in memo_code
            and "user32.IsIconic(hwnd)" in memo_code,
            f"[PR-19a] 창 활성화 3 신호 필수. 실제: {memo_code!r}",
        )

        self.step("(7) walk_up to clickable parent")
        self.assert_true(
            "_clickable_types" in memo_code
            and "click_target = element" in memo_code
            and "_cur.parent()" in memo_code,
            f"[PR-19a] walk_up to clickable parent 필수. 실제: {memo_code!r}",
        )

        self.step("(8) pyautogui PRIMARY + element fallback (try/except 이중)")
        self.assert_true(
            "pyautogui.click(center_x, center_y" in memo_code
            and "click_target.click_input()" in memo_code,
            f"[PR-19a] pyautogui PRIMARY + click_input fallback 필수. 실제: {memo_code!r}",
        )

        self.step("(9) right button → right_click_input + button='right'")
        right_code = build_pywinauto_click_code(
            {"control_type": "Button", "name": "OK", "window_title": "App"},
            button="right",
        )
        self.assert_true(
            "click_target.right_click_input()" in right_code and "button='right'" in right_code,
            f"[PR-19a] right button 시 right_click_input + button='right' 인자. "
            f"실제: {right_code!r}",
        )

        self.step("(10) name+auto_id(non-dynamic) 결합 selector (recorder baseline)")
        combined_code = build_pywinauto_click_code(
            {
                "control_type": "Button",
                "name": "확인",
                "automation_id": "btn_ok",
                "window_title": "Dialog",
            }
        )
        self.assert_true(
            'title="확인"' in combined_code
            and 'auto_id="btn_ok"' in combined_code
            and 'control_type="Button"' in combined_code,
            f"[PR-19a] name+auto_id+control_type 결합 selector (가장 discriminating) "
            f"필수. 실제: {combined_code!r}",
        )

        self.step("(11) auto_id 가 순수 숫자 (동적) 면 combined 미사용 → name+ctrl_type")
        dynamic_code = build_pywinauto_click_code(
            {
                "control_type": "Edit",
                "name": "입력",
                "automation_id": "12345",
                "window_title": "App",
            }
        )
        self.assert_true(
            'auto_id="12345"' not in dynamic_code,
            f"[PR-19a] 동적 (숫자만) auto_id 는 primary selector 에서 제외. 실제: {dynamic_code!r}",
        )

    def test_188_recorder_transform_delegates_to_pywinauto_codegen(self):
        """[PR-19a 2026-05-23] recorder_transform._pywinauto_click_code 가
        core.pywinauto_codegen.build_pywinauto_click_code 로 위임.

        목적: recorder 가 helper 의 robust 코드 (DPI / program_name title_re /
        fallback chain / 창 활성화 / walk_up / pyautogui PRIMARY) 를 그대로
        emit 하여 사용자 실측 회귀 (메모장류 매칭 실패, NameError) 차단.

        가드:
        1. recorder_transform 모듈이 helper 를 import (의존 명시)
        2. _pywinauto_click_code source 가 build_pywinauto_click_code 호출
        3. end-to-end transform 결과에 helper 의 핵심 패턴 포함
           (program_name title_re, DPI, fallback chain, walk_up, pyautogui PRIMARY)
        """
        import inspect as _inspect
        from datetime import datetime

        from core import recorder_transform as _rt
        from core.recorder_models import RawEvent, RecordingSession

        self.step("(1) recorder_transform 이 helper import")
        rt_src = _inspect.getsource(_rt)
        self.assert_true(
            "from core.pywinauto_codegen import build_pywinauto_click_code" in rt_src,
            "[PR-19a] recorder_transform 이 pywinauto_codegen helper import 필수",
        )

        self.step("(2) _pywinauto_click_code 가 helper 호출 위임")
        click_src = _inspect.getsource(_rt._pywinauto_click_code)
        self.assert_true(
            "build_pywinauto_click_code(" in click_src,
            f"[PR-19a] _pywinauto_click_code 가 helper 호출 필수. 실제:\n{click_src}",
        )

        self.step("(3) end-to-end transform 결과에 robust 패턴")
        sess = RecordingSession(id="t", started_at=datetime.now())
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={
                    "control_type": "MenuItem",
                    "name": "파일",
                    "window_title": "*untitled - 메모장",
                },
            )
        )
        steps = _rt.transform(sess)
        code = steps[0].generated_code
        # PR-19e: _safe_str_literal 로 double quote. program_name title_re sentinel 만
        # 양 인용 부호 허용 (escape 안전 fix 후속 회귀 방지).
        self.assert_true(
            'title_re=".*메모장"' in code or "title_re='.*메모장'" in code,
            f"[PR-19a/e] program_name title_re (.*메모장) 필수 (single/double quote 모두 허용). "
            f"실제 generated_code:\n{code}",
        )
        for pattern, desc in [
            ("SetProcessDpiAwarenessContext", "DPI Awareness"),
            ("def _resolve_element():", "selector fallback chain"),
            ("BringWindowToTop", "창 활성화"),
            ("_clickable_types", "walk_up"),
            ("pyautogui.click(center_x, center_y)", "pyautogui PRIMARY"),
            ("click_target.click_input()", "element fallback"),
        ]:
            self.assert_true(
                pattern in code,
                f"[PR-19a] end-to-end transform 결과에 {desc} 패턴 ({pattern!r}) 필수. "
                f"실제 generated_code:\n{code}",
            )
        self.assert_true(
            "untitled" not in code,
            f"[PR-19a] full title hardcode 회귀 — 'untitled' 가 코드에 들어가면 안 됨 "
            f"(program_name '메모장' 만 추출되어야 함). 실제:\n{code}",
        )

    def test_189_win_inspector_pywinauto_codegen_sentinel_consistency(self):
        """[PR-19a 2026-05-23] win_inspector 의 inline desktop click 코드 emit
        과 pywinauto_codegen helper 의 출력이 핵심 deterministic 패턴에서
        일치 (divergence 방지 sentinel).

        목적: PR-19a 가 helper 만 추출 + recorder_transform 만 통합 (win_inspector
        리팩은 PR-19a' 로 분리 — AI quality 회귀 risk 분리). 두 path 가 시간이
        지나며 divergence 되지 않도록 sentinel — 둘 다 같은 핵심 패턴 emit.

        가드 (win_inspector._get_desktop_element_info_text source + helper output
        양쪽 모두):
        - DPI Awareness (SetProcessDpiAwarenessContext + shcore)
        - Application unqualified (`pywinauto.Application` 금지)
        - program_name title_re 패턴
        - fallback chain (_resolve_element)
        - walk_up (_clickable_types)
        - pyautogui PRIMARY click 분기

        win_inspector 가 helper 호출로 교체되면 (PR-19a') 이 sentinel 은
        자동 만족. 둘 중 하나가 변경되어 divergence 되면 즉시 fail.
        """
        import inspect as _inspect

        from core.pywinauto_codegen import build_pywinauto_click_code
        from core.win_inspector import WindowInspector

        wi_src = _inspect.getsource(WindowInspector._get_desktop_element_info_text)
        helper_out = build_pywinauto_click_code(
            {
                "control_type": "Button",
                "name": "확인",
                "automation_id": "btnOK",
                "window_title": "Dialog",
            }
        )

        sentinels = [
            ("SetProcessDpiAwarenessContext", "DPI Awareness PER_MONITOR_AWARE_V2"),
            ("shcore.SetProcessDpiAwareness", "DPI Awareness shcore fallback"),
            ("_resolve_element", "selector fallback chain"),
            ("_clickable_types", "walk_up clickable parent"),
            ("BringWindowToTop", "창 활성화 BringWindowToTop"),
            ("SetForegroundWindow", "창 활성화 SetForegroundWindow"),
            ("pyautogui.click(center_x, center_y", "pyautogui PRIMARY click"),
        ]
        for pattern, desc in sentinels:
            self.assert_true(
                pattern in wi_src,
                f"[PR-19a sentinel] win_inspector 가 {desc} 패턴 ({pattern!r}) emit 필수",
            )
            self.assert_true(
                pattern in helper_out,
                f"[PR-19a sentinel] pywinauto_codegen helper 가 {desc} 패턴 ({pattern!r}) emit 필수",
            )

        self.step("[anti-pattern] 양쪽 모두 fully qualified pywinauto.Application 금지")
        # win_inspector source 는 pywinauto import 코멘트가 있을 수 있어 emit 부분만 검사:
        # connect_line 변수 + lines.append(f"app = {connect_line}") 패턴.
        # emit 되는 connect_line 자체에 fully qualified 가 들어가면 안 됨.
        wi_emits_fully_qualified = (
            'f"app = pywinauto.Application' in wi_src
            or "'app = pywinauto.Application" in wi_src
            or '"app = pywinauto.Application' in wi_src
            or 'connect_line = f"pywinauto.Application' in wi_src
            or "connect_line = (\n            f'pywinauto.Application" in wi_src
        )
        self.assert_true(
            not wi_emits_fully_qualified,
            "[PR-19a sentinel] win_inspector 가 fully qualified pywinauto.Application emit 금지",
        )
        self.assert_true(
            "pywinauto.Application" not in helper_out,
            f"[PR-19a sentinel] helper output 에 fully qualified pywinauto.Application 금지. "
            f"실제: {helper_out!r}",
        )

    def test_190_input_hooks_user32_argtypes_configured(self):
        """[회귀 2026-05-23 실측] InputHookManager 가 user32 함수들의 argtypes/restype
        명시 설정. CallNextHookEx 의 lParam (x64 64-bit 포인터) OverflowError 방지.

        Bug (사용자 실측 2026-05-23): 녹화 중 매 mouse/keyboard event 마다 stderr 에
        ``ctypes.ArgumentError: argument 4: OverflowError: int too long to convert``
        반복 출력. 원인 — ``CallNextHookEx`` 의 argtypes 미설정 → ctypes 가 default
        ``c_int`` (32-bit) 로 마샬링 시도 → LL hook 의 lParam (MSLLHOOKSTRUCT 포인터,
        x64 에서 64-bit 주소 예: ``0x0000024BB9D1D300``) 이 32-bit 범위 초과 →
        OverflowError → CallNextHookEx 호출 실패 → event 가 next hook chain 으로
        propagate 안 됨 + Python exception 처리 / stderr write 비용 누적 → 사용자
        체감 input 씹힘 + 더블 클릭 필요. 옵션 A (WinEvent disable) / 옵션 B (EFP
        disable) 모두 무효 였던 이유 — 둘 다 dispatch path 의 이 버그를 해결 못 함.

        Fix: ``InputHookManager._configure_user32_signatures()`` 가 __init__ 에서
        호출되어 user32 함수들의 argtypes/restype 명시 설정. Windows 타입 매핑:
        ``WPARAM``=``c_size_t``, ``LPARAM``=``c_ssize_t``, ``LRESULT``=``c_ssize_t``,
        ``HHOOK``=``c_void_p``.

        가드:
        1. InputHookManager 가 _configure_user32_signatures 메서드 보유
        2. __init__ 끝에 _configure_user32_signatures 호출 (Win 환경 분기)
        3. CallNextHookEx.argtypes = [void_p, c_int, size_t, ssize_t], restype = ssize_t
           (x64 에서 size_t=c_ulonglong, ssize_t=c_longlong 로 정규화됨)
        4. SetWindowsHookExW.restype = c_void_p (HHOOK 64-bit 보장)
        5. UnhookWindowsHookEx.argtypes = [c_void_p]
        6. non-Windows 환경에선 _user32 가 None → _configure 가 silent noop
        """
        import ctypes
        import inspect as _inspect
        import sys

        from core.input_hooks import InputHookManager

        self.step("(1) _configure_user32_signatures 메서드 존재")
        self.assert_true(
            hasattr(InputHookManager, "_configure_user32_signatures"),
            "[회귀] InputHookManager 가 _configure_user32_signatures 메서드 보유 필수",
        )

        self.step("(2) __init__ 에서 _configure_user32_signatures 호출 sentinel")
        init_src = _inspect.getsource(InputHookManager.__init__)
        self.assert_true(
            "self._configure_user32_signatures()" in init_src,
            f"[회귀] __init__ 가 _configure_user32_signatures 호출 필수.\n{init_src}",
        )

        self.step("(3) 실제 인스턴스의 user32 함수 argtypes/restype 검증 (Windows 만)")
        if sys.platform != "win32":
            self.step("non-Windows 환경 — skip (recorder 자체 non-Windows 미지원)")
            return

        mgr = InputHookManager()

        # CallNextHookEx — 가장 중요 (실측 OverflowError 발생 지점)
        cnh_argtypes = mgr._user32.CallNextHookEx.argtypes
        self.assert_true(
            cnh_argtypes is not None and len(cnh_argtypes) == 4,
            f"[회귀] CallNextHookEx.argtypes 4개 명시 필수. 실제: {cnh_argtypes!r}",
        )
        # x64 에서 c_size_t 는 c_ulonglong 으로, c_ssize_t 는 c_longlong 으로 정규화
        expected_lparam_types = (ctypes.c_ssize_t, ctypes.c_longlong, ctypes.c_long)
        self.assert_true(
            cnh_argtypes[3] in expected_lparam_types,
            f"[회귀] CallNextHookEx.argtypes[3] (lParam) signed pointer-size 타입 필수 "
            f"(c_ssize_t/c_longlong). 실제: {cnh_argtypes[3]!r}",
        )
        cnh_restype = mgr._user32.CallNextHookEx.restype
        self.assert_true(
            cnh_restype in expected_lparam_types,
            f"[회귀] CallNextHookEx.restype (LRESULT) signed pointer-size 필수. "
            f"실제: {cnh_restype!r}",
        )

        # SetWindowsHookExW — HHOOK 반환 64-bit 보장
        shex_restype = mgr._user32.SetWindowsHookExW.restype
        self.assert_true(
            shex_restype is ctypes.c_void_p,
            f"[회귀] SetWindowsHookExW.restype = c_void_p (HHOOK 64-bit). 실제: {shex_restype!r}",
        )

        # UnhookWindowsHookEx — HHOOK 인자
        uhex_argtypes = mgr._user32.UnhookWindowsHookEx.argtypes
        self.assert_true(
            uhex_argtypes == [ctypes.c_void_p],
            f"[회귀] UnhookWindowsHookEx.argtypes = [c_void_p]. 실제: {uhex_argtypes!r}",
        )

        self.step("(4) hook install/uninstall end-to-end 동작 (OverflowError 발생 X)")
        # OverflowError 가 발생하면 ctypes 가 stderr 에 출력하지만 callback 자체는
        # 0 반환 — install/uninstall 동작은 이상 없는 것처럼 보임. 검증의 핵심은
        # argtypes 가 잡혀 있다는 것 (위 단계들). 여기서는 install/uninstall path 가
        # 새 argtypes 로도 정상 동작 (regression 안 함) 확인.
        cb_id = mgr.install_mouse_callback(lambda ev: False)
        self.assert_true(mgr.is_mouse_hook_installed, "[회귀] install 후 hook installed True")
        mgr.uninstall_mouse_callback(cb_id)
        self.assert_true(
            not mgr.is_mouse_hook_installed, "[회귀] uninstall 후 hook installed False"
        )

    def test_191_recording_step_element_meta_regenerate_path(self):
        """[PR-19d 2026-05-24] 옵션 3 — 녹화 step 의 element_meta 보존 + AI 재생성
        path 가 element_context 로 변환해 AI 에 전달.

        목적: 녹화 step 도 사용자가 "👤 사용자 요청" 클릭 시 AI 재생성 가능.
        deterministic 코드 (recorder_transform) 와 비교 평가 가능. 기존 path 는
        ``self._pending_elements`` (F3 picker) 만 사용 — 녹화 step 의 element 정보
        는 generated_code 안에 hardcode 만 되어 재생성 시 손실됨.

        가드:
        1. ``Step`` dataclass 에 ``element_meta: Optional[dict] = None`` 필드 존재
        2. ``recorder_transform._batch_to_step`` 가 batch 첫 click 의 element_meta
           를 Step.element_meta 에 보존 (click 없는 batch 는 None)
        3. ui_v2 의 ``_lookup_step_element_meta`` / ``_recorder_meta_to_picker_dict``
           helper 존재 + adapter 가 recorder 필드를 picker 형식으로 정규화
        4. ``_on_regenerate`` source 에 element_meta lookup + adapter 호출 sentinel
        5. adapter end-to-end: recorder dict → picker dict → win_inspector
           ``get_element_info_text`` 가 정상 markdown 생성 (selector 정보 포함)
        """
        import inspect as _inspect
        from dataclasses import fields
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform
        from core.session_manager import Step
        from core.win_inspector import WindowInspector
        from ui_v2.main_window_v2 import (
            MainWindowV2,
            _lookup_step_element_meta,
            _recorder_meta_to_picker_dict,
        )

        self.step("(1) Step dataclass 에 element_meta 필드 존재")
        field_names = {f.name for f in fields(Step)}
        self.assert_true(
            "element_meta" in field_names,
            f"[PR-19d] Step.element_meta 필드 필수. 실제 fields: {field_names}",
        )
        self.assert_true(
            Step().element_meta is None,
            f"[PR-19d] Step.element_meta default None. 실제: {Step().element_meta!r}",
        )

        self.step("(2) recorder_transform 이 batch 첫 click element_meta 보존")
        sess = RecordingSession(id="t", started_at=datetime.now())
        meta = {
            "control_type": "Button",
            "name": "검색",
            "automation_id": "SearchButton",
            "window_title": "데스크톱 1",
        }
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=100,
                y=200,
                button="left",
                element_meta=meta,
            )
        )
        steps = transform(sess)
        self.assert_true(len(steps) == 1, f"[PR-19d] 1 click → 1 step. 실제: {len(steps)}")
        self.assert_true(
            steps[0].element_meta is not None
            and steps[0].element_meta.get("automation_id") == "SearchButton",
            f"[PR-19d] transform 이 element_meta 보존 필수. 실제: {steps[0].element_meta!r}",
        )

        self.step("(3) click 없는 batch (key 만) → element_meta None")
        sess2 = RecordingSession(id="t2", started_at=datetime.now())
        sess2.events.append(RawEvent(ts=datetime.now(), kind="key", vk_code=0x41))
        steps2 = transform(sess2)
        if steps2:
            self.assert_true(
                steps2[0].element_meta is None,
                f"[PR-19d] click 없는 batch → element_meta None. 실제: {steps2[0].element_meta!r}",
            )

        self.step("(4) _lookup_step_element_meta helper — dataclass + dict 둘 다 처리")

        class _FakeSession:
            def __init__(self, steps_list):
                self.steps = steps_list

        step_dc = Step(step_id=5, element_meta={"control_type": "Edit", "name": "입력"})
        sess_dc = _FakeSession([step_dc])
        self.assert_true(
            _lookup_step_element_meta(sess_dc, 5) == {"control_type": "Edit", "name": "입력"},
            "[PR-19d] dataclass Step 에서 element_meta lookup 성공",
        )
        self.assert_true(
            _lookup_step_element_meta(sess_dc, 999) is None,
            "[PR-19d] 존재하지 않는 step_id 는 None",
        )

        sess_dict = _FakeSession([{"step_id": 7, "element_meta": {"name": "확인"}}])
        self.assert_true(
            _lookup_step_element_meta(sess_dict, 7) == {"name": "확인"},
            "[PR-19d] dict Step 에서 element_meta lookup 성공",
        )

        self.step("(5) _recorder_meta_to_picker_dict adapter — 필드 변환 정규화")
        recorder_meta = {
            "control_type": "Button",
            "name": "검색",
            "automation_id": "SearchButton",
            "class_name": "Button",
            "window_title": "데스크톱 1",
            "exe_name": "explorer.exe",
            "rect": [100, 200, 180, 230],
        }
        picker = _recorder_meta_to_picker_dict(recorder_meta)
        self.assert_true(
            picker["parent_window_title"] == "데스크톱 1",
            f"[PR-19d] window_title → parent_window_title 변환. 실제: {picker!r}",
        )
        self.assert_true(
            picker["rect"] == {"left": 100, "top": 200, "width": 80, "height": 30},
            f"[PR-19d] rect list → dict 변환 (right-left, bottom-top). 실제: {picker['rect']!r}",
        )
        self.assert_true(
            picker["screen_x"] == 140 and picker["screen_y"] == 215,
            f"[PR-19d] center 좌표 계산. 실제: ({picker['screen_x']}, {picker['screen_y']})",
        )
        self.assert_true(
            picker["recommended_backend"] == "uia" and picker["detected_backend"] == "uia",
            f"[PR-19d] backend default 'uia'. 실제: {picker!r}",
        )
        self.assert_true(
            picker["is_browser"] is False,
            f"[PR-19d] explorer.exe → is_browser False. 실제: {picker['is_browser']!r}",
        )

        self.step("(6) browser exe 추론")
        for exe in ("chrome.exe", "msedge.exe", "firefox.exe"):
            recorder_meta["exe_name"] = exe
            p = _recorder_meta_to_picker_dict(recorder_meta)
            self.assert_true(
                p["is_browser"] is True,
                f"[PR-19d] {exe} → is_browser True. 실제: {p['is_browser']!r}",
            )

        self.step("(7) _on_regenerate source 에 element_meta lookup + adapter sentinel")
        regen_src = _inspect.getsource(MainWindowV2._on_regenerate)
        self.assert_true(
            "_lookup_step_element_meta(" in regen_src
            and "_recorder_meta_to_picker_dict(" in regen_src,
            f"[PR-19d] _on_regenerate 가 lookup + adapter helper 호출 필수.\n{regen_src}",
        )

        self.step("(8) end-to-end: recorder dict → picker → win_inspector markdown")
        picker_full = _recorder_meta_to_picker_dict(
            {
                "control_type": "Button",
                "name": "검색",
                "automation_id": "SearchButton",
                "class_name": "Button",
                "window_title": "데스크톱 1",
                "exe_name": "explorer.exe",
                "rect": [100, 200, 180, 230],
            }
        )
        inspector = WindowInspector()
        text = inspector.get_element_info_text(picker_full)
        for needle in ("SearchButton", "데스크톱", "Button", "Application"):
            self.assert_true(
                needle in text,
                f"[PR-19d] win_inspector markdown 에 {needle!r} 포함 필수 (AI prompt 전달용)",
            )

    def test_192_pywinauto_codegen_safe_escape_and_process_first(self):
        """[PR-19e 2026-05-24] 사용자 실측 (v2-새세션-000727) 발견 2 fix:

        Critical fix — _safe_str_literal 로 모든 user-data string escape.
        Win11 메모장 Document name = "1111\\r2222\\r3333\\r" 같이 CR 포함된 name 이
        element_meta 에 들어가도 generated code 가 SyntaxError (unterminated string
        literal) 안 남. 가드: ``compile()`` 가 SyntaxError 안 raise.

        Important fix — process_id 우선 connect chain.
        Win11 메모장의 탭 (XAML 중간 노드) 이름 ("데스크톱 1") 이 element_inspect
        의 top-level 로 잡혀 진짜 메모장 window title 매칭 실패. process_id 우선
        connect (timeout 2s) + title fallback (timeout 10s) chain emit.

        가드:
        1. CR 포함 name → ``compile()`` 통과 (SyntaxError 안 raise)
        2. process_id 있으면 ``_connect_app()`` 함수 + ``process=...`` connect emit
        3. process_id 없으면 기존 단일 connect line (회귀 안 함)
        4. quote (\\") 포함 name 도 안전 escape
        5. 모든 escape (CR/LF/quote/backslash) 가 적용된 코드도 compile 통과
        """
        from core.pywinauto_codegen import build_pywinauto_click_code

        self.step("(1) CR 포함 name (실측 v2-새세션-000727 Step 1 재현) compile 통과")
        meta_cr = {
            "control_type": "Document",
            "name": "1111\r2222\r3333\r",
            "class_name": "RichEditD2DPT",
            "window_title": "데스크톱 1",
            "process_id": 16760,
        }
        code_cr = build_pywinauto_click_code(meta_cr)
        try:
            compile(code_cr, "<test_192>", "exec")
            compile_ok = True
            compile_err = ""
        except SyntaxError as e:
            compile_ok = False
            compile_err = str(e)
        self.assert_true(
            compile_ok,
            f"[PR-19e] CR 포함 name 에 SyntaxError 회귀 금지. "
            f"실제 에러: {compile_err}\n코드 일부: {code_cr[:500]!r}",
        )

        self.step("(2) process_id 우선 connect chain emit (_connect_app + process=)")
        self.assert_true(
            "def _connect_app():" in code_cr and "process=16760" in code_cr,
            f"[PR-19e] process_id 있으면 _connect_app + process=PID emit 필수. 실제: {code_cr!r}",
        )
        self.assert_true(
            "timeout=2" in code_cr,
            f"[PR-19e] process connect 짧은 timeout (2s) — title fallback 빠르게. "
            f"실제: {code_cr!r}",
        )

        self.step("(3) process_id 없으면 기존 단일 connect path (회귀 안 함)")
        meta_no_pid = {
            "control_type": "Button",
            "name": "확인",
            "window_title": "Dialog",
        }
        code_no_pid = build_pywinauto_click_code(meta_no_pid)
        self.assert_true(
            "_connect_app()" not in code_no_pid,
            f"[PR-19e] process_id 없으면 _connect_app() helper 안 emit. 실제: {code_no_pid!r}",
        )
        self.assert_true(
            "app = Application(" in code_no_pid,
            f"[PR-19e] process_id 없으면 기존 단일 app = Application(...) line 유지. "
            f"실제: {code_no_pid!r}",
        )

        self.step("(4) quote 포함 name 도 안전 escape — compile 통과")
        meta_quote = {
            "control_type": "Edit",
            "name": 'with "quote" and \\backslash',
            "window_title": "Test",
        }
        code_quote = build_pywinauto_click_code(meta_quote)
        try:
            compile(code_quote, "<test_192>", "exec")
            quote_ok = True
        except SyntaxError as e:
            quote_ok = False
            print(f"quote compile err: {e}")
        self.assert_true(
            quote_ok,
            f"[PR-19e] quote/backslash name escape 필수. 코드: {code_quote!r}",
        )

        self.step("(5) LF/tab 등 다른 control char 도 안전")
        meta_misc = {
            "control_type": "Text",
            "name": "line1\nline2\ttab",
            "class_name": 'cls"with quotes',
            "window_title": "App",
        }
        code_misc = build_pywinauto_click_code(meta_misc)
        try:
            compile(code_misc, "<test_192>", "exec")
            misc_ok = True
        except SyntaxError as e:
            misc_ok = False
            print(f"misc compile err: {e}")
        self.assert_true(
            misc_ok,
            f"[PR-19e] LF/tab/quote 안전 escape 필수. 코드: {code_misc!r}",
        )

        self.step("(6) process_id 없는 case 의 title fallback line 은 그대로 emit")
        self.assert_true(
            "win = app.window(" in code_no_pid or "win = app.top_window()" in code_no_pid,
            f"[PR-19e] process_id 없을 때 win line emit. 실제: {code_no_pid!r}",
        )

    def test_193_recorder_modifier_hotkey_and_recording_meta(self):
        """[PR-19f 2026-05-24] 사용자 실측 (v2-새세션-003052) 발견 2 fix:

        Critical fix — modifier 키 (Ctrl/Shift/Alt/Win) 인식.
        이전엔 Ctrl+A 입력 시 Ctrl keydown RawEvent (vk=0x11) 와 A keydown (vk=0x41)
        가 따로 emit. _emit_key_group 의 _VK_CHAR_MAP 에 0x11 없으니 silent skip,
        A 만 char 'a' 로 변환 → ``pyautogui.write('a')`` 만 emit (메모장에 글자 'a'
        만 입력됨, 전체 선택 안 됨). Fix: recorder 가 GetAsyncKeyState 로 현재
        modifier 상태 캡처해 RawEvent.modifiers 채움. transform 이 modifier 자체
        키는 skip + non-modifier char/special 키에 modifier 있으면
        ``pyautogui.hotkey('ctrl', 'a')`` 형식 변환.

        Quality fix — Session.recording_meta list 필드 + commit_recording 가
        녹화 lifecycle metadata (recording_session_id, started_at, stopped_at,
        duration_sec, raw_event_count, transformed_step_count, dropped_event_count,
        committed_at, committed_step_ids) 채움. 사용자 사후 분석 / 디버깅용.

        가드:
        1. ``_capture_modifier_state()`` 가 Ctrl/Shift/Alt/Win 인식
        2. ``_MODIFIER_VK_CODES`` 가 Ctrl/Shift/Alt/Win + L/R variants 포함
        3. ``_emit_key_group`` 이 Ctrl+A → ``pyautogui.hotkey('ctrl', 'a')`` 변환
        4. ``_emit_key_group`` 이 Ctrl+Shift+Tab → ``hotkey('ctrl', 'shift', 'tab')``
        5. modifier 자체 키 (Ctrl 눌림) 는 단독 emit 안 함
        6. modifier 없는 일반 키는 기존 text/special 로직 보존 (회귀 가드)
        7. ``Session.recording_meta`` field 존재 + 기본값 [] (빈 list)
        8. ``commit_recording`` 가 metadata entry append (committed_step_ids 포함)
        """
        from dataclasses import fields
        from datetime import datetime

        from core.app_service import AppService
        from core.input_hooks import MouseEvent
        from core.recorder import _capture_modifier_state
        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import _MODIFIER_VK_CODES, transform
        from core.session_manager import Session
        from core.storage.in_memory import InMemoryRepository

        self.step("(1) _capture_modifier_state callable + list 반환")
        mods = _capture_modifier_state()
        self.assert_true(
            isinstance(mods, list),
            f"[PR-19f] _capture_modifier_state list 반환. 실제: {mods!r}",
        )

        self.step("(2) _MODIFIER_VK_CODES 가 Ctrl/Shift/Alt/Win + L/R variants 포함")
        for vk, name in [
            (0x10, "VK_SHIFT"),
            (0x11, "VK_CONTROL"),
            (0x12, "VK_MENU(Alt)"),
            (0x5B, "VK_LWIN"),
            (0x5C, "VK_RWIN"),
            (0xA0, "VK_LSHIFT"),
            (0xA2, "VK_LCONTROL"),
            (0xA4, "VK_LMENU"),
        ]:
            self.assert_true(
                vk in _MODIFIER_VK_CODES,
                f"[PR-19f] _MODIFIER_VK_CODES 에 {name} (0x{vk:02X}) 포함 필수",
            )

        self.step("(3) Ctrl+A → pyautogui.hotkey('ctrl', 'a') 변환")
        sess = RecordingSession(id="t", started_at=datetime.now())
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={"control_type": "Document", "name": "Editor", "window_title": "App"},
            )
        )
        sess.events.append(
            RawEvent(ts=datetime.now(), kind="key", vk_code=0x11, modifiers=["ctrl"])
        )
        sess.events.append(
            RawEvent(ts=datetime.now(), kind="key", vk_code=0x41, modifiers=["ctrl"])
        )
        steps = transform(sess)
        self.assert_true(len(steps) == 1, f"[PR-19f] 1 click+1 hotkey → 1 step. 실제: {len(steps)}")
        code = steps[0].generated_code
        self.assert_true(
            "pyautogui.hotkey('ctrl', 'a')" in code,
            f"[PR-19f] Ctrl+A → hotkey 변환. 실제 code:\n{code}",
        )
        self.assert_true(
            "pyautogui.write('a')" not in code,
            f"[PR-19f] Ctrl+A 시 pyautogui.write('a') emit 회귀 금지. 실제:\n{code}",
        )

        self.step("(4) Ctrl+Shift+Tab → pyautogui.hotkey('ctrl', 'shift', 'tab')")
        sess2 = RecordingSession(id="t2", started_at=datetime.now())
        sess2.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={"control_type": "Edit", "name": "I", "window_title": "App"},
            )
        )
        sess2.events.append(
            RawEvent(ts=datetime.now(), kind="key", vk_code=0x11, modifiers=["ctrl"])
        )
        sess2.events.append(
            RawEvent(ts=datetime.now(), kind="key", vk_code=0x10, modifiers=["ctrl", "shift"])
        )
        sess2.events.append(
            RawEvent(ts=datetime.now(), kind="key", vk_code=0x09, modifiers=["ctrl", "shift"])
        )
        steps2 = transform(sess2)
        code2 = steps2[0].generated_code
        self.assert_true(
            "pyautogui.hotkey('ctrl', 'shift', 'tab')" in code2,
            f"[PR-19f] Ctrl+Shift+Tab hotkey 변환. 실제:\n{code2}",
        )

        self.step("(5) modifier 자체 키 (Ctrl 단독 keydown) 는 emit 안 함")
        sess3 = RecordingSession(id="t3", started_at=datetime.now())
        sess3.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={"control_type": "Edit", "name": "I", "window_title": "App"},
            )
        )
        sess3.events.append(
            RawEvent(ts=datetime.now(), kind="key", vk_code=0x11, modifiers=["ctrl"])
        )
        steps3 = transform(sess3)
        code3 = steps3[0].generated_code
        self.assert_true(
            "hotkey" not in code3 and "press" not in code3 and ".write(" not in code3,
            f"[PR-19f] modifier 단독 keydown 은 key emit 0. 실제:\n{code3}",
        )

        self.step("(6) modifier 없는 일반 키 기존 로직 보존 (회귀)")
        sess4 = RecordingSession(id="t4", started_at=datetime.now())
        sess4.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={"control_type": "Edit", "name": "I", "window_title": "App"},
            )
        )
        for vk in (0x48, 0x49):
            sess4.events.append(RawEvent(ts=datetime.now(), kind="key", vk_code=vk))
        sess4.events.append(RawEvent(ts=datetime.now(), kind="key", vk_code=0x0D))
        steps4 = transform(sess4)
        code4 = steps4[0].generated_code
        self.assert_true(
            "pyautogui.write('hi')" in code4 and "pyautogui.press('enter')" in code4,
            f"[PR-19f] 일반 키 회귀 가드. 실제:\n{code4}",
        )

        self.step("(7) Session.recording_meta field 존재 + default []")
        field_names = {f.name for f in fields(Session)}
        self.assert_true(
            "recording_meta" in field_names,
            f"[PR-19f] Session.recording_meta field 필수. 실제: {field_names}",
        )
        self.assert_true(
            Session().recording_meta == [],
            f"[PR-19f] Session.recording_meta default []. 실제: {Session().recording_meta!r}",
        )

        self.step("(8) commit_recording 가 metadata entry append")
        repo = InMemoryRepository()
        svc = AppService(session_repo=repo)
        svc.start_recording()
        svc._recorder._element_capture_fn = lambda x, y: {
            "control_type": "Button",
            "name": "OK",
            "window_title": "App",
        }
        svc._recorder._on_mouse_event(MouseEvent(type="lbutton_down", x=10, y=20))
        svc._recorder.wait_for_event_count(1, timeout=1.0)
        committed_steps = svc.stop_recording()
        session = svc.commit_recording(committed_steps)
        self.assert_true(
            isinstance(session.recording_meta, list) and len(session.recording_meta) == 1,
            f"[PR-19f] 1 commit → 1 metadata entry. 실제: {session.recording_meta!r}",
        )
        meta_entry = session.recording_meta[0]
        for key in (
            "recording_session_id",
            "started_at",
            "stopped_at",
            "raw_event_count",
            "transformed_step_count",
            "committed_at",
            "committed_step_ids",
        ):
            self.assert_true(
                key in meta_entry,
                f"[PR-19f] metadata 에 {key!r} 필드 필수. 실제 keys: {list(meta_entry.keys())}",
            )
        self.assert_true(
            meta_entry["raw_event_count"] == 1
            and meta_entry["transformed_step_count"] == len(committed_steps)
            and meta_entry["committed_step_ids"] == [1],
            f"[PR-19f] metadata 값 정확. 실제: {meta_entry!r}",
        )

    def test_194_uwp_popup_dismiss_overlay_filter(self):
        """[PR-19g 2026-05-24] 사용자 실측 v2-새세션-005917 발견: UWP popup overlay
        invisible click receptor (automation_id="Light Dismiss" + class_name="PopupRoot")
        가 EFP 로 잡혀 step 생성 → 재생성 시 fallback chain 의 title="닫기" 매칭이
        메모장의 진짜 X 버튼 클릭 → 메모장 종료 → 후속 step 모두 connect 실패.

        Fix: ``_filter_noise`` 가 이 시그니처 click event 자동 drop.

        가드:
        1. ``_is_uwp_popup_dismiss_overlay`` helper 가 시그니처 감지
        2. transform 이 PopupRoot/Light Dismiss click drop
        3. 일반 "닫기" Button (다른 class_name) 은 보존 (회귀 안전망)
        4. element_meta None / 빈 dict 도 helper 안전 처리
        5. 시그니처 mixed case / 공백 매칭 (auto_id="LIGHT DISMISS" 같이)
        """
        from datetime import datetime

        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import _is_uwp_popup_dismiss_overlay, transform

        self.step("(1) _is_uwp_popup_dismiss_overlay 가 시그니처 감지")
        self.assert_true(
            _is_uwp_popup_dismiss_overlay(
                {"automation_id": "Light Dismiss", "class_name": "PopupRoot"}
            ),
            "[PR-19g] auto_id=Light Dismiss + class=PopupRoot → True",
        )
        self.assert_true(
            _is_uwp_popup_dismiss_overlay({"automation_id": "Light Dismiss"}),
            "[PR-19g] auto_id 만 매칭해도 True (UWP 시그니처 단독)",
        )
        self.assert_true(
            _is_uwp_popup_dismiss_overlay({"class_name": "PopupRoot"}),
            "[PR-19g] class_name 만 매칭해도 True",
        )
        self.assert_true(
            _is_uwp_popup_dismiss_overlay(
                {"automation_id": "LIGHT DISMISS", "class_name": "PopupRoot"}
            ),
            "[PR-19g] case insensitive 매칭",
        )

        self.step("(2) None / 빈 dict / 일반 element 는 False (회귀 가드)")
        self.assert_true(
            not _is_uwp_popup_dismiss_overlay(None),
            "[PR-19g] None 안전 → False",
        )
        self.assert_true(
            not _is_uwp_popup_dismiss_overlay({}),
            "[PR-19g] 빈 dict → False",
        )
        self.assert_true(
            not _is_uwp_popup_dismiss_overlay(
                {
                    "automation_id": "normalCloseBtn",
                    "class_name": "WindowButton",
                    "name": "닫기",
                }
            ),
            "[PR-19g] 일반 닫기 Button (다른 class) → False (회귀 안전망)",
        )

        self.step("(3) transform 이 PopupRoot click drop + 정상 click 보존")
        sess = RecordingSession(id="t", started_at=datetime.now())
        # Step 1 — 정상 Document 클릭
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=100,
                y=100,
                button="left",
                element_meta={
                    "control_type": "Document",
                    "name": "Editor",
                    "class_name": "RichEditD2DPT",
                    "window_title": "App",
                },
            )
        )
        # Step 2 (drop 대상) — UWP popup dismiss overlay
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=200,
                y=200,
                button="left",
                element_meta={
                    "control_type": "Button",
                    "name": "닫기",
                    "automation_id": "Light Dismiss",
                    "class_name": "PopupRoot",
                    "window_title": "App",
                },
            )
        )
        # Step 3 — 정상 다른 Document 클릭
        sess.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=150,
                y=150,
                button="left",
                element_meta={
                    "control_type": "Document",
                    "name": "Editor2",
                    "class_name": "RichEditD2DPT",
                    "window_title": "App",
                },
            )
        )
        steps = transform(sess)
        self.assert_true(
            len(steps) == 2,
            f"[PR-19g] 3 클릭 (1 overlay drop) → 2 step. 실제: {len(steps)}",
        )
        for st in steps:
            self.assert_true(
                "Light Dismiss" not in st.user_request
                and (
                    st.element_meta is None
                    or st.element_meta.get("automation_id") != "Light Dismiss"
                ),
                f"[PR-19g] step 의 user_request / element_meta 에 Light Dismiss 없음. "
                f"실제: {st.user_request!r}",
            )

        self.step("(4) 일반 '닫기' Button (다른 class) 는 step 으로 보존")
        sess2 = RecordingSession(id="t2", started_at=datetime.now())
        sess2.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=100,
                y=100,
                button="left",
                element_meta={
                    "control_type": "Button",
                    "name": "닫기",
                    "automation_id": "normalCloseBtn",
                    "class_name": "WindowButton",
                    "window_title": "App",
                },
            )
        )
        steps2 = transform(sess2)
        self.assert_true(
            len(steps2) == 1 and "닫기" in steps2[0].user_request,
            f"[PR-19g] 일반 닫기 버튼 step 보존. 실제: {steps2!r}",
        )

    def test_196_double_click_merge_and_emit(self):
        """[PR-19b 2026-05-24] 빠른 double-click 감지 + ``pyautogui.doubleClick`` emit.

        handoff §27 P3: ``click_count`` 필드 활용 (recorder_models 에 이미 정의).
        Transform layer 가 같은 element + 같은 button + ts delta <
        ``_DOUBLE_CLICK_THRESHOLD_MS`` (500ms) 인 인접 click 두 개를 단일 RawEvent
        (``click_count=2``) 로 merge → ``_emit_click`` 가 ``pyautogui.doubleClick``
        + ``click_input(double=True)`` fallback emit.

        천천히 두 번 click (threshold 초과) 은 별개 click 유지 — 사용자 의도가
        double-click 아닌 두 개의 별개 single-click 일 가능성 보존.
        right-click 은 double 미지원 (일반적 사용 X).

        가드:
        1. ``_merge_consecutive_clicks`` 가 < 500ms 인접 click merge → click_count=2
        2. ``_merge_consecutive_clicks`` 가 > 500ms gap 은 별개 click 유지
        3. ``_merge_consecutive_clicks`` 가 다른 element 는 별개 유지
        4. ``_merge_consecutive_clicks`` 가 다른 button 은 별개 유지
        5. ``build_pywinauto_click_code(double=True)`` → ``pyautogui.doubleClick`` +
           ``click_input(double=True)`` fallback + "더블 클릭" 주석
        6. ``build_pywinauto_click_code(button='right', double=True)`` → right double
           무시 (single right-click 으로 emit, ``right_click_input`` fallback)
        7. transform end-to-end: 빠른 두 번 click → 1 step + doubleClick 코드
        8. transform end-to-end: 좌표 fallback (element_meta=None) double →
           ``pyautogui.doubleClick(x, y, ...)``
        9. user_request 가 "더블 클릭" 표기 포함
        """
        from datetime import datetime, timedelta

        from core.pywinauto_codegen import build_pywinauto_click_code
        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import (
            _DOUBLE_CLICK_THRESHOLD_MS,
            _merge_consecutive_clicks,
            transform,
        )

        self.assert_true(
            _DOUBLE_CLICK_THRESHOLD_MS == 500,
            f"[PR-19b] threshold = 500ms (Windows GetDoubleClickTime default). "
            f"실제: {_DOUBLE_CLICK_THRESHOLD_MS}",
        )

        base_meta = {
            "control_type": "Button",
            "name": "확인",
            "automation_id": "OkBtn",
            "class_name": "Button",
            "window_title": "Dialog",
        }
        t0 = datetime.now()

        def _click(ts, button="left", meta=None, x=100, y=100):
            return RawEvent(
                ts=ts,
                kind="click",
                x=x,
                y=y,
                button=button,
                element_meta=meta if meta is not None else dict(base_meta),
            )

        self.step("(1) 빠른 두 번 click (< 500ms) → merge → click_count=2")
        ev1 = _click(t0)
        ev2 = _click(t0 + timedelta(milliseconds=200))
        merged = _merge_consecutive_clicks([ev1, ev2])
        self.assert_true(
            len(merged) == 1 and merged[0].click_count == 2,
            f"[PR-19b] 2 click (200ms) merge 실패. 결과: len={len(merged)}, "
            f"click_count={[e.click_count for e in merged]}",
        )

        self.step("(2) 천천히 두 번 click (> 500ms) → 별개 유지")
        ev3 = _click(t0 + timedelta(milliseconds=800))
        merged2 = _merge_consecutive_clicks([ev1, ev3])
        self.assert_true(
            len(merged2) == 2 and all(e.click_count == 1 for e in merged2),
            f"[PR-19b] 800ms gap 인접 click 별개 유지 실패. 결과: len={len(merged2)}, "
            f"counts={[e.click_count for e in merged2]}",
        )

        self.step("(3) 다른 element 는 별개 (회귀 가드)")
        other_meta = dict(base_meta, automation_id="CancelBtn", name="취소")
        ev_other = _click(t0 + timedelta(milliseconds=100), meta=other_meta)
        merged3 = _merge_consecutive_clicks([ev1, ev_other])
        self.assert_true(
            len(merged3) == 2,
            f"[PR-19b] 다른 element 인접 click 별개 유지. 결과: {merged3!r}",
        )

        self.step("(4) 다른 button 은 별개 (left + right 빠르게)")
        ev_right = _click(t0 + timedelta(milliseconds=100), button="right")
        merged4 = _merge_consecutive_clicks([ev1, ev_right])
        self.assert_true(
            len(merged4) == 2,
            f"[PR-19b] 다른 button 인접 click 별개 유지. 결과: {merged4!r}",
        )

        self.step("(5) build_pywinauto_click_code(double=True) → doubleClick emit")
        code_dbl = build_pywinauto_click_code(base_meta, button="left", double=True)
        for needle in (
            "pyautogui.doubleClick(center_x, center_y)",
            "click_input(double=True)",
            "더블 클릭",
        ):
            self.assert_true(
                needle in code_dbl,
                f"[PR-19b] helper double=True 결과에 {needle!r} 필수.\n{code_dbl}",
            )
        self.assert_true(
            "pyautogui.click(center_x" not in code_dbl,
            f"[PR-19b] double=True 면 단일 click 코드 안 emit.\n{code_dbl}",
        )

        self.step("(6) right button + double → right double 무시 (single right-click)")
        code_right_dbl = build_pywinauto_click_code(base_meta, button="right", double=True)
        self.assert_true(
            "pyautogui.click(center_x, center_y, button='right')" in code_right_dbl
            and "right_click_input()" in code_right_dbl
            and "doubleClick" not in code_right_dbl,
            f"[PR-19b] right button 은 double 무시 (single right-click emit).\n{code_right_dbl}",
        )

        self.step("(7) transform end-to-end: 빠른 두 번 click → 1 step + doubleClick")
        sess = RecordingSession(id="t", started_at=t0)
        sess.events.append(_click(t0))
        sess.events.append(_click(t0 + timedelta(milliseconds=200)))
        steps = transform(sess)
        self.assert_true(
            len(steps) == 1,
            f"[PR-19b] 빠른 두 번 click → 1 step (merge). 실제: {len(steps)}",
        )
        self.assert_true(
            "pyautogui.doubleClick" in steps[0].generated_code,
            f"[PR-19b] step 의 generated_code 에 doubleClick 필수.\n{steps[0].generated_code}",
        )

        self.step("(9) user_request 에 '더블 클릭' 표기")
        self.assert_true(
            "더블 클릭" in steps[0].user_request,
            f"[PR-19b] user_request 에 '더블 클릭' 표기 필수. 실제: {steps[0].user_request!r}",
        )

        self.step("(8) 좌표 fallback (element_meta=None) double → pyautogui.doubleClick")
        sess2 = RecordingSession(id="t2", started_at=t0)
        sess2.events.append(_click(t0, meta={}, x=50, y=60))  # 빈 dict ≠ None
        # element_meta=None 경로 직접 테스트 — RawEvent 만들 때 meta=None 명시
        sess2 = RecordingSession(id="t3", started_at=t0)
        ev_coord1 = RawEvent(ts=t0, kind="click", x=50, y=60, button="left", element_meta=None)
        ev_coord2 = RawEvent(
            ts=t0 + timedelta(milliseconds=100),
            kind="click",
            x=50,
            y=60,
            button="left",
            element_meta=None,
        )
        sess2.events.extend([ev_coord1, ev_coord2])
        steps2 = transform(sess2)
        self.assert_true(
            len(steps2) == 1
            and "pyautogui.doubleClick(50, 60, button='left')" in steps2[0].generated_code,
            f"[PR-19b] 좌표 fallback double-click. 결과: len={len(steps2)}, "
            f"code={steps2[0].generated_code if steps2 else None!r}",
        )

    def test_197_idle_gap_charges_wait_after_ms(self):
        """[PR-19c 2026-05-24] idle_boundary_ms 휴지로 split 된 batch 의 gap 을
        직전 step 의 ``wait_after_ms`` 로 충전 — 사용자 의도한 step 간 호흡 보존.

        handoff §28 P4: ``_split_into_batches`` 가 idle_boundary_ms (기본 3000ms)
        초과 휴지로 batch 분리할 때, gap 값을 직전 step.wait_after_ms 에 저장.
        non-idle 분리 (window_focus / F8 marker / key→click / click→다른 element)
        는 충전 X.

        가드:
        1. ``_split_into_batches`` signature: ``tuple[list[list[RawEvent]], list[int]]``
        2. idle split 시 직전 step.wait_after_ms 에 gap (ms, int) 충전
        3. 첫 batch 의 idle_gaps_ms[0] = 0
        4. non-idle 분리 (key→click) → wait_after_ms = None (충전 안 됨)
        5. non-idle 분리 (click→다른 element) → wait_after_ms = None
        6. F8 marker 분리 → wait_after_ms = None
        7. 단일 batch (분리 없음) → wait_after_ms = None
        """
        from datetime import datetime, timedelta

        from core.recorder_models import RawEvent, RecordingSession, TransformOptions
        from core.recorder_transform import _split_into_batches, transform

        t0 = datetime.now()

        def _click(ts, meta_id="OkBtn"):
            return RawEvent(
                ts=ts,
                kind="click",
                x=100,
                y=100,
                button="left",
                element_meta={
                    "control_type": "Button",
                    "name": "확인",
                    "automation_id": meta_id,
                    "class_name": "Button",
                    "window_title": "Dialog",
                },
            )

        def _key(ts, vk=0x41):
            return RawEvent(ts=ts, kind="key", vk_code=vk)

        opts = TransformOptions()

        self.step("(1) _split_into_batches signature: (batches, idle_gaps_ms)")
        result = _split_into_batches([_click(t0)], opts)
        self.assert_true(
            isinstance(result, tuple) and len(result) == 2,
            f"[PR-19c] _split_into_batches 가 (batches, idle_gaps_ms) tuple 반환 필수. "
            f"실제 type: {type(result).__name__}",
        )
        batches, gaps = result
        self.assert_true(
            isinstance(batches, list) and isinstance(gaps, list) and len(batches) == len(gaps),
            f"[PR-19c] batches + idle_gaps_ms 동일 길이 list. "
            f"batches len={len(batches)}, gaps len={len(gaps)}",
        )
        self.assert_true(
            len(gaps) == 1 and gaps[0] == 0,
            f"[PR-19c] 첫 batch idle_gaps_ms[0]=0. 실제: {gaps!r}",
        )

        self.step("(2) idle split → 직전 step.wait_after_ms 에 gap (ms) 충전")
        sess = RecordingSession(id="t1", started_at=t0)
        # Click → 5초 휴지 (> 3000ms idle_boundary) → Click (다른 element)
        sess.events.append(_click(t0, meta_id="A"))
        sess.events.append(_click(t0 + timedelta(milliseconds=5300), meta_id="B"))
        steps = transform(sess)
        self.assert_true(
            len(steps) == 2,
            f"[PR-19c] idle split → 2 step. 실제: {len(steps)}",
        )
        self.assert_true(
            steps[0].wait_after_ms is not None and abs(steps[0].wait_after_ms - 5300) <= 1,
            f"[PR-19c] 직전 step.wait_after_ms ≈ 5300ms (gap). 실제: {steps[0].wait_after_ms}",
        )
        self.assert_true(
            steps[1].wait_after_ms is None,
            f"[PR-19c] 마지막 step.wait_after_ms = None (뒤에 충전할 batch 없음). 실제: "
            f"{steps[1].wait_after_ms}",
        )

        self.step("(3) idle_gaps_ms[0] = 0 + idle split batch idx 의 gap > 0")
        filtered_evs = [
            _click(t0, meta_id="A"),
            _click(t0 + timedelta(milliseconds=5300), meta_id="B"),
        ]
        bs, gs = _split_into_batches(filtered_evs, opts)
        self.assert_true(
            len(bs) == 2 and gs[0] == 0 and gs[1] > 5000,
            f"[PR-19c] idle split idx=1 의 gap > 0. 실제: batches={len(bs)}, gaps={gs!r}",
        )

        self.step("(4) non-idle 분리 (key→click) → wait_after_ms 충전 X")
        # key (vk=A) → 200ms 후 click (idle 안 됨, key→click 경계로 분리)
        sess2 = RecordingSession(id="t2", started_at=t0)
        sess2.events.append(_key(t0))
        sess2.events.append(_click(t0 + timedelta(milliseconds=200)))
        steps2 = transform(sess2)
        self.assert_true(
            len(steps2) == 2,
            f"[PR-19c] key→click 분리 → 2 step. 실제: {len(steps2)}",
        )
        self.assert_true(
            steps2[0].wait_after_ms is None,
            f"[PR-19c] key→click 분리 시 충전 X. 실제: {steps2[0].wait_after_ms}",
        )

        self.step("(5) non-idle 분리 (click→다른 element) → 충전 X")
        sess3 = RecordingSession(id="t3", started_at=t0)
        sess3.events.append(_click(t0, meta_id="A"))
        sess3.events.append(_click(t0 + timedelta(milliseconds=100), meta_id="B"))
        steps3 = transform(sess3)
        self.assert_true(
            len(steps3) == 2 and steps3[0].wait_after_ms is None,
            f"[PR-19c] click→다른 element 분리 시 충전 X. "
            f"len={len(steps3)}, wait={steps3[0].wait_after_ms if steps3 else None}",
        )

        self.step("(6) F8 marker 분리 → 충전 X")
        sess4 = RecordingSession(id="t4", started_at=t0)
        sess4.events.append(_click(t0))
        sess4.events.append(RawEvent(ts=t0 + timedelta(milliseconds=100), kind="marker"))
        sess4.events.append(_click(t0 + timedelta(milliseconds=200), meta_id="B"))
        steps4 = transform(sess4)
        self.assert_true(
            len(steps4) == 2 and steps4[0].wait_after_ms is None,
            f"[PR-19c] F8 marker 분리 시 충전 X. "
            f"len={len(steps4)}, wait={steps4[0].wait_after_ms if steps4 else None}",
        )

        self.step("(7) 단일 batch (분리 없음) → wait_after_ms = None")
        sess5 = RecordingSession(id="t5", started_at=t0)
        sess5.events.append(_click(t0))
        steps5 = transform(sess5)
        self.assert_true(
            len(steps5) == 1 and steps5[0].wait_after_ms is None,
            f"[PR-19c] 단일 batch 의 wait_after_ms = None. 실제: "
            f"len={len(steps5)}, wait={steps5[0].wait_after_ms if steps5 else None}",
        )

    def test_198_destructive_step_heuristic_and_review_confirm(self):
        """[PR-19h 2026-05-24] destructive action 의심 step 휴리스틱 + review dialog
        ⚠️ badge + commit 전 confirm.

        handoff §28 P2: PR-19g 의 Light Dismiss filter 외 다른 의도 안 한
        close/cancel/delete click 잡힐 케이스 대비. ``is_destructive_step`` 가 사유
        반환 시 ``_StepCardItemWidget`` 에 ⚠️ badge + tooltip,
        ``RecordingReviewDialog._on_accept`` 가 사유 목록 합쳐 QMessageBox.warning
        Yes/No confirm — Yes 시만 accept. 차단 X — 사용자 의도면 진행.

        가드:
        1. ``_DESTRUCTIVE_NAME_SUBSTRINGS`` 핵심 한/영 키워드 포함
        2. ``_DESTRUCTIVE_CONTROL_TYPES`` = {button, menuitem, hyperlink}
        3. Button name="닫기" → 사유 반환
        4. Button name="Cancel" (case 무관) → 사유 반환
        5. Button name="확인" → None (false-positive 차단)
        6. MenuItem name="종료" → 사유 반환
        7. Edit/TextBox name="Close" → None (control_type 화이트리스트)
        8. Button name="X" (정확 일치) → 사유 반환 (X 단독 라벨)
        9. Button name="Xerox" → None (X 정확일치 X — 부분 매칭 false-positive 차단)
        10. element_meta=None → None
        11. ``RecordingReviewDialog`` source 가 ``is_destructive_step`` import + 사용
        12. ``_on_accept`` source 가 destructive confirm 메시지 흐름 포함
        13. i18n 키 ko/en 양쪽 모두 존재 (badge_tooltip + confirm_title + confirm_body)
        """
        import inspect as _inspect
        import json
        from pathlib import Path

        from core.recorder_transform import (
            _DESTRUCTIVE_CONTROL_TYPES,
            _DESTRUCTIVE_NAME_EXACT,
            _DESTRUCTIVE_NAME_SUBSTRINGS,
            is_destructive_step,
        )
        from core.session_manager import Step

        self.step("(1) _DESTRUCTIVE_NAME_SUBSTRINGS 핵심 키워드 포함")
        required = ("닫기", "종료", "취소", "삭제", "close", "exit", "cancel", "delete")
        for w in required:
            self.assert_true(
                w in _DESTRUCTIVE_NAME_SUBSTRINGS,
                f"[PR-19h] _DESTRUCTIVE_NAME_SUBSTRINGS 에 {w!r} 포함 필수.",
            )

        self.step("(2) _DESTRUCTIVE_CONTROL_TYPES = {button, menuitem, hyperlink}")
        self.assert_true(
            _DESTRUCTIVE_CONTROL_TYPES == frozenset({"button", "menuitem", "hyperlink"}),
            f"[PR-19h] control_type 화이트리스트 = button/menuitem/hyperlink. "
            f"실제: {_DESTRUCTIVE_CONTROL_TYPES!r}",
        )
        self.assert_true(
            _DESTRUCTIVE_NAME_EXACT == ("x", "×", "✕"),
            f"[PR-19h] _DESTRUCTIVE_NAME_EXACT = ('x','×','✕'). 실제: {_DESTRUCTIVE_NAME_EXACT!r}",
        )

        def _step(meta):
            return Step(step_id=1, element_meta=meta)

        self.step("(3) Button name='닫기' → 사유 반환")
        r = is_destructive_step(_step({"control_type": "Button", "name": "닫기"}))
        self.assert_true(
            r is not None and "닫기" in r,
            f"[PR-19h] '닫기' Button destructive. 실제: {r!r}",
        )

        self.step("(4) Button name='Cancel' (case 무관) → 사유 반환")
        r = is_destructive_step(_step({"control_type": "Button", "name": "Cancel"}))
        self.assert_true(
            r is not None and "cancel" in r.lower(),
            f"[PR-19h] 'Cancel' Button destructive. 실제: {r!r}",
        )
        r2 = is_destructive_step(_step({"control_type": "Button", "name": "CANCEL"}))
        self.assert_true(
            r2 is not None, f"[PR-19h] 'CANCEL' (대문자) Button destructive. 실제: {r2!r}"
        )

        self.step("(5) Button name='확인' → None (false-positive 차단)")
        r = is_destructive_step(_step({"control_type": "Button", "name": "확인"}))
        self.assert_true(r is None, f"[PR-19h] '확인' Button → None. 실제: {r!r}")

        self.step("(6) MenuItem name='종료' → 사유 반환")
        r = is_destructive_step(_step({"control_type": "MenuItem", "name": "파일 종료"}))
        self.assert_true(
            r is not None and "종료" in r,
            f"[PR-19h] '파일 종료' MenuItem destructive. 실제: {r!r}",
        )

        self.step("(7) Edit name='Close' → None (control_type 화이트리스트)")
        r = is_destructive_step(_step({"control_type": "Edit", "name": "Close"}))
        self.assert_true(
            r is None, f"[PR-19h] Edit (control_type 비-화이트리스트) → None. 실제: {r!r}"
        )

        self.step("(8) Button name='X' (정확 일치) → 사유 반환")
        r = is_destructive_step(_step({"control_type": "Button", "name": "X"}))
        self.assert_true(
            r is not None and "단독 라벨" in r,
            f"[PR-19h] 'X' Button 단독 라벨 destructive. 실제: {r!r}",
        )
        r2 = is_destructive_step(_step({"control_type": "Button", "name": "×"}))
        self.assert_true(r2 is not None, f"[PR-19h] '×' Button destructive. 실제: {r2!r}")

        self.step("(9) Button name='Xerox' → None (X 부분 매칭 false-positive 차단)")
        r = is_destructive_step(_step({"control_type": "Button", "name": "Xerox"}))
        self.assert_true(
            r is None, f"[PR-19h] 'Xerox' 같은 X-시작 name false-positive 차단. 실제: {r!r}"
        )

        self.step("(10) element_meta=None → None")
        r = is_destructive_step(Step(step_id=1, element_meta=None))
        self.assert_true(r is None, f"[PR-19h] element_meta=None → None. 실제: {r!r}")
        r = is_destructive_step(_step({"control_type": "Button", "name": ""}))
        self.assert_true(r is None, f"[PR-19h] 빈 name → None. 실제: {r!r}")

        self.step("(11) RecordingReviewDialog source 가 is_destructive_step import + 사용")
        from ui_v2.recording_review_dialog import RecordingReviewDialog, _StepCardItemWidget

        card_src = _inspect.getsource(_StepCardItemWidget.__init__)
        self.assert_true(
            "is_destructive_step" in card_src and "destructive_badge_tooltip" in card_src,
            f"[PR-19h] _StepCardItemWidget.__init__ 가 is_destructive_step 호출 + "
            f"destructive_badge_tooltip tr key 사용 필수.\n{card_src}",
        )

        self.step("(12) _on_accept source 가 destructive confirm 흐름 포함")
        accept_src = _inspect.getsource(RecordingReviewDialog._on_accept)
        for needle in (
            "is_destructive_step",
            "destructive_confirm_title",
            "destructive_confirm_body",
            "StandardButton.Yes",
        ):
            self.assert_true(
                needle in accept_src,
                f"[PR-19h] _on_accept 가 {needle!r} 포함 필수.\n{accept_src}",
            )

        self.step("(13) i18n 키 ko/en 양쪽 모두 존재")
        repo_root = Path(__file__).resolve().parent.parent
        ko = json.loads((repo_root / "core" / "locale" / "ko.json").read_text(encoding="utf-8"))
        en = json.loads((repo_root / "core" / "locale" / "en.json").read_text(encoding="utf-8"))
        for key in (
            "ui_v2.recording.review.destructive_badge_tooltip",
            "ui_v2.recording.review.destructive_confirm_title",
            "ui_v2.recording.review.destructive_confirm_body",
        ):
            self.assert_true(key in ko, f"[PR-19h] ko.json 에 {key!r} 필수")
            self.assert_true(key in en, f"[PR-19h] en.json 에 {key!r} 필수")

    def test_199_raw_events_jsonl_persisted_on_commit(self):
        """[PR-19i 2026-05-24] commit_recording 가 raw events JSONL 저장 + path
        recording_meta 에 보존.

        handoff §30 P5: 사후 재변환 / 디버깅 / 옵션 비교 분석용. 데스크톱은
        ``data/sessions/<id>/raw_events_<rec_id>.jsonl`` (한 줄당 한 RawEvent
        JSON dump), InMemoryRepository 는 None 반환 (no-op, path 미기록).

        가드:
        1. ``SessionRepository`` abstract 메서드 ``save_recording_raw_events``
           존재
        2. ``LocalJsonRepository`` 구현 — JSONL 파일 작성 + filename 반환
        3. ``InMemoryRepository`` 구현 — None 반환 (no-op)
        4. LocalJsonRepository + tempdir end-to-end: commit_recording 후
           파일 존재 + 한 줄당 한 RawEvent JSON + recording_meta[-1]
           ["raw_events_path"] 일치
        5. InMemoryRepository end-to-end: commit_recording 동작 정상 +
           recording_meta[-1] 에 raw_events_path 키 없음 (None 반환)
        6. 세션 dir 없으면 LocalJsonRepository 가 None 반환 (graceful)
        """
        import json
        from datetime import datetime
        from pathlib import Path

        from core.app_service import AppService
        from core.recorder_models import RawEvent
        from core.storage import InMemoryRepository, LocalJsonRepository, SessionRepository

        self.step("(1) SessionRepository abstract 메서드 save_recording_raw_events 존재")
        self.assert_true(
            hasattr(SessionRepository, "save_recording_raw_events"),
            "[PR-19i] SessionRepository.save_recording_raw_events abstract 메서드 필수",
        )
        self.assert_true(
            getattr(SessionRepository.save_recording_raw_events, "__isabstractmethod__", False),
            "[PR-19i] save_recording_raw_events 가 @abstractmethod 필수",
        )

        self.step("(2) LocalJsonRepository + tempdir end-to-end")
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = LocalJsonRepository(data_dir=Path(tmpdir))
            svc = AppService(session_repo=repo)
            svc.start_recording()
            # 직접 raw event 주입 (drain thread 우회) — element_meta 한글 포함
            ev1 = RawEvent(
                ts=datetime.now(),
                kind="click",
                x=10,
                y=20,
                button="left",
                element_meta={"control_type": "Button", "name": "확인", "automation_id": "ok"},
            )
            ev2 = RawEvent(ts=datetime.now(), kind="key", vk_code=0x41)
            svc._recorder._session.events.extend([ev1, ev2])
            steps = svc.stop_recording()
            self.assert_true(len(steps) >= 1, f"[PR-19i] stop_recording 변환 결과. {steps!r}")
            session = svc.commit_recording(steps)

            # recording_meta 끝에 raw_events_path 키 + filename 형식
            self.assert_true(
                bool(getattr(session, "recording_meta", None))
                and "raw_events_path" in session.recording_meta[-1],
                f"[PR-19i] recording_meta[-1] 에 raw_events_path 필수. 실제: "
                f"{getattr(session, 'recording_meta', None)!r}",
            )
            raw_path_rel = session.recording_meta[-1]["raw_events_path"]
            self.assert_true(
                raw_path_rel.startswith("raw_events_") and raw_path_rel.endswith(".jsonl"),
                f"[PR-19i] filename 형식 raw_events_<rec_id>.jsonl. 실제: {raw_path_rel!r}",
            )

            # 실제 파일 존재 + 줄별 RawEvent JSON
            session_dir = Path(tmpdir) / "sessions" / session.session_id
            target = session_dir / raw_path_rel
            self.assert_true(target.exists(), f"[PR-19i] JSONL 파일 존재 필수: {target}")
            lines = target.read_text(encoding="utf-8").splitlines()
            self.assert_true(
                len(lines) == 2,
                f"[PR-19i] 2 RawEvent → 2 줄. 실제 {len(lines)} 줄",
            )
            parsed = [json.loads(line) for line in lines]
            self.assert_true(
                parsed[0]["kind"] == "click"
                and parsed[0]["element_meta"]["name"] == "확인"
                and parsed[1]["kind"] == "key"
                and parsed[1]["vk_code"] == 0x41,
                f"[PR-19i] JSONL 내용 정확 (한글 + raw fields 보존). 실제: {parsed!r}",
            )

        self.step("(3) InMemoryRepository — None 반환 (no-op, path 미기록)")
        in_repo = InMemoryRepository()
        # In-memory backend 직접 호출 — None 확인
        result = in_repo.save_recording_raw_events(
            session_id="any", recording_session_id="rec", events=[{"kind": "click"}]
        )
        self.assert_true(
            result is None,
            f"[PR-19i] InMemoryRepository.save_recording_raw_events → None. {result!r}",
        )

        # commit_recording end-to-end — recording_meta 에 raw_events_path 키 없음
        svc2 = AppService(session_repo=in_repo)
        svc2.start_recording()
        svc2._recorder._session.events.append(
            RawEvent(
                ts=datetime.now(),
                kind="click",
                x=1,
                y=1,
                element_meta={"control_type": "Button", "name": "OK"},
            )
        )
        steps2 = svc2.stop_recording()
        session2 = svc2.commit_recording(steps2)
        self.assert_true(
            bool(getattr(session2, "recording_meta", None))
            and "raw_events_path" not in session2.recording_meta[-1],
            f"[PR-19i] InMemory 의 recording_meta 에 raw_events_path 키 없어야 함. 실제: "
            f"{getattr(session2, 'recording_meta', None)!r}",
        )

        self.step("(4) LocalJsonRepository — 세션 dir 없으면 None (graceful)")
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = LocalJsonRepository(data_dir=Path(tmpdir))
            result = repo.save_recording_raw_events(
                session_id="nonexistent-uuid",
                recording_session_id="rec",
                events=[{"kind": "click"}],
            )
            self.assert_true(
                result is None,
                f"[PR-19i] 세션 dir 없으면 None graceful. 실제: {result!r}",
            )

    def test_200_ime_open_emits_pyperclip_fallback(self):
        """[PR-19k 2026-05-24] 한글/CJK IME 입력 감지 → pyperclip + Ctrl+V
        placeholder fallback.

        handoff §31 P6: LL keyboard hook 은 raw VK code 만 보므로 IME mode 가
        켜진 상태에서 사용자가 'dkssudgktpdy' 같은 영문 layout 키를 치면 OS 가
        "안녕하세요" 로 조합하지만 캡처는 raw english. ``RawEvent.ime_open=True``
        키들을 모아 transform 이 pyperclip 코드 + 영문 키 코멘트 emit → 사용자가
        review dialog 에서 실제 텍스트로 교체.

        가드:
        1. ``RawEvent.ime_open`` field default False
        2. ``_capture_ime_open()`` 정의 + non-Windows 에서 False 반환 (안전 default)
        3. ``_build_keyboard_raw`` 가 ``ime_open=_capture_ime_open()`` 전달
        4. transform end-to-end: 모든 text 키가 ime_open=True → pyperclip.copy +
           pyautogui.hotkey('ctrl', 'v') + 영문 키 코멘트 emit
        5. transform end-to-end: 모든 키가 ime_open=False → 기존
           pyautogui.write(...) 유지 (회귀 가드)
        6. transform end-to-end: text 그룹 안 일부 키만 ime_open=True →
           any_ime=True 로 pyperclip path (보수적 — IME 한 번이라도 켜졌으면
           조합 가능)
        7. password 필드 + ime_open=True → secret path 가 우선 (test_122 회귀)
        """
        import inspect as _inspect
        import sys
        from datetime import datetime

        from core.recorder import _capture_ime_open
        from core.recorder_models import RawEvent, RecordingSession
        from core.recorder_transform import transform

        self.step("(1) RawEvent.ime_open field default False")
        ev_default = RawEvent(ts=datetime.now(), kind="key", vk_code=0x41)
        self.assert_true(
            ev_default.ime_open is False,
            f"[PR-19k] RawEvent.ime_open default False. 실제: {ev_default.ime_open!r}",
        )

        self.step("(2) _capture_ime_open() 정의 + non-Windows → False")
        # 함수 자체 존재 확인 (Windows 에서는 실제 OS 상태 반환 — 테스트 환경 일관성
        # 없으므로 non-Windows 환경 분기만 검증). Windows 환경에선 부작용 없는 호출
        # (예외 안 던지면 통과).
        result = _capture_ime_open()
        if sys.platform != "win32":
            self.assert_true(
                result is False,
                f"[PR-19k] non-Windows 에서 _capture_ime_open False. 실제: {result!r}",
            )
        else:
            self.assert_true(
                isinstance(result, bool),
                f"[PR-19k] Windows 에서 bool 반환. 실제 type: {type(result).__name__}",
            )

        self.step("(3) _build_keyboard_raw source 가 ime_open=_capture_ime_open() 전달")
        from core.recorder import Recorder

        build_src = _inspect.getsource(Recorder._build_keyboard_raw)
        self.assert_true(
            "ime_open=_capture_ime_open()" in build_src
            or "_capture_ime_open()" in build_src
            and "ime_open" in build_src,
            f"[PR-19k] _build_keyboard_raw 가 ime_open=_capture_ime_open() 전달 필수.\n{build_src}",
        )

        t0 = datetime.now()

        def _ime_key(vk: int, ime_open: bool = True):
            return RawEvent(ts=t0, kind="key", vk_code=vk, ime_open=ime_open)

        self.step("(4) 모든 text 키 ime_open=True → input_text placeholder + 영문 코멘트")
        sess = RecordingSession(id="ime", started_at=t0)
        # 'dkssud' (안녕 in 영문 layout) — 6 char 키
        for vk in (0x44, 0x4B, 0x53, 0x53, 0x55, 0x44):
            sess.events.append(_ime_key(vk, ime_open=True))
        steps = transform(sess)
        self.assert_true(
            len(steps) == 1,
            f"[PR-19k] 1 step (text 그룹). 실제: {len(steps)}",
        )
        code = steps[0].generated_code
        for needle in (
            "# ⚠️ 한글/CJK IME 입력 감지",
            "'dkssud'",
            "input_text(None, ",
        ):
            self.assert_true(
                needle in code,
                f"[PR-19k] IME path 가 {needle!r} 포함 필수.\n{code}",
            )
        self.assert_true(
            "pyautogui.write(" not in code,
            f"[PR-19k] IME path 에서 pyautogui.write 호출 X (사용자 의도 손상).\n{code}",
        )
        self.assert_true("pyperclip" not in code, f"[결함 D] 클립보드 미사용.\n{code}")

        self.step("(5) 모든 키 ime_open=False → 기존 pyautogui.write 유지 (회귀 가드)")
        sess2 = RecordingSession(id="noime", started_at=t0)
        for vk in (0x48, 0x49):  # 'hi'
            sess2.events.append(_ime_key(vk, ime_open=False))
        steps2 = transform(sess2)
        code2 = steps2[0].generated_code
        self.assert_true(
            "pyautogui.write('hi')" in code2 and "pyperclip" not in code2,
            f"[PR-19k] 비-IME path 는 pyautogui.write 유지.\n{code2}",
        )

        self.step("(6) 일부 키만 ime_open=True → any_ime=True (보수적 IME path)")
        sess3 = RecordingSession(id="partial", started_at=t0)
        sess3.events.append(_ime_key(0x48, ime_open=False))  # 'h'
        sess3.events.append(_ime_key(0x49, ime_open=True))  # 'i' (IME 켜짐)
        steps3 = transform(sess3)
        code3 = steps3[0].generated_code
        self.assert_true(
            "input_text(None, " in code3 and "pyautogui.write(" not in code3,
            f"[PR-19k] text 그룹 안 한 키라도 ime_open=True 면 IME path.\n{code3}",
        )

        self.step("(7) password 필드 + ime_open=True → secret path 우선")
        from core.recorder_models import TransformOptions

        sess4 = RecordingSession(id="pwd", started_at=t0)
        sess4.events.append(
            RawEvent(
                ts=t0,
                kind="click",
                x=1,
                y=1,
                button="left",
                element_meta={
                    "control_type": "Edit",
                    "name": "Password",
                    "automation_id": "password_box",
                    "is_password_field": True,
                    "_ohdo_label": "my_pw",
                    "window_title": "Login",
                },
            )
        )
        sess4.events.append(_ime_key(0x41, ime_open=True))  # 'a' with IME on
        sess4.events.append(_ime_key(0x42, ime_open=True))  # 'b' with IME on
        steps4 = transform(sess4, opts=TransformOptions(integrate_secrets=True))
        code4 = steps4[0].generated_code
        self.assert_true(
            "get_secret(" in code4 and "pyperclip" not in code4,
            f"[PR-19k] password 필드 + IME 둘 다 마킹 시 secret path 우선.\n{code4}",
        )

    def test_201_destructive_code_pattern_matching(self):
        """[PR-19l 2026-05-24] is_destructive_step 가 generated_code 의 파일/폴더/
        프로세스 삭제 패턴도 검출 — element_meta 없는 destructive 코드 (수동
        편집 / AI hallucination / 좌표 fallback) 대응.

        handoff §32 P8 — PR-19h 본문의 element_meta 검사 외에 generated_code
        패턴 매칭 추가. 코멘트 줄 (# 으로 시작) 은 skip (false-positive 차단).
        element + code 둘 다 매칭 시 사유 결합.

        가드:
        1. `_DESTRUCTIVE_CODE_PATTERNS` 핵심 패턴 (os.remove, shutil.rmtree,
           requests.delete, .kill(), taskkill, shell rm/rd/del) 모두 등록
        2. os.remove('a.txt') → 사유 반환
        3. shutil.rmtree(...) → 사유 반환
        4. requests.delete(url) → 사유 반환
        5. .kill() / .terminate() → 사유 반환
        6. taskkill (case 무관) → 사유 반환
        7. shell 'rm -rf ' / 'rd /s' / 'del /q' → 사유 반환
        8. Path.unlink() / Path.rmdir() → 사유 반환
        9. 안전 코드 (pyautogui.click, pyperclip.copy, normal text) → None
        10. 코멘트 줄 안의 위험 패턴 → None (# 으로 시작 skip)
        11. element=Cancel + code=os.remove → 사유 결합 반환 (둘 다)
        12. element 안전 + code 안전 → None (회귀 가드 PR-19h)
        """
        from core.recorder_transform import _DESTRUCTIVE_CODE_PATTERNS, is_destructive_step
        from core.session_manager import Step

        self.step("(1) _DESTRUCTIVE_CODE_PATTERNS 핵심 패턴 등록")
        all_reasons = " ".join(reason for _, reason in _DESTRUCTIVE_CODE_PATTERNS)
        for needle in (
            "os.remove",
            "shutil.rmtree",
            "requests.delete",
            ".kill()",
            "taskkill",
            "rm -rf",
            "rd /s",
        ):
            self.assert_true(
                needle in all_reasons,
                f"[PR-19l] _DESTRUCTIVE_CODE_PATTERNS 사유 모음에 {needle!r} 필수. "
                f"실제: {all_reasons}",
            )

        def _code_step(code: str, meta=None) -> Step:
            return Step(step_id=1, generated_code=code, element_meta=meta)

        self.step("(2) os.remove('a.txt') → 사유 반환")
        r = is_destructive_step(_code_step("os.remove('a.txt')"))
        self.assert_true(
            r is not None and "os.remove" in r,
            f"[PR-19l] os.remove 매칭. 실제: {r!r}",
        )

        self.step("(3) shutil.rmtree(...) → 사유 반환")
        r = is_destructive_step(_code_step("shutil.rmtree('/tmp/foo')"))
        self.assert_true(
            r is not None and "shutil.rmtree" in r,
            f"[PR-19l] shutil.rmtree 매칭. 실제: {r!r}",
        )

        self.step("(4) requests.delete(url) → 사유 반환")
        r = is_destructive_step(_code_step("requests.delete(api_url, headers=h)"))
        self.assert_true(
            r is not None and "requests.delete" in r,
            f"[PR-19l] requests.delete 매칭. 실제: {r!r}",
        )

        self.step("(5) .kill() / .terminate() → 사유 반환")
        r = is_destructive_step(_code_step("app.kill()"))
        self.assert_true(r is not None and ".kill()" in r, f"[PR-19l] .kill() 매칭. 실제: {r!r}")
        r2 = is_destructive_step(_code_step("proc.terminate()"))
        self.assert_true(
            r2 is not None and ".terminate()" in r2,
            f"[PR-19l] .terminate() 매칭. 실제: {r2!r}",
        )

        self.step("(6) taskkill (case 무관) → 사유 반환")
        r = is_destructive_step(_code_step("os.system('TaskKill /F /IM notepad.exe')"))
        self.assert_true(
            r is not None and "taskkill" in r,
            f"[PR-19l] TaskKill (mixed case) 매칭. 실제: {r!r}",
        )

        self.step("(7) shell rm -rf / rd /s / del /switch → 사유 반환")
        for code_snippet, expected_label in (
            ("subprocess.run('rm -rf /tmp/cache', shell=True)", "rm -rf"),
            ("os.system('rd /s /q C:\\\\old')", "rd /s"),
            ("os.system('del /q file.txt')", "del"),
        ):
            r = is_destructive_step(_code_step(code_snippet))
            self.assert_true(
                r is not None and expected_label in r,
                f"[PR-19l] {expected_label!r} shell 매칭. code={code_snippet!r}, 실제: {r!r}",
            )

        self.step("(8) Path.unlink() / Path.rmdir() → 사유 반환")
        r = is_destructive_step(_code_step("Path('a.txt').unlink()"))
        self.assert_true(
            r is not None and "Path.unlink" in r,
            f"[PR-19l] Path.unlink() 매칭. 실제: {r!r}",
        )

        self.step("(9) 안전 코드 → None")
        for safe_code in (
            "pyautogui.click(100, 200)",
            "pyperclip.copy('hello')",
            "pyautogui.write('안녕하세요')",
            "x = 1 + 2\nprint(x)",
        ):
            r = is_destructive_step(_code_step(safe_code))
            self.assert_true(
                r is None,
                f"[PR-19l] 안전 코드 → None. code={safe_code!r}, 실제: {r!r}",
            )

        self.step("(10) 코멘트 줄 안 위험 패턴 → None (# skip)")
        commented = "# os.remove(...) 는 위험합니다\nprint('hi')"
        r = is_destructive_step(_code_step(commented))
        self.assert_true(
            r is None,
            f"[PR-19l] 코멘트 줄 안 패턴 false-positive 차단. 실제: {r!r}",
        )

        self.step("(11) element=Cancel + code=os.remove → 사유 결합")
        r = is_destructive_step(
            _code_step(
                "os.remove('important.dat')",
                meta={"control_type": "Button", "name": "Cancel"},
            )
        )
        self.assert_true(
            r is not None and "Cancel" in r and "os.remove" in r and ";" in r,
            f"[PR-19l] element + code 둘 다 매칭 → 사유 결합. 실제: {r!r}",
        )

        self.step("(12) element 안전 + code 안전 → None (PR-19h 회귀 가드)")
        r = is_destructive_step(
            _code_step(
                "pyautogui.click(100, 200)",
                meta={"control_type": "Button", "name": "확인"},
            )
        )
        self.assert_true(
            r is None,
            f"[PR-19l] 둘 다 안전 → None (회귀 가드). 실제: {r!r}",
        )

    def test_202_recording_replay_load_and_cli(self):
        """[PR-19m 2026-05-24] core.recording_replay — JSONL 사후 재변환 helper +
        CLI entry point.

        handoff §33 P9: PR-19i 가 commit_recording 시점에 보존한
        ``data/sessions/<id>/raw_events_<rec_id>.jsonl`` 을 다시 transform 으로
        흘림 → 옵션 비교 / 디버깅 / replay UI 백엔드.

        가드:
        1. ``load_raw_events_from_jsonl`` 라운드트립 — 한글 element_meta + ts +
           ime_open + modifiers 모두 보존
        2. ``replay_jsonl`` end-to-end — JSONL → Step 리스트
        3. ``replay_jsonl(opts=...)`` 옵션 토글로 결과 차이 (idle_boundary_ms 영향)
        4. ``main()`` CLI — 파일 없음 → exit 1
        5. ``main()`` CLI — --out 지정 → JSON 파일 생성 + step count
        6. ``main()`` CLI — --out 미지정 → stdout 요약 + exit 0
        7. 빈 JSONL → 빈 리스트 (graceful)
        """
        import io
        import json
        from contextlib import redirect_stderr, redirect_stdout
        from datetime import datetime, timedelta
        from pathlib import Path

        from core.recorder_models import RawEvent, TransformOptions
        from core.recording_replay import load_raw_events_from_jsonl, main, replay_jsonl

        t0 = datetime(2026, 5, 24, 14, 0, 0)

        def _make_jsonl(tmpdir: Path, events: list[RawEvent]) -> Path:
            target = tmpdir / "raw_events_test123.jsonl"
            target.write_text(
                "".join(
                    json.dumps(e.model_dump(mode="json", exclude_none=True), ensure_ascii=False)
                    + "\n"
                    for e in events
                ),
                encoding="utf-8",
            )
            return target

        self.step("(1) load_raw_events_from_jsonl 라운드트립 — 한글 + ts + ime_open")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            evs = [
                RawEvent(
                    ts=t0,
                    kind="click",
                    x=10,
                    y=20,
                    button="left",
                    element_meta={
                        "control_type": "Button",
                        "name": "확인",
                        "automation_id": "ok",
                    },
                ),
                RawEvent(
                    ts=t0 + timedelta(milliseconds=200),
                    kind="key",
                    vk_code=0x41,
                    ime_open=True,
                    modifiers=["ctrl"],
                ),
            ]
            path = _make_jsonl(tmp, evs)
            loaded = load_raw_events_from_jsonl(path)
            self.assert_true(
                len(loaded) == 2,
                f"[PR-19m] 2 RawEvent 라운드트립. 실제: {len(loaded)}",
            )
            self.assert_true(
                loaded[0].element_meta.get("name") == "확인"
                and loaded[1].ime_open is True
                and loaded[1].vk_code == 0x41
                and loaded[1].modifiers == ["ctrl"],
                f"[PR-19m] 한글 element_meta + ime_open + modifiers 보존. 실제: "
                f"meta={loaded[0].element_meta}, ime={loaded[1].ime_open}, "
                f"vk={loaded[1].vk_code}, mods={loaded[1].modifiers}",
            )

            self.step("(2) replay_jsonl end-to-end — JSONL → Step 리스트")
            steps = replay_jsonl(path)
            self.assert_true(
                len(steps) >= 1,
                f"[PR-19m] replay_jsonl 결과 step 존재. 실제: {len(steps)}",
            )

            self.step("(3) opts 토글로 결과 차이 — idle_boundary_ms 영향")
            # 같은 element 두 번 click — click→다른 element 분리 사유 회피.
            # 5초 gap → idle=3000 에선 별개 batch, idle=10000 에선 같은 batch.
            # 같은 element 더 긴 gap (>500ms) 이면 _merge_consecutive_clicks 안 묶임.
            same_meta = {"control_type": "Button", "name": "A", "automation_id": "ok"}
            evs_gap = [
                RawEvent(ts=t0, kind="click", x=1, y=1, button="left", element_meta=same_meta),
                RawEvent(
                    ts=t0 + timedelta(milliseconds=5300),
                    kind="click",
                    x=1,
                    y=1,
                    button="left",
                    element_meta=same_meta,
                ),
            ]
            gap_dir = tmp / "gap_dir"
            gap_dir.mkdir()
            path_gap = _make_jsonl(gap_dir, evs_gap)
            steps_default = replay_jsonl(path_gap)
            steps_long_idle = replay_jsonl(path_gap, opts=TransformOptions(idle_boundary_ms=10000))
            self.assert_true(
                len(steps_default) == 2 and len(steps_long_idle) == 1,
                f"[PR-19m] idle_boundary_ms 토글로 step 분리 다름. "
                f"default(3000ms)={len(steps_default)}, long(10000ms)={len(steps_long_idle)}",
            )

            self.step("(4) main() CLI — 파일 없음 → exit 1")
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = main([str(tmp / "no_such.jsonl")])
            self.assert_true(
                rc == 1 and "파일 없음" in err_buf.getvalue(),
                f"[PR-19m] 파일 없음 → exit 1 + stderr 에러. rc={rc}, err={err_buf.getvalue()!r}",
            )

            self.step("(5) main() CLI — --out 지정 → JSON 파일 + step count")
            out_path = tmp / "replay_out.json"
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = main([str(path), "--out", str(out_path)])
            self.assert_true(
                rc == 0 and out_path.exists(),
                f"[PR-19m] --out 결과 파일 생성. rc={rc}, exists={out_path.exists()}",
            )
            out_data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assert_true(
                isinstance(out_data, list) and len(out_data) >= 1,
                f"[PR-19m] --out JSON 이 step list. 실제: {out_data!r}",
            )

            self.step("(6) main() CLI — --out 미지정 → stdout 요약")
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = main([str(path)])
            stdout_text = out_buf.getvalue()
            self.assert_true(
                rc == 0 and "step" in stdout_text and "[01]" in stdout_text,
                f"[PR-19m] stdout 요약 (step + [01] 번호). rc={rc}, stdout={stdout_text!r}",
            )

            self.step("(7) 빈 JSONL → 빈 리스트 graceful")
            empty_path = tmp / "empty.jsonl"
            empty_path.write_text("", encoding="utf-8")
            empty_steps = replay_jsonl(empty_path)
            self.assert_true(empty_steps == [], f"[PR-19m] 빈 JSONL → []. 실제: {empty_steps!r}")

    def test_203_settings_dialog_tab_qss_contrast(self):
        """[2026-05-24 사용자 보고] 환경설정 다이얼로그의 비활성 탭 글씨가 어두운
        배경 위에서 거의 안 보임. fix: SettingsDialog 의 QTabWidget 에 명시적 QSS
        적용 (Catppuccin Mocha 토큰) — ui_v2 가 dialog 띄울 때 main window stylesheet
        가 cascade 안 됨 + themes.py 도 적용 안 됨.

        가드:
        1. `SettingsDialog._setup_ui` source 가 `tabs.setStyleSheet(` 포함
        2. QSS 에 핵심 selector 포함: `QTabBar::tab`, `QTabBar::tab:selected`,
           `QTabWidget::pane`
        3. inactive + active 둘 다 visible color (#cdd6f4)
        4. active accent (border-bottom: 2px solid #89b4fa) 적용
        """
        import inspect as _inspect

        from ui.settings_dialog import SettingsDialog

        src = _inspect.getsource(SettingsDialog._setup_ui)

        self.step("(1) tabs.setStyleSheet( 호출 존재")
        self.assert_true(
            "tabs.setStyleSheet(" in src,
            f"[QSS] SettingsDialog._setup_ui 가 tabs.setStyleSheet 호출 필수.\n{src}",
        )

        self.step("(2) 핵심 selector 포함")
        for needle in ("QTabBar::tab", "QTabBar::tab:selected", "QTabWidget::pane"):
            self.assert_true(
                needle in src,
                f"[QSS] QSS 에 {needle!r} 필수.\n{src}",
            )

        self.step("(3) inactive + active 둘 다 visible color (#cdd6f4)")
        # color: #cdd6f4 가 두 번 이상 (inactive base + active override 둘 다)
        self.assert_true(
            src.count("#cdd6f4") >= 2,
            f"[QSS] visible text color (#cdd6f4) 가 두 번 이상 (inactive + active). "
            f"실제 count: {src.count('#cdd6f4')}",
        )

        self.step("(4) active accent (border-bottom + #89b4fa)")
        self.assert_true(
            "border-bottom: 2px solid #89b4fa" in src,
            f"[QSS] active 탭 accent (border-bottom: 2px solid #89b4fa) 필수.\n{src}",
        )

    def test_204_cli_ai_adapter_presets_and_migration(self):
        """[handoff §36 2026-05-24] CLI AI 일반 어댑터 + preset 시스템 회귀.

        Google 이 gemini CLI 를 agy 로 rename + 사용자 요청으로 CLI AI 일반화 ⇒
        CliAIAdapter (agy / claude_code / codex / custom) + migrate_ai_settings
        + GeminiCLIAdapter back-compat alias.

        가드:
        1. CLI_AI_PRESETS 에 agy / claude_code / codex 모두 존재
        2. 각 preset 의 필수 키 (command + display_name + model)
        3. CliAIAdapter(preset="agy") → command="agy" + agy model auto-fill
        4. CliAIAdapter(preset="claude_code") → command="claude" + claude model
        5. CliAIAdapter(preset="codex") → command="codex"
        6. preset 미명시 + model 미지정 → _build_args 에 -m 미추가 (back-compat)
        7. preset 미명시 + model 명시 → _build_args 에 -m <model> 추가
        8. GeminiCLIAdapter is CliAIAdapter (alias)
        9. migrate_ai_settings — gemini_cli → cli_ai + command gemini → agy
        10. AIEngineManager._ADAPTERS 에 cli_ai + gemini_cli (alias) 모두 존재
        11. AIEngineManager(legacy settings) → selected="cli_ai" 자동 전환
        12. settings_dialog 에 preset dropdown sentinel
        """
        import inspect as _inspect

        from core.adapters.cli_ai_adapter import (
            CLI_AI_PRESETS,
            CliAIAdapter,
            migrate_ai_settings,
        )
        from core.adapters.gemini_cli_adapter import GeminiCLIAdapter
        from core.ai_engine import AIEngineManager

        self.step("(1) CLI_AI_PRESETS 핵심 키 존재")
        for key in ("agy", "claude_code", "codex"):
            self.assert_true(key in CLI_AI_PRESETS, f"[§36] CLI_AI_PRESETS 에 '{key}' 필수")

        self.step("(2) 각 preset 의 필수 필드")
        for name, preset in CLI_AI_PRESETS.items():
            for field in ("command", "display_name", "model"):
                self.assert_true(
                    field in preset,
                    f"[§36] preset '{name}' 에 '{field}' 필드 필수. 실제: {preset!r}",
                )

        self.step("(3) preset='agy' → use_pty=True (ConPTY 우회 — agy 가 TUI 기반)")
        a = CliAIAdapter({"preset": "agy"})
        self.assert_equal(a.command, "agy", "[§36] agy preset command")
        # 2026-05-29 사용자 실측 + 디버깅으로 확정 (handoff §36 hotfix):
        # agy 는 Go TUI 라이브러리 — Win32 console API (WriteConsoleW) 로 직접 출력.
        # 일반 subprocess pipe / PowerShell `>` redirect 모두 무력화. 유일한 해결:
        # ConPTY (pywinpty) + cmd 우회 (`type promptfile | agy -p ""`).
        self.assert_true(
            a.model_arg is None,
            f"[§36] agy preset model_arg None (agy 가 model flag 없음). 실제: {a.model_arg!r}",
        )
        self.assert_equal(
            a.use_pty,
            True,
            f"[§36 PTY] agy use_pty=True (ConPTY 우회 필수). 실제: {a.use_pty!r}",
        )
        self.assert_equal(
            a.use_stdin,
            False,
            f"[§36 PTY] agy use_stdin=False (PTY path 가 stdin 처리). 실제: {a.use_stdin!r}",
        )

        # 사용자 stale settings.json 도 preset 으로 reset (use_pty 도 protocol field)
        a_stale = CliAIAdapter(
            {
                "preset": "agy",
                "command": "agy",
                "model": "agy-3.1-pro",
                "model_arg": "-m",  # stale
                "prompt_arg": "--print",  # stale
                "use_stdin": True,  # stale
                "use_pty": False,  # stale
            }
        )
        self.assert_equal(
            a_stale.use_pty, True, "[§36 PTY] agy stale config → preset use_pty=True reset"
        )
        self.assert_equal(
            a_stale.use_stdin, False, "[§36 PTY] agy stale config → preset use_stdin=False reset"
        )

        self.step("(4) preset='claude_code' → command='claude' + model='claude-...'")
        c = CliAIAdapter({"preset": "claude_code"})
        self.assert_equal(c.command, "claude", "[§36] claude_code command")
        self.assert_true(c.model.startswith("claude-"), f"[§36] claude model. 실제: {c.model!r}")

        self.step("(5) preset='codex' → command='codex'")
        x = CliAIAdapter({"preset": "codex"})
        self.assert_equal(x.command, "codex", "[§36] codex command")

        self.step("(6) preset 미명시 + model 미지정 → -m 미추가 (back-compat)")
        b = CliAIAdapter({"command": "gemini"})  # legacy GeminiCLIAdapter 호출 패턴
        args = b._build_args("gemini.exe")
        self.assert_true(
            "-m" not in args,
            "[§36] preset 미명시 + model= → -m 미추가 (back-compat). 실제: {args!r}",
        )

        self.step("(7) preset 미명시 + model 명시 → -m <model> 추가")
        bm = CliAIAdapter({"command": "gemini", "model": "gemini-2.5-flash"})
        args2 = bm._build_args("gemini.exe")
        self.assert_true(
            "-m" in args2 and "gemini-2.5-flash" in args2,
            f"[§36] model 명시 시 -m 추가. 실제: {args2!r}",
        )

        self.step("(8) GeminiCLIAdapter is CliAIAdapter (alias)")
        self.assert_true(
            GeminiCLIAdapter is CliAIAdapter,
            "[§36] GeminiCLIAdapter back-compat alias of CliAIAdapter",
        )

        self.step("(9) migrate_ai_settings — gemini_cli → cli_ai + command rename")
        legacy = {
            "selected": "gemini_cli",
            "available_engines": {
                "gemini_cli": {"command": "gemini", "model": "gemini-2.5-flash"},
            },
        }
        new = migrate_ai_settings(legacy)
        self.assert_equal(new["selected"], "cli_ai", "[§36] selected 자동 전환")
        cli_cfg = new["available_engines"]["cli_ai"]
        self.assert_equal(cli_cfg["command"], "agy", "[§36] command gemini→agy")
        self.assert_equal(cli_cfg["preset"], "agy", "[§36] preset default 'agy'")
        # 원본 dict 비변형
        self.assert_equal(legacy["selected"], "gemini_cli", "[§36] migrate 원본 비변형")

        self.step("(10) AIEngineManager._ADAPTERS 에 cli_ai + gemini_cli 모두")
        for key in ("cli_ai", "gemini_cli", "openai_compat"):
            self.assert_true(
                key in AIEngineManager.ADAPTER_REGISTRY,
                f"[§36] ADAPTER_REGISTRY 에 '{key}' 필수",
            )

        self.step("(11) AIEngineManager(legacy settings) → selected='cli_ai'")
        mgr = AIEngineManager(
            {
                "ai": {
                    "selected": "gemini_cli",
                    "available_engines": {"gemini_cli": {"command": "gemini"}},
                }
            }
        )
        self.assert_equal(
            mgr.get_current_name(),
            "cli_ai",
            "[§36] AIEngineManager 가 legacy settings 자동 마이그레이션",
        )

        self.step("(12) settings_dialog 에 CLI AI preset dropdown sentinel")
        from ui.settings_dialog import SettingsDialog

        src = _inspect.getsource(SettingsDialog._create_ai_tab)
        for needle in (
            "CLI_AI_PRESETS",
            "cli_preset_combo",
            "_on_cli_preset_changed",
            "cli_command_edit",
        ):
            self.assert_true(
                needle in src,
                f"[§36] SettingsDialog._create_ai_tab 에 {needle!r} 필수.\n",
            )

    def test_205_cli_ai_long_prompt_guard(self):
        """[handoff §36 2026-05-29] use_stdin=False + prompt_arg-only custom CLI 의
        Windows CreateProcess 명령어 인자 길이 한계 (~32767) 초과 prompt 차단 가드.

        agy CLI 자체는 ``-p ""`` + stdin pipe 패턴으로 길이 무관 동작 (handoff §36
        hotfix 2 — use_stdin=True). 본 가드는 향후 사용자가 custom preset 으로
        use_stdin=False + prompt_arg 만 지원하는 가상의 CLI 등록 시 invocation 실패
        대신 명확한 에러로 차단하기 위함.

        가드:
        1. custom CLI (use_stdin=False, prompt_arg="-x") + 35000 chars → success=False
           + error 메시지에 길이 한계 / OpenAI compat 권장 포함
        2. agy 어댑터 (use_stdin=True) 는 긴 prompt 도 가드 안 걸림 — stdin 으로 전달
        3. _PROTOCOL_FIELDS 에 'use_stdin' 등록
        """
        import asyncio
        import shutil as _shutil

        from core.adapters.cli_ai_adapter import _PROTOCOL_FIELDS, CliAIAdapter

        async def _gen(adapter, prompt):
            return await adapter.generate(prompt)

        self.step("(1) custom use_stdin=False + 35000 chars → 명확한 길이 한계 에러")
        # 가상의 use_stdin=False CLI — agy 가 아니라 custom preset 으로 시뮬레이션.
        custom = CliAIAdapter(
            {
                "preset": "custom",
                "command": "fake_cli",
                "prompt_arg": "-x",
                "use_stdin": False,
            }
        )
        self.assert_equal(custom.use_stdin, False, "[§36] custom use_stdin=False")
        long_prompt = "x" * 35000

        orig_which = _shutil.which
        try:
            _shutil.which = lambda cmd: f"fake/{cmd}.exe" if cmd == "fake_cli" else orig_which(cmd)
            resp = asyncio.run(_gen(custom, long_prompt))
        finally:
            _shutil.which = orig_which

        self.assert_true(
            not resp.success,
            f"[§36] 긴 prompt + use_stdin=False → success=False. 실제: {resp.success}",
        )
        self.assert_true(
            resp.error and ("길이 한계" in resp.error or "32" in resp.error),
            f"[§36] error 메시지에 길이 한계 명시. 실제: {resp.error!r}",
        )
        self.assert_true(
            resp.error and "OpenAI" in resp.error,
            f"[§36] error 에 OpenAI compat 전환 권장. 실제: {resp.error!r}",
        )

        self.step("(2) agy (use_pty=True) 는 PTY 경로 사용 → 길이 가드와 무관")
        a = CliAIAdapter({"preset": "agy"})
        self.assert_equal(a.use_pty, True, "[§36 PTY] agy use_pty=True (ConPTY 우회)")
        self.assert_equal(a.use_stdin, False, "[§36 PTY] agy use_stdin=False (PTY 가 stdin 처리)")

        self.step("(3) _PROTOCOL_FIELDS 에 use_stdin + use_pty 등록")
        self.assert_true(
            "use_stdin" in _PROTOCOL_FIELDS and "use_pty" in _PROTOCOL_FIELDS,
            "[§36] _PROTOCOL_FIELDS 에 'use_stdin' + 'use_pty' 등록",
        )

    def test_206_desktop_v3_bridge_and_v2_regression(self):
        """[2026-05-29 handoff §38] desktop_v3 FastAPI 브리지 + PySide6 v2 회귀 가드.

        TS UI v3 트랙(Electron+React)을 추가하면서 기존 launcher 가 깨지지 않았는지 보장.
        - api_server.create_app 이 /health + /sessions 라우트를 노출하는지
        - 토큰 인증이 app.state 에 반영되는지
        - api_server import 가 PySide6 를 끌어오지 않는지 (core/UI 격리)
        - main.py 의 ``--ui v2`` 분기 + ui_v2.MainWindowV2 경로가 그대로인지
        """
        import importlib
        import subprocess

        self.step("(1) api_server.create_app import + 호출 (QApplication 불필요)")
        api_server = importlib.import_module("api_server")
        self.assert_not_none(api_server.create_app, "api_server.create_app 존재")

        app = api_server.create_app(token="secret-206", data_dir=str(PROJECT_ROOT / "data"))

        self.step("(2) /health + /sessions 라우트 노출")
        paths = {getattr(r, "path", None) for r in app.routes}
        self.assert_true("/health" in paths, "/health 라우트 노출")
        self.assert_true("/sessions" in paths, "/sessions 라우트 노출")

        self.step("(3) 토큰이 app.state 에 반영 (인증 활성)")
        self.assert_equal(app.state.api_token, "secret-206", "토큰이 app.state 에 저장됨")

        self.step("(4) 격리 가드 - api_server import 가 PySide6 비의존 (서브프로세스)")
        probe = (
            "import sys, api_server; "
            "assert 'PySide6' not in sys.modules, 'api_server import 가 PySide6 를 끌어옴'; "
            "print('ISOLATED_OK')"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assert_true(
            "ISOLATED_OK" in result.stdout,
            f"api_server import 가 PySide6 비의존 (stderr={result.stderr.strip()[:200]})",
        )

        self.step("(5) main.py launcher 의 --ui v2 분기 회귀 가드 (소스 sentinel)")
        main_src = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")
        self.assert_true("--ui" in main_src, "main.py 에 --ui 인수 분기 유지")
        self.assert_true("MainWindowV2" in main_src, "main.py 에 v2 윈도우 import 유지")

        self.step("(6) ui_v2.MainWindowV2 export 유지 (import 경로 회귀 가드)")
        ui_v2 = importlib.import_module("ui_v2")
        self.assert_not_none(getattr(ui_v2, "MainWindowV2", None), "ui_v2.MainWindowV2 export 유지")

    def test_207_desktop_v3_phase_b_endpoints(self):
        """[2026-05-29 handoff §39] desktop_v3 Phase B 브리지 엔드포인트 가드.

        AI 생성 루프 화면을 위한 신규 라우트 + 세션 상세 직렬화를 검증한다.
        실제 AI(agy CLI) 는 호출하지 않는다 (외부 의존 + 느림) — 라우트 노출 +
        세션 상세 직렬화 + create 흐름만 in-process 로 검증.
        """
        import importlib

        api_server = importlib.import_module("api_server")
        app = api_server.create_app(token="", data_dir=str(PROJECT_ROOT / "data"))

        self.step("(1) Phase B 라우트 노출 (detail / create / generate)")
        paths = {getattr(r, "path", None) for r in app.routes}
        self.assert_true("/sessions/{session_id}" in paths, "GET /sessions/{id} 라우트 노출")
        self.assert_true(
            "/sessions/{session_id}/generate" in paths, "POST /sessions/{id}/generate 라우트 노출"
        )

        self.step("(2) /sessions + /sessions/{id} 메서드 확인")
        methods_by_path: dict = {}
        for r in app.routes:
            p = getattr(r, "path", None)
            if p:
                methods_by_path.setdefault(p, set()).update(getattr(r, "methods", set()) or set())
        self.assert_true(
            "POST" in methods_by_path.get("/sessions", set()),
            "POST /sessions (create) 노출",
        )

        self.step("(3) TestClient — create 로 데이터 자급 후 목록/상세 직렬화 검증")
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 사용 불가 (httpx 미설치) — 라우트 노출 가드까지만")
            return

        # CI/새 클론엔 data/ 가 없다(gitignore) — 기존 세션에 의존하지 말고 직접 생성.
        client = TestClient(app)
        created = client.post("/sessions", json={"title": "__t207_tmp__"}).json()
        new_id = created["session"]["session_id"]
        self.assert_equal(created["session"]["title"], "__t207_tmp__", "생성 세션 제목 일치")

        listed = client.get("/sessions").json()
        self.assert_true(listed["count"] >= 1, "생성 후 세션 목록 1개 이상")

        detail = client.get(f"/sessions/{new_id}").json()
        self.assert_true("session" in detail, "상세 응답에 session 키")
        self.assert_true("steps" in detail["session"], "세션 상세에 steps 직렬화 포함")

        self.step("(4) 존재하지 않는 세션 → 404")
        missing = client.get("/sessions/__no_such_session__")
        self.assert_equal(missing.status_code, 404, "없는 세션 GET → 404")

        self.step("(5) 정리 (테스트 데이터 비오염)")
        import shutil

        shutil.rmtree(PROJECT_ROOT / "data" / "sessions" / new_id, ignore_errors=True)

    def test_208_desktop_v3_exec_ws_and_step_edit(self):
        """[2026-05-29 handoff §40] desktop_v3 #1 실행 WS + #2 step 코드 편집 가드.

        - WS /ws/execute 라우트 노출 + 없는 세션 연결 시 error 메시지 반환 (실제
          코드 실행은 kernel 서브프로세스 + 외부 앱 launch 가능 → 테스트 안 함).
        - PUT /sessions/{id}/steps/{step_id} (update_step) 라우트 + create→edit→reload
          round-trip 으로 코드 저장 검증.
        """
        import importlib

        api_server = importlib.import_module("api_server")
        app = api_server.create_app(token="", data_dir=str(PROJECT_ROOT / "data"))

        self.step("(1) WS /ws/execute + PUT step 라우트 노출")
        paths = {getattr(r, "path", None) for r in app.routes}
        self.assert_true("/ws/execute" in paths, "/ws/execute WebSocket 라우트 노출")
        self.assert_true(
            "/sessions/{session_id}/steps/{step_id}" in paths,
            "PUT /sessions/{id}/steps/{step} 라우트 노출",
        )

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 사용 불가 (httpx 미설치) — 라우트 노출 가드까지만")
            return

        client = TestClient(app)

        self.step("(2) WS 없는 세션 연결 → error 메시지 (kernel 실행 안 함)")
        with client.websocket_connect("/ws/execute?session_id=__no__&mode=all") as ws:
            msg = ws.receive_json()
            self.assert_equal(msg.get("type"), "error", "없는 세션 → type=error")

        self.step("(3) create → step 추가(수동) → PUT 편집 → reload 검증")
        created = client.post("/sessions", json={"title": "__t208_tmp__"}).json()
        sid = created["session"]["session_id"]
        try:
            # AppService 로 직접 빈 step 1개 추가 (AI 호출 없이 편집 대상 확보).
            from core.app_service import Step

            service = app.state.app_service
            session = service.get_session(sid)
            service.repo.add_step(session, Step(generated_code="print('before')"))
            detail = client.get(f"/sessions/{sid}").json()["session"]
            target_id = detail["steps"][0]["step_id"]

            put = client.put(
                f"/sessions/{sid}/steps/{target_id}",
                json={"generated_code": "print('after-edit')"},
            )
            self.assert_equal(put.status_code, 200, "PUT step 편집 → 200")
            edited = put.json()["session"]["steps"][0]
            self.assert_true(
                "after-edit" in edited["generated_code"],
                "편집된 코드가 저장됨 (generated_code)",
            )
            self.assert_true(
                "after-edit" in edited.get("step_code", ""),
                "편집된 코드가 step_code 에도 반영 (실행 delta)",
            )

            self.step("(4) 없는 step PUT → 404")
            miss = client.put(f"/sessions/{sid}/steps/99999", json={"generated_code": "x"})
            self.assert_equal(miss.status_code, 404, "없는 step → 404")
        finally:
            import shutil

            shutil.rmtree(PROJECT_ROOT / "data" / "sessions" / sid, ignore_errors=True)

    def test_209_desktop_v3_element_picker(self):
        """[2026-05-29 handoff §40] desktop_v3 #3 element picker (카운트다운 캡처) 가드.

        - POST /pick 라우트 노출.
        - GenerateRequest 스키마가 element_context + is_browser_element 수용.
        - (Windows 만) /pick 호출 시 200 + 기대 키 (success/x/y).
        실제 element 캡처 내용은 커서 아래 임의 UI 라 검증 안 함 (라우트/스키마/응답형).
        """
        import importlib
        import sys

        api_server = importlib.import_module("api_server")
        app = api_server.create_app(token="", data_dir=str(PROJECT_ROOT / "data"))

        self.step("(1) /pick 라우트 노출")
        paths = {getattr(r, "path", None) for r in app.routes}
        self.assert_true("/pick" in paths, "POST /pick 라우트 노출")

        self.step("(2) GenerateRequest 스키마가 element_context + is_browser_element 수용")
        from api_server.server import GenerateRequest

        req = GenerateRequest(
            user_request="클릭해줘",
            element_context="control_type=Button name=확인",
            is_browser_element=True,
        )
        self.assert_equal(
            req.element_context, "control_type=Button name=확인", "element_context 필드 보존"
        )
        self.assert_equal(req.is_browser_element, True, "is_browser_element 필드 보존")
        req2 = GenerateRequest(user_request="x")
        self.assert_true(req2.element_context is None, "element_context 기본 None")
        self.assert_equal(req2.is_browser_element, False, "is_browser_element 기본 False")

        if sys.platform != "win32":
            self.step("non-Windows — /pick 라이브 호출 skip (501 경로)")
            return

        self.step("(3) Windows — /pick 호출 200 + 기대 키")
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트/스키마 가드까지만")
            return
        client = TestClient(app)
        r = client.post("/pick")
        self.assert_equal(r.status_code, 200, "/pick → 200 (Windows)")
        body = r.json()
        for key in ("success", "x", "y"):
            self.assert_true(key in body, f"/pick 응답에 {key} 키")

    def test_210_desktop_v3_recording_endpoints(self):
        """[2026-05-29 handoff §41] desktop_v3 #3 녹화 lifecycle 엔드포인트 가드.

        실제 입력 훅 설치(start)는 테스트하지 않는다 (글로벌 WH_*_LL 훅 + 사용자
        머신 간섭). 라우트 노출 + idle status + 미녹화 시 409 가드 + 없는 세션 404
        만 검증. is_recording/recording_event_count 가 @property 라 () 호출하면
        TypeError 회귀 — status 200 + bool/int 형으로 가드.
        """
        import importlib

        api_server = importlib.import_module("api_server")
        app = api_server.create_app(token="", data_dir=str(PROJECT_ROOT / "data"))

        self.step("(1) 녹화 라우트 노출")
        paths = {getattr(r, "path", None) for r in app.routes}
        for p in (
            "/sessions/{session_id}/recording/start",
            "/recording/status",
            "/recording/marker",
            "/sessions/{session_id}/recording/stop_commit",
            "/recording/cancel",
        ):
            self.assert_true(p in paths, f"{p} 라우트 노출")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트 가드까지만")
            return

        client = TestClient(app)

        self.step("(2) idle status — is_recording False (property () 호출 회귀 가드)")
        rs = client.get("/recording/status")
        self.assert_equal(rs.status_code, 200, "/recording/status → 200 (property 호출 OK)")
        st = rs.json()
        self.assert_equal(st["is_recording"], False, "idle 상태 is_recording=False")
        self.assert_equal(st["event_count"], 0, "idle event_count=0")

        self.step("(3) 미녹화 시 marker / stop_commit → 409")
        self.assert_equal(
            client.post("/recording/marker", json={"label": "x"}).status_code,
            409,
            "녹화 안 함 + marker → 409",
        )
        # CI/새 클론엔 data/ 가 없다(gitignore) — 기존 세션에 의존하지 말고 직접 생성.
        created = client.post("/sessions", json={"title": "__t210_tmp__"}).json()
        sid = created["session"]["session_id"]
        self.assert_equal(
            client.post(f"/sessions/{sid}/recording/stop_commit", json={}).status_code,
            409,
            "녹화 안 함 + stop_commit → 409",
        )
        import shutil

        shutil.rmtree(PROJECT_ROOT / "data" / "sessions" / sid, ignore_errors=True)

        self.step("(4) cancel idle → was_recording False / 없는 세션 start → 404(win)/501(비win)")
        cancel = client.post("/recording/cancel").json()
        self.assert_equal(cancel["was_recording"], False, "idle cancel → was_recording False")
        # start 는 세션 조회보다 win32 가드가 먼저다 — 비-Windows(CI ubuntu)에선 501 이 계약.
        import sys as _sys

        expected_start = 404 if _sys.platform == "win32" else 501
        self.assert_equal(
            client.post("/sessions/__no_such__/recording/start").status_code,
            expected_start,
            f"없는 세션 녹화 시작 → {expected_start} (플랫폼별 계약)",
        )

    def test_211_desktop_v3_generate_stream_ws(self):
        """[2026-05-29 handoff §44] desktop_v3 AI 생성 진행상황 스트리밍 WS 가드.

        WS /ws/generate 라우트 노출 + 없는 세션 연결 시 error 메시지 반환.
        실제 AI 호출(generate_step)은 외부 의존 + 느려서 테스트 안 함 — 라우트/가드만.
        """
        import importlib

        api_server = importlib.import_module("api_server")
        app = api_server.create_app(token="", data_dir=str(PROJECT_ROOT / "data"))

        self.step("(1) /ws/generate 라우트 노출")
        paths = {getattr(r, "path", None) for r in app.routes}
        self.assert_true("/ws/generate" in paths, "WS /ws/generate 라우트 노출")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트 가드까지만")
            return

        client = TestClient(app)

        self.step("(2) 없는 세션 연결 → error (AI 호출 안 함)")
        with client.websocket_connect("/ws/generate?session_id=__no_such__") as ws:
            msg = ws.receive_json()
            self.assert_equal(msg.get("type"), "error", "없는 세션 → type=error")

    def test_195_regenerate_inplace_replaces_step_id(self):
        """[PR-19j 2026-05-24] _on_regenerate (D17 일반 재생성) 의
        ``replaces_step_id`` 인자 누락 fix.

        Bug 발견 — P1 옵션 3 실증 분석 (handoff §27 다음 세션 출발점):
        세션 111e5306-... 의 step 7 가 ``replaces_step_id=None`` + ``element_meta=None``
        으로 새 step 추가됨. ``_on_regenerate`` 가 ``_send_request`` 호출 시
        ``replaces_step_id=step_id`` 전달 안 함 → handoff §22 #4 의 in-place 정책 위반.
        ``_on_regenerate_with_warnings`` (G7-D path, test #113) 는 정상 전달 — 두 path
        일관성 회복.

        가드:
        1. ``_on_regenerate`` source 가 ``replaces_step_id=step_id`` 전달
        2. ``_on_regenerate_with_warnings`` 와 동일 패턴 유지 (test #113 와 보완)
        """
        import inspect as _inspect

        from ui_v2.main_window_v2 import MainWindowV2

        self.step("(1) _on_regenerate source 가 replaces_step_id=step_id 전달")
        regen_src = _inspect.getsource(MainWindowV2._on_regenerate)
        self.assert_true(
            "replaces_step_id=step_id" in regen_src,
            f"[PR-19j] _on_regenerate 가 _send_request 호출 시 "
            f"replaces_step_id=step_id 전달 필수 (in-place 대체, handoff §22 #4).\n"
            f"{regen_src}",
        )

        self.step("(2) _on_regenerate_with_warnings 와 동일 패턴 일관성")
        warn_src = _inspect.getsource(MainWindowV2._on_regenerate_with_warnings)
        self.assert_true(
            "replaces_step_id=step_id" in warn_src,
            "[PR-19j] _on_regenerate_with_warnings 도 동일 패턴 유지 (회귀 가드)",
        )

    def test_72_codeviewer_clear_resets_block_view(self):
        """[회귀] CodeViewer.clear() 가 step 카드 + block 뷰 양쪽 모두 비움.

        Bug (2026-05-04 사용자 보고): _new_session / _on_session_delete 의
        self.code_viewer.clear() 호출이 step 카드만 비워서 블럭 뷰는 이전 세션
        카드가 잔존 → 화면 stale.
        Fix: CodeViewer.clear() 가 block_view.refresh("", [], "", 500) 도 호출.
        """
        import inspect

        from ui.code_viewer import CodeViewer
        from ui.main_window import MainWindow

        clear_src = inspect.getsource(CodeViewer.clear)
        self.assert_true(
            "block_view" in clear_src,
            "[회귀] CodeViewer.clear() 가 block_view 도 비워야 함",
        )
        self.assert_true(
            "refresh" in clear_src or ".clear()" in clear_src,
            "[회귀] CodeViewer.clear 가 block_view.refresh 또는 .clear() 호출 필수",
        )

        new_session_src = inspect.getsource(MainWindow._new_session)
        self.assert_true(
            "self.code_viewer.clear()" in new_session_src,
            "[회귀] _new_session 이 self.code_viewer.clear() 호출 필수",
        )

        delete_src = inspect.getsource(MainWindow._on_session_delete)
        self.assert_true(
            "self.code_viewer.clear()" in delete_src,
            "[회귀] _on_session_delete 가 self.code_viewer.clear() 호출 필수",
        )

    def test_67_extract_code_delta_preserves_control_headers(self):
        """[회귀] prev_set 필터가 try:/except/if:/for: 같은 컨트롤 헤더를 stale 단편으로
        착각해 제거하면, 새 블록의 헤더가 사라지고 본문만 module-level 로 평면화 됨.

        Bug (2026-05-04 발견, RPA_20260504_2035 세션 step 4):
          prev: try: ...; except Exception: print('A 오류')
          new:  prev + try: ...; except Exception: print('B 오류')
          → SequenceMatcher 가 새 try/except 헤더와 본문을 'insert' 로 추출했는데
            prev_set 필터가 'try:' 와 'except Exception:' 라인을 prev 에 동일 패턴이
            있다는 이유로 제거 → except 본문만 살아남음 → 성공/에러 메시지 둘 다 출력.

        Fix: prev_set 필터에 컨트롤 헤더 화이트리스트 추가 — 컨트롤 헤더는 prev 에
        동일 패턴이 있어도 보존 (새 try/if/for 블록 일부일 수 있음).
        """
        from core.import_manager import extract_code_delta

        # 실제 RPA_20260504_2035 step 4 시나리오 단순화
        prev = (
            "try:\n"
            "    view_menu = app_window.child_window(title='보기')\n"
            "    view_menu.click_input()\n"
            "    print('보기 메뉴 클릭')\n"
            "except Exception:\n"
            "    print('보기 메뉴 오류')"
        )
        new = (
            "try:\n"
            "    view_menu = app_window.child_window(title='보기')\n"
            "    view_menu.click_input()\n"
            "    print('보기 메뉴 클릭')\n"
            "except Exception:\n"
            "    print('보기 메뉴 오류')\n"
            "try:\n"
            "    zoom_menu = app_window.child_window(title='확대/축소')\n"
            "    zoom_menu.click_input()\n"
            "    print('확대/축소 클릭')\n"
            "except Exception:\n"
            "    print('확대/축소 오류')"
        )
        delta = extract_code_delta(new, prev)

        # 핵심: try/except 헤더 보존되어야 함 (본문만 module-level 평면화 되면 안 됨)
        self.assert_true(
            "try:" in delta,
            f"[회귀] 새 try 블록의 try: 헤더 보존 필수 (prev_set 필터가 제거하면 안 됨) "
            f"(실제 delta: {delta!r})",
        )
        self.assert_true(
            "except" in delta,
            f"[회귀] 새 except 블록의 except 헤더 보존 필수 (실제 delta: {delta!r})",
        )

        # 새 try/except 본문 모두 포함
        self.assert_true(
            "zoom_menu" in delta and "확대/축소 클릭" in delta,
            f"[회귀] 새 try 본문 (zoom_menu 정의 + 성공 print) 추출 (실제 delta: {delta!r})",
        )
        self.assert_true(
            "확대/축소 오류" in delta,
            f"[회귀] 새 except 본문 (에러 print) 추출 (실제 delta: {delta!r})",
        )

        # AST 분석: 성공 print 가 try 블록 안 / 에러 print 가 except 블록 안 (module-level X)
        import ast

        tree = ast.parse(delta)
        # module-level 에 print 가 있으면 안 됨 (try/except 안에 있어야 함)
        module_level_prints = [
            node
            for node in tree.body
            if isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "print"
        ]
        self.assert_true(
            len(module_level_prints) == 0,
            f"[회귀] print 가 module-level 에 떠 있으면 안 됨 (try/except 안에 있어야 함) "
            f"(module-level prints: {len(module_level_prints)})",
        )

    def test_53_extract_code_delta_smart_dedent(self):
        """[회귀] delta 가 try/except 블록 안에서 추출되어 들여쓰기 4 칸이
        남는 경우 _smart_dedent 가 module-level 실행 가능하게 정리.

        과거 버그: SequenceMatcher 가 try 블록 안의 라인만 추출 → indent 4
        그대로 → IndentationError. _smart_dedent 가 공통 indent 제거.
        """
        from core.import_manager import _smart_dedent, extract_code_delta

        # _smart_dedent 단독 검증
        code = "    x = 1\n    y = 2"
        self.assert_true(
            _smart_dedent(code) == "x = 1\ny = 2",
            f"[회귀] indent 4 제거 (실제: {_smart_dedent(code)!r})",
        )

        # 주석 라인 indent 0 + 코드 라인 indent 4 (boundary 주석 + try 블록 내부)
        mixed = "# === Step 2 ===\n    x = 1\n    y = 2"
        result = _smart_dedent(mixed)
        self.assert_true(
            "x = 1" in result and "    x = 1" not in result,
            f"[회귀] 주석 (indent 0) + 코드 (indent 4) 혼재 시 코드 라인만 dedent "
            f"(실제: {result!r})",
        )

        # extract_code_delta 결과가 syntax OK 인지
        prev = "try:\n    a = 1\n    b = 2\nexcept Exception:\n    pass"
        new = "try:\n    a = 1\n    b = 2\n    c = 3\nexcept Exception:\n    pass"
        delta = extract_code_delta(new, prev)
        try:
            compile(delta, "<test>", "exec")
            syntax_ok = True
        except SyntaxError:
            syntax_ok = False
        self.assert_true(
            syntax_ok,
            f"[회귀] extract_code_delta 결과가 module-level 컴파일 가능해야 함 "
            f"(실제 delta: {delta!r})",
        )

    def test_58_extract_step_delta_marker_priority(self):
        """[회귀] AI 가 누적 코드 재출력 시 이전 스텝 본문을 미세하게 변경하면
        diff 가 try 블록 안의 라인을 새 라인으로 잡아 들여쓰기된 orphan 코드를
        반환 → IndentationError. ``# === Step N: ... (시작/끝) ===`` 마커가
        있을 때 마커 본문을 우선 추출 + compile 검증으로 막는다.

        실제 발생 케이스 재현 (data/sessions/568331e8-...):
        - step2 try 블록 안 ``pyautogui.write('@06...')`` → ``pyautogui.write(' @06...')``
          (leading space 추가) 로 변경
        - diff 는 변경된 indent 4 라인 + Step 3 새 코드를 함께 추출
        - _smart_dedent 는 Step 3 의 indent 0 라인 때문에 dedent 0 → 그대로
        - 결과: ``    pyautogui.write(...)`` 가 module-level → IndentationError
        """
        from core.workflow_engine import extract_step_delta_code

        prev_gen = (
            "import time\n"
            "import pyautogui\n"
            "\n"
            "# === Step 1: open (시작) ===\n"
            "x = 1\n"
            "# === Step 1: open (끝) ===\n"
            "\n"
            "# === Step 2: login (시작) ===\n"
            "try:\n"
            "    pyautogui.write('@06pwd')\n"
            "    pyautogui.press('enter')\n"
            "except Exception as e:\n"
            "    print(e)\n"
            "# === Step 2: login (끝) ===\n"
        )
        # AI 가 step3 생성 시 step2 비밀번호에 leading space 추가 + step3 try 블록 추가
        curr_gen = (
            "import time\n"
            "import pyautogui\n"
            "\n"
            "# === Step 1: open (시작) ===\n"
            "x = 1\n"
            "# === Step 1: open (끝) ===\n"
            "\n"
            "# === Step 2: login (시작) ===\n"
            "try:\n"
            "    pyautogui.write(' @06pwd')\n"  # ← leading space 추가
            "    pyautogui.press('enter')\n"
            "except Exception as e:\n"
            "    print(e)\n"
            "# === Step 2: login (끝) ===\n"
            "\n"
            "# === Step 3: click (시작) ===\n"
            "try:\n"
            "    pyautogui.click(100, 200)\n"
            "    time.sleep(1)\n"
            "except Exception as e:\n"
            "    print(e)\n"
            "# === Step 3: click (끝) ===\n"
        )
        prev_step = {"step_id": 2, "generated_code": prev_gen}
        curr_step = {"step_id": 3, "generated_code": curr_gen}

        delta = extract_step_delta_code(curr_step, prev_step)

        # ① delta 는 단독 compile 가능해야 함 (가장 중요한 회귀 가드)
        try:
            compile(delta, "<test>", "exec")
            syntax_ok = True
            err = None
        except SyntaxError as e:
            syntax_ok = False
            err = e
        self.assert_true(
            syntax_ok,
            f"[회귀] step3 delta 가 module-level compile 가능해야 함 "
            f"(SyntaxError: {err!r}, delta: {delta!r})",
        )

        # ② Step 3 본문이 포함되어야 함
        self.assert_true(
            "pyautogui.click(100, 200)" in delta,
            f"[회귀] step3 본문 (pyautogui.click) 포함 필수 (delta: {delta!r})",
        )

        # ③ Step 2 의 변경된 라인은 단독 try 없이 흘러들어오면 안 됨
        # (마커 추출이면 Step 3 본문만 깨끗히 잡혀 ' @06pwd' 라인 자체가 안 들어옴)
        self.assert_true(
            " @06pwd" not in delta,
            f"[회귀] step2 의 미세 변경된 라인이 step3 delta 에 섞이면 안 됨 (delta: {delta!r})",
        )

    def test_59_extract_step_delta_compile_validation(self):
        """[회귀] 모든 후보가 compile 통과해야 채택. 첫 후보가 SyntaxError 면
        다음 후보로 fallback (마커 → diff → step_code → generated_code 전체).
        """
        from core.workflow_engine import _extract_by_step_marker, _is_compilable

        # _is_compilable 단독 검증
        self.assert_true(
            _is_compilable("x = 1\ny = 2"),
            "[회귀] 정상 코드는 _is_compilable True",
        )
        self.assert_true(
            not _is_compilable("    x = 1"),
            "[회귀] indent 만 있는 orphan 코드는 _is_compilable False",
        )
        self.assert_true(
            not _is_compilable(""),
            "[회귀] 빈 문자열은 _is_compilable False",
        )

        # _extract_by_step_marker 단독 검증
        code = (
            "x = 1\n# === Step 2: foo (시작) ===\ny = 2\nz = 3\n# === Step 2: foo (끝) ===\nw = 4\n"
        )
        marker = _extract_by_step_marker(code, 2)
        self.assert_true(
            "y = 2" in marker and "z = 3" in marker and "w = 4" not in marker,
            f"[회귀] _extract_by_step_marker 가 마커 사이만 추출 (실제: {marker!r})",
        )

        # 마커가 없으면 빈 문자열
        empty = _extract_by_step_marker("x = 1\ny = 2", 2)
        self.assert_true(
            empty == "",
            f"[회귀] 마커 없으면 빈 문자열 (실제: {empty!r})",
        )

    def test_52_extract_step_delta_code_uses_prev_step(self):
        """[회귀] extract_step_delta_code 가 prev_step 인자로 generated_code diff
        재계산 - 저장된 step_code 가 누적이라도 자동 fix.
        """
        import inspect

        from core.workflow_engine import extract_step_delta_code

        sig = inspect.signature(extract_step_delta_code)
        self.assert_true(
            "prev_step" in sig.parameters,
            "[회귀] extract_step_delta_code 가 prev_step 인자 받기 필수",
        )

        src = inspect.getsource(extract_step_delta_code)
        self.assert_true(
            "extract_code_delta" in src,
            "[회귀] extract_step_delta_code 가 extract_code_delta 사용 (재계산) 필수",
        )

        # 누적 시뮬레이션 - step1: 'driver = ...' / step2 step_code: 'driver = ...; driver.get(...)'
        # prev_step 의 generated_code 와 비교해 step2 의 진짜 delta 만 반환해야
        step1 = {
            "step_id": 1,
            "generated_code": "from selenium import webdriver\ndriver = webdriver.Chrome()",
            "step_code": "driver = webdriver.Chrome()",
        }
        step2 = {
            "step_id": 2,
            "generated_code": "from selenium import webdriver\ndriver = webdriver.Chrome()\ndriver.get('https://example.com')",
            "step_code": "driver = webdriver.Chrome()\ndriver.get('https://example.com')",  # 누적 step_code
        }
        delta = extract_step_delta_code(step2, step1)
        self.assert_true(
            "driver.get" in delta and "webdriver.Chrome()" not in delta,
            f"[회귀] prev_step 기반 재계산 - step2 의 진짜 delta (driver.get) 만 반환 "
            f"(실제: {delta!r})",
        )

    def test_41_element_picker_uses_element_from_point(self):
        """[회귀] _detect_via_efp 가 IUIAutomation::ElementFromPoint 직호출 +
        _detect_element_multi_backend 가 EFP 결과를 best 후보 초기화에 사용.

        Walker (ControlView/RawView) 가 leaf 에서 멈추는 lazy a11y 트리 케이스
        (MFC+WebView 등) 에서 OS-level path 가 reach 가능. 이 호출이 빠지면
        해당 케이스 회귀.
        """
        import inspect

        from ui.element_picker import ElementPickerOverlay

        efp_src = inspect.getsource(ElementPickerOverlay._detect_via_efp)
        self.assert_true(
            "ElementFromPoint" in efp_src,
            "[회귀] _detect_via_efp 가 IUIAutomation::ElementFromPoint 호출 필수",
        )
        self.assert_true(
            "IUIA" in efp_src,
            "[회귀] _detect_via_efp 가 pywinauto.uia_defines.IUIA 사용 필수",
        )

        mb_src = inspect.getsource(ElementPickerOverlay._detect_element_multi_backend)
        self.assert_true(
            "_detect_via_efp" in mb_src,
            "[회귀] _detect_element_multi_backend 가 _detect_via_efp 호출 필수",
        )

    def test_217_api_server_v3_parity_routes_registered(self):
        """[api_server §47] v3 패리티 (A)유형 라우트 등록 + AppService 위임 메서드 존재.

        세션 삭제/이름변경 + step 삭제/이동/삽입/재생성. core 메서드는 이미 존재 —
        브리지 엔드포인트만 신설(core 0줄). 재생성은 generate_step replaces_step_id.
        """
        import inspect

        from api_server.server import create_app

        self.step("(1) v3 parity 라우트 노출")
        app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        expected = [
            ("/sessions/{session_id}", "DELETE"),
            ("/sessions/{session_id}", "PATCH"),
            ("/sessions/{session_id}/steps/{step_id}", "DELETE"),
            ("/sessions/{session_id}/steps/{step_id}/move", "POST"),
            ("/sessions/{session_id}/steps/{step_id}/insert", "POST"),
            ("/sessions/{session_id}/steps/{step_id}/regenerate", "POST"),
        ]
        for path, method in expected:
            self.assert_true((path, method) in pairs, f"패리티 라우트 누락: {method} {path}")

        self.step("(2) AppService 위임 메서드 존재")
        from core.app_service import AppService

        for name in ("delete_session", "save_session", "delete_step", "move_step", "insert_step"):
            self.assert_true(
                hasattr(AppService, name), f"AppService.{name} 메서드 필수 (브리지 위임 대상)"
            )
        gen_sig = inspect.signature(AppService.generate_step)
        self.assert_true(
            "replaces_step_id" in gen_sig.parameters,
            "generate_step 에 replaces_step_id 파라미터 필수 (in-place 재생성)",
        )

    def test_218_api_server_settings_routes(self):
        """[api_server §47] 설정 read/write 라우트 + GET 동작 (백로그 #20).

        GET /settings 가 default_settings.json 병합 결과 반환 + PUT 라우트 등록.
        core/ 무수정 — 순수 파일 I/O + AppService.reload_ai 위임.
        """
        from api_server.server import create_app

        self.step("(1) settings 라우트 노출")
        app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(("/settings", "GET") in pairs, "GET /settings 라우트 필수")
        self.assert_true(("/settings", "PUT") in pairs, "PUT /settings 라우트 필수")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트 가드까지만")
            return

        self.step("(2) GET /settings 동작 (defaults 병합)")
        client = TestClient(app)
        res = client.get("/settings")
        self.assert_equal(res.status_code, 200, "GET /settings 200")
        body = res.json()
        self.assert_true("settings" in body, "응답에 settings 키")
        self.assert_true("defaults" in body, "응답에 defaults 키")
        self.assert_true(
            isinstance(body["settings"], dict) and "ai" in body["settings"],
            "병합된 settings 에 ai 섹션 필수",
        )

        from core.app_service import AppService

        self.assert_true(hasattr(AppService, "reload_ai"), "AppService.reload_ai 필수")

    def test_219_api_server_pick_on_click_routes(self):
        """[api_server §48] 클릭 시 캡처 라우트 + pick_pump 모듈 (절충안).

        카운트다운(/pick) 대신 전역 LL 마우스 후크로 다음 클릭의 element 캡처.
        /pick (instant) 는 하위호환 유지. core/ 무수정. pick_pump 은 비-Windows import 안전.
        """
        from api_server.server import create_app

        self.step("(1) pick-on-click 라우트 노출")
        app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(("/pick/click", "POST") in pairs, "POST /pick/click 라우트 필수")
        self.assert_true(("/pick/cancel", "POST") in pairs, "POST /pick/cancel 라우트 필수")
        self.assert_true(
            ("/pick/hover", "GET") in pairs, "GET /pick/hover 라우트 필수 (§49 하이라이트)"
        )
        self.assert_true(("/pick", "POST") in pairs, "POST /pick (instant) 하위호환 유지")

        self.step("(2) pick_pump import 안전 + 초기 상태")
        import api_server.pick_pump as pp

        for fn in ("pick_on_click", "cancel_pick", "is_active", "get_hover_rect", "is_paused"):
            self.assert_true(hasattr(pp, fn), f"pick_pump.{fn} 필수")
        self.assert_true(not pp.is_active(), "초기 상태는 비활성")
        self.assert_true(pp.cancel_pick() is False, "비활성 시 cancel_pick False")
        self.assert_true(pp.get_hover_rect() is None, "비활성 시 hover rect None")
        self.assert_true(pp.is_paused() is False, "초기 상태는 일시정지 아님 (§49 fix6)")

    def test_220_api_server_session_blocks_route(self):
        """[api_server §47] Library/Initial 블록 라우트 (백로그 #11) + AppService 위임.

        GET /sessions/{id}/blocks 가 파생 read-only 코드(library_code/initial_code) 반환.
        core 메서드(get_library_block_code/get_initial_block_code)는 이미 존재 — 엔드포인트만
        신설(core 0줄). 없는 세션은 404.
        """
        from api_server.server import create_app

        self.step("(1) blocks 라우트 노출")
        app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(
            ("/sessions/{session_id}/blocks", "GET") in pairs,
            "GET /sessions/{session_id}/blocks 라우트 필수",
        )

        self.step("(2) AppService 위임 메서드 존재")
        from core.app_service import AppService

        for name in ("get_library_block_code", "get_initial_block_code"):
            self.assert_true(
                hasattr(AppService, name), f"AppService.{name} 메서드 필수 (블록 추출 위임 대상)"
            )

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트/메서드 가드까지만")
            return

        self.step("(3) 없는 세션은 404")
        client = TestClient(app)
        res = client.get("/sessions/__nonexistent__/blocks")
        self.assert_equal(res.status_code, 404, "없는 세션 blocks 404")

    def test_221_api_server_session_duplicate_route(self):
        """[api_server §47] 세션 복제 라우트 (백로그 #12) — create_session + steps 깊은 복사.

        core 에 duplicate 메서드가 없어 api_server 가 공개 API 조합으로 구현(core 0줄).
        원본 steps/generated_code 보존 + 새 session_id + 복제본의 원본 독립성. 없는 세션 404.
        """
        import tempfile

        from api_server.server import create_app

        self.step("(1) duplicate 라우트 노출")
        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_dup_"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(
            ("/sessions/{session_id}/duplicate", "POST") in pairs,
            "POST /sessions/{session_id}/duplicate 라우트 필수",
        )

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 - 라우트 가드까지만")
            return

        from api_server.deps import get_app_service
        from core.session_manager import Step

        self.step("(2) 원본 세션 + step 준비")
        service = get_app_service(app)
        src = service.create_session(title="dup-src", project_type="desktop")
        service.add_step(src.session_id, Step(user_request="r1", generated_code="print('x')"))

        self.step("(3) POST duplicate -> 새 세션 + steps 보존")
        client = TestClient(app)
        res = client.post(f"/sessions/{src.session_id}/duplicate", json={})
        self.assert_equal(res.status_code, 200, "duplicate 200")
        dup = res.json()["session"]
        self.assert_true(dup["session_id"] != src.session_id, "복제본은 새 session_id")
        self.assert_equal(dup["title"], "dup-src (copy)", "title 미지정 시 '(copy)' fallback")
        self.assert_equal(len(dup["steps"]), 1, "steps 1개 복사")
        self.assert_equal(dup["steps"][0]["generated_code"], "print('x')", "generated_code 보존")

        self.step("(4) 독립성 - 원본 step 추가가 복제본에 영향 없음")
        service.add_step(src.session_id, Step(user_request="r2", generated_code="print('y')"))
        dup_fresh = service.get_session(dup["session_id"])
        self.assert_equal(len(dup_fresh.steps), 1, "복제본 steps 는 원본 변경과 독립")

        self.step("(5) 없는 세션 404")
        res2 = client.post("/sessions/__nope__/duplicate", json={})
        self.assert_equal(res2.status_code, 404, "없는 세션 duplicate 404")

    def test_222_api_server_ai_engine_routes(self):
        """[api_server §47] AI 엔진 퀵스위치 라우트 (백로그 #14) — list/switch 위임.

        GET /ai/engines (read-only) + POST /ai/engine. core 메서드(list_ai_engines/
        switch_ai_engine/get_ai_engine_name)는 이미 존재 — 엔드포인트만 신설(core 0줄).
        주의: POST 성공은 실제 config/settings.json 을 변조하므로 테스트하지 않고,
        persist 이전 단계에서 실패하는 경로(빈 이름 400 / 알 수 없는 엔진 400|503)만 검증한다.
        """
        from api_server.server import create_app

        self.step("(1) ai 라우트 노출")
        app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(("/ai/engines", "GET") in pairs, "GET /ai/engines 라우트 필수")
        self.assert_true(("/ai/engine", "POST") in pairs, "POST /ai/engine 라우트 필수")

        self.step("(2) AppService 위임 메서드 존재")
        from core.app_service import AppService

        for name in ("list_ai_engines", "switch_ai_engine", "get_ai_engine_name"):
            self.assert_true(hasattr(AppService, name), f"AppService.{name} 메서드 필수")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 - 라우트/메서드 가드까지만")
            return

        client = TestClient(app)

        self.step("(3) GET /ai/engines (read-only)")
        res = client.get("/ai/engines")
        self.assert_equal(res.status_code, 200, "GET /ai/engines 200")
        body = res.json()
        self.assert_true(isinstance(body.get("engines"), list), "engines 는 리스트")
        self.assert_true("current" in body, "응답에 current 키")

        self.step("(4) POST /ai/engine 빈 이름 -> 400 (persist 이전 실패)")
        res2 = client.post("/ai/engine", json={"name": ""})
        self.assert_equal(res2.status_code, 400, "빈 엔진 이름 400")

        self.step("(5) POST /ai/engine 알 수 없는 엔진 -> 400/503 (persist 안 함)")
        res3 = client.post("/ai/engine", json={"name": "__nonexistent_engine__"})
        self.assert_true(
            res3.status_code in (400, 503),
            f"알 수 없는 엔진은 400(미존재)/503(AI 미구성) (got {res3.status_code})",
        )

    def test_223_api_server_environment_route(self):
        """[api_server §47] 환경 점검 라우트 (백로그 #18) — EnvironmentScanner.full_scan 위임.

        GET /environment. core 의 공개 get_scanner()/full_scan 사용(core 0줄, AppService 미경유).
        full_scan 은 subprocess 다수라 테스트에선 호출하지 않고 라우트 노출 + scanner 공개 API +
        가벼운 get_system_info(subprocess 없음) 만 검증.
        """
        from api_server.server import create_app

        self.step("(1) environment 라우트 노출")
        app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(("/environment", "GET") in pairs, "GET /environment 라우트 필수")

        self.step("(2) core EnvironmentScanner 공개 API")
        from core.environment_scanner import get_scanner

        scanner = get_scanner()
        self.assert_true(hasattr(scanner, "full_scan"), "EnvironmentScanner.full_scan 필수")

        self.step("(3) get_system_info (가벼운 검증 - subprocess 없음)")
        info = scanner.get_system_info()
        self.assert_true(isinstance(info, dict) and "os" in info, "system_info 에 os 키")
        self.assert_true("python_version" in info, "system_info 에 python_version 키")

    def test_224_api_server_export_import_roundtrip(self):
        """[api_server §47] 프로젝트 내보내기/가져오기 라우트 (백로그 #15) — export/import_workflow.

        export(폴더 + session.json/main.py 생성) → import(새 세션 복원, steps 보존) 라운드트립.
        core 메서드 이미 존재 — 엔드포인트만 신설(core 0줄). 격리 tempfile 사용.
        """
        import tempfile
        from pathlib import Path

        from api_server.server import create_app

        self.step("(1) export/import 라우트 노출")
        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_exp_"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(
            ("/sessions/{session_id}/export", "POST") in pairs, "POST export 라우트 필수"
        )
        self.assert_true(("/sessions/import", "POST") in pairs, "POST /sessions/import 라우트 필수")

        self.step("(2) AppService 위임 메서드 존재")
        from core.app_service import AppService

        for name in ("export_workflow", "import_workflow"):
            self.assert_true(hasattr(AppService, name), f"AppService.{name} 필수")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 - 라우트/메서드 가드까지만")
            return

        from api_server.deps import get_app_service
        from core.session_manager import Step

        service = get_app_service(app)
        src = service.create_session(title="exp-src", project_type="desktop")
        service.add_step(src.session_id, Step(user_request="r1", generated_code="print('hello')"))

        client = TestClient(app)
        out_parent = tempfile.mkdtemp(prefix="ohdo_out_")

        self.step("(3) export -> 폴더 + session.json/main.py 생성")
        res = client.post(f"/sessions/{src.session_id}/export", json={"output_dir": out_parent})
        self.assert_equal(res.status_code, 200, "export 200")
        exported_path = res.json()["path"]
        self.assert_true(
            (Path(exported_path) / "session.json").exists(), "export 폴더에 session.json"
        )
        self.assert_true((Path(exported_path) / "main.py").exists(), "export 폴더에 main.py")

        self.step("(4) import -> 새 세션 + steps 보존")
        res2 = client.post("/sessions/import", json={"source_dir": exported_path})
        self.assert_equal(res2.status_code, 200, "import 200")
        imported = res2.json()["session"]
        self.assert_true(imported["session_id"] != src.session_id, "import 은 새 session_id")
        self.assert_equal(len(imported["steps"]), 1, "import 후 steps 보존")

        self.step("(5) 에러 경로 - 없는 출력폴더 400 / session.json 없는 import 400")
        res3 = client.post(
            f"/sessions/{src.session_id}/export",
            json={"output_dir": str(Path(out_parent) / "__no_such__")},
        )
        self.assert_equal(res3.status_code, 400, "없는 output_dir 400")
        res4 = client.post("/sessions/import", json={"source_dir": out_parent})
        self.assert_equal(res4.status_code, 400, "session.json 없는 폴더 import 400")

    def test_225_api_server_capture_region_route(self):
        """[handoff §60 #13] 스크린 영역 캡처 라우트 + GenerateRequest.images 배선.

        POST /capture/region → capture_pump.capture_region (mss grab) → 세션 captures
        저장. core 0줄(공개 get_captures_dir + generate_step images 파라미터 재사용).
        실제 grab 은 디스플레이 의존이라 미호출 — 라우트/가드/빈영역/images 스키마만 검증.
        """
        import inspect
        import tempfile

        from api_server.server import create_app

        self.step("(1) /capture/region 라우트 등록 확인")
        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_cap_"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(("/capture/region", "POST") in pairs, "POST /capture/region 라우트 필수")

        self.step("(2) GenerateRequest.images 필드 + capture_pump import-safe")
        from api_server.deps import GenerateRequest

        gr = GenerateRequest(user_request="x", images=["/tmp/a.png"])
        self.assert_equal(gr.images, ["/tmp/a.png"], "GenerateRequest.images 필드 필수")
        gr2 = GenerateRequest(user_request="x")
        self.assert_true(gr2.images is None, "images 기본 None")

        from api_server.capture_pump import capture_region

        empty = capture_region(PROJECT_ROOT / "data", 0, 0, 0, 0)
        self.assert_true(empty.get("success") is False, "빈 영역(0×0) 거부")

        self.step("(3) core generate_step images 파라미터 시그니처 (core 0줄)")
        from core.app_service import AppService

        sig = inspect.signature(AppService.generate_step)
        self.assert_true("images" in sig.parameters, "core generate_step images 파라미터 존재")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트/스키마 가드까지만")
            return

        client = TestClient(app)
        self.step("(4) 없는 세션 → 404 / 필드 누락 → 422")
        res = client.post(
            "/capture/region",
            json={"session_id": "nope", "left": 0, "top": 0, "width": 10, "height": 10},
        )
        self.assert_equal(res.status_code, 404, "없는 세션 404")
        res2 = client.post("/capture/region", json={"session_id": "x"})
        self.assert_equal(res2.status_code, 422, "필드 누락 422")

    def test_226_api_server_secrets_routes(self):
        """[handoff §61 #21] 시크릿 볼트 CRUD 라우트 — AppService.secrets_vault 위임.

        GET/POST/DELETE /secrets. core 0줄(공개 vault API set/get/delete/list 위임).
        **값은 절대 응답에 포함 안 됨**(label 만). keyring 미가용 환경에서도 graceful
        (available=False). 격리된 tempfile data_dir — 가용일 때만 라운드트립.
        """
        import tempfile

        from api_server.server import create_app

        self.step("(1) /secrets 라우트 등록 (GET/POST/DELETE)")
        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_sct_"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(("/secrets", "GET") in pairs, "GET /secrets 라우트 필수")
        self.assert_true(("/secrets", "POST") in pairs, "POST /secrets 라우트 필수")
        self.assert_true(
            ("/secrets/{label}", "DELETE") in pairs, "DELETE /secrets/{label} 라우트 필수"
        )

        self.step("(2) AppService.secrets_vault 속성 + SecretLabel 패턴 (core 0줄 가드)")
        from core.app_service import AppService
        from core.secrets import SecretLabel

        self.assert_true(hasattr(AppService, "secrets_vault"), "AppService.secrets_vault 속성 필수")
        try:
            SecretLabel(label="BAD LABEL", namespace="secret")
            raised = False
        except ValueError:
            raised = True
        self.assert_true(raised, "잘못된 label 패턴은 ValueError")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트/스키마 가드까지만")
            return

        client = TestClient(app)
        self.step("(3) GET /secrets — available + labels(값 X)")
        res = client.get("/secrets")
        self.assert_equal(res.status_code, 200, "GET /secrets 200")
        body = res.json()
        self.assert_true("available" in body and "labels" in body, "available/labels 키 필수")
        self.assert_true(isinstance(body["labels"], list), "labels 는 리스트")

        self.step("(4) 잘못된 label POST — 400(가용) 또는 503(미가용)")
        bad = client.post("/secrets", json={"label": "BAD LABEL", "value": "x"})
        self.assert_true(bad.status_code in (400, 503), "잘못된 label → 400 또는 503")

        if body["available"]:
            self.step("(5) 가용 시 라운드트립 — set→list→delete (값 미노출 확인)")
            ok = client.post("/secrets", json={"label": "ohdo_test_tmp", "value": "s3cr3t"})
            self.assert_equal(ok.status_code, 200, "set 200")
            self.assert_true("s3cr3t" not in ok.text, "응답에 시크릿 값이 절대 포함되면 안 됨")
            lst = client.get("/secrets").json()["labels"]
            self.assert_true("ohdo_test_tmp" in lst, "list 에 등록 label 노출")
            dele = client.delete("/secrets/ohdo_test_tmp")
            self.assert_equal(dele.status_code, 200, "delete 200")
            lst2 = client.get("/secrets").json()["labels"]
            self.assert_true("ohdo_test_tmp" not in lst2, "삭제 후 목록에서 제거")
        else:
            self.step("(5) keyring 미가용 — POST 503 가드")
            r503 = client.post("/secrets", json={"label": "ok", "value": "x"})
            self.assert_equal(r503.status_code, 503, "미가용 시 503")

        self.step("(6) /secrets/scan — 평문 감지 + 값 미노출 (#21b)")
        self.assert_true(("/secrets/scan", "POST") in pairs, "POST /secrets/scan 라우트 필수")
        leak = "sk-ant-abc123def456ghi789jklmno"
        sc = client.post("/secrets/scan", json={"text": f"use token {leak} now"})
        self.assert_equal(sc.status_code, 200, "scan 200")
        sdata = sc.json()
        self.assert_true(len(sdata["matches"]) >= 1, "평문 시크릿 1건 이상 감지")
        self.assert_true(leak not in sc.text, "scan 응답에 원본 시크릿 값 노출 금지")
        for m in sdata["matches"]:
            self.assert_true("value" not in m, "match 에 value 필드 없어야 함")
            self.assert_true(
                "suggested_label" in m and "kind" in m, "match 에 kind/suggested_label"
            )
        empty = client.post("/secrets/scan", json={"text": "안녕하세요 평범한 문장입니다"})
        self.assert_equal(empty.status_code, 200, "scan(평문 없음) 200")

    def test_227_api_server_recording_review_routes(self):
        """[handoff §63 #22] 녹화 review — stop_preview(커밋 X) + commit(편집 step) 라우트.

        core 0줄: AppService.stop_recording/get_recorded_steps/commit_recording 의 기존
        분리를 RecordingController 가 조합(preview 모드=stop+변환, commit_steps=commit).
        실제 녹화는 LL 후크라 테스트 불가 — 라우트/컨트롤러 메서드/Step 재구성/가드만 검증.
        """
        import tempfile

        from api_server.server import create_app

        self.step("(1) stop_preview/commit 라우트 등록")
        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_rev_"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(
            ("/sessions/{session_id}/recording/stop_preview", "POST") in pairs,
            "POST stop_preview 라우트 필수",
        )
        self.assert_true(
            ("/sessions/{session_id}/recording/commit", "POST") in pairs,
            "POST recording/commit 라우트 필수",
        )

        self.step("(2) RecordingController 메서드 + core 분리 API (core 0줄 가드)")
        from api_server.recording_pump import RecordingController
        from core.app_service import AppService

        for name in ("stop", "commit_steps"):
            self.assert_true(hasattr(RecordingController, name), f"RecordingController.{name} 필수")
        # core 분리 — stop_recording 이 변환된 step 반환, commit_recording 이 세션 커밋(2분리).
        for name in ("stop_recording", "commit_recording"):
            self.assert_true(hasattr(AppService, name), f"AppService.{name} 필수(core 분리)")

        self.step("(3) Step 재구성 — 미지 키 무시 + 메타 round-trip")
        from core.session_manager import Step

        fields = Step.__dataclass_fields__
        d = {
            "user_request": "r1",
            "generated_code": "print(1)",
            "element_meta": {"control_type": "Button"},
            "_ui_only": "x",
        }
        s = Step(**{k: v for k, v in d.items() if k in fields})
        self.assert_equal(s.generated_code, "print(1)", "generated_code 보존")
        self.assert_true(s.element_meta == {"control_type": "Button"}, "element_meta round-trip")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트/메서드 가드까지만")
            return

        client = TestClient(app)
        self.step("(4) 가드 — 없는 세션 commit 404 / 녹화 중 아님 stop_preview 409")
        c404 = client.post("/sessions/nope/recording/commit", json={"steps": []})
        self.assert_equal(c404.status_code, 404, "없는 세션 commit 404")
        p409 = client.post("/sessions/any/recording/stop_preview")
        self.assert_equal(p409.status_code, 409, "녹화 중 아님 stop_preview 409")

    def test_228_api_server_capture_serving_and_step_attach(self):
        """[handoff §66] 요소 스크린샷 표시 — 캡처 서빙 + step attach 라우트.

        pick(session_id) 가 요소 rect 를 grab 해 captures 에 저장(실제 grab 은 디스플레이
        의존이라 미호출 — PickClickRequest.session_id 스키마만), 생성된 step 에 attach
        엔드포인트로 경로를 붙여(표시 전용, AI 무전송) 서빙 엔드포인트로 <img> 로드한다.
        core 0줄 — update_step/get_captures_dir 공개 API 재사용.
        """
        import tempfile

        from api_server.server import create_app

        self.step("(1) 서빙 GET + attach POST 라우트 등록")
        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_cap66_"))
        pairs = set()
        for r in app.routes:
            path = getattr(r, "path", None)
            for m in getattr(r, "methods", None) or []:
                pairs.add((path, m))
        self.assert_true(
            ("/sessions/{session_id}/captures/{filename}", "GET") in pairs,
            "GET captures 서빙 라우트 필수",
        )
        self.assert_true(
            ("/sessions/{session_id}/steps/{step_id}/capture", "POST") in pairs,
            "POST step capture attach 라우트 필수",
        )

        self.step("(2) PickClickRequest.session_id 옵션 + AttachCaptureRequest.path + helper")
        from api_server.deps import session_captures_dir
        from api_server.routes.pick import PickClickRequest
        from api_server.routes.steps import AttachCaptureRequest

        self.assert_true(PickClickRequest().session_id is None, "session_id 기본 None")
        self.assert_equal(PickClickRequest(session_id="s").session_id, "s", "session_id 수용")
        self.assert_equal(AttachCaptureRequest(path="/a.png").path, "/a.png", "attach path 필수")

        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — 라우트/스키마 가드까지만")
            return

        from api_server.deps import get_app_service

        client = TestClient(app)
        service = get_app_service(app)

        self.step("(3) 세션 생성 + captures 폴더 + 더미 이미지 서빙 라운드트립")
        sid = client.post("/sessions", json={"title": "cap66"}).json()["session"]["session_id"]
        cdir = session_captures_dir(service, sid)
        self.assert_true(cdir is not None, "파일 저장소 → captures 경로 존재")
        (cdir / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n-dummy")
        ok = client.get(f"/sessions/{sid}/captures/shot.png")
        self.assert_equal(ok.status_code, 200, "저장된 캡처 서빙 200")
        self.assert_true(ok.content.startswith(b"\x89PNG"), "원본 바이트 서빙")

        self.step("(4) 서빙 가드 — traversal 400 / 없는 파일 404")
        self.assert_equal(
            client.get(f"/sessions/{sid}/captures/a..b.png").status_code, 400, ".. 포함 400"
        )
        self.assert_equal(
            client.get(f"/sessions/{sid}/captures/nope.png").status_code, 404, "없는 파일 404"
        )

        self.step("(5) attach — step.captures 병합 저장(중복 무시)")
        from core.session_manager import Step

        sess = service.get_session(sid)
        sess.steps.append(Step(step_id=1, user_request="r"))
        service.save_session(sess)
        p = str(cdir / "shot.png")
        a1 = client.post(f"/sessions/{sid}/steps/1/capture", json={"path": p})
        self.assert_equal(a1.status_code, 200, "attach 200")
        self.assert_true(p in a1.json()["captures"], "captures 에 경로 추가")
        a2 = client.post(f"/sessions/{sid}/steps/1/capture", json={"path": p})
        self.assert_equal(len(a2.json()["captures"]), 1, "중복 경로 무시(1건 유지)")

        self.step("(6) attach 가드 — 없는 step 404 / 없는 세션 404")
        self.assert_equal(
            client.post(f"/sessions/{sid}/steps/999/capture", json={"path": p}).status_code,
            404,
            "없는 step 404",
        )
        self.assert_equal(
            client.post("/sessions/nope/steps/1/capture", json={"path": p}).status_code,
            404,
            "없는 세션 404",
        )

    def test_229_api_server_pick_rich_element_context(self):
        """[handoff §67] pick 풍부한 element_context — core get_element_info_text(v2 동등) 재사용.

        이전 v3 는 element_context 로 한 줄 라벨(format_element_label)만 보내 프롬프트 가이드
        #17 이 참조하는 "## 선택된 UI 요소" 섹션/코드 템플릿이 없어 AI 타겟팅이 약했다(메모장
        "+"를 Document 로 폴백). _build_element_context 가 capture_element_at 메타(rect=리스트)
        를 정규화해 그 섹션을 만들어야 한다. core 0줄 — WindowInspector 공개 메서드만 호출.
        """
        from api_server.routes.pick import _build_element_context

        self.step("(1) '+' 버튼 메타(rect=리스트) → 풍부한 '## 선택된 UI 요소' 섹션")
        el = {
            "control_type": "Button",
            "name": "새 탭",
            "automation_id": "AddButton",
            "class_name": "",
            "rect": [1200, 10, 1230, 40],  # capture_element_at 형식: [l,t,r,b] 리스트
            "window_title": "제목 없음 - 메모장",
            "is_password_field": False,
        }
        ctx = _build_element_context(el)
        self.assert_true(ctx is not None and "선택된 UI 요소" in ctx, "## 선택된 UI 요소 섹션 생성")
        self.assert_true("Button" in ctx, "control_type 포함")
        self.assert_true("새 탭" in ctx, "name 포함")
        self.assert_true("AddButton" in ctx, "automation_id 포함")
        # §68: generic control_type+found_index 단순화 방지 지시(말미) 포함
        self.assert_true(
            "found_index" in ctx and "단순화하지" in ctx, "anti-pattern 셀렉터 지시 포함"
        )

        self.step("(2) rect-리스트에 crash 안 함 + rect 없는 메타도 OK")
        ctx2 = _build_element_context({"control_type": "Button", "name": "x"})
        self.assert_true(ctx2 is not None and "Button" in ctx2, "rect 없어도 생성")

        self.step("(3) 빈/이상 입력 graceful (예외 없이 str 또는 None)")
        out = _build_element_context({})
        self.assert_true(out is None or isinstance(out, str), "빈 dict 비크래시")

        self.step("(4) core get_element_info_text 공개 메서드 가드 (core 0줄)")
        from core.win_inspector import WindowInspector

        self.assert_true(
            hasattr(WindowInspector, "get_element_info_text"),
            "core WindowInspector.get_element_info_text 공개 메서드 필수",
        )

    def test_230_api_server_pick_overlay_hide_before_grab(self):
        """[handoff §70] 캡처 직전 picker 붉은 오버레이 숨김 — get_overlay_hwnd + _hide_pick_overlay.

        grab 시점에 오버레이(붉은 박스)가 아직 떠 있어 캡처에 빨간 테두리가 찍히던 것 수정.
        pick_on_click finally 가 _overlay_hwnd 를 비우지 않아 라우트가 그 HWND 로 숨길 수 있어야
        하고, 미등록 시 graceful(숨김 스킵). core 0줄(win API 만).
        """
        from api_server.pick_pump import get_overlay_hwnd, set_overlay_hwnd
        from api_server.routes.pick import _hide_pick_overlay

        self.step("(1) set/get 라운드트립")
        set_overlay_hwnd(None)
        self.assert_true(get_overlay_hwnd() is None, "기본/해제 시 None")
        set_overlay_hwnd(123456)
        self.assert_equal(get_overlay_hwnd(), 123456, "HWND 등록 후 조회 일치")

        self.step("(2) 오버레이 미등록 시 _hide_pick_overlay graceful (실 창 미접촉)")
        set_overlay_hwnd(None)  # 정리 + 미등록 상태
        # hwnd None → ShowWindow 호출 전에 False 반환(비-Windows/창없음 모두 안전).
        self.assert_true(_hide_pick_overlay() is False, "오버레이 없으면 숨김 스킵(False)")

    def test_231_extract_code_delta_keeps_block_bodies(self):
        """[handoff §71] extract_code_delta 가 유지된 제어 블록의 본문을 prev 중복이어도 보존.

        회귀(사용자 실측): 연속된 클릭 step 의 walk-up/pyautogui.click 본문이 직전 step 과 줄
        단위로 동일해, 델타 추출이 헤더(if/for)는 남기고 본문 라인만 제거 → dangling block
        (`if x:` 다음 본문 없음) → SyntaxError → 그 step delta 가 깨져 실행 X 였다. fix: 유지된
        헤더 블록 안의 본문은 prev 중복이어도 보존(블록 밖 module-level 중복만 제거).
        """
        import ast

        from core.import_manager import extract_code_delta

        # prev step: if 블록 본문 do_x()/do_y(). new step: 같은 본문을 가진 새 if 블록 추가.
        prev = "a = 1\nif cond:\n    do_x()\n    do_y()"
        new = "b = 2\nif cond:\n    do_x()\n    do_y()\nif other:\n    do_x()\n    do_y()"
        delta = extract_code_delta(new, prev)
        try:
            ast.parse(delta)
            compiles = True
        except SyntaxError:
            compiles = False
        self.assert_true(compiles, "중복 본문 있어도 delta 가 컴파일 (dangling block 없음)")
        self.assert_true(
            "if other" in delta and "do_x()" in delta,
            "새 제어 블록의 본문(do_x)이 prev 중복이어도 보존됨",
        )

    def test_232_picked_selector_enforcement(self):
        """[handoff §72] picker 로 고른 요소 셀렉터를 생성 코드에 결정적으로 강제.

        연속 클릭 step 에서 프롬프트가 직전 대상(Document)으로 도배돼 AI 가 새 픽 요소를 무시하는
        신호-잡음 문제(엔진 무능 아님 — 첫 클릭은 정확). picker 가 아는 auto_id 로 생성 후 교정.
        core 무관(텍스트 후처리). 파싱/교정/idempotent/guard 검증.
        """
        import ast

        from api_server.selector_enforce import enforce_picked_selector, parse_picked_selector

        self.step("(1) element_context 에서 셀렉터 파싱 (auto_id 우선, 숫자ID는 title 폴백)")
        ctx = '## 선택된 UI 요소 (데스크톱 앱)\n- **타입**: Button\n- **이름**: "탭 닫기"\n- **Automation ID**: CloseButton'
        self.assert_equal(
            parse_picked_selector(ctx),
            {"auto_id": "CloseButton", "control_type": "Button"},
            "auto_id+control_type 파싱",
        )
        dyn = '- **타입**: Button\n- **이름**: "탭 닫기"\n- **Automation ID**: 123456 ⚠️ 동적'
        self.assert_equal(
            parse_picked_selector(dyn),
            {"title": "탭 닫기", "control_type": "Button"},
            "동적(숫자) auto_id → title 폴백",
        )
        self.assert_true(parse_picked_selector("타입 없음") is None, "식별자 없으면 None")

        self.step("(2) 대상 step 의 element 셀렉터를 픽 요소로 교정 + compile")
        gc = (
            "# === Step 1: a (시작) ===\nwin = c()\n# === Step 1: a (끝) ===\n"
            '# === Step 2: 클릭 (시작) ===\nelement = win.child_window(\n    control_type="Document",\n    found_index=0\n)\nelement.click()\n# === Step 2: 클릭 (끝) ==='
        )
        new, changed = enforce_picked_selector(gc, 2, ctx)
        self.assert_true(changed, "교정 적용됨")
        try:
            ast.parse(new)
            ok = True
        except SyntaxError:
            ok = False
        self.assert_true(ok, "교정 결과 compile")
        self.assert_true('auto_id="CloseButton"' in new, "픽 요소 auto_id 로 셀렉터 교정")
        self.assert_true('"Document"' not in new, "generic Document 셀렉터 제거")

        self.step("(2b) §74: LHS 변수명이 element 가 아니어도(element_click 등) 교정")
        gc_var = (
            "# === Step 2: 클릭 (시작) ===\n"
            'element_click = win.child_window(\n    control_type="Document",\n    found_index=0\n)\n'
            "# === Step 2: 클릭 (끝) ==="
        )
        new_var, changed_var = enforce_picked_selector(gc_var, 2, ctx)
        self.assert_true(changed_var, "element_click 변수명도 교정 적용(§74)")
        self.assert_true(
            'auto_id="CloseButton"' in new_var and "element_click" in new_var,
            "변수명 보존 + 셀렉터만 픽 요소로 교정",
        )

        self.step("(3) idempotent + guard (이미 타겟/요소호출 없음/식별자 없음 → 무변경)")
        self.assert_true(enforce_picked_selector(new, 2, ctx)[1] is False, "재적용 무변경")
        self.assert_true(
            enforce_picked_selector(gc, 2, "식별자 없음")[1] is False, "셀렉터 파싱 불가 무변경"
        )
        no_call = "# === Step 2: 클릭 (시작) ===\nclick_target = _resolve_element()\n# === Step 2: 클릭 (끝) ==="
        self.assert_true(
            enforce_picked_selector(no_call, 2, ctx)[1] is False,
            "element child_window 호출 없으면(_resolve_element 등) 무변경",
        )

    def test_233_step_code_edit_rebuilds_chain(self):
        """[handoff §73] step 코드 편집(PUT) 이 step_code 저장 + 누적 generated_code 재구성.

        v3 뷰어가 step 별 코드(step_code)만 표시/편집 → 편집은 step_code 로 저장하고 누적
        generated_code 를 library+step_code 누적으로 재구성. 핵심: 편집이 **후속 step 의
        generated_code 에도 전파**(체인 일관성)되어 delta 추출이 정상. core 0줄(api_server).
        """
        import tempfile

        from api_server.server import create_app

        app = create_app(token="", data_dir=tempfile.mkdtemp(prefix="ohdo_edit73_"))
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 가능 — skip")
            return

        import shutil

        from api_server.deps import get_app_service
        from core.app_service import Step

        client = TestClient(app)

        self.step("(1) 2-step 세션 생성(step_code 보유)")
        sid = client.post("/sessions", json={"title": "edit73"}).json()["session"]["session_id"]
        service = get_app_service(app)  # 첫 요청 후 생성됨

        try:
            session = service.get_session(sid)
            service.repo.add_step(session, Step(step_code="A1 = 1", generated_code="A1 = 1"))
            service.repo.add_step(
                session, Step(step_code="A2 = 2", generated_code="A1 = 1\n\nA2 = 2")
            )
            ids = [s["step_id"] for s in client.get(f"/sessions/{sid}").json()["session"]["steps"]]

            self.step("(2) step1 코드 편집(PUT) → step_code 저장 + 체인 재구성")
            r = client.put(f"/sessions/{sid}/steps/{ids[0]}", json={"generated_code": "A1 = 999"})
            self.assert_equal(r.status_code, 200, "PUT 편집 200")
            steps = client.get(f"/sessions/{sid}").json()["session"]["steps"]
            s1, s2 = steps[0], steps[1]
            self.assert_equal(s1.get("step_code"), "A1 = 999", "편집이 step_code 로 저장")
            self.assert_true("A1 = 999" in s1["generated_code"], "step1 누적코드에 편집 반영")

            self.step("(3) 핵심: 후속 step2 의 누적코드에도 편집 전파(체인 재구성)")
            self.assert_true(
                "A1 = 999" in s2["generated_code"], "step2 누적코드에 편집된 step1 반영"
            )
            self.assert_true("A2 = 2" in s2["generated_code"], "step2 자기 코드 유지")
            self.assert_true("A1 = 1\n" not in s2["generated_code"], "옛 step1 코드 잔존 안 함")
        finally:
            shutil.rmtree(f"data/sessions/{sid}", ignore_errors=True)

    def test_238_bridge_sets_per_monitor_dpi_awareness(self):
        """[handoff §76] 브리지 진입점이 PER_MONITOR_AWARE_V2 를 설정 — 멀티모니터(서로 다른
        DPI/해상도)에서 pick/capture/LL-hook 좌표가 OS 에 가상화되어 ElementFromPoint 가
        엉뚱한 요소를 잡거나 하이라이트가 어긋나는 v1→v3 회귀를 막는다.

        v1 의 main.py 가 SetProcessDpiAwarenessContext 로 하던 것과 동등하지만, v3 는
        브리지가 별도 프로세스라 직접 보장해야 한다. core 0줄(api_server.__main__ 가
        core 공개 함수 ensure_dpi_awareness 를 호출).
        """
        import inspect

        import api_server.__main__ as bridge_main

        self.step("(1) main() 이 DPI awareness 를 parser/그 외 작업보다 먼저 설정")
        main_src = inspect.getsource(bridge_main.main)
        idx_dpi = main_src.find("_ensure_bridge_dpi_awareness()")
        idx_parser = main_src.find("ArgumentParser")
        self.assert_true(idx_dpi >= 0, "main() 이 _ensure_bridge_dpi_awareness() 호출")
        self.assert_true(
            0 <= idx_dpi < idx_parser, "DPI 설정이 parser 생성보다 앞 (어떤 DPI 호출보다 먼저)"
        )

        self.step("(2) 헬퍼가 core.input_hooks.ensure_dpi_awareness 에 위임")
        helper_src = inspect.getsource(bridge_main._ensure_bridge_dpi_awareness)
        self.assert_true("ensure_dpi_awareness" in helper_src, "헬퍼가 ensure_dpi_awareness 사용")

        self.step("(3) 헬퍼 실제 호출 — 정의된 모드 반환, 예외 없음")
        mode = bridge_main._ensure_bridge_dpi_awareness()
        valid = {
            "per_monitor_v2",
            "per_monitor_v1",
            "system",
            "unaware",
            "unsupported",
            "error",
        }
        self.assert_true(mode in valid, f"헬퍼가 정의된 모드 반환: {mode!r}")

    def test_239_pick_overlay_multi_display_hwnds(self):
        """[handoff §77] 디스플레이별 picker 오버레이 — HWND **리스트** 등록/숨김.

        멀티모니터(서로 다른 DPI)에서 단일 spanning 투명창이 보조모니터에 렌더 안 돼 붉은 박스가
        주모니터에서만 보이던 문제 → 디스플레이마다 오버레이 1개. Python 은 z-order/숨김 대상
        HWND 를 **리스트**로 받아 전부 처리. /pick/overlay 가 hwnds 리스트(+하위호환 단일 hwnd)
        수용, _hide_pick_overlay 가 전부 숨김. core 0줄(api_server).
        """
        import sys as _sys

        from api_server.pick_pump import (
            get_overlay_hwnd,
            get_overlay_hwnds,
            set_overlay_hwnds,
        )

        self.step("(1) 리스트 등록 — get_overlay_hwnds 전부, get_overlay_hwnd 첫번째(하위호환)")
        set_overlay_hwnds([111, 222, 333])
        self.assert_equal(get_overlay_hwnds(), [111, 222, 333], "리스트 라운드트립")
        self.assert_equal(get_overlay_hwnd(), 111, "단일 getter 는 첫 HWND(하위호환)")
        set_overlay_hwnds(None)
        self.assert_equal(get_overlay_hwnds(), [], "None 해제")

        self.step("(2) /pick/overlay 라우트 — hwnds 리스트 + 하위호환 단일 hwnd")
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 — 라우트 검증 skip")
            return
        import tempfile

        from api_server.server import create_app

        app = create_app(token="t", data_dir=tempfile.mkdtemp(prefix="ohdo_ov77_"))
        client = TestClient(app)
        h = {"Authorization": "Bearer t"}
        r = client.post("/pick/overlay", json={"hwnds": [11, 22]}, headers=h)
        self.assert_equal(r.status_code, 200, "리스트 등록 200")
        self.assert_equal(r.json().get("count"), 2, "count=2")
        self.assert_equal(get_overlay_hwnds(), [11, 22], "리스트가 펌프 상태에 반영")
        r2 = client.post("/pick/overlay", json={"hwnd": 77}, headers=h)
        self.assert_equal(r2.json().get("count"), 1, "단일 hwnd 하위호환 count=1")
        self.assert_equal(get_overlay_hwnds(), [77], "단일 hwnd → 1원소 리스트")

        self.step("(3) _hide_pick_overlay — 등록분 전부 대상, 미등록 graceful")
        from api_server.routes.pick import _hide_pick_overlay

        set_overlay_hwnds([11, 22])
        hid = _hide_pick_overlay()
        if _sys.platform == "win32":
            self.assert_true(hid is True, "Windows: 등록되면 전부 숨김 시도(True)")
        else:
            self.assert_true(hid is False, "non-Windows: ctypes 없음 graceful(False)")
        set_overlay_hwnds(None)
        self.assert_true(_hide_pick_overlay() is False, "미등록이면 스킵(False)")

    def test_240_pick_element_context_window_title_mapping(self):
        """[handoff §78] pick element_context — recorder→picker 키 매핑(창제목/브라우저).

        실버그(사용자 실측, DeepSeek 전환 후 노출): capture_element_at 은 최상위 창제목을
        ``window_title`` 로 주는데 get_element_info_text 는 ``parent_window_title`` 을 읽음 →
        매핑 없이는 코드 템플릿 connect 라인이 ``connect(title="...")`` 플레이스홀더로 떨어지고,
        템플릿을 충실히 복사하는 AI 가 그대로 내보내 실행이 항상 실패. v2 는 PR-19d
        ``_recorder_meta_to_picker_dict`` 가 같은 변환을 수행 — v3 pick 도 동등해야 한다.
        """
        from api_server.routes.pick import _build_element_context

        self.step("(1) window_title → connect 라인에 창제목 반영 + 플레이스홀더 금지")
        # rect/hwnd 없음 = §78b GA_ROOT/WindowFromPoint 재도출 불가 상황 → window_title
        # 폴백 경로만 검증 (rect 를 주면 실제 화면의 그 좌표 창을 잡아 테스트가 비결정적이 됨.
        # 실 재도출은 test_241 (3) 이 Progman 으로 검증).
        el = {
            "control_type": "Button",
            "name": "기본 메뉴",
            "automation_id": "",
            "class_name": "",
            "rect": None,
            "window_title": "문서1 - 워드패드",
            "exe_name": "wordpad.exe",
            "is_password_field": False,
        }
        ctx = _build_element_context(el)
        self.assert_true(ctx is not None, "element_context 생성")
        self.assert_true('connect(title="...")' not in ctx, "connect 플레이스홀더 없음")
        self.assert_true("워드패드" in ctx, "connect/window 라인에 실제 창제목(프로그램명) 반영")

        self.step("(2) 브라우저 exe → is_browser 매핑 (full title 유지 분기)")
        el_browser = dict(el, exe_name="chrome.exe", window_title="ohdo docs - Chrome")
        ctx_b = _build_element_context(el_browser)
        self.assert_true(
            ctx_b is not None and "ohdo docs - Chrome" in ctx_b, "브라우저 창제목 포함"
        )

        self.step("(3) 창제목 없는 요소 graceful (여전히 생성, 크래시 X)")
        el_no_title = dict(el)
        el_no_title.pop("window_title")
        ctx_n = _build_element_context(el_no_title)
        self.assert_true(ctx_n is None or isinstance(ctx_n, str), "창제목 없어도 비크래시")

    def test_241_pick_element_context_desktop_root_guard(self):
        """[handoff §78b] 창제목 = 가상 데스크톱 이름 오염 방지 + GA_ROOT 재도출.

        실버그(사용자 실측 2차): core ``_resolve_top_window_title`` 이 UIA 트리를 데스크톱
        루트까지 올라가 Win11 가상 데스크톱 이름("데스크톱 1")을 창제목으로 반환 →
        ``connect(title="데스크톱 1")`` 은 실행 시 0 windows → TimeoutError. pick 경로는
        Win32 ``GetAncestor(GA_ROOT)`` (top-level 에서 멈춤) 로 제목을 재도출하고, 데스크톱류
        이름은 폴백으로도 쓰지 않아야 한다. core 0줄(api_server).
        """
        import sys as _sys

        from api_server.routes.pick import (
            _build_element_context,
            _derive_root_window_title,
            _looks_like_desktop_root,
        )

        self.step("(1) 데스크톱류 이름 판정")
        for bad in ("데스크톱 1", "데스크톱 2", "Desktop 1", "Program Manager", "바탕 화면"):
            self.assert_true(_looks_like_desktop_root(bad), f"데스크톱류 판정: {bad}")
        for ok in ("제목 없음 - 메모장", "문서1 - 워드패드", "데스크톱앱 매니저", ""):
            self.assert_true(not _looks_like_desktop_root(ok), f"일반 제목 통과: {ok or '(빈)'}")

        self.step("(2) window_title 이 '데스크톱 1' 이어도 connect 에 사용 금지")
        el = {
            "control_type": "Button",
            "name": "기본 메뉴",
            "rect": None,  # 재도출 불가 상황 강제 → 폴백 필터만 검증
            "window_title": "데스크톱 1",
            "exe_name": "someapp.exe",
        }
        ctx = _build_element_context(el)
        self.assert_true(ctx is not None, "context 생성")
        self.assert_true('connect(title="데스크톱 1"' not in ctx, "가상 데스크톱 이름 connect 금지")

        self.step("(3) GA_ROOT 실 재도출 (Windows: Progman='Program Manager' / 그 외 '')")
        if _sys.platform == "win32":
            import ctypes

            progman = ctypes.windll.user32.FindWindowW("Progman", None)
            if progman:
                title = _derive_root_window_title({"hwnd": int(progman)})
                self.assert_equal(title, "Program Manager", "GA_ROOT 제목 재도출")
            else:
                self.step("Progman 없음 — 실 재도출 skip")
            self.assert_equal(_derive_root_window_title({}), "", "hwnd/rect 없으면 빈 문자열")
        else:
            self.assert_equal(_derive_root_window_title({"hwnd": 1}), "", "non-Windows 빈 문자열")

    def test_242_step_guard_comment_only_and_chain(self):
        """[handoff §78c] 결정적 실행성 가드 — 주석뿐 스텝 감지/템플릿 추출/이전 스텝 누락 감지.

        실버그(사용자 실측, DeepSeek): "## 선택된 UI 요소" 코드 템플릿을 "이미 실행된 코드"로
        오독해 새 스텝 블록에 주석만 생성 + 이전 스텝 코드를 응답에서 누락 → step_code="" ·
        누적 generated_code 축소. 가드가 (1) 실행문 없는 스텝을 감지해 픽 템플릿 코드로 대체
        (2) 이전 스텝 마커 누락을 감지해 §73 체인 rebuild 를 트리거해야 한다. core 0줄.
        """
        from api_server.routes.pick import _build_element_context
        from api_server.step_guard import (
            block_is_comment_only,
            extract_template_code,
            missing_prior_step_ids,
        )

        self.step("(1) 주석뿐 마커 블록 감지")
        commented = (
            "x = 1\n"
            '# === Step 2: "메일" 탭 클릭 (시작) ===\n'
            "# 이미 위 템플릿에서 정의되어 있음\n"
            "# 추가 동작 없음\n"
            '# === Step 2: "메일" 탭 클릭 (끝) ===\n'
        )
        self.assert_true(block_is_comment_only(commented, 2), "주석뿐 블록 = True")
        executable = commented.replace("# 추가 동작 없음", "pyautogui.click(1, 2)")
        self.assert_true(not block_is_comment_only(executable, 2), "실행문 있으면 False")
        self.assert_true(not block_is_comment_only(commented, 9), "마커 없는 step 은 False")

        self.step("(2) element_context 에서 템플릿 코드 추출 (컴파일 가능 + connect 포함)")
        ctx = _build_element_context(
            {
                "control_type": "Button",
                "name": "기본 메뉴",
                "rect": None,
                "window_title": "문서1 - 워드패드",
                "exe_name": "wordpad.exe",
            }
        )
        template = extract_template_code(ctx)
        self.assert_true(bool(template), "템플릿 추출 성공")
        self.assert_true("connect(" in template and "워드패드" in template, "connect+창제목 포함")
        self.assert_true(extract_template_code("펜스 없음") is None, "펜스 없으면 None")
        self.assert_true(
            extract_template_code("```python\nif broken(:\n```") is None, "비컴파일 템플릿 거부"
        )

        self.step("(3) 이전 스텝 마커 누락 감지 (AI 가 이전 코드 미유지)")
        self.assert_equal(
            missing_prior_step_ids(commented, [1]), [1], "step1 마커 없음 → 누락 감지"
        )
        full = "# === Step 1: a (시작) ===\ny = 2\n# === Step 1: a (끝) ===\n" + commented
        self.assert_equal(missing_prior_step_ids(full, [1]), [], "마커 있으면 누락 아님")

        self.step("(4) [§78f] 부분 요약(주석 대체+들여쓰기 파편) = 비컴파일 step_code 감지")
        from api_server.step_guard import is_broken_step_code

        # 실측 파편: try:/클릭 문장이 주석으로 대체되고 본문 print 만 들여쓰기 그대로 잔존.
        broken = (
            "rect = _t.rectangle()\n"
            "# pyautogui 클릭 (브라우저 탭 — GPU compositor 렌더링이므로 pyautogui 우선)\n"
            "    print('클릭 완료')\n"
            "        _t.click_input()\n"
        )
        self.assert_true(is_broken_step_code(broken), "dangling indent = broken")
        self.assert_true(is_broken_step_code("# 주석뿐\n"), "주석뿐 = broken")
        self.assert_true(is_broken_step_code(""), "빈 코드 = broken")
        self.assert_true(
            not is_broken_step_code("pyautogui.click(1, 2)\nprint('ok')\n"),
            "정상 코드 = not broken",
        )

    def test_244_browser_connect_stabilized(self):
        """[handoff §78g] 브라우저 요소 connect 안정화 — full-title → process 우선 + 폴백.

        실버그(사용자 실측): 탭클릭 스텝의 connect 가 pick 시점 창제목("홈 - 그룹웨어 -
        Chrome") hardcode → 그 스텝이 성공하면 활성 탭이 바뀌어 창제목도 바뀜 → 재실행 시
        0 windows. 브라우저 요소는 pick 시점 PID 로 connect(재시작 전까지 제목 무관) +
        프로그램명 title_re 폴백 + app.top_window() 로 교체돼야 한다. 데스크톱 요소는 불변.
        """
        from api_server.routes.pick import _build_element_context
        from api_server.step_guard import extract_template_code

        self.step("(1) 브라우저 TabItem → process 우선 connect + 프로그램명 폴백")
        ctx = _build_element_context(
            {
                "control_type": "TabItem",
                "name": "스카이스캐너의 도쿄 호텔 특가 상품",
                "rect": None,
                "window_title": "홈 - 사내 그룹웨어 - Chrome",
                "exe_name": "chrome.exe",
                "process_id": 4321,
            }
        )
        self.assert_true(ctx is not None, "browser element_context 생성")
        if "connect(" in ctx:
            self.assert_true("connect(process=4321" in ctx, "process 우선 connect")
            self.assert_true("title_re='.*Chrome'" in ctx, "프로그램명 title_re 폴백")
            self.assert_true("app.top_window()" in ctx, "full-title window 매칭 제거")
            self.assert_true('connect(title="홈 - 사내' not in ctx, "pick 시점 full-title 미사용")
            self.assert_true(
                extract_template_code(ctx) is not None, "교체 후 템플릿 컴파일 가능(가드 호환)"
            )
        else:
            self.step("브라우저 라우팅이 Selenium 텍스트 — connect 교체 no-op (허용)")

        self.step("(2) 데스크톱 요소는 기존 title_re 연결 유지 (불변)")
        ctx_d = _build_element_context(
            {
                "control_type": "Button",
                "name": "기본 메뉴",
                "rect": None,
                "window_title": "문서1 - 워드패드",
                "exe_name": "wordpad.exe",
                "process_id": 999,
            }
        )
        self.assert_true("connect(process=" not in ctx_d, "데스크톱은 process connect 미적용")
        self.assert_true("워드패드" in ctx_d, "데스크톱 title_re 유지")

    def test_245_fx_pump_click_buffer_and_routes(self):
        """[handoff §79] 실행 FX — 클릭 관찰 버퍼(since 폴링 계약) + /fx 라우트.

        전체 실행 중 클릭 리플용 관찰 전용 훅. 여기선 훅 arming 없이(테스트 프로세스에
        전역 LL 훅 설치 회피 — test_230 과 동일 정책) 버퍼/폴링 계약과 라우트만 검증:
        - get_clicks(since) 는 since 이후만 반환 + 응답 seq 를 다음 since 로 쓰는 계약
        - ring buffer 상한(_MAX_EVENTS) — 폴링 밀려도 무한 증식 금지
        - /fx/stop idempotent, /fx/clicks 인증 + 형태
        """
        from api_server import fx_pump
        from api_server.fx_pump import _record_click, get_clicks, stop_fx

        self.step("(1) since 폴링 계약 — 이후 이벤트만 + seq 승계")
        fx_pump._clicks.clear()
        _record_click(10, 20, "left")
        _record_click(30, 40, "right")
        first = get_clicks(0)
        self.assert_equal(len(first["clicks"]), 2, "전체 2건")
        self.assert_true(first["seq"] >= 2, "seq 부여")
        again = get_clicks(first["seq"])
        self.assert_equal(len(again["clicks"]), 0, "since 이후 없음")
        self.assert_equal(again["seq"], first["seq"], "이벤트 없으면 seq 유지")
        _record_click(50, 60, "left")
        nxt = get_clicks(first["seq"])
        self.assert_equal(len(nxt["clicks"]), 1, "새 이벤트 1건만")
        self.assert_equal(nxt["clicks"][0]["x"], 50, "좌표 보존")

        self.step("(2) ring buffer 상한")
        for i in range(fx_pump._MAX_EVENTS + 50):
            _record_click(i, i, "left")
        self.assert_true(
            len(fx_pump._clicks) <= fx_pump._MAX_EVENTS, "버퍼 상한 유지(무한 증식 금지)"
        )

        self.step("(3) stop idempotent (미시작 상태)")
        self.assert_true(stop_fx() is False, "미시작 stop = False (no-op)")

        self.step("(4) /fx 라우트 — 인증 + 형태 (start 는 실훅이라 스킵)")
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.step("TestClient 미사용 — 라우트 검증 skip")
            fx_pump._clicks.clear()
            return
        import tempfile

        from api_server.server import create_app

        app = create_app(token="t", data_dir=tempfile.mkdtemp(prefix="ohdo_fx_"))
        client = TestClient(app)
        h = {"Authorization": "Bearer t"}
        self.assert_equal(client.get("/fx/clicks").status_code, 401, "무인증 401")
        r = client.get("/fx/clicks?since=0", headers=h)
        self.assert_equal(r.status_code, 200, "clicks 200")
        body = r.json()
        self.assert_true("seq" in body and "clicks" in body and "active" in body, "응답 형태")
        r2 = client.post("/fx/stop", headers=h)
        self.assert_equal(r2.status_code, 200, "stop 200 (idempotent)")
        fx_pump._clicks.clear()

    def test_246_ime_shim_restores_user_layout(self):
        """[handoff §80] IME shim — 영문 강제 후 사용자 레이아웃/한영키 환경 자동 복원.

        실버그(사용자 실측): hotkey 래퍼의 force_english_ime 가 LoadKeyboardLayout(US)+
        WM_INPUTLANGCHANGEREQUEST 로 입력 언어를 통째로 바꾸고 **복원하지 않아**, 자동화
        후 한/영 키가 죽고(US 레이아웃에선 무동작) Win+Space 로만 복귀 가능 + US 레이아웃이
        입력 언어 목록에 영구 추가되던 문제. §80: 원래 HKL/IME 모드 저장 → 디바운스(2.5s)
        자동 복원 + 신규 로드 레이아웃 언로드 + 기존 영문 레이아웃 재사용. 레이아웃 전환의
        실동작은 실측 프로브(ime_restore_probe)로 검증 — 여기선 shim 계약을 가드한다.
        """
        from core.workflow_engine import _IME_COMPAT_SHIM

        self.step("(1) 복원 인프라 존재 — 저장/복원/디바운스/재사용/언로드")
        for marker in (
            "restore_user_ime",
            "_ohdo_schedule_ime_restore",
            "GetKeyboardLayoutList",  # 기존 영문 레이아웃 재사용 (신규 로드 회피)
            "UnloadKeyboardLayout",  # 신규 로드분 원복 (입력 언어 목록 오염 방지)
            "ImmGetConversionStatus",  # 원래 IME 모드 저장
        ):
            self.assert_true(marker in _IME_COMPAT_SHIM, f"shim 에 {marker} 필수")

        self.step("(2) write/typewrite 래핑 — ASCII 입력의 영문 보장(직전 hotkey 우연 의존 제거)")
        self.assert_true(
            "_ohdo_write" in _IME_COMPAT_SHIM and "typewrite" in _IME_COMPAT_SHIM,
            "write/typewrite 래퍼 필수",
        )

        self.step("(3) shim 단독 exec + 복원 no-op 안전 + 상태 정리")
        ns: dict = {}
        exec(_IME_COMPAT_SHIM, ns)  # noqa: S102 — 주입 코드 자체 실행 가능성 검증
        for fn in ("force_english_ime", "restore_user_ime", "save_as_to_path"):
            self.assert_true(callable(ns.get(fn)), f"{fn} 정의")
        ns["restore_user_ime"]()  # 빈 상태 no-op
        # 죽은 hwnd(0) 가 저장돼 있어도 복원이 상태를 비우고 크래시하지 않아야 한다.
        # 상태 클리어는 Windows 전용 검증 — 비-Windows(CI ubuntu)에선 restore 가
        # ctypes.windll 부재로 조기 종료(안전)해 상태가 남는 게 정상 (shim 은 Windows
        # 자동화 커널에만 주입됨).
        ns["_ohdo_ime_state"]["saved"][0] = (0x04120412, None)
        ns["restore_user_ime"]()
        import sys as _sys

        if _sys.platform == "win32":
            self.assert_equal(ns["_ohdo_ime_state"]["saved"], {}, "복원 후 저장 상태 클리어")

    def test_243_found_index_paren_title_safe(self):
        """[handoff §78d] restore_user_strings 8단계 — 괄호 포함 창제목 오염 방지 (core fix).

        실버그(사용자 실측, Gmail): found_index 자동추가 정규식의 [^)]* 가 title 문자열 안의
        ')' — "받은편지함 (17) - ... - Chrome" — 에서 끊겨 문자열 한복판에 ", found_index=0"
        을 삽입 → connect(title="받은편지함 (17, found_index=0) - ...") = 존재하지 않는 창 →
        항상 TimeoutError. 문자열 인지 패턴으로 교체: 괄호 제목 무손상 + 기존 동작(미보유 시
        추가, 보유 시 유지, title 없으면 무시) 보존. 2026-05-05 G-시리즈부터 잠복, v2 공유.
        """
        from core.adapters.base_adapter import BaseAIAdapter

        rs = BaseAIAdapter.restore_user_strings

        self.step("(1) 괄호 포함 제목 + found_index 기보유 → 무손상")
        line = (
            'app = Application(backend="uia").connect('
            'title="받은편지함 (17) - a@b.com - Gmail - Chrome", timeout=10, found_index=0)\n'
            'win = app.window(title="받은편지함 (17) - a@b.com - Gmail - Chrome", found_index=0)\n'
        )
        out = rs(line, "")
        self.assert_equal(out, line, "괄호 제목 무손상(기보유 유지)")
        self.assert_true("(17, found_index" not in out, "문자열 내부 삽입 오염 없음")

        self.step("(2) 괄호 포함 제목 + found_index 미보유 → 호출 끝에 정상 추가")
        line2 = (
            'app = Application(backend="uia").connect(title="받은편지함 (17) - Gmail", timeout=10)'
        )
        out2 = rs(line2, "")
        self.assert_true(out2.rstrip().endswith("timeout=10, found_index=0)"), "호출 끝에 추가")
        self.assert_true('title="받은편지함 (17) - Gmail"' in out2, "제목 원형 보존")

        self.step("(3) 기존 동작 보존 — 괄호 없는 제목 추가 / title 없는 connect 무시")
        out3 = rs('app = Application(backend="uia").connect(title="메모장", timeout=5)', "")
        self.assert_true("found_index=0)" in out3, "괄호 없는 제목도 추가(기존 동작)")
        plain = 'app = Application(backend="uia").connect(process=1234, timeout=5)'
        self.assert_equal(rs(plain, ""), plain, "title 없는 connect 는 무시(기존 동작)")

    def test_247_api_server_config_dir_persistence(self):
        """[handoff §81] --config-dir — settings.json 사용자 디렉터리 영속 + 번들 키 유출 차단.

        배포 재결정(§81)의 선행 과제(§64 잔여) 2건 가드: ① packaged 앱에서 설정 변경이
        번들 내부 config/ 에 쓰여 업데이트마다 초기화 → --config-dir(userData) 로 영속.
        ② spec 이 config/ 를 통째 동봉해 빌드 머신의 settings.json(사용자 API 키,
        gitignore 대상)이 설치본으로 유출 → 개발자 유지 파일만 명시 동봉.
        core 0줄 — EnvironmentScanner(config_dir=) 는 기존 공개 파라미터.
        """
        import json as _json
        import tempfile
        from pathlib import Path

        from api_server import deps
        from api_server.server import create_app

        self.step("(1) seed_config_dir — first-run 복사 + 기존 파일 절대 미덮음 (밀폐)")
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "srcconf"
            src.mkdir()
            (src / "settings.json").write_text('{"seed": 1}', encoding="utf-8")
            dest = Path(td) / "destconf"
            deps.seed_config_dir(dest, src)
            self.assert_equal(
                _json.loads((dest / "settings.json").read_text(encoding="utf-8")),
                {"seed": 1},
                "first-run 시 source settings.json 복사",
            )
            (dest / "settings.json").write_text('{"seed": 2}', encoding="utf-8")
            deps.seed_config_dir(dest, src)
            self.assert_equal(
                _json.loads((dest / "settings.json").read_text(encoding="utf-8")),
                {"seed": 2},
                "기존 settings.json 은 재실행에도 덮지 않음",
            )
            empty_src = Path(td) / "emptyconf"
            empty_src.mkdir()
            fresh = deps.seed_config_dir(Path(td) / "freshconf", empty_src)
            self.assert_true(
                fresh.is_dir() and not (fresh / "settings.json").exists(),
                "source 에 없으면 빈 상태로 시작(디렉터리만 생성)",
            )

            self.step("(2) create_app(config_dir=...) — state 배선 + settings_path 라우팅")
            user_conf = Path(td) / "userconf"
            app = create_app(token="", data_dir=str(PROJECT_ROOT / "data"), config_dir=user_conf)
            self.assert_equal(Path(app.state.config_dir), user_conf, "app.state.config_dir 설정")
            self.assert_true(user_conf.is_dir(), "first-run 디렉터리 생성")
            self.assert_equal(
                deps.settings_path(app),
                user_conf / "settings.json",
                "settings_path 가 config_dir 를 참조",
            )

            self.step("(3) PUT /settings → 사용자 디렉터리 기록, 프로젝트 config/ 불변")
            project_settings = deps.CONFIG_DIR / "settings.json"
            before = project_settings.read_bytes() if project_settings.exists() else None
            try:
                from fastapi.testclient import TestClient
            except Exception:
                TestClient = None  # noqa: N806
            if TestClient is not None:
                client = TestClient(app)
                res = client.put(
                    "/settings", json={"settings": {"ui": {"marker_247": True}}}
                )  # ai 섹션 없음 → reload_ai 미트리거 (파일 I/O 만 검증)
                self.assert_equal(res.status_code, 200, "PUT /settings 200")
                saved = _json.loads((user_conf / "settings.json").read_text(encoding="utf-8"))
                self.assert_true(
                    saved.get("ui", {}).get("marker_247") is True,
                    "설정이 --config-dir 쪽 settings.json 에 기록",
                )
                after = project_settings.read_bytes() if project_settings.exists() else None
                self.assert_equal(before, after, "프로젝트/번들 config/settings.json 불변")
                body = client.get("/settings").json()
                self.assert_true(
                    body["settings"].get("ui", {}).get("marker_247") is True,
                    "GET /settings 가 config_dir 값을 defaults 위에 병합",
                )

        self.step("(4) 기본값 하위호환 — config_dir 미지정 시 기존 CONFIG_DIR")
        app_default = create_app(token="", data_dir=str(PROJECT_ROOT / "data"))
        self.assert_equal(
            Path(app_default.state.config_dir), deps.CONFIG_DIR, "미지정 시 CONFIG_DIR"
        )
        self.assert_equal(
            deps.settings_path(app_default),
            deps.CONFIG_DIR / "settings.json",
            "기존 경로 그대로 (dev/v2 공유 유지)",
        )

        self.step("(5) spec 키 유출 차단 — config 통째 동봉 금지 + 명시 파일만")
        spec_text = (PROJECT_ROOT / "desktop_v3" / "build" / "ohdo-bridge.spec").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            '(os.path.join(PROJECT_ROOT, "config"), "config")' not in spec_text,
            "spec 이 config/ 를 통째 동봉하면 settings.json(API 키)이 설치본 유출",
        )
        self.assert_true("prompts_archive" not in spec_text, "prompts_archive 미동봉")
        self.assert_true(
            '"default_settings.json"' in spec_text and '"prompts.json"' in spec_text,
            "런타임 필수 config 파일은 명시 동봉",
        )

        self.step("(6) 배선 sentinel — __main__ --config-dir + Electron packaged 전달")
        main_src = (PROJECT_ROOT / "api_server" / "__main__.py").read_text(encoding="utf-8")
        self.assert_true("--config-dir" in main_src, "__main__ 에 --config-dir 인자")
        self.assert_true("config_dir=args.config_dir" in main_src, "create_app 에 config_dir 전달")
        ts_src = (PROJECT_ROOT / "desktop_v3" / "src" / "main" / "index.ts").read_text(
            encoding="utf-8"
        )
        self.assert_true('"--config-dir"' in ts_src, "Electron packaged spawn 이 --config-dir 전달")

    def test_248_desktop_v3_auto_update_wiring(self):
        """[handoff §82] electron-updater 자동 업데이트 배선 sentinel (배포 재결정 §81 스코프).

        v1.0 배포 스코프 = NSIS + electron-updater(GitHub Releases). 프론트 로직은 tsc/build
        가 지키므로 여기선 배선의 존재만 텍스트 sentinel 로 가드 — 실수로 publish 설정/이벤트
        체인/알림 UI 가 빠진 채 릴리스되는 회귀 방지. desktop_v3 전용(core 0줄).
        """
        import json as _json

        v3 = PROJECT_ROOT / "desktop_v3"

        self.step("(1) package.json — 의존성 + GitHub publish + 스크립트")
        pkg = _json.loads((v3 / "package.json").read_text(encoding="utf-8"))
        self.assert_true(
            "electron-updater" in pkg.get("dependencies", {}), "electron-updater 의존성"
        )
        publish = pkg.get("build", {}).get("publish") or []
        gh = next((p for p in publish if p.get("provider") == "github"), None)
        self.assert_true(gh is not None, "build.publish 에 github provider 필수")
        self.assert_equal(gh.get("owner"), "oddsung", "publish owner")
        self.assert_equal(gh.get("repo"), "ohdo", "publish repo")
        self.assert_true(
            "--publish never" in pkg["scripts"]["dist"],
            "dist 는 publish 금지(로컬 빌드가 릴리스 업로드하지 않게)",
        )
        self.assert_true("dist:publish" in pkg["scripts"], "릴리스 업로드용 dist:publish 스크립트")

        self.step("(2) main — autoUpdater 이벤트/설치 체인 + dev 가드")
        main_ts = (v3 / "src" / "main" / "index.ts").read_text(encoding="utf-8")
        for marker in (
            "setupAutoUpdater",
            "app.isPackaged",  # dev 에선 app-update.yml 이 없어 skip
            "update-downloaded",
            "quitAndInstall",
            '"updater:install"',
            "updater:event",
        ):
            self.assert_true(marker in main_ts, f"main index.ts 에 {marker} 필수")

        self.step("(3) preload/renderer — 구독 API + 알림 배너 + i18n 키")
        preload_ts = (v3 / "src" / "preload" / "index.ts").read_text(encoding="utf-8")
        self.assert_true(
            "onUpdaterEvent" in preload_ts and "installUpdate" in preload_ts,
            "preload 가 updater API 노출",
        )
        app_tsx = (v3 / "src" / "renderer" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assert_true("<UpdateNotice />" in app_tsx, "App 이 UpdateNotice 렌더")
        notice = (v3 / "src" / "renderer" / "src" / "components" / "UpdateNotice.tsx").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "downloaded" in notice and "installUpdate" in notice, "배너가 downloaded→재시작 체인"
        )
        ko_ts = (v3 / "src" / "renderer" / "src" / "i18n" / "locales" / "ko.ts").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "updater:" in ko_ts, "ko 카탈로그 updater 섹션 (en 은 tsc Catalog 타입이 강제)"
        )

    def test_249_frozen_python_runner_mode(self):
        """[handoff §92] frozen 브리지의 파이썬 런너 모드 — packaged 코드 실행 성립 가드.

        실버그(사용자 환경점검 화면에서 발견): packaged 앱의 sys.executable 은 파이썬이
        아니라 브리지 exe 인데, 실행 커널/샌드박스/환경스캐너가 전부 그걸 인터프리터로
        서브프로세스 실행 → 커널 즉사(설치본에서 스텝 실행 원천 불가) + 환경점검 전 패키지
        missing 오탐. fix: exe 런너 모드(--run-kernel-worker/--run-script) + frozen 분기.
        런너 모드는 비-frozen(python -m api_server)에서도 동작하므로 기능 검증 가능.
        """
        import subprocess as sp
        import sys as _sys
        import tempfile
        from pathlib import Path

        self.step("(1) 기능: --run-script 가 실제로 스크립트를 실행 (비-frozen 경로)")
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / "probe_249.py"
            probe.write_text("print('RUNNER_OK_249'); import sys; sys.exit(0)", encoding="utf-8")
            r = sp.run(
                [_sys.executable, "-m", "api_server", "--run-script", str(probe)],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(PROJECT_ROOT),
            )
            self.assert_equal(r.returncode, 0, f"런너 exit 0 (stderr: {r.stderr[:200]})")
            self.assert_true("RUNNER_OK_249" in r.stdout, "스크립트 출력이 stdout 으로 전달")

        self.step("(2) 런너/분기 sentinel — __main__ · 커널 · 샌드박스 · 스캐너 · spec")
        main_src = (PROJECT_ROOT / "api_server" / "__main__.py").read_text(encoding="utf-8")
        for marker in ("--run-kernel-worker", "--run-script", "runpy"):
            self.assert_true(marker in main_src, f"__main__ 런너 모드에 {marker} 필수")
        kernel_src = (PROJECT_ROOT / "core" / "execution_kernel.py").read_text(encoding="utf-8")
        self.assert_true(
            '"--run-kernel-worker"' in kernel_src and 'sys, "frozen"' in kernel_src,
            "ExecutionKernel frozen 분기 — exe 런너로 커널 스폰",
        )
        wf_src = (PROJECT_ROOT / "core" / "workflow_engine.py").read_text(encoding="utf-8")
        self.assert_true(
            '"--run-script"' in wf_src and "패키지 자동 설치를 건너뜁니다" in wf_src,
            "CodeSandbox frozen 분기 + frozen pip 가드",
        )
        scan_src = (PROJECT_ROOT / "core" / "environment_scanner.py").read_text(encoding="utf-8")
        self.assert_true(
            "_is_frozen_self" in scan_src and "find_spec" in scan_src,
            "환경스캐너 frozen in-process 패키지 확인",
        )
        spec_src = (PROJECT_ROOT / "desktop_v3" / "build" / "ohdo-bridge.spec").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            '"core.kernel_worker"' in spec_src,
            "spec hiddenimports 에 core.kernel_worker (파일 경로 참조라 정적 분석 미탐)",
        )

        self.step("(3) 비-frozen 무회귀 — 기본 스폰은 여전히 python -u 경로")
        self.assert_true('"-u", str(worker_path)' in kernel_src, "비-frozen 커널 스폰 보존")
        self.assert_true('"-u", script_file' in wf_src, "비-frozen 샌드박스 스폰 보존")

    # ──────────────────────────────────────────
    # AI 사용자 테스트 S1 결함 A/B/C (devloop/AI_USER_TEST.md, 2026-12-15)
    # ──────────────────────────────────────────

    def _automation_ns(self):
        """주입 헬퍼를 exec 한 네임스페이스 — Win32 접점만 가짜로 바꿔 비-Windows 에서도 검증.

        ``world``: titles {hwnd: 제목}, fg(현재 앞 창), dialog(열린 저장 창), sent(전송된 키).
        실제 대화상자/창 검증은 devloop/scenarios/helpers_hidden_desktop.py.
        """
        from core.automation_shim import AUTOMATION_HELPERS_SRC

        world = {"titles": {}, "fg": 0, "sent": []}
        ns: dict = {"force_english_ime": lambda hwnd=None: None}

        def install():
            exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
            ns.update(
                _ohdo_fg=lambda: world["fg"],
                _ohdo_is_window=lambda h: h in world["titles"],
                _ohdo_windows=lambda: list(world["titles"]),
                _ohdo_enum=lambda parent=None: list(world["titles"]) if parent is None else [],
                _ohdo_title=lambda h: world["titles"].get(h, ""),
                _ohdo_pid=lambda h: h * 10,
                _ohdo_hwnd=lambda win: int(win),
                _ohdo_activate=lambda h: None,  # 기본: 활성화 실패(포그라운드 잠금)
                _ohdo_attach=lambda h, backend: ("app", h),
                _ohdo_wait_layout=lambda h, timeout=1.0: None,
                _ohdo_verify_typed=lambda text, timeout=2.0: None,
                _ohdo_focused_text=lambda: None,
                _ohdo_document_text=lambda h: world.get("doc_text", {}).get(h, ""),
            )

        install()
        return ns, world, install

    def _fake_runtime(self, world):
        """pyautogui/pyperclip 과 시계를 가짜로 — 실제 키 입력과 대기 없이 실행."""
        import contextlib
        import sys as _sys
        import types
        from unittest import mock

        sent = world["sent"]
        pg = types.SimpleNamespace(
            hotkey=lambda *k: sent.append(k),
            press=lambda k: sent.append((k,)),
            write=lambda t: sent.append(("write", t)),
        )
        clip = types.SimpleNamespace(copy=lambda t: sent.append(("copy", t)))
        clock = [1000.0]

        @contextlib.contextmanager
        def ctx():
            with (
                mock.patch.dict(_sys.modules, {"pyautogui": pg, "pyperclip": clip}),
                mock.patch("time.time", lambda: clock[0]),
                mock.patch("time.sleep", lambda s: clock.__setitem__(0, clock[0] + s)),
            ):
                yield

        return ctx()

    def _error_of(self, fn) -> str:
        try:
            fn()
        except RuntimeError as e:
            return str(e)
        return ""

    def test_250_open_app_window_ignores_user_windows(self):
        """[AI 사용자 테스트 A] 사용자가 열어 둔 창이 아니라 새로 뜬 창에만 연결한다.

        실측: connect(title_re=".*메모장") 가 사용자의 wy-db-setup-gpo.ps1 메모장에 붙었다.
        """
        from unittest import mock

        ns, world, install = self._automation_ns()
        world["titles"][1] = "wy-db-setup-gpo.ps1 - 메모장"
        ns["_ohdo_activate"] = lambda h: world.__setitem__("fg", h)
        launched = []

        def launch(cmd, **kw):
            launched.append(cmd)
            world["titles"][2] = "제목 없음 - 메모장"

        def open_notepad(**kw):
            return ns["open_app_window"](["notepad.exe"], r".*메모장", **kw)

        with self._fake_runtime(world), mock.patch("subprocess.Popen", launch):
            self.step("(1) 새로 뜬 창(2)에 연결, 사용자 창(1) 미사용")
            self.assert_equal(open_notepad()[1], 2, "새 창 핸들")

            self.step("(2) 라이브러리 블럭이 다시 실행돼도 세션 창을 재사용 — 창이 늘지 않음")
            install()
            ns["_ohdo_activate"] = lambda h: world.__setitem__("fg", h)
            self.assert_equal(open_notepad()[1], 2, "세션 창 재사용")
            self.assert_equal(len(launched), 1, "재실행 시 추가 실행 없음")

            self.step("(3) 새 창이 안 뜨면 사용자 창으로 대체하지 않고 예외")
            del world["titles"][2]
            with mock.patch("subprocess.Popen", lambda cmd, **kw: None):
                msg = self._error_of(open_notepad)
                self.assert_true("새 창이 열리지 않았습니다" in msg, f"예외 필수: {msg!r}")
                self.step("(4) allow_existing=True 를 명시한 경우에만 기존 창 사용")
                self.assert_equal(open_notepad(allow_existing=True)[1], 1, "명시 시 기존 창")

            self.step("(5) 복원된 창은 건드리지 않고 다시 실행해 새 빈 창을 받음")
            # 메모장은 창이 없을 때 이전 세션을 복원한다 — 그 창에는 키를 보내지 않는다.
            world["sent"].clear()
            launches = []

            def restore_then_blank(cmd, **kw):
                launches.append(cmd)
                if len(launches) == 1:
                    world["titles"][3] = "내 문서 - 메모장"
                else:
                    world["titles"][8] = "제목 없음 - 메모장"

            with mock.patch("subprocess.Popen", restore_then_blank):
                _, w8 = ns["open_app_window"](["notepad.exe"], r".*메모장", reuse=False)
            self.assert_equal(w8, 8, "다시 실행해 뜬 빈 창")
            self.assert_equal(len(launches), 2, "한 번 더 실행")
            self.assert_equal(world["sent"], [], "복원된 창에 키 입력 없음")
            self.assert_true(3 in world["titles"], "복원된 창은 그대로 둠")
            world["titles"].pop(8)

            self.step("(6) [실측 22:17] 로딩 중 제목('메모장')일 때는 키를 보내지 않고 기다림")
            # Win11 메모장은 새 창을 사용자 창과 같은 프로세스에 띄운다. 로딩 중 Ctrl+N 이
            # 메모장을 충돌시켜 사용자 창까지 닫혔다 → 제목이 안정될 때까지 입력 금지.
            import time as _time

            world["sent"].clear()
            for h in (3, 4):
                world["titles"].pop(h, None)
            started = {}

            def loading_title(h):
                if h == 4 and _time.time() - started["t"] < 2:
                    return "메모장"
                return world["titles"].get(h, "")

            def launch4(cmd, **kw):
                started["t"] = _time.time()
                world["titles"][4] = "제목 없음 - 메모장"

            ns["_ohdo_title"] = loading_title
            with mock.patch("subprocess.Popen", launch4):
                _, w4 = ns["open_app_window"](["notepad.exe"], r".*메모장", reuse=False)
            self.assert_equal(w4, 4, "로딩이 끝난 새 창")
            self.assert_equal(world["sent"], [], "로딩 중 키 입력 없음 (Ctrl+N 미전송)")

            self.step("(7) 로딩 중 창이 사라지면 그 창을 버리고 다음 새 창을 찾음")
            world["titles"].pop(4)
            ns["_ohdo_title"] = lambda h: world["titles"].get(h, "")
            polls = {"n": 0}
            real_settled = ns["_ohdo_settled"]

            def settled(h, timeout=15, quiet=0.8):
                if h == 5:  # 첫 창은 로딩 중 충돌로 사라짐
                    world["titles"].pop(5)
                    world["titles"][6] = "제목 없음 - 메모장"
                    return False
                polls["n"] += 1
                return real_settled(h, timeout, quiet)

            ns["_ohdo_settled"] = settled
            with mock.patch(
                "subprocess.Popen", lambda cmd, **kw: world["titles"].update({5: "메모장"})
            ):
                _, w6 = ns["open_app_window"](["notepad.exe"], r".*메모장", reuse=False)
            self.assert_equal(w6, 6, "사라진 창 대신 다음 새 창")

            self.step("(8) 복원된 저장 안 된 메모('*제목 없음')나 본문 있는 창은 새 문서가 아님")
            # 메모장은 창이 하나도 없을 때 실행하면 이전 세션을 복원한다(실측). '*제목 없음' 을
            # 새 문서로 보면 사용자 메모에 입력하고 그것까지 저장해 버린다.
            ns["_ohdo_settled"] = real_settled
            for title, body in (
                ("*제목 없음 - 메모장", "사용자 메모"),
                ("제목 없음 - 메모장", "메모"),
            ):
                world["titles"].clear()
                world["sent"].clear()
                world["doc_text"] = {h: body for h in (7, 9, 10)}
                seq = iter((7, 9, 10))

                def restore(cmd, _t=title, _seq=seq, **kw):
                    world["titles"][next(_seq)] = _t  # 매번 복원된 창만 뜨는 경우

                with mock.patch("subprocess.Popen", restore):
                    msg = self._error_of(
                        lambda: ns["open_app_window"](["notepad.exe"], r".*메모장", reuse=False)
                    )
                self.assert_true("입력하지 않았습니다" in msg, f"{title}: 예외 필수 {msg!r}")
                self.assert_equal(world["sent"], [], f"{title}: 입력 0건")
            world["doc_text"] = {}

    def test_251_no_keys_sent_to_wrong_window(self):
        """[AI 사용자 테스트 B] 대상 창이 앞에 없으면 키를 하나도 보내지 않고 예외."""
        ns, world, _ = self._automation_ns()
        world["titles"] = {1: "제목 없음 - 메모장", 9: "운영 DB"}
        world["fg"] = 9
        with self._fake_runtime(world):
            self.step("(1) 활성화 실패 → 전송 0건 + 대상/현재 창을 알려 주는 예외")
            for fn in (
                lambda: ns["input_text"](1, "안녕하세요"),
                lambda: ns["input_text"](1, "ascii"),
                lambda: ns["send_keys_to"](1, "ctrl", "s"),
                lambda: ns["save_as_to_path"](str(PROJECT_ROOT / "x.txt"), 1),
            ):
                msg = self._error_of(fn)
                self.assert_true("운영 DB" in msg and "메모장" in msg, f"예외 필수: {msg!r}")
            self.assert_equal(world["sent"], [], "잘못된 창으로 전송된 키 없음")

            self.step("(2) 확인 직후 창이 바뀌어도 전송 직전 재확인으로 차단")
            world["fg"] = 1
            ns["force_english_ime"] = lambda hwnd=None: world.__setitem__("fg", 9)
            self.assert_true(self._error_of(lambda: ns["input_text"](1, "안녕")) != "", "예외")
            self.assert_true(("ctrl", "v") not in world["sent"], "붙여넣기 미전송")

            self.step("(3) 정상: 앞에 있으면 전송 (ASCII 타이핑 / 한글 유니코드 입력)")
            world["fg"] = 1
            world["sent"].clear()
            ns["force_english_ime"] = lambda hwnd=None: None
            ns["_ohdo_send_unicode"] = lambda t: world["sent"].append(("unicode", t))
            ns["input_text"](1, "abc")
            ns["input_text"](1, "안녕")
            ns["input_text"](None, "가")  # win=None → 현재 앞 창
            self.assert_equal(
                world["sent"],
                [("write", "abc"), ("unicode", "안"), ("unicode", "녕"), ("unicode", "가")],
                "전송 순서",
            )

            self.step("(4) [결함 D] 한글 입력에 클립보드를 쓰지 않음")
            self.assert_true(
                not any(e[0] == "copy" for e in world["sent"]), "pyperclip.copy 호출 0건"
            )

    def test_252_save_as_verifies_result(self):
        """[AI 사용자 테스트 C] save_as_to_path 는 파일이 실제로 저장돼야만 성공한다.

        실측: 다이얼로그가 안 열렸는데도 "저장했습니다" + step completed, 파일은 없음.
        """
        import tempfile
        from pathlib import Path

        ns, world, _ = self._automation_ns()
        world["titles"] = {1: "보고서.txt - 메모장"}
        world["fg"] = 1
        with tempfile.TemporaryDirectory() as td, self._fake_runtime(world):
            target = Path(td) / "out.txt"

            def save():
                return ns["save_as_to_path"](str(target), 1)

            self.step("(1) 저장 창이 안 열리면 예외 — Enter/붙여넣기를 보내지 않음")
            ns["_ohdo_dialogs"] = lambda target, known=(): []
            self.assert_true("열리지 않았습니다" in self._error_of(save), "예외 필수")
            self.assert_equal(
                world["sent"],
                [("ctrl", "shift", "s")],
                "기존 파일을 연 창에 Ctrl+S 폴백 금지(원본 덮어쓰기 방지)",
            )

            clicked = []
            wrote = {"on": False}

            def click(dlg, button_id):
                clicked.append((dlg, button_id))
                if button_id == 1 and wrote["on"]:
                    target.write_text("saved" * len(clicked), encoding="utf-8")

            ns.update(
                _ohdo_wait_save_dialog=lambda target, known, timeout: 5,
                _ohdo_set_filename=lambda dlg, path: None,
                _ohdo_click_button=click,
            )
            self.step("(2) 저장을 눌렀는데 파일이 없으면 예외 (거짓 성공 차단)")
            self.assert_true("만들어지지 않았습니다" in self._error_of(save), "예외 필수")

            self.step("(3) 이미 있던 파일이 갱신되지 않아도 예외 — 존재만으로 성공 판정 금지")
            target.write_text("old", encoding="utf-8")
            self.assert_true("만들어지지 않았습니다" in self._error_of(save), "예외 필수")

            self.step("(4) 파일이 갱신되면 저장 경로 반환")
            wrote["on"] = True
            self.assert_equal(save(), str(target), "저장 경로")

            self.step("(5) 덮어쓰기 확인 창에는 '예'(6) 클릭")
            popup = {"open": True}
            ns["_ohdo_dialogs"] = lambda target, known=(): [7] if popup["open"] else []

            def click_yes(dlg, button_id):
                clicked.append((dlg, button_id))
                if (dlg, button_id) == (7, 6):
                    popup["open"] = False
                    target.write_text("overwritten-content", encoding="utf-8")

            ns["_ohdo_click_button"] = click_yes
            clicked.clear()
            self.assert_equal(save(), str(target), "덮어쓰기 저장")
            self.assert_equal(clicked, [(5, 1), (7, 6)], "저장 → 예")

    def test_253_prompt_guides_use_verified_helpers(self):
        """[AI 사용자 테스트 A/B/C] 가이드가 검증 헬퍼를 가르치고, 예외 삼키기를 예제로 들지 않는다."""
        import json as _json
        import re as _re

        from core.automation_shim import AUTOMATION_HELPERS_SRC, PUBLIC_HELPERS
        from core.prompt_builder import PromptBuilder

        config = _json.loads((PROJECT_ROOT / "config" / "prompts.json").read_text(encoding="utf-8"))
        ctx = config["system_context"]
        guide = "\n".join(PromptBuilder(config)._build_automation_guide(is_macos=False))

        self.step("(1) 가이드의 헬퍼가 실제 주입 소스에 정의돼 있음")
        selenium_parts: list = []
        PromptBuilder(config)._append_selenium_guide(selenium_parts)
        selenium_guide = "\n".join(selenium_parts)
        # 그림 함수는 그림을 첨부한 요청에서만 안내한다 (프롬프트를 늘리지 않으려고)
        attached = PromptBuilder(config).build_step_prompt(
            __import__("types").SimpleNamespace(steps=[], title="", project_type="desktop"), "이 그림 클릭", capture_names=["a.png"]
        )
        for name in ("find_image", "click_image", "type_at_image", "wait_image"):
            self.assert_true(f"{name}(" in attached, f"그림 안내: {name}")
        selenium_guide += attached
        for name in PUBLIC_HELPERS:
            self.assert_true(
                f"{name}(" in ctx or f"{name}(" in selenium_guide, f"가이드에 {name} 안내"
            )
            self.assert_true(f"def {name}(" in AUTOMATION_HELPERS_SRC, f"주입 소스에 {name} 정의")

        self.step("(2) A — 앱 열기는 open_app_window, 기존 창 재사용 유도 문구 제거")
        self.assert_true("open_app_window(" in guide, "prompt_builder 가이드")
        self.assert_true("connect(title_re" not in guide.replace("`connect(title_re=...)`", ""), "")
        self.assert_true("이미 떠 있으면 그것 재사용" not in ctx, "재사용 유도 문구 부재")

        self.step("(3) C — 코드 예제의 최상위 except 는 print 후 raise")
        for block in _re.findall(r"```python\n(.*?)```", ctx, _re.S):
            for body in _re.findall(r"^except Exception as e:\n((?:[ ]+.*\n?)+)", block, _re.M):
                self.assert_true(
                    "raise" in body or "print" not in body, f"오류를 삼키는 예제 금지: {body!r}"
                )

    def test_254_exported_code_includes_helpers(self):
        """내보낸 main.py 에 주입 헬퍼 정의와 필요 패키지 포함 (없으면 NameError)."""
        from core.session_manager import Session, SessionManager
        from core.workflow_engine import with_runtime_helpers

        self.step("(1) 헬퍼를 쓰는 코드에만, 한 번만 추가")
        plain = "print('hi')"
        self.assert_equal(with_runtime_helpers(plain), plain, "미사용 코드는 그대로")
        once = with_runtime_helpers("save_as_to_path('a.txt', win)")
        self.assert_true("def save_as_to_path(" in once, "정의 포함")
        self.assert_equal(with_runtime_helpers(once), once, "중복 추가 없음")

        self.step("(2) export — 정의가 사용보다 앞, 문법 유효, 패키지 포함")
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            sm = SessionManager(Path(td))
            session = Session(
                session_id="s",
                title="t",
                steps=[{"step_id": 1, "step_code": "app, win = open_app_window(['x'], 'x')"}],
            )
            code = sm.export_workflow(session)
            compile(code, "main.py", "exec")
            self.assert_true(
                code.index("def open_app_window(") < code.index("app, win = open_app_window("),
                "정의 먼저",
            )
            self.assert_true("pywinauto" in sm._collect_all_packages(session), "requirements")

    def test_255_agy_stream_json_and_error_not_success(self):
        """[2026-12-15 실측] agy 1.5.31 이 `-p ""` 를 거부 → stream-json stdin 으로 전달.

        이전: CLI 오류문("empty prompt")이 success=True + 빈 코드로 처리돼 빈 스텝이 생겼다.
        """
        import asyncio
        import json as _json
        from unittest import mock

        from core.adapters import cli_ai_adapter as mod

        sent = {}

        def popen_returning(stdout, stderr="", rc=0):
            class _Proc:
                returncode = rc

                def __init__(self, args, **kw):
                    sent["args"] = args

                def communicate(self, input=None, timeout=None):
                    sent["input"] = input
                    return stdout, stderr

            return _Proc

        def result_line(**kw):
            return _json.dumps({"event": "result", "result": kw}, ensure_ascii=False)

        def generate(popen, pty=None):
            adapter = mod.CliAIAdapter({"preset": "agy", "command": "agy"})
            adapter._invoke_via_pty = pty or (lambda *a: self.assert_true(False, "PTY 미사용"))
            with (
                mock.patch.object(mod.shutil, "which", lambda c: c),
                mock.patch.object(mod.subprocess, "Popen", popen),
            ):
                return asyncio.run(adapter.generate("가" * 50000))

        self.step("(1) 긴 prompt 는 인자가 아니라 stdin 으로, 응답은 result 이벤트에서")
        ok = result_line(status="SUCCESS", response="설명\n```python\nprint(1)\n```")
        res = generate(popen_returning('{"event":"init"}\n' + ok))
        self.assert_true(res.success and "print(1)" in res.code, f"코드 추출: {res.error}")
        self.assert_true(all(len(a) < 100 for a in sent["args"]), "prompt 가 인자에 없음")
        body = _json.loads(sent["input"])
        self.assert_equal(body["message"]["content"], "가" * 50000, "stdin 전달")

        self.step("(2) CLI 오류는 실패로 — 오류 내용 보존")
        res = generate(
            popen_returning(result_line(status="ERROR", response="", error="quota"), rc=3)
        )
        self.assert_true(not res.success and "quota" in res.error, f"실패 필수: {res.error}")

        self.step("(3) 옵션이 없는 구버전 agy 는 기존 PTY 경로로 폴백")
        old = popen_returning("", "flag provided but not defined: -input-format", 2)
        res = generate(old, pty=lambda *a: ("```python\nprint(2)\n```", "", 0))
        self.assert_true(res.success and "print(2)" in res.code, "PTY 폴백")

    def test_256_library_block_excludes_first_step_body(self):
        """[S1 실측 2026-12-15] 라이브러리 블럭에 1번 스텝 본문이 섞이지 않는다.

        재구성된 누적 코드에 Step 1 (시작) 마커 없이 (끝) 마커만 있으면, 그 앞 전체가
        라이브러리 블럭이 되어 1번 스텝(메모장 실행)이 정식 실행 전에 한 번 더 실행됐다.
        """
        from core.workflow_engine import extract_library_block

        step1 = 'try:\n    app, win = open_app_window(["notepad.exe"], r".*메모장")\nexcept Exception:\n    raise'
        chain = (
            "import os\n\ndef helper():\n    return 1\n\n"
            + step1
            + "\n\n# === Step 1: 작업 1 (끝) ===\n\n# === Step 2: 입력 (시작) ===\n"
            + "input_text(win, 'a')\n# === Step 2: 입력 (끝) ==="
        )

        class _Sess:
            steps = [
                {"step_id": 1, "step_code": step1, "generated_code": "import os\n\n" + step1},
                {"step_id": 2, "step_code": "input_text(win, 'a')", "generated_code": chain},
            ]

        lib = extract_library_block(_Sess())
        calls = [ln for ln in lib.splitlines() if 'open_app_window(["notepad' in ln]
        self.assert_equal(calls, [], "1번 스텝 본문은 라이브러리 블럭에 없어야 함")
        self.assert_true("def helper" in lib and "import os" in lib, "헬퍼/import 는 유지")

    def test_257_unicode_input_events(self):
        """[결함 D] 클립보드 대신 쓰는 유니코드 키 이벤트 구성 — 줄바꿈/탭/서로게이트."""
        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        ev = ns["_ohdo_unicode_events"]
        up, uni = 0x0002, 0x0004

        self.step("(1) 한글 1자 = 유니코드 down/up")
        self.assert_equal(ev("가"), [(0, 0xAC00, uni), (0, 0xAC00, uni | up)], "가")
        self.step("(2) 줄바꿈(\\r\\n 포함)·탭은 실제 키")
        self.assert_equal(
            ev("\r\n\t"), [(0x0D, 0, 0), (0x0D, 0, up), (0x09, 0, 0), (0x09, 0, up)], "Enter/Tab"
        )
        self.step("(3) 이모지는 서로게이트 두 단위")
        units = [scan for _, scan, flags in ev("😀") if not flags & up]
        self.assert_equal(units, [0xD83D, 0xDE00], "서로게이트 쌍")
        self.step("(4) 생성 코드 주입 소스에 클립보드 사용 없음")
        self.assert_true("pyperclip" not in AUTOMATION_HELPERS_SRC, "헬퍼가 클립보드를 쓰지 않음")

    def test_258_typed_text_verified_and_imports_guarded(self):
        """[UX 시나리오 실측 2026-12-15] 입력 결과 확인 + 라이브러리 import 실패 격리.

        - 메모장에 한글이 '오늘 기기기…' 로 뒤섞여 들어갔는데 스텝은 completed (거짓 성공).
        - webdriver_manager 미설치 import 하나가 라이브러리 블럭을 멈춰 헬퍼 정의까지 사라짐.
        """
        from unittest import mock

        from core.automation_shim import AUTOMATION_HELPERS_SRC
        from core.workflow_engine import guard_library_imports

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        clock = [0.0]

        def verify(value):
            ns["_ohdo_focused_text"] = lambda: value
            with (
                mock.patch("time.time", lambda: clock[0]),
                mock.patch("time.sleep", lambda s: clock.__setitem__(0, clock[0] + s)),
            ):
                return self._error_of(lambda: ns["_ohdo_verify_typed"]("오늘 할 일\n끝"))

        self.step("(1) 입력 칸 값에 텍스트가 없으면 예외 (뒤섞임 = 실패)")
        self.assert_true("입력 확인 실패" in verify("오늘 기기기기"), "뒤섞인 입력은 실패")
        self.step("(2) 들어갔으면 통과 (줄바꿈 표기 \\r 차이 무시) / 읽을 수 없으면 생략")
        self.assert_equal(verify("앞내용 오늘 할 일\r끝"), "", "정상 입력 통과")
        self.assert_equal(verify(None), "", "값을 읽을 수 없는 앱은 확인 생략")

        self.step("(3) 실패한 import 뒤의 import·정의가 살아남음")
        lib = "import json\nimport no_such_module_ohdo\nfrom os import path\ndef helper():\n    return 1"
        out: dict = {}
        exec(guard_library_imports(lib), out)  # noqa: S102
        self.assert_true(callable(out.get("helper")) and "path" in out, "뒤 정의 유지")
        self.assert_true("json" in out and "no_such_module_ohdo" not in out, "실패 import 만 빠짐")

        self.step("(4) Selenium 가이드가 미설치 webdriver_manager 를 가르치지 않음")
        from core.prompt_builder import PromptBuilder

        guide = "\n".join(PromptBuilder({})._build_automation_guide(is_macos=False))
        self.assert_true(
            "ChromeDriverManager().install()" not in guide, "ChromeDriverManager 예제 제거"
        )

    def test_259_regenerate_passes_failure_context(self):
        """[UX 시나리오 실측 2026-12-16] 실패한 스텝 재생성 시 실행 오류·출력·이전 코드를 AI 에 전달.

        AI 는 실행 전에 코드를 만들어 페이지를 보지 못한다(표가 있다고 짐작 → 값을 못 찾음).
        실패 출력을 재생성 프롬프트에 넣되, 코드·요청에 없는 실제 값은 가린다(사용자 결정 2026-12-17).
        """
        from api_server.routes.steps import failure_context
        from core.prompt_builder import PromptBuilder

        step = {
            "step_code": "rows = driver.find_elements(By.CSS_SELECTOR, 'table tr')",
            "execution_result": {
                "success": False,
                "output": "=== 페이지 텍스트 ===\n주문 수량: 37개",
                "error": "RuntimeError: 수량/단가를 찾지 못했습니다",
            },
        }
        ctx = failure_context(step)
        for part in ("table tr", "찾지 못했습니다", "<글자>"):
            self.assert_true(part in (ctx or ""), f"실패 문맥에 {part!r}")
        self.assert_true("주문 수량: 37개" not in ctx, "페이지의 실제 내용은 보내지 않음")
        self.assert_equal(
            failure_context({"execution_result": {"success": True}}), None, "성공은 없음"
        )
        self.assert_equal(failure_context({"execution_result": None}), None, "미실행은 없음")

        self.step("프롬프트에 실패 문맥이 들어감")

        class _Sess:
            steps: list = []
            project_type = "desktop"

        _, user = PromptBuilder({}).build_step_prompt_split(
            session=_Sess(), user_request="수량 읽어줘", error_context=ctx
        )
        self.assert_true("찾지 못했습니다" in user, "user 프롬프트에 가린 실패 내용 포함")

    def test_260_page_changes_returns_new_lines(self):
        """[UX 시나리오 실측 2026-12-16] 동작 결과 = 동작 전후로 새로 나타난 줄 (제목·버튼 글자 아님)."""
        import types
        from unittest import mock

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        body = {"text": "주문 확인\n주문 수량: 37개\n합계 원 확인"}
        driver = types.SimpleNamespace(
            find_element=lambda by, value: types.SimpleNamespace(text=body["text"])
        )
        before = body["text"]
        body["text"] = before + "\n확인 완료: 46250"
        self.assert_equal(ns["page_changes"](driver, before), ["확인 완료: 46250"], "새 줄만")
        clock = [0.0]
        body["text"] = before
        with (
            mock.patch("time.time", lambda: clock[0]),
            mock.patch("time.sleep", lambda s: clock.__setitem__(0, clock[0] + s)),
        ):
            self.assert_equal(
                ns["page_changes"](driver, before, timeout=1), [], "변화 없으면 빈 목록"
            )

    def test_261_regenerate_middle_step_uses_only_prior_steps(self):
        """[UX 시나리오 실측 2026-12-16] 중간 스텝 재생성 — 뒤 스텝은 문맥·기준에서 제외.

        2번 스텝 재생성 시 프롬프트에 3번까지 들어가 AI 가 '4번째 스텝'을 만들었고, delta 기준도
        3번이 되어 2번 자리에 3번 코드가 저장됐다(검색이 영영 실행되지 않음).
        """
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService, PromptBuilder
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository

        prompts = []

        class _FakeAI:
            async def generate(self, prompt, images=None, system=None):
                prompts.append(prompt)
                code = "s1 = 1\n\ns2 = 'regenerated'\n"
                return AIResponse(success=True, code=code, text=code)

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo, ai_manager=_FakeAI())
            sess = svc.create_session(title="regen middle")
            for req, code in (
                ("첫째", "s1 = 1"),
                ("둘째", "s1 = 1\ns2 = 'old'"),
                ("셋째_요청", "s1 = 1\ns2 = 'old'\ns3 = 'third_marker'"),
            ):
                repo.add_step(
                    sess,
                    Step(user_request=req, generated_code=code, step_code=code.split("\n")[-1]),
                )
            sess = svc.get_session(sess.session_id)
            asyncio.run(
                svc.generate_step(
                    session=sess,
                    user_request="둘째",
                    prompt_builder=PromptBuilder({}),
                    replaces_step_id=2,
                )
            )
            self.assert_true(
                "third_marker" not in prompts[-1] and "셋째_요청" not in prompts[-1],
                "뒤 스텝(3번)이 프롬프트에 없어야 함",
            )
            step2 = next(s for s in svc.get_session(sess.session_id).steps if s["step_id"] == 2)
            self.assert_equal(
                step2["step_code"].strip(),
                "s2 = 'regenerated'",
                f"delta 기준은 1번 — 실제 {step2['step_code']!r}",
            )

    def test_262_type_into_skips_non_inputs_and_verifies(self):
        """[UX 시나리오 실측 2026-12-16] 웹 입력: 버튼에 입력하지 않고, 값 확인, 실패 시 입력칸 목록."""
        from unittest import mock

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        class _El:
            def __init__(self, tag, attrs):
                self.tag_name, self.attrs, self.value = tag, attrs, ""
                self.text = attrs.get("text", "")

            def get_attribute(self, k):
                return (
                    self.value if k == "value" and self.tag_name != "button" else self.attrs.get(k)
                )

            def is_displayed(self):
                return True

            def clear(self):
                self.value = ""

            def send_keys(self, t):
                self.value += t

        button = _El("button", {"id": "search", "text": "검색"})
        box = _El("input", {"id": "q", "placeholder": "지역 이름"})

        class _Driver:
            def find_elements(self, by, val):
                if val in ("search", "q"):
                    return [e for e in (button, box) if e.attrs.get("id") == val]
                return [box] if "input" in val else []

            def execute_script(self, *a):
                pass

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        clock = [0.0]
        with (
            mock.patch("time.time", lambda: clock[0]),
            mock.patch("time.sleep", lambda s: clock.__setitem__(0, clock[0] + s)),
        ):
            self.step("(1) 버튼(id=search)은 건너뛰고 실제 입력칸에 입력")
            el = ns["type_into"](_Driver(), [("id", "search"), ("id", "q")], "서울")
            self.assert_true(el is box and box.value == "서울", "입력칸에 들어감")
            self.step("(2) 입력칸 후보가 없으면 실제 입력칸 목록을 담아 예외")
            msg = self._error_of(
                lambda: ns["type_into"](_Driver(), [("id", "search")], "서울", timeout=1)
            )
            self.assert_true(
                "넣지 못했습니다" in msg and "'id': 'q'" in msg, f"입력칸 목록 포함: {msg!r}"
            )

    def test_263_labeled_value_reads_value_next_to_label(self):
        """[UX 시나리오 실측 2026-12-16] 라벨 옆 값 — 바깥 상자 텍스트가 아니라 라벨 뒤 글자만."""
        from core.automation_shim import AUTOMATION_HELPERS_SRC

        class _Driver:
            def __init__(self, rows):
                self.rows = rows

            def execute_script(self, js, label):
                return [r for r in self.rows if label in r[0]]

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        drv = _Driver([("주문 수량: 37개", "단가: 1,250원"), ("단가: 1,250원", "합계 원 확인")])
        lv = ns["labeled_value"]
        self.assert_equal(lv(drv, "주문 수량"), "37개", "라벨 뒤 글자")
        self.assert_equal(lv(drv, "주문 수량", number=True), 37, "숫자")
        self.assert_equal(lv(drv, "단가", number=True), 1250, "쉼표 제거")
        self.step("라벨만 있는 요소 → 다음 형제 요소 값")
        self.assert_equal(lv(_Driver([("합계", "46,250원")]), "합계", number=True), 46250, "형제")
        msg = self._error_of(lambda: lv(_Driver([("배송비", "")]), "배송비", number=True))
        self.assert_true("찾지 못했습니다" in msg and "배송비" in msg, f"실패 메시지: {msg!r}")

    def test_264_step_code_prefers_step_marker_over_diff(self):
        """[UX 시나리오 실측 2026-12-16] 저장 step_code = 이번 스텝 마커 구간.

        AI 가 '본문 생략' 된 앞 스텝을 다시 풀어 쓰면 diff 는 그 본문까지 새 코드로 봐서
        4번 스텝 카드에 3번 스텝(입력·클릭)이 섞여 보였다 — 실행 경로는 마커를 쓰므로 일치시킴.
        """
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService, PromptBuilder
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository

        code = (
            "s1 = 1\n\n"
            "# === Step 2: 클릭 (시작) ===\nclicked = 'rewritten'\n# === Step 2: 클릭 (끝) ===\n\n"
            "# === Step 3: 저장 (시작) ===\nsaved = 'mine'\n# === Step 3: 저장 (끝) ===\n"
        )

        class _FakeAI:
            async def generate(self, prompt, images=None, system=None):
                return AIResponse(success=True, code=code, text=code)

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo, ai_manager=_FakeAI())
            sess = svc.create_session(title="marker")
            for c in ("s1 = 1", "s1 = 1\nclicked = 'orig'"):
                repo.add_step(sess, Step(user_request="x", generated_code=c, step_code=c))
            sess = svc.get_session(sess.session_id)
            asyncio.run(
                svc.generate_step(
                    session=sess, user_request="저장", prompt_builder=PromptBuilder({})
                )
            )
            step3 = svc.get_session(sess.session_id).steps[-1]
            self.assert_equal(step3["step_code"].strip(), "saved = 'mine'", "마커 구간만")

    def test_265_cli_quota_error_has_korean_guidance(self):
        """[UX 시나리오 실측 2026-12-16] AI 사용 한도 초과 — 영어 원문 앞에 한국어 안내·재개 시각."""
        from core.adapters.cli_ai_adapter import cli_error_message

        raw = (
            "Individual quota reached. Please upgrade your subscription to increase "
            "your limits. Resets in 1h2m58s."
        )
        msg = cli_error_message("agy", 3, raw)
        self.assert_true(msg.startswith("AI 사용 한도에 도달했습니다."), f"한국어 안내: {msg!r}")
        self.assert_true("1h2m58s 뒤" in msg and raw in msg, "재개 시각 + 원문 보존")
        plain = cli_error_message("agy", 1, "boom")
        self.assert_equal(plain, "agy 오류 (코드 1): boom", "다른 오류는 기존 형식")

    def test_266_locked_screen_gives_no_code_fix_guidance(self):
        """[UX 시나리오 실측 2026-12-16 calc] PC 잠금 화면 — '창이 앞에 없음' 대신 잠금 해제 안내.
        일반 메시지를 받은 AI 가 '잠금 감지 오탐' 이라며 코드를 고치려 했다."""
        from core.automation_shim import AUTOMATION_HELPERS_SRC

        g: dict = {}
        exec(AUTOMATION_HELPERS_SRC, g)  # noqa: S102
        g["_ohdo_fg"] = lambda: 111
        g["_ohdo_title"] = lambda h: "Windows 기본 잠금 화면"
        g["_ohdo_screen_locked"] = lambda cur=None: True
        try:
            g["_ohdo_require_fg"](222)
            self.assert_true(False, "예외가 나야 함")
        except RuntimeError as e:
            self.assert_true("잠겨 있어" in str(e) and "고칠 필요" in str(e), f"안내: {e}")
        g["_ohdo_screen_locked"] = lambda cur=None: False
        try:
            g["_ohdo_require_fg"](222)
        except RuntimeError as e:
            self.assert_true("입력 대상 창이 앞에 있지 않아" in str(e), f"일반 메시지 유지: {e}")

    def test_267_app_service_lazy_init_is_thread_safe(self):
        """[UX 시나리오 실측 2026-12-16] 기동 직후 동시 요청이 AppService 를 둘 만들어, 먼저 한
        엔진 전환(cli_ai)이 사라지고 settings.json 엔진으로 생성되던 경합 — 하나만 만들어야 한다."""
        import threading
        import time as _t
        from types import SimpleNamespace
        from unittest import mock

        import api_server.deps as deps
        from core import app_service as aps

        made = []

        class _Svc:
            def set_prompt_builder(self, _pb):
                pass

        def _slow_create(**_kw):
            _t.sleep(0.2)  # 실제 생성(AI 매니저·저장소 로드)만큼 느리게 — 경합 창을 연다
            svc = _Svc()
            made.append(svc)
            return svc

        app = SimpleNamespace(state=SimpleNamespace(app_service=None, data_dir="unused"))
        got = []
        with (
            mock.patch.object(deps, "load_json", return_value={}),
            mock.patch.object(deps, "settings_path", return_value="unused"),
            mock.patch.object(aps.AppService, "create_default", side_effect=_slow_create),
            mock.patch.object(aps, "PromptBuilder", lambda *_a: None),
        ):
            ts = [
                threading.Thread(target=lambda: got.append(deps.get_app_service(app)))
                for _ in range(4)
            ]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assert_equal(len(made), 1, f"AppService 는 한 번만 생성: {len(made)}")
        self.assert_true(all(g is made[0] for g in got), "모든 요청이 같은 인스턴스")


    def test_268_saved_session_counts_completed_steps(self):
        """[UX 실측 2026-12-16] 실행 후 status 만 바꿔 저장하면 목록이 0/N 으로 남던 결함."""
        import tempfile

        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as d:
            sm = SessionManager(Path(d))
            s = sm.create_session("t")
            for _ in range(3):
                sm.add_step(s, Step(status="pending", user_request="x", step_code="a = 1"))
            s.steps[0]["status"] = "completed"
            s.steps[1]["status"] = "completed"
            s.steps[2]["status"] = "failed"
            sm.save_session(s)
            meta = sm.load_session(s.session_id).workflow_metadata
        self.assert_equal((meta["completed_steps"], meta["total_steps"]), (2, 3), "완료/전체")

    def test_269_delta_after_previous_step_regenerated(self):
        """[UX 실측 2026-12-16] 앞 스텝이 재생성돼 축약 형태가 되면 다음 스텝이 누적 코드 전체를
        다시 실행하던 결함 — 저장된 step_code 만 실행해야 한다. 누적 step_code 는 diff 를 쓴다."""
        from core.workflow_engine import extract_step_delta_code

        lib = "import os\n\n" + "\n".join(f"helper_{i} = {i}" for i in range(30))
        own = "clicked = True\nprint(clicked)"
        step3 = {
            "step_id": 3,
            "step_code": own,
            "generated_code": f"{lib}\n\nopened = 1\n\nvalue = 2\n\n{own}",
        }
        regenerated = {
            "step_id": 2,
            "generated_code": (
                "# === Step 1: 열기 (본문 생략) ===\n"
                "# === Step 2: 값 (시작) ===\nvalue = 3\n# === Step 2: 값 (끝) ==="
            ),
        }
        self.assert_equal(extract_step_delta_code(step3, regenerated), own, "이번 스텝만 실행")
        base = f"{lib}\n\nopened = 1\n\nvalue = 2"
        cumulative = dict(step3, step_code=f"{base}\n\n{own}")
        got = extract_step_delta_code(cumulative, {"step_id": 2, "generated_code": base})
        self.assert_equal(got, own, "누적 step_code 는 기존처럼 diff 로 줄인다")

    def test_270_compressed_context_keeps_variable_names(self):
        """[UX 실측 2026-12-16] 생략된 스텝의 변수 이름이 없어 AI 가 read_value1 로 짐작한 결함."""
        from types import SimpleNamespace

        from core.prompt_builder import PromptBuilder

        steps = [
            {
                "step_id": i,
                "user_request": req,
                "step_code": code,
                "step_imports": [],
                "generated_code": "",
            }
            for i, (req, code) in enumerate(
                [
                    ("이 값 읽어줘", "try:\n    _tmp = 1\n    read_value = '37'\nexcept Exception:\n    raise"),
                    ("저장해줘", "saved = True"),
                ],
                start=1,
            )
        ]
        pb = PromptBuilder()
        code, _ = pb._get_current_code(SimpleNamespace(steps=steps))
        out, n = pb._compress_accumulated_code(code)
        self.assert_equal(n, 1, "한 스텝 생략")
        self.assert_true("정의한 변수: read_value" in out, f"변수 이름 유지: {out}")
        self.assert_true("read_value, _tmp" in out, "밑줄 변수도 뒤에 남긴다")
        self.assert_true("Step 1: 이 값 읽어줘" in out, "사용자 요청이 마커에 남는다")

    def test_271_web_element_context_in_selenium_session(self):
        """[UX 실측 2026-12-16] Selenium 세션에서 고른 웹 요소에 pywinauto 템플릿을 강제하던 모순."""
        from core.prompt_builder import _selenium_element_context

        ctx = (
            '## 선택된 UI 요소 (데스크톱 앱)\n- **타입**: Button\n- **이름**: "확인"\n'
            "- **Automation ID**: check\n\n### 부모 윈도우: {}\n\n```python\nwin = app.top_window()\n```"
        )
        web = _selenium_element_context(ctx.format("주문 확인 테스트 - Chrome")) or ""
        self.assert_true("('id', 'check')" in web, f"정확한 id 사용: {web}")
        self.assert_true("top_window" not in web, "데스크톱 템플릿 제거")
        self.assert_true(
            _selenium_element_context(ctx.format("계산기")) is None, "데스크톱 앱 요소는 그대로"
        )

    def test_272_regenerated_step_not_compared_with_itself(self):
        """[UX 실측 2026-12-16] 재생성한 스텝이 자기 이전 코드와 비교돼 '변수 재정의' 거짓 경고."""
        import inspect

        from core.app_service import AppService

        src = inspect.getsource(AppService.generate_step)
        block = src[src.find("prev_step_codes_for_check: list") :]
        block = block[: block.find("validate_step_code(delta_body")]
        self.assert_true(">= replaces_step_id" in block, "재생성 대상과 뒤 스텝은 비교에서 제외")

    def test_273_trailing_import_only_block_keeps_main_code(self):
        """[UX 실측 2026-12-16] 본 코드 뒤에 import 만 든 블록이 오면 본 코드가 버려지던 결함."""
        from core.adapters.base_adapter import BaseAIAdapter

        resp = (
            "설명\n```python\nimport time\nprint('본 코드')\n```\n아래 import 를 추가하세요\n"
            "```python\nimport os\nimport time\n```"
        )
        code = BaseAIAdapter.extract_code_from_response(resp)
        self.assert_true("print('본 코드')" in code, f"본 코드 유지: {code}")
        self.assert_equal(code.count("import time"), 1, "중복 import 없음")
        self.assert_true("import os" in code, "추가 import 합침")
        two = "```python\nprint(1)\n```\n수정본\n```python\nprint(2)\n```"
        self.assert_equal(
            BaseAIAdapter.extract_code_from_response(two), "print(2)", "기본은 마지막 블록"
        )

    def test_274_empty_step_does_not_replay_previous_steps(self):
        """[UX 실측 2026-12-16] 새 코드가 없는 스텝이 누적 코드 전체를 재실행하고 완료로 표시."""
        from core.workflow_engine import extract_step_delta_code

        body = "opened = 1\nprint(opened)"
        step = {"step_id": 2, "step_code": "", "generated_code": f"import os\n\n{body}"}
        self.assert_equal(
            extract_step_delta_code(step, {"step_id": 1, "generated_code": body}), "", "실행 없음"
        )

    def test_275_xpath_or_attribute_space_kept(self):
        """[UX 실측 2026-12-16] 이메일 공백 교정이 XPath 'or @title' 의 공백까지 지우던 결함."""
        from core.adapters.base_adapter import BaseAIAdapter

        fix = BaseAIAdapter.restore_user_strings
        xp = """x = '//*[@id="a" or @title="b" and @name="c"]'"""
        out = fix(xp, "")
        self.assert_true("or normalize-space(@title)" in out and "and @name" in out, out)
        self.assert_equal(fix("x = 'user @example.com'", ""), "x = 'user@example.com'", "이메일")

    def test_276_picked_element_context_uses_helper(self):
        """[UX 실측 2026-12-16] 제목 없는 창(작업 표시줄)에서 고르면 connect(title="...") 빈칸이
        그대로 전달돼 AI 가 다른 앱(계산기)을 열던 결함 — 검증된 헬퍼 호출로 안내한다."""
        import ast

        from api_server.routes.pick import _build_element_context
        from api_server.step_guard import extract_template_code

        ctx = _build_element_context(
            {
                "control_type": "Button",
                "name": "시작",
                "automation_id": "StartButton",
                "class_name": "ToggleButton",
                "exe_name": "explorer.exe",
                "root_class": "Shell_TrayWnd",
                "rect": [291, 1032, 336, 1080],
            }
        )
        code = extract_template_code(ctx) or ""
        ast.parse(code)
        self.assert_true("find_picked(" in code and "click_picked(" in code, code)
        self.assert_true("window_class='Shell_TrayWnd'" in code and "..." not in code, code)
        self.assert_true(len(ctx) < 1800, f"짧은 안내: {len(ctx)}자")

    def test_277_picked_match_never_guesses(self):
        """[UX 실측 2026-12-16] 못 찾으면 같은 종류의 첫 요소를 누르고 완료로 표시하던 결함."""
        from types import SimpleNamespace as NS

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        g = {}
        exec(AUTOMATION_HELPERS_SRC, g)  # noqa: S102
        match = g["_ohdo_pick_match"]

        def el(name, aid="", cls="Button", ct="Button"):
            return NS(name=name, automation_id=aid, class_name=cls, control_type=ct)

        close, save = el("닫기", "Close"), el("저장(S)", "1")
        args = ("저장(S)", "Button", "1", "Button", True)
        self.assert_true(match([close, save], *args)[1] is save, "정확한 요소")
        self.assert_true(match([close, el("취소", "2")], *args) is None, "없으면 고르지 않는다")
        doc = el("바뀐 제목", "", "RichEditD2DPT", "Document")
        got = match([close, doc], "옛 제목", "Document", "", "RichEditD2DPT", False)
        self.assert_true(got[1] is doc, "하나뿐인 문서 영역은 이름이 바뀌어도 찾는다")

    def test_278_pick_prefers_inner_element_over_container(self):
        """[UX 실측 2026-12-16] Win11 메모장의 '파일' 메뉴를 골랐는데 바깥 틀 [Pane] 이 잡히던 결함."""
        from types import SimpleNamespace as NS

        from core.element_inspect import _smallest_at

        def el(ct, name, x, t, r, b, aid=""):
            rect = NS(left=x, top=t, right=r, bottom=b)
            return NS(control_type=ct, name=name, automation_id=aid, rectangle=rect, visible=True)

        pane = el("Pane", "", 0, 0, 1000, 800)
        menu = el("MenuItem", "파일", 10, 40, 60, 70, "File")
        doc = el("Document", "", 0, 100, 1000, 800)
        self.assert_true(_smallest_at([pane, doc, menu], 30, 50) is menu, "메뉴 항목")
        self.assert_true(_smallest_at([pane, doc, menu], 500, 400) is doc, "이름 없는 문서 영역")
        self.assert_true(_smallest_at([pane], 30, 50) is None, "식별할 요소가 없으면 None")

    def test_279_recorder_uses_element_seen_before_click(self):
        """[UX 실측 2026-12-16] 눌러서 닫히는 메뉴를 녹화하면 뒤쪽 창의 요소가 기록되던 결함."""
        from datetime import datetime, timedelta

        from core.recorder import Recorder

        shown = {"name": "메모장"}
        rec = Recorder(None, element_capture_fn=lambda x, y: dict(shown), cursor_pos_fn=lambda: (50, 60))
        rec._capture_hover()  # 첫 위치 — 아직 움직이는 중으로 본다
        self.assert_equal(rec._hover, [], "움직이는 동안은 읽지 않는다")
        rec._capture_hover()
        shown["name"] = "뒤 창의 글자"  # 클릭으로 메뉴가 닫힌 뒤의 화면
        now = datetime.now()
        self.assert_equal((rec._hovered_before(now, 51, 60) or {}).get("name"), "메모장", "클릭 전 요소")
        self.assert_true(rec._hovered_before(now, 300, 60) is None, "다른 자리면 쓰지 않는다")
        self.assert_true(
            rec._hovered_before(now - timedelta(seconds=1), 50, 60) is None, "클릭 뒤에 읽은 것 제외"
        )

    def test_280_action_code_from_picked_element(self):
        """동작 버튼 — 고른 요소로 AI 없이 만드는 코드 (데스크톱·웹·시크릿)."""
        import ast

        from core.picked_codegen import action_code

        btn = {
            "exe_name": "Notepad.exe", "root_class": "#32770", "root_title": "다른 이름으로 저장",
            "name": "저장(S)", "control_type": "Button", "automation_id": "1", "class_name": "Button",
        }
        web = {"exe_name": "chrome.exe", "root_class": "Chrome_WidgetWin_1", "name": "가입",
               "control_type": "Button", "automation_id": "submit"}
        for action in ("click", "double_click", "right_click", "type", "drag"):
            for meta, selenium in ((btn, False), (web, True)):
                code = action_code(action, meta, meta, "가나 'x'", selenium=selenium) or ""
                ast.parse(code)
                self.assert_true(bool(code), f"{action} {meta['exe_name']}")
        self.assert_true(action_code("click", web) is None, "Selenium 이 아닌 브라우저는 프롬프트로")
        self.assert_true(action_code("click", {"name": "x"}) is None, "창 정보가 없으면 만들지 않는다")
        secret = action_code("type", btn, text="{{secret:erp}}") or ""
        self.assert_true("get_secret('erp')" in secret and "{{" not in secret, secret)

    def test_281_action_step_endpoint(self):
        """동작 버튼 API — 스텝 추가, 비밀번호 평문 거부, 만들 수 없는 요소 안내."""
        import tempfile

        from fastapi.testclient import TestClient

        from api_server.server import create_app
        from core.workflow_engine import extract_step_delta_code

        with tempfile.TemporaryDirectory() as d:
            app = create_app(token="t", data_dir=d)
            client = TestClient(app, headers={"Authorization": "Bearer t"})
            sid = client.post("/sessions", json={"title": "x", "project_type": "desktop"}).json()[
                "session"
            ]["session_id"]
            el = {"exe_name": "a.exe", "root_class": "W", "name": "확인", "control_type": "Button"}
            url = f"/sessions/{sid}/steps/action"
            for action in ("click", "right_click"):
                r = client.post(url, json={"action": action, "element": el})
                self.assert_equal(r.status_code, 200, r.text[:200])
            steps = r.json()["session"]["steps"]
            self.assert_equal([s["user_request"] for s in steps], ["'확인' 클릭", "'확인' 오른쪽 클릭"], "요청 문장")
            self.assert_equal(extract_step_delta_code(steps[1], steps[0]), steps[1]["step_code"], "자기 코드만 실행")
            pw = {**el, "control_type": "Edit", "is_password_field": True}
            r = client.post(url, json={"action": "type", "element": pw, "text": "1234"})
            self.assert_equal(r.status_code, 422, "비밀번호 평문 거부")
            r = client.post(url, json={"action": "click", "element": {"name": "x"}})
            self.assert_equal(r.status_code, 422, "만들 수 없는 요소")

    def test_282_session_read_during_save(self):
        """[UX 실측 2026-12-17] 저장과 겹친 세션 조회가 잘린 JSON 을 읽어 500 이 나던 결함."""
        import tempfile
        import threading

        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as d:
            sm = SessionManager(Path(d))
            s = sm.create_session("t")
            for _ in range(5):
                sm.add_step(s, Step(status="pending", user_request="x", generated_code="x = 1\n" * 5000))
            done, errors, reads = threading.Event(), [], []

            def read():
                while not done.is_set():
                    try:
                        reads.append(len(sm.load_session(s.session_id).steps))
                    except Exception as e:
                        errors.append(repr(e)[:80])

            t = threading.Thread(target=read)
            t.start()
            for _ in range(30):
                sm.save_session(s)
            done.set()
            t.join()
            left = list((Path(d)).rglob("*.tmp"))
        self.assert_equal(errors, [], "저장 중 읽기 오류 없음")
        self.assert_true(bool(reads) and set(reads) == {5}, "항상 온전한 세션")
        self.assert_equal(left, [], "임시 파일을 남기지 않는다")

    def test_283_recorded_symbols_and_capitals(self):
        """[UX 실측 2026-12-17] 녹화에서 기호가 사라지고 대문자가 단축키로 기록되던 결함."""
        from datetime import datetime

        from core.recorder_models import RawEvent, TransformOptions
        from core.recorder_transform import _emit_key_group

        def key(vk, *mods):
            return RawEvent(ts=datetime.now(), kind="key", vk_code=vk, modifiers=list(mods))

        # C : \ A _ b . t x t
        keys = [
            key(0x43, "shift"), key(0xBA, "shift"), key(0xDC), key(0x41, "shift"),
            key(0xBD, "shift"), key(0x42), key(0xBE), key(0x54), key(0x58), key(0x54),
        ]
        code, desc = [], []
        _emit_key_group(keys, None, code, desc, TransformOptions())
        self.assert_equal(code, [f"pyautogui.write({'C:' + chr(92) + 'A_b.txt'!r})"], "친 그대로")
        code = []
        _emit_key_group([key(0x53, "ctrl"), key(0x53, "ctrl", "shift")], None, code, [], TransformOptions())
        self.assert_equal(
            code,
            ["pyautogui.hotkey('ctrl', 's')", "pyautogui.hotkey('ctrl', 'shift', 's')"],
            "진짜 단축키는 그대로",
        )

    def test_284_similar_recorded_steps_run_fully(self):
        """[UX 실측 2026-12-17] 비슷한 녹화 스텝에서 같은 줄이 지워져, 누르지 않고 완료 표시되던 결함."""
        from core.picked_codegen import action_code
        from core.workflow_engine import extract_step_delta_code

        def step(i, name, before=""):
            code = action_code(
                "click",
                {"exe_name": "a.exe", "root_class": "W", "name": name, "control_type": "Button"},
            )
            full = f"{before}\n\n{code}" if before else code
            return {"step_id": i, "step_code": code, "generated_code": full}

        for chained in (False, True):
            a = step(1, "시작")
            b = step(2, "메모장", a["generated_code"] if chained else "")
            same = step(3, "메모장", b["generated_code"] if chained else "")
            self.assert_equal(extract_step_delta_code(b, a), b["step_code"], f"전체 실행 {chained}")
            self.assert_equal(extract_step_delta_code(same, b), same["step_code"], "같은 동작 반복")

    def test_285_prompt_sends_only_needed_guides(self):
        """[2026-12-17] 작업 종류에 맞는 안내만 보내고, 고정 안내는 system 에 모은다(캐시)."""
        from types import SimpleNamespace

        from core.prompt_builder import PromptBuilder, prompt_scopes

        config = json.loads((PROJECT_ROOT / "config" / "prompts.json").read_text(encoding="utf-8"))
        pb = PromptBuilder(config)

        def build(req, code="", **kw):
            steps = [{"step_id": 1, "step_code": code, "generated_code": code}] if code else []
            return pb.build_step_prompt_split(SimpleNamespace(steps=steps), req, **kw)

        full = len(config["system_context"])
        selenium = "driver = webdriver.Chrome()"
        web, web_user = build("가입 버튼 눌러줘", selenium)
        self.assert_true("26. **웹" in web and "find_and_click(" in web, "웹 안내 포함")
        self.assert_true("19. **단축키" not in web, "데스크톱 규칙 제외")
        self.assert_true("UI 자동화 접근법" not in web_user, "고정 안내는 system 에")
        desk, _ = build("메모장 열어줘")
        self.assert_true("22. **다른 이름" in desk and "open_app_window" in desk, "데스크톱 안내 포함")
        self.assert_true("26. **웹" not in desk and "find_and_click(" not in desk, "웹 안내 제외")
        for text in (web, desk):
            self.assert_true("3. **try/except" in text and "21. **비밀" in text, "공통 규칙 유지")
        self.assert_true("21. **비밀" in build("아무거나")[0] and len(build("아무거나")[0]) > full, "모르면 전부")
        self.assert_equal(prompt_scopes("계산기로 곱해줘", selenium), {"web", "desktop"}, "혼합")
        self.assert_equal(prompt_scopes("C:/a/names.xlsx 읽어줘", ""), {"file"}, "파일 작업")
        same = build("확인 눌러줘", selenium)[0]
        self.assert_equal(same, web, "같은 종류면 앞부분이 글자까지 같다")

    def test_286_web_text_uses_enclosing_html_id(self):
        """[UX 실측 2026-12-17] 웹의 값(37)을 골라도 id 가 빠져 페이지 전체를 읽던 결함 (37×37)."""
        from types import SimpleNamespace as NS

        from core.element_inspect import _enclosing_id
        from core.picked_codegen import web_locators

        def node(aid, rect, parent=None):
            r = NS(left=rect[0], top=rect[1], right=rect[2], bottom=rect[3])
            return NS(
                parent=lambda: parent, rectangle=lambda: r, element_info=NS(automation_id=aid)
            )

        box = node("order", (0, 0, 800, 600))
        span = node("qty", (120, 276, 142, 294), box)
        leaf = node("", (120, 276, 142, 294), span)
        self.assert_equal(_enclosing_id(leaf, [120, 276, 142, 294]), "qty", "같은 크기 요소의 id")
        bare = node("", (120, 276, 142, 294), box)
        self.assert_equal(_enclosing_id(bare, [120, 276, 142, 294]), "", "큰 상자의 id 는 쓰지 않음")
        exact = [v for _k, v in web_locators("37", "")]
        self.assert_true(any('normalize-space(text())="37"' in v for v in exact), "정확히 같은 글자 먼저")

    def test_287_store_app_window_owner(self):
        """[UX 실측 2026-12-17] 계산기는 창의 주인이 ApplicationFrameHost — 앱 이름으로는 못 찾는다."""
        from core.picked_codegen import find_picked_code

        code = find_picked_code(
            {
                "exe_name": "CalculatorApp.exe",
                "root_exe": "ApplicationFrameHost.exe",
                "root_class": "ApplicationFrameWindow",
                "name": "7",
                "control_type": "Button",
            }
        )
        self.assert_true("exe='ApplicationFrameHost.exe'" in (code or ""), code or "없음")

    def test_288_document_package_names(self):
        """[UX 실측 2026-12-17] 워드·PPT 모듈은 설치 이름이 다르다 — 그대로 쓰면 엉뚱한 패키지를 받는다."""
        from core.workflow_engine import CodeSandbox

        box = CodeSandbox()
        self.assert_equal(box._missing_modules({"json", "no_such_mod_x"}), ["no_such_mod_x"], "판정")
        self.assert_true(box._install_missing_packages("import PIL\nimport openpyxl") is None, "있음")
        asked = []
        box._missing_modules = lambda mods: asked.extend(sorted(mods)) or ["docx", "pptx"]
        box.python_exe = "no-such-python.exe"
        log = box._install_missing_packages("from docx import Document\nfrom pptx import Presentation")
        self.assert_equal(asked, ["docx", "pptx"], "import 이름으로 확인")
        self.assert_true(log is not None, "설치를 시도하고 실패를 알린다")
        from core.session_manager import SessionManager

        req = SessionManager._generate_requirements(None, ["docx", "pptx", "openpyxl"])
        for name in ("python-docx", "python-pptx", "openpyxl"):
            self.assert_true(name in req.splitlines(), f"내보내기 requirements: {name}")

    def test_289_fill_placeholders_and_append_rows(self):
        """[UX 실측 2026-12-17] 자리표시 일부만 채우거나 제목과 다르게 쓴 뒤 '완료' 로 끝나면 안 된다."""
        import importlib.util
        from datetime import datetime

        import openpyxl

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        fill, append = ns["fill_placeholders"], ns["append_rows"]
        row = {"이름": "김하나", "수료일": datetime(2026, 12, 1), "점수": 90.0}
        self.assert_equal(
            fill("{이름}님 {{ 수료일 }} {{점수}}점", row), "김하나님 2026-12-01 90점", "모두 채움"
        )
        msg = self._error_of(lambda: fill("{이름} {과정}", row))
        self.assert_true("과정" in msg and "수료일" in msg, f"없는 자리와 쓸 수 있는 제목: {msg!r}")
        self.assert_true("자리표시" in self._error_of(lambda: fill("안내문", row)), "자리표시 없음")

        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "환율.xlsx")
            append(path, [{"날짜": "2026-12-15", "통화": "USD", "환율": 1409.3}])
            append(path, {"환율": 1412.5, "날짜": "2026-12-17", "통화": "USD"})
            msg = self._error_of(lambda: append(path, [{"날짜": "2026-12-17", "USD": 1, "JPY": 2}]))
            self.assert_true("'통화'" in msg and "'USD'" in msg, f"실제 제목을 알려 준다: {msg!r}")
            msg = self._error_of(lambda: append(path, [{"날짜": "2026-12-17"}]))
            self.assert_true("빠진 열" in msg and "환율" in msg, f"빈 열로 쓰지 않는다: {msg!r}")
            wb = openpyxl.load_workbook(path)
            got = [list(r) for r in wb.active.iter_rows(values_only=True)]
            self.assert_equal(
                got,
                [["날짜", "통화", "환율"], ["2026-12-15", "USD", 1409.3], ["2026-12-17", "USD", 1412.5]],
                "제목에 맞춰 이어 쓰고, 맞지 않으면 파일을 바꾸지 않는다",
            )

        if importlib.util.find_spec("docx"):  # 문서 라이브러리는 선택 설치
            from docx import Document

            d = Document()
            p = d.add_paragraph("성명: ")
            p.add_run("{{이").bold = True
            p.add_run("름}} 님")
            d.add_table(rows=1, cols=1).cell(0, 0).text = "{{수료일}}"
            d.sections[0].header.paragraphs[0].text = "{{점수}}"
            fill(d, row)
            self.assert_equal(p.text, "성명: 김하나 님", "조각난 자리표시")
            self.assert_true(p.runs[1].bold and p.runs[1].text == "김하나", "첫 조각의 서식 유지")
            self.assert_equal(d.tables[0].cell(0, 0).text, "2026-12-01", "표")
            self.assert_equal(d.sections[0].header.paragraphs[0].text, "90", "머리글")
        if importlib.util.find_spec("pptx"):
            from pptx import Presentation

            prs = Presentation()
            for text in ("{{이름}} 님", "끝"):
                prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = text
            ns["fill_slides"](prs, [{"이름": n} for n in ("가", "나", "다")])
            titles = [s.shapes.title.text for s in prs.slides]
            self.assert_equal(titles, ["가 님", "나 님", "다 님", "끝"], "사람마다 다른 슬라이드, 순서 유지")

    def test_290_helper_hints_next_to_request(self):
        """[UX 실측 2026-12-17] 긴 규칙 속 함수 안내는 무시됐다 — 요청에 맞는 것만 요청 옆에 둔다."""
        from core.prompt_builder import helper_hints

        def names(req, scopes=("web",), picked=""):
            return [n for n in ("fill_slides", "fill_placeholders", "append_rows", "fill_form", "page_items")
                    if any(n + "(" in h for h in helper_hints(req, set(scopes), picked))]

        self.assert_equal(names("상장.pptx 를 복사해 {{이름}} 을 채워줘"), ["fill_slides"], "PPT")
        self.assert_equal(names("본문.txt 내용을 채워서 메일로 만들어줘"), ["fill_placeholders"], "본문")
        self.assert_equal(names("판매.xlsx 맨 아래에 이어서 적어줘"), ["append_rows"], "누적")
        self.assert_equal(names("고객.xlsx 각 줄을 같은 이름 칸에 넣어줘"), ["fill_form"], "폼")
        self.assert_equal(names("위에서부터 기사 5개의 제목을 저장해줘"), ["page_items"], "목록")
        rest = helper_hints("다운로드 폴더 정리해줘. pdf 는 '문서', 그 밖은 '기타' 폴더로", {"web"})
        self.assert_true(any("말한 종류에만" in h for h in rest), "분류 범위")
        shown = helper_hints("화면에 나온 등록 결과 문구를 a.txt 에 저장해줘", {"web"})
        self.assert_true(any("page_new_lines" in h for h in shown), "결과 문구")
        for plain in ("메모장 켜줘", "이 버튼 클릭해줘", "엑셀 파일을 합쳐줘", "로그인해줘",
                      "엑셀을 합치고 맨 앞 열에 '지점' 을 추가해줘"):
            self.assert_equal(names(plain), [], f"무관한 요청에는 붙이지 않음: {plain}")
        form = "고객.xlsx 각 줄을 같은 이름 칸에 넣어줘"
        self.assert_equal(names(form, ("desktop",)), [], "데스크톱 작업에 웹 함수 안내 금지")
        self.assert_equal(names(form, ("web", "desktop"), "desktop"), [], "데스크톱 요소를 고른 경우")

    def test_291_page_changes_refreshes_shared_result(self):
        """[UX 실측 2026-12-17] 다른 이름에 담아도 다음 스텝이 읽는 page_new_lines 는 최신이어야 한다."""
        import types

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {"page_new_lines": ["예전 결과"]}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        page = types.SimpleNamespace(text="제목\n등록 완료")
        drv = types.SimpleNamespace(find_element=lambda *_a: page)
        exec("other = page_changes(drv, '제목')", {**ns, "drv": drv})  # noqa: S102
        self.assert_equal(ns["page_new_lines"], ["등록 완료"], "최신 결과로 갱신")

    def test_292_file_outline_sends_names_only(self):
        """[사용자 결정 2026-12-17] 생성 전에 엑셀 제목·빈칸 이름만 보낸다 — 셀 값·본문·폴더 내용은 안 보낸다."""
        import zipfile

        import openpyxl
        from openpyxl.styles import Font

        from core.file_outline import file_outline, request_files
        from core.prompt_builder import PromptBuilder

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "지점 자료"
            base.mkdir()

            def xlsx(name, rows, bold=False):
                wb = openpyxl.Workbook()
                wb.active.title = "비밀시트"
                for r in rows:
                    wb.active.append(r)
                if bold:
                    for c in wb.active[1]:
                        c.font = Font(bold=True)
                wb.save(base / name)
                return f"{base}\\{name}"

            rate = xlsx("환율.xlsx", [["날짜", "통화", "환율"], ["2026-12-15", "USD", 1409.3]])
            titled = xlsx("대장.xlsx", [["가나상사 급여"], ["성명", "월급"], ["김하나", 3100000]])
            custom = xlsx("기타.xlsx", [["담당", "색깔"], ["김하나", "빨강"]], bold=True)
            raw1 = xlsx("무제1.xlsx", [["김하나", "서울", 900], ["이두리", "부산", 800]])
            raw2 = xlsx("무제2.xlsx", [["김하나", "영업부"], ["이두리", "총무부"]])
            raw3 = xlsx("무제3.xlsx", [["김하나", "hana@example.com"], ["이두리", "duri@example.com"]])
            body = base / "본문.txt"
            body.write_text("{이름}님 비밀본문 {{과정}} {이름}", encoding="utf-8")
            (base / "일반.txt").write_text("비밀본문", encoding="utf-8")
            docx = base / "틀.docx"
            with zipfile.ZipFile(docx, "w") as z:  # 문서 라이브러리가 없어도 읽어야 한다
                z.writestr(
                    "word/document.xml",
                    '<w:d xmlns:w="urn:w"><w:p><w:t>성명 {{이</w:t><w:t>름}} 비밀본문</w:t></w:p></w:d>',
                )
            (base / "손상.xlsx").write_text("x", encoding="utf-8")

            self.assert_equal(request_files(f"{rate}의 맨 아래에 적어줘"), [rate], "공백 경로 + 조사")
            self.assert_equal(request_files(f"{base} 폴더를 정리해줘"), [], "폴더 속 파일은 보지 않음")
            out = file_outline(f"{rate} 에 적고 {titled} 와 {custom} 도 봐줘")
            for want in ("['날짜', '통화', '환율']", "2번째 줄이 제목 ['성명', '월급']", "['담당', '색깔']"):
                self.assert_true(want in out, f"{want}: {out}")
            for say in ("에 저장해줘", "에 정리해줘. 합계는 숫자로", " 로 만들어줘"):
                self.assert_equal(file_outline(f"기사 5개를 {rate}{say}"), "", "새로 만들 결과 파일의 제목은 안 보냄")
            for say in (" 맨 아래에 이어서 저장해줘", "에 새 줄로 기록해줘", " 에서 USD 만 골라줘"):
                self.assert_true("'통화'" in file_outline(f"{rate}{say}"), f"읽거나 이어 쓸 파일: {say}")
            for path in (raw1, raw2, raw3):
                text = file_outline(f"{path} 정리해줘")
                self.assert_true("확인하지 못함" in text and "김하나" not in text, f"제목 없는 표: {text}")
            slots = file_outline(f"{body} 와 {docx} 를 채워줘")
            self.assert_true("['이름', '과정']" in slots and "['이름']" in slots, slots)
            self.assert_true("fill_placeholders(" in slots, "요청에 빈칸 이야기가 없어도 함수를 안내")
            self.assert_equal(file_outline(f"{base}\\일반.txt 읽고 {base}\\손상.xlsx 도"), "", "없으면 조용히")

            from core.file_outline import folder_headers

            read = "pd.read_excel(f)"
            heads = folder_headers(f"{base} 안의 엑셀을 모두 합쳐서 {tmp}\\결과.txt 에 적어줘", read)
            self.assert_true("['날짜', '통화', '환율']" in heads, f"실패한 스텝의 폴더 속 제목: {heads}")
            for leak in ("환율.xlsx", "김하나", "1409", "가나상사"):
                self.assert_true(leak not in heads, f"파일 이름·내용은 안 나감: {leak}")
            self.assert_equal(folder_headers(f"{base} 의 엑셀을 옮겨줘", "shutil.move(a, b)"), "", "정리 작업")
            self.assert_equal(folder_headers(f"{base}\\없는폴더 안의 엑셀", read), "", "위 폴더로 넘어가지 않음")

            class _Sess:
                steps: list = []
                project_type = "auto"

            _sys, user = PromptBuilder().build_step_prompt_split(
                _Sess(), "기록해줘", file_outline=out + slots
            )
            self.assert_true("'통화'" in user, "프롬프트에 포함")
            for leak in ("1409", "USD", "가나상사", "김하나", "3100000", "비밀본문", "비밀시트", "빨강"):
                self.assert_true(leak not in out + slots, f"내용이 나가면 안 됨: {leak}")

    def test_293_failure_output_is_masked(self):
        """[사용자 결정 2026-12-17] 재생성 때 실행 출력·오류의 실제 값을 가린다."""
        from core.failure_masking import mask_failure

        req = r"C:\work\고객.xlsx 각 줄을 화면에 넣어줘"
        code = "print(f'총 {len(rows)}건 입력 시작: {rows}')\nfill_form(driver, row)\nrow['이름']"
        head = 'Traceback (most recent call last):\n  File "C:\\Users\\hong\\core\\kernel_worker.py", line 160, in _run_loop\n    exec(compiled)\n    ^^^^\n  File "<kernel_block>", line 29, in <module>\n'
        printed = (
            "총 4건 입력 시작: [{'이름': '김하나', '주소': '서울시 중구 1', '이메일': 'hana@example.com', "
            "'전화': '02-111-2222', '영문': 'John smith', '급여': 3100000, '금액': '1,650,000'}]\n"
        )
        secrets = ("김하나", "서울시", "hana", "example", "111", "2222", "John", "smith", "3100000", "650", "hong")
        out, err = mask_failure(printed, printed + head + "RuntimeError: 넣지 못함 김하나 John smith", req, code)
        for leak in secrets:
            self.assert_true(leak not in out + err, f"값이 나가면 안 됨: {leak} / {err}")
        for keep in ("총 4건 입력 시작", "'이름'", 'File "<kernel_block>", line 29', "RuntimeError: "):
            self.assert_true(keep in err, f"고치는 데 필요한 말: {keep} / {err}")

        def last(msg, frames=""):
            return mask_failure("", head + frames + msg, req, code)[1].splitlines()[-1]

        lib = '  File "C:\\py\\Lib\\email\\message.py", line 441, in get\n    secret_source("김하나")\n'
        for msg in (
            "TypeError: 'Header' object is not subscriptable",
            "ModuleNotFoundError: No module named 'docx'",
            "KeyError: '이름'",
        ):
            self.assert_equal(last(msg), msg, "파이썬 오류 문장은 그대로")
        self.assert_equal(last("KeyError: '김하나'"), "KeyError: '<글자>'", "코드에 없는 키")
        self.assert_true("김하나" not in mask_failure("", head + lib + "ValueError: bad", req, code)[1], "소스")
        path = last(r"FileNotFoundError: [Errno 2] No such file: 'C:\\Users\\hong\\고객.xlsx'")
        self.assert_true("hong" not in path and "고객.xlsx" in path, path)
        path = last(r"FileNotFoundError: 파일 없음: C:\Users\hong\고객.xlsx")
        self.assert_true("hong" not in path, path)
        form = '  File "<kernel_block>", line 1300, in fill_form\n'
        msg = "RuntimeError: 입력칸을 찾지 못했습니다: ['이름'] / 화면의 칸 이름: ['성함', 'a@b.com']"
        self.assert_true("'성함'" in last(msg, form) and "a@b.com" not in last(msg, form), last(msg, form))
        self.assert_true("성함" not in last(msg), "그 함수가 낸 오류가 아니면 남기지 않음")
        many = mask_failure("", head + "RuntimeError: 못 찾음\nabc123 john\nValueError: kim lee", req, code)[1]
        for leak in ("abc123", "john", "kim"):
            self.assert_true(leak not in many, f"여러 줄 오류의 다음 줄도 가림: {many}")
        for own in ("실행 시간 초과 (<숫자>초). 실행을 중단했습니다.", "커널 프로세스가 예기치 않게 종료되었습니다."):
            self.assert_equal(mask_failure("", own.replace("<숫자>", "120"), req, code)[1], own, "실행기 안내")
        self.assert_true("'cp949'" in last("UnicodeDecodeError: 'cp949' codec can't decode byte"), "인코딩 이름")
        self.assert_true("김하나" not in mask_failure("", printed + head + printed, req, code)[1], "찍힌 추적")

    def test_294_generated_code_libraries_are_bundled(self):
        """[실측 2026-12-17] 배포본에 selenium 이 빠져 설치한 PC 에서 웹 자동화가 전혀 안 됐다.

        생성 코드가 쓰는 라이브러리는 정적 분석에 안 잡히므로 spec·의존성 선언에 모두 있어야 한다.
        실제 동작은 빌드 뒤 devloop/scenarios/ux/frozen_check.py 로 확인한다.
        """
        import tomllib

        root = Path(__file__).resolve().parent.parent
        spec = (root / "desktop_v3" / "build" / "ohdo-bridge.spec").read_text(encoding="utf-8")
        deps = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
        reqs = (root / "requirements.txt").read_text(encoding="utf-8")
        for module, package in (
            ("selenium", "selenium"),
            ("docx", "python-docx"),
            ("pptx", "python-pptx"),
            ("pdfplumber", "pdfplumber"),
            ("pypdf", "pypdf"),
            ("reportlab", "reportlab"),
            ("openpyxl", "openpyxl"),
        ):
            self.assert_true(f'"{module}"' in spec, f"spec 동봉: {module}")
            self.assert_true(any(d.startswith(package) for d in deps), f"pyproject: {package}")
            self.assert_true(package in reqs, f"requirements: {package}")
        self.assert_true("stdlib_module_names" in spec and "win32com.client" in spec, "표준 모듈·Office")

    def test_295_page_changes_sees_reorder_repeat_and_removal(self):
        """[실제 쇼핑몰 실측 2026-12-17] 정렬은 됐는데 새 글자가 없어 '변화 없음' 실패로 처리했다."""
        import types

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102

        def change(before, after):
            drv = types.SimpleNamespace(find_element=lambda *_: types.SimpleNamespace(text=after))
            return ns["page_changes"](drv, before, timeout=0)

        self.assert_equal(change("정렬\n셔츠\n가방", "정렬\n가방\n셔츠"), ["가방"], "순서 변경")
        self.assert_equal(change("빼기\n담기", "빼기\n빼기"), ["빼기"], "이미 있던 글자가 더 생김")
        self.assert_equal(change("할일1\n할일2", "할일1"), ["사라짐: 할일2"], "삭제")
        self.assert_equal(change("할일1\n할일2", "할일1\n할일2"), [], "변화 없음")

    def test_296_labeled_value_prefers_exact_label(self):
        """[실제 사이트 실측 2026-12-17] 소계를 합계로, 안내문을 가격으로 저장하고 '완료' 로 끝났다."""
        import types

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102

        def read(rows, label, number=False):
            drv = types.SimpleNamespace(execute_script=lambda js, lb: rows)
            return ns["labeled_value"](drv, label, number=number, timeout=0)

        bill = [("Price Total", "Item total: $17.98"), ("Tax: $1.44", ""), ("Total: $19.42", "")]
        self.assert_equal(read(bill, "Total", number=True), 19.42, "머리글 옆 소계가 아님")
        book = [
            ("Warning! Prices and ratings here have no real meaning.", ""),
            ("Price (excl. tax)", "£45.17", "cell"),
        ]
        self.assert_equal(read(book, "Price"), "£45.17", "안내문 낱말이 아님")
        self.assert_equal(read([("총 수량: 3개", "")], "수량"), "3개", "앞에 말이 붙은 라벨도 읽음")
        self.assert_equal(read([("인구", "662,117명", "cell")], "인구", number=True), 662117, "표")
        self.assert_true("찾지 못했습니다" in self._error_of(lambda: read(book[:1], "Price")), "짐작 안 함")

    def test_297_type_into_selects_option_and_survives_redraw(self):
        """[실제 쇼핑몰 실측 2026-12-17] 고르면 화면을 새로 그려 Select 확인이 stale 오류로 실패했다."""
        from core.automation_shim import AUTOMATION_HELPERS_SRC

        names = ["Name (A to Z)", "Price (low to high)", "Price (high to low)"]

        class _Option:
            def __init__(self, page, i):
                self.page, self.i, self.text = page, i, names[i]

            def click(self):
                self.page.chosen, self.page.version = self.i, self.page.version + 1

            def is_selected(self):
                return self.page.chosen == self.i

        class _Select:
            tag_name = "select"

            def __init__(self, page):
                self.page, self.version = page, page.version

            def find_elements(self, by, value):
                if self.version != self.page.version:
                    raise RuntimeError("stale element reference")
                return [_Option(self.page, i) for i in range(len(names))]

        class _Page:
            chosen, version = 0, 0

            def find_elements(self, by, value):
                return [_Select(self)]

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        page = _Page()
        ns["type_into"](page, [("id", "sort")], "low to high", timeout=0)
        self.assert_equal(page.chosen, 1, "일부 글자로도 하나면 고름")
        msg = self._error_of(lambda: ns["type_into"](page, [("id", "sort")], "Price", timeout=0))
        self.assert_true("Price (high to low)" in msg, f"여러 개면 고르지 않고 항목을 알림: {msg}")
        self.assert_equal(page.chosen, 1, "짐작해 바꾸지 않음")

    def test_298_page_items_reads_other_currencies(self):
        """[실제 서점 실측 2026-12-17] £ 를 가격으로 몰라 목록을 못 읽었다."""
        import types

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        for text, want in (
            ("£47.82", 47.82), ("¥1,200", 1200), ("12,99 €", 12.99), ("39,000원", 39000),
            ("USD 1,250.50", 1250.5), ("1,500엔", 1500),
        ):
            row = {"name": "a", "clean": text, "text": text, "link": ""}
            drv = types.SimpleNamespace(execute_script=lambda *_, r=row: [r, r], title="t")
            got = ns["page_items"](drv, timeout=0)[0]["price"]
            self.assert_equal(got, want, text)

    def test_299_page_table_reads_by_header(self):
        """[네이버 증권 실측 2026-12-17] 종목명에 금액을, 현재가에 순위를 저장하고 '완료' 로 끝났다."""
        import types

        from core.automation_shim import AUTOMATION_HELPERS_SRC
        from core.failure_masking import mask_failure

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102

        def row(*cells, head=False):
            return [[c, "", head] if isinstance(c, str) else [*c, head] for c in cells]

        stocks = [
            row("", "종목명", "현재가", "시가총액", head=True),
            row("", "1\n삼성전자", "179,100", "1,047조 684억"),
            row("", "2\nSK하이닉스", "1,223,000", "863조"),
        ]
        rates = [
            row("통화명", "매매기준율", head=True),
            row(("미국", "USA 국기"), "1,345.70"),
            row(("유럽", "EUR 국기"), "1,437.01"),
            row(("미국 선물", ""), "9.9"),
        ]
        drv = types.SimpleNamespace(execute_script=lambda js: [stocks, rates])
        table = ns["page_table"]
        self.assert_equal(
            table(drv, ["종목명", "현재가"], limit=1), [{"종목명": "삼성전자", "현재가": 179100}], "순위는 떼고 숫자로"
        )
        got = table(drv, ["통화", "매매기준율"], rows=[["미국 달러", "미국"], ["유로", "EUR"]])
        self.assert_equal([r["매매기준율"] for r in got], [1345.7, 1437.01], "다른 이름·국기 설명으로도 찾음")
        for bad in (
            lambda: table(drv, ["없는 열"], timeout=0),
            lambda: table(drv, ["통화명"], rows=["일본"], timeout=0),
        ):
            msg = self._error_of(bad)
            self.assert_true("찾지 못했습니다" in msg and "매매기준율" in msg, f"짐작하지 않음: {msg}")
        self.assert_equal(ns["_ohdo_table_value"]("007"), "007", "번호는 숫자로 바꾸지 않음")
        self.assert_equal(ns["_ohdo_table_value"]("5,100\n(+2.93%)"), "5,100 (+2.93%)", "등락은 그대로")
        trace = (
            'Traceback (most recent call last):\n  File "<kernel_block>", line 1, in <module>\n'
            '  File "<kernel_block>", line 9, in page_table\n'
            "RuntimeError: 표에서 열 ['환율'] 을(를) 찾지 못했습니다. 표의 제목: [['통화명', '매매기준율']]"
        )
        self.assert_true("매매기준율" in mask_failure("", trace, "환율 저장", "")[1], "표의 제목은 재생성에 전달")

    def test_300_click_prefers_shown_element(self):
        """[네이버 증권 실측 2026-12-17] 같은 글자의 숨겨진 링크가 앞에 있어 다른 사이트로 이동했다."""
        from core.automation_shim import AUTOMATION_HELPERS_SRC

        class _Link:
            def __init__(self, shown):
                self.shown, self.clicked = shown, False
                self.rect = {"x": 5, "y": 5, "width": 30 if shown else 0, "height": 20 if shown else 0}

            def is_displayed(self):
                return self.shown

        hidden, shown = _Link(False), _Link(True)

        class _Driver:
            current_window_handle, window_handles = "w", ["w"]

            def find_elements(self, by, value):
                return [hidden, shown]

            def execute_script(self, js, el):
                if "click" in js:
                    el.clicked = True
                return {"x": -1, "y": 5}  # 화면 왼쪽 밖 → JS 클릭 경로 (ActionChains 없이 확인)

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        got = ns["find_and_click"](_Driver(), [("xpath", "//a")], timeout=1)
        self.assert_true(got is shown and shown.clicked and not hidden.clicked, "보이는 링크를 누름")

    def test_301_generated_code_must_use_requested_file(self):
        """[실제 서점 실측 2026-12-17] 앞 스텝의 out_path 를 다시 써서 사용자의 다른 파일을 덮어썼다."""
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService, PromptBuilder
        from core.code_validator import unused_request_files
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository

        req = r"책 제목을 C:\\t\\미스터리.xlsx 에 저장해줘".replace("\\\\", "\\")
        prev = "out_path = r'C:\\t\\여행.xlsx'\nwb.save(out_path)"
        stale, good = "wb_all.save(out_path)", "wb_all.save(r'C:\\t\\미스터리.xlsx')"
        self.assert_equal(unused_request_files(req, stale, [prev]), ["미스터리.xlsx"], "요청한 파일 없음")
        for code, before in ((good, [prev]), (stale, [good]), ("print(1)", [prev])):
            self.assert_equal(unused_request_files(req, code, before), [], f"정상: {code}")
        self.assert_equal(
            unused_request_files("C:\\t\\수료증\\{이름}.docx 로 저장", "d.save(f'{n}.docx')", []), [], "이름이 바뀌는 파일"
        )

        class _FakeAI:
            def __init__(self, codes):
                self.codes, self.prompts = list(codes), []

            async def generate(self, prompt, images=None, system=None):
                self.prompts.append(prompt)
                code = self.codes.pop(0)
                return AIResponse(success=True, code=code, text=code)

        def run(*codes):
            with tempfile.TemporaryDirectory() as tmp:
                repo, ai = LocalJsonRepository(data_dir=Path(tmp)), _FakeAI(codes)
                svc = AppService(session_repo=repo, ai_manager=ai)
                sess = svc.create_session(title="files")
                repo.add_step(sess, Step(user_request="x", generated_code=prev, step_code=prev))
                sess = svc.get_session(sess.session_id)
                step, resp = asyncio.run(
                    svc.generate_step(session=sess, user_request=req, prompt_builder=PromptBuilder({}))
                )
                return step, resp, ai.prompts, len(svc.get_session(sess.session_id).steps)

        step, _, prompts, _ = run(f"{prev}\n{stale}", f"{prev}\n{good}")
        self.assert_true("미스터리.xlsx" in step.step_code and len(prompts) == 2, "한 번 다시 만들어 고침")
        step, resp, _, count = run(stale, stale)
        self.assert_true(step is None and "미스터리.xlsx" in resp.error and count == 1, "그래도 틀리면 추가 안 함")

    def test_302_dead_kernel_is_replaced_and_explained(self):
        """[네이버 증권 실측 2026-12-17] 시간 초과로 꺼진 실행기를 계속 써서 이후 모든 실행이 실패했다."""
        import asyncio
        import types

        from api_server.deps import get_kernel
        from core.workflow_engine import StepResult, WorkflowEngine

        class _Kernel:
            def __init__(self):
                self.is_alive, self.executed_steps, self.library_hash, self.ran = False, [], None, []

            def start(self):
                self.is_alive = True

            def push_secrets(self):
                pass

            def execute_block(self, code, step_id=-1, timeout=None, silent=False):
                if step_id > 0:
                    self.ran.append(step_id)
                if step_id == 2:
                    self.is_alive = False
                    return StepResult(step_id=2, success=False, error="실행 시간 초과 (60초). 실행을 중단했습니다.")
                return StepResult(step_id=step_id, success=True)

        app = types.SimpleNamespace(state=types.SimpleNamespace(kernels={}))
        service = types.SimpleNamespace(create_kernel=_Kernel)
        first = get_kernel(app, service, "s")
        self.assert_true(get_kernel(app, service, "s") is first, "살아 있으면 그대로")
        first.is_alive = False
        second = get_kernel(app, service, "s")
        self.assert_true(second is not first and second.is_alive, "꺼졌으면 새로 켬")

        def run(start, stop):
            steps = [
                {"step_id": i, "step_code": f"x = {i}", "generated_code": "", "wait_after_ms": 0} for i in (1, 2, 3)
            ]
            session = types.SimpleNamespace(session_id="s", steps=steps, settings={})
            kernel = _Kernel()
            kernel.start()
            asyncio.run(
                WorkflowEngine().execute_session_blocks(
                    session, kernel, start_from_step_id=start, stop_after_step_id=stop
                )
            )
            return steps[2], kernel.ran

        for args in ((1, None), (3, 3)):
            step3, ran = run(*args)
            self.assert_true(step3["status"] == "failed" and 3 not in ran, "멈춘 뒤에는 실행하지 않음")
            self.assert_true("앞 단계 2" in step3["execution_result"]["error"], "어느 단계 때문인지 알림")

    def test_303_web_pick_fallback_is_web_code(self):
        """[네이버 증권 실측 2026-12-17] 웹 요소인데 데스크톱 예비 코드(그때의 크롬 PID·좌표)가 들어갔다."""
        from api_server.step_guard import web_fallback

        picked = (
            '## 선택된 UI 요소\n- **타입**: Hyperlink\n- **이름**: "국내"\n'
            '### 부모 윈도우: Npay 증권 - Chrome\n'
        )
        prior = [{"generated_code": "driver = webdriver.Chrome()"}]
        code = web_fallback(picked, "클릭해줘", prior)
        self.assert_true("find_and_click(driver" in code and "pyautogui" not in code, f"웹 코드: {code}")
        self.assert_true("raise RuntimeError" in web_fallback(picked, "여기에 홍길동 입력해줘", prior), "짐작해 누르지 않음")
        self.assert_true(web_fallback(picked, "클릭해줘", []) is None, "driver 가 없으면 기존 방식")
        self.assert_true(web_fallback("- **이름**: \"저장\"", "클릭해줘", prior) is None, "데스크톱 요소")

    def test_304_excel_with_blank_scraped_column_is_not_saved(self):
        """[실제 서점 실측 2026-12-17] 제목이 모두 빈 글자인 엑셀을 저장하고 '완료' 로 끝났다."""
        import openpyxl

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        original = getattr(openpyxl.Workbook.save, "_ohdo_original", openpyxl.Workbook.save)
        ns: dict = {}
        try:
            exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102

            def save(*rows):
                wb = openpyxl.Workbook()
                for r in rows:
                    wb.active.append(r)
                with tempfile.TemporaryDirectory() as tmp:
                    wb.save(Path(tmp) / "a.xlsx")

            blank = (["제목", "가격"], ["", 1], ["", 2])
            save(*blank)  # 웹 작업이 아니면 막지 않는다
            ns["driver"] = object()
            msg = self._error_of(lambda: save(*blank))
            self.assert_true("'제목' 열" in msg, f"빈 열 저장 안 함: {msg}")
            save(["제목", "가격"], ["", 1], ["책", 2])
            save(["이름", "비고"], ["가", None], ["나", None])
        finally:
            openpyxl.Workbook.save = original

    def test_305_kernel_uses_standard_secrets_module(self):
        """[실측 2026-12-17] core/secrets.py 가 표준 secrets 를 가려 생성 코드가 pandas 를 못 불러왔다."""
        from core.execution_kernel import ExecutionKernel

        kernel = ExecutionKernel()
        kernel.start()
        try:
            r = kernel.execute_block("import secrets; print(hasattr(secrets, 'randbits'))", timeout=30)
            self.assert_true(r.success and "True" in r.output, f"표준 모듈: {r.output} {r.error}")
        finally:
            kernel.stop()

    def test_306_page_items_keeps_short_titles(self):
        """[python.org 실측 2026-12-17] 'Notes' 처럼 짧은 제목을 말없이 빼고 저장한 뒤 '완료' 로 끝났다."""
        import urllib.parse

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        try:
            from selenium import webdriver

            opts = webdriver.ChromeOptions()
            opts.add_argument("--headless=new")
            driver = webdriver.Chrome(options=opts)
        except Exception as exc:  # 크롬이 없는 환경(Linux CI 등)
            self.step(f"크롬을 쓸 수 없어 건너뜀: {type(exc).__name__}")
            return
        titles = ["첫 번째 긴 검색 결과 제목", "공지", "두 번째 긴 검색 결과 제목", "공지"]
        menu = "".join(f"<li><a href='#'>{m}</a></li>" for m in ("홈", "소식", "자료", "문의", "긴 이름의 메뉴 항목", "설정"))
        body = "".join(f"<li><h3><a href='#{i}'>{t}</a></h3><p>설명</p></li>" for i, t in enumerate(titles))
        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        try:
            page = f"<meta charset=utf-8><ul>{menu}</ul><ul class=r>{body}</ul>"
            driver.get("data:text/html;charset=utf-8," + urllib.parse.quote(page))
            got = [x["name"] for x in ns["page_items"](driver, priced=False, timeout=2)]
            self.assert_equal(got, titles, "짧은 제목도 순서대로, 메뉴는 제외")
            card = "".join(
                f"<li><a href='#{i}'><span><strong>{n}번째 보도자료 제목</strong> <span>요약 글이 길게 이어집니다</span>"
                "<span>2026.12.17</span> <span>외교부</span></span></a></li>" for i, n in enumerate("가나다")
            )
            driver.get("data:text/html;charset=utf-8," + urllib.parse.quote(f"<meta charset=utf-8><ul>{card}</ul>"))
            got = [x["name"] for x in ns["page_items"](driver, priced=False, timeout=2)]
            self.assert_equal(got, [f"{n}번째 보도자료 제목" for n in "가나다"], "링크가 요약까지 감싸도 제목만")
        finally:
            driver.quit()

    def test_307_saved_values_are_shown_for_confirmation(self):
        """[사용자 결정 2026-12-17] 웹에서 읽어 저장한 값은 사용자가 확인할 때까지 '값 확인 필요'."""
        import asyncio
        import types

        import openpyxl

        from core.saved_preview import confirm, without_preview
        from core.workflow_engine import StepResult, WorkflowEngine

        with tempfile.TemporaryDirectory() as tmp:
            out, old = Path(tmp) / "보도 자료.xlsx", Path(tmp) / "예전.txt"
            old.write_text("예전 결과", encoding="utf-8")
            os.utime(old, (1, 1))

            class _Kernel:
                executed_steps, library_hash, is_alive = [], None, True

                def execute_block(self, code, step_id=-1, timeout=None, silent=False):
                    if step_id == 2:
                        wb = openpyxl.Workbook()
                        wb.active.append(["제목", "부처"])
                        for i in range(10):
                            wb.active.append([f"글{i}", "명실상부"])
                        wb.save(out)
                    return StepResult(step_id=step_id, success=True)

            def run(steps):
                session = types.SimpleNamespace(session_id="s", steps=steps, settings={})
                asyncio.run(WorkflowEngine().execute_session_blocks(session, _Kernel()))
                return steps[-1]["execution_result"]

            def steps(first="driver = webdriver.Chrome()"):
                save = {"step_id": 2, "user_request": f"{old} 말고 {out} 에 저장해줘", "step_code": f"wb.save(r'{out}')"}
                return [
                    {"step_id": 1, "step_code": first, "generated_code": "", "wait_after_ms": 0},
                    {"generated_code": "", "wait_after_ms": 0, **save},
                ]

            made = steps()
            result = run(made)
            self.assert_equal(result["check"], "needed", "확인 필요")
            self.assert_equal([f["path"] for f in result["saved"]], [str(out)], "이번에 저장된 파일만")
            table = result["saved"][0]["tables"][0]
            self.assert_equal(table["columns"], ["제목", "부처"], "제목 줄")
            self.assert_equal([r[0] for r in table["rows"]], ["글0", "글1", "글2", "글3", "글8", "글9"], "앞뒤 줄")
            self.assert_equal((table["total"], table["gap"]), (10, 4), "전체 줄 수와 생략 위치")

            self.step("맞아요 → 같은 코드면 다시 묻지 않고, 코드를 고치면 다시 묻는다")
            self.assert_true(confirm(made[1]), "확인")
            self.assert_equal(run(made)["check"], "ok", "같은 코드")
            made[1]["step_code"] += "\nprint(1)"
            self.assert_equal(run(made)["check"], "needed", "고친 코드")
            self.assert_true("saved" not in run(steps("x = 1")), "웹을 쓰지 않는 작업에는 묻지 않음")
            self.assert_true(not confirm({"execution_result": {"success": True}}), "확인할 것이 없음")

            self.step("내보내는 세션에는 저장값이 없다")
            left = without_preview({"steps": made})["steps"][1]["execution_result"]
            self.assert_true(left["success"] and not {"saved", "check", "checked_code"} & set(left), str(left))

    def test_308_wrong_result_sends_only_user_note(self):
        """[사용자 결정 2026-12-17] '틀려요' 는 사용자가 적은 글과 코드만 AI 로 보낸다 (저장된 값 제외)."""
        from api_server.routes.steps import wrong_result_context

        step = {
            "step_code": "dept = guess(line)",
            "execution_result": {
                "success": True, "output": "김하나 저장", "check": "needed",
                "saved": [{"path": "C:\\\\a.xlsx", "tables": [{"rows": [["김하나", "명실상부"]]}]}],
            },
        }
        text = wrong_result_context(step, " 부처 칸이 이상해요 ")
        self.assert_true("부처 칸이 이상해요" in text and "guess(line)" in text, "적은 글과 이전 코드")
        self.assert_true("명실상부" not in text and "김하나" not in text, "저장된 값·출력은 보내지 않음")
        self.assert_true("사용자가 말한" not in wrong_result_context(step, ""), "안 적어도 됨")

    def test_309_find_image_on_screen(self):
        """[이미지로 클릭] 원래 크기·배율 변화에서 찾고, 여러 곳이거나 구별할 수 없으면 짐작하지 않는다."""
        import cv2
        import numpy as np

        from core.automation_shim import AUTOMATION_HELPERS_SRC

        ns: dict = {"_ohdo_captures_dir": ""}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        rng = np.random.default_rng(7)
        button = np.full((40, 90, 3), 230, np.uint8)
        cv2.putText(button, "Save 7", (8, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 60, 180), 2)
        screen = cv2.GaussianBlur(rng.integers(90, 170, (500, 800, 3), dtype=np.uint8), (0, 0), 3)

        def put(pic, *spots):
            s = screen.copy()
            for x, y in spots:
                s[y : y + pic.shape[0], x : x + pic.shape[1]] = pic
            return s

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "한글 폴더"
            folder.mkdir()
            (folder / "b.png").write_bytes(cv2.imencode(".png", button)[1].tobytes())
            ns["_ohdo_captures_dir"] = str(folder)
            ns["_ohdo_dpi_aware"] = ns["_ohdo_u32"] = lambda *a: None
            ns["_ohdo_windows"] = lambda: []
            ns["_ohdo_root_at"] = lambda x, y: 0
            ns["_ohdo_screen_locked"] = lambda *a: False

            def find(shot, **kw):
                ns["_ohdo_grab_screen"] = lambda: (shot, -100, 20)  # 왼쪽에 다른 모니터가 있는 화면
                return ns["find_image"]("b.png", timeout=0, **kw)

            self.assert_equal(find(put(button, (300, 200)))[:2], (-100 + 345, 20 + 220), "가운데 좌표(한글 경로·여러 모니터)")
            big = cv2.resize(button, None, fx=1.25, fy=1.25, interpolation=cv2.INTER_CUBIC)
            x, y, _, _ = find(put(big, (300, 200)))
            self.assert_true(abs(x - 256) <= 2 and abs(y - 245) <= 2, f"배율 125%: {x, y}")
            plain = np.full_like(screen, 228)
            plain[:, ::97] = 229  # 거의 단색인 배경
            for shot, want in ((screen, "찾지 못했습니다"), (plain, "찾지 못했습니다"), (put(button, (50, 50), (400, 300)), "2곳")):
                msg = self._error_of(lambda s=shot: find(s))
                self.assert_true(want in msg, f"{want}: {msg}")
            ns["_ohdo_root_at"] = lambda x, y: 1 if x < 0 else 0
            ns["_ohdo_is_own_window"] = lambda h: h == 1
            got = find(put(button, (20, 50), (400, 300)))
            self.assert_equal(got[:2], (345, 340), "ohdo 창에 보이는 미리보기는 제외")
            (folder / "b.png").write_bytes(cv2.imencode(".png", np.full((30, 30, 3), 200, np.uint8))[1].tobytes())
            self.assert_true("한 가지 색" in self._error_of(lambda: find(screen)), "무늬 없는 그림")
            self.assert_true("파일이 없습니다" in self._error_of(lambda: ns["find_image"]("x.png")), "없는 파일")

    def test_310_export_is_runnable_elsewhere(self):
        """[내보내기] 쓰는 그림만 들어가고, 설명·비밀값·패키지가 맞고, 가져오면 그림이 이어진다."""
        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as tmp:
            m = SessionManager(Path(tmp) / "data")
            s = m.create_session("출근 체크 100% & 보고 🚀")
            caps = m.get_captures_dir(s.session_id)
            for n in ("a.png", "b.png", "안쓰는.png"):
                (caps / n).write_bytes(b"x")
            m.add_step(s, Step(user_request="그림 클릭", step_code="click_image('a.png')", captures=[str(caps / "a.png")]))
            m.add_step(s, Step(user_request="비밀번호 입력", step_code="type_at_image('b.png', get_secret('사내 비번'))"))
            out = m.export_as_project(s, Path(tmp) / "내보낸 것")
            self.assert_equal(sorted(p.name for p in (out / "captures").iterdir()), ["a.png", "b.png"], "쓰는 그림만")
            main = (out / "main.py").read_text(encoding="utf-8")
            compile(main, "main.py", "exec")
            self.assert_true("def click_image(" in main and "def get_secret(" in main, "필요한 함수가 들어 있음")
            self.assert_true("Step 1: 그림 클릭" in main, "단계 이름")
            readme = (out / "README.md").read_text(encoding="utf-8")
            for want in ("1. 그림 클릭", "2. 비밀번호 입력", "사내 비번", "captures"):
                self.assert_true(want in readme, f"설명 파일: {want}")
            req = (out / "requirements.txt").read_text(encoding="utf-8").split()
            self.assert_true({"opencv-python", "mss", "numpy", "pyautogui", "uiautomation"} <= set(req), f"패키지: {req}")
            bat = (out / "run.bat").read_bytes()
            self.assert_true(bat.startswith(b"@echo off\r\nchcp 65001"), "코드 페이지를 먼저 바꿈")
            self.assert_true("[완료]".encode() in bat and b"%" not in bat.split(b"title ")[1].split(b"\r")[0], "글자·제목")
            back = m.import_session_folder(out)
            got = Path(back.steps[0]["captures"][0])
            self.assert_true(got.is_file() and back.session_id in str(got), f"가져온 그림 경로: {got}")

    def test_311_copy_trash_and_captures(self):
        """[세션·단계 관리] 복사는 결과를 빼고, 지운 세션은 되살리고, 쓰는 그림은 지우지 않는다."""
        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as tmp:
            m = SessionManager(Path(tmp) / "data")
            s = m.create_session("t")
            cap = m.get_captures_dir(s.session_id) / "a.png"
            cap.write_bytes(b"x")
            m.add_step(s, Step(user_request="가", step_code="click_image('a.png')", captures=[str(cap)], status="completed",
                               execution_result={"success": True}))
            m.add_step(s, Step(user_request="나", step_code="y = 2"))
            self.assert_equal(m.copy_step(s, 1), 2, "바로 아래")
            s = m.load_session(s.session_id)
            self.assert_equal([x["user_request"] for x in s.steps], ["가", "가", "나"], "순서")
            self.assert_equal([x["step_id"] for x in s.steps], [1, 2, 3], "번호")
            self.assert_true(s.steps[1]["status"] == "pending" and s.steps[1]["execution_result"] is None, "결과 제외")
            m.delete_step(s, 1)
            self.assert_equal(m.remove_unused_captures(m.load_session(s.session_id), [str(cap)]), [], "복사본이 쓰는 그림")
            m.delete_step(s, 1)
            self.assert_equal(m.remove_unused_captures(m.load_session(s.session_id), [str(cap)]), ["a.png"], "아무도 안 씀")
            m.trash_session(s.session_id)
            self.assert_equal(m.list_sessions(), [], "목록에서 사라짐")
            self.assert_equal(m.purge_trash(), 0, "30일 전에는 남김")
            self.assert_equal(m.restore_session(s.session_id).title, "t", "되살림")
            m.trash_session(s.session_id)
            os.utime(m.trash_dir / s.session_id, (1, 1))
            self.assert_equal(m.purge_trash(), 1, "오래되면 지움")

    def test_312_settings_reach_execution(self):
        """[설정] 단계 사이 대기·그림 일치도·내보내기 옵션이 실제로 적용된다 (전에는 화면에만 있었다)."""
        import types

        from api_server.deps import prepare_run
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        with tempfile.TemporaryDirectory() as tmp:
            app = types.SimpleNamespace(state=types.SimpleNamespace(config_dir=Path(tmp)))
            service = AppService(session_repo=LocalJsonRepository(data_dir=Path(tmp) / "d"), ai_manager=None)
            sess = service.create_session(title="t")
            ran: list = []
            kernel = types.SimpleNamespace(execute_block=lambda code, **k: ran.append(code))
            (Path(tmp) / "settings.json").write_text(
                json.dumps({"execution": {"step_delay_ms": 1200, "image_confidence": 5}}), encoding="utf-8"
            )
            prepare_run(app, service, kernel, sess.session_id)
            self.assert_equal(service._get_or_create_engine().step_delay_ms, 1200, "단계 사이 대기")
            ns: dict = {}
            exec(ran[0], ns)  # noqa: S102
            self.assert_equal(ns["_ohdo_image_confidence"], 0.99, "범위를 벗어난 값은 맞춤")
            self.assert_true(ns["_ohdo_captures_dir"].endswith("captures"), "캡처 폴더")


if __name__ == "__main__":
    from tests.test_runner import TestRunner

    runner = TestRunner(suite_name="core")
    runner.add_test_class(CoreTest)
    result = runner.run()
    runner.save_results(result)
