# SPDX-License-Identifier: AGPL-3.0-or-later
"""element picker — 커서 위치 UI element 캡처 (handoff §40 #3, 카운트다운 캡처)."""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api_server.deps import get_app_service, require_token, session_captures_dir
from core.ui_text import tr

logger = logging.getLogger(__name__)

router = APIRouter()


class _OverlayHwndRequest(BaseModel):
    """Electron 오버레이 창 HWND 등록 (handoff §49 fix2 / §77 디스플레이별 리스트).

    멀티모니터는 디스플레이마다 오버레이 1개라 ``hwnds`` 리스트로 받는다. 단일창 시절
    하위호환으로 ``hwnd`` 단일도 허용(둘 중 하나).
    """

    hwnd: int | None = None
    hwnds: list[int] | None = None


class PickClickRequest(BaseModel):
    """클릭 캡처 요청 — session_id 가 있으면 선택 요소의 스크린샷도 그 세션 captures 에 저장.

    session_id 가 None 이면 메타만 캡처(이미지 없음, §48 동작 그대로).
    """

    session_id: str | None = None


def _capture_element_image(app, session_id: str, result: dict) -> None:
    """선택된 요소의 rect(물리 픽셀) 영역을 스크린샷으로 grab → 세션 captures 에 저장.

    핸들러 스레드에서 호출 — 이 시점 메인 윈도우는 아직 minimize 상태(대상 가시)라
    grab 이 대상 요소를 잡는다. best-effort: 실패해도 pick 자체는 성공으로 둔다.
    AI 에는 전송하지 않고(이미지 channel 미경유) **표시 전용** — 생성된 step 에 별도
    attach 엔드포인트로 붙는다 (handoff §66).
    """
    element = result.get("element") or {}
    rect = element.get("rect")
    if not (isinstance(rect, (list, tuple)) and len(rect) == 4):
        return
    left, top, right, bottom = (int(v) for v in rect)
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0:
        return
    captures_dir = session_captures_dir(get_app_service(app), session_id)
    if captures_dir is None:
        return
    # §70: picker 붉은 하이라이트 오버레이가 아직 떠 있으므로(렌더러가 /pick/click 응답 후
    # 닫음) grab 에 빨간 테두리가 찍힌다 → grab 직전 오버레이 창을 숨긴다. 복원 안 함(렌더러가
    # 곧 닫음). 오버레이 미등록(HWND None)이면 그대로 grab(graceful).
    _hide_pick_overlay()

    from api_server.capture_pump import capture_region

    cap = capture_region(captures_dir, left, top, w, h)
    if cap.get("success"):
        result["image"] = cap["path"]  # 절대 경로(§60 captures 형식과 동일)


def _hide_pick_overlay() -> bool:
    """grab 직전 picker 오버레이(붉은 박스) 창을 **전부** 숨긴다 (§70/§77). 하나라도 숨기면 True.

    오버레이는 다른(렌더러) 프로세스 창이지만 §49 의 SetWindowPos 처럼 cross-process
    ShowWindow 가 동작한다. 멀티모니터는 디스플레이마다 오버레이가 있어(§77) 요소가 보조
    모니터에 있어도 그 위의 오버레이를 숨겨야 붉은 테두리가 안 찍힌다 → 등록된 HWND 전부 숨김.
    숨긴 뒤 DWM 재합성이 끝나도록 한 번만 대기한다(루프 밖). 복원하지 않는다 — 렌더러가 응답
    직후 오버레이를 닫으므로(복원 시 붉은 박스 깜빡임만 유발).
    """
    try:
        import ctypes
        import ctypes.wintypes as wt
        import time as _time

        from api_server.pick_pump import get_overlay_hwnds

        hwnds = get_overlay_hwnds()
        if not hwnds:
            return False
        user32 = ctypes.windll.user32
        user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]  # x64 HWND 절단 방지(§49 교훈)
        user32.ShowWindow.restype = wt.BOOL
        for hwnd in hwnds:
            try:
                user32.ShowWindow(hwnd, 0)  # SW_HIDE
            except Exception:
                pass
        _time.sleep(0.12)  # 오버레이 사라진 화면이 grab 되도록 재합성 대기 (한 번만)
        return True
    except Exception:
        logger.debug("오버레이 숨김 실패(무시 — 붉은 테두리 포함될 수 있음)", exc_info=True)
        return False


_BROWSER_EXE_NAMES = frozenset(
    {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "iexplore.exe"}
)


def _looks_like_desktop_root(title: str) -> bool:
    """UIA 데스크톱 루트/가상 데스크톱 이름 판정 (§78b).

    core ``_resolve_top_window_title`` 는 UIA 트리를 끝까지 올라가 **마지막 비어있지 않은
    이름**을 반환하는데, Win11(가상 데스크톱)에선 루트 이름이 "데스크톱 1"/"Desktop 1" 이라
    실제 앱 창 제목을 덮어쓴다 → connect(title="데스크톱 1") 은 실행 시 0 windows. 이런
    값은 창 제목으로 쓰면 안 된다.
    """
    t = (title or "").strip().lower()
    if not t:
        return False
    if t in ("program manager", "desktop", "바탕 화면"):
        return True
    return t.startswith("데스크톱 ") or t.startswith("desktop ")


def _derive_root_window_title(info: dict) -> str:
    """요소의 **실제 최상위 창** 제목을 Win32 로 도출 (§78b, pick 시점 호출 전제).

    ``GetAncestor(GA_ROOT)`` 는 top-level 창에서 멈추므로(UIA 트리 walk 와 달리) 데스크톱
    루트 이름이 섞일 수 없다. 요소 hwnd 가 없으면 rect 중심의 ``WindowFromPoint`` 사용
    (picker 오버레이는 WS_EX_TRANSPARENT 라 건너뜀 — §49 와 동일 원리). 실패 시 "".
    """
    import sys as _sys

    if _sys.platform != "win32":
        return ""
    try:
        import ctypes
        import ctypes.wintypes as wt

        user32 = ctypes.windll.user32
        hwnd = int(info.get("hwnd") or 0)
        if not hwnd:
            r = info.get("rect")
            if isinstance(r, dict):
                cx = int(r.get("left", 0)) + int(r.get("width", 0)) // 2
                cy = int(r.get("top", 0)) + int(r.get("height", 0)) // 2
            elif isinstance(r, (list, tuple)) and len(r) == 4:
                cx = (int(r[0]) + int(r[2])) // 2
                cy = (int(r[1]) + int(r[3])) // 2
            else:
                return ""
            hwnd = user32.WindowFromPoint(wt.POINT(cx, cy))
        if not hwnd:
            return ""
        root = user32.GetAncestor(hwnd, 2)  # GA_ROOT
        if not root or root == user32.GetDesktopWindow():
            return ""
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(root, buf, 512)
        return buf.value or ""
    except Exception:
        return ""


def _stabilize_browser_connect(ctx: str, info: dict) -> str:
    """브라우저 요소 템플릿의 connect/window 라인을 실행-시점 안정형으로 교체 (§78g).

    브라우저 창 제목은 **활성 탭을 따라 바뀌므로** pick 시점 full-title hardcode 는 이전
    스텝이 탭을 전환한 뒤 재실행하면 0 windows 로 깨진다(사용자 실측: 탭클릭 스텝이 1차
    실행 성공 → 창 제목 변경 → 2차 실행 connect 실패). 교체 전략:
    - process 우선: pick 시점 PID 로 connect (브라우저 재시작 전까지 제목 무관 안정)
    - 폴백: 프로그램명(제목 마지막 " - " 세그먼트, 예: Chrome) title_re — PID 만료 대응
    - ``win = app.top_window()`` — full-title window 매칭 제거
    교체 결과가 컴파일 불가면 원본 유지(best-effort).
    """
    pid = info.get("process_id")
    title = info.get("parent_window_title") or ""
    program = (title.split(" - ")[-1] or "").strip()
    if not program:
        return ctx
    title_re_literal = repr(".*" + re.escape(program))
    fallback = (
        f'Application(backend="uia").connect(title_re={title_re_literal}, '
        "timeout=10, found_index=0)"
    )
    if pid:
        new_connect = (
            "try:\n"
            f'    app = Application(backend="uia").connect(process={int(pid)}, timeout=5)\n'
            "except Exception:\n"
            f"    app = {fallback}"
        )
    else:
        new_connect = f"app = {fallback}"
    new = re.sub(
        r'^app = Application\(backend="[^"]+"\)\.connect\([^\n]*\)$',
        lambda _m: new_connect,
        ctx,
        count=1,
        flags=re.M,
    )
    new = re.sub(
        r"^win = app\.window\([^\n]*\)$", "win = app.top_window()", new, count=1, flags=re.M
    )
    if new == ctx:
        return ctx
    from api_server.step_guard import extract_template_code

    return new if extract_template_code(new) else ctx


def _can_act(app, session_id: "str | None", element: dict) -> bool:
    """동작 버튼(클릭·입력·드래그)으로 AI 없이 스텝을 만들 수 있는 요소인가."""
    from api_server.routes.steps import is_selenium_session
    from core.picked_codegen import action_code

    try:
        session = get_app_service(app).get_session(session_id) if session_id else None
        return bool(action_code("click", element, selenium=is_selenium_session(session)))
    except Exception:
        logger.debug("can_act 판정 실패 (버튼 숨김)", exc_info=True)
        return False


def _picked_helper_context(info: dict) -> "str | None":
    """검증된 주입 헬퍼(find_picked 등)를 쓰는 짧은 컨텍스트. 식별 정보가 없으면 None."""
    from core.picked_codegen import find_picked_code

    find = find_picked_code(info)
    if not find:
        return None
    name, title = info.get("name") or "", info.get("parent_window_title") or ""
    lines = ["## 선택된 UI 요소 (데스크톱 앱)", f"- **타입**: {info.get('control_type')}"]
    if name:
        lines.append(f'- **이름**: "{name}"')
    if title:
        lines += ["", f"### 부모 윈도우: {title}"]
    lines += [
        "",
        "```python",
        find,
        "click_picked(win, element)",
        "```",
        "",
        "'이것', '여기', '이 버튼' 은 위 요소입니다. 첫 문장(find_picked)은 한 글자도 바꾸지 말고 새 스텝 "
        "블록에 넣고, 요청에 맞는 동작 한 가지만 이어서 쓰세요. 이 함수들은 자동으로 주입됩니다"
        "(정의·import 금지). 요소를 직접 찾는 코드(Application/child_window/가이드 #17)나 다른 앱을 여는 "
        "코드는 쓰지 마세요.",
        "- 클릭: `click_picked(win, element)` (더블클릭 `double=True`, 오른쪽 클릭 `button='right'`)",
        "- 글자 입력: `click_picked` 대신 `type_picked(win, element, '내용')`",
        "- 값 읽기·바뀌었는지 확인: `picked_value(element)` (`window_text()` 는 이름만 줄 수 있음) / 드래그: `drag_picked(win, element, to_point=(x, y))` — 예: 오른쪽 끝은 `r = element.rectangle()` 의 `(r.right - 2, (r.top + r.bottom) // 2)`",
        "- 이전 스텝에 같은 요소를 다루는 코드가 있어도 이 요청의 스텝을 새로 추가하세요.",
    ]
    return "\n".join(lines)


def _build_element_context(element: dict) -> "str | None":
    """선택 요소 메타 → AI 프롬프트용 풍부한 "## 선택된 UI 요소" 컨텍스트 (handoff §67, v2 동등).

    core 의 공개 ``WindowInspector.get_element_info_text`` 재사용(core 0줄) — 프롬프트 가이드
    #17 이 "그대로 시작 코드로 사용"하라고 가리키는 **구조화 섹션 + 코드 템플릿**을 생성한다.
    이게 없으면(이전 v3) element_context 가 한 줄 라벨뿐이라 AI 가 가이드의 폴백 예시
    (control_type="Document")를 복제하는 약한 타겟팅이 됐다.

    §78 실버그: ``capture_element_at``(recorder 형식) 과 ``get_element_info_text``(picker
    형식) 는 **키 체계가 다르다** — 특히 recorder 의 ``window_title`` 을 picker 의
    ``parent_window_title`` 로 매핑하지 않으면 코드 템플릿의 connect 라인이
    ``connect(title="...")`` 플레이스홀더로 떨어져 **AI 가 그대로 복사 → 실행 실패**한다
    (v2 는 PR-19d ``_recorder_meta_to_picker_dict`` 가 같은 변환을 이미 수행). 여기서
    rect 정규화 + 키 매핑(parent_window_title/is_browser/screen_x·y/backend)을 모두 한다.
    """
    try:
        from core.win_inspector import WindowInspector

        info = dict(element)
        r = info.get("rect")
        screen_x = screen_y = 0
        if isinstance(r, (list, tuple)) and len(r) == 4:
            left, top, right, bottom = (int(v) for v in r)
            info["rect"] = {"left": left, "top": top, "width": right - left, "height": bottom - top}
            screen_x, screen_y = (left + right) // 2, (top + bottom) // 2
        elif isinstance(r, dict):
            screen_x = int(r.get("left", 0)) + int(r.get("width", 0)) // 2
            screen_y = int(r.get("top", 0)) + int(r.get("height", 0)) // 2
        # recorder(element_inspect) → picker(win_inspector) 키 매핑 (v2 PR-19d 동등).
        # §78b: 창 제목은 Win32 GA_ROOT 재도출을 우선 — core 의 UIA walk-up 은 Win11 에서
        # 가상 데스크톱 이름("데스크톱 1")을 반환할 수 있어 그대로 쓰면 connect 가 항상 실패.
        if not info.get("parent_window_title"):
            derived = _derive_root_window_title(info)
            fallback = info.get("window_title") or ""
            if _looks_like_desktop_root(fallback):
                fallback = ""
            info["parent_window_title"] = derived or fallback
        exe = (info.get("exe_name") or "").lower()
        info.setdefault("is_browser", exe in _BROWSER_EXE_NAMES)
        info.setdefault("screen_x", screen_x)
        info.setdefault("screen_y", screen_y)
        if not info["is_browser"]:
            short = _picked_helper_context(info)
            if short:
                return short
        info.setdefault("detected_backend", "uia")
        info.setdefault("recommended_backend", "uia")
        text = WindowInspector().get_element_info_text(info)
        if not text:
            return None
        # §78g: 브라우저 요소는 connect 를 실행-시점 안정형(process 우선 + 프로그램명
        # title_re 폴백)으로 교체 — full-title 은 활성 탭 변화에 깨짐.
        if info.get("is_browser"):
            text = _stabilize_browser_connect(text, info)
        # §68: agy/Gemini 가 위 _resolve_element 템플릿(title/auto_id 셀렉터)을 무시하고
        # 시스템 가이드의 generic 예시(`child_window(control_type='...', found_index=0)`)로
        # 단순화 → 같은 타입의 첫 요소가 잡혀 오클릭(사용자 실측: 메모장 "+" 대신 다른 Button).
        # element_context 말미(=프롬프트상 가장 최근, recency)에 강한 anti-pattern 지시 추가.
        directive = (
            "\n\n🚨 **위 ## 선택된 UI 요소 의 코드 템플릿(`_resolve_element` 의 title/auto_id 셀렉터)을 "
            "그대로 사용하세요.** `win.child_window(control_type='...', found_index=0)` 처럼 "
            "control_type+found_index 만으로 단순화하지 마세요 — 같은 타입(예: Button)의 첫 번째 "
            "요소가 잡혀 의도와 다른 대상을 클릭합니다. 이 요소의 title/auto_id 를 셀렉터에 반드시 포함하세요."
            "\n🚨 **이 템플릿은 참고용 예시일 뿐, 아직 세션 코드에 포함되지 않았고 실행되지도 않았습니다.** "
            "새 스텝 마커 블록 **안에** 템플릿 코드를 복사해 넣어야 실제로 동작합니다. "
            '"템플릿이 이미 클릭했다"고 가정하고 주석만 작성하는 것은 금지 — '
            "새 스텝 블록에는 반드시 실행 가능한 코드(connect→요소 해석→클릭)가 있어야 합니다. "
            "코드를 요약하지 마세요 — try:/클릭 문장 등을 설명 주석으로 대체하거나 일부만 "
            "발췌하면 들여쓰기가 깨져 SyntaxError 가 납니다. 스텝 블록은 그 자체로 완전하고 "
            "컴파일 가능한 코드여야 합니다. "
            "또한 이전 스텝들의 코드는 삭제하지 말고 전부 유지한 채 새 블록을 뒤에 추가하세요."
        )
        return text + directive
    except Exception:
        logger.debug("element_context 구성 실패 (무시 — 한 줄 라벨로 폴백)", exc_info=True)
        return None


@router.post("/pick")
def pick_element(request: Request, _: None = Depends(require_token)) -> dict:
    """현재 마우스 커서 위치의 UI element 를 캡처.

    프런트가 카운트다운(예: 3초) 후 호출한다. 사용자는 그 사이 대상 위에 커서를
    올려둔다. 서버가 ``GetCursorPos`` 로 좌표를 읽고 ``capture_element_at`` 로
    element 메타를 측정 → ``format_element_label`` 로 AI prompt 용 컨텍스트 문자열
    까지 만들어 반환한다. (Windows 전용 — 그 외 OS 는 501.)
    """
    import sys as _sys

    if _sys.platform != "win32":
        raise HTTPException(status_code=501, detail="element picker 는 Windows 전용입니다.")

    try:
        import ctypes
        import ctypes.wintypes

        pt = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        x, y = int(pt.x), int(pt.y)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=tr(f"마우스 위치를 읽지 못했습니다: {exc}", f"Could not read the mouse position: {exc}"))

    from core.app_service import format_element_label
    from core.element_inspect import capture_element_at

    element = capture_element_at(x, y)
    if not element:
        return {
            "success": False,
            "x": x,
            "y": y,
            "error": "해당 위치에서 element 를 찾지 못했습니다.",
        }

    is_browser = bool(element.get("is_browser") or element.get("cdp_used"))
    return {
        "success": True,
        "x": x,
        "y": y,
        "element": element,
        "label": format_element_label(element),
        "is_browser_element": is_browser,
    }


@router.post("/pick/click")
def pick_on_click_route(
    request: Request,
    body: PickClickRequest | None = None,
    _: None = Depends(require_token),
) -> dict:
    """클릭 시 캡처 (handoff §48, 절충안) — 다음 좌클릭의 element 를 캡처.

    카운트다운(/pick) 대신 전역 LL 마우스 후크로 사용자가 대상을 클릭할 때까지 블록한다.
    선택 클릭은 삼켜서 대상 앱이 눌리지 않게 한다. ESC/타임아웃/``/pick/cancel`` 로 취소.
    하이라이트 없음. Windows 전용(그 외 501).

    ``session_id`` 가 주어지면 선택 요소의 rect 스크린샷도 그 세션 captures 에 저장하고
    ``image`` 경로를 결과에 포함한다(표시 전용, handoff §66).
    """
    import sys as _sys

    if _sys.platform != "win32":
        raise HTTPException(status_code=501, detail="element picker 는 Windows 전용입니다.")

    from api_server.pick_pump import pick_on_click

    result = pick_on_click()
    session_id = body.session_id if body else None
    if result.get("success"):
        # 풍부한 element_context (v2 동등, §67) — AI 가 선택 요소를 정확히 타겟하도록.
        ctx = _build_element_context(result.get("element") or {})
        if ctx:
            result["element_context"] = ctx
        result["can_act"] = _can_act(request.app, session_id, result.get("element") or {})
        # 표시용 요소 스크린샷 (§66) — session_id 줬을 때만.
        if session_id:
            try:
                _capture_element_image(request.app, session_id, result)
            except Exception:
                logger.debug("요소 스크린샷 캡처 실패 (무시)", exc_info=True)
    return result


@router.post("/pick/cancel")
def pick_cancel_route(request: Request, _: None = Depends(require_token)) -> dict:
    """진행 중인 클릭 캡처 취소 (UI Esc/취소 버튼용)."""
    from api_server.pick_pump import cancel_pick

    return {"cancelled": cancel_pick()}


@router.get("/pick/hover")
def pick_hover_route(request: Request, _: None = Depends(require_token)) -> dict:
    """현재 커서 아래 element 의 rect(물리 픽셀) 반환 — 실시간 하이라이트용 (handoff §49).

    클릭 캡처(pick_on_click)가 진행 중일 때만 의미 있는 값. 오버레이가 ~30fps 로 폴링한다.
    UIA 호출은 펌프 스레드에서만 하고 여기선 저장된 값만 읽으므로 빠르다(동시성 안전).
    """
    from api_server.pick_pump import get_hover_rect, is_paused

    return {"rect": get_hover_rect(), "paused": is_paused()}


@router.post("/pick/overlay")
def pick_overlay_route(
    body: _OverlayHwndRequest, request: Request, _: None = Depends(require_token)
) -> dict:
    """Electron 오버레이 창 HWND 등록 (handoff §49 fix2).

    펌프 루프가 이 HWND 를 SetWindowPos(HWND_TOPMOST) 로 주기 재적용해 작업표시줄 위로
    z-order 를 강제한다(Electron setAlwaysOnTop 은 Shell_TrayWnd 를 못 이김).
    """
    from api_server.pick_pump import set_overlay_hwnds

    hwnds = body.hwnds if body.hwnds else ([body.hwnd] if body.hwnd else [])
    set_overlay_hwnds(hwnds)
    return {"ok": True, "count": len(hwnds)}
