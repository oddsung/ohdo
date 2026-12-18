# SPDX-License-Identifier: AGPL-3.0-or-later
"""api_server 공용 의존성/헬퍼 (handoff §43 routes 분리).

server.py 의 거대 ``create_app`` 클로저에 흩어져 있던 공용 로직을 모듈 레벨로 추출.
라우터(``routes/*.py``)는 ``request.app.state`` / ``ws.app.state`` 를 통해 상태에
접근한다 (FastAPI 표준 패턴). **동작은 §38~§42 와 동일** — 위치만 이동.
"""

from __future__ import annotations

import dataclasses
import json
import threading
from pathlib import Path
from typing import Optional

from fastapi import Header, HTTPException, Request
from pydantic import BaseModel

# 프로젝트 루트 = api_server/ 의 부모.
# frozen(PyInstaller) 에선 CONFIG_DIR = 번들 내부(_internal/config) 읽기 전용 취급 —
# 쓰기가 필요한 settings.json 은 --config-dir(사용자 디렉터리)로 분리한다 (handoff §81).
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = _PROJECT_ROOT / "data"
CONFIG_DIR = _PROJECT_ROOT / "config"


def settings_path(app) -> Path:
    """settings.json 경로 — ``--config-dir`` 지정 시 사용자 config 디렉터리 (handoff §81).

    packaged 앱은 번들 내부 config 가 업데이트마다 교체되므로, 사용자가 설정 다이얼로그로
    바꾼 값(settings.json)은 userData 쪽에 영속한다. default_settings.json/prompts.json 은
    개발자 유지 콘텐츠라 항상 번들(CONFIG_DIR)에서 읽는다 (구버전 사본 잔존 방지).
    """
    config_dir = getattr(app.state, "config_dir", None) or CONFIG_DIR
    return Path(config_dir) / "settings.json"


def seed_config_dir(config_dir: "str | Path", source_dir: "str | Path | None" = None) -> Path:
    """사용자 config 디렉터리 first-run 준비 (handoff §81 — §64 잔여 후속).

    디렉터리를 만들고, ``settings.json`` 이 아직 없으면 source(기본 CONFIG_DIR)에서 1회
    복사한다(dev 에서 --config-dir 로 띄울 때 기존 설정 이관). 이미 있으면 절대 덮지
    않는다. source 에 없으면 빈 상태로 시작 — GET /settings 가 defaults 를 병합하므로 안전.
    """
    target = Path(config_dir)
    target.mkdir(parents=True, exist_ok=True)
    dest = target / "settings.json"
    src = Path(source_dir) if source_dir is not None else CONFIG_DIR / "settings.json"
    if src.is_dir():
        src = src / "settings.json"
    if not dest.exists() and src.exists():
        dest.write_bytes(src.read_bytes())
    return target


# ── 직렬화 헬퍼 ──────────────────────────────────────


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def effective_settings(app) -> dict:
    """기본값 위에 사용자 설정을 겹친 실제 설정."""

    def merge(base: dict, over: dict) -> dict:
        out = dict(base)
        for k, v in (over or {}).items():
            out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
        return out

    return merge(load_json(CONFIG_DIR / "default_settings.json"), load_json(settings_path(app)))


def prepare_run(app, service, kernel, session_id: str) -> None:
    """실행 직전에 설정(단계 사이 대기·그림 일치도)과 캡처 폴더를 실행기에 알린다."""
    settings = effective_settings(app)

    def number(section: str, key: str, low: float, high: float, default: float) -> float:
        try:
            return min(high, max(low, float((settings.get(section) or {}).get(key))))
        except (TypeError, ValueError):
            return default

    service.set_step_delay(int(number("execution", "step_delay_ms", 0, 60_000, 500)))
    folder = session_captures_dir(service, session_id)
    confidence = number("execution", "image_confidence", 0.6, 0.99, 0.9)
    kernel.execute_block(
        f"_ohdo_captures_dir = {str(folder or '')!r}\n_ohdo_image_confidence = {confidence!r}",
        step_id=-1, timeout=15, silent=True,
    )


def to_dict(obj):
    """dataclass(또는 이미 dict) 를 JSON 직렬화 가능한 dict 로 변환."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    return obj


def session_captures_dir(service, session_id: str) -> "Path | None":
    """세션 captures 폴더 — 공개 ``SessionManager.get_captures_dir`` 위임(core 0줄).

    파일 기반 저장소가 아니면(manager 없음) None. capture/pick/serving 라우트 공용.
    """
    manager = getattr(getattr(service, "_repo", None), "manager", None)
    if manager is None or not hasattr(manager, "get_captures_dir"):
        return None
    return manager.get_captures_dir(session_id)


def step_result_dict(result) -> dict:
    """StepResult(또는 dict) 를 JSON 직렬화 가능한 dict 로 변환."""
    if hasattr(result, "to_dict"):
        try:
            return result.to_dict()
        except Exception:
            pass
    if dataclasses.is_dataclass(result) and not isinstance(result, type):
        d = dataclasses.asdict(result)
        return {k: d.get(k) for k in ("step_id", "success", "output", "error", "duration_ms")}
    return result if isinstance(result, dict) else {"result": str(result)}


# ── 요청 본문 스키마 ──────────────────────────────────


class CreateSessionRequest(BaseModel):
    title: str
    project_type: str = "desktop"
    description: str = ""


class GenerateRequest(BaseModel):
    user_request: str
    # element picker (handoff §40 #3) 로 잡은 element 컨텍스트 — 있으면 AI prompt 에 첨부.
    element_context: Optional[str] = None
    is_browser_element: bool = False
    # 첨부 이미지 경로 (handoff §60 백로그 #13) — /capture/region 이 저장한 PNG 경로들.
    # core generate_step(images=[...]) 로 전달 → step.captures + 멀티모달 프롬프트.
    images: Optional[list[str]] = None


class UpdateStepRequest(BaseModel):
    """step 부분 갱신 — Monaco 편집 저장 (handoff §40 #2)."""

    generated_code: str


class RenameSessionRequest(BaseModel):
    """세션 이름변경 (handoff §47 백로그 #9 — save_session 위임)."""

    title: str


class DuplicateSessionRequest(BaseModel):
    """세션 복제 (handoff §47 백로그 #12). title 미지정 시 서버가 '<원본> (copy)' fallback.

    core 에 duplicate 메서드가 없어 api_server 가 공개 API 조합으로 구현 (core 0줄).
    프론트가 locale 별 제목을 넘기도록 optional.
    """

    title: str | None = None


class MoveStepRequest(BaseModel):
    """step 이동 (handoff §47 백로그 #5 — move_step 위임)."""

    direction: str = ""  # "up" | "down"
    to: Optional[int] = None  # 이 단계 번호의 자리로 (끌어다 놓기)


class InsertStepRequest(BaseModel):
    """step 삽입 (handoff §47 백로그 #6 — insert_step 위임)."""

    code: str = ""
    description: str = "삽입된 단계"


class RegenerateRequest(BaseModel):
    """step 재생성 (handoff §47 백로그 #7 — generate_step replaces_step_id).

    user_request 미지정 시 기존 step 의 user_request 를 재사용한다.
    """

    user_request: Optional[str] = None
    element_context: Optional[str] = None
    is_browser_element: bool = False
    # 사용자가 저장된 값이 틀렸다고 함 — 무엇이 틀렸는지 직접 적은 글 (빈 글이어도 됨)
    wrong_result: Optional[str] = None


class SaveSettingsRequest(BaseModel):
    """설정 저장 (handoff §47 백로그 #20 — config/settings.json 쓰기 + AI 재초기화)."""

    settings: dict


class SwitchEngineRequest(BaseModel):
    """AI 엔진 퀵스위치 (handoff §47 백로그 #14 — switch_ai_engine + settings.json 영속)."""

    name: str


class ExportRequest(BaseModel):
    """프로젝트 내보내기 (handoff §47 백로그 #15 — export_workflow 위임).

    output_dir = 사용자가 고른 부모 폴더. 서버가 그 아래 세션 제목 하위폴더를 만든다.
    """

    output_dir: str


class ImportRequest(BaseModel):
    """프로젝트 가져오기 (handoff §47 백로그 #15 — import_workflow 위임).

    source_dir = ``session.json`` 이 들어있는 export 폴더 경로.
    """

    source_dir: str
    new_title: str | None = None


def save_json(path: Path, data: dict) -> None:
    """dict 를 들여쓰기 JSON(UTF-8)으로 저장 — config/settings.json 쓰기용."""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ── AppService / 인증 / kernel / 녹화 컨트롤러 ─────────

# lazy 생성 보호 — sync 엔드포인트는 스레드풀에서 동시에 돈다. 잠금 없이 두면 기동 직후
# 첫 요청들이 AppService 를 둘 만들고, 늦게 대입된 쪽이 남아 그 사이 엔진 전환 등이
# 사라진다(UX 시나리오 실측 2026-12-16: cli_ai 로 바꿨는데 생성은 settings.json 엔진으로).
_LAZY_LOCK = threading.RLock()


def get_app_service(app):
    """AppService 를 lazy 로 생성/캐시한다 (``app.state.app_service``).

    config/settings.json (AI) + config/prompts.json (프롬프트) 를 로드해 AI 매니저 +
    PromptBuilder 를 주입한다. data/ 가 비어 있어도(첫 실행) 부팅 자체는 항상 성공한다.
    """
    if app.state.app_service is not None:
        return app.state.app_service
    with _LAZY_LOCK:
        if app.state.app_service is not None:
            return app.state.app_service
        from core.app_service import AppService, PromptBuilder

        # settings.json 은 --config-dir(사용자 영속) 우선, prompts.json 은 항상 번들 (handoff §81).
        settings = load_json(settings_path(app))
        service = AppService.create_default(data_dir=app.state.data_dir, settings=settings)
        if settings.get("ai"):
            service.reload_ai(settings)
        service.set_prompt_builder(PromptBuilder(load_json(CONFIG_DIR / "prompts.json")))
        app.state.app_service = service
    return app.state.app_service


def require_token(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_ohdo_token: Optional[str] = Header(default=None),
) -> None:
    """토큰 인증 의존성. 빈 토큰으로 생성된 앱은 인증을 건너뛴다."""
    expected = request.app.state.api_token
    if not expected:
        return  # 개발/테스트 모드 — 인증 비활성

    supplied = x_ohdo_token
    if not supplied and authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()

    if supplied != expected:
        raise HTTPException(status_code=401, detail="invalid or missing API token")


def get_recording_controller(app):
    """RecordingController lazy 생성 (메시지 펌프 전용 스레드 소유, handoff §42)."""
    with _LAZY_LOCK:
        if app.state.recording_controller is None:
            from api_server.recording_pump import RecordingController

            app.state.recording_controller = RecordingController(lambda: get_app_service(app))
    return app.state.recording_controller


def get_kernel(app, service, session_id: str):
    """세션별 ExecutionKernel lazy 생성 + 캐시."""
    # 시간 초과로 꺼진 kernel 을 그대로 돌려주면 그 세션은 이후 모든 실행이 실패한다 (실측 2026-12-17)
    kernel = app.state.kernels.get(session_id)
    if kernel is not None and kernel.is_alive:
        return kernel
    with _LAZY_LOCK:  # 같은 세션에 kernel 프로세스가 둘 뜨지 않게
        kernel = app.state.kernels.get(session_id)
        if kernel is None or not kernel.is_alive:
            kernel = service.create_kernel()
            kernel.start()
            try:
                kernel.push_secrets()
            except Exception:
                pass
            app.state.kernels[session_id] = kernel
    return kernel


async def current_page_outline(app, session_id: str, user_request: str, step_id: int, regenerating: bool = False) -> str:
    """이 세션의 실행기가 열어 둔 웹 화면의 구조(값은 가림). 없으면 '' — 실행기를 새로 띄우지 않는다.

    step_id: 만들 단계의 번호. 브라우저가 그 단계가 볼 화면에 있을 때만 — 바로 앞 단계까지 실행했거나 그 단계를
    마지막으로 실행했을 때. 전체 실행 뒤 가운데 단계를 다시 만들면 브라우저는 다른 화면에 있고, 그 구조를 알려 주면
    짐작보다 나쁘다.
    """
    import asyncio

    from core.page_outline import read_outline, wants_outline

    kernel = app.state.kernels.get(session_id)
    if kernel is None or not wants_outline(user_request, regenerating):
        return ""
    if getattr(kernel, "last_step_id", -1) not in (step_id - 1, step_id):
        return ""
    try:
        return await asyncio.to_thread(read_outline, kernel)
    except Exception:
        return ""


def drop_kernel(app, session_id: str) -> None:
    """캐시된 kernel 을 정리(stop)하고 제거."""
    kernel = app.state.kernels.pop(session_id, None)
    if kernel is not None:
        try:
            kernel.stop()
        except Exception:
            pass
