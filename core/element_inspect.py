# SPDX-License-Identifier: AGPL-3.0-or-later
"""작업 녹화용 가벼운 element 캡처 — (x, y) → element_meta dict.

[ADR 0004 PR-16a] Recorder 의 ``element_capture_fn`` 으로 주입되는 함수.
``ui/element_picker.py`` 의 full pipeline 과 달리 UI overlay / signal /
hierarchy / 브라우저 CDP 까지 안 들어감 — recorder_transform 이 필요한 minimal
필드만 채워서 빠르게 반환한다.

PR-13/15 의 ``recorder_transform`` 이 소비하는 필드:
- ``control_type``, ``name``, ``automation_id``, ``class_name``
- ``window_title``, ``hwnd``, ``process_id``, ``exe_name``
- ``rect``
- ``is_password_field`` (ADR 0003 PW 필드 변환 강 통합)

브라우저 element (css_selector / xpath / tag_name) 는 R3 / PR-17 (async CDP)
에서 추가. PR-16a 는 desktop subset 만.

**스레드 안전**: 모든 호출 독립 (모듈 전역 상태 X). pywinauto/COM 의 thread
요구는 호출자 (LL hook callback thread) 의 책임. 호출 비용은 ~50~200ms 평균,
극단 lazy a11y 트리는 더 느릴 수 있음 — 그 경우 PR-17 의 async EFP 로 마이그레이션.
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Optional

from .picked_codegen import BROWSER_EXES

logger = logging.getLogger(__name__)


__all__ = ["capture_element_at"]


# 모듈 import 비용 절감 — non-Windows / pywinauto 미설치 환경 동작 보장
_IUIA = None
_UIAWrapper = None
_UIAElementInfo = None
_user32 = None


def _ensure_initialized() -> bool:
    """pywinauto + ctypes 초기화 (지연 import). 실패 시 False."""
    global _IUIA, _UIAWrapper, _UIAElementInfo, _user32

    if sys.platform != "win32":
        return False

    if _IUIA is not None:
        return True

    try:
        import ctypes

        from pywinauto.controls.uiawrapper import UIAWrapper
        from pywinauto.uia_defines import IUIA
        from pywinauto.uia_element_info import UIAElementInfo

        _IUIA = IUIA
        _UIAWrapper = UIAWrapper
        _UIAElementInfo = UIAElementInfo
        _user32 = ctypes.windll.user32
        return True
    except Exception:  # noqa: BLE001
        logger.exception("element_inspect: pywinauto 초기화 실패 (capture_element_at 비활성)")
        return False


def capture_element_at(x: int, y: int, retries: int = 0) -> Optional[dict]:
    """클릭 좌표 → element 메타 dict (best-effort, 모든 예외 격리).

    Returns:
        dict 또는 None. None 일 때 recorder_transform 은 자동으로
        ``pyautogui.click(x, y)`` 좌표 fallback 으로 코드 생성.

    채워지는 필드 (모두 Optional):
        control_type, name, automation_id, class_name,
        window_title, hwnd, process_id, exe_name, rect,
        is_password_field

    Returns dict 가 ``recorder_transform._same_element`` 가 사용하는
    (automation_id, name, control_type) 키를 항상 채우려 노력 — 이래야 PR-13
    의 "동일 element 연속 키입력 group" 휴리스틱이 동작.
    """
    if not _ensure_initialized():
        return None

    wrapper = None
    for attempt in range(retries + 1):
        if attempt:
            time.sleep(0.2)
        try:
            wrapper = _UIAWrapper(_element_info_at(int(x), int(y)))
            break
        except Exception as e:
            # 대상 앱이 바쁜 순간 UIA 조회가 실패할 수 있다(실측 2026-12-17: 저장 창의 버튼)
            logger.log(
                logging.WARNING if retries else logging.DEBUG,
                "요소 조회 실패 (%s, %s) %d/%d: %r", x, y, attempt + 1, retries + 1, e,
            )
    if wrapper is None:
        return None

    meta: dict = {}

    # 기본 필드
    meta["control_type"] = _safe_str(lambda: wrapper.element_info.control_type)
    meta["name"] = _safe_str(lambda: wrapper.window_text(), max_len=120)
    meta["automation_id"] = _safe_str(lambda: wrapper.element_info.automation_id)
    meta["class_name"] = _safe_str(lambda: wrapper.class_name())

    # 좌표
    try:
        r = wrapper.rectangle()
        meta["rect"] = [int(r.left), int(r.top), int(r.right), int(r.bottom)]
    except Exception:
        meta["rect"] = None

    # HWND / process
    try:
        h = wrapper.handle
        meta["hwnd"] = int(h) if h else None
    except Exception:
        meta["hwnd"] = None
    try:
        meta["process_id"] = int(wrapper.process_id()) or None
    except Exception:
        meta["process_id"] = None

    _add_root_window(meta, int(x), int(y))

    # 최상위 window_title — UIA tree 를 따라 부모로 올라가서 top-level 의 window_text
    try:
        meta["window_title"] = _resolve_top_window_title(wrapper)
    except Exception:
        meta["window_title"] = None

    # exe_name (process_id → 이미지 이름)
    if meta.get("process_id"):
        try:
            meta["exe_name"] = _resolve_exe_name(meta["process_id"])
        except Exception:
            meta["exe_name"] = None

    if (meta.get("exe_name") or "").lower() in BROWSER_EXES and not meta.get("automation_id"):
        dom_id = _enclosing_id(wrapper, meta.get("rect"))
        if dom_id:
            meta["automation_id"] = dom_id

    # is_password_field — UIA IsPassword + heuristic fallback (class/auto_id 'password')
    meta["is_password_field"] = _detect_is_password(wrapper, meta)

    return meta


# ── 내부 helper ──────────────────────────────────────────


def _element_info_at(x: int, y: int):
    """그 좌표의 요소. ElementFromPoint 가 실패하면 보이는 창의 요소 목록에서 찾는다. 없으면 예외."""
    import ctypes
    import ctypes.wintypes as wt

    error: Optional[Exception] = None
    try:
        elem = _IUIA().iuia.ElementFromPoint(ctypes.wintypes.POINT(x, y))
        if elem:
            return _refine_container(_UIAElementInfo(elem), x, y)
    except Exception as e:
        error = e
    hwnd = _user32.WindowFromPoint(wt.POINT(x, y))
    root = _user32.GetAncestor(hwnd, 2) if hwnd else 0  # GA_ROOT
    found = _smallest_at(_UIAElementInfo(root).descendants(), x, y) if root else None
    if found is None:
        raise error or LookupError("그 좌표에 요소가 없습니다")
    logger.warning("ElementFromPoint 실패 → 창의 요소 목록에서 찾음 (%s, %s): %r", x, y, error)
    return found


def _attr(info, name: str, default=""):
    try:
        return getattr(info, name) or default
    except Exception:
        return default


def _enclosing_id(wrapper, rect) -> str:
    """웹의 글자를 고르면 안쪽 글자 조각만 잡혀 HTML id 가 빠진다 — 같은 크기의 바로 바깥 요소 id.

    실측 2026-12-17: ``<span id="qty">37</span>`` 를 골랐는데 id 없이 "37" 만 전달돼, 37 이 든
    페이지 전체를 읽고 엉뚱한 값을 계산. 크기가 다른 바깥 상자의 id 는 쓰지 않는다.
    """
    try:
        cur = wrapper
        for _ in range(2):
            cur = cur.parent()
            r = cur.rectangle()
            if not rect or any(abs(a - b) > 6 for a, b in zip(rect, (r.left, r.top, r.right, r.bottom), strict=True)):
                return ""
            if cur.element_info.automation_id:
                return str(cur.element_info.automation_id)
    except Exception:
        logger.debug("_enclosing_id 실패 (무시)", exc_info=True)
    return ""


def _add_root_window(meta: dict, x: int, y: int) -> None:
    """요소가 있는 최상위 창의 클래스·제목(Win32)을 남긴다 — 실행할 때 그 창을 다시 찾는 단서.

    UIA 로 올라간 제목(window_title)은 Windows 11 에서 가상 데스크톱 이름일 수 있고, 작업
    표시줄처럼 제목이 없는 창도 있어 클래스가 필요하다.
    """
    try:
        import ctypes
        import ctypes.wintypes as wt

        hwnd = meta.get("hwnd") or _user32.WindowFromPoint(wt.POINT(x, y))
        root = _user32.GetAncestor(hwnd, 2) if hwnd else 0
        if not root or root == _user32.GetDesktopWindow():
            return
        buf = ctypes.create_unicode_buffer(512)
        _user32.GetClassNameW(root, buf, 512)
        meta["root_class"] = buf.value
        _user32.GetWindowTextW(root, buf, 512)
        meta["root_title"] = buf.value
        # 스토어 앱(계산기 등)은 창의 주인이 ApplicationFrameHost.exe 라 요소의 프로그램과 다르다
        pid = wt.DWORD()
        _user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
        meta["root_exe"] = _resolve_exe_name(pid.value) or ""
    except Exception:
        logger.debug("_add_root_window 실패 (무시)", exc_info=True)


def _smallest_at(infos, x: int, y: int):
    """(x, y) 를 포함하는 요소 중 식별할 수 있는 가장 작은 것. 없으면 None."""
    best, best_area = None, None
    for i in infos:
        r = _attr(i, "rectangle", None)
        if r is None or not (r.left <= x < r.right and r.top <= y < r.bottom):
            continue
        named = _attr(i, "name") or _attr(i, "automation_id")
        if not named and _attr(i, "control_type") not in ("Edit", "Document"):
            continue
        area = (r.right - r.left) * (r.bottom - r.top)
        if area > 0 and _attr(i, "visible", False) and (best is None or area <= best_area):
            best, best_area = i, area  # 같은 크기면 더 안쪽(뒤에 나오는) 요소
    return best


def _refine_container(info, x: int, y: int):
    """이름 없는 바깥 틀(Pane/Window)이 잡히면 같은 창에서 그 지점의 안쪽 요소를 찾는다.

    Windows 11 앱(XAML)은 ElementFromPoint 가 안쪽 버튼·문서 대신 바깥 틀을 돌려줄 때가 있다
    (실측 2026-12-16: 메모장 '파일' 메뉴와 문서 영역이 [Pane] 으로 선택됨). 못 찾으면 원본.
    """
    if _attr(info, "control_type") not in ("Pane", "Window", "Custom", "Group"):
        return info
    if _attr(info, "name") or _attr(info, "automation_id"):
        return info
    try:
        import ctypes
        import ctypes.wintypes as wt

        hwnd = _attr(info, "handle", 0) or _user32.WindowFromPoint(wt.POINT(x, y))
        root = _user32.GetAncestor(hwnd, 2) if hwnd else 0  # GA_ROOT
        buf = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(root, buf, 64)
        # 웹 페이지는 요소가 매우 많아 전체를 훑지 않는다 (브라우저는 바깥 틀 문제가 없다)
        if not root or buf.value in ("Chrome_WidgetWin_1", "MozillaWindowClass", "Progman"):
            return info
        return _smallest_at(_UIAElementInfo(root).descendants(), x, y) or info
    except Exception:
        logger.debug("_refine_container 실패 (원본 사용)", exc_info=True)
        return info


def _safe_str(fn, max_len: Optional[int] = None) -> Optional[str]:
    try:
        v = fn()
    except Exception:
        return None
    if v is None:
        return None
    s = str(v)
    return s[:max_len] if max_len else s


def _resolve_top_window_title(wrapper) -> Optional[str]:
    """element 의 최상위 window_text 를 따라간다. 무한 루프 방지."""
    cur = wrapper
    visited: set[int] = set()
    last_text: Optional[str] = None
    while cur is not None:
        try:
            h = getattr(cur, "handle", None)
            if h:
                if h in visited:
                    break
                visited.add(int(h))
            txt = cur.window_text() if hasattr(cur, "window_text") else None
            if txt:
                last_text = txt
            parent = cur.parent()
            if parent is None or parent is cur:
                break
            cur = parent
        except Exception:
            break
    return last_text


def _resolve_exe_name(pid: int) -> Optional[str]:
    """PID → 이미지 파일명 (basename 만). 실패 시 None."""
    try:
        import ctypes
        import ctypes.wintypes as wt

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return None
        try:
            buf = ctypes.create_unicode_buffer(260)
            size = wt.DWORD(260)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                full_path = buf.value
                # basename only — 보안상 절대 경로 노출 안 함
                idx = max(full_path.rfind("\\"), full_path.rfind("/"))
                return full_path[idx + 1 :] if idx >= 0 else full_path
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None
    return None


def _detect_is_password(wrapper, meta: dict) -> bool:
    """UIA IsPassword 직접 + heuristic fallback."""
    # 1) UIA IsPassword (가장 정확)
    try:
        elem = wrapper.element_info._element  # COM 래퍼의 IUIAutomationElement
        # CurrentIsPassword 는 BOOL property. 일부 컨트롤은 미지원 → 예외.
        val = getattr(elem, "CurrentIsPassword", None)
        if val:
            return True
    except Exception:
        pass

    # 2) 휴리스틱 — automation_id / class_name 에 'password' / 'pwd'
    auto_id = (meta.get("automation_id") or "").lower()
    cls = (meta.get("class_name") or "").lower()
    if (
        "password" in auto_id
        or "pwd" in auto_id
        or "password" in cls
        or "edit" in (meta.get("control_type") or "").lower()
        and ("pwd" in auto_id or "password" in cls)
    ):
        return True

    return False
