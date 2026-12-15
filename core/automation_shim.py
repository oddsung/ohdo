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
    "open_app_window",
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


def _ohdo_require_fg(hwnd):
    """키 전송 직전 확인 — 다르면 보내지 않고 예외."""
    cur = _ohdo_fg()
    if cur != hwnd:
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

    events = _ohdo_unicode_events(text)
    if not events:
        return
    arr = (_Input * len(events))()
    for item, (vk, scan, flags) in zip(arr, events):
        item.type = 1  # INPUT_KEYBOARD
        item.u.ki = _Key(vk, scan, flags, 0, 0)
    user32 = c.WinDLL("user32", use_last_error=True)
    sent = user32.SendInput(len(events), arr, c.sizeof(_Input))
    if sent != len(events):
        raise RuntimeError(
            f"키 입력이 차단됐습니다 ({sent}/{len(events)}, 오류 {c.get_last_error()}) — "
            "대상 앱이 관리자 권한으로 실행 중일 수 있습니다."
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
    ascii_only = all(ord(ch) < 128 for ch in text)
    for i in range(0, len(text), 20):  # 긴 입력 도중 창이 바뀌면 거기서 멈춘다
        _ohdo_require_fg(hwnd)
        chunk = text[i : i + 20]
        if ascii_only:
            _p.write(chunk)
        else:
            _ohdo_send_unicode(chunk)
    _t.sleep(0.2)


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


def _ohdo_fresh_document(hwnd):
    """새 메모장 창이 빈 문서가 아니면(이전 세션 복원 등) 새 탭을 열고, 그래도 아니면 예외.

    메모장은 창이 하나도 없을 때 실행하면 저장 안 된 이전 문서를 복원해 띄운다(실측) —
    여기에 입력하면 사용자 문서가 훼손된다.
    """
    import time as _t

    title = _ohdo_title(hwnd)
    if title.strip() in _OHDO_LOADING_TITLES:  # _ohdo_settled 뒤에만 호출 — 방어용
        raise RuntimeError("메모장이 아직 준비되지 않았습니다.")
    if _ohdo_is_blank_document(hwnd):
        return
    send_keys_to(hwnd, "ctrl", "n")
    for _ in range(20):
        _t.sleep(0.15)
        if _ohdo_is_blank_document(hwnd):
            return
    raise RuntimeError(
        f"메모장에 빈 문서를 열지 못했습니다 (현재 문서: '{_ohdo_title(hwnd)}'). "
        "사용자 문서일 수 있어 입력하지 않았습니다."
    )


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
    hwnd = 0
    while not hwnd and _t.time() < deadline:
        _t.sleep(0.25)
        hwnd = next((h for h in _matching() if h not in before), 0)
        # 제목이 안정될 때까지 아무 입력도 보내지 않는다. 그 사이 창이 사라지면 다시 찾는다.
        if hwnd and not _ohdo_settled(hwnd, timeout=max(1, deadline - _t.time())):
            before.add(hwnd)
            hwnd = 0

    if hwnd:
        ensure_foreground(hwnd, timeout=5)
        exe = command if isinstance(command, str) else command[0]
        args = [] if isinstance(command, str) else command[1:]
        if _os.path.basename(exe).lower() in ("notepad", "notepad.exe") and not args:
            _ohdo_fresh_document(hwnd)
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
'''
