"""그림으로 잡기 실측 — 실제 화면·실제 마우스로 캡처 → 클릭·입력·기다리기, 그리고 내보낸 프로그램까지.

    python devloop/scenarios/ux/image_check.py [--export 폴더]

UIA 로는 버튼을 구별할 수 없는 창(한 장의 캔버스에 직접 그린 화면)을 띄우고, 좌표를 쓰지 않고 그림만으로
조작한다. 시험 창과 이 스크립트가 띄운 프로세스만 정리한다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

APP = r'''
import ctypes, json, sys, tkinter as tk
ctypes.windll.shcore.SetProcessDpiAwareness(2)
out, x0 = sys.argv[1], int(sys.argv[2])
log, root = [], tk.Tk()
root.title("그림 시험 창"); root.geometry(f"520x360+{x0}+120"); root.attributes("-topmost", True)
c = tk.Canvas(root, width=520, height=360, bg="#f3efe4", highlightthickness=0); c.pack()
typed = ""
def save(): open(out, "w", encoding="utf-8").write(json.dumps(log, ensure_ascii=False))
def button(x, y, text, color, name):
    c.create_rectangle(x, y, x + 110, y + 40, fill=color, outline="#333", tags=name)
    c.create_text(x + 55, y + 20, text=text, font=("Malgun Gothic", 12, "bold"), fill="white", tags=name)
    for ev, kind in (("<Button-1>", "click"), ("<Double-Button-1>", "double"), ("<Button-3>", "right")):
        c.tag_bind(name, ev, lambda e, k=kind: (log.append([name, k]), save()))
button(30, 40, "저장하기", "#2e7d32", "save"); button(200, 40, "삭제하기", "#c62828", "delete")
button(30, 250, "같은버튼", "#455a64", "same1"); button(200, 250, "같은버튼", "#455a64", "same2")
c.create_rectangle(30, 130, 330, 170, fill="white", outline="#999", tags="field")
c.create_text(350, 150, text="이름 칸", font=("Malgun Gothic", 12), anchor="w")
label = c.create_text(40, 150, text="", anchor="w", font=("Malgun Gothic", 12))
def key(e):
    global typed
    if e.char and e.char.isprintable():
        typed += e.char; c.itemconfig(label, text=typed); log.append(["typed", typed]); save()
c.tag_bind("field", "<Button-1>", lambda e: root.focus_force()); root.bind("<Key>", key)
made = []
def later(e):
    if not made: made.append(1); root.after(2500, lambda: button(350, 40, "완료했음", "#1565c0", "done"))
c.tag_bind("save", "<ButtonRelease-1>", later)
save(); root.mainloop()
'''
results: list[str] = []


def check(ok, what: str, detail="") -> None:
    results.append(f"{'PASS' if ok else 'FAIL'} {what}" + ("" if ok else f" — {detail}"))
    print(results[-1], flush=True)


def main() -> int:
    from core.session_manager import SessionManager, Step

    tmp = Path(tempfile.mkdtemp(prefix="ohdo_image_"))
    log = tmp / "log.json"
    (tmp / "app.py").write_text(APP, encoding="utf-8")
    apps: list = []

    def launch(x: int) -> None:
        for a in apps:
            a.kill()
        log.unlink(missing_ok=True)
        apps.append(subprocess.Popen([sys.executable, str(tmp / "app.py"), str(log), str(x)]))
        time.sleep(2.5)

    def events() -> list:
        return json.loads(log.read_text(encoding="utf-8")) if log.exists() else []

    try:
        from api_server.capture_pump import capture_region, check_capture
        from core.execution_kernel import ExecutionKernel
        from core.workflow_engine import _IME_COMPAT_SHIM as AUTOMATION_HELPERS_SRC

        ns: dict = {}
        exec(AUTOMATION_HELPERS_SRC, ns)  # noqa: S102
        ns["_ohdo_dpi_aware"]()
        launch(80)
        hwnd = next(h for h in ns["_ohdo_windows"]() if ns["_ohdo_title"](h) == "그림 시험 창")
        import ctypes

        origin = ctypes.wintypes.POINT(0, 0)
        ctypes.windll.user32.ClientToScreen(ctypes.c_void_p(hwnd), ctypes.byref(origin))

        m = SessionManager(tmp / "data")
        s = m.create_session("그림 자동화")
        caps = m.get_captures_dir(s.session_id)

        def grab(x, y, w, h) -> str:  # 사용자가 드래그로 캡처하는 것과 같은 함수
            r = capture_region(caps, origin.x + x, origin.y + y, w, h)
            assert r["success"], r
            return r["path"]

        save, field, same = grab(25, 35, 120, 50), grab(335, 132, 110, 36), grab(25, 245, 120, 50)
        blank = grab(400, 300, 40, 30)
        check(check_capture(save) is None, "구별되는 그림은 경고 없음", check_capture(save))
        check("2곳" in (check_capture(same) or ""), "똑같은 버튼이 둘이면 캡처할 때 알림", check_capture(same))
        check("한 가지 색" in (check_capture(blank) or ""), "빈 곳을 캡처하면 알림", check_capture(blank))

        # 창을 다른 자리로 옮겨서 — 좌표가 아니라 그림으로 찾는지 본다
        launch(420)
        kernel = ExecutionKernel()
        kernel.start()
        kernel.execute_block(AUTOMATION_HELPERS_SRC, timeout=30)
        kernel.execute_block(f"_ohdo_captures_dir = {str(caps)!r}")

        def run(code: str, timeout: int = 60):
            return kernel.execute_block(code, step_id=9, timeout=timeout)

        name = {k: Path(v).name for k, v in {"save": save, "field": field, "same": same}.items()}
        r = run(f"click_image({name['save']!r})")
        check(r.success and ["save", "click"] in events(), "옮겨진 창에서 그림을 찾아 클릭", r.error or events())
        r = run(f"click_image({name['save']!r}, button='right')")
        check(r.success and ["save", "right"] in events(), "오른쪽 클릭", r.error or events())
        r = run(f"click_image({name['save']!r}, double=True)")
        check(r.success and ["save", "double"] in events(), "더블클릭", r.error or events())
        r = run(f"click_image({name['same']!r})")
        check(not r.success and "2곳" in r.error and not any(e[0].startswith("same") for e in events()), "똑같은 그림이 둘이면 누르지 않음", r.error)
        r = run(f"x, y, w, h = find_image({name['field']!r})\nimport pyautogui\npyautogui.click(x - 150, y)\nimport time; time.sleep(.3)\ninput_text(None, '홍길동 a1')", 60)
        check(r.success and events()[-1] == ["typed", "홍길동 a1"], "그림 옆 칸에 한글 입력", r.error or events()[-2:])
        hidden = run("find_image('없는그림.png')")
        check(not hidden.success and "파일이 없습니다" in hidden.error, "그림 파일이 없으면 알림", hidden.error)

        # 나타날 때까지 기다리기: '저장하기' 를 누르면 2.5초 뒤 '완료했음' 이 나온다
        origin.x = origin.y = 0
        ctypes.windll.user32.ClientToScreen(ctypes.c_void_p(next(h for h in ns["_ohdo_windows"]() if ns["_ohdo_title"](h) == "그림 시험 창")), ctypes.byref(origin))
        time.sleep(1.5)
        done = Path(grab(345, 35, 120, 50)).name
        check(check_capture(str(caps / done)) is None, "새로 나타난 버튼을 캡처", check_capture(str(caps / done)))
        launch(250)
        run(f"click_image({name['save']!r})")
        began = time.time()
        r = run(f"wait_image({done!r}, timeout=15)")
        check(r.success and 0.8 < time.time() - began < 12, "나타날 때까지 기다리기", f"{r.error} {time.time() - began:.1f}초")
        r = run("find_image('%s', timeout=1)" % name["save"])
        kernel.stop()

        # 내보낸 프로그램 — 앱 없이, 다른 폴더·다른 창 위치에서
        for code, cap in ((f"click_image({name['save']!r})", save), (f"wait_image({done!r}, timeout=15)", str(caps / done)),
                          (f"click_image({done!r})", str(caps / done))):
            m.add_step(s, Step(user_request="그림 단계", step_code=code, generated_code=code, captures=[cap]))
        out = m.export_as_project(s, tmp / "다른 곳" / "그림 자동화")
        shutil.rmtree(tmp / "data")  # 원본이 없어도 돌아가야 한다
        check(len(list((out / "captures").iterdir())) == 2, "쓴 그림만 내보냄", list((out / "captures").iterdir()))
        launch(600)
        if "--bat" in sys.argv:  # 새 파이썬 환경을 만들고 패키지를 설치하는 것까지 (몇 분)
            p = subprocess.run(["cmd", "/c", str(out / "run.bat")], input="\n", capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500, cwd=tmp)
        else:
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            p = subprocess.run([sys.executable, str(out / "main.py")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=tmp, env={**env, "PYTHONUTF8": "1"})
        check(p.returncode == 0 and [["save", "click"], ["done", "click"]] == [e for e in events() if e[0] in ("save", "done")],
              "내보낸 프로그램이 앱 없이 실행됨" + (" (run.bat, 새 환경)" if "--bat" in sys.argv else ""), (p.stdout + p.stderr)[-900:] + str(events()))
        if "--bat" in sys.argv:
            check("[완료] 자동화가 끝났습니다" in p.stdout, "run.bat 의 한글이 깨지지 않음", p.stdout[-400:])
    finally:
        if any(r.startswith("FAIL") for r in results):
            import mss
            import mss.tools

            with mss.mss() as sct:
                shot = sct.grab(sct.monitors[0])
                mss.tools.to_png(shot.rgb, shot.size, output=str(ROOT / "devloop/runs/ux/image_check_fail.png"))
            for i, p in enumerate(sorted((tmp).rglob("region_*.png"))[:5]):
                shutil.copy2(p, ROOT / f"devloop/runs/ux/image_check_{i}.png")
        for a in apps:
            a.kill()
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)
    bad = sum(r.startswith("FAIL") for r in results)
    print(f"FAIL {bad}건" if bad else "모두 통과")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
