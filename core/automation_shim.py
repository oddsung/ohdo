# SPDX-License-Identifier: AGPL-3.0-or-later
"""생성 코드에 주입되는 데스크톱 자동화 헬퍼 소스 (devloop AI 사용자 테스트 결함 A/B/C).

실측(2026-12-15, S1): ohdo 는 "3/3 성공, 저장했습니다" 였으나 실제 파일은 없었다.
원인은 세 가지였고 각각을 헬퍼가 막는다.

- A. 사용자가 이미 열어 둔 창에 연결 → ``open_app_window()`` 가 **새로 뜬 창의 핸들**만 사용
- B. 대상 창 확인 없이 키 전송 → ``ensure_foreground()`` / ``input_text()`` /
  ``send_keys_to()`` 가 포그라운드를 확인하고, 아니면 키를 보내지 않고 예외
- D. 한글 입력 시 사용자 클립보드 덮어씀 → ``input_text()`` 가 클립보드 대신 유니코드 키 입력
- C. 저장 결과 미검증 → ``save_as_to_path()`` 가 다이얼로그 존재와 **파일 생성/갱신**을 확인

``workflow_engine._IME_COMPAT_SHIM`` 뒤에 붙어 커널 globals 에 exec 된다. 커널은 ``core``
패키지를 import 할 수 없고(경로 실행) 내보낸 프로젝트에도 ohdo 가 없으므로, 모듈 import 가
아니라 **자립형 소스 문자열**이어야 한다. import 는 함수 안에서만 한다(비-Windows exec 안전).
"""

# 생성 코드가 호출할 수 있는 공개 헬퍼 이름. 내보내기/샌드박스가 주입 필요 여부를 판단한다.
PUBLIC_HELPERS = (
    "find_picked",
    "click_picked",
    "type_picked",
    "drag_picked",
    "picked_value",
    "find_and_click",
    "open_app_window",
    "page_changes",
    "labeled_value",
    "page_items",
    "page_table",
    "find_image",
    "click_image",
    "type_at_image",
    "wait_image",
    "get_secret",
    "fill_form",
    "fill_placeholders",
    "fill_slides",
    "append_rows",
    "type_into",
    "ensure_foreground",
    "input_text",
    "send_keys_to",
    "save_as_to_path",
)

AUTOMATION_HELPERS_SRC = r'''
# 이 세션이 직접 띄운 창 {title_re: (hwnd, pid)}. 라이브러리 블럭은 스텝이 추가되면 다시
# exec 되므로 기존 값을 이어받아야 한다(초기화하면 "전체 실행"마다 새 창이 뜬다).
_ohdo_owned_windows = globals().get("_ohdo_owned_windows") or {}
_ohdo_u32_cache = None


def _ohdo_u32():
    """argtypes 를 지정한 전용 user32 (공유 ctypes.windll 의 프로토타입은 건드리지 않음)."""
    global _ohdo_u32_cache
    if _ohdo_u32_cache is None:
        import ctypes as c
        from ctypes import wintypes as w

        u = c.WinDLL("user32", use_last_error=True)
        u.SendMessageTimeoutW.argtypes = [
            w.HWND, w.UINT, w.WPARAM, c.c_void_p, w.UINT, w.UINT, c.c_void_p,
        ]
        u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.OpenInputDesktop.restype = c.c_void_p
        u.OpenInputDesktop.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        u.CloseDesktop.argtypes = [c.c_void_p]
        for name in ("GetForegroundWindow", "GetWindow", "GetDlgItem", "GetAncestor"):
            getattr(u, name).restype = w.HWND
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.GetAncestor.argtypes = [w.HWND, w.UINT]
        u.GetDlgItem.argtypes = [w.HWND, c.c_int]
        for name in (
            "IsWindow", "IsWindowVisible", "IsIconic", "SetForegroundWindow",
            "BringWindowToTop", "GetDlgCtrlID",
        ):
            getattr(u, name).argtypes = [w.HWND]
        _ohdo_u32_cache = u
    return _ohdo_u32_cache


def _ohdo_fg():
    return int(_ohdo_u32().GetForegroundWindow() or 0)


def _ohdo_is_window(hwnd):
    return bool(hwnd) and bool(_ohdo_u32().IsWindow(hwnd))


def _ohdo_title(hwnd):
    import ctypes as c

    buf = c.create_unicode_buffer(512)
    _ohdo_u32().GetWindowTextW(c.c_void_p(hwnd), buf, 512)
    return buf.value


def _ohdo_class(hwnd):
    import ctypes as c

    buf = c.create_unicode_buffer(256)
    _ohdo_u32().GetClassNameW(c.c_void_p(hwnd), buf, 256)
    return buf.value


def _ohdo_pid(hwnd):
    import ctypes as c

    pid = c.c_ulong(0)
    _ohdo_u32().GetWindowThreadProcessId(c.c_void_p(hwnd), c.byref(pid))
    return int(pid.value)


def _ohdo_owner(hwnd):
    return int(_ohdo_u32().GetWindow(hwnd, 4) or 0)  # GW_OWNER


def _ohdo_enum(parent=None):
    """top-level 창(parent=None) 또는 하위 창 전체의 hwnd 목록."""
    import ctypes as c
    from ctypes import wintypes as w

    found = []

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def _cb(hwnd, _lp):
        found.append(int(hwnd))
        return True

    if parent is None:
        _ohdo_u32().EnumWindows(_cb, 0)
    else:
        _ohdo_u32().EnumChildWindows(c.c_void_p(parent), _cb, 0)
    return found


def _ohdo_windows():
    """실제로 보이는 top-level 창. 일시중단된 스토어 앱 창(cloaked)은 제외한다 —
    포함하면 다시 켜진 계산기 등을 "원래 있던 창"으로 오인한다."""
    import ctypes as c

    out = []
    for hwnd in _ohdo_enum():
        if not _ohdo_u32().IsWindowVisible(hwnd):
            continue
        cloaked = c.c_int(0)
        try:
            c.windll.dwmapi.DwmGetWindowAttribute(c.c_void_p(hwnd), 14, c.byref(cloaked), 4)
        except Exception:
            pass
        if not cloaked.value:
            out.append(hwnd)
    return out


def _ohdo_hwnd(win):
    """pywinauto WindowSpecification/Wrapper 또는 정수 hwnd → 정수 hwnd."""
    if win is None:
        raise RuntimeError("대상 창이 없습니다 — 앱을 여는 앞 단계가 실패했는지 확인하세요.")
    hwnd = int((win if isinstance(win, int) else win.handle) or 0)
    if not _ohdo_is_window(hwnd):
        raise RuntimeError("대상 창이 없거나 이미 닫혔습니다.")
    return int(_ohdo_u32().GetAncestor(hwnd, 2) or hwnd)  # GA_ROOT — 최상위 창 기준으로 비교


def _ohdo_activate(hwnd):
    """창을 앞으로 가져오기 시도 (성공 여부는 호출자가 _ohdo_fg 로 확인)."""
    import ctypes as c

    u = _ohdo_u32()
    if u.IsIconic(hwnd):
        u.ShowWindow(c.c_void_p(hwnd), 9)  # 최소화된 창만 복원 (최대화 상태는 유지)
    u.BringWindowToTop(hwnd)
    if u.SetForegroundWindow(hwnd) and _ohdo_fg() == hwnd:
        return
    # Windows 는 "마지막 입력을 만든 프로세스"에만 전환을 허용한다. 0px 마우스 이동은
    # 사용자에게 영향 없이 그 조건을 만든다.
    # (AttachThreadInput 으로 다른 프로세스의 입력 큐에 붙는 방식은 쓰지 않는다 — 대상
    # 앱이 초기화 중일 때 불안정해질 수 있다. 전환이 끝내 안 되면 호출자가 예외를 낸다.)
    u.mouse_event(0x0001, 0, 0, 0, 0)
    u.SetForegroundWindow(hwnd)


def _ohdo_exe_name(pid):
    """pid → 실행 파일 이름(소문자). 실패 시 ''."""
    import ctypes as c
    import os as _os

    k = c.WinDLL("kernel32", use_last_error=True)  # 전용 인스턴스 (공유 프로토타입 보존)
    k.OpenProcess.restype = c.c_void_p
    k.CloseHandle.argtypes = [c.c_void_p]
    k.QueryFullProcessImageNameW.argtypes = [
        c.c_void_p, c.c_ulong, c.c_wchar_p, c.POINTER(c.c_ulong),
    ]
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = c.create_unicode_buffer(520)
        size = c.c_ulong(520)
        if k.QueryFullProcessImageNameW(h, 0, buf, c.byref(size)):
            return _os.path.basename(buf.value).lower()
        return ""
    finally:
        k.CloseHandle(h)


def _ohdo_screen_locked(cur=None):
    """PC 가 잠금 화면 상태인지 — 앞 창이 잠금 화면 앱이거나 입력 데스크톱을 열 수 없으면 True."""
    cur = _ohdo_fg() if cur is None else cur
    if cur and _ohdo_exe_name(_ohdo_pid(cur)) in ("lockapp.exe", "logonui.exe"):
        return True
    u = _ohdo_u32()
    desk = u.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not desk:
        return True  # 입력 데스크톱이 Winlogon(잠금/UAC 보안 화면)으로 넘어감
    u.CloseDesktop(desk)
    return False


_OHDO_LOCKED_MSG = (
    "PC 화면이 잠겨 있어(잠금 화면) 자동화 입력을 보낼 수 없습니다. 잠금을 해제한 뒤 "
    "다시 실행하세요 — 코드 문제가 아니므로 코드를 고칠 필요는 없습니다."
)


def _ohdo_require_fg(hwnd):
    """키 전송 직전 확인 — 다르면 보내지 않고 예외."""
    cur = _ohdo_fg()
    if cur != hwnd:
        if _ohdo_screen_locked(cur):
            raise RuntimeError(_OHDO_LOCKED_MSG)
        raise RuntimeError(
            f"입력 대상 창이 앞에 있지 않아 중단했습니다 (다른 창에 입력되는 것을 방지). "
            f"대상='{_ohdo_title(hwnd)}', 현재='{_ohdo_title(cur) if cur else '없음'}'"
        )


def ensure_foreground(win, timeout=3):
    """win 을 앞으로 가져오고 **실제로 앞에 왔는지 확인**한다. 실패 시 예외. hwnd 반환."""
    import time as _t

    hwnd = _ohdo_hwnd(win)
    deadline = _t.time() + timeout
    while True:
        if _ohdo_fg() != hwnd:
            _ohdo_activate(hwnd)
            _t.sleep(0.15)
        if _ohdo_fg() == hwnd:
            return hwnd
        if _t.time() >= deadline:
            _ohdo_require_fg(hwnd)
        _t.sleep(0.15)


def send_keys_to(win, *keys):
    """win 이 앞에 있을 때만 키/단축키 전송. 예: send_keys_to(win, 'ctrl', 's')."""
    import pyautogui as _p

    hwnd = ensure_foreground(win)
    if len(keys) > 1:
        force_english_ime(hwnd)  # 대기가 포함될 수 있어 전송 직전 확인보다 먼저 호출
    _ohdo_require_fg(hwnd)
    if len(keys) > 1:
        _p.hotkey(*keys)
    else:
        _p.press(keys[0])


def _ohdo_unicode_events(text):
    """text → SendInput 키 이벤트 [(vk, scan, flags)]. 줄바꿈/탭은 실제 키, 나머지는 UTF-16 단위."""
    events = []
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    for ch in text:
        if ch in "\n\t":
            vk = 0x0D if ch == "\n" else 0x09  # VK_RETURN / VK_TAB
            events += [(vk, 0, 0), (vk, 0, 0x0002)]  # KEYEVENTF_KEYUP
            continue
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):  # 이모지 등 서로게이트 쌍은 두 단위
            unit = int.from_bytes(data[i : i + 2], "little")
            events += [(0, unit, 0x0004), (0, unit, 0x0004 | 0x0002)]  # KEYEVENTF_UNICODE
    return events


def _ohdo_send_unicode(text):
    """클립보드를 쓰지 않고 text 를 포그라운드 창에 직접 입력 (SendInput KEYEVENTF_UNICODE)."""
    import ctypes as c
    from ctypes import wintypes as w

    class _Key(c.Structure):
        _fields_ = [
            ("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
            ("time", w.DWORD), ("dwExtraInfo", c.c_size_t),
        ]  # fmt: skip

    class _Union(c.Union):
        _fields_ = [("ki", _Key), ("pad", c.c_byte * 32)]  # MOUSEINPUT 크기에 맞춤

    class _Input(c.Structure):
        _fields_ = [("type", w.DWORD), ("u", _Union)]

    import time as _t

    user32 = c.WinDLL("user32", use_last_error=True)
    target = _ohdo_fg()
    # 한 글자(키 down/up 묶음)씩 보내고 대상 창이 처리할 때까지 기다린다 — 한꺼번에 몰아 보내면
    # 앱이 바쁠 때 글자가 마지막 글자로 바뀌어 들어갔다(실측 2026-12-15, Win11 메모장).
    for ch in str(text):
        events = _ohdo_unicode_events(ch)
        if not events:
            continue
        arr = (_Input * len(events))()
        for item, (vk, scan, flags) in zip(arr, events):
            item.type = 1  # INPUT_KEYBOARD
            item.u.ki = _Key(vk, scan, flags, 0, 0)
        sent = user32.SendInput(len(events), arr, c.sizeof(_Input))
        if sent != len(events):
            raise RuntimeError(
                f"키 입력이 차단됐습니다 ({sent}/{len(events)}, 오류 {c.get_last_error()}) — "
                "대상 앱이 관리자 권한으로 실행 중일 수 있습니다."
            )
        if target:
            res = c.c_size_t(0)
            _ohdo_u32().SendMessageTimeoutW(target, 0x0000, 0, None, 2, 1000, c.byref(res))  # WM_NULL
        _t.sleep(0.012)


def _ohdo_focused_text():
    """현재 입력 포커스 요소의 값 (UIA 읽기 전용). 읽을 수 없으면 None."""
    try:
        from pywinauto.controls.uiawrapper import UIAWrapper
        from pywinauto.uia_defines import IUIA
        from pywinauto.uia_element_info import UIAElementInfo

        el = UIAWrapper(UIAElementInfo(IUIA().iuia.GetFocusedElement()))
        try:
            return el.iface_value.CurrentValue
        except Exception:
            return el.iface_text.DocumentRange.GetText(-1)
    except Exception:
        return None


def _ohdo_verify_typed(text, timeout=2.0):
    """입력한 text 가 포커스 요소에 실제로 들어갔는지 확인. 읽을 수 없으면 확인 생략.

    내용이 뒤섞였는데도 '완료'로 끝나는 거짓 성공을 막는다.
    """
    import time as _t

    def norm(v):
        return str(v).replace("\r\n", "\n").replace("\r", "\n")

    want = norm(text)
    deadline = _t.time() + timeout
    value = None
    while _t.time() < deadline:
        value = _ohdo_focused_text()
        if value is None or want in norm(value):
            return
        _t.sleep(0.2)
    raise RuntimeError(
        f"입력 확인 실패 — 입력 칸에 '{text[:40]}' 이(가) 들어가지 않았습니다 "
        f"(현재 값 끝부분: '{norm(value)[-40:]}')."
    )


def _ohdo_wait_layout(hwnd, timeout=1.0):
    """force_english_ime 의 입력 언어 전환이 대상 창에 실제로 적용될 때까지 대기 (최대 timeout).

    전환 도중 보낸 입력이 뒤섞인 사례 1건(실측 2026-12-15, 재현 안 됨)에 대한 보강.
    """
    import ctypes as c
    import time as _t

    u = _ohdo_u32()
    deadline = _t.time() + timeout
    while _t.time() < deadline:
        tid = u.GetWindowThreadProcessId(c.c_void_p(hwnd), None)
        if (int(u.GetKeyboardLayout(tid) or 0) & 0xFFFF) == 0x0409:
            return
        _t.sleep(0.05)


def input_text(win, text):
    """win 이 앞에 있을 때만 현재 커서 위치에 text 입력. 클립보드는 쓰지 않는다.

    win=None 이면 현재 앞에 있는 창에 입력한다. ASCII 는 타이핑, 한글 등은 유니코드 입력.
    """
    import time as _t

    import pyautogui as _p

    text = str(text)
    hwnd = ensure_foreground(win if win is not None else _ohdo_fg())
    force_english_ime(hwnd)
    _ohdo_wait_layout(hwnd)
    if all(ord(ch) < 128 for ch in text):
        for i in range(0, len(text), 20):  # 긴 입력 도중 창이 바뀌면 거기서 멈춘다
            _ohdo_require_fg(hwnd)
            _p.write(text[i : i + 20])
        _t.sleep(0.2)
        return
    _ohdo_type_confirmed(hwnd, text)
    _t.sleep(0.2)
    _ohdo_verify_typed(text)


def _ohdo_type_confirmed(hwnd, text, per_char_timeout=1.5):
    """한글 등: 한 글자씩 보내고, 입력 칸에 실제로 들어간 것을 확인한 뒤 다음 글자를 보낸다.

    앱이 바쁜 사이 쌓인 글자들이 모두 마지막 글자로 바뀌어 들어갔다(실측 2026-12-15, Win11
    메모장 — 글자 간 간격만으로는 막지 못함). 입력 칸 값을 읽을 수 없는 앱은 간격만 둔다.
    들어가지 않으면 더 보내지 않고 예외.
    """
    import time as _t

    def norm(v):
        return str(v).replace("\r\n", "\n").replace("\r", "\n")

    readable = _ohdo_focused_text() is not None
    for i, ch in enumerate(text):
        _ohdo_require_fg(hwnd)
        _ohdo_send_unicode(ch)
        if not readable:
            _t.sleep(0.03)
            continue
        want = norm(text[: i + 1])
        deadline = _t.time() + per_char_timeout
        while True:
            value = _ohdo_focused_text()
            if value is None or want in norm(value):
                break
            if _t.time() >= deadline:
                raise RuntimeError(
                    f"입력 확인 실패 — {i + 1}번째 글자 '{ch}' 가 입력 칸에 들어가지 않았습니다 "
                    f"(현재 값 끝부분: '{norm(value)[-30:]}')."
                )
            _t.sleep(0.01)


_OHDO_UNTITLED = r"^\*?(제목 없음|Untitled)"
# 창은 떴지만 문서가 아직 안 붙은 로딩 중 제목. 이 상태에서 키를 보내면 메모장이 충돌해
# 같은 프로세스의 사용자 창까지 함께 닫혔다(실측 2026-12-15, Notepad 11.2609).
_OHDO_LOADING_TITLES = ("메모장", "Notepad")


def _ohdo_settled(hwnd, timeout=15, quiet=0.8):
    """창 제목이 로딩 상태를 벗어나 quiet 초 동안 바뀌지 않을 때까지 대기.

    준비되면 True, 그 사이 창이 사라지면 False, 시간 초과면 예외.
    """
    import time as _t

    deadline = _t.time() + timeout
    last, since = None, _t.time()
    while _t.time() < deadline:
        if not _ohdo_is_window(hwnd):
            return False
        title = _ohdo_title(hwnd)
        if title != last:
            last, since = title, _t.time()
        elif title.strip() not in _OHDO_LOADING_TITLES and _t.time() - since >= quiet:
            return True
        _t.sleep(0.1)
    raise RuntimeError(f"앱 창이 준비되지 않았습니다 (제목: '{last}').")


# 새 빈 문서: '제목 없음' + 수정 표시(*) 없음. '*제목 없음' 은 저장 안 된 사용자 메모가 복원된 것일 수 있다.
_OHDO_BLANK = r"^(제목 없음|Untitled) - "


def _ohdo_document_text(hwnd):
    """활성 문서 본문 (UIA 로 읽기만). 읽지 못하면 None."""
    try:
        from pywinauto import Desktop as _Desktop

        doc = _Desktop(backend="uia").window(handle=hwnd).child_window(
            control_type="Document", found_index=0
        )
        try:
            return doc.iface_value.CurrentValue
        except Exception:
            return doc.window_text()
    except Exception:
        return None


def _ohdo_is_blank_document(hwnd):
    import re as _re

    if not _re.match(_OHDO_BLANK, _ohdo_title(hwnd)):
        return False
    text = _ohdo_document_text(hwnd)
    return text is None or not text.strip()


def _ohdo_attach(hwnd, backend):
    from pywinauto import Application as _App

    app = _App(backend=backend).connect(handle=hwnd)
    # title 이 아니라 handle 로 고정 — title_re 는 접근할 때마다 다시 검색되어 같은 앱의
    # 다른(사용자) 창으로 바뀔 수 있다.
    return app, app.window(handle=hwnd)


def open_app_window(
    command, title_re, timeout=30, allow_existing=False, reuse=True, backend="uia", **popen_kwargs
):
    """앱을 실행하고 **새로 뜬 창**에 연결해 (app, win) 을 반환한다.

    이미 열려 있던 같은 앱의 창(사용자 작업물)은 쓰지 않는다. 이 세션이 앞서 띄운 창이
    살아 있으면 그 창을 재사용한다(reuse=False 면 항상 새 창).
    allow_existing=True: 창을 하나만 띄우는 앱 등에서, 새 창이 안 뜨면 기존 창을 쓴다.
    """
    import os as _os
    import re as _re
    import subprocess as _sp
    import time as _t

    owned = _ohdo_owned_windows.get(title_re)
    if reuse and owned and _ohdo_is_window(owned[0]) and _ohdo_pid(owned[0]) == owned[1]:
        ensure_foreground(owned[0])
        return _ohdo_attach(owned[0], backend)

    def _matching():
        return [h for h in _ohdo_windows() if _re.match(title_re, _ohdo_title(h))]

    # 숨김/cloaked 창도 포함 — 미리 떠 있던 숨은 창이 보이게 된 것을 새 창으로 오인하지 않게.
    before = set(_ohdo_enum())
    existing = _matching()
    _sp.Popen(command, **popen_kwargs)
    # 기존 창으로 대체 가능하면 오래 기다리지 않는다 (새 창이 안 뜨는 것이 정상인 앱).
    deadline = _t.time() + (min(timeout, 8) if allow_existing and existing else timeout)
    exe = command if isinstance(command, str) else command[0]
    args = [] if isinstance(command, str) else command[1:]
    is_notepad = _os.path.basename(exe).lower() in ("notepad", "notepad.exe") and not args
    relaunched = 0
    hwnd = 0
    while not hwnd and _t.time() < deadline:
        _t.sleep(0.25)
        hwnd = next((h for h in _matching() if h not in before), 0)
        # 제목이 안정될 때까지 아무 입력도 보내지 않는다. 그 사이 창이 사라지면 다시 찾는다.
        if hwnd and not _ohdo_settled(hwnd, timeout=max(1, deadline - _t.time())):
            before.add(hwnd)
            hwnd = 0
        # 메모장은 창이 하나도 없을 때 실행하면 이전 세션(저장 안 된 메모 포함)을 복원한 창을
        # 띄운다(실측). 그 창은 사용자 것이므로 건드리지 않고 그대로 두고, 한 번 더 실행해
        # 새 빈 창을 받는다 — 메모장 창이 이미 있으면 새 실행은 빈 창을 연다(실측).
        if hwnd and is_notepad and not _ohdo_is_blank_document(hwnd):
            before.add(hwnd)
            hwnd = 0
            if relaunched >= 2:
                raise RuntimeError(
                    "메모장에 빈 문서를 열지 못했습니다 (이전 세션 문서가 복원됨). "
                    "사용자 문서일 수 있어 입력하지 않았습니다."
                )
            relaunched += 1
            _sp.Popen(command, **popen_kwargs)

    if hwnd:
        ensure_foreground(hwnd, timeout=5)
        _ohdo_owned_windows[title_re] = (hwnd, _ohdo_pid(hwnd))
    elif allow_existing and existing:
        hwnd = next((h for h in existing if _ohdo_is_window(h)), 0)
        ensure_foreground(hwnd)
    else:
        hint = " 이미 열려 있는 창은 사용하지 않았습니다." if existing else ""
        raise RuntimeError(f"{timeout}초 안에 새 창이 열리지 않았습니다 ({title_re}).{hint}")
    return _ohdo_attach(hwnd, backend)


# ── 다른 이름으로 저장 ───────────────────────────────────────────────────────


def _ohdo_file_state(path):
    """저장 전후 비교용 {파일: (수정시각, 크기)}. 확장자가 없으면 앱이 붙인 확장자도 본다."""
    import glob as _g
    import os as _os

    names = [path]
    if not _os.path.splitext(path)[1]:
        names += _g.glob(_g.escape(path) + ".*")
    out = {}
    for name in names:
        try:
            st = _os.stat(name)
            out[name] = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
    return out


def _ohdo_filename_edit(dlg):
    """파일 다이얼로그의 파일명 입력칸 (검색창/주소창 Edit 은 컨트롤 ID 가 달라 제외됨)."""
    for child in _ohdo_enum(dlg):
        if _ohdo_class(child) == "Edit" and _ohdo_u32().GetDlgCtrlID(child) in (1001, 1148, 1152):
            return child
    return 0


def _ohdo_dialogs(target, known=()):
    """target 이 띄운(소유/같은 프로세스/현재 앞) 표준 다이얼로그 중 known 에 없는 것."""
    out = []
    for hwnd in _ohdo_windows():
        if hwnd in known or hwnd == target or _ohdo_class(hwnd) != "#32770":
            continue
        owner, chain = hwnd, []
        while owner and len(chain) < 10:
            owner = _ohdo_owner(owner)
            chain.append(owner)
        if target in chain or _ohdo_pid(hwnd) == _ohdo_pid(target) or _ohdo_fg() == hwnd:
            out.append(hwnd)
    return out


def _ohdo_wait_save_dialog(target, known, timeout):
    import time as _t

    deadline = _t.time() + timeout
    while _t.time() < deadline:
        for dlg in _ohdo_dialogs(target, known):
            if _ohdo_filename_edit(dlg):
                return dlg
        _t.sleep(0.15)
    return 0


def _ohdo_set_filename(dlg, path):
    """파일명 칸에 메시지로 직접 입력 — 키보드/클립보드/포커스를 쓰지 않는다. 값까지 확인."""
    import ctypes as c
    import time as _t

    u = _ohdo_u32()
    got = ""
    for _ in range(10):
        _t.sleep(0.2)  # 다이얼로그가 기본 파일명을 늦게 채워 덮어쓰는 경우 대비
        edit = _ohdo_filename_edit(dlg)
        if not edit:
            continue
        res = c.c_size_t(0)
        buf = c.create_unicode_buffer(path)
        u.SendMessageTimeoutW(edit, 0x000C, 0, buf, 2, 3000, c.byref(res))  # WM_SETTEXT
        _t.sleep(0.2)
        out = c.create_unicode_buffer(1024)
        u.SendMessageTimeoutW(edit, 0x000D, 1024, out, 2, 3000, c.byref(res))  # WM_GETTEXT
        got = out.value
        if got == path:
            return
    raise RuntimeError(f"저장 창에 파일 경로를 입력하지 못했습니다 (입력된 값: '{got}').")


def _ohdo_click_button(dlg, button_id):
    """다이얼로그 버튼 클릭 — 일반 다이얼로그(BM_CLICK)와 TaskDialog(TDM_CLICK_BUTTON)."""
    u = _ohdo_u32()
    button = int(u.GetDlgItem(dlg, button_id) or 0)
    if button:
        u.PostMessageW(button, 0x00F5, 0, 0)
    else:
        u.PostMessageW(dlg, 0x0466, button_id, 0)


def _ohdo_dialog_text(dlg):
    texts = [_ohdo_title(dlg)]
    texts += [_ohdo_title(h) for h in _ohdo_enum(dlg) if _ohdo_class(h) == "Static"]
    return " / ".join(t for t in texts if t)


def save_as_to_path(path, win=None):
    """'다른 이름으로 저장'을 수행하고 **파일이 실제로 저장됐는지 확인**한다. 저장 경로 반환.

    win: 저장할 앱의 창(권장). 생략하면 현재 앞에 있는 창을 대상으로 한다.
    저장 창이 안 열리거나, 파일이 생성/갱신되지 않으면 예외 — 성공한 척하지 않는다.
    이미 있는 파일은 덮어쓴다.
    """
    import os as _os
    import re as _re
    import time as _t

    path = _os.path.abspath(_os.path.expanduser(_os.path.expandvars(str(path))))
    if not _os.path.isdir(_os.path.dirname(path)):
        raise RuntimeError(f"저장할 폴더가 없습니다: {_os.path.dirname(path)}")

    target = ensure_foreground(win if win is not None else _ohdo_fg())
    before = _ohdo_file_state(path)
    known = set(_ohdo_dialogs(target))

    send_keys_to(target, "ctrl", "shift", "s")
    dlg = _ohdo_wait_save_dialog(target, known, 5)
    if not dlg and _re.match(_OHDO_UNTITLED, _ohdo_title(target)):
        # Ctrl+Shift+S 가 없는 앱: 저장한 적 없는 문서는 Ctrl+S 도 저장 창을 연다.
        # 기존 파일을 연 상태에서 보내면 원본을 덮어쓰므로 제목 없는 문서에만 쓴다.
        send_keys_to(target, "ctrl", "s")
        dlg = _ohdo_wait_save_dialog(target, known, 5)
    if not dlg:
        raise RuntimeError(f"'다른 이름으로 저장' 창이 열리지 않았습니다 ('{_ohdo_title(target)}').")

    known.add(dlg)
    try:
        _ohdo_set_filename(dlg, path)
    except Exception:
        _ohdo_click_button(dlg, 2)  # 저장 창을 남겨 두지 않는다
        raise
    _ohdo_click_button(dlg, 1)

    confirmed_at = 0
    closed_at = 0
    deadline = _t.time() + 20
    while _t.time() < deadline:
        _t.sleep(0.2)
        popups = _ohdo_dialogs(dlg, known) if _ohdo_is_window(dlg) else _ohdo_dialogs(target, known)
        if popups:
            if before and not confirmed_at:
                _ohdo_click_button(popups[0], 6)  # 덮어쓰기 확인 → '예' (기본 버튼은 '아니요')
                confirmed_at = _t.time()
            elif not confirmed_at or _t.time() - confirmed_at > 3:
                message = _ohdo_dialog_text(popups[0])
                _ohdo_click_button(popups[0], 2)
                _t.sleep(0.5)
                if _ohdo_is_window(dlg):
                    _ohdo_click_button(dlg, 2)
                raise RuntimeError(f"저장하지 못했습니다 ({path}): {message}")
            continue
        if _ohdo_is_window(dlg) and dlg in _ohdo_windows():
            continue
        closed_at = closed_at or _t.time()
        for name, state in _ohdo_file_state(path).items():
            if before.get(name) != state:
                return name
        if _t.time() - closed_at > 8:
            break
    if _ohdo_is_window(dlg) and dlg in _ohdo_windows():
        _ohdo_click_button(dlg, 2)
    raise RuntimeError(f"저장을 실행했지만 파일이 만들어지지 않았습니다: {path}")


# ── 웹: 범용 클릭 (가이드 ⑥ — 이전엔 AI 가 매 코드에 정의해야 했는데, 정의 없이 호출만 해
# NameError 가 났다(실측 2026-12-15). 주입해 두면 언제나 쓸 수 있다.) ──────────────


_OHDO_TABS = globals().get("_OHDO_TABS") or {}  # 브라우저마다 마지막으로 본 탭 목록


def _ohdo_new_tab(driver, known, wait=0.0):
    """known 에 없던 탭이 생겼으면 그 탭으로 옮긴다 (wait 초까지 기다려 본다). 옮겼으면 True."""
    import time as _t
    end = _t.time() + wait
    while True:
        try: fresh = [h for h in driver.window_handles if h not in known]
        except Exception: return False
        if fresh:
            try: driver.switch_to.window(fresh[-1])
            except Exception: return False
            print("참고: 새 탭이 열려 그 탭으로 옮겼습니다. 다음 동작은 새 탭에서 합니다.")
            return True
        if _t.time() >= end: return False
        _t.sleep(0.05)


def find_and_click(driver, locators, timeout=10, visible_only=False):
    """범용 웹 요소 클릭 함수.
    새 탭/창·iframe 자동 탐색, PUA 아이콘 문자 자동 처리, off-canvas JS click 지원.
    클릭으로 새 탭이 열리면 그 탭으로 옮긴다 — 다음 동작은 새 탭에서 한다
    (실측 2026-12-21, 네이버 '지도': 옛 탭에 남아 다음 클릭이 70초 넘게 걸렸다)."""
    key = getattr(driver, 'session_id', None) or id(driver)
    try: before = list(driver.window_handles)
    except Exception: before = None
    if before is not None and _OHDO_TABS.get(key):
        if _ohdo_new_tab(driver, _OHDO_TABS[key]):  # 앞 단계의 클릭이 늦게 연 탭
            before = list(driver.window_handles)
    el = _ohdo_find_and_click(driver, locators, timeout, visible_only)
    if before is not None:
        _ohdo_new_tab(driver, before, 0.4)
        try: _OHDO_TABS[key] = list(driver.window_handles)
        except Exception: pass
    return el


def _ohdo_find_and_click(driver, locators, timeout=10, visible_only=False):
    import time as _t, re as _re
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.action_chains import ActionChains
    def _q(v):  # XPath 글자 — 따옴표가 둘 다 들어 있으면 이어 붙인다 (실측 2026-12-17, 기사 제목)
        if '"' not in v: return f'"{v}"'
        if "'" not in v: return f"'{v}'"
        return 'concat(' + ', \'"\', '.join(f'"{p}"' for p in v.split('"')) + ')'
    def _bv(strat, val):
        # 셀레늄의 이름('link text' 등)도 받는다 — 전에는 모르는 이름을 XPath 로 넘겨 조용히 아무것도 못 찾았다
        bm = {'id': By.ID, 'css': By.CSS_SELECTOR, 'css selector': By.CSS_SELECTOR, 'xpath': By.XPATH,
              'name': By.NAME, 'class name': By.CLASS_NAME, 'class': By.CLASS_NAME, 'tag name': By.TAG_NAME}
        if strat in ('link text', 'link'):
            return By.XPATH, f'//a[normalize-space(.)={_q(" ".join(val.split()))}]'
        if strat == 'partial link text':
            return By.XPATH, f'//a[contains(normalize-space(.),{_q(" ".join(val.split()))})]'
        if strat == 'title':
            v = _re.sub(r'[\\uE000-\\uF8FF]', '', val).strip()
            return By.XPATH, f'//*[contains(normalize-space(@title),{_q(v)})]'
        if strat == 'text':
            v = _re.sub(r'[\\uE000-\\uF8FF]', '', val).strip()
            return By.XPATH, f'//*[not(self::script)][not(self::style)][./text()[contains(normalize-space(),{_q(v)})]]'
        if strat == 'xpath':  # xpath 전략: contains() 내부 값 앞뒤 공백 자동 제거
            val = _re.sub(r'contains\\(([^,]+),"([^"]+)"\\)',
                          lambda m: f'contains({m.group(1)},"{m.group(2).strip()}")', val)
        return bm.get(strat, By.XPATH), val
    def _click(ctx, by, val, vis, t):
        if vis:
            dl = _t.time()+t; el = None
            while _t.time() < dl:
                for _c in ctx.find_elements(by, val):
                    try:
                        _r = ctx.execute_script('var r=arguments[0].getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height};', _c)
                        if _r['w']>0 and _r['h']>0 and _r['x']>-10 and _r['y']>-10: el=_c; break
                    except Exception: continue
                if el: break
                _t.sleep(0.1)
            if el is None: raise Exception(f'visible 없음: {val}')
        else:
            el = WebDriverWait(ctx, t).until(EC.presence_of_element_located((by, val)))
        return _press(ctx, el)
    def _press(ctx, el):
        r = ctx.execute_script('var r=arguments[0].getBoundingClientRect();return {x:r.x,y:r.y};', el)
        if r['x']<0 or r['y']<0: ctx.execute_script('arguments[0].click()',el)
        else:
            try: ActionChains(ctx).move_to_element(el).click().perform()
            except Exception:
                try: el.click()
                except Exception: ctx.execute_script('arguments[0].click()',el)
        return el
    def _first_shown(limit):
        # 같은 글자의 숨겨진 요소가 앞에 있으면 그것이 눌려 다른 사이트로 갔다 (실측 2026-12-17, 네이버 '뉴스').
        # 화면에 보이고 자리가 멈춘 요소를 먼저 누른다. 첫 로케이터가 늦게 뜰 수 있어 1초는 그것만 기다린다.
        begin = _t.time()
        while True:
            spent = _t.time() - begin
            for i, (strat, val) in enumerate(locators):
                if i and spent < 1: break
                try:
                    for el in driver.find_elements(*_bv(strat, val)):
                        if not el.is_displayed(): continue
                        box = el.rect
                        if not (box['width'] > 0 and box['height'] > 0): continue
                        for _ in range(8):
                            _t.sleep(0.1)
                            if el.rect == box: break
                            box = el.rect
                        return el
                except Exception: continue  # 다시 그려지는 중 — 다음 바퀴에 새로 찾는다
            if spent >= limit: return None
            _t.sleep(0.2)
    el = _first_shown(min(timeout, 3))
    if el is not None:
        try: return _press(driver, el)
        except Exception: pass  # 그새 사라짐 — 아래의 기존 순서로 다시 찾는다
    last_err = None
    orig = None
    try: orig = driver.current_window_handle
    except Exception: pass
    for _i, (strat, val) in enumerate(locators):
        by, bval = _bv(strat, val)
        # 첫 로케이터만 끝까지 기다린다 — 그동안 페이지는 다 떴으므로 뒤의 것은 짧게 본다
        try: return _click(driver, by, bval, visible_only, timeout if _i == 0 else min(timeout, 2))  # 현재 컨텍스트
        except Exception as e: last_err = e
        try:  # 새 탭/창 탐색
            for h in driver.window_handles:
                if h == orig: continue
                try:
                    driver.switch_to.window(h)
                    return _click(driver, by, bval, visible_only, min(timeout,4))
                except Exception:
                    try: driver.switch_to.window(orig)
                    except Exception: pass
            try: driver.switch_to.window(orig)
            except Exception: pass
        except Exception as e: last_err = e
        try:  # iframe 탐색
            driver.switch_to.default_content()
            for _f in driver.find_elements(By.TAG_NAME,'iframe'):
                try:  # 프레임마다 오래 기다리면 프레임이 많은 페이지에서 몇 분이 걸린다 (네이버 첫 화면 11개)
                    driver.switch_to.frame(_f)
                    return _click(driver, by, bval, visible_only, min(timeout,0.5))
                except Exception: driver.switch_to.default_content()
        except Exception as e:
            last_err = e
            try: driver.switch_to.default_content()
            except Exception: pass
    # 링크 글자가 딱 맞지 않을 때: 그 글자로 시작하는 보이는 링크가 하나뿐이면 그것이다
    # (실측 2026-12-19: 'csv' 링크의 실제 글자는 'csv — CSV File Reading and Writing')
    words = [v for s, v in locators if s in ('link text', 'link', 'text')]
    for s, v in locators:
        m = _re.match(r"^//a\[normalize-space\((?:text\(\)|\.)\)\s*=\s*([\"'])(.+)\1\]$", v.strip()) if s == 'xpath' else None
        if m: words.append(m.group(2))
    for word in dict.fromkeys(" ".join(w.split()) for w in words if w.strip()):
        try: links = driver.find_elements(By.XPATH, f'//a[starts-with(normalize-space(.),{_q(word)})]')
        except Exception: continue
        near = []
        for a in links:
            try:
                rest = " ".join((a.text or "").split())[len(word):]
                if a.is_displayed() and rest and not (rest[0].isalnum() or rest[0] == '_'): near.append(a)
            except Exception: continue
        if len(near) == 1:
            print(f"참고: '{word}' 와 글자가 딱 맞는 링크가 없어, 그 글자로 시작하는 하나뿐인 링크를 눌렀습니다: {' '.join(near[0].text.split())[:80]}")
            return _press(driver, near[0])
        if len(near) > 1:
            last_err = f"'{word}' 로 시작하는 링크가 {len(near)}개입니다: {[' '.join(a.text.split())[:50] for a in near[:6]]}"
    raise Exception(f'클릭 실패: {locators} / {last_err}')


def page_changes(driver, page_before, timeout=5):
    """동작(클릭·제출) 전 페이지 텍스트와 비교해 **새로 나타나거나 바뀐 줄** 목록을 돌려준다.

    동작 결과 메시지를 짐작으로 고르면 제목·버튼 글자를 결과로 저장하는 실패가 났다
    (실측 2026-12-16). 새 줄이 나타날 때까지 timeout 초 기다린다. 처음 보는 줄이 없어도 순서가 바뀌었거나
    같은 글자가 더 생겼으면 그 줄들을, 줄어들기만 했으면 '사라짐: …' 을 돌려준다 — 정렬·삭제가 실제로
    됐는데 '변화 없음' 으로 실패 처리했다 (실측 2026-12-17, 실제 쇼핑몰). 변화가 없으면 빈 목록.
    """
    import difflib as _dl
    import time as _t

    from selenium.webdriver.common.by import By

    def _lines(text):
        return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]

    before = _lines(page_before)
    deadline = _t.time() + timeout
    while True:
        after = _lines(driver.find_element(By.TAG_NAME, "body").text)
        new = [ln for ln in after if ln not in before]
        if not new and after != before and _t.time() >= deadline:
            ops = _dl.SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
            new = [ln for op, _, _, a, b in ops if op != "equal" for ln in after[a:b]]
            new = new or [
                f"사라짐: {ln}" for op, a, b, _, _ in ops if op != "equal" for ln in before[a:b]
            ]
        if new or _t.time() >= deadline:
            # 다음 스텝은 page_new_lines 를 읽는다. 이번 코드가 다른 이름에 담아도 예전 동작의 결과가
            # 남지 않게 여기서 갱신한다 (실측 2026-12-17: 낡은 값을 결과 파일에 저장하고 '완료').
            globals()["page_new_lines"] = new
            return new
        _t.sleep(0.2)


_OHDO_LABELED_JS = """
var label = arguments[0], out = [];
var all = document.body ? document.body.querySelectorAll('*') : [];
for (var i = 0; i < all.length; i++) {
  var el = all[i], tag = el.tagName;
  if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TITLE') continue;
  var t = el.innerText || '';
  if (t.indexOf(label) < 0) continue;
  var deeper = false;  // 라벨을 품은 자식이 있으면 이 요소는 바깥 상자다 — 건너뛴다
  for (var j = 0; j < el.children.length; j++) {
    if ((el.children[j].innerText || '').indexOf(label) >= 0) { deeper = true; break; }
  }
  if (deeper) continue;
  // 표: 라벨 칸의 다음 칸(제목 줄이면 바로 아래 칸)이 값이다 — '일본 JPY (100엔)' 의 100 은 값이 아니다
  var cell = el.closest('td,th');
  if (cell && !/^\\s*[:：=]/.test(t.slice(t.indexOf(label) + label.length))) {
    var tr = cell.parentElement, next = cell.nextElementSibling;
    if (cell.tagName === 'TH' && !tr.querySelector('td')) {
      var below = cell.closest('table').rows[tr.rowIndex + 1];
      next = below ? below.cells[cell.cellIndex] : null;
    }
    if (next) { out.push([t, next.innerText || '', 'cell']); continue; }
  }
  var sib = el.nextElementSibling;
  out.push([t, sib ? (sib.innerText || sib.value || '') : '']);
}
return out;
"""


def labeled_value(driver, label, number=False, timeout=3):
    """페이지에서 라벨 옆의 값을 읽는다 — 예: '주문 수량: 37개' → '37개' (number=True → 37).

    실측(2026-12-16): 모든 요소를 돌며 '수량' 이 든 첫 요소를 고르면 body 같은 바깥 상자가
    걸려 페이지 전체 글이 값이 되고, 숫자만 뽑자 '371250'(37 과 1,250 이 붙음)으로 계산됐다.
    라벨을 직접 품은 가장 안쪽 요소만 보고, 라벨 뒤 글자(없으면 다음 형제 요소)를 값으로 쓴다.
    같은 말이 여러 곳에 있으면 '라벨: 값' 꼴로 딱 맞는 줄을 먼저 쓴다 — 실제 사이트에서 'Total' 이
    머리글 'Price Total' 에 걸려 소계를, 'Price' 가 안내문 'Prices and …' 에 걸려 문장을 저장하고
    '완료' 로 끝났다 (실측 2026-12-17). 화면이 바뀌는 중일 수 있어 timeout 초까지 다시 본다.
    못 찾으면 후보를 담아 예외.
    """
    import re as _re
    import time as _t

    word = _re.compile(r"[A-Za-z0-9]")
    deadline = _t.time() + timeout
    while True:
        found, seen = [], []
        for row in driver.execute_script(_OHDO_LABELED_JS, label) or []:
            text, sibling, cell = row[0], str(row[1]).strip(), len(row) > 2
            for line in str(text).splitlines():
                line = line.strip()
                if label not in line:
                    continue
                seen.append(line[:80])
                before, after = line.split(label, 1)
                # 영어 낱말의 일부(Price ⊂ Prices)는 그 라벨이 아니다
                if (word.match(label[-1]) and word.match(after[:1] or " ")) or (
                    word.match(label[0]) and word.match(before[-1:] or " ")
                ):
                    continue
                marked = bool(_re.match(r"\s*[:：=]", after))
                value = sibling if cell else after.strip().lstrip(":：=").strip() or sibling
                if not value:
                    continue
                if number:
                    m = _re.search(r"-?\d[\d,]*(?:\.\d+)?", value)
                    if not m:
                        continue
                    num = m.group().replace(",", "")
                    value = float(num) if "." in num else int(num)
                prose = not cell and not marked and len(after.strip()) > 40  # 안내문 속의 낱말
                found.append(((prose, bool(before.strip()), not (cell or marked)), value))
        if found or _t.time() >= deadline:
            break
        _t.sleep(0.3)
    if not found:
        raise RuntimeError(f"'{label}' 값을 페이지에서 찾지 못했습니다 / 라벨이 든 줄: {seen[:10]}")
    best = min(rank for rank, _ in found)
    same = list(dict.fromkeys(v for rank, v in found if rank == best))
    if len(same) > 1:
        print(f"참고: '{label}' 이(가) 여러 곳에 있어 첫 번째 값을 썼습니다: {same[:5]}")
    return same[0]


_OHDO_PARAS_JS = """
// 본문의 문단(p)을 화면 순서대로: [글자, 본문 영역(main·article) 안인가]. 메뉴·머리말·꼬리말·표·그림 설명은 뺀다.
var out = [], main = document.querySelector('main,article,[role=main]');
document.querySelectorAll('p').forEach(function (p) {
  if (!p.getClientRects().length) return;
  if (p.closest('nav,header,footer,aside,table,form,figure,[role=navigation],[role=banner],[role=contentinfo],[role=note]')) return;
  var t = (p.innerText || '').trim();
  if (t) out.push([t, !!(main && main.contains(p))]);
});
return out;
"""


def page_paragraphs(driver, limit=None, min_length=40, timeout=10):
    """웹 문서의 본문 문단을 화면 순서대로 돌려준다 → ['첫 문단', '둘째 문단', ...].

    실측(2026-12-19): '이 문서의 첫 문단' 을 읽는 코드가 문단이 본문 상자의 바로 아래 자식이라고 짐작해
    문단을 0개로 읽고 세 번 연속 실패했다(실제로는 한 겹 더 안쪽). 문단이 어디에 들어 있든 찾고,
    메뉴·머리말·꼬리말·표 안의 글과 min_length 글자보다 짧은 조각(좌표·안내 한 줄)은 뺀다.
    본문 영역(main·article)이 있으면 그 안의 문단만. 화면이 바뀌는 중일 수 있어 timeout 초까지 다시 본다.
    못 찾으면 예외 (짐작한 값을 돌려주지 않는다).
    """
    import time as _t

    deadline = _t.time() + timeout
    while True:
        rows = [(str(r[0]).strip(), bool(r[1])) for r in driver.execute_script(_OHDO_PARAS_JS) or []]
        long = [r for r in rows if len(" ".join(r[0].split())) >= min_length]
        inside = [r for r in long if r[1]]
        found = [r[0] for r in (inside or long)]
        if found or _t.time() >= deadline:
            break
        _t.sleep(0.3)
    if not found:
        seen = [r[0][:40] for r in rows[:5]]
        raise RuntimeError(
            f"페이지에서 본문 문단을 찾지 못했습니다 (제목: {getattr(driver, 'title', '')}, 짧은 문단: {seen})"
        )
    if limit and len(found) < limit:
        print(f"참고: 문단 {limit}개를 요청했지만 페이지에는 {len(found)}개뿐입니다")
    return found[:limit] if limit else found


_OHDO_BLOCKS_JS = """
// 화면에 보이는 글을 '줄(문단·칸·제목)' 단위로, 화면 순서대로 돌려준다.
// 글자 조각마다 그것을 담은 가장 가까운 줄 요소를 찾아 그 줄에 모은다 (굵은 글자·링크는 줄의 일부).
var out = [], at = new Map(), last = -1;
if (!document.body) return out;
var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), node;
while ((node = walker.nextNode())) {
  // 빈칸만 든 조각은 앞 줄의 낱말 사이 빈칸이다 (굵은 글자와 링크 사이 등)
  if (!/\\S/.test(node.nodeValue)) { if (last >= 0) out[last] += ' '; continue; }
  var el = node.parentElement;
  if (!el || el.closest('script,style,noscript,template')) continue;
  if (getComputedStyle(el).visibility === 'hidden') continue;
  while (el !== document.body && /^(inline|contents)/.test(getComputedStyle(el).display)) el = el.parentElement;
  if (!el.getClientRects().length) continue;
  if (!at.has(el)) { if (out.length >= 20000) break; at.set(el, out.length); out.push(''); }
  last = at.get(el);
  out[last] += node.nodeValue;
}
return out;
"""


def text_after(driver, text, count=1, timeout=10):
    """화면에서 text 가 든 줄을 찾아, 그 다음에 나오는 글(문단·줄)을 돌려준다.

    실측(2026-12-19): '○○ 줄 다음 문단' 을 읽을 때 그 글자가 링크 안에 있다고 짐작한 선택자가
    절반쯤 실패했다(실제로는 굵은 글자 안). 글자가 어느 요소에 있든 줄 전체에서 찾고,
    사이에 낀 빈 요소(구분선 등)는 건너뛴다. count 가 1 이면 글자, 2 이상이면 그 수만큼의 목록.
    화면이 바뀌는 중일 수 있어 timeout 초까지 다시 본다. 못 찾으면 예외.
    """
    import time as _t

    want = " ".join(str(text).split())
    if not want:
        raise ValueError("찾을 글자가 비어 있습니다")
    deadline = _t.time() + timeout
    while True:
        blocks = [" ".join(str(b).split()) for b in driver.execute_script(_OHDO_BLOCKS_JS) or []]
        blocks = [b for b in blocks if b]
        hits = [i for i, b in enumerate(blocks) if want in b]
        if not hits:  # 대소문자만 다른 경우
            hits = [i for i, b in enumerate(blocks) if want.lower() in b.lower()]
        # 그 글자로 시작하는 줄이 먼저다 — 본문 속에 지나가듯 나온 같은 말보다
        starts = [i for i in hits if blocks[i].lower().startswith(want.lower())]
        first = (starts or hits or [None])[0]
        following = [] if first is None else blocks[first + 1 : first + 1 + max(1, int(count))]
        if following or _t.time() >= deadline:
            break
        _t.sleep(0.3)
    if first is None:
        raise RuntimeError(f"화면에서 '{text}' 글자를 찾지 못했습니다 (제목: {getattr(driver, 'title', '')})")
    if not following:
        raise RuntimeError(f"'{text}' 다음에 나오는 글이 없습니다 (그 줄: {blocks[first][:80]})")
    if len(starts or hits) > 1:
        print(f"참고: '{text}' 이(가) {len(starts or hits)}곳에 있어 첫 번째를 기준으로 삼았습니다: {blocks[first][:60]}")
    return following[0] if int(count) <= 1 else following


def type_into(driver, locators, text, timeout=10):
    """웹 입력칸에 text 를 넣고 **실제로 들어갔는지 확인**한다. 넣은 요소를 돌려준다.

    locators: find_and_click 과 같은 [(전략, 값), ...] — 'id' / 'css' / 'xpath' / 'name'.
    목록(select)이면 그 글자의 항목을 고른다 — 고르면 화면을 새로 그리는 사이트에서도 다시 찾아 확인한다.
    입력칸(input/textarea/편집 가능 영역)이 아닌 요소는 건너뛴다. 실측(2026-12-16): 검색창을
    id='search' 로 짐작 → 실제로는 검색 버튼이라 아무것도 입력되지 않은 채 0건이 저장됨.
    못 넣으면 페이지의 실제 입력칸 목록을 담아 예외 — 재생성 때 정확한 셀렉터를 쓸 수 있게.
    """
    import time as _t

    from selenium.webdriver.common.by import By

    by_map = {"id": By.ID, "css": By.CSS_SELECTOR, "xpath": By.XPATH, "name": By.NAME}
    text = str(text)
    options: list = []

    def _pick(el, how, val):
        pairs = [((o.text or "").strip(), o) for o in el.find_elements(By.TAG_NAME, "option")]
        options[:] = [name for name, _ in pairs]
        want = text.strip().lower()
        hits = [p for p in pairs if p[0].lower() == want] or [p for p in pairs if want in p[0].lower()]
        if not want or len({name for name, _ in hits}) != 1:
            return None  # 없거나 여러 개면 짐작하지 않는다
        name, option = hits[0]
        option.click()
        _t.sleep(0.5)
        for again in driver.find_elements(how, val):
            if (again.tag_name or "").lower() != "select":
                continue
            chosen = [o for o in again.find_elements(By.TAG_NAME, "option") if o.is_selected()]
            if any((o.text or "").strip() == name for o in chosen):
                return again
        return None

    deadline = _t.time() + timeout
    while True:
        for strat, val in locators:
            try:
                elements = driver.find_elements(by_map.get(strat, By.XPATH), val)
            except Exception:
                continue
            for el in elements:
                try:
                    tag = (el.tag_name or "").lower()
                    if tag == "select":
                        picked = _pick(el, by_map.get(strat, By.XPATH), val)
                        if picked is not None:
                            return picked
                        continue
                    kind = (el.get_attribute("type") or "text").lower()
                    editable = tag == "textarea" or (
                        tag == "input"
                        and kind not in ("button", "submit", "reset", "checkbox", "radio", "image")
                    )
                    editable = editable or el.get_attribute("contenteditable") == "true"
                    if not editable or not el.is_displayed():
                        continue
                    try:
                        el.clear()
                    except Exception:
                        driver.execute_script("arguments[0].value='';", el)
                    el.send_keys(text)
                    got = el.get_attribute("value")
                    if got is None:
                        got = el.text
                    if (got or "").strip() == text.strip():
                        return el
                except Exception:
                    continue
        if _t.time() >= deadline:
            break
        _t.sleep(0.3)
    if options:
        raise RuntimeError(f"목록에서 '{text[:30]}' 을(를) 하나로 고르지 못했습니다. 목록의 항목: {options[:40]}")
    fields = []
    for el in driver.find_elements(By.CSS_SELECTOR, "input, textarea, [contenteditable='true']"):
        try:
            fields.append(
                {k: el.get_attribute(k) for k in ("id", "name", "type", "placeholder") if el.get_attribute(k)}
            )
        except Exception:
            continue
    raise RuntimeError(f"입력칸에 '{text[:30]}' 을(를) 넣지 못했습니다 {locators}. 페이지의 입력칸: {fields}")


_OHDO_ITEMS_JS = r"""
var priced = arguments[0], section = (arguments[1] || '').replace(/\s+/g, '');
var PRICE = /(?:[₩$€£¥￥₹]|KRW|USD|EUR|GBP|JPY)\s*\d|\d\s*(?:원|円|元|[€£]|달러|유로|엔(?![가-힣])|KRW|USD|EUR|GBP|JPY)/;
// 할인 전 가격(취소선)·배송비·단위 가격을 뺀 글자만 모은다
function texts(root) {
  var out = [], w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), n, last = null;
  while ((n = w.nextNode())) {
    var t = n.nodeValue.trim(); if (!t) continue;
    var skip = false;
    for (var e = n.parentElement; e; e = e.parentElement) {
      var st = getComputedStyle(e);
      if (/^(SCRIPT|STYLE|DEL|S|STRIKE)$/.test(e.tagName) || st.textDecorationLine.indexOf('line-through') >= 0
          || st.display === 'none' || st.visibility === 'hidden') { skip = true; break; }
      if (e === root) break;
    }
    if (skip) continue;
    // 숫자를 한 자리씩 나눠 그리는 화면('179,' '1' '00') — 한 줄에 붙어 있는 조각은 한 숫자다
    var r = document.createRange(); r.selectNodeContents(n); var box = r.getBoundingClientRect();
    if (out.length && last && /[\d,.]$/.test(out[out.length - 1]) && /^[\d,.]+$/.test(t)
        && Math.abs(box.left - last.right) < 2 && Math.abs(box.top - last.top) < 4) out[out.length - 1] += t;
    else out.push(t);
    last = box;
  }
  return out;
}
function clean(list) {
  return list.join('\n').replace(/(?:배송비?|택배비?|적립금?|쿠폰|할인\s*금액|shipping)[^\d\n]{0,8}\n?\s*[\d,]+\s*원?/gi, '')
    .replace(/당\s*[\d,]+\s*원/g, '');
}
function title(el) {
  var c = el.querySelectorAll('h1,h2,h3,h4,h5,h6,a'), best = '';
  if (el.tagName === 'A' && !c.length) c = [el];
  for (var i = 0; i < c.length; i++) {
    // 순위 숫자가 윗줄에 따로 있으면('1' / 제목) 그 다음 줄이 제목이다
    var t = (c[i].innerText || '').split('\n').map(function (x) { return x.trim(); })
      .filter(function (x) { return x && !/^\d{1,3}$/.test(x); })[0] || '';
    // 링크 하나가 제목·요약·날짜를 모두 감싸면 그 안에서 제목으로 표시된 부분만 (실측 2026-12-17, 정책브리핑)
    var head = c[i].querySelector('h1,h2,h3,h4,h5,h6,strong,b,[class*=title],[class*=subject],[class*=tit]');
    var ht = head && head.getClientRects().length ? (head.innerText || '').split('\n')[0].trim() : '';
    if (ht.length > 1 && !/^\d{1,3}$/.test(ht) && (c[i].innerText || '').trim().length > ht.length * 1.5) t = ht;
    if (/(?:\.{3}|…)$/.test(t)) {  // 잘려 보이는 제목 — 전체 제목이 따로 적혀 있으면 그것을 쓴다
      var src = c[i].title ? c[i] : c[i].querySelector('[title]') || c[i];
      var full = (src.title || c[i].getAttribute('aria-label') || '').trim();
      if (full.indexOf(t.replace(/(?:\.{3}|…)$/, '').trim()) === 0) t = full;
    }
    if (t.length > 1 && !PRICE.test(t) && !/^[\d,.%()\s조억만원+\-]+$/.test(t) && t.length > best.length) best = t;
  }
  return best;
}
function find(all, label) {
var best = null, score = 0;
for (var i = 0; i < all.length; i++) {
  var groups = {}, kids = all[i].children;
  if (kids.length < 2 || all[i].closest('nav,header,footer')) continue;
  for (var j = 0; j < kids.length; j++) {
    var k = kids[j];
    if (!k.offsetParent && getComputedStyle(k).position !== 'fixed') continue;
    var key = k.tagName + '.' + (k.classList[0] || '');
    (groups[key] = groups[key] || []).push(k);
  }
  for (var g in groups) {
    if (groups[g].length < 2) continue;
    var hit = groups[g].filter(function (e) {
      return priced ? PRICE.test(clean(texts(e))) : title(e).length >= 2;
    });
    // 긴 제목의 수로 목록인지(메뉴가 아닌지) 판단하되, 고른 목록의 짧은 제목('공지')은 빼지 않는다 —
    // 빼면 순서가 밀린 5개가 저장되고 '완료' 로 끝났다 (실측 2026-12-17)
    var now = priced ? hit.length : hit.filter(function (e) { return title(e).length >= 8; }).length;
    if (now < 2 || now * 2 < hit.length) continue;
    if (label) {  // 이름표 뒤에 처음 나오는 목록 (같은 자리면 긴 것)
      if (!(label.compareDocumentPosition(hit[0]) & 4)) continue;
      var gap = best && best[0] !== hit[0] && !best[0].contains(hit[0]) && !hit[0].contains(best[0]);
      if (!best || (gap ? hit[0].compareDocumentPosition(best[0]) & 4 : now > score)) { best = hit; score = now; }
    } else if (!best || now > score) { best = hit; score = now; }
  }
}
return best;
}
var best = null, every = document.body ? Array.from(document.body.querySelectorAll('*')) : [];
if (!section) best = find(every);
else {  // 묶음의 이름표에서 바깥으로 나가며 목록이 처음 나오는 상자 — 메뉴의 같은 글자보다 작은 상자가 이긴다
  var size = Infinity;
  // 이름표 요소의 글자 전체가 그 이름이거나, 요소가 직접 가진 글자만 그 이름일 때
  // (실측 2026-12-19: <h2>실시간 인기뉴스 <i>12.19. 11:42 기준</i></h2> — 전체 글자로는 맞는 요소가 없었다)
  function named(e, loose) {
    var own = '';
    for (var n = e.firstChild; n; n = n.nextSibling) if (n.nodeType === 3) own += n.nodeValue;
    own = own.replace(/\s+/g, '');
    if (!loose) return (e.innerText || '').replace(/\s+/g, '') === section || own === section;
    // 이름의 일부만 준 경우('실시간' ← '실시간 인기뉴스') — 짧은 이름표가 그 글자로 시작할 때만
    return own.length <= 30 && own.indexOf(section) === 0;
  }
  [false, true].forEach(function (loose) {
    if (best) return;
    every.forEach(function (e) {
      if (!e.getClientRects().length || !named(e, loose)) return;
      for (var box = e.parentElement, up = 0; box && box !== document.body && up < 6; box = box.parentElement, up++) {
        var inside = [box].concat(Array.from(box.querySelectorAll('*')));
        if (inside.length >= size) break;
        var got = find(inside, e);
        if (got) { best = got; size = inside.length; break; }
      }
    });
  });
}
return (best || []).map(function (e) {
  var ts = texts(e), a = e.tagName === 'A' ? e : e.querySelector('a[href]');
  var plain = ts.filter(function (t) { return !/^[\d,.%\s원₩$€£¥￥₹+\-]*$/.test(t); });
  return { name: title(e) || plain[0] || '', clean: clean(ts), text: ts.join(' '), link: a ? a.href : '' };
});
"""


def page_items(driver, limit=None, priced=True, timeout=10, section=None):
    """웹 페이지에서 반복되는 목록(상품·기사 등)을 화면 순서대로 읽는다.

    돌려주는 값: [{"name", "price"(숫자), "text", "link"}, ...]. priced=False 면 가격 없는 목록(기사 등)이고
    price 는 None. 할인 전 가격(취소선)과 배송비는 가격으로 보지 않는다. section: 화면에 적힌 묶음의
    이름('많이 본 뉴스') — 그 아래 목록만 읽는다. 없으면 가장 긴 목록이라 다른 묶음을 읽을 수 있다.
    실측(2026-12-17): 화면 구조를 짐작한 코드가 페이지 제목을 상품명으로 저장하고 '완료' 로 끝났다.
    못 찾으면 예외 (짐작한 값을 돌려주지 않는다).
    """
    import re as _re
    import time as _t

    deadline, last, rows = _t.time() + timeout, -1, []
    while True:
        rows = driver.execute_script(_OHDO_ITEMS_JS, bool(priced), section or "") or []
        steady = rows and len(rows) == last  # 늦게 그려지는 목록 — 개수가 그대로일 때까지
        if steady and (not limit or len(rows) >= limit):
            break
        if _t.time() >= deadline:
            break
        if steady:  # 더 필요하면 아래로 내려 이어서 불러온다
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
        last = len(rows)
        _t.sleep(0.6)
    if not rows:
        kind = "가격이 있는 목록" if priced else "목록"
        kind = f"'{section}' 묶음의 {kind}" if section else kind
        raise RuntimeError(
            f"페이지에서 {kind}을 찾지 못했습니다. 열 제목이 있는 표이면 page_table 로 읽으세요 (제목: {driver.title})"
        )
    out = []
    for r in rows[:limit] if limit else rows:
        price = None
        if priced:
            m = _re.search(
                r"(?:[₩$€£¥￥₹]|KRW|USD|EUR|GBP|JPY)\s*(\d[\d,]*(?:\.\d+)?)"
                r"|(\d[\d,]*(?:\.\d+)?)\s*(?:원|円|元|[€£]|달러|유로|엔(?![가-힣])|KRW|USD|EUR|GBP|JPY)",
                r["clean"],
            )
            num = m.group(1) or m.group(2)
            if _re.search(r"^\d+,\d{2}$", num):  # 12,99 € — 쉼표가 소수점인 나라
                num = num.replace(",", ".")
            num = num.replace(",", "")
            price = float(num) if "." in num else int(num)
        out.append({"name": r["name"], "price": price, "text": r["text"], "link": r["link"]})
    if limit and len(out) < limit:
        print(f"참고: {limit}개를 요청했지만 페이지에는 {len(out)}개뿐입니다")
    return out


_OHDO_TABLE_JS = r"""
function cells(row) {
  var list = row.cells ? Array.from(row.cells)
    : Array.from(row.querySelectorAll('[role=cell],[role=gridcell],[role=columnheader],[role=rowheader]'));
  return list.map(function (c) {
    var alt = Array.from(c.querySelectorAll('img[alt]')).map(function (i) { return i.alt; }).join(' ');
    return [(c.innerText || '').trim(), alt, c.tagName === 'TH' || c.getAttribute('role') === 'columnheader'];
  });
}
return Array.from(document.querySelectorAll('table,[role=table],[role=grid]')).filter(function (t) {
  return t.getClientRects().length;
}).map(function (t) {
  return Array.from(t.rows || t.querySelectorAll('[role=row]')).filter(function (r) {
    return r.getClientRects().length;
  }).map(cells);
});
"""


def _ohdo_table_value(text):
    """표 칸의 글자 → 값. '1\\n삼성전자' 의 순위는 떼고, 숫자뿐이면 숫자로 ('007' 같은 번호는 그대로)."""
    import re as _re

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1 and _re.fullmatch(r"\d{1,3}", lines[0]) and not _re.match(r"[-+(\d]", lines[1]):
        lines = lines[1:]
    text = " ".join(lines)
    if _re.fullmatch(r"-?(?:0|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)(?:\.\d+)?", text):
        num = text.replace(",", "")
        return float(num) if "." in num else int(num)
    return text


def page_table(driver, columns, rows=None, limit=None, timeout=10):
    """웹 페이지의 표(제목 줄이 있는 것)를 열 제목으로 읽는다 → [{열: 값}, ...] (화면 순서).

    columns: 읽을 열 제목들 (다르게 적힐 수 있으면 [이름, 다른 이름], 결과의 이름은 첫째 것). 화면에 순위 열이 없으면
    '순위' 는 위에서부터 센다. rows: 특정 줄만 — 줄마다 첫 열 쪽 이름(다르게 적힐 수 있으면 [이름, 다른 이름]).
    실측(2026-12-17, 네이버 증권): 줄 글자에서 숫자를 짐작해 뽑은 코드가 종목명에 금액을, 현재가에 순위를
    저장하고 '완료' 로 끝났다. 열이나 줄을 찾지 못하면 예외 (짐작한 값을 돌려주지 않는다).
    """
    import re as _re
    import time as _t

    def _key(s):
        return _re.sub(r"\s+", "", str(s)).lower()

    def _col(heads, wants):
        for want in wants:
            at = _col_one(heads, _key(want))
            if at is not None:
                return at
        return -1 if any(_key(w) in ("순위", "번호", "rank", "no", "no.") for w in wants) else None

    def _col_one(heads, w):
        same = [i for i, h in enumerate(heads) if h == w]
        near = [i for i, h in enumerate(heads) if h and w and (w in h or h in w)]
        return same[0] if same else near[0] if len(near) == 1 else None

    columns = [columns] if isinstance(columns, str) else list(columns)
    columns = [[c] if isinstance(c, str) else list(c) for c in columns]
    deadline, last, seen, best = _t.time() + timeout, -1, [], None
    while True:
        best, seen = None, []
        for table in driver.execute_script(_OHDO_TABLE_JS) or []:
            at = next((i for i, r in enumerate(table) if len(r) > 1 and sum(c[2] for c in r) > len(r) / 2), None)
            if at is None:
                continue
            heads = [c[0] for c in table[at]]
            seen.append([" ".join(h.split()) for h in heads if h.strip()])
            idx = [_col([_key(h) for h in heads], c) for c in columns]
            body = [r for r in table[at + 1:] if len(r) == len(heads) and any(c[0] for c in r)]
            if None not in idx and max(idx) >= 0 and body and (best is None or len(body) > len(best[1])):
                best = (idx, body)
        count = len(best[1]) if best else 0
        if count and count == last:  # 늦게 그려지는 표 — 줄 수가 그대로일 때까지
            break
        if _t.time() >= deadline:
            break
        last = count
        _t.sleep(0.5)
    if not best:
        raise RuntimeError(f"표에서 열 {columns} 을(를) 찾지 못했습니다. 표의 제목: {seen[:5]}")
    idx, body = best
    place = {id(r): n for n, r in enumerate(body, 1)}
    if rows is not None:
        picked = []
        for names in rows:
            names = [names] if isinstance(names, str) else list(names)
            found = None
            for exact in (True, False):
                for name in names:
                    w = _key(name)
                    hit = [
                        r for r in body
                        if any(
                            (w == k if exact else w in k)
                            for c in r[:3]
                            for k in (_key(_ohdo_table_value(c[0])), _key(c[1]))
                            if k
                        )
                    ]
                    if len(hit) == 1 or (exact and hit):
                        found = hit[0]
                        break
                if found:
                    break
            if found is None:
                raise RuntimeError(f"표에서 {names} 줄을 하나로 찾지 못했습니다. 표의 제목: {seen[:5]}")
            picked.append(found)
        body = picked
    out = [
        {c[0]: place[id(r)] if i < 0 else _ohdo_table_value(r[i][0]) for c, i in zip(columns, idx)} for r in body
    ]
    if limit and len(out) < limit:
        print(f"참고: {limit}줄을 요청했지만 표에는 {len(out)}줄뿐입니다")
    if limit and len(out) > limit:
        # 실측(2026-12-18, 설치본): '전부' 라는 요청에 limit=20 을 넣은 코드가 23줄 표의 끝 3줄을 말없이 버렸다
        print(f"참고: 표 {len(out)}줄 가운데 위 {limit}줄만 읽었습니다")
    return out[:limit] if limit else out


def _ohdo_cell_text(value):
    """엑셀 값 → 문서에 넣을 글자 (날짜는 2026-12-17, 12.0 은 12)."""
    if value is None or value != value:  # None · NaN
        return ""
    if hasattr(value, "strftime"):
        has_time = any(getattr(value, k, 0) for k in ("hour", "minute", "second"))
        return value.strftime("%Y-%m-%d %H:%M" if has_time else "%Y-%m-%d")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _ohdo_fill_text(text, values, missing):
    import re as _re

    count = 0

    def put(m):
        nonlocal count
        key = (m.group(1) or m.group(2)).strip()
        if key.replace(" ", "") not in values:
            missing.add(key)
            return m.group()
        count += 1
        return values[key.replace(" ", "")]

    pattern = r"\{\{\s*([^{}\n]{1,40}?)\s*\}\}|\{\s*([^\W\d][\w ]{0,39}?)\s*\}"
    return _re.sub(pattern, put, text), count


def fill_placeholders(target, row):
    """{{이름}} 또는 {이름} 자리를 row(제목→값)의 값으로 모두 채운다.

    target: 글자(str) → 채운 글자를 돌려준다 / 워드 Document·파워포인트 슬라이드 → 서식을 지키며 그 자리에서 채운다.
    표·머리글·글상자 안도 채우고, 자리표시가 여러 조각으로 나뉘어 있어도 찾는다.
    채우지 못한 자리가 하나라도 남거나 자리표시가 아예 없으면 예외.
    실측(2026-12-17): {이름} 만 바꾸고 {과정}·{수료일} 이 그대로 남은 메일이 '완료' 로 저장됐다.
    """
    values = {str(k).replace(" ", ""): _ohdo_cell_text(v) for k, v in dict(row).items()}
    missing: set = set()
    total = 0
    result = target
    if isinstance(target, str):
        result, total = _ohdo_fill_text(target, values, missing)
    else:
        if hasattr(target, "sections") and hasattr(target, "element"):  # 워드
            roots = [target.element.body]
            for sec in target.sections:
                for part in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
                    if not part.is_linked_to_previous:
                        roots.append(part._element)
        else:  # 파워포인트 슬라이드
            roots = [target._element]
        for root in roots:
            for para in root.iter():
                if not str(para.tag).endswith("}p"):
                    continue
                total += _ohdo_fill_paragraph(para, values, missing)
    if missing:
        raise RuntimeError(f"채울 값이 없는 자리: {sorted(missing)} / 쓸 수 있는 제목: {sorted(values)}")
    if not total:
        raise RuntimeError("문서에서 {{이름}} 같은 자리표시를 찾지 못했습니다")
    return result


def _ohdo_fill_paragraph(para, values, missing):
    """한 문단의 자리표시를 채운다 — 첫 조각의 서식을 쓴다."""
    import re as _re

    nodes = []
    for t in para.iter():
        if not str(t.tag).endswith("}t"):
            continue
        up = t.getparent()
        while not str(up.tag).endswith("}p"):
            up = up.getparent()
        if up is para:  # 글상자 안 문단은 그 문단 차례에 처리한다
            nodes.append(t)
    joined = "".join(t.text or "" for t in nodes)
    total = 0
    for m in reversed(list(_re.finditer(r"\{\{[^{}\n]*\}\}|\{[^{}\n]*\}", joined))):
        new, n = _ohdo_fill_text(m.group(), values, missing)
        if not n:
            continue
        total += n
        pos, first = 0, True
        for t in nodes:
            text = t.text or ""
            a, b = max(m.start() - pos, 0), min(m.end() - pos, len(text))
            pos += len(text)
            if a >= b:
                continue
            t.text = text[:a] + (new if first else "") + text[b:]
            first = False
            if t.text != t.text.strip() and "wordprocessingml" in str(t.tag):
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return total


def fill_slides(prs, rows, slide_index=0):
    """prs 의 한 슬라이드를 rows 수만큼 복사하고 각각 {{제목}} 자리를 채운다 (저장은 prs.save).

    그림·서식까지 복사한다. 실측(2026-12-17): 원본을 먼저 채운 뒤 복사해 모든 슬라이드가 첫 사람이 됐다.
    """
    import copy as _copy

    rows = [dict(r) for r in rows]
    if not rows:
        raise RuntimeError("채울 자료가 비어 있습니다")
    source = prs.slides[slide_index]
    slides = [source]
    ids = prs.slides._sldIdLst
    for i in range(1, len(rows)):
        new = prs.slides.add_slide(source.slide_layout)
        rel_map = {}
        for rid, rel in source.part.rels.items():
            if rel.reltype.endswith(("/slideLayout", "/notesSlide")):
                continue
            if rel.is_external:
                rel_map[rid] = new.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
            else:
                rel_map[rid] = new.part.relate_to(rel.target_part, rel.reltype)
        tree = new.shapes._spTree  # 객체는 그대로 두고 내용만 바꾼다
        for el in list(tree):
            tree.remove(el)
        for el in source.shapes._spTree:
            tree.append(_copy.deepcopy(el))
        bg = source._element.cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg")
        if bg is not None:
            new._element.cSld.insert(0, _copy.deepcopy(bg))
        for el in new._element.cSld.iter():
            for key, val in list(el.attrib.items()):
                if "officeDocument/2006/relationships" in key and val in rel_map:
                    el.set(key, rel_map[val])
        moved = ids[-1]  # 원본 바로 뒤에 순서대로 둔다
        ids.remove(moved)
        ids.insert(slide_index + i, moved)
        slides.append(new)
    for slide, row in zip([prs.slides[slide_index + i] for i in range(len(rows))], rows):
        fill_placeholders(slide, row)
    return slides


def append_rows(path, rows, sheet=None):
    """엑셀 파일 맨 아래에 rows([{제목: 값}, ...])를 이어 쓴다 — 기존 제목 줄에 맞춰 넣는다.

    파일이 없으면 제목 줄부터 새로 만든다. 파일의 제목과 맞지 않으면 실제 제목을 알려 주고 예외.
    실측(2026-12-17): 제목이 날짜·통화·환율인 파일에 [날짜, 달러값, 엔화값] 을 넣고 '완료' 로 끝났다.
    """
    import os as _os

    import openpyxl as _xl

    rows = [dict(r) for r in ([rows] if isinstance(rows, dict) else rows)]
    if not rows:
        raise RuntimeError("추가할 내용이 비어 있습니다")
    keys = list(dict.fromkeys(str(k) for r in rows for k in r))
    if _os.path.exists(path):
        wb = _xl.load_workbook(path)
        ws = wb[sheet] if sheet else wb.active
    else:
        wb = _xl.Workbook()
        ws = wb.active
        if sheet:
            ws.title = sheet
    filled = [r for r in ws.iter_rows() if any(c.value is not None for c in r)]
    if not filled:
        for i, k in enumerate(keys, 1):
            ws.cell(1, i, k)
        head, last, sample = {k: i for i, k in enumerate(keys, 1)}, 1, None
    else:
        # 제목 줄 = 추가할 제목이 가장 많이 들어 있는 줄 (위에 큰 제목이 따로 있는 표도 있다)
        def names(r):
            return {str(c.value).strip(): c.column for c in r if c.value is not None}

        head = max((names(r) for r in filled[:10]), key=lambda h: sum(k in h for k in keys))
        unknown = [k for k in keys if k not in head]
        if unknown:
            raise RuntimeError(
                f"엑셀 제목과 맞지 않습니다: {unknown} / 파일의 제목: {list(names(filled[0]))}"
            )
        last, sample = filled[-1][0].row, filled[-1][0].row
        # 지금까지 늘 채워져 있던 열을 빼먹은 줄은 쓰지 않는다 (일부러 비우려면 None 을 넣는다)
        top = next(r[0].row for r in filled if names(r) == head)
        body = [r[0].row for r in filled if r[0].row > top]
        full = [
            k for k, col in head.items()
            if body and all(ws.cell(n, col).value is not None for n in body)
        ]
        for r in rows:
            blank = [k for k in full if k not in {str(x).strip() for x in r}]
            if blank:
                raise RuntimeError(f"빠진 열이 있어 쓰지 않았습니다: {blank} / 파일의 제목: {list(head)}")
    for n, r in enumerate(rows, 1):
        for k, v in r.items():
            col = head[str(k)]
            cell = ws.cell(last + n, col, v)
            if sample and len(filled) > 1 and ws.cell(sample, col).has_style:
                cell.number_format = ws.cell(sample, col).number_format
    wb.save(path)
    print(f"{len(rows)}줄 추가: {path}")


_OHDO_FIELD_JS = r"""
var want = arguments[0].replace(/\s+/g, ''), FIELD = 'input:not([type=hidden]):not([type=submit]):not([type=button]),textarea,select';
function norm(s) { return (s || '').replace(/[\s:：*]+/g, ''); }
function ok(e) { return e && e.getClientRects().length && !e.disabled; }
var fields = [].slice.call(document.querySelectorAll(FIELD)).filter(ok), i, e;
// 1) 라벨 태그가 가리키는 칸  2) 칸 자체의 이름
var labels = [].slice.call(document.querySelectorAll('label'));
for (i = 0; i < labels.length; i++)
  if (norm(labels[i].innerText) === want && ok(labels[i].control)) return labels[i].control;
for (i = 0; i < fields.length; i++) {
  e = fields[i];
  if ([e.getAttribute('aria-label'), e.placeholder, e.name, e.id, e.title].some(function (v) { return norm(v) === want; })) return e;
}
// 'Zip/Postal Code'·'이메일(필수)' 처럼 나눠 적힌 이름의 한쪽과 같고, 그런 칸이 하나뿐일 때
var part = fields.filter(function (f) {
  var names = [f.getAttribute('aria-label'), f.placeholder, f.title].concat([].map.call(f.labels || [], function (l) { return l.innerText; }));
  return names.some(function (v) { return (v || '').split(/[\/(),·|]/).some(function (x) { return norm(x) === want; }); });
});
if (part.length === 1) return part[0];
// 3) 같은 글자를 직접 가진 요소에서 가장 가까운 상자의, 글자 뒤 첫 칸
var all = document.body.querySelectorAll('*');
for (i = 0; i < all.length; i++) {
  var own = [].filter.call(all[i].childNodes, function (n) { return n.nodeType === 3; }).map(function (n) { return n.nodeValue; }).join('');
  if (norm(own) !== want || !all[i].getClientRects().length) continue;
  for (var box = all[i]; box && box !== document.body; box = box.parentElement) {
    var inside = fields.filter(function (f) { return box.contains(f); });
    if (!inside.length) continue;
    var after = inside.filter(function (f) { return all[i].compareDocumentPosition(f) & 4; });
    if (after.length) return after[0];
    if (inside.length === 1) return inside[0];
    break;
  }
}
return null;
"""


def fill_form(driver, values, timeout=10):
    """웹 폼의 칸을 이름(라벨)으로 찾아 values({칸 이름: 값})를 모두 넣고, 들어간 값을 다시 읽어 확인한다.

    제출은 하지 않는다 (이어서 find_and_click). 칸 위치·id 가 매번 바뀌어도 된다. 선택 상자와 체크박스도 처리한다.
    실측(2026-12-17): 바깥 상자를 라벨로 착각해 모든 값을 첫 칸에 덮어쓰고 '완료' 로 끝났다.
    """
    import time as _t

    from selenium.webdriver.support.ui import Select

    values = {str(k): _ohdo_cell_text(v) for k, v in dict(values).items()}
    deadline = _t.time() + timeout
    while True:
        found = {k: driver.execute_script(_OHDO_FIELD_JS, k) for k in values}
        lost = [k for k, el in found.items() if el is None]
        if not lost or _t.time() >= deadline:
            break
        _t.sleep(0.4)
    if lost:
        names = driver.execute_script(
            "return [...new Set([...document.querySelectorAll('label')].map(e => e.innerText.trim()).concat("
            "[...document.querySelectorAll('input:not([type=hidden]),textarea,select')].map("
            "e => (e.placeholder || e.getAttribute('aria-label') || '').trim())))].filter(Boolean)"
        )
        raise RuntimeError(f"입력칸을 찾지 못했습니다: {lost} / 화면의 칸 이름: {names}")
    radios = [k for k, el in found.items() if (el.get_attribute("type") or "") == "radio"]
    same = [k for k in found if k not in radios]
    if len({found[k].id for k in same}) != len(same):
        raise RuntimeError(f"서로 다른 이름이 같은 입력칸을 가리킵니다: {same}")

    def checked(value):
        return value.strip().lower() not in ("", "0", "false", "no", "n", "x", "아니오", "아니요")

    for key, value in values.items():
        el = found[key]
        kind = (el.get_attribute("type") or "").lower()
        if el.tag_name == "select":
            Select(el).select_by_visible_text(value)
        elif kind in ("checkbox", "radio"):
            if el.is_selected() != checked(value):
                driver.execute_script("arguments[0].click()", el)
        elif kind in ("date", "time", "month", "datetime-local"):
            driver.execute_script(
                "arguments[0].value = arguments[1];"
                "['input','change'].forEach(n => arguments[0].dispatchEvent(new Event(n, {bubbles: true})))",
                el, value,
            )
        else:
            el.clear()
            el.send_keys(value)
    wrong = []
    for key, value in values.items():
        el = found[key]
        kind = (el.get_attribute("type") or "").lower()
        if el.tag_name == "select":
            got = Select(el).first_selected_option.text.strip()
        elif kind in ("checkbox", "radio"):
            got = value if el.is_selected() == checked(value) else "선택 상태 다름"
        else:
            got = el.get_attribute("value") or ""
        if got.strip().replace("\r\n", "\n") != value.strip().replace("\r\n", "\n"):
            wrong.append(key)
    if wrong:  # 오류 문구는 재생성 때 AI 로 간다 — 값은 넣지 않는다
        raise RuntimeError(f"입력한 값이 화면에 그대로 들어가지 않은 칸: {wrong}")
    print(f"입력 확인: {list(values)}")


# 마지막으로 누른 것 {exe, before(그때 있던 창들)} — 눌러서 새로 뜬 창과 원래 있던 창을 구별한다.
_ohdo_last_click = globals().get("_ohdo_last_click") or {}


def _ohdo_dpi_aware():
    import ctypes as c

    try:
        c.windll.user32.SetProcessDpiAwarenessContext(c.c_void_p(-4))
    except Exception:
        pass


def _ohdo_root_at(x, y):
    """화면 좌표에 실제로 보이는 최상위 창 hwnd (0 이면 없음)."""
    import ctypes as c
    from ctypes import wintypes as w

    u = c.WinDLL("user32")
    u.WindowFromPoint.argtypes = [w.POINT]
    u.WindowFromPoint.restype = w.HWND
    hwnd = u.WindowFromPoint(w.POINT(int(x), int(y)))
    return int(_ohdo_u32().GetAncestor(hwnd, 2) or hwnd) if hwnd else 0


def _ohdo_pick_roots(exe, window_class, window_title):
    """고른 요소가 있을 수 있는 창들 — 같은 프로그램의 보이는 창(펼친 메뉴의 임시 창 포함)."""
    import ctypes as c

    shown = _ohdo_windows()
    if window_class:  # 작업 표시줄은 EnumWindows 목록에 나오지 않는 PC 가 있다(실측 Windows 11)
        u = c.WinDLL("user32")
        u.FindWindowExW.restype = c.c_void_p
        u.FindWindowExW.argtypes = [c.c_void_p, c.c_void_p, c.c_wchar_p, c.c_wchar_p]
        h = u.FindWindowExW(None, None, window_class, None)
        while h:
            if int(h) not in shown and _ohdo_u32().IsWindowVisible(int(h)):
                shown.append(int(h))
            h = u.FindWindowExW(None, h, window_class, None)
    same = [h for h in shown if _ohdo_exe_name(_ohdo_pid(h)) == exe.lower()]
    app = window_title.split(" - ")[-1].strip()

    def rank(h):
        return (_ohdo_class(h) != window_class, not _ohdo_title(h).endswith(app))

    return sorted(same, key=rank)  # 같은 순위는 앞에 있는 창부터 (EnumWindows 순서 유지)


def _ohdo_pick_match(infos, name, control_type, auto_id, class_name, stable_id):
    """요소 목록에서 고른 요소를 찾는다 → (순위, 요소) 또는 None. 작을수록 정확하다."""

    def val(i, attr):
        try:
            return str(getattr(i, attr) or "")
        except Exception:
            return ""

    same_type = [i for i in infos if val(i, "control_type") == control_type]
    if name and auto_id:
        hit = [i for i in same_type if val(i, "name") == name and val(i, "automation_id") == auto_id]
        if hit:
            return 0, hit[0]
    if name:
        hit = [i for i in same_type if val(i, "name") == name]
        if hit:
            return 1, hit[0]
    if auto_id and stable_id:
        hit = [i for i in same_type if val(i, "automation_id") == auto_id]
        if len(hit) == 1:
            return 2, hit[0]
    if class_name:  # 글자가 바뀌는 요소(문서 영역 등) — 하나뿐일 때만 같은 것으로 본다
        hit = [i for i in same_type if val(i, "class_name") == class_name]
        if len(hit) == 1:
            return 3, hit[0]
    return None


def find_picked(
    exe, window_class="", window_title="", name="", control_type="", auto_id="", class_name="",
    timeout=15,
):
    """사용자가 화면에서 고른 요소를 다시 찾는다 → (win, element).

    못 찾으면 **비슷한 다른 요소를 대신 고르지 않고** 예외 — 엉뚱한 곳을 누르고 성공으로
    표시되는 것을 막는다(실측 2026-12-16: 저장 버튼 대신 다른 버튼을 누르고 완료 표시).
    """
    import time as _t

    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_element_info import UIAElementInfo

    _ohdo_dpi_aware()
    # 숫자 ID 는 보통 매번 바뀌지만 표준 다이얼로그(#32770)의 컨트롤 ID 는 고정이다.
    stable_id = not auto_id.isdigit() or window_class == "#32770"
    prev, before = _ohdo_last_click.get("exe"), _ohdo_last_click.get("before") or set()
    launched = prev in ("startmenuexperiencehost.exe", "searchhost.exe") and prev != exe.lower()
    if launched:
        timeout = max(timeout, 30)  # 스토어 앱 첫 실행은 10초 넘게 걸릴 수 있다
    deadline = _t.time() + timeout
    seen = []
    while True:
        best = None
        for root in _ohdo_pick_roots(exe, window_class, window_title):
            if launched and root in before and _ohdo_fg() != root:
                continue  # 방금 실행한 앱의 새 창을 기다린다 — 원래 열려 있던 창은 쓰지 않는다
            try:
                infos = UIAElementInfo(root).descendants()
            except Exception:
                continue
            shown = []
            for i in infos:
                try:
                    r = i.rectangle
                    if r.width() > 0 and r.height() > 0 and i.visible:
                        shown.append(i)
                except Exception:
                    continue
            if _ohdo_class(root) == window_class:
                # 오류 내용은 재생성 때 AI 로 간다 — 고른 요소와 같은 창·같은 종류의 이름만 남긴다
                # (같은 프로그램의 다른 창에는 바탕 화면 파일 이름 같은 개인 정보가 있다).
                names = [i.name[:40] for i in shown if i.name and i.control_type == control_type]
                seen = names[:15] or seen
            m = _ohdo_pick_match(shown, name, control_type, auto_id, class_name, stable_id)
            if m and (best is None or m[0] < best[0]):
                best = (m[0], root, m[1])
                if m[0] == 0:
                    break
        if best:
            return _ohdo_attach(best[1], "uia")[1], UIAWrapper(best[2])
        if _t.time() >= deadline:
            break
        _t.sleep(0.3)
    if _ohdo_screen_locked():
        raise RuntimeError(_OHDO_LOCKED_MSG)
    raise RuntimeError(
        f"고른 요소를 화면에서 찾지 못했습니다: [{control_type}] '{name or auto_id or class_name}' "
        f"({exe}). 앞 단계에서 그 화면이나 메뉴가 열렸는지 확인하세요. 그 창에 보이는 {control_type}: {seen}"
    )


def click_picked(win, element, button="left", double=False):
    """고른 요소의 가운데를 실제 마우스로 누른다. 다른 프로그램의 창에 가려져 있으면 예외."""
    import time as _t

    import pyautogui as _p

    root = _ohdo_hwnd(win)
    pid = _ohdo_pid(root)
    # 메뉴·창이 열리는 애니메이션 중에 누르면 빗나간다(실측: 시작 메뉴의 앱이 안 열림) —
    # 위치가 0.3초 동안 그대로일 때까지(최대 3초) 기다린다.
    still, last, deadline = 0, None, _t.time() + 3
    while still < 2 and _t.time() < deadline:
        r = element.rectangle()
        now = (r.left, r.top, r.right, r.bottom)
        still, last = (still + 1 if now == last else 0), now
        _t.sleep(0.15)
    for attempt in range(3):
        r = element.rectangle()
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        top = _ohdo_root_at(x, y)
        # 이미 보이면 창을 활성화하지 않는다 — 활성화하면 펼쳐 둔 메뉴가 닫힐 수 있다.
        if top and _ohdo_pid(top) == pid:
            break
        if _ohdo_screen_locked():
            raise RuntimeError(_OHDO_LOCKED_MSG)
        _ohdo_activate(root)
        _t.sleep(0.4)
    else:
        raise RuntimeError(
            f"누를 위치 ({x}, {y}) 가 다른 창 '{_ohdo_title(top)}' 에 가려져 있어 누르지 않았습니다."
        )
    _ohdo_last_click.update(exe=_ohdo_exe_name(pid), before=set(_ohdo_windows()))
    _p.FAILSAFE = False
    _p.moveTo(x, y, duration=0.15)
    _p.click(x, y, clicks=2 if double else 1, interval=0.1, button=button)
    _t.sleep(0.4)
    return x, y


def type_picked(win, element, text):
    """고른 입력칸/문서를 눌러 text 를 넣고 확인한다. 한 줄 입력칸은 기존 내용을 바꾼다."""
    text = str(text)
    click_picked(win, element)
    kind = element.element_info.control_type
    if kind in ("Edit", "ComboBox"):
        send_keys_to(win, "ctrl", "a")
    input_text(win, text)
    if kind == "Edit" and not element.element_info.element.CurrentIsPassword:
        try:
            got = element.iface_value.CurrentValue
        except Exception:
            return  # 값을 읽을 수 없는 입력칸 — input_text 의 확인까지만
        if (got or "").strip() != text.strip():
            raise RuntimeError(f"입력칸의 값이 다릅니다. 넣으려던 값='{text}', 실제='{got}'")


def drag_picked(win, element, to_win=None, to_element=None, to_point=None):
    """고른 요소를 끌어 다른 요소(to_win, to_element) 또는 화면 좌표(to_point=(x, y))에 놓는다.

    누르기 전에 대상 창이 실제로 앞에 보이는지 확인한다(다른 창을 끄는 것 방지). 도중에 오류가
    나도 마우스 버튼은 반드시 뗀다.
    """
    import time as _t

    import pyautogui as _p

    def center(w, el):
        pid, r = _ohdo_pid(_ohdo_hwnd(w)), el.rectangle()
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        top = _ohdo_root_at(x, y)
        if not top or _ohdo_pid(top) != pid:
            raise RuntimeError(f"드래그할 위치 ({x}, {y}) 가 다른 창에 가려져 있습니다.")
        return x, y

    if _ohdo_screen_locked():
        raise RuntimeError(_OHDO_LOCKED_MSG)
    if to_point is None and to_element is None:
        raise ValueError("놓을 곳이 없습니다 — to_win/to_element 또는 to_point=(x, y) 를 주세요.")
    if to_point is not None or _ohdo_pid(_ohdo_hwnd(win)) == _ohdo_pid(_ohdo_hwnd(to_win)):
        ensure_foreground(win)
        _t.sleep(0.2)
    x1, y1 = center(win, element)
    x2, y2 = to_point if to_point is not None else center(to_win, to_element)
    _p.FAILSAFE = False
    _p.moveTo(x1, y1, duration=0.2)
    _p.mouseDown()
    try:
        _t.sleep(0.2)
        _p.moveTo(x1 + (12 if x2 >= x1 else -12), y1, duration=0.1)  # 드래그 시작으로 인식시킨다
        _p.moveTo(x2, y2, duration=0.8)
        _t.sleep(0.2)
    finally:
        _p.mouseUp()
    _t.sleep(0.4)


def picked_value(element):
    """고른 요소의 **현재 값** — 슬라이더는 숫자, 체크박스는 True/False, 입력칸은 내용, 그 밖은 글자.

    ``window_text()`` 는 슬라이더·입력칸에서 값이 아니라 이름('음량')을 돌려준다.
    """
    for attr, read in (
        ("iface_range_value", lambda p: p.CurrentValue),
        ("iface_toggle", lambda p: p.CurrentToggleState == 1),
        ("iface_value", lambda p: p.CurrentValue),
    ):
        try:
            return read(getattr(element, attr))
        except Exception:
            continue
    return element.window_text()


def _ohdo_image_file(image):
    """캡처 그림의 실제 파일 — 이름만 주면 세션의 captures 폴더(내보낸 프로그램은 main.py 옆 captures)."""
    import os as _os

    if _os.path.isabs(str(image)) and _os.path.isfile(image):
        return str(image)
    here = globals().get("__file__")
    folders = [globals().get("_ohdo_captures_dir"), _os.environ.get("OHDO_CAPTURES_DIR")]
    folders += [_os.path.join(_os.path.dirname(_os.path.abspath(here)), "captures")] if here else []
    folders += [_os.path.join(_os.getcwd(), "captures")]
    for folder in folders:
        path = _os.path.join(folder, _os.path.basename(str(image))) if folder else ""
        if path and _os.path.isfile(path):
            return path
    raise RuntimeError(f"캡처 그림 파일이 없습니다: {_os.path.basename(str(image))} (찾은 폴더: {[f for f in folders if f]})")


def _ohdo_read_image(path):
    import cv2
    import numpy as np

    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)  # 한글 경로도 읽는다
    if img is None:
        raise RuntimeError(f"그림 파일을 읽을 수 없습니다: {path}")
    return img


def _ohdo_match_image(screen, want, confidence):
    """화면에서 그림이 있는 곳들 → [(점수, x, y, w, h)] (점수순, 겹치는 것은 하나로).

    원래 크기로 먼저 찾고, 없으면 화면 배율이 달라졌을 때를 위해 크기를 바꿔 본다.
    """
    import cv2
    import numpy as np

    if float(want.std(axis=(0, 1)).max()) < 3:  # 색마다 따로 — 옅은 색 배경도 한 가지 색이다
        raise RuntimeError("캡처한 그림이 한 가지 색뿐이라 화면에서 구별할 수 없습니다. 글자나 무늬가 보이게 다시 캡처하세요.")
    for scale in (1.0, 1.25, 0.8, 1.5, 0.67, 1.1, 0.9, 1.75, 0.57, 2.0, 0.5):
        pic = want if scale == 1.0 else cv2.resize(
            want, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        )
        h, w = pic.shape[:2]
        if h < 6 or w < 6 or h > screen.shape[0] or w > screen.shape[1]:
            continue
        score = np.nan_to_num(cv2.matchTemplate(screen, pic, cv2.TM_CCOEFF_NORMED), posinf=0, neginf=0)
        hits, look = [], pic.astype(np.float32)
        for _ in range(200):
            _, top, _, (x, y) = cv2.minMaxLoc(score)
            if top < confidence or len(hits) >= 20:
                break
            # 단색에 가까운 자리는 점수가 엉터리로 높게 나온다 — 무늬와 색을 직접 비교해 거른다
            # (실측 2026-12-17: 아직 나타나지 않은 버튼을 빈 배경 7곳에서 찾았다고 함)
            there = screen[y : y + h, x : x + w].astype(np.float32)
            if there.std(axis=(0, 1)).max() > look.std(axis=(0, 1)).max() * 0.5 and np.abs(there - look).mean() < 30:
                hits.append((float(top), x, y, w, h))
            score[max(0, y - h // 2) : y + h // 2 + 1, max(0, x - w // 2) : x + w // 2 + 1] = 0
        if hits:
            return hits
    return []


def _ohdo_grab_screen():
    """모든 모니터를 합친 화면 → (그림, 왼쪽, 위)."""
    import mss
    import numpy as np

    with getattr(mss, "MSS", mss.mss)() as sct:
        area = sct.monitors[0]
        return np.array(sct.grab(area))[:, :, :3].copy(), area["left"], area["top"]


def _ohdo_is_own_window(hwnd):
    return _ohdo_title(hwnd) == "ohdo" and _ohdo_exe_name(_ohdo_pid(hwnd)) in ("ohdo.exe", "electron.exe")


def find_image(image, confidence=None, timeout=10):
    """캡처해 둔 그림을 화면에서 찾아 (x, y, 너비, 높이) 를 돌려준다. x, y 는 그림의 가운데.

    timeout 초까지 나타나기를 기다린다. 없거나, 똑같은 그림이 여러 곳에 있으면 예외 (짐작하지 않는다).
    ohdo 창에 보이는 캡처 미리보기는 제외한다.
    """
    import time as _t

    _ohdo_dpi_aware()
    want = _ohdo_read_image(_ohdo_image_file(image))
    confidence = float(confidence or globals().get("_ohdo_image_confidence") or 0.9)
    deadline, moved = _t.time() + timeout, False
    while True:
        screen, left, top = _ohdo_grab_screen()
        hits = []
        for score, x, y, w, h in _ohdo_match_image(screen, want, confidence):
            cx, cy = left + x + w // 2, top + y + h // 2
            root = _ohdo_root_at(cx, cy)
            if not (root and _ohdo_is_own_window(root)):
                hits.append((score, cx, cy, w, h))
        if hits:
            near = [m for m in hits if m[0] >= hits[0][0] - 0.02]
            if len(near) > 1:
                raise RuntimeError(
                    f"똑같은 그림이 화면 {len(near)}곳에 있어 어느 것인지 알 수 없습니다. 옆의 글자까지 넓게 다시 캡처하세요."
                )
            return hits[0][1:]
        if not moved:  # ohdo 창이 대상을 가리고 있을 수 있다 — 한 번 내려놓고 다시 찾는다
            moved = True
            own = [h for h in _ohdo_windows() if _ohdo_is_own_window(h)]
            for h in own:
                _ohdo_u32().ShowWindow(h, 7)  # SW_SHOWMINNOACTIVE
            if own:
                _t.sleep(0.6)
                continue
        if _t.time() >= deadline:
            if _ohdo_screen_locked():
                raise RuntimeError(_OHDO_LOCKED_MSG)
            raise RuntimeError(
                "캡처한 그림을 화면에서 찾지 못했습니다. 대상이 화면에 보이는지, 모양이나 색이 바뀌지 않았는지 확인하세요."
            )
        _t.sleep(0.4)


def wait_image(image, timeout=30, confidence=None):
    """캡처해 둔 그림이 화면에 나타날 때까지 기다린다. timeout 초 안에 안 나타나면 예외."""
    x, y, _, _ = find_image(image, confidence=confidence, timeout=timeout)
    print(f"그림이 나타났습니다: ({x}, {y})")
    return x, y


def click_image(image, button="left", double=False, confidence=None, timeout=10):
    """캡처해 둔 그림을 화면에서 찾아 가운데를 실제 마우스로 누른다."""
    import time as _t

    import pyautogui as _p

    last = None
    for _ in range(6):  # 움직이는 중이면 빗나간다 — 같은 자리에서 두 번 보일 때까지
        x, y, _, _ = find_image(image, confidence=confidence, timeout=timeout)
        if last and abs(last[0] - x) < 3 and abs(last[1] - y) < 3:
            break
        last = (x, y)
        _t.sleep(0.15)
    _p.click(x, y, button=button, clicks=2 if double else 1, interval=0.1)
    print(f"그림을 찾아 눌렀습니다: ({x}, {y})")
    return x, y


def type_at_image(image, text, confidence=None, timeout=10):
    """캡처해 둔 그림의 자리를 눌러 커서를 놓고 text 를 입력한다."""
    import time as _t

    click_image(image, confidence=confidence, timeout=timeout)
    _t.sleep(0.4)
    input_text(None, text)


if "get_secret" not in globals():  # 앱 안에서는 실행기가 넣어 준다. 내보낸 프로그램은 여기서 읽는다

    def get_secret(label):
        """비밀값 — 환경 변수 OHDO_SECRET_<이름>, 없으면 실행할 때 물어본다 (파일에 저장하지 않는다)."""
        import getpass as _g
        import os as _os

        key = f"OHDO_SECRET_{label}"
        if not _os.environ.get(key):
            _os.environ[key] = _g.getpass(f"'{label}' 값을 입력하세요 (화면에 보이지 않습니다): ")
        return _os.environ[key]


def _ohdo_guard_excel():
    """웹에서 읽은 값이 통째로 빈 글자인 열이 있으면 저장하지 않는다.

    실측(2026-12-17, 실제 서점): 화면 구조를 짐작한 코드가 책 제목을 모두 빈 글자로 저장하고 '완료' 로 끝났다.
    """
    try:
        from openpyxl import Workbook
    except Exception:
        return
    original = getattr(Workbook.save, "_ohdo_original", Workbook.save)  # 다시 불러와도 한 겹만
    names = globals()

    def save(self, filename):
        if "driver" in names:
            for ws in self.worksheets:
                if getattr(ws, "max_row", None) is None or ws.max_row < 3 or not hasattr(ws, "iter_cols"):
                    continue
                for col in ws.iter_cols(values_only=True):
                    if col[0] and all(v == "" for v in col[1:]):
                        raise RuntimeError(
                            f"'{col[0]}' 열의 값이 모두 비어 있어 저장하지 않았습니다. 화면에서 읽는 방법을 바꾸세요 "
                            "(일부러 비운 열이면 값으로 None 을 넣으세요)"
                        )
        return original(self, filename)

    save._ohdo_original = original
    Workbook.save = save


_ohdo_guard_excel()
'''
