"""S1 실측 전후 상태 스냅샷 — 읽기 전용(키 입력·클릭 없음).

- 보이는 top-level 창 목록
- 지정한 사용자 메모장 창의 제목 + 본문 텍스트 (UIA 로 읽기만)
- 판정 대상 파일의 존재·수정시각·내용
- 클립보드 시퀀스 번호 (누가 클립보드에 쓰면 바뀐다 — 내용은 읽지 않음)

사용: python devloop/scenarios/s1_probe.py <출력.json> <사용자메모장 hwnd|0> <대상 파일>
"""

import ctypes
import json
import os
import sys
from ctypes import wintypes as w


def windows():
    u = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h):
            t = ctypes.create_unicode_buffer(300)
            u.GetWindowTextW(h, t, 300)
            ck = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(ck), 4)
            if t.value and not ck.value:
                out.append({"hwnd": int(h), "title": t.value})
        return True

    u.EnumWindows(cb, 0)
    return out


def notepad_state(hwnd):
    if not hwnd or not ctypes.windll.user32.IsWindow(hwnd):
        return {"exists": False}
    from pywinauto import Desktop

    win = Desktop(backend="uia").window(handle=hwnd)
    state = {"exists": True, "title": win.window_text()}
    try:
        doc = win.child_window(control_type="Document", found_index=0)
        try:
            state["text"] = doc.iface_value.CurrentValue
        except Exception:
            state["text"] = doc.window_text()
    except Exception as e:
        state["text_error"] = str(e)
    try:
        state["tabs"] = [t.window_text() for t in win.descendants(control_type="TabItem")]
    except Exception:
        pass
    return state


def file_state(path):
    if not os.path.exists(path):
        return {"exists": False}
    st = os.stat(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        return {"exists": True, "mtime_ns": st.st_mtime_ns, "size": st.st_size, "text": f.read()}


if __name__ == "__main__":
    out, hwnd, path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    data = {
        "windows": windows(),
        "user_notepad": notepad_state(hwnd),
        "file": file_state(path),
        "clipboard_seq": ctypes.windll.user32.GetClipboardSequenceNumber(),
    }
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in data.items() if k != "windows"}, ensure_ascii=False)[:600])
