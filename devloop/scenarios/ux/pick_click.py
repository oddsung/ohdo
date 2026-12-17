"""요소 선택 테스트 보조 — UIA 로 대상을 찾아 실제 마우스로 클릭한다 (사용자의 선택 클릭 역할).

    python pick_click.py <locate|click> <창 제목 정규식> <auto_id 또는 name:이름>
    python pick_click.py seq '<[{"window","key"}, …] JSON>'

seq: 마지막 항목이 선택할 요소, 그 앞 항목들은 F3(일시정지)로 선택을 멈춘 채 실제로 눌러
메뉴·창을 펼치는 클릭이다. key 끝에 '|MenuItem' 처럼 컨트롤 종류를 붙일 수 있다.
"""

import ctypes
import json
import re
import sys
import time

ctypes.windll.shcore.SetProcessDpiAwareness(2)
sys.stdout.reconfigure(encoding="utf-8")
import uiautomation as auto  # noqa: E402

auto.SetGlobalSearchTimeout(1)


def find(title: str, key: str):
    key, _, kind = key.partition("|")
    deadline = time.time() + 20
    while time.time() < deadline:
        for w in auto.GetRootControl().GetChildren():
            if not re.search(title, w.Name or "") or "ohdo" in (w.Name or "").lower():
                continue
            for c, _ in auto.WalkControl(w, maxDepth=40):
                hit = c.Name == key[5:] if key.startswith("name:") else c.AutomationId == key
                r = c.BoundingRectangle
                hit = hit and c.ControlTypeName == f"{kind}Control" if kind else hit
                if hit and r.width() > 0 and r.height() > 0:
                    return w, c
        time.sleep(0.5)
    return None, None


def _pid_at(x: int, y: int) -> int:
    from ctypes import wintypes

    u, pid = ctypes.windll.user32, wintypes.DWORD()
    u.GetWindowThreadProcessId(
        u.GetAncestor(u.WindowFromPoint(wintypes.POINT(x, y)), 2), ctypes.byref(pid)
    )
    return pid.value


def click(ctrl) -> str:
    """대상 창이 그 자리에 실제로 보일 때만 누른다 — 사용자의 다른 창을 누르지 않는다."""
    from ctypes import wintypes

    import pyautogui

    top = ctrl.GetTopLevelControl()
    r, box = ctrl.BoundingRectangle, top.BoundingRectangle
    if not (box.top < r.top and r.bottom < box.bottom and box.left <= r.left and r.right <= box.right):
        try:  # 화면 밖이면 사용자가 스크롤해서 찾는 것을 대신한다
            ctrl.GetPattern(auto.PatternId.ScrollItemPattern).ScrollIntoView()
            time.sleep(1)
            r = ctrl.BoundingRectangle
        except Exception as e:
            print(f"스크롤 실패: {e}")
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    want = wintypes.DWORD()
    u = ctypes.windll.user32
    u.GetWindowThreadProcessId(top.NativeWindowHandle, ctypes.byref(want))
    for _ in range(4):
        if _pid_at(x, y) == want.value:
            break
        # Windows 는 마지막 입력을 만든 프로그램에만 창 전환을 허용한다 — 0px 이동으로 조건을 만든다
        u.mouse_event(0x0001, 0, 0, 0, 0)
        u.SwitchToThisWindow(top.NativeWindowHandle, True)
        time.sleep(0.7)
    else:
        over = auto.ControlFromPoint(x, y)
        cover = over.GetTopLevelControl() if over else None
        print(f"ERROR 대상 창이 가려져 있어 누르지 않음: {top.Name!r} / ({x},{y}) 위의 창: {cover and (cover.Name, cover.ClassName)}")
        sys.exit(1)
    pyautogui.moveTo(x, y, duration=0.4)
    time.sleep(0.5)
    pyautogui.click(x, y)
    return f"{ctrl.ControlTypeName} name={ctrl.Name!r} id={ctrl.AutomationId!r} at {x},{y}"


def sequence(items: list) -> int:
    import pyautogui

    if len(items) > 1:
        pyautogui.press("f3")  # 선택 일시정지 — 클릭이 앱에 그대로 전달된다
        time.sleep(0.5)
    for i, it in enumerate(items):
        last = i == len(items) - 1
        win, ctrl = find(it["window"], it["key"])
        if ctrl is None:
            from pathlib import Path

            shot = Path(__file__).parents[2] / "runs" / "ux" / f"fail_{time.strftime('%H%M%S')}.png"
            pyautogui.screenshot(str(shot))
            fg = auto.GetForegroundControl()
            print(f"ERROR 대상 없음: {it} / 앞 창={fg.Name if fg else None!r} / 화면={shot.name}")
            return 1
        if len(items) == 1 and not re.search("작업 표시줄|시작 메뉴", win.Name):
            win.SetActive()
            time.sleep(0.4)
        if last and len(items) > 1:
            pyautogui.press("f3")  # 재개 — 다음 클릭이 선택
            time.sleep(0.5)
        print(("CLICK " if last else "VIA ") + click(ctrl))
        time.sleep(1.5)
    return 0


def focus(x: int, y: int) -> int:
    """ohdo 창을 사용자처럼 클릭한다 — 그 자리에 ohdo 가 아닌 창이 있으면 누르지 않는다."""
    from ctypes import wintypes

    import pyautogui

    u = ctypes.windll.user32
    # 클릭이 통과하는 투명 오버레이(그래픽 카드 등)는 WindowFromPoint 가 건너뛴다
    root = u.GetAncestor(u.WindowFromPoint(wintypes.POINT(x, y)), 2)
    top = auto.ControlFromHandle(root) if root else None
    if top is None or top.Name != "ohdo":
        print(f"ERROR ohdo 가 아님: {top.Name if top else None!r}")
        return 1
    pyautogui.click(x, y)
    time.sleep(0.3)
    print(f"앞 창: {auto.GetForegroundControl().GetTopLevelControl().Name!r}")
    return 0


def dismiss(title: str) -> int:
    """크롬의 '비밀번호 변경'(유출된 비밀번호) 경고를 사용자처럼 '확인' 으로 닫는다 — 떠 있으면 화면을 막는다."""
    for w in auto.GetRootControl().GetChildren():
        if not re.search(title, w.Name or "") or not (w.ClassName or "").startswith("Chrome"):
            continue
        found = [c for c, _ in auto.WalkControl(w, maxDepth=12)]
        if any("비밀번호 변경" in (c.Name or "") for c in found):
            for c in found:
                if c.ControlTypeName == "ButtonControl" and c.Name == "확인":
                    c.GetInvokePattern().Invoke()
                    print("크롬 비밀번호 경고를 닫음")
                    time.sleep(1)
                    return 0
    return 0


def main() -> int:
    if sys.argv[1] == "dismiss":
        return dismiss(sys.argv[2])
    if sys.argv[1] == "watch":  # 전체 실행 동안 계속 — 드라이버가 끝나면 종료시킨다
        while True:
            try:
                dismiss(sys.argv[2])
            except Exception:
                pass  # 화면이 바뀌는 중
            time.sleep(2)
    if sys.argv[1] == "focus":
        return focus(int(sys.argv[2]), int(sys.argv[3]))
    if sys.argv[1] == "seq":
        return sequence(json.loads(sys.argv[2]))
    cmd, title, key = sys.argv[1:4]
    win, ctrl = find(title, key)
    if ctrl is None:
        print(f"ERROR 대상 없음: {title} / {key}")
        return 1
    win.SetActive()
    time.sleep(0.4)
    r = ctrl.BoundingRectangle
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    if cmd == "click":
        import pyautogui

        pyautogui.moveTo(x, y, duration=0.4)
        time.sleep(0.5)
        pyautogui.click(x, y)
    print(f"{cmd.upper()} {ctrl.ControlTypeName} name={ctrl.Name!r} id={ctrl.AutomationId!r} at {x},{y}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
