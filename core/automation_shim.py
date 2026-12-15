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
    "find_and_click",
    "open_app_window",
    "page_changes",
    "labeled_value",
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


def find_and_click(driver, locators, timeout=10, visible_only=False):
    """범용 웹 요소 클릭 함수.
    새 탭/창·iframe 자동 탐색, PUA 아이콘 문자 자동 처리, off-canvas JS click 지원."""
    import time as _t, re as _re
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.action_chains import ActionChains
    def _bv(strat, val):
        bm = {'id': By.ID, 'css': By.CSS_SELECTOR, 'xpath': By.XPATH}
        if strat == 'title':
            v = _re.sub(r'[\\uE000-\\uF8FF]', '', val).strip()
            return By.XPATH, f'//*[contains(normalize-space(@title),"{v}")]'
        if strat == 'text':
            v = _re.sub(r'[\\uE000-\\uF8FF]', '', val).strip()
            return By.XPATH, f'//*[not(self::script)][not(self::style)][./text()[contains(normalize-space(),"{v}")]]'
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
        r = ctx.execute_script('var r=arguments[0].getBoundingClientRect();return {x:r.x,y:r.y};', el)
        if r['x']<0 or r['y']<0: ctx.execute_script('arguments[0].click()',el)
        else:
            try: ActionChains(ctx).move_to_element(el).click().perform()
            except Exception:
                try: el.click()
                except Exception: ctx.execute_script('arguments[0].click()',el)
        return el
    last_err = None
    orig = None
    try: orig = driver.current_window_handle
    except Exception: pass
    for strat, val in locators:
        by, bval = _bv(strat, val)
        try: return _click(driver, by, bval, visible_only, timeout)  # 현재 컨텍스트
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
                try:
                    driver.switch_to.frame(_f)
                    return _click(driver, by, bval, visible_only, min(timeout,4))
                except Exception: driver.switch_to.default_content()
        except Exception as e:
            last_err = e
            try: driver.switch_to.default_content()
            except Exception: pass
    raise Exception(f'클릭 실패: {locators} / {last_err}')


def page_changes(driver, page_before, timeout=5):
    """동작(클릭·제출) 전 페이지 텍스트와 비교해 **새로 나타나거나 바뀐 줄** 목록을 돌려준다.

    동작 결과 메시지를 짐작으로 고르면 제목·버튼 글자를 결과로 저장하는 실패가 났다
    (실측 2026-12-16). 새 줄이 나타날 때까지 timeout 초 기다린다. 없으면 빈 목록.
    """
    import time as _t

    from selenium.webdriver.common.by import By

    def _lines(text):
        return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]

    before = _lines(page_before)
    deadline = _t.time() + timeout
    while True:
        after = _lines(driver.find_element(By.TAG_NAME, "body").text)
        new = [ln for ln in after if ln not in before]
        if new or _t.time() >= deadline:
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
  var sib = el.nextElementSibling;
  out.push([t, sib ? (sib.innerText || sib.value || '') : '']);
}
return out;
"""


def labeled_value(driver, label, number=False):
    """페이지에서 라벨 옆의 값을 읽는다 — 예: '주문 수량: 37개' → '37개' (number=True → 37).

    실측(2026-12-16): 모든 요소를 돌며 '수량' 이 든 첫 요소를 고르면 body 같은 바깥 상자가
    걸려 페이지 전체 글이 값이 되고, 숫자만 뽑자 '371250'(37 과 1,250 이 붙음)으로 계산됐다.
    라벨을 직접 품은 가장 안쪽 요소만 보고, 라벨 뒤 글자(없으면 다음 형제 요소)를 값으로 쓴다.
    못 찾으면 후보를 담아 예외.
    """
    import re as _re

    rows = driver.execute_script(_OHDO_LABELED_JS, label) or []
    seen = []
    for text, sibling in rows:
        for line in str(text).splitlines():
            if label not in line:
                continue
            rest = line.split(label, 1)[1].strip().lstrip(":：=").strip()
            if not rest:
                rest = str(sibling).strip()
            seen.append(line.strip())
            if not rest:
                continue
            if not number:
                return rest
            m = _re.search(r"-?\d[\d,]*(?:\.\d+)?", rest)
            if m:
                num = m.group().replace(",", "")
                return float(num) if "." in num else int(num)
    raise RuntimeError(f"'{label}' 값을 페이지에서 찾지 못했습니다 / 라벨이 든 줄: {seen[:10]}")


def type_into(driver, locators, text, timeout=10):
    """웹 입력칸에 text 를 넣고 **실제로 들어갔는지 확인**한다. 넣은 요소를 돌려준다.

    locators: find_and_click 과 같은 [(전략, 값), ...] — 'id' / 'css' / 'xpath' / 'name'.
    입력칸(input/textarea/편집 가능 영역)이 아닌 요소는 건너뛴다. 실측(2026-12-16): 검색창을
    id='search' 로 짐작 → 실제로는 검색 버튼이라 아무것도 입력되지 않은 채 0건이 저장됨.
    못 넣으면 페이지의 실제 입력칸 목록을 담아 예외 — 재생성 때 정확한 셀렉터를 쓸 수 있게.
    """
    import time as _t

    from selenium.webdriver.common.by import By

    by_map = {"id": By.ID, "css": By.CSS_SELECTOR, "xpath": By.XPATH, "name": By.NAME}
    text = str(text)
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
    fields = []
    for el in driver.find_elements(By.CSS_SELECTOR, "input, textarea, [contenteditable='true']"):
        try:
            fields.append(
                {k: el.get_attribute(k) for k in ("id", "name", "type", "placeholder") if el.get_attribute(k)}
            )
        except Exception:
            continue
    raise RuntimeError(f"입력칸에 '{text[:30]}' 을(를) 넣지 못했습니다 {locators}. 페이지의 입력칸: {fields}")
'''
