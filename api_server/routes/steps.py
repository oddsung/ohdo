# SPDX-License-Identifier: AGPL-3.0-or-later
"""step 편집 저장 (handoff §40 #2 — Monaco 편집)."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api_server.deps import (
    InsertStepRequest,
    MoveStepRequest,
    RegenerateRequest,
    UpdateStepRequest,
    current_page_outline,
    drop_kernel,
    get_app_service,
    require_token,
    session_captures_dir,
    to_dict,
)
from api_server.errors import no_ai_engine, session_gone, step_gone
from core.ui_text import tr

logger = logging.getLogger(__name__)


def _rebuild_generated_code_chain(service, session_id: str) -> None:
    """각 step 의 step_code 를 library + 누적해 generated_code 를 재구성 (handoff §73).

    v3 뷰어가 step 별로 **그 step 의 코드(step_code)만** 보여주고 편집도 step_code 단위로
    저장하므로(§73), 누적 generated_code 는 여기서 자동 재구성한다(core 의 reorder/delete 와
    동일 패턴: library + step_code 누적). 마커 없이 누적해도 run-time 의 delta 추출(diff)이
    각 step 의 델타를 정확히 복원한다. core 0줄 — 공개 get/save + extract_library_block 재사용.
    """
    from core.workflow_engine import extract_library_block

    session = service.get_session(session_id)
    accumulated = extract_library_block(session)
    for i in range(len(session.steps)):
        s = session.steps[i]
        if not isinstance(s, dict):
            s = to_dict(s)
            session.steps[i] = s
        sc = (s.get("step_code") or "").strip()
        if accumulated.strip() and sc:
            accumulated = accumulated + "\n\n" + sc
        elif sc:
            accumulated = sc
        s["generated_code"] = accumulated
    service.save_session(session)


def is_selenium_session(session) -> bool:
    """이전 스텝이 Selenium ``driver`` 로 브라우저를 열었는가."""
    return any(
        "webdriver." in (_step_field(s, "step_code") or "") for s in getattr(session, "steps", [])
    )


class AttachCaptureRequest(BaseModel):
    """step 에 캡처 이미지 경로 첨부 (handoff §66). path = 절대경로(§60 captures 형식)."""

    path: str


def _step_field(step, name: str):
    return step.get(name) if isinstance(step, dict) else getattr(step, name, None)


def _find_step(session, step_id: int):
    for s in session.steps:
        if _step_field(s, "step_id") == step_id:
            return s
    return None


def _has_step(session, step_id: int) -> bool:
    return _find_step(session, step_id) is not None


router = APIRouter()


@router.put("/sessions/{session_id}/steps/{step_id}")
def update_step(
    session_id: str,
    step_id: int,
    body: UpdateStepRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """step 코드 편집 저장 — ``AppService.update_step`` 위임.

    Monaco 편집 결과(generated_code)를 저장한다. step_code 도 함께 갱신해
    실행(run_blocks) 시 편집 내용이 반영되도록 한다. 갱신된 세션을 반환.
    """
    app = request.app
    service = get_app_service(app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())

    if not _has_step(session, step_id):
        raise HTTPException(status_code=404, detail=step_gone())

    # §73: 뷰어가 step 별 코드(step_code)만 표시/편집하므로 편집 내용을 step_code 로 저장하고
    # manually_edited 로 마킹(run-time 이 이 step_code 를 우선 실행). 누적 generated_code 는
    # _rebuild_generated_code_chain 으로 재구성(이전엔 generated_code 에 편집 블록을 통째로 덮어
    # 누적 코드가 그 블록으로 줄어들고 후속 step 의 delta 가 깨졌음).
    updates = {"step_code": body.generated_code, "manually_edited": True}
    old = next((s for s in session.steps if _step_field(s, "step_id") == step_id), None)
    if (_step_field(old, "step_code") or "").strip() != (body.generated_code or "").strip():
        # 코드가 바뀌었으면 앞의 실행 결과는 이 코드의 것이 아니다 — '완료' 표시와 결과를 지운다
        updates.update(status="pending", execution_result=None)
    service.update_step(session_id, step_id, updates)
    try:
        _rebuild_generated_code_chain(service, session_id)
    except Exception:
        # 재구성 실패해도 step_code 편집 자체는 저장됨(run-time 은 manually_edited step_code 사용).
        logger.debug("generated_code 체인 재구성 실패(무시)", exc_info=True)
    # 편집 후 캐시된 kernel 은 stale — 다음 실행이 새 코드 반영하도록 폐기.
    drop_kernel(app, session_id)
    return {"success": True, "session": to_dict(service.get_session(session_id))}


@router.post("/sessions/{session_id}/steps/{step_id}/capture")
def attach_step_capture(
    session_id: str,
    step_id: int,
    body: AttachCaptureRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """생성된 step 에 캡처 이미지 경로를 첨부 (handoff §66 — 요소 스크린샷 표시 전용).

    pick 시 잡아 둔 요소 스크린샷 경로를 ``step.captures`` 에 병합 저장한다. **AI 에는
    전송하지 않음**(generate 의 images channel 미경유) — 순수 표시용. ``update_step`` 위임
    이라 core 0줄. 중복 경로는 무시.
    """
    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())

    step = _find_step(session, step_id)
    if step is None:
        raise HTTPException(status_code=404, detail=step_gone())

    existing = list(_step_field(step, "captures") or [])
    if body.path and body.path not in existing:
        existing.append(body.path)
    service.update_step(session_id, step_id, {"captures": existing})
    return {"success": True, "captures": existing}


@router.delete("/sessions/{session_id}/steps/{step_id}")
def delete_step(
    session_id: str, step_id: int, request: Request, _: None = Depends(require_token)
) -> dict:
    """step 삭제 (handoff §47 백로그 #4) — ``AppService.delete_step`` 위임.

    delete_step 이 누적 코드 체인을 재구성한다. kernel 은 stale 이므로 폐기.
    """
    app = request.app
    service = get_app_service(app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    if not _has_step(session, step_id):
        raise HTTPException(status_code=404, detail=step_gone())
    captures = list(_step_field(_find_step(session, step_id), "captures") or [])
    ok = service.delete_step(session_id, step_id)
    drop_kernel(app, session_id)
    manager = getattr(getattr(service, "_repo", None), "manager", None)
    if ok and captures and hasattr(manager, "remove_unused_captures"):
        manager.remove_unused_captures(service.get_session(session_id), captures)
    return {"success": bool(ok), "session": to_dict(service.get_session(session_id))}


@router.post("/sessions/{session_id}/steps/{step_id}/move")
def move_step(
    session_id: str,
    step_id: int,
    body: MoveStepRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """step 이동 (handoff §47 백로그 #5) — ``AppService.move_step`` (up/down)."""
    app = request.app
    service = get_app_service(app)
    direction = (body.direction or "").lower()
    if body.to is None and direction not in ("up", "down"):
        raise HTTPException(status_code=400, detail="direction 은 'up' 또는 'down' 이어야 합니다.")
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    if not _has_step(session, step_id):
        raise HTTPException(status_code=404, detail=step_gone())
    if body.to is not None:
        if not _has_step(session, body.to):
            raise HTTPException(status_code=404, detail=step_gone())
        ok = service.reorder_step(session_id, step_id, body.to)
    else:
        ok = service.move_step(session_id, step_id, direction)
    drop_kernel(app, session_id)
    return {"success": bool(ok), "session": to_dict(service.get_session(session_id))}


@router.post("/sessions/{session_id}/steps/{step_id}/copy")
def copy_step(
    session_id: str, step_id: int, request: Request, _: None = Depends(require_token)
) -> dict:
    """단계를 바로 아래에 복사."""
    service = get_app_service(request.app)
    manager = getattr(getattr(service, "_repo", None), "manager", None)
    if manager is None or not hasattr(manager, "copy_step"):
        raise HTTPException(status_code=501, detail="복사를 지원하지 않는 저장소입니다.")
    try:
        new_id = manager.copy_step(service.get_session(session_id), step_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    _rebuild_generated_code_chain(service, session_id)
    drop_kernel(request.app, session_id)
    return {"success": True, "new_step_id": new_id, "session": to_dict(service.get_session(session_id))}


@router.post("/sessions/{session_id}/steps/{step_id}/insert")
def insert_step(
    session_id: str,
    step_id: int,
    body: InsertStepRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """step 삽입 (handoff §47 백로그 #6) — step_id 뒤에 빈/주어진 step 삽입.

    ``AppService.insert_step(after_step_id=step_id)`` 위임. 새 step_id 반환.
    """
    app = request.app
    service = get_app_service(app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    if not _has_step(session, step_id):
        raise HTTPException(status_code=404, detail=step_gone())
    new_id = service.insert_step(session_id, step_id, code=body.code, description=body.description)
    drop_kernel(app, session_id)
    return {
        "success": True,
        "new_step_id": new_id,
        "session": to_dict(service.get_session(session_id)),
    }


def wrong_result_context(step, feedback: str) -> str:
    """실행은 됐지만 사용자가 저장된 값이 틀렸다고 한 step 의 재생성 내용.

    사용자가 적은 글과 이전 코드만 보낸다. 저장된 값은 보내지 않는다.
    """
    code = (_step_field(step, "step_code") or "").strip()[-3000:]
    said = feedback.strip()[:500]
    parts = [
        "이 스텝의 이전 코드는 오류 없이 끝났지만, 사용자가 저장된 값을 보고 틀렸다고 했습니다. 값을 고르는 방법이 잘못된 "
        "것이니 같은 방법을 되풀이하지 마세요. 낱말의 끝 글자나 정규식으로 짐작하지 말고 자동 주입 함수"
        "(labeled_value, page_table, page_items)를 먼저 쓰고, 직접 읽어야 하면 값이 든 요소를 정확히 찾으세요. "
        "찾지 못하면 짐작한 값을 저장하지 말고 예외를 내세요."
    ]
    if said:
        parts.append("[사용자가 말한 틀린 점]\n" + said)
    if code:
        parts.append("[이전 코드]\n" + code)
    return "\n\n".join(parts)


def failure_context(step, user_request: str = "") -> "str | None":
    """마지막 실행이 실패한 step 이면 재생성 프롬프트에 넣을 실패 내용 (코드 + 출력 + 오류).

    AI 는 실행 전에 코드를 만들어 실제 화면/페이지를 보지 못한다. 실패한 실행의 출력에는
    보통 그 단서(예: 읽은 페이지 텍스트)가 있으므로, 재생성 때 이를 넘겨야 같은 짐작을
    되풀이하지 않는다(실측 2026-12-16). 재생성 대상 step 은 문맥에서 빠지므로 코드도 함께 넣는다.
    출력·오류의 실제 값은 가린다(사용자 결정 2026-12-17) — AI 가 이미 아는 말만 남는다.
    """
    from core.failure_masking import MASK_NOTE, mask_failure
    from core.file_outline import file_outline, folder_headers

    result = _step_field(step, "execution_result") or {}
    if not isinstance(result, dict) or result.get("success", True):
        return None
    code = (_step_field(step, "step_code") or "").strip()[-3000:]
    output = (result.get("output") or "").strip()
    error = (result.get("error") or "").strip()
    if output in error:
        output = ""
    user_request = user_request or _step_field(step, "user_request") or ""
    headers = folder_headers(user_request, code)
    output, error = mask_failure(
        output, error, user_request, code, file_outline(user_request), headers
    )
    parts = [
        "이 스텝의 이전 코드가 실행 중 실패했습니다. 아래 실행 결과를 근거로 고치세요. " + MASK_NOTE
    ]
    if code:
        parts.append("[이전 코드]\n" + code)
    if output:
        parts.append("[실행 출력]\n" + output[-1500:])
    if error:
        parts.append("[오류]\n" + error[-2000:])
    if headers:
        parts.append("[실제 엑셀 제목 — 이 이름을 그대로 쓰세요]\n" + headers)
    return "\n\n".join(parts)


@router.post("/sessions/{session_id}/steps/{step_id}/regenerate")
async def regenerate_step(
    session_id: str,
    step_id: int,
    body: RegenerateRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """step 재생성 (handoff §47 백로그 #7) — ``generate_step(replaces_step_id=step_id)``.

    core 가 in-place 재생성을 1급 지원(replaces_step_id): 자기 자신을 컨텍스트에서 skip 하고
    동일 step_id 로 코드/설명을 갱신한다(새 step 추가 X). user_request 미지정 시 기존 값 재사용.
    """
    app = request.app
    service = get_app_service(app)
    if service.ai_manager is None:
        raise HTTPException(
            status_code=503,
            detail=no_ai_engine(),
        )
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    step = _find_step(session, step_id)
    if step is None:
        raise HTTPException(status_code=404, detail=step_gone())

    user_request = (body.user_request or "").strip() or (_step_field(step, "user_request") or "")
    if not user_request:
        raise HTTPException(status_code=400, detail=tr("다시 만들 요청 글이 없습니다. 이 단계는 코드를 직접 고쳐 주세요.", "This step has no request text to regenerate from. Edit its code instead."))

    if body.wrong_result is not None:
        failure = wrong_result_context(step, body.wrong_result)
    else:
        failure = await asyncio.to_thread(failure_context, step, user_request)
    new_step, response = await service.generate_step(
        session=session,
        user_request=user_request,
        prompt_builder=service.prompt_builder,
        element_context=body.element_context,
        is_browser_element=body.is_browser_element,
        replaces_step_id=step_id,
        error_context=failure,
        page_outline=await current_page_outline(app, session_id, user_request, step_id, regenerating=True),
    )
    if new_step is None or not response.success:
        return {
            "success": False,
            "error": response.error or "AI 응답 실패",
            "partial": getattr(response, "partial", False),
        }
    drop_kernel(app, session_id)  # 코드가 바뀌었다 — 다음 실행은 처음부터 (실패했으면 열어 둔 브라우저를 그대로 둔다)
    return {
        "success": True,
        "step": to_dict(new_step),
        "session": to_dict(service.get_session(session_id)),
        "description": response.description or "",
    }


@router.post("/sessions/{session_id}/steps/{step_id}/confirm-saved")
def confirm_saved(
    session_id: str,
    step_id: int,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """사용자가 저장된 값이 맞다고 확인했다 — 같은 코드로 다시 실행하면 또 묻지 않는다."""
    from core.saved_preview import confirm

    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    step = _find_step(session, step_id)
    if step is None:
        raise HTTPException(status_code=404, detail=step_gone())
    step = step if isinstance(step, dict) else to_dict(step)
    if not confirm(step):
        raise HTTPException(status_code=409, detail=tr("확인할 저장값이 없습니다.", "There is no saved value to confirm."))
    service.update_step(session_id, step_id, {"execution_result": step["execution_result"]})
    return {"success": True}


class ImageActionRequest(BaseModel):
    """캡처한 그림 + 동작 → 스텝 (AI 호출 없음). image 는 세션 captures 안의 파일."""

    action: Literal["click", "double_click", "right_click", "type", "wait"]
    image: str
    text: str = ""


@router.post("/sessions/{session_id}/steps/image-action")
def add_image_step(
    session_id: str,
    body: ImageActionRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """그림을 화면에서 찾아 누르는 스텝 추가. 코드에는 파일 이름만 적어 복제·내보내기 뒤에도 동작한다."""
    from core.picked_codegen import image_code, image_request
    from core.session_manager import Step

    service = get_app_service(request.app)
    try:
        service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    folder = session_captures_dir(service, session_id)
    name = re.split(r"[\\/]", body.image)[-1]
    if folder is None or not name or not (folder / name).is_file():
        raise HTTPException(status_code=404, detail=tr("캡처한 그림을 찾을 수 없습니다. 다시 캡처해 주세요.", "The captured picture was not found. Capture it again."))
    if body.action == "type" and not body.text:
        raise HTTPException(status_code=422, detail=tr("입력할 내용을 적어 주세요.", "Enter the text to type."))
    code = image_code(body.action, name, body.text)
    service.add_step(
        session_id,
        Step(
            status="pending",
            user_request=image_request(body.action, body.text),
            generated_code=code,
            step_code=code,
            captures=[str(folder / name)],
        ),
    )
    _rebuild_generated_code_chain(service, session_id)
    session = service.get_session(session_id)
    return {"success": True, "step": to_dict(session.steps[-1]), "session": to_dict(session)}


class PickActionRequest(BaseModel):
    """고른 요소 + 동작 → 스텝 (AI 호출 없음). drag 는 target(놓을 곳)이 필요하다."""

    action: Literal["click", "double_click", "right_click", "type", "drag"]
    element: dict
    target: dict | None = None
    text: str = ""
    image: str | None = None


@router.post("/sessions/{session_id}/steps/action")
def add_action_step(
    session_id: str,
    body: PickActionRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """동작 버튼으로 스텝 추가 — 고른 요소를 그대로 코드로 만든다."""
    from core.picked_codegen import action_code, action_request
    from core.session_manager import Step

    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    if body.action == "type" and not body.text:
        raise HTTPException(status_code=422, detail=tr("입력할 내용을 적어 주세요.", "Enter the text to type."))
    if (
        body.action == "type"
        and body.element.get("is_password_field")
        and "{{secret:" not in body.text.replace(" ", "")
    ):
        raise HTTPException(
            status_code=422,
            detail=tr("비밀번호 칸입니다. 비밀번호를 그대로 저장하지 않도록 {{secret:이름}} 으로 입력해 주세요.", "This is a password field. Enter it as {{secret:name}} so the password is not saved as plain text."),
        )
    selenium = is_selenium_session(session)
    code = action_code(body.action, body.element, body.target, body.text, selenium=selenium)
    if not code:
        raise HTTPException(
            status_code=422,
            detail=tr("이 요소는 버튼으로 만들 수 없습니다. 아래 입력창에 원하는 동작을 적어 주세요.", "A button cannot be made for this element. Describe what you want in the box below."),
        )
    service.add_step(
        session_id,
        Step(
            status="pending",
            user_request=action_request(body.action, body.element, body.target, body.text),
            ai_description="고른 요소로 바로 만든 단계입니다 (AI 사용 안 함).",
            step_code=code,
            generated_code=code,
            captures=[body.image] if body.image else [],
        ),
    )
    _rebuild_generated_code_chain(service, session_id)
    fresh = service.get_session(session_id)
    return {"success": True, "step": to_dict(fresh.steps[-1]), "session": to_dict(fresh)}
