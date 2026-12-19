# SPDX-License-Identifier: AGPL-3.0-or-later
"""세션 CRUD + AI 생성 (handoff §38/§39/§40)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from api_server.deps import (
    CreateSessionRequest,
    DuplicateSessionRequest,
    ExportRequest,
    GenerateRequest,
    ImportRequest,
    ImportStepsRequest,
    RenameSessionRequest,
    drop_kernel,
    effective_settings,
    get_app_service,
    require_token,
    session_captures_dir,
    to_dict,
)
from api_server.errors import no_ai_engine, session_gone
from core.ui_text import tr

router = APIRouter()


@router.get("/sessions/{session_id}/captures/{filename}")
def get_capture(
    session_id: str, filename: str, request: Request, _: None = Depends(require_token)
) -> FileResponse:
    """세션 captures 폴더의 이미지 파일을 서빙 (handoff §66 — step 카드 요소/영역 캡처 표시).

    step.captures 엔 절대 경로가 저장되지만, 렌더러는 파일명만으로 이 엔드포인트를 호출한다
    (인증 헤더 유지 위해 fetch→blob 으로 로드). 경로 traversal 방지: 파일명에 구분자 금지.
    """
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="invalid filename")
    captures_dir = session_captures_dir(get_app_service(request.app), session_id)
    if captures_dir is None:
        raise HTTPException(status_code=501, detail="파일 기반 저장소가 아닙니다.")
    path = captures_dir / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"capture not found: {filename}")
    return FileResponse(str(path))


def _safe_dirname(name: str, fallback: str) -> str:
    """파일명에 못 쓰는 문자를 제거해 안전한 폴더 이름으로. 비면 fallback."""
    import re

    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip().strip(".")
    return cleaned or fallback


def _copy_session_assets(service, src_id: str, dst_id: str) -> None:
    """캡처/스크립트 파일 best-effort 복사 (저장소가 파일 기반일 때만, 실패 무시).

    데이터(steps/metadata)는 save_session 으로 이미 복제됨 — 이 함수는 첨부 이미지 등
    파일 자산이 원본 폴더에만 남아 원본 삭제 시 깨지는 것을 막기 위한 보강.
    """
    import shutil

    try:
        manager = getattr(getattr(service, "_repo", None), "manager", None)
        sessions_dir = getattr(manager, "sessions_dir", None)
        if sessions_dir is None:
            return
        for sub in ("captures", "scripts"):
            src = sessions_dir / src_id / sub
            if src.exists():
                shutil.copytree(src, sessions_dir / dst_id / sub, dirs_exist_ok=True)
    except Exception:
        pass


@router.get("/sessions")
def list_sessions(request: Request, _: None = Depends(require_token)) -> dict:
    """세션 목록 반환 — ``AppService.list_sessions`` 위임."""
    service = get_app_service(request.app)
    sessions = [to_dict(s) for s in service.list_sessions()]
    return {"sessions": sessions, "count": len(sessions)}


@router.get("/sessions/{session_id}")
def get_session(session_id: str, request: Request, _: None = Depends(require_token)) -> dict:
    """세션 상세 (steps 포함) 반환 — ``AppService.get_session`` 위임."""
    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    data = to_dict(session)
    # 안내가 생기기 전에 실패한 단계에도 '할 일' 안내를 붙여 보낸다 (파일은 고치지 않는다)
    from core.failure_hints import hint_code_for

    for step in data.get("steps") or []:
        result = step.get("execution_result") if isinstance(step, dict) else None
        if isinstance(result, dict) and result.get("success") is False and not result.get("hint_code"):
            code, hint = hint_code_for(result.get("error"))
            if hint:
                result.update(hint=hint, hint_code=code)
    return {"session": data}


@router.post("/sessions")
def create_session(
    body: CreateSessionRequest, request: Request, _: None = Depends(require_token)
) -> dict:
    """새 세션 생성 — ``AppService.create_session`` 위임."""
    service = get_app_service(request.app)
    session = service.create_session(
        title=body.title,
        project_type=body.project_type,
        description=body.description,
    )
    return {"session": to_dict(session)}


@router.patch("/sessions/{session_id}")
def rename_session(
    session_id: str,
    body: RenameSessionRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """세션 이름변경 (handoff §47 백로그 #9) — title 만 갱신 후 ``save_session``."""
    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    from core.session_manager import clean_folder

    if body.title is None and body.folder is None:
        raise HTTPException(status_code=400, detail=tr("바꿀 내용이 없습니다.", "Nothing to change."))
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail=tr("이름이 비어 있습니다.", "The name is empty."))
        session.title = title
    if body.folder is not None:
        session.folder = clean_folder(body.folder)
    service.save_session(session)
    return {"success": True, "session": to_dict(service.get_session(session_id))}


@router.post("/sessions/{session_id}/import-steps")
def import_steps(
    session_id: str,
    body: ImportStepsRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """다른 작업의 단계를 이 작업의 끝에 복사해 붙인다 (만들어 둔 자동화를 이어 쓰기)."""
    from api_server.routes.steps import _rebuild_generated_code_chain

    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
        source = service.get_session(body.source_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=tr("작업을 찾을 수 없습니다. 이미 지워졌을 수 있습니다.", "This task was not found. It may have been deleted."))
    manager = getattr(getattr(service, "_repo", None), "manager", None)
    if manager is None or not hasattr(manager, "import_steps"):
        raise HTTPException(status_code=501, detail="가져오기를 지원하지 않는 저장소입니다.")
    try:
        added = manager.import_steps(session, source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if added:
        _rebuild_generated_code_chain(service, session_id)
        drop_kernel(request.app, session_id)
    return {"success": True, "added": added, "session": to_dict(service.get_session(session_id))}


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, request: Request, _: None = Depends(require_token)) -> dict:
    """세션 삭제 (handoff §47 백로그 #8) — ``AppService.delete_session`` 위임.

    캐시된 kernel 도 함께 정리한다.
    """
    app = request.app
    service = get_app_service(app)
    manager = getattr(getattr(service, "_repo", None), "manager", None)
    try:
        service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    except Exception:  # noqa: BLE001 — 손상되어 열 수 없는 세션도 지울 수는 있어야 한다
        if manager is None:
            raise
    if manager is not None and hasattr(manager, "trash_session"):
        manager.trash_session(session_id)  # 30일 동안 되살릴 수 있다
    else:
        service.delete_session(session_id)
    drop_kernel(app, session_id)
    return {"success": True, "session_id": session_id}


@router.post("/sessions/{session_id}/restore")
def restore_session(
    session_id: str, request: Request, _: None = Depends(require_token)
) -> dict:
    """방금 지운 세션 되살리기 (휴지통 → 목록)."""
    manager = getattr(getattr(get_app_service(request.app), "_repo", None), "manager", None)
    if manager is None:
        raise HTTPException(status_code=501, detail="되살리기를 지원하지 않는 저장소입니다.")
    try:
        return {"success": True, "session": to_dict(manager.restore_session(session_id))}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.delete("/sessions/{session_id}/captures/{filename}")
def delete_capture(
    session_id: str, filename: str, request: Request, _: None = Depends(require_token)
) -> dict:
    """첨부를 취소한 캡처 파일 지우기 — 단계가 쓰고 있으면 지우지 않는다."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="invalid filename")
    service = get_app_service(request.app)
    manager = getattr(getattr(service, "_repo", None), "manager", None)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    removed = manager.remove_unused_captures(session, [filename]) if manager else []
    return {"success": True, "removed": removed}


@router.post("/sessions/{session_id}/duplicate")
def duplicate_session(
    session_id: str,
    body: DuplicateSessionRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """세션 복제 (handoff §47 백로그 #12) — core 에 duplicate 메서드가 없어 api_server 가
    공개 API 조합으로 구현 (core 0줄).

    create_session 으로 새 세션을 만든 뒤 원본의 steps/workflow_metadata 를 깊은 복사로
    이식하고 save_session. 캡처/스크립트 파일은 best-effort 폴더 복사. 없는 세션은 404.
    """
    import copy

    service = get_app_service(request.app)
    try:
        src = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())

    title = (body.title or "").strip() or f"{src.title} (copy)"
    dup = service.create_session(
        title=title,
        project_type=src.project_type,
        description=src.description,
    )
    dup.steps = copy.deepcopy(src.steps)
    dup.workflow_metadata = copy.deepcopy(getattr(src, "workflow_metadata", {}) or {})
    service.save_session(dup)

    _copy_session_assets(service, src.session_id, dup.session_id)

    return {"session": to_dict(service.get_session(dup.session_id))}


@router.post("/sessions/{session_id}/export")
def export_session(
    session_id: str,
    body: ExportRequest,
    request: Request,
    _: None = Depends(require_token),
) -> dict:
    """세션을 독립 프로젝트 폴더로 내보내기 (handoff §47 백로그 #15) — export_workflow 위임.

    ``output_dir`` 아래에 세션 제목 하위폴더를 만들어 export(main.py/requirements/README/
    run.bat/session.json/captures/scripts). settings.json 의 output_project 설정 적용. core 0줄.
    없는 세션 404, output_dir 가 없거나 폴더가 아니면 400.
    """
    from pathlib import Path

    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())

    parent = Path(body.output_dir or "")
    if not parent.is_dir():
        raise HTTPException(status_code=400, detail=tr(f"저장할 폴더가 없습니다: {body.output_dir}", f"The folder to save to does not exist: {body.output_dir}"))

    base = _safe_dirname(session.title, session_id)
    target = parent / base
    n = 2
    while target.exists():
        target = parent / f"{base}_{n}"
        n += 1

    # 여기에 전체 설정을 넘겨 내보내기 옵션이 모두 무시됐다 — output_project 묶음만 넘긴다
    settings = effective_settings(request.app).get("output_project") or {}
    try:
        path = service.export_workflow(session_id, target, settings=settings)
    except NotImplementedError:
        raise HTTPException(
            status_code=501, detail="이 저장소 백엔드는 내보내기를 지원하지 않습니다."
        )
    except OSError as exc:  # 쓸 수 없는 폴더, 너무 긴 경로, 디스크 부족
        import shutil

        shutil.rmtree(target, ignore_errors=True)  # 만들다 만 폴더를 남기지 않는다
        raise HTTPException(
            status_code=400,
            detail=tr(f"이 폴더에 저장하지 못했습니다. 다른 폴더를 골라 주세요. ({exc.strerror or type(exc).__name__})", f"Could not save to this folder. Choose another one. ({exc.strerror or type(exc).__name__})"),
        )
    return {"success": True, "path": str(path)}


@router.post("/sessions/import")
def import_session(body: ImportRequest, request: Request, _: None = Depends(require_token)) -> dict:
    """export 폴더에서 세션 가져오기 (handoff §47 백로그 #15) — import_workflow 위임.

    ``source_dir`` 에 ``session.json`` 이 있어야 한다. 새 UUID 로 복사돼 기존 세션과 충돌하지 않음.
    폴더/메타 없으면 400, 백엔드 미지원 시 501. core 0줄.
    """
    from pathlib import Path

    service = get_app_service(request.app)
    src = Path(body.source_dir or "")
    if not (src / "session.json").exists():
        raise HTTPException(
            status_code=400,
            detail=tr(f"내보낸 작업 폴더가 아닙니다(session.json 이 없음): {body.source_dir}", f"This is not an exported task folder (no session.json): {body.source_dir}"),
        )
    try:
        session = service.import_workflow(src, new_title=body.new_title)
    except NotImplementedError:
        raise HTTPException(
            status_code=501, detail="이 저장소 백엔드는 가져오기를 지원하지 않습니다."
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=tr(f"가져오지 못했습니다: {exc}", f"Could not import: {exc}"))
    except OSError as exc:
        raise HTTPException(status_code=400, detail=tr(f"가져오지 못했습니다. 폴더를 읽을 수 없습니다. ({exc.strerror or type(exc).__name__})", f"Could not import. The folder could not be read. ({exc.strerror or type(exc).__name__})"))
    return {"success": True, "session": to_dict(session)}


@router.get("/sessions/{session_id}/blocks")
def get_session_blocks(session_id: str, request: Request, _: None = Depends(require_token)) -> dict:
    """Library/Initial 블록 코드 (handoff §47 백로그 #11) — 파생 read-only 코드 반환.

    ``AppService.get_library_block_code`` / ``get_initial_block_code`` 위임.
    Library = imports + 헬퍼 집계, Initial = 모듈 레벨 변수/setup. v2 의 블록 카드와 동일 추출
    (core 0줄 — 기존 façade 메서드만 호출).
    """
    service = get_app_service(request.app)
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())
    return {
        "library_code": service.get_library_block_code(session),
        "initial_code": service.get_initial_block_code(session),
    }


@router.post("/sessions/{session_id}/generate")
async def generate(
    session_id: str, body: GenerateRequest, request: Request, _: None = Depends(require_token)
) -> dict:
    """자연어 요청 → AI 코드 생성 → step 추가.

    ``AppService.generate_step`` 위임 (async). AI 엔진 미구성 시 503,
    세션 없으면 404, AI 응답 실패 시 success=False + error 반환.
    """
    service = get_app_service(request.app)
    if service.ai_manager is None:
        raise HTTPException(
            status_code=503,
            detail=no_ai_engine(),
        )
    try:
        session = service.get_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=session_gone())

    step, response = await service.generate_step(
        session=session,
        user_request=body.user_request,
        prompt_builder=service.prompt_builder,
        element_context=body.element_context,
        is_browser_element=body.is_browser_element,
        images=body.images or None,
    )

    if step is None or not response.success:
        return {
            "success": False,
            "error": response.error or "AI 응답 실패",
            "partial": getattr(response, "partial", False),
        }

    # step 은 generate_step 내부에서 이미 session 에 추가+저장됨.
    # 갱신된 세션 상세를 함께 반환해 renderer 가 즉시 반영하도록.
    fresh = service.get_session(session_id)
    return {
        "success": True,
        "step": to_dict(step),
        "session": to_dict(fresh),
        "description": response.description or "",
    }
