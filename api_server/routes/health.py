# SPDX-License-Identifier: AGPL-3.0-or-later
"""헬스 체크 (handoff §38). 인증 불필요 — Electron 부팅 readiness 폴링용."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from api_server.deps import require_token, stop_everything
from core.version import VERSION

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict:
    """인증 불필요. Electron 부팅 readiness 폴링 + 헬스 체크."""
    return {
        "status": "ok",
        "service": "ohdo-desktop_v3-bridge",
        "version": VERSION,
        "auth_required": bool(request.app.state.api_token),
    }


@router.post("/shutdown")
def shutdown(request: Request, _: None = Depends(require_token)) -> dict:
    """앱이 닫힐 때: 실행 중인 자동화를 멈추고 이 프로세스를 끝낸다.

    윈도우에서는 부모가 보내는 종료 신호가 즉시 종료라 정리할 틈이 없다 — 앱을 닫은 뒤에도
    자동화가 마우스·키보드를 계속 움직였다.
    """
    import os
    import threading

    def later() -> None:
        stop_everything(request.app)
        os._exit(0)

    threading.Timer(0.1, later).start()  # 응답을 먼저 보낸다
    return {"success": True}
