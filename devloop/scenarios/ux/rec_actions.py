"""녹화 테스트 보조 — 사용자가 마우스·키보드로 메모장에 글을 쓰고 저장하는 동작을 그대로 한다.

단축키 없이: 시작 → 메모장 → 빈 영역 → 글 입력 → 파일 → 다른 이름으로 저장 → 파일 이름(열리면 바로 입력) → 저장.
    python rec_actions.py <저장 경로> <입력할 글(영문)>
"""

import sys
import time

path, text = sys.argv[1:3]
sys.argv = [sys.argv[0], "import"]
import pick_click as P  # noqa: E402
import pyautogui  # noqa: E402

NOTE = "메모장$"
STEPS = [
    ("^작업 표시줄$", "StartButton"),
    ("^시작 메뉴", "name:메모장|ListItem"),
    (NOTE, "name:텍스트 편집기|Document"),
    text,
    (NOTE, "File|MenuItem"),
    (NOTE, "name:다른 이름으로 저장|MenuItem"),
    path,
    (NOTE, "1|Button"),
]
for s in STEPS:
    if isinstance(s, str):
        pyautogui.write(s, interval=0.06)
        print("TYPE", s)
    else:
        win, ctrl = P.find(*s)
        if ctrl is None:
            print("ERROR 대상 없음:", s)
            sys.exit(1)
        print("CLICK", P.click(ctrl))
    time.sleep(1.8)
