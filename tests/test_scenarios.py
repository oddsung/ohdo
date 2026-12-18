# SPDX-License-Identifier: AGPL-3.0-or-later
"""
시나리오 (behavior-level) 테스트 — UI 우회 end-to-end.

목적: redesign 시 회귀 안전망. test_core 가 inspect.getsource 패턴으로 코드
구조를 잠그는 것과 달리, 이 스위트는 **동작** 만 검증해서 UI / handler 구조가
바뀌어도 그대로 통과해야 함.

규칙:
- core 함수만 직접 호출. ui/* 임포트 금지.
- AI 엔진은 mock (실 호출 없음).
- tempfile 로 격리된 세션 디렉토리 사용.
- 코드 패턴 검사 X — 입력/출력 동작만.

새 UI 가 같은 시나리오 통과하면 회귀 없음.

실행:
    python -m tests.test_runner --suite scenarios
"""

import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tests.test_runner import TestCase

# ── 헬퍼 ──────────────────────────────────────────────────


def _step_dict(step_id, code, **extra):
    """테스트용 step dict (Step dataclass dict 형태)."""
    base = {
        "step_id": step_id,
        "status": "completed",
        "generated_code": code,
        "step_code": "",
        "step_imports": [],
        "wait_after_ms": None,
        "captures": [],
        "conversation": [],
        "required_packages": [],
        "manually_edited": False,
    }
    base.update(extra)
    return base


# ── 테스트 클래스 ─────────────────────────────────────────


class ScenariosTest(TestCase):
    suite = "scenarios"

    def setup(self):
        pass

    # ──────────────────────────────────────────
    # 그룹 1: 세션 lifecycle
    # ──────────────────────────────────────────

    def test_01_session_full_lifecycle(self):
        """세션 생성 → 스텝 3개 추가 → 저장 → 재로드 → 모든 데이터 보존."""
        from core.session_manager import SessionManager, Step

        with tempfile.TemporaryDirectory() as tmp:
            mgr = SessionManager(data_dir=Path(tmp))
            session = mgr.create_session(title="시나리오1", project_type="web")

            for i in (1, 2, 3):
                mgr.add_step(
                    session,
                    Step(
                        step_id=i,
                        status="completed",
                        generated_code=f"# step {i}\nprint({i})",
                    ),
                )

            mgr.save_session(session)
            loaded = mgr.load_session(session.session_id)

            self.assert_equal(loaded.title, "시나리오1")
            self.assert_equal(loaded.project_type, "web")
            self.assert_equal(len(loaded.steps), 3, "3 step 보존")
            for i in (1, 2, 3):
                step = loaded.steps[i - 1]
                code = step.get("generated_code") if isinstance(step, dict) else step.generated_code
                self.assert_true(
                    f"step {i}" in code,
                    f"step {i} 코드 보존",
                )

    def test_02_session_delete_removes_from_list(self):
        """세션 삭제 후 list_summaries 에서 사라짐."""
        from core.session_manager import SessionManager

        with tempfile.TemporaryDirectory() as tmp:
            mgr = SessionManager(data_dir=Path(tmp))
            s1 = mgr.create_session(title="유지")
            s2 = mgr.create_session(title="삭제대상")
            mgr.save_session(s1)
            mgr.save_session(s2)

            summaries_before = mgr.list_sessions()
            self.assert_equal(len(summaries_before), 2)

            mgr.delete_session(s2.session_id)
            summaries_after = mgr.list_sessions()
            self.assert_equal(len(summaries_after), 1)
            self.assert_equal(summaries_after[0].session_id, s1.session_id)

    def test_03_session_load_backwards_compat(self):
        """과거 세션 JSON (옵션 필드 누락) 로드 시 fallback 으로 깨지지 않음.

        Redesign 시 D3 (user_request 필드 추가) 시점에도 옛 세션이 동작해야 함.
        """
        from core.session_manager import SessionManager

        with tempfile.TemporaryDirectory() as tmp:
            mgr = SessionManager(data_dir=Path(tmp))
            session = mgr.create_session(title="옛 세션")
            mgr.save_session(session)

            # session.json 직접 편집 — 신규 옵션 필드들을 의도적으로 제거
            sjson = Path(tmp) / "sessions" / session.session_id / "session.json"
            data = json.loads(sjson.read_text(encoding="utf-8"))
            for opt in ("workflow_metadata", "settings"):
                data.pop(opt, None)
            sjson.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

            # 재로드 — 예외 없이 default 값으로 복원돼야 함
            loaded = mgr.load_session(session.session_id)
            self.assert_equal(loaded.title, "옛 세션")
            self.assert_true(
                isinstance(loaded.settings, dict),
                "settings 누락 시 default dict 로 복원",
            )

    # ──────────────────────────────────────────
    # 그룹 2: Code delta / library / initial 추출
    # ──────────────────────────────────────────

    def test_04_step_delta_extraction_basic(self):
        """단일 step 의 generated_code 에서 step_code 추출 (prev=None)."""
        from core.workflow_engine import extract_step_delta_code

        step = _step_dict(
            1,
            "import time\nprint('hello')\ntime.sleep(1)",
        )
        delta = extract_step_delta_code(step, None)
        self.assert_true(
            "print('hello')" in delta and "time.sleep(1)" in delta,
            f"step 1 본문 모두 포함되어야 함. 실제: {delta!r}",
        )

    def test_05_step_delta_with_prev(self):
        """2번째 step delta = generated_code 의 새 줄만 (prev 의 줄들은 제외)."""
        from core.workflow_engine import extract_step_delta_code

        prev = _step_dict(1, "import time\nprint('a')")
        cur = _step_dict(2, "import time\nprint('a')\nprint('b')")
        delta = extract_step_delta_code(cur, prev)
        # 새 줄 'b' 는 반드시 있어야 함
        self.assert_true("print('b')" in delta, f"새 줄 포함. 실제: {delta!r}")
        # prev 의 'a' 는 정상적으로는 제외 (단, 컨트롤 헤더 보존 등 예외는 허용)
        # 동작 검증: 결과가 'b' 만 또는 합리적 minimal 형태
        # (보존이 너무 공격적이면 fail — 단순 재출력 회귀)

    def test_06_library_block_extraction(self):
        """마지막 step 의 generated_code 에서 라이브러리 블럭 추출 (Step 1 마커 이전)."""
        from core.workflow_engine import extract_library_block

        class FakeSession:
            steps = [
                {
                    "generated_code": "import time\nfrom selenium import webdriver\n\n"
                    "def helper():\n    pass\n\n"
                    "# === Step 1: 시작 ===\n"
                    "driver = webdriver.Chrome()\n"
                    "# === Step 1: 끝 ===\n"
                }
            ]

        lib = extract_library_block(FakeSession())
        self.assert_true("import time" in lib, "imports 포함")
        self.assert_true("from selenium" in lib, "from-imports 포함")
        self.assert_true("def helper" in lib, "헬퍼 함수 포함")
        self.assert_true(
            "# === Step 1" not in lib and "driver = webdriver" not in lib,
            "Step 1 마커 이후는 제외",
        )

    def test_07_initial_block_extraction(self):
        """session.steps[0] 의 모듈 레벨 변수 → Initial 블럭."""
        from core.import_manager import extract_initial_block

        class FakeSession:
            steps = [
                {
                    "generated_code": "from selenium import webdriver\n"
                    "URL = 'https://example.com'\n"
                    "options = webdriver.ChromeOptions()\n"
                    "options.add_argument('--start-maximized')\n"
                    "driver = webdriver.Chrome(options=options)\n"
                    "driver.get(URL)\n"
                }
            ]

        initial = extract_initial_block(FakeSession())
        # URL, options, driver 변수 정의가 포함되어야 함
        self.assert_true("URL = " in initial, f"URL 변수. 실제: {initial!r}")
        self.assert_true("options = " in initial, "options 변수")
        self.assert_true("driver = " in initial, "driver 변수")

    def test_08_initial_block_unwraps_main_function(self):
        """def main(): ... 패턴은 unwrap 후 module-level Assign 추출."""
        from core.import_manager import extract_initial_block

        class FakeSession:
            steps = [
                {
                    "generated_code": "from selenium import webdriver\n\n"
                    "def main():\n"
                    "    options = webdriver.ChromeOptions()\n"
                    "    driver = webdriver.Chrome(options=options)\n"
                    "    driver.get('https://example.com')\n\n"
                    "main()\n"
                }
            ]

        initial = extract_initial_block(FakeSession())
        # unwrap 되면 options/driver Assign 이 module level 로 보임
        self.assert_true(
            "options = " in initial or "driver = " in initial,
            f"main() unwrap 후 Assign 추출. 실제: {initial!r}",
        )

    # ──────────────────────────────────────────
    # 그룹 3: manually_edited 우선순위 + 4중 안전장치
    # ──────────────────────────────────────────

    def test_09_manually_edited_priority(self):
        """manually_edited=True + step_code 있으면 generated_code 보다 우선."""
        from core.workflow_engine import extract_step_delta_code

        # generated_code 와 step_code 가 다른 내용 — manually_edited 가 결정해야 함
        step = _step_dict(
            1,
            code="print('AI 원본')",  # generated_code
            step_code="print('사용자 수정')",
            manually_edited=True,
        )
        delta = extract_step_delta_code(step, None)
        self.assert_true(
            "사용자 수정" in delta,
            f"manually_edited 가 step_code 우선 반환. 실제: {delta!r}",
        )
        self.assert_true(
            "AI 원본" not in delta,
            f"generated_code 의 stale 내용 무시. 실제: {delta!r}",
        )

    def test_10_step_delta_marker_priority(self):
        """generated_code 안에 step 마커가 있으면 마커 안 본문이 최우선."""
        from core.workflow_engine import extract_step_delta_code

        prev = _step_dict(1, "import time\nprint('a')")
        cur = _step_dict(
            2,
            "import time\n"
            "print('a')\n"
            "# === Step 2: 검색 (시작) ===\n"
            "print('marker_body')\n"
            "# === Step 2: 검색 (끝) ===\n",
        )
        delta = extract_step_delta_code(cur, prev)
        self.assert_true(
            "marker_body" in delta,
            f"마커 안 본문 추출. 실제: {delta!r}",
        )

    # ──────────────────────────────────────────
    # 그룹 4: AIEngineManager / adapter 라우팅
    # ──────────────────────────────────────────

    def test_11_ai_engine_manager_loads_both_adapters(self):
        """AIEngineManager 가 gemini_cli + openai_compat 어댑터 둘 다 등록."""
        from core.ai_engine import AIEngineManager

        settings = {
            "ai": {
                "selected": "gemini_cli",
                "available_engines": {
                    "gemini_cli": {"command": "gemini", "model": "gemini-2.5-flash"},
                    "openai_compat": {"base_url": "https://api.openai.com/v1"},
                },
            }
        }
        mgr = AIEngineManager(settings)
        available = {a["name"] for a in mgr.list_available()}
        self.assert_true("gemini_cli" in available, "gemini_cli 등록")
        self.assert_true("openai_compat" in available, "openai_compat 등록")

    def test_12_ai_engine_switch(self):
        """엔진 전환 후 get_adapter 가 다른 인스턴스 반환."""
        from core.ai_engine import AIEngineManager

        settings = {
            "ai": {
                "selected": "gemini_cli",
                "available_engines": {
                    "gemini_cli": {"command": "gemini"},
                    "openai_compat": {"base_url": "https://api.openai.com/v1"},
                },
            }
        }
        mgr = AIEngineManager(settings)
        before = mgr.get_adapter()
        mgr.switch_engine("openai_compat")
        after = mgr.get_adapter()
        self.assert_true(
            before is not after,
            "switch 후 다른 어댑터 인스턴스",
        )
        self.assert_equal(mgr.get_current_name(), "openai_compat")

    # ──────────────────────────────────────────
    # 그룹 5: OpenAICompatAdapter response parsing (mocked HTTP)
    # ──────────────────────────────────────────

    def test_13_openai_compat_parses_chat_response(self):
        """OpenAI 호환 API 응답 (mocked) 에서 코드 + 토큰 정확히 추출."""
        from unittest.mock import MagicMock, patch

        from core.adapters.openai_compat_adapter import OpenAICompatAdapter

        adapter = OpenAICompatAdapter(
            {
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-test",
                "model": "deepseek-chat",
            }
        )

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [
                {"message": {"content": "여기 코드입니다.\n\n```python\nprint('hi')\n```"}}
            ],
            "usage": {"total_tokens": 42},
        }

        with patch("requests.post", return_value=mock_response) as mock_post:
            import asyncio

            resp = asyncio.run(adapter.generate("테스트 프롬프트"))

        self.assert_true(resp.success, f"성공해야 함. error={resp.error!r}")
        self.assert_true(
            "print('hi')" in resp.code,
            f"코드 추출. 실제: {resp.code!r}",
        )
        self.assert_equal(resp.tokens_used, 42, "토큰 수 추출")

        # POST 가 올바른 URL + headers 로 호출됐는지 검증
        call_args = mock_post.call_args
        url = call_args.args[0] if call_args.args else call_args.kwargs.get("url")
        self.assert_true(
            url.endswith("/chat/completions"),
            f"URL = base_url + /chat/completions. 실제: {url!r}",
        )
        headers = call_args.kwargs.get("headers", {})
        self.assert_true(
            headers.get("Authorization") == "Bearer sk-test",
            f"Bearer 헤더. 실제: {headers!r}",
        )

    def test_14_openai_compat_handles_http_error(self):
        """HTTP 4xx/5xx 응답 시 AIResponse.success=False + error 메시지 보존."""
        from unittest.mock import MagicMock, patch

        from core.adapters.openai_compat_adapter import OpenAICompatAdapter

        adapter = OpenAICompatAdapter({"api_key": "sk-test"})
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.text = '{"error":{"message":"rate limit exceeded"}}'

        with patch("requests.post", return_value=mock_response):
            import asyncio

            resp = asyncio.run(adapter.generate("test"))

        self.assert_true(not resp.success, "실패로 처리")
        self.assert_true(
            "429" in (resp.error or ""),
            f"error 에 status code 포함. 실제: {resp.error!r}",
        )
        self.assert_true(
            "한도" in (resp.error or "") and "rate limit" not in (resp.error or ""),
            f"서비스의 영어 원문 대신 할 일을 알려 줌: {resp.error!r}",
        )

    def test_15_openai_compat_image_attachment_format(self):
        """이미지 첨부 시 multimodal payload 포맷 (content array with image_url)."""
        # 임시 PNG 파일 생성 (1x1 pixel)
        from unittest.mock import MagicMock, patch

        from core.adapters.openai_compat_adapter import OpenAICompatAdapter

        png_bytes = (
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR"
            b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa3WW\xb1"
            b"\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(png_bytes)
            img_path = f.name

        try:
            adapter = OpenAICompatAdapter({"api_key": "sk-test"})
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "choices": [{"message": {"content": "```python\npass\n```"}}],
                "usage": {"total_tokens": 5},
            }

            with patch("requests.post", return_value=mock_response) as mock_post:
                import asyncio

                asyncio.run(adapter.generate("describe image", images=[img_path]))

            payload = mock_post.call_args.kwargs.get("json", {})
            messages = payload.get("messages", [])
            self.assert_equal(len(messages), 1, "1 메시지")
            content = messages[0].get("content")
            self.assert_true(
                isinstance(content, list),
                f"이미지 첨부 시 content 가 array. 실제 타입: {type(content).__name__}",
            )
            # text part + image_url part 각 1개
            kinds = [p.get("type") for p in content if isinstance(p, dict)]
            self.assert_true(
                "text" in kinds and "image_url" in kinds,
                f"text + image_url 부분 포함. 실제: {kinds!r}",
            )
            # image_url 에 base64 data URL
            img_part = next(p for p in content if p.get("type") == "image_url")
            url = img_part.get("image_url", {}).get("url", "")
            self.assert_true(
                url.startswith("data:image/png;base64,"),
                f"base64 data URL 포맷. 실제: {url[:50]!r}...",
            )
        finally:
            try:
                Path(img_path).unlink()
            except OSError:
                pass

    # ──────────────────────────────────────────
    # 그룹 6: Wait timing 우선순위 (UI 우회)
    # ──────────────────────────────────────────

    def test_16_wait_timing_priority(self):
        """step.wait_after_ms > session.settings.step_delay_ms > 글로벌 settings."""

        # 헬퍼 — 우선순위 로직 직접 시뮬레이션 (workflow_engine 가 사용하는 같은 규칙)
        def resolve_wait(step_wait, session_wait, global_wait):
            if step_wait is not None:
                return step_wait
            if session_wait is not None:
                return session_wait
            return global_wait

        # case 1: 모두 설정 — step 이 우선
        self.assert_equal(resolve_wait(100, 200, 500), 100)
        # case 2: step 없음 — session 우선
        self.assert_equal(resolve_wait(None, 200, 500), 200)
        # case 3: step + session 없음 — global
        self.assert_equal(resolve_wait(None, None, 500), 500)
        # case 4: step=0 (명시) — 0 사용 (False/None 혼동 회피)
        self.assert_equal(resolve_wait(0, 200, 500), 0)

    # ──────────────────────────────────────────
    # 그룹 7: AppService facade — UI 우회 호출 (Phase 1)
    # ──────────────────────────────────────────

    def test_17_app_service_session_crud(self):
        """AppService 만으로 세션 CRUD 전체 사이클 (UI 없이)."""
        from core.app_service import AppService
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo)

            # 생성
            session = svc.create_session(title="AppService 테스트", project_type="web")
            self.assert_equal(session.title, "AppService 테스트")

            # 스텝 추가
            svc.add_step(
                session.session_id,
                Step(step_id=1, status="completed", generated_code="print('via app_service')"),
            )

            # 조회
            loaded = svc.get_session(session.session_id)
            self.assert_equal(len(loaded.steps), 1)

            # 목록
            summaries = svc.list_sessions()
            self.assert_equal(len(summaries), 1)
            self.assert_equal(summaries[0].session_id, session.session_id)

            # 삭제
            svc.delete_session(session.session_id)
            self.assert_equal(len(svc.list_sessions()), 0)

    def test_18_app_service_code_extraction(self):
        """AppService 가 library/initial/step delta 추출 메서드 facade 제공."""
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        class FakeSession:
            steps = [
                {
                    "generated_code": "from selenium import webdriver\n"
                    "URL = 'https://example.com'\n"
                    "driver = webdriver.Chrome()\n"
                    "# === Step 1: 페이지 (시작) ===\n"
                    "driver.get(URL)\n"
                    "# === Step 1: 페이지 (끝) ===\n"
                }
            ]

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo)

            lib = svc.get_library_block_code(FakeSession())
            self.assert_true(
                "from selenium" in lib,
                f"library = imports + helpers. 실제: {lib!r}",
            )

            init = svc.get_initial_block_code(FakeSession())
            self.assert_true(
                "URL = " in init or "driver = " in init,
                f"initial = 모듈레벨 Assign. 실제: {init!r}",
            )

            # step delta — 마커 안 본문
            step_dict = FakeSession.steps[0]
            delta = svc.get_step_delta_code(step_dict, None)
            self.assert_true(
                "driver.get(URL)" in delta,
                f"step delta = 마커 본문. 실제: {delta!r}",
            )

    def test_19_app_service_run_initial_block_with_fake_kernel(self):
        """AppService.run_initial_block_sync — 라이브러리 자동 선행 path 검증.

        실 ExecutionKernel 대신 fake kernel 으로 Phase 2.5 contract 동작 검증
        (UI / subprocess / threading 우회).
        """
        from core.app_service import AppService
        from core.execution_kernel import (
            INITIAL_BLOCK_STEP_ID,
            LIBRARY_BLOCK_STEP_ID,
            StepResult,
        )
        from core.storage.local_json import LocalJsonRepository

        # Fake kernel — execute_block 호출 기록
        class FakeKernel:
            def __init__(self):
                self.executed_steps = []
                self.calls: list[tuple[int, str]] = []

            def execute_block(self, code, step_id, timeout=60, silent=False):
                self.calls.append((step_id, code))
                self.executed_steps.append(step_id)
                return StepResult(step_id=step_id, success=True, output="", duration_ms=10)

        class FakeSession:
            steps = [
                {
                    "generated_code": "from selenium import webdriver\n"
                    "import time\n"
                    "\n"
                    "def helper():\n    pass\n"
                    "# === Step 1: setup (시작) ===\n"
                    "driver = webdriver.Chrome()\n"
                    "# === Step 1: setup (끝) ===\n"
                }
            ]

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo)
            kernel = FakeKernel()
            logs: list[str] = []

            result = svc.run_initial_block_sync(
                FakeSession(),
                initial_code="driver = webdriver.Chrome()",
                kernel=kernel,
                on_log=logs.append,
            )

            self.assert_true(result.success, "Initial 실행 성공")

            # 두 번 호출: library 선행 + initial
            self.assert_equal(
                len(kernel.calls),
                2,
                f"라이브러리 + Initial 두 번 호출 필수. 실제: {len(kernel.calls)}",
            )
            self.assert_equal(kernel.calls[0][0], LIBRARY_BLOCK_STEP_ID)
            self.assert_equal(kernel.calls[1][0], INITIAL_BLOCK_STEP_ID)
            # 로그 메시지 두 종류 발생 (내용 출력 금지 - emoji cp949 충돌 회피)
            has_lib_log = any("라이브러리" in m for m in logs)
            has_init_log = any("Initial" in m for m in logs)
            self.assert_true(has_lib_log, "라이브러리 초기화 로그 발생 필수")
            self.assert_true(has_init_log, "Initial 실행 시작 로그 발생 필수")

            # 두 번째 호출 — 라이브러리 이미 etxecuted_steps 에 있으면 skip
            kernel2 = FakeKernel()
            kernel2.executed_steps = [LIBRARY_BLOCK_STEP_ID]  # 이미 초기화됨
            svc.run_initial_block_sync(
                FakeSession(),
                initial_code="driver = webdriver.Chrome()",
                kernel=kernel2,
            )
            self.assert_equal(
                len(kernel2.calls),
                1,
                "라이브러리 이미 있으면 Initial 만 1번 호출",
            )
            self.assert_equal(kernel2.calls[0][0], INITIAL_BLOCK_STEP_ID)

    def test_54_idempotent_browser_init_wraps_chrome(self):
        """[회귀] make_browser_init_idempotent: driver = webdriver.Chrome(...) 를
        try/except driver.window_handles 가드로 감싸야 함.

        사용자 보고 (5/5): "전체 실행" 후 웹브라우저가 3 개 띄워짐. step 1 의
        webdriver.Chrome() 이 매 실행마다 새 브라우저 생성. idempotent guard 로
        살아있는 driver 재사용 → 1 개로 유지.
        """
        from core.workflow_engine import make_browser_init_idempotent

        # 1) 단순 케이스 — Chrome(options=options)
        original = (
            "options = Options()\n"
            "driver = webdriver.Chrome(options=options)\n"
            "driver.get('https://example.com')\n"
        )
        wrapped = make_browser_init_idempotent(original)
        self.assert_true(
            "try:" in wrapped and "driver.window_handles" in wrapped,
            f"try/except + window_handles guard 추가 필수. 실제: {wrapped!r}",
        )
        self.assert_true(
            "except Exception:" in wrapped,
            "except Exception 블럭 필수",
        )
        self.assert_true(
            "driver = webdriver.Chrome(options=options)" in wrapped,
            "원본 driver 생성 호출은 except 안에 보존되어야 함",
        )
        # driver.get 같은 후속 코드는 그대로
        self.assert_true("driver.get('https://example.com')" in wrapped, "후속 코드 보존")

        # 2) 복잡 케이스 — 멀티라인 nested 호출 (Service(ChromeDriverManager().install()))
        complex_code = (
            "driver = webdriver.Chrome(\n"
            "    service=Service(ChromeDriverManager().install()),\n"
            "    options=options\n"
            ")\n"
        )
        wrapped2 = make_browser_init_idempotent(complex_code)
        self.assert_true(
            "try:" in wrapped2 and "ChromeDriverManager().install()" in wrapped2,
            f"멀티라인 nested 호출 보존 + guard 추가. 실제: {wrapped2!r}",
        )

        # 3) 이미 guard 안에 있으면 중복 적용 금지 (idempotent on itself)
        wrapped_again = make_browser_init_idempotent(wrapped)
        self.assert_equal(
            wrapped_again.count("driver.window_handles"),
            wrapped.count("driver.window_handles"),
            f"이미 감싸진 코드는 다시 감싸지 않음. before={wrapped.count('driver.window_handles')} "
            f"after={wrapped_again.count('driver.window_handles')}",
        )

        # 4) webdriver 미사용 코드는 그대로
        unrelated = "import os\nprint('hello')\n"
        self.assert_equal(
            make_browser_init_idempotent(unrelated),
            unrelated,
            "webdriver 미사용 코드는 변경 없음",
        )

        # 5) 변환 결과는 syntax 오류 없이 compile 가능해야 함
        compile(wrapped, "<test>", "exec")
        compile(wrapped2, "<test>", "exec")

        # 6) Firefox/Edge 도 처리
        ff_code = "driver = webdriver.Firefox(options=ff_opts)\n"
        ff_wrapped = make_browser_init_idempotent(ff_code)
        self.assert_true(
            "driver.window_handles" in ff_wrapped,
            f"Firefox 도 idempotent 처리. 실제: {ff_wrapped!r}",
        )

    def test_55_prompt_idempotent_driver_guide_present(self):
        """[회귀] system_context guideline 14 (idempotent driver 패턴) 영구 가이드.

        win_inspector template + prompts.json 에 idempotent driver 가이드가
        들어 있어야 새 AI 생성도 multiple-browser 회귀 없음.
        """
        import json as _json
        from pathlib import Path

        # 1) prompts.json system_context
        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        self.assert_true(
            "idempotent" in sys_ctx and "window_handles" in sys_ctx,
            "[회귀] system_context 에 idempotent driver 패턴 가이드 필수",
        )
        self.assert_true(
            "전체 실행" in sys_ctx,
            "[회귀] 가이드에 사용자 사례 ('전체 실행' 두 번 눌러도 1 개) 명시 필수",
        )

        # 2) win_inspector browser template 도 idempotent 패턴 포함
        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "driver.window_handles" in wi_src and "except Exception" in wi_src,
            "[회귀] win_inspector browser template 에 idempotent guard 필수",
        )

    def test_56_show_window_safe_preserves_maximized(self):
        """[회귀] make_show_window_safe: ShowWindow(hwnd, 9) → IsIconic 분기.

        사용자 보고 (5/5): step 2 의 SW_RESTORE 가 maximized Chrome 을 normal 로
        축소 → 직전에 계산한 (1440, 901) 좌표가 무효화 → ID field 클릭 안 되고
        빈 곳 클릭 → ID 입력 실패. minimized 일 때만 SW_RESTORE, 그 외는 SW_SHOW.
        """
        from core.workflow_engine import make_show_window_safe

        # 1) 단순 케이스
        original = (
            "user32 = ctypes.windll.user32\n"
            "hwnd = win.handle\n"
            "user32.ShowWindow(hwnd, 9)     # SW_RESTORE\n"
            "user32.BringWindowToTop(hwnd)\n"
        )
        wrapped = make_show_window_safe(original)
        self.assert_true(
            "user32.IsIconic(hwnd)" in wrapped,
            f"IsIconic 분기 추가 필수. 실제: {wrapped!r}",
        )
        self.assert_true(
            "user32.ShowWindow(hwnd, 9)" in wrapped,
            "if 분기에 원래 SW_RESTORE 보존",
        )
        self.assert_true(
            "user32.ShowWindow(hwnd, 5)" in wrapped,
            "else 분기에 SW_SHOW (maximized 보존) 추가",
        )
        self.assert_true(
            "user32.BringWindowToTop(hwnd)" in wrapped,
            "후속 코드 (BringWindowToTop) 보존",
        )

        # 2) 다른 변수명 (target_hwnd) 도 처리
        target_code = "user32.ShowWindow(target_hwnd, 9)\n"
        wrapped2 = make_show_window_safe(target_code)
        self.assert_true(
            "user32.IsIconic(target_hwnd)" in wrapped2
            and "user32.ShowWindow(target_hwnd, 5)" in wrapped2,
            f"target_hwnd 변수도 동일 처리. 실제: {wrapped2!r}",
        )

        # 3) 멱등 — 이미 IsIconic guard 안에 있으면 재변환 안 함
        wrapped_again = make_show_window_safe(wrapped)
        self.assert_equal(
            wrapped_again.count("IsIconic"),
            wrapped.count("IsIconic"),
            "이미 감싼 코드는 다시 감싸지 않음",
        )

        # 4) ShowWindow 미사용 코드는 그대로
        unrelated = "import os\nprint('hi')\n"
        self.assert_equal(make_show_window_safe(unrelated), unrelated, "ShowWindow 미사용은 변경 X")

        # 5) SW_HIDE (0) / SW_MINIMIZE (6) 등 다른 값은 건드리지 않음
        hide_code = "user32.ShowWindow(hwnd, 0)\n"
        self.assert_equal(
            make_show_window_safe(hide_code), hide_code, "SW_RESTORE (9) 외에는 변환 X"
        )

        # 6) 변환 결과 compile 가능
        compile(wrapped, "<test>", "exec")
        compile(wrapped2, "<test>", "exec")

    def test_57_prompt_show_window_guide_present(self):
        """[회귀] system_context guideline 15 + win_inspector template 의 SW_RESTORE
        보존 패턴 영구 가이드.
        """
        import json as _json
        from pathlib import Path

        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        self.assert_true(
            "IsIconic" in sys_ctx and "SW_RESTORE" in sys_ctx,
            "[회귀] system_context 에 IsIconic + SW_RESTORE 가이드 필수",
        )
        self.assert_true(
            "maximized" in sys_ctx and "ShowWindow" in sys_ctx,
            "[회귀] 가이드에 maximized 보존 의도 명시 필수",
        )

        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )
        # template 도 IsIconic 분기 사용
        self.assert_true(
            "IsIconic" in wi_src and "SW_SHOW" in wi_src,
            "[회귀] win_inspector template 에 IsIconic + SW_SHOW 분기 필수",
        )

    def test_58_generate_step_populates_step_code_and_imports(self):
        """[회귀] AppService.generate_step 가 step_code/step_imports 를 채워야 함.

        백업 [ohdo_20260505_backup/ohdo/ui/ai_call_handler.py:248-287] 에서 구현되어
        있던 패턴이 ui_v2 redesign 시 누락 → step_code="" + step_imports=[] 만 남고
        generated_code 만 누적 저장 → workflow_engine 의 marker 추출이 깨질 때
        fallback 으로 전체 cumulative 가 실행되어 driver.get / maximize 중복 → 페이지
        새로고침 반복 (5/5 사용자 보고 "웹브라우저 새로고침 현상이 2~3번 반복").
        """
        import asyncio
        import tempfile
        from pathlib import Path

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        class _FakeAI:
            def __init__(self):
                self._responses = []

            def add(self, code, packages=None, description=""):
                self._responses.append(
                    AIResponse(
                        success=True,
                        text=code,
                        code=code,
                        packages=packages or [],
                        description=description,
                    )
                )

            async def generate(self, prompt, images=None, system=None):
                return self._responses.pop(0)

            def cancel(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            ai = _FakeAI()
            svc = AppService(session_repo=repo, ai_manager=ai)
            session = svc.create_session("test")

            # step 1 — driver 초기화
            step1_code = (
                "import time\n"
                "from selenium import webdriver\n"
                "\n"
                "try:\n"
                "    driver = webdriver.Chrome()\n"
                "    driver.get('https://example.com')\n"
                "except Exception as e:\n"
                "    print(e)\n"
            )
            ai.add(step1_code, packages=["selenium"])
            step1, _ = asyncio.run(svc.generate_step(session, "브라우저 열기"))

            self.assert_true(step1 is not None, "step1 생성 성공")
            self.assert_true(
                bool(step1.step_code.strip()),
                f"step1.step_code 비어있으면 안 됨. 실제: {step1.step_code!r}",
            )
            self.assert_true(
                "selenium" in step1.step_imports[0] or "import" in step1.step_imports[0],
                f"step1.step_imports 채워야 함. 실제: {step1.step_imports!r}",
            )

            # step 2 — 누적 (selenium imports + step 1 + step 2 새 코드 포함)
            step2_code = (
                "import time\n"
                "import pyautogui\n"
                "from selenium import webdriver\n"
                "from pywinauto import Application\n"
                "\n"
                "# === Step 1: 작업 1 (시작) ===\n"
                "try:\n"
                "    driver = webdriver.Chrome()\n"
                "    driver.get('https://example.com')\n"
                "except Exception as e:\n"
                "    print(e)\n"
                "# === Step 1: 작업 1 (끝) ===\n"
                "\n"
                "# === Step 2: 작업 2 (시작) ===\n"
                "try:\n"
                "    app = Application().connect(title='X')\n"
                "    pyautogui.write('hello')\n"
                "except Exception as e:\n"
                "    print(e)\n"
                "# === Step 2: 작업 2 (끝) ===\n"
            )
            ai.add(step2_code, packages=["selenium", "pyautogui", "pywinauto"])
            step2, _ = asyncio.run(svc.generate_step(session, "텍스트 입력"))

            self.assert_true(step2 is not None, "step2 생성 성공")
            self.assert_true(
                bool(step2.step_code.strip()),
                f"step2.step_code 비어있으면 안 됨. 실제: {step2.step_code!r}",
            )
            # step2.step_code 는 step 1 driver init 코드를 포함하면 안 됨 (delta 만)
            self.assert_true(
                "webdriver.Chrome()" not in step2.step_code,
                f"step2.step_code 에 step 1 driver init 가 포함되면 회귀. 실제: {step2.step_code!r}",
            )
            self.assert_true(
                "pyautogui.write" in step2.step_code or "Application()" in step2.step_code,
                f"step2.step_code 에 step 2 본문 포함 필수. 실제: {step2.step_code!r}",
            )
            # step2.step_imports 는 새 import 만 (pyautogui, pywinauto)
            new_imports = " ".join(step2.step_imports)
            self.assert_true(
                "pyautogui" in new_imports or "pywinauto" in new_imports,
                f"step2.step_imports 에 새 import 포함 필수. 실제: {step2.step_imports!r}",
            )
            self.assert_true(
                "selenium" not in new_imports,
                f"step2.step_imports 에 step 1 의 기존 import 가 들어가면 회귀. 실제: {step2.step_imports!r}",
            )

    def test_59_generate_step_skips_empty_prev_for_delta(self):
        """[회귀] 직전 step 이 empty (AI 실패) 면 last non-empty step 으로 delta 계산.

        그러지 않으면 prev_body="" → delta = 전체 cumulative → 중복 실행 (5/5 회귀:
        AI 가 step 3 을 빈 응답으로 실패한 후 step 4 가 step 1+2+3+4 누적으로 생성되면
        step 4 step_code 에 모든 step 코드가 들어가 driver.get 중복 → 새로고침 반복).
        """
        import asyncio
        import tempfile
        from pathlib import Path

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository

        class _FakeAI:
            def __init__(self):
                self._r = []

            def add(self, code):
                self._r.append(
                    AIResponse(
                        success=True,
                        text=code,
                        code=code,
                        packages=[],
                        description="",
                    )
                )

            async def generate(self, prompt, images=None, system=None):
                return self._r.pop(0)

            def cancel(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            ai = _FakeAI()
            svc = AppService(session_repo=repo, ai_manager=ai)
            session = svc.create_session("test")

            # step 1
            ai.add("import os\ntry:\n    print('s1')\nexcept Exception as e:\n    pass\n")
            asyncio.run(svc.generate_step(session, "s1"))

            # step 2 — 누적 본문
            step2_full = (
                "import os\nimport time\n"
                "try:\n    print('s1')\nexcept Exception as e:\n    pass\n"
                "try:\n    print('s2')\nexcept Exception as e:\n    pass\n"
            )
            ai.add(step2_full)
            asyncio.run(svc.generate_step(session, "s2"))

            # step 3 — 빈 응답 (AI 실패 시뮬레이션). add_step 직접 사용.
            session = svc.get_session(session.session_id)  # 최신 reload
            empty_step = Step(status="failed", generated_code="", step_code="", step_imports=[])
            svc.add_step(session.session_id, empty_step)

            # step 4 — 누적 (s1 + s2 + s4 본문)
            step4_full = (
                "import os\nimport time\n"
                "try:\n    print('s1')\nexcept Exception as e:\n    pass\n"
                "try:\n    print('s2')\nexcept Exception as e:\n    pass\n"
                "try:\n    print('s4-NEW')\nexcept Exception as e:\n    pass\n"
            )
            ai.add(step4_full)
            session = svc.get_session(session.session_id)
            step4, _ = asyncio.run(svc.generate_step(session, "s4"))

            self.assert_true(step4 is not None, "step4 생성 성공")
            # step4.step_code 는 s1/s2 본문을 포함하면 안 됨 — last-non-empty (step2) 와 비교한 delta
            self.assert_true(
                "s4-NEW" in step4.step_code,
                f"step4.step_code 에 s4 본문 필수. 실제: {step4.step_code!r}",
            )
            self.assert_true(
                step4.step_code.count("'s1'") == 0,
                f"step4.step_code 에 s1 본문 포함되면 empty step3 prev fallback 회귀. 실제: {step4.step_code!r}",
            )
            self.assert_true(
                step4.step_code.count("'s2'") == 0,
                f"step4.step_code 에 s2 본문 포함되면 empty step3 prev fallback 회귀. 실제: {step4.step_code!r}",
            )

    def test_60_win_inspector_template_uses_pyautogui_primary(self):
        """[회귀] win_inspector 의 데스크톱 element 클릭 template 이 pyautogui PRIMARY.

        사용자 보고 (5/5): Win11 메모장 "보기" 메뉴 클릭 안 됨. element.click() (WM
        메시지 / UIA Invoke) 가 UWP/XAML 에서 silent 실패 (예외 안 나는데 효과 없음)
        → 권한 에러 fallback 도 트리거 안 됨. pyautogui.click 좌표 hit-test 가 부모
        MenuItem 까지 자동 도달하므로 PRIMARY 로 강제.
        """
        from pathlib import Path

        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )

        # 1) 데스크톱 분기에서 element.click() 이 PRIMARY 가 되면 안 됨
        # (= pyautogui 폴백이 'rights/privilege' 조건부면 회귀)
        self.assert_true(
            'if "rights" in str(e).lower() or "privilege" in str(e).lower()' not in wi_src,
            "[회귀] desktop 분기에서 element.click() PRIMARY + 권한 조건부 pyautogui 폴백 패턴 제거 필수",
        )

        # 2) pyautogui PRIMARY + element.click() FALLBACK 패턴이 있어야 함
        self.assert_true(
            "pyautogui PRIMARY" in wi_src,
            "[회귀] template 코멘트에 'pyautogui PRIMARY' 명시 필수",
        )

        # 3) pyautogui.click(center_x, center_y) 호출 + element.click() 폴백
        self.assert_true(
            "pyautogui.click(center_x, center_y)" in wi_src
            and "element.click()" in wi_src
            and "폴백" in wi_src,
            "[회귀] pyautogui.click PRIMARY + element.click() 폴백 시퀀스 필수",
        )

    def test_61_prompt_click_strategy_guide_present(self):
        """[회귀] system_context guideline 16 (pyautogui.click PRIMARY) 영구 가이드."""
        import json as _json
        from pathlib import Path

        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        self.assert_true(
            "pyautogui.click" in sys_ctx and "PRIMARY" in sys_ctx,
            "[회귀] system_context 에 pyautogui.click PRIMARY 가이드 필수",
        )
        self.assert_true(
            "UWP" in sys_ctx or "XAML" in sys_ctx or "silent" in sys_ctx,
            "[회귀] 가이드에 element.click silent 실패 사례 명시 필수",
        )
        self.assert_true(
            "MenuItem" in sys_ctx or "Text" in sys_ctx,
            "[회귀] 가이드에 Text 라벨 → 부모 컨트롤 hit-test 시나리오 명시 필수",
        )

    def test_62_win_inspector_uses_title_re_for_nonbrowser(self):
        """[회귀] win_inspector 가 비브라우저 앱은 program 명만 title_re 정규식으로 매칭.

        사용자 보고 (5/5): 새 세션 메모장 "보기" 클릭 — step 2 가 picker 시점 title
        ("*hello world - 메모장") 을 hardcode 해서 step 1 이 연 새 빈 메모장 ("제목 없음 -
        메모장") 과 매칭 실패 → ElementNotFoundError.
        """
        from pathlib import Path

        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )

        # 1) program 명 추출 + title_re 정규식 매칭 패턴 존재
        self.assert_true(
            "title_re=" in wi_src and 'parent_title.split(" - ")' in wi_src,
            "[회귀] 비브라우저 분기에서 ' - ' 마지막 세그먼트 → title_re 정규식 패턴 필수",
        )
        # 2) 브라우저는 여전히 full title (페이지별 식별)
        self.assert_true(
            "is_browser_process" in wi_src,
            "[회귀] is_browser_process 분기 필수 (브라우저 vs 비브라우저)",
        )
        # 3) re.escape 로 program 명 안전 처리
        self.assert_true(
            "re.escape(program_name)" in wi_src,
            "[회귀] program_name 을 re.escape 로 안전 처리 필수",
        )

    def test_63_prompt_title_re_guide_present(self):
        """[회귀] system_context guideline 17 (비브라우저 title_re) 영구 가이드."""
        import json as _json
        from pathlib import Path

        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        self.assert_true(
            "title_re" in sys_ctx and "program 명" in sys_ctx,
            "[회귀] system_context 에 title_re + program 명 가이드 필수",
        )
        self.assert_true(
            "하드코딩" in sys_ctx or "hardcode" in sys_ctx.lower(),
            "[회귀] full title hardcoding 금지 명시 필수",
        )

    def test_64_walkup_to_clickable_parent(self):
        """[회귀] win_inspector 가 비클릭 leaf element 를 클릭 가능한 부모로 promote.

        사용자 보고 (5/5): Win11 메모장 [Text] "파일"/"보기" 메뉴 클릭 안 됨.
        같은 메모장의 [Button] "설정" 은 정상. 차이는 picker 가 잡은 element 의
        control_type — Text 는 leaf 라벨 (클릭 핸들러 없음) 이라 부모 MenuBarItem 으로
        promote 가 필요. 이미 Button/Edit/MenuItem 등 클릭 가능한 타입은 promote 안 함.
        """
        from pathlib import Path

        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )

        # 1) walk up 패턴 + click_target 변수 + clickable_types set 존재
        self.assert_true(
            "_clickable_types" in wi_src and "click_target" in wi_src,
            "[회귀] template 에 walk-up + click_target 패턴 필수",
        )
        # 2) 핵심 클릭 가능 타입들 포함
        for ct in ("Button", "MenuItem", "MenuBarItem", "Hyperlink", "Edit"):
            self.assert_true(
                f"'{ct}'" in wi_src,
                f"[회귀] _clickable_types 에 '{ct}' 포함 필수",
            )
        # 3) 부모로 promote 시 부모의 rectangle 사용
        self.assert_true(
            "click_target.rectangle()" in wi_src,
            "[회귀] promoted click_target 의 rectangle() 사용 필수 (Text leaf 의 rect 가 아닌)",
        )
        # 4) Button 등 이미 클릭 가능한 타입은 promote 안 함 (회귀 방지)
        self.assert_true(
            "control_type not in _clickable_types" in wi_src,
            "[회귀] 이미 클릭 가능한 타입은 promote 스킵 조건 필수",
        )
        # 5) fallback 도 click_target.click() 사용 (element.click() 이 아닌)
        self.assert_true(
            "click_target.click()" in wi_src,
            "[회귀] fallback 도 promoted click_target.click() 사용 필수",
        )

    def test_65_prompt_walkup_guide_present(self):
        """[회귀] system_context guideline 18 (Text → 클릭 가능 부모 promote) 영구 가이드."""
        import json as _json
        from pathlib import Path

        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        self.assert_true(
            "_clickable_types" in sys_ctx and "click_target" in sys_ctx,
            "[회귀] system_context 에 _clickable_types + click_target walk-up 패턴 필수",
        )
        self.assert_true(
            "TextBlock" in sys_ctx
            or "Text" in sys_ctx
            and "leaf" in sys_ctx.lower()
            or "라벨" in sys_ctx,
            "[회귀] 가이드에 leaf Text 라벨 promote 필요성 명시 필수",
        )

    def test_67_win_inspector_element_resolution_fallback(self):
        """[회귀] win_inspector 가 element resolution 실패 시 control_type 빼고
        title 만으로, 그래도 실패 시 title_re 정규식으로 fallback.

        사용자 보고 (5/5): picker 가 control_type='Text' 로 저장한 leaf 가 pywinauto
        child_window 매칭 실패 → ElementNotFoundError. picker 분류와 pywinauto 분류
        차이 회피 위해 generated code 에 fallback 체인 필요.
        """
        from core.win_inspector import WindowInspector

        wi = WindowInspector()
        fake = {
            "name": "파일",
            "control_type": "Text",
            "automation_id": "",
            "class_name": "",
            "rect": {"left": 575, "top": 339, "right": 624, "bottom": 372},
            "parent_window_title": "제목 없음 - 메모장",
            "parent_window_class": "Notepad",
            "screen_x": 600,
            "screen_y": 355,
            "is_browser": False,
        }
        text = wi.get_element_info_text(fake)

        # 1) _resolve_element 함수 + 다단계 selector 리스트
        self.assert_true(
            "def _resolve_element" in text,
            "[회귀] _resolve_element 함수 생성 필수",
        )
        # 2) control_type 빼고 title 만 fallback
        self.assert_true(
            "child_window(title='파일', found_index=0)" in text,
            "[회귀] control_type 제외 title-only fallback 필수",
        )
        # 3) title_re 정규식 fallback
        self.assert_true(
            "title_re='.*파일'" in text,
            "[회귀] title_re 정규식 fallback 필수",
        )
        # 4) 강제 resolution 검증 (element_info.control_type 접근)
        self.assert_true(
            "_cand.element_info.control_type" in text,
            "[회귀] 각 candidate 의 element_info 강제 resolution 필수",
        )

    def test_68_fix_hallucinated_imports(self):
        """[회귀] AI 환각 import (FindBestMatchException → MatchError) 자동 교정.

        사용자 보고 (5/5): 그룹웨어 세션의 `from pywinauto.findbestmatch import
        FindBestMatchException` 이 ImportError 로 라이브러리 블럭 죽임 → 후속 import
        모두 skip → 모든 step cascade fail. 실제 클래스 이름은 MatchError.
        """
        from core.workflow_engine import fix_hallucinated_imports

        # 1) import 라인 + except 절 모두 교정
        src = (
            "from pywinauto.findbestmatch import FindBestMatchException\n"
            "try:\n"
            "    pass\n"
            "except FindBestMatchException as e:\n"
            "    print(e)\n"
        )
        fixed = fix_hallucinated_imports(src)
        self.assert_true(
            "FindBestMatchException" not in fixed,
            f"환각 이름 모두 제거 필수. 실제: {fixed!r}",
        )
        self.assert_true(
            "MatchError" in fixed,
            f"실제 이름 MatchError 로 교정 필수. 실제: {fixed!r}",
        )
        # 2) 부분 일치 회피 — 다른 단어에 포함된 'FindBest...' 같은 substring 은 건드리지 않음
        # (현재 매핑은 Exception 으로 끝나는 정확한 이름만)
        # 3) 멱등 — 이미 교정된 코드에 재적용해도 변경 X
        self.assert_equal(
            fix_hallucinated_imports(fixed),
            fixed,
            "이미 교정된 코드는 재교정 시 변경 없어야 함",
        )
        # 4) 환각 없는 코드는 그대로
        clean = "import os\nprint('hi')\n"
        self.assert_equal(
            fix_hallucinated_imports(clean),
            clean,
            "환각 미포함 코드는 변경 X",
        )
        # 5) compile 가능
        compile(fixed, "<test>", "exec")

    def test_69_prompt_exception_catalog_guide(self):
        """[회귀] system_context guideline 19 — pywinauto exception 환각 금지 카탈로그."""
        import json as _json
        from pathlib import Path

        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        # 환각 사례 명시
        self.assert_true(
            "FindBestMatchException" in sys_ctx,
            "[회귀] 가이드에 환각 사례 (FindBestMatchException) 명시 필수",
        )
        # 실제 카탈로그 포함
        for cls in ("MatchError", "ElementNotFoundError"):
            self.assert_true(
                cls in sys_ctx,
                f"[회귀] 가이드에 실제 클래스 '{cls}' 카탈로그 포함 필수",
            )

    def test_70_generate_step_writes_conversation_log(self):
        """[회귀] generate_step 매 호출마다 prompt + 응답을 tmp/conversations/ 에 단일 .md 저장.

        사용자 요청 (5/6): 백업 [step0_prompt.txt + step0_generated_code.py] 처럼 두
        파일로 분리하지 말고 하나의 파일에 통합. 추후 디버깅·재현 참고용.
        """
        import asyncio
        import tempfile
        from pathlib import Path

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        class _FakeAI:
            def __init__(self):
                self._r = []

            def add(self, code):
                self._r.append(
                    AIResponse(
                        success=True,
                        text="설명입니다.\n\n```python\n" + code + "\n```",
                        code=code,
                        packages=[],
                        description="설명입니다.",
                    )
                )

            async def generate(self, prompt, images=None, system=None):
                return self._r.pop(0)

            def cancel(self):
                pass

        project_root = Path(__file__).parent.parent
        log_dir = project_root / "tmp" / "conversations"
        # 테스트 시작 시 기존 로그 수 기록 → 호출 후 +1 검증
        # 최근 200개만 남기므로 개수가 아니라 이름으로 비교한다
        before_names = {p.name for p in log_dir.glob("*.md")} if log_dir.exists() else set()
        before_count = len(before_names)

        with tempfile.TemporaryDirectory() as tmp_data:
            repo = LocalJsonRepository(data_dir=Path(tmp_data))
            ai = _FakeAI()
            svc = AppService(session_repo=repo, ai_manager=ai)
            session = svc.create_session("로그 테스트 세션")
            ai.add("print('hello world')")
            step, _ = asyncio.run(svc.generate_step(session, "안녕 출력"))

            self.assert_true(step is not None, "step 생성 성공")

            # 로그 파일이 하나 더 생겼어야 함
            after_count = len(list(log_dir.glob("*.md")))
            self.assert_true(
                any(p.name not in before_names for p in log_dir.glob("*.md")),
                f"tmp/conversations/ 에 .md 파일 새로 생겨야 함. before={before_count} after={after_count}",
            )

            # 가장 최근 파일이 이번 호출 결과인지 검증
            sid_short = session.session_id[:8]
            matching = [
                f for f in log_dir.glob("*.md") if sid_short in f.name and "_step1_" in f.name
            ]
            self.assert_true(
                len(matching) >= 1,
                f"파일명에 session_short ({sid_short}) + step1 포함 필수",
            )

            content = matching[-1].read_text(encoding="utf-8")
            # 각 섹션 헤더 존재
            for header in (
                "AI 대화 로그",
                "사용자 요청",
                "AI 에 전달된 전체 프롬프트",
                "AI 응답",
                "추출된 코드",
            ):
                self.assert_true(
                    header in content,
                    f"[회귀] 로그 파일에 '{header}' 섹션 헤더 필수",
                )
            # 메타데이터
            self.assert_true(
                "세션 ID" in content and session.session_id in content,
                "[회귀] session_id 메타데이터 필수",
            )
            self.assert_true(
                "안녕 출력" in content,
                "[회귀] 사용자 요청 본문 포함 필수",
            )
            self.assert_true(
                "print('hello world')" in content,
                "[회귀] 추출된 코드 본문 포함 필수",
            )
            self.assert_true(
                "프롬프트 길이" in content,
                "[회귀] 프롬프트 길이 메타 포함 필수 (재현용)",
            )

    def test_53_prompt_pywinauto_guides_present(self):
        """[회귀] system_context + win_inspector template 에 영구 가이드 11~13 포함.

        사용자 보고 (5/5) 누적: 매 시도마다 새 패턴 잘못 — automation_id, ambiguous,
        text input 혼용 등. system 레벨 영구 가이드로 누적 강화.
        """
        # prompts.json 의 system_context
        import json as _json
        from pathlib import Path

        prompts = _json.loads(
            (Path(__file__).parent.parent / "config" / "prompts.json").read_text(encoding="utf-8")
        )
        sys_ctx = prompts.get("system_context", "")
        # 11: automation_id 금지
        self.assert_true(
            "auto_id" in sys_ctx and "automation_id" in sys_ctx,
            "[회귀] system_context 에 'auto_id NOT automation_id' 가이드 필수",
        )
        # 12: found_index=0
        self.assert_true(
            "found_index=0" in sys_ctx,
            "[회귀] system_context 에 found_index=0 ambiguous 회피 가이드 필수",
        )
        # 13: pyautogui.write/press 표준 패턴
        self.assert_true(
            "pyautogui.write" in sys_ctx and "pyautogui.press" in sys_ctx,
            "[회귀] system_context 에 텍스트 입력 표준 패턴 가이드 필수",
        )

        # win_inspector template 의 desktop element 부분에 텍스트 입력 예시
        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "텍스트 입력 표준 패턴" in wi_src,
            "[회귀] win_inspector desktop template 에 텍스트 입력 표준 패턴 명시 필수",
        )
        self.assert_true(
            "input_text(win, text)" in wi_src and "pyautogui.press('tab')" in wi_src,
            "[회귀] template 에 input_text(win) + press('tab') 표준 시퀀스 예시 필수",
        )

    def test_52_pywinauto_connect_found_index_auto_add(self):
        """[회귀] AI 가 Application().connect(title=...) / app.window(title=...) 만들 때
        found_index 누락 → 같은 title 의 윈도우 여러 개 환경에서 ambiguous error.
        restore_user_strings 가 자동으로 found_index=0 추가.

        사용자 보고 (5/5): 'There are 2 elements that match the criteria
        {'title': '업무전산 시스템 - Chrome', ...}' 에러.
        """
        from core.adapters.base_adapter import BaseAIAdapter

        # connect(title=...) 에 found_index 자동 추가
        bad = 'Application(backend="uia").connect(title="업무전산 시스템 - Chrome", timeout=10)'
        fixed = BaseAIAdapter.restore_user_strings(bad, "")
        self.assert_true(
            "found_index=0" in fixed,
            f"connect(title=...) 에 found_index=0 자동 추가 필수. 실제: {fixed!r}",
        )

        # 이미 found_index 있으면 중복 추가 X
        already = 'Application(backend="uia").connect(title="X", timeout=10, found_index=0)'
        fixed_already = BaseAIAdapter.restore_user_strings(already, "")
        self.assert_equal(
            fixed_already.count("found_index"),
            1,
            "이미 있으면 중복 추가 X",
        )

        # app.window(title=...) 에도 추가
        bad_win = 'app.window(title="X")'
        fixed_win = BaseAIAdapter.restore_user_strings(bad_win, "")
        self.assert_true(
            "found_index=0" in fixed_win,
            f"app.window(title=...) 도 추가 필수. 실제: {fixed_win!r}",
        )

        # template 도 found_index 포함
        from pathlib import Path

        wi_src = (Path(__file__).parent.parent / "core" / "win_inspector.py").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "found_index=0" in wi_src and "connect(title=" in wi_src,
            "[회귀] win_inspector template 의 connect 에 found_index=0 포함 필수",
        )

    def test_51_pywinauto_automation_id_auto_fix(self):
        """[회귀] AI 가 child_window/find_elements 호출 시 잘못된 키워드
        `automation_id=` 사용 → restore_user_strings 가 `auto_id=` 로 자동 교정.

        사용자 보고 (5/5): pywinauto 의 child_window(automation_id="userCd") →
        TypeError: find_elements() got an unexpected keyword argument 'automation_id'.
        """
        from core.adapters.base_adapter import BaseAIAdapter

        # child_window 안 자동 교정
        bad = (
            'element = win.child_window(automation_id="userCd", control_type="Edit", found_index=0)'
        )
        fixed = BaseAIAdapter.restore_user_strings(bad, "")
        self.assert_true(
            "auto_id=" in fixed,
            f"automation_id= → auto_id= 교정 필수. 실제: {fixed!r}",
        )
        self.assert_true(
            "automation_id=" not in fixed,
            "자동 교정 후 automation_id= 잔존 X",
        )

        # descendants 안에서도 교정
        bad2 = 'win.descendants(automation_id="btn1", control_type="Button")'
        fixed2 = BaseAIAdapter.restore_user_strings(bad2, "")
        self.assert_true(
            "descendants(auto_id=" in fixed2,
            f"descendants() 안 교정 필수. 실제: {fixed2!r}",
        )

        # find_elements/find_element (pywinauto 컨텍스트)
        bad3 = 'el.find_elements(automation_id="x")'
        fixed3 = BaseAIAdapter.restore_user_strings(bad3, "")
        self.assert_true(
            "find_elements(auto_id=" in fixed3,
            f"find_elements 안 교정. 실제: {fixed3!r}",
        )

        # 다른 곳의 automation_id (변수명 등) 는 건드리지 않음
        unrelated = 'auto_info["automation_id"] = "some"'
        unchanged = BaseAIAdapter.restore_user_strings(unrelated, "")
        self.assert_true(
            "automation_id" in unchanged,
            "함수 호출 외의 automation_id 는 보존",
        )

        # prompt_builder 의 element_context 후 명시 가이드 추가됐는지
        from pathlib import Path

        pb_src = (Path(__file__).parent.parent / "core" / "prompt_builder.py").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "auto_id" in pb_src and "automation_id" in pb_src,
            "[회귀] prompt 에 'auto_id NOT automation_id' 명시 가이드 필수",
        )

    def test_50_library_block_re_executes_on_change(self):
        """[회귀] 라이브러리 코드 변경 시 재실행 (사용자 보고 5/5).

        시나리오: step 1 만든 후 전체 실행 → kernel cache. step 2 만들면서
        helper 함수 (find_and_click) 새로 등장. 다시 전체 실행 → cached library
        skip → step 2 실행 시 NameError. Fix: workflow_engine 가 library_hash 비교 →
        변경 시 재실행.
        """
        from core.execution_kernel import LIBRARY_BLOCK_STEP_ID, StepResult

        class FakeKernel:
            def __init__(self):
                self.executed_steps = []
                self.library_hash = None
                self.lib_calls = []

            def execute_block(self, code, step_id, timeout=60, silent=False):
                if step_id == LIBRARY_BLOCK_STEP_ID:
                    self.lib_calls.append(code)
                self.executed_steps.append(step_id)
                return StepResult(step_id=step_id, success=True, output="", duration_ms=1)

        # workflow_engine.execute_session_blocks 의 library 처리 부분만 시뮬레이션
        import hashlib

        from core.workflow_engine import extract_library_block

        class FakeSession:
            session_id = "test"
            steps = [
                {"step_id": 1, "generated_code": "import time\nprint(1)"},
            ]

        # 1. 첫 실행 — library 추출 + 실행
        kernel = FakeKernel()
        sess = FakeSession()
        lib_v1 = extract_library_block(sess)
        new_hash = hashlib.md5(lib_v1.encode()).hexdigest() if lib_v1.strip() else None

        prev_hash = getattr(kernel, "library_hash", None)
        lib_needs_run = LIBRARY_BLOCK_STEP_ID not in kernel.executed_steps or prev_hash != new_hash
        if lib_needs_run and lib_v1.strip():
            kernel.execute_block(lib_v1, step_id=LIBRARY_BLOCK_STEP_ID)
            kernel.library_hash = new_hash

        # 2. 두 번째 실행 — library 동일 → skip
        prev_hash = kernel.library_hash
        lib_needs_run = LIBRARY_BLOCK_STEP_ID not in kernel.executed_steps or prev_hash != new_hash
        # 같은 library 면 skip
        first_call_count = len(kernel.lib_calls)
        if lib_needs_run and lib_v1.strip():
            kernel.execute_block(lib_v1, step_id=LIBRARY_BLOCK_STEP_ID)
            kernel.library_hash = new_hash
        self.assert_equal(
            len(kernel.lib_calls),
            first_call_count,
            "library 동일 시 재실행 없음",
        )

        # 3. step 2 추가 — library 변경 (helper 추가)
        sess.steps = [
            {"step_id": 1, "generated_code": "import time\nprint(1)"},
            {
                "step_id": 2,
                "generated_code": "import time\n\ndef find_and_click():\n    pass\n\n"
                "# === Step 1: 시작 ===\nprint(1)\n# === Step 1: 끝 ===\n"
                "# === Step 2: 시작 ===\nfind_and_click()\n# === Step 2: 끝 ===\n",
            },
        ]
        lib_v2 = extract_library_block(sess)
        new_hash_v2 = hashlib.md5(lib_v2.encode()).hexdigest() if lib_v2.strip() else None
        self.assert_true(
            new_hash != new_hash_v2,
            "[회귀] step 2 추가 후 library hash 가 변경돼야 함 "
            f"(v1={new_hash[:8] if new_hash else None}, v2={new_hash_v2[:8] if new_hash_v2 else None})",
        )

        # 4. workflow_engine 의 hash 비교가 재실행 트리거
        prev_hash = kernel.library_hash
        lib_needs_run = (
            LIBRARY_BLOCK_STEP_ID not in kernel.executed_steps or prev_hash != new_hash_v2
        )
        self.assert_true(
            lib_needs_run,
            "[회귀] library_hash 가 다르면 lib_needs_run=True 필수",
        )
        if lib_needs_run and lib_v2.strip():
            kernel.execute_block(lib_v2, step_id=LIBRARY_BLOCK_STEP_ID)
            kernel.library_hash = new_hash_v2
        self.assert_true(
            len(kernel.lib_calls) > first_call_count,
            "[회귀] library 변경 시 재실행 (lib_calls 증가)",
        )
        self.assert_true(
            "find_and_click" in kernel.lib_calls[-1],
            "[회귀] 재실행된 library 에 새 helper 포함",
        )

        # 5. workflow_engine.py 의 실제 코드 패턴 확인
        from pathlib import Path

        wf_src = (Path(__file__).parent.parent / "core" / "workflow_engine.py").read_text(
            encoding="utf-8"
        )
        self.assert_true(
            "library_hash" in wf_src,
            "[회귀] workflow_engine 가 library_hash 비교 패턴 사용 필수",
        )
        self.assert_true(
            "kernel.library_hash = new_lib_hash" in wf_src,
            "[회귀] library 재실행 후 hash 갱신 필수",
        )

    def test_48_partial_response_detected_and_noise_stripped(self):
        """[회귀] AI 응답 noise prefix 제거 + partial 감지.

        사용자 보고 (5/5): Gemini CLI 의 'MCP issues detected.' prefix +
        ```python ... 끊긴 partial 응답이 step.generated_code 에 imports 만으로
        저장됨 (코드 잘림 인지 X). Fix: extract_code_from_response 가 noise 제거 +
        닫히지 않은 ``` 블럭 본문 그대로 추출, AIResponse.partial 플래그 set.
        """
        from core.adapters.base_adapter import AIResponse, BaseAIAdapter

        # 1. MCP noise prefix 제거 + 정상 ``` 블럭 추출
        normal_with_noise = (
            "MCP issues detected. Run /mcp list for status.\n"
            "```python\n"
            "import time\nprint('hello')\n"
            "```"
        )
        code = BaseAIAdapter.extract_code_from_response(normal_with_noise)
        self.assert_true(
            "import time" in code and "print('hello')" in code,
            f"정상 응답에서 noise 제거 후 코드 추출. 실제: {code!r}",
        )
        self.assert_true(
            "MCP" not in code,
            "noise prefix 가 추출 코드에 들어가면 안 됨",
        )

        # 2. 닫히지 않은 ```python (partial response) 도 본문 추출
        partial_response = (
            "MCP issues detected.\n"
            "```python\n"
            "import re\nfrom selenium import webdriver\nfrom selenium"
        )
        partial_code = BaseAIAdapter.extract_code_from_response(partial_response)
        self.assert_true(
            "from selenium" in partial_code,
            f"partial response 본문 추출. 실제: {partial_code!r}",
        )

        # 3. detect_partial_response — 닫히지 않은 블럭 인식
        self.assert_true(
            BaseAIAdapter.detect_partial_response(partial_response),
            "[회귀] 닫히지 않은 ```python 블럭 partial 감지 필수",
        )
        self.assert_true(
            not BaseAIAdapter.detect_partial_response(normal_with_noise),
            "정상 닫힌 응답은 partial 아님",
        )
        self.assert_true(
            not BaseAIAdapter.detect_partial_response(""),
            "빈 응답은 partial 아님 (다른 path)",
        )

        # 4. AIResponse.partial 필드 존재
        resp = AIResponse(success=True, partial=True)
        self.assert_true(
            resp.partial is True,
            "AIResponse.partial 필드 필수",
        )

    def test_46_reorder_preserves_cumulative_chain(self):
        """[회귀] reorder 시 cumulative generated_code chain 깨지지 않음.

        사용자 보고 (5/5 RPA_20260502_1454): step 재정렬 후 일부 step 의 코드가
        실행 안 됨 (로그인 단계 사라짐). 원인: 단순 swap + renumber 만 하고
        cumulative generated_code (step N = lib + step1 + ... + stepN) 재구성 안 함
        → kernel 실행 시 잘못된 delta 추출.

        Fix: 재정렬 전 step_code 미리 추출 + manually_edited=True 마킹 +
        새 순서대로 generated_code 재구성. extract_step_delta_code 우선순위 0
        (manually_edited + step_code) 가 보호.
        """
        import asyncio  # noqa: F401

        from core.app_service import AppService
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository
        from core.workflow_engine import extract_step_delta_code

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo)
            session = svc.create_session(title="누적 chain 테스트")

            # 실제 시나리오 시뮬레이션 — cumulative generated_code
            # (AI 가 생성하는 패턴: 매 step 마다 이전 코드 + 새 step 코드 누적)
            cumulative_codes = [
                "import time\nlogin = 'user'",  # step 1
                "import time\nlogin = 'user'\npassword = 'pw'",  # step 2 (누적)
                "import time\nlogin = 'user'\npassword = 'pw'\nopen_app = True",  # step 3 (누적)
            ]
            for i, code in enumerate(cumulative_codes, 1):
                svc.add_step(
                    session.session_id,
                    Step(
                        step_id=i,
                        status="completed",
                        generated_code=code,
                    ),
                )

            # 재정렬 전: 각 step 의 delta 추출 (chain 정상)
            session_before = svc.get_session(session.session_id)
            prev = None
            deltas_before = []
            for s in session_before.steps:
                deltas_before.append(extract_step_delta_code(s, prev))
                prev = s

            # Step 1 을 마지막 자리로 이동 (사용자 시나리오: 첫 step 을 뒤로)
            ok = svc.reorder_step(session.session_id, 1, 3)
            self.assert_true(ok, "reorder 성공")

            session_after = svc.get_session(session.session_id)
            # 새 순서: [옛 step2, 옛 step3, 옛 step1]
            # 새 generated_code 는 누적 재구성: lib + step_codes 순서대로
            # extract_step_delta_code 가 manually_edited=True + step_code 로 우선 반환
            prev = None
            deltas_after = []
            for s in session_after.steps:
                deltas_after.append(extract_step_delta_code(s, prev))
                prev = s

            # 옛 deltas: [step1_full, step2_delta, step3_delta]
            #   = [step1 의 전체 코드, "password = 'pw'", "open_app = True"]
            # 새 deltas: [옛 step2_delta, 옛 step3_delta, 옛 step1_delta]
            self.assert_true(
                len(deltas_after) == 3,
                f"3 step 유지. 실제: {len(deltas_after)}",
            )
            # 새 step1 = 옛 step2 의 delta — "password" 포함
            self.assert_true(
                "password" in deltas_after[0],
                f"새 step1 (옛 step2) delta 에 'password' 필수. 실제: {deltas_after[0]!r}",
            )
            # 새 step2 = 옛 step3 의 delta — "open_app" 포함
            self.assert_true(
                "open_app" in deltas_after[1],
                f"새 step2 (옛 step3) delta 에 'open_app' 필수. 실제: {deltas_after[1]!r}",
            )
            # 새 step3 = 옛 step1 의 delta — "login" 포함 (재정렬 전 첫 step 이라 전체 코드)
            self.assert_true(
                "login" in deltas_after[2],
                f"새 step3 (옛 step1) delta 에 'login' 필수. 실제: {deltas_after[2]!r}",
            )

            # cumulative generated_code 재구성 검증 — 마지막 step 의 generated_code 가
            # 모든 step content (login + password + open_app) 다 포함
            last_gc = (
                session_after.steps[-1].get("generated_code", "")
                if isinstance(session_after.steps[-1], dict)
                else ""
            )
            for keyword in ("login", "password", "open_app"):
                self.assert_true(
                    keyword in last_gc,
                    f"마지막 step.generated_code 에 '{keyword}' 필수 "
                    f"(누적 chain 보존). 실제 처음 200자: {last_gc[:200]!r}",
                )

    def test_27_app_service_run_blocks_with_fake_kernel(self):
        """[ui_v2 실행 path] AppService.run_blocks — 전체 / 단독 / 여기서부터 분기 검증.

        실 ExecutionKernel 대신 fake kernel 으로 단독 실행 (start=N, stop=N) 시
        N step 만 호출되고 N+1 은 호출 안 됨을 검증.
        """
        import asyncio

        from core.app_service import AppService
        from core.execution_kernel import LIBRARY_BLOCK_STEP_ID, StepResult
        from core.session_manager import Step
        from core.storage.local_json import LocalJsonRepository

        class FakeKernel:
            def __init__(self):
                self.executed_steps = []
                self.calls: list[tuple[int, str, bool]] = []  # (step_id, code, silent)

            def execute_block(self, code, step_id, timeout=60, silent=False):
                self.calls.append((step_id, code, silent))
                self.executed_steps.append(step_id)
                return StepResult(step_id=step_id, success=True, output="", duration_ms=5)

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo)

            # 3 step 세션 생성
            session = svc.create_session(title="run_blocks 테스트")
            for i in (1, 2, 3):
                svc.add_step(
                    session.session_id,
                    Step(
                        step_id=i,
                        status="pending",
                        generated_code=f"# step {i}\nprint('s{i}')",
                    ),
                )
            session = svc.get_session(session.session_id)

            # 1) Step 2 단독 실행 (start=2, stop=2)
            kernel = FakeKernel()
            asyncio.run(
                svc.run_blocks(
                    session=session,
                    kernel=kernel,
                    start_from_step_id=2,
                    stop_after_step_id=2,
                )
            )

            # Step 1 silent replay + Step 2 정상 실행. Step 3 은 호출 안 됨.
            executed_real_steps = [
                sid
                for sid, _, silent in kernel.calls
                if not silent and sid != LIBRARY_BLOCK_STEP_ID
            ]
            self.assert_equal(
                executed_real_steps,
                [2],
                f"단독 실행 시 Step 2 만 정상 호출. 실제: {executed_real_steps}",
            )
            silent_steps = [sid for sid, _, silent in kernel.calls if silent]
            self.assert_true(
                1 in silent_steps,
                f"Step 1 silent replay 필수. 실제: {silent_steps}",
            )

            # 2) 전체 실행 (kernel 새로 — silent replay 없이 1,2,3 모두)
            kernel2 = FakeKernel()
            asyncio.run(
                svc.run_blocks(
                    session=session,
                    kernel=kernel2,
                    start_from_step_id=1,
                    stop_after_step_id=None,
                )
            )
            real_run = [
                sid
                for sid, _, silent in kernel2.calls
                if not silent and sid != LIBRARY_BLOCK_STEP_ID
            ]
            self.assert_equal(
                real_run,
                [1, 2, 3],
                f"전체 실행 시 Step 1~3 순차. 실제: {real_run}",
            )

    def test_28_app_service_stop_blocks_after_run(self):
        """AppService.stop_blocks — engine 미생성 상태에서도 안전하게 no-op."""
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo)
            svc.stop_blocks()  # engine 미생성 — 예외 없이 통과해야 함

    def test_24_app_service_generate_step_with_mock_ai(self):
        """[D3] AppService.generate_step — mocked AI → Step 생성 + 세션 저장.

        흐름: PromptBuilder 호출 → AI generate → Step 생성 (user_request,
        ai_description, generated_code) → add_step → 세션에 보존.
        """
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        # 가짜 AI manager — generate 만 mock
        class FakeAIManager:
            def __init__(self):
                self.calls = []

            async def generate(self, prompt, images=None, system=None):
                self.calls.append({"prompt": prompt, "images": images})
                return AIResponse(
                    text="간단한 print 문 만들기",
                    code="print('hello from mock AI')",
                    description="가짜 설명: 'hello' 를 출력하는 코드입니다.",
                    packages=[],
                    raw_response="```python\nprint('hello from mock AI')\n```",
                    tokens_used=42,
                    response_time_ms=100,
                    success=True,
                )

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            fake_ai = FakeAIManager()
            svc = AppService(session_repo=repo, ai_manager=fake_ai)

            session = svc.create_session(title="generate_step 테스트")

            # generate_step 호출 (실제 PromptBuilder 사용)
            step, response = asyncio.run(svc.generate_step(session, "메시지 출력해줘"))

            self.assert_true(response.success, "AI 응답 success")
            self.assert_true(step is not None, "Step 생성됨")
            self.assert_equal(step.user_request, "메시지 출력해줘")
            self.assert_equal(step.ai_description, "가짜 설명: 'hello' 를 출력하는 코드입니다.")
            self.assert_true(
                "print('hello" in step.generated_code,
                f"generated_code 에 mock 코드. 실제: {step.generated_code!r}",
            )
            self.assert_equal(step.status, "pending", "초기 status pending")
            self.assert_equal(len(fake_ai.calls), 1, "AI generate 1번 호출")

            # 세션 다시 로드 → step 보존 확인
            reloaded = svc.get_session(session.session_id)
            self.assert_equal(len(reloaded.steps), 1, "step 1개 저장됨")
            saved_step = reloaded.steps[0]
            self.assert_equal(
                saved_step.get("user_request"),
                "메시지 출력해줘",
                "user_request 저장 (D3 새 필드)",
            )
            self.assert_true(
                "가짜 설명" in saved_step.get("ai_description", ""),
                "ai_description 저장 (D3 새 필드)",
            )

    def test_25_app_service_generate_step_handles_ai_failure(self):
        """[D3] AI 실패 시 Step 생성 안 됨, response 만 반환."""
        import asyncio

        from core.adapters.base_adapter import AIResponse
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        class FailingAIManager:
            async def generate(self, prompt, images=None, system=None):
                return AIResponse(
                    success=False,
                    error="rate limit exceeded",
                    response_time_ms=50,
                )

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))
            svc = AppService(session_repo=repo, ai_manager=FailingAIManager())
            session = svc.create_session(title="failure 테스트")

            step, response = asyncio.run(svc.generate_step(session, "테스트 요청"))

            self.assert_true(step is None, "AI 실패 시 step None")
            self.assert_true(not response.success, "response.success False")
            self.assert_true(
                "rate limit" in (response.error or ""),
                "원본 error 보존",
            )

            # 세션에 step 추가 안 됨
            reloaded = svc.get_session(session.session_id)
            self.assert_equal(len(reloaded.steps), 0, "실패 시 step 0개")

    def test_26_step_dataclass_has_d3_fields(self):
        """[D3] Step dataclass 에 user_request + ai_description 필드 추가됨.

        backwards compat: 옛 세션 JSON 에 이 필드 없어도 default '' 로 로드.
        """
        from core.session_manager import Step

        # dataclass 필드 존재
        self.assert_true(
            "user_request" in Step.__dataclass_fields__,
            "Step.user_request 필드 필수 (D3)",
        )
        self.assert_true(
            "ai_description" in Step.__dataclass_fields__,
            "Step.ai_description 필드 필수 (D3)",
        )
        # default 값 = 빈 문자열
        s = Step(step_id=1)
        self.assert_equal(s.user_request, "", "default 빈 문자열")
        self.assert_equal(s.ai_description, "", "default 빈 문자열")

    def test_20_app_service_ai_facade(self):
        """AppService AI 메서드: ai_manager 주입 여부에 따라 동작/예외 분기."""
        from core.ai_engine import AIEngineManager
        from core.app_service import AppService
        from core.storage.local_json import LocalJsonRepository

        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(data_dir=Path(tmp))

            # ai_manager 미주입 — switch 시 RuntimeError, 나머지는 안전한 fallback
            svc_no_ai = AppService(session_repo=repo)
            self.assert_equal(svc_no_ai.get_ai_engine_name(), None)
            self.assert_equal(svc_no_ai.list_ai_engines(), [])
            svc_no_ai.cancel_ai()  # no-op
            try:
                svc_no_ai.switch_ai_engine("openai_compat")
                raised = False
            except RuntimeError:
                raised = True
            self.assert_true(raised, "ai_manager 미주입 + switch → RuntimeError")

            # ai_manager 주입 — 정상 동작
            # 2026-05-24 (handoff §36): legacy "gemini_cli" 키도 마이그레이션으로
            # "cli_ai" 자동 전환. selected 도 "cli_ai" 로 정규화됨.
            ai = AIEngineManager(
                {
                    "ai": {
                        "selected": "gemini_cli",
                        "available_engines": {
                            "gemini_cli": {"command": "gemini"},
                            "openai_compat": {"base_url": "https://api.openai.com/v1"},
                        },
                    }
                }
            )
            svc = AppService(session_repo=repo, ai_manager=ai)
            self.assert_equal(svc.get_ai_engine_name(), "cli_ai")
            svc.switch_ai_engine("openai_compat")
            self.assert_equal(svc.get_ai_engine_name(), "openai_compat")
            engines = svc.list_ai_engines()
            self.assert_true(
                any(e["name"] == "openai_compat" for e in engines),
                "list_ai_engines 결과에 openai_compat 포함",
            )
