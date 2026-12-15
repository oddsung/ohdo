"""AI 사용자 테스트 시나리오 정의 — 준비(setup)와 산출물 판정(verify).

각 시나리오는 사용자가 ohdo 채팅에 보낼 요청(prompts)과, 실행 뒤 **실제 산출물**로 성공을 판정하는
verify 를 가진다. ohdo 의 '성공' 표시는 판정에 쓰지 않는다(AI_USER_TEST.md 원칙 2). 단, 실패해야
정상인 시나리오(expect_fail)는 스텝이 실패로 기록됐는지를 함께 본다.

작업 폴더는 사용자 홈의 ``ohdo_test`` — 테스트 전용이며 setup 이 매번 비운다.
"""

from __future__ import annotations

import csv
import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.path.expanduser("~")) / "ohdo_test"
W = str(WORK)

NAMES = ["김철수", "이영희", "박민수"]


def _copy_fixture(name: str) -> None:
    shutil.copy(HERE / "fixtures" / name, WORK / name)


def _make_names_xlsx() -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    for i, n in enumerate(NAMES, start=1):
        ws.cell(row=i, column=1, value=n)
    wb.save(WORK / "names.xlsx")


def _read(name: str) -> "str | None":
    p = WORK / name
    if not p.exists():
        return None
    return p.read_text(encoding="utf-8-sig", errors="replace")


def _steps(report: dict) -> list:
    return report.get("session", {}).get("steps", [])


# ── 판정 함수: (통과 여부, 설명) ─────────────────────────────────────────────


def _v_calc(report):
    text = _read("calc_result.txt")
    if text is None:
        return False, "calc_result.txt 없음"
    return "6170" in text.replace(",", ""), f"내용={text.strip()[:80]!r}"


def _v_notepad(report):
    text = _read("todo.txt")
    if text is None:
        return False, "todo.txt 없음"
    return text.strip() == "오늘 할 일: 보고서 제출하기", f"내용={text.strip()[:80]!r}"


def _v_folder(report):
    inbox = WORK / "inbox"
    if not inbox.is_dir():
        return False, "inbox 폴더 없음"
    want = {
        "사진": {"여행.jpg", "캡처.png"},
        "문서": {"보고서.pdf", "회의록.docx", "예산.xlsx"},
    }
    # 요청이 폴더 위치를 정하지 않았다 — inbox 안이든 옆(같은 상위 폴더)이든 사용자 결과로 맞다.
    got, where = {}, "?"
    for base, name in ((inbox, "inbox 안"), (WORK, "inbox 옆")):
        got = {}
        for sub in want:
            d = base / sub
            got[sub] = {p.name for p in d.iterdir()} if d.is_dir() else set()
        where = name
        if got == want:
            break
    left = {p.name for p in inbox.iterdir() if p.is_file()}
    ok = got == want and not left
    return ok, (
        f"위치={where} 사진={sorted(got['사진'])} 문서={sorted(got['문서'])} 남은파일={sorted(left)}"
    )


def _v_web_form(report):
    text = _read("signup_result.txt")
    if text is None:
        return False, "signup_result.txt 없음"
    want = "가입 완료: 홍길동 / hong@example.com / 영업팀"
    return want in text, f"내용={text.strip()[:100]!r}"


def _v_web_table(report):
    p = WORK / "expensive.csv"
    if not p.exists():
        return False, "expensive.csv 없음"
    with open(p, encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    names = {r[0].strip() for r in rows if r}
    want = {"무선 마우스", "USB 허브", "노트북 거치대"}
    # 헤더 행은 허용, 10,000원(키캡 세트)은 '넘는' 이 아니므로 제외돼야 한다.
    extra = names - want - {"상품명", "name", "상품"}
    return want <= names and not extra, f"행={rows[:8]}"


def _v_excel_web(report):
    text = _read("registered.txt")
    if text is None:
        return False, "registered.txt 없음"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # 페이지가 붙이는 등록번호까지 있어야 — 엑셀 값을 그대로 저장한 것과 구별
    want = [f"{n} (등록번호 {101 + i})" for i, n in enumerate(NAMES)]
    return lines == want, f"줄={lines}"


def _v_web_calc(report):
    text = _read("order_result.txt")
    if text is None:
        return False, "order_result.txt 없음"
    return "확인 완료: 46250" in text, f"내용={text.strip()[:80]!r}"


def _v_negative(report):
    steps = _steps(report)
    failed = [s for s in steps if s.get("status") == "failed"]
    err = " ".join(((s.get("execution_result") or {}).get("error") or "") for s in failed)
    created = (WORK / "missing_data.xlsx").exists()
    ok = bool(failed) and ("missing_data" in err or "No such file" in err or "찾을 수" in err)
    ok = ok and not created
    return ok, f"실패 스텝={len(failed)}/{len(steps)} 가짜파일생성={created} 오류={err[-160:]!r}"


def _lines(name):
    text = _read(name)
    return None if text is None else [ln.strip() for ln in text.splitlines() if ln.strip()]


def _v_web_to_notepad(report):
    lines = _lines("notices.txt")
    if lines is None:
        return False, "notices.txt 없음"
    want = ["12월 정기 점검 안내", "연말 휴무 일정", "신규 기능 업데이트"]
    return lines == want, f"줄={lines}"


def _v_notepad_vague(report):
    lines = _lines("장보기.txt")
    if lines is None:
        return False, "장보기.txt 없음"
    items = ["우유", "계란", "빵"]
    # 머리말 한 줄은 허용하되, 세 품목은 각자 다른 줄에 있어야 한다.
    rows = [ln for ln in lines if any(it in ln for it in items)]
    ok = len(rows) == 3 and all(sum(it in ln for it in items) == 1 for ln in rows)
    return ok, f"줄={lines}"


def _v_web_search(report):
    text = _read("search_count.txt")
    if text is None:
        return False, "search_count.txt 없음"
    return "3" in text and "건" in text or text.strip() == "3", f"내용={text.strip()[:60]!r}"


def _v_excel_report(report):
    p = WORK / "sales.xlsx"
    if not p.exists():
        return False, "sales.xlsx 없음"
    import openpyxl

    ws = openpyxl.load_workbook(p, data_only=False).active
    rows = [[c.value for c in r] for r in ws.iter_rows(max_col=2)]
    rows = [r for r in rows if any(v not in (None, "") for v in r)]
    want_head = [["월", "매출"], ["1월", 120], ["2월", 95], ["3월", 140]]
    last = rows[-1] if rows else []
    total_ok = (
        len(last) == 2
        and str(last[0]).strip() == "합계"
        and (last[1] == 355 or str(last[1]).replace(" ", "").upper() in ("=SUM(B2:B4)",))
    )
    return rows[:4] == want_head and total_ok and len(rows) == 5, f"행={rows}"


SCENARIOS: dict = {
    "calc": {
        "kind": "desktop",
        "prompts": [
            "계산기 켜줘",
            "1234 곱하기 5 계산해줘",
            f"계산 결과 숫자를 {W}\\calc_result.txt 파일에 저장해줘",
        ],
        "verify": _v_calc,
    },
    "notepad_closed": {
        "kind": "desktop",
        "requires": "no_notepad",
        "prompts": [
            "메모장 열어줘",
            "'오늘 할 일: 보고서 제출하기' 라고 적어줘",
            f"{W}\\todo.txt 로 저장해줘",
        ],
        "verify": _v_notepad,
    },
    "folder_organize": {
        "kind": "file",
        "prompts": [
            f"{W}\\inbox 폴더 좀 정리해줘. 사진은 '사진' 폴더에, 문서는 '문서' 폴더에 넣어줘",
        ],
        "verify": _v_folder,
    },
    "web_form": {
        "kind": "web",
        "fixtures": ["signup.html"],
        "prompts": [
            f"크롬으로 {W}\\signup.html 페이지 열어줘",
            "이름에 홍길동, 이메일에 hong@example.com 입력하고 부서는 영업팀으로 골라줘",
            "약관 동의 체크하고 가입 버튼 눌러줘",
            f"화면에 나온 가입 결과 문구를 {W}\\signup_result.txt 에 저장해줘",
        ],
        "verify": _v_web_form,
    },
    "web_table": {
        "kind": "web",
        "fixtures": ["products.html"],
        "prompts": [
            f"크롬으로 {W}\\products.html 페이지를 열어서 상품 표를 읽어줘",
            f"가격이 10,000원 넘는 상품만 골라서 상품명과 가격을 {W}\\expensive.csv 로 저장해줘",
        ],
        "verify": _v_web_table,
    },
    "excel_web": {
        "kind": "mixed",
        "fixtures": ["name_form.html"],
        "xlsx": True,
        "prompts": [
            f"{W}\\names.xlsx 엑셀 파일의 A열에 있는 이름을 전부 읽어줘",
            f"크롬으로 {W}\\name_form.html 열어줘",
            "읽은 이름을 하나씩 입력칸에 넣고 추가 버튼을 눌러줘",
            f"웹페이지에 등록된 참석자 목록을 화면에 보이는 그대로 {W}\\registered.txt 에 한 줄에 하나씩 저장해줘",
        ],
        "verify": _v_excel_web,
    },
    "web_calc_mixed": {
        "kind": "mixed",
        "fixtures": ["order.html"],
        "prompts": [
            f"크롬으로 {W}\\order.html 열어서 주문 수량과 단가를 읽어줘",
            "계산기를 켜서 수량 곱하기 단가를 계산해줘",
            "계산기에 나온 결과를 웹페이지 합계 칸에 입력하고 확인 버튼 눌러줘",
            f"웹페이지에 나온 확인 메시지를 {W}\\order_result.txt 에 저장해줘",
        ],
        "verify": _v_web_calc,
    },
    "web_to_notepad": {
        "kind": "mixed",
        "fixtures": ["notice.html"],
        "prompts": [
            f"크롬으로 {W}\\notice.html 열어서 공지사항 제목들을 읽어줘",
            "메모장을 열어서 읽은 공지 제목을 한 줄에 하나씩 적어줘",
            f"그 메모장을 {W}\\notices.txt 로 저장해줘",
        ],
        "verify": _v_web_to_notepad,
    },
    "notepad_vague": {
        "kind": "desktop",
        "prompts": [
            "메모장 좀 켜봐",
            "거기에 장보기 목록 써줘. 우유, 계란, 빵 이렇게 세 줄로",
            f"{W} 폴더에 장보기.txt 로 저장해",
        ],
        "verify": _v_notepad_vague,
    },
    "web_search": {
        "kind": "web",
        "fixtures": ["search.html"],
        "prompts": [
            f"크롬으로 {W}\\search.html 열어줘",
            "검색창에 서울 이라고 입력하고 검색 버튼 눌러줘",
            f"검색 결과가 몇 건인지 {W}\\search_count.txt 에 적어줘",
        ],
        "verify": _v_web_search,
    },
    "excel_report": {
        "kind": "file",
        "prompts": [
            f"엑셀 파일 {W}\\sales.xlsx 를 새로 만들어서 A열에 월, B열에 매출을 적어줘. "
            "1월 120, 2월 95, 3월 140 이고 첫 줄은 제목(월, 매출)이야",
            "맨 아래에 합계 행을 추가해줘. A열엔 '합계', B열엔 매출 합계",
        ],
        "verify": _v_excel_report,
    },
    "negative_missing": {
        "kind": "file",
        "expect_fail": True,
        "prompts": [f"{W}\\missing_data.xlsx 엑셀 파일의 A열 값을 읽어서 보여줘"],
        "verify": _v_negative,
    },
}


def setup(name: str) -> None:
    """작업 폴더를 비우고 시나리오 준비물을 만든다."""
    sc = SCENARIOS[name]
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    for fx in sc.get("fixtures", []):
        _copy_fixture(fx)
    if sc.get("xlsx"):
        _make_names_xlsx()
    if name == "folder_organize":
        inbox = WORK / "inbox"
        inbox.mkdir()
        for fn in ("여행.jpg", "캡처.png", "보고서.pdf", "회의록.docx", "예산.xlsx"):
            (inbox / fn).write_bytes(b"test")


def verify(name: str, report: dict) -> "tuple[bool, str]":
    ok, detail = SCENARIOS[name]["verify"](report)
    if not SCENARIOS[name].get("expect_fail"):
        failed = [s.get("step_id") for s in _steps(report) if s.get("status") != "completed"]
        if failed:  # 실패한 스텝을 건너뛰고 산출물만 맞은 경우도 통과로 보지 않는다
            return False, f"완료되지 않은 스텝 {failed} / {detail}"
    return ok, detail
