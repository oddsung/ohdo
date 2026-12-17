"""단계 만들기 중에 열린 메모장을 닫는다 (사용자가 저장 창 취소 → 메모장 닫기 → 저장 안 함).

시나리오가 '메모장을 모두 닫은 상태'에서 시작하므로 지금 있는 메모장은 모두 테스트가 연 것이다.
"""

import ctypes
import sys
import time

ctypes.windll.shcore.SetProcessDpiAwareness(2)
sys.stdout.reconfigure(encoding="utf-8")
import uiautomation as auto  # noqa: E402

auto.SetGlobalSearchTimeout(1)
# pick_run.py click_notepad 가 입력하는 글 / 저장하는 파일의 탭 이름
TEST_TABS = ("회의는 오후 3시", "memo.txt", "meeting 3pm", "recorded.txt")


def press(win, label: str) -> None:
    for _ in range(3):  # 창이 바뀌는 중에는 읽는 도중 요소가 사라져 오류가 날 수 있다
        try:
            for c, _d in auto.WalkControl(win, maxDepth=12):
                if c.ControlTypeName == "ButtonControl" and c.Name == label:
                    c.GetInvokePattern().Invoke()
                    return
            return
        except Exception as e:
            print(f"{label}: {type(e).__name__}")
            time.sleep(1)


for w in [w for w in auto.GetRootControl().GetChildren() if w.ClassName == "Notepad"]:
    hwnd = w.NativeWindowHandle
    press(w, "취소")
    press(w, "확인")  # 되살린 파일이 지워졌다는 안내 창
    time.sleep(1)
    # 메모장은 저장 안 한 글을 다음 실행 때 되살린다 → 테스트가 쓴 글이 있는 탭만 '저장 안 함' 으로 닫는다
    for c, _ in list(auto.WalkControl(w, maxDepth=12)):
        if c.ControlTypeName == "TabItemControl" and c.Name.startswith(TEST_TABS):
            press(c, "탭 닫기")
            time.sleep(1.5)
            press(w, "저장 안 함")
            time.sleep(1)
            break
    if not ctypes.windll.user32.IsWindow(hwnd):
        continue
    ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(1.5)
    if ctypes.windll.user32.IsWindow(hwnd):
        press(w, "저장 안 함")
        time.sleep(1)
left = [w.Name for w in auto.GetRootControl().GetChildren() if w.ClassName == "Notepad"]
print("남은 메모장:", left)
