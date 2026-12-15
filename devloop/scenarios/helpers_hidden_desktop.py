"""자동화 헬퍼(core/automation_shim.py) 실검증 — 사용자 화면과 분리된 숨은 Win32 데스크톱에서.

실제 Windows 저장 대화상자로 창 격리(A)와 저장 검증(C)을 확인한다. 숨은 데스크톱은 입력
데스크톱이 아니라서 키 입력·포그라운드는 동작하지 않는다 → 그 두 가지(결함 B 의 헬퍼)만 대체하고
나머지는 주입 소스를 그대로 실행한다. PC 를 쓰는 중에 돌려도 화면/키보드/클립보드에 영향이 없다.

실행: python devloop/scenarios/helpers_hidden_desktop.py
"""

import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as w
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TITLE = "헬퍼테스트앱"


def app_main(trigger: str, mode: str) -> None:
    """대상 앱: trigger 파일이 생기면 저장 대화상자를 띄운다. mode=liar 면 저장하지 않는다."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.title(f"제목 없음 - {TITLE}")

    mine = f"{trigger}.{os.getpid()}"  # 앱마다 따로 — 여러 테스트 앱이 신호를 가로채지 않게

    def poll() -> None:
        if os.path.exists(mine):
            os.remove(mine)
            path = filedialog.asksaveasfilename(parent=root, initialfile="기본이름.txt")
            if path and mode != "liar":
                Path(path).write_text(f"saved {time.time_ns()}", encoding="utf-8")
        root.after(100, poll)

    poll()
    root.mainloop()


def child_main(log_path: str) -> None:
    sys.path.insert(0, str(ROOT))
    log = open(log_path, "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    from core.automation_shim import AUTOMATION_HELPERS_SRC

    ns: dict = {}
    exec(AUTOMATION_HELPERS_SRC, ns)
    ns["ensure_foreground"] = lambda win, timeout=3: ns["_ohdo_hwnd"](win)
    tmp = Path(tempfile.mkdtemp(prefix="ohdo_hidden_"))
    trigger = tmp / "trigger"
    ns["send_keys_to"] = lambda win, *keys: Path(
        f"{trigger}.{ns['_ohdo_pid'](ns['_ohdo_hwnd'](win))}"
    ).write_text("x")

    def command(mode: str) -> list:
        return [sys.executable, __file__, "--app", str(trigger), mode]

    def check(name: str, ok: bool, detail: object = "") -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    def raises(fn) -> str:
        try:
            fn()
        except RuntimeError as e:
            return str(e)
        return ""

    title_re = f".*{TITLE}"
    try:
        subprocess.Popen(command("normal"))  # "사용자가 이미 열어 둔 창"
        for _ in range(60):
            user_wins = [h for h in ns["_ohdo_windows"]() if TITLE in ns["_ohdo_title"](h)]
            if user_wins:
                break
            time.sleep(0.25)

        app, win = ns["open_app_window"](command("normal"), title_re)
        check(
            "A 새 창에 연결(사용자 창 아님)", win.handle not in user_wins, (user_wins, win.handle)
        )
        exec(AUTOMATION_HELPERS_SRC, ns)  # 라이브러리 블럭 재실행 상황
        ns["ensure_foreground"] = lambda win, timeout=3: ns["_ohdo_hwnd"](win)
        ns["send_keys_to"] = lambda win, *keys: Path(
            f"{trigger}.{ns['_ohdo_pid'](ns['_ohdo_hwnd'](win))}"
        ).write_text("x")
        _, again = ns["open_app_window"](command("normal"), title_re)
        check("A 재실행 시 같은 창 재사용", again.handle == win.handle)

        target = tmp / "한글 파일.txt"
        t0 = time.time()
        got = ns["save_as_to_path"](str(target), win)
        check("C 새 파일 저장", target.exists() and got == str(target), f"{time.time() - t0:.1f}s")
        old = target.read_text(encoding="utf-8")
        ns["save_as_to_path"](str(target), win)
        check("C 기존 파일 덮어쓰기", target.read_text(encoding="utf-8") != old)

        msg = raises(lambda: ns["save_as_to_path"](str(tmp / "a<b>.txt"), win))
        check("C 잘못된 파일명 → 예외", bool(msg), msg)
        time.sleep(0.5)
        check("C 실패 후 대화상자 정리", not ns["_ohdo_dialogs"](win.handle))
        msg = raises(lambda: ns["save_as_to_path"](str(tmp / "없는폴더" / "x.txt"), win))
        check("C 없는 폴더 → 예외", "폴더" in msg, msg)

        _, liar = ns["open_app_window"](command("liar"), title_re, reuse=False)
        msg = raises(lambda: ns["save_as_to_path"](str(tmp / "liar.txt"), liar))
        check("C 파일 미생성 → 예외(거짓 성공 차단)", "만들어지지" in msg, msg)

        ns["send_keys_to"] = lambda win, *keys: None
        msg = raises(lambda: ns["save_as_to_path"](str(tmp / "y.txt"), win))
        check("B 저장 창 안 열림 → 예외", "열리지" in msg, msg)
        print("DONE")
    except Exception:
        import traceback

        traceback.print_exc()
    finally:
        for h in ns["_ohdo_windows"]():  # 이 숨은 데스크톱의 창만 열거된다
            if TITLE in ns["_ohdo_title"](h):
                subprocess.run(
                    ["taskkill", "/PID", str(ns["_ohdo_pid"](h)), "/F"], capture_output=True
                )


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD), ("r", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        ("x", w.DWORD), ("y", w.DWORD), ("xs", w.DWORD), ("ys", w.DWORD), ("xc", w.DWORD),
        ("yc", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD), ("show", w.WORD),
        ("cb2", w.WORD), ("r2", ctypes.c_void_p), ("i", w.HANDLE), ("o", w.HANDLE), ("e", w.HANDLE),
    ]  # fmt: skip


class _ProcInfo(ctypes.Structure):
    _fields_ = [("proc", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    u.CreateDesktopW.restype = w.HANDLE
    u.CreateDesktopW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID]
    name = f"ohdo_test_{os.getpid()}"
    desktop = u.CreateDesktopW(name, None, None, 0, 0x10000000, None)  # GENERIC_ALL
    if not desktop:
        print("데스크톱 생성 실패")
        return 2
    log = Path(tempfile.gettempdir()) / f"{name}.log"
    si = _StartupInfo(desktop=name)
    si.cb = ctypes.sizeof(si)
    pi = _ProcInfo()
    cmd = subprocess.list2cmdline([sys.executable, __file__, "--child", str(log)])
    buf = ctypes.create_unicode_buffer(cmd)
    if not k.CreateProcessW(
        None, buf, None, None, False, 0x08000000, None, None, ctypes.byref(si), ctypes.byref(pi)
    ):
        print("프로세스 생성 실패")
        return 2
    k.WaitForSingleObject(w.HANDLE(pi.proc), 180_000)
    k.TerminateProcess(w.HANDLE(pi.proc), 1)
    u.CloseDesktop(w.HANDLE(desktop))
    out = log.read_text(encoding="utf-8")
    log.unlink(missing_ok=True)
    print(out)
    return 0 if "DONE" in out and "[FAIL]" not in out else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--app"]:
        app_main(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["--child"]:
        child_main(sys.argv[2])
    else:
        sys.exit(main())
