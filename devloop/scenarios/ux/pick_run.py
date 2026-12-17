"""요소 선택(클릭으로 object 지정) + 프롬프트 시나리오 실행·판정.

    python devloop/scenarios/ux/pick_run.py <시나리오> [--times N]

스냅샷·격리 점검·정리는 run.py 의 것을 그대로 쓴다. 결과: devloop/runs/ux/<시각>_<시나리오>.json
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time

import run as R
import scenarios as S
import site_cases
import work_cases

W = S.W


WEB = {
    "signup": "회원 가입 테스트",
    "order": "주문 확인 테스트",
    "drag": "작업 보드 테스트",
}
CALC = "^(계산기|Calculator)$"


BAR = ("^작업 표시줄$", "StartButton")
NOTEPAD = "메모장$"
FILE_MENU = (NOTEPAD, "File|MenuItem")
SAVE_AS = (NOTEPAD, "name:다른 이름으로 저장|MenuItem")


def _p(window: str, key: str, say: str, via: tuple = (), **extra) -> dict:
    pick = {"window": window, "key": key, "via": [{"window": w, "key": k} for w, k in via]}
    return {"pick": pick, "say": say, **extra}


def _file_is(name: str, want: str):
    def check():
        text = S._read(name)
        return text is not None and text.strip() == want, f"내용={text!r} 기대={want!r}"

    return check


def _slider():
    text = S._read("volume.txt")
    return text is not None and int(text) >= 95, f"음량={text!r} (기대 95 이상)"


CUSTOMERS = [
    ["이름", "회사", "직급", "주소", "이메일", "전화번호"],
    ["김하나", "가나상사", "과장", "서울시 중구 1", "hana@example.com", "02-111-2222"],
    ["이두리", "다라물산", "대리", "부산시 남구 2", "duri@example.com", "051-333-4444"],
    ["박세찬", "마바전자", "부장", "대구시 북구 3", "sechan@example.com", "053-555-6666"],
    ["최네오", "사아건설", "사원", "인천시 서구 4", "neo@example.com", "032-777-8888"],
]
BRANCHES = {
    "서울": [["2026-12-01", "노트북", 3, 4500000], ["2026-12-03", "모니터", 5, 1500000]],
    "부산": [["2026-12-02", "키보드", 10, 300000]],
    "대구": [["2026-12-01", "마우스", 20, 400000], ["2026-12-05", "노트북", 1, 1500000]],
}
SALES_HEAD = ["날짜", "품목", "수량", "금액"]
DOWNLOADS = {
    "회의자료.pdf": "문서", "견적서.xlsx": "문서", "풍경.jpg": "사진", "로고.png": "사진",
    "송장_가나상사.pdf": "송장", "송장_다라물산.pdf": "송장", "메모.txt": "기타",
}


def _save_xlsx(path, rows) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(path)


def _prep_merge() -> None:
    (S.WORK / "지점").mkdir()
    for name, rows in BRANCHES.items():
        _save_xlsx(S.WORK / "지점" / f"{name}.xlsx", [SALES_HEAD, *rows])


def _prep_downloads() -> None:
    d = S.WORK / "다운로드"
    d.mkdir()
    for name in DOWNLOADS:
        (d / name).write_bytes(name.encode())


def _check_merge():
    import openpyxl

    p = S.WORK / "통합.xlsx"
    if not p.exists():
        return False, "통합.xlsx 없음"
    got = [[str(c or "").split(" 00:00")[0] for c in r] for r in openpyxl.load_workbook(p).active.iter_rows(values_only=True)]
    want = [["지점", *SALES_HEAD]] + [[b, *map(str, r)] for b, rows in BRANCHES.items() for r in rows]
    ok = got[:1] == want[:1] and sorted(got[1:]) == sorted(want[1:])
    return ok, f"행={got}"


def _check_downloads():
    d = S.WORK / "다운로드"
    got = {str(p.relative_to(d)).replace("\\", "/"): p.read_bytes().decode() for p in d.rglob("*") if p.is_file()}
    want = {
        (f"송장/2026-12_{n}" if box == "송장" else f"{box}/{n}"): n for n, box in DOWNLOADS.items()
    }
    return got == want, f"결과={sorted(got)}"


def _check_form():
    text = (S._read("form_result.txt") or "").strip()
    want = "등록 완료: " + " / ".join("|".join(r) for r in CUSTOMERS[1:])
    return text == want, f"내용={text[:300]!r}"


SCENARIOS = {
    # ── 실무 시나리오 (사용자 제안 주제 2026-12-16, 가짜 데이터) ──
    "work_excel_merge": {
        "prep": _prep_merge,
        "steps": [
            {
                "say": f"{W}\\지점 폴더에 있는 엑셀 파일을 모두 합쳐서 {W}\\통합.xlsx 로 만들어줘. "
                "맨 앞 열에 '지점' 을 추가하고 파일 이름을 넣어줘"
            }
        ],
        "check": _check_merge,
    },
    "work_download_sort": {
        "prep": _prep_downloads,
        "steps": [
            {
                "say": f"{W}\\다운로드 폴더 정리해줘. 이름에 '송장' 이 들어간 파일은 '송장' 폴더로 옮기고 "
                "이름 앞에 '2026-12_' 를 붙여줘. 나머지는 이미지는 '사진', pdf 랑 엑셀은 '문서', "
                "그 밖은 '기타' 폴더로. 폴더는 다운로드 폴더 안에 만들어줘"
            }
        ],
        "check": _check_downloads,
    },
    "work_dynamic_form": {
        "fixtures": ["dynamic_form.html"],
        "prep": lambda: _save_xlsx(S.WORK / "고객.xlsx", CUSTOMERS),
        "steps": [
            {"say": f"크롬으로 {W}\\dynamic_form.html 열어줘", "run": True},
            _p("동적 입력 폼 테스트", "start", "", act="click"),
            {
                "say": f"{W}\\고객.xlsx 의 각 줄을 화면의 같은 이름 칸에 넣고 제출을 눌러줘. "
                "마지막 줄까지 반복해줘. 제출할 때마다 칸 위치가 바뀌어"
            },
            {"say": f"화면에 나온 등록 결과 문구를 {W}\\form_result.txt 에 저장해줘"},
        ],
        "check": _check_form,
    },
    # 단축키·한 번에 요청 없이, 누를 것을 하나씩 골라 만든다 (사용자 요청 2026-12-16)
    "click_notepad": {
        "requires": "no_notepad",
        "reset": "pick_reset_notepad.py",
        "steps": [
            _p(*BAR, "클릭해줘"),
            _p("^시작 메뉴", "name:메모장|ListItem", "클릭해줘", via=(BAR,), run=True),
            _p(NOTEPAD, "name:텍스트 편집기|Document", "여기에 '회의는 오후 3시' 입력해줘"),
            _p(*FILE_MENU, "클릭해줘"),
            _p(*SAVE_AS, "클릭해줘", via=(FILE_MENU,)),
            _p(NOTEPAD, "1001|Edit", f"여기에 {W}\\memo.txt 입력해줘", via=(FILE_MENU, SAVE_AS)),
            _p(NOTEPAD, "1|Button", "클릭해줘"),
        ],
        "check": _file_is("memo.txt", "회의는 오후 3시"),
    },
    # 동작 버튼만으로 (요청 문장 없음, AI 호출 없음)
    "btn_notepad": {
        "requires": "no_notepad",
        "reset": "pick_reset_notepad.py",
        "steps": [
            _p(*BAR, "", act="click"),
            _p("^시작 메뉴", "name:메모장|ListItem", "", via=(BAR,), run=True, act="click"),
            _p(NOTEPAD, "name:텍스트 편집기|Document", "", act="type", text="회의는 오후 3시"),
            _p(*FILE_MENU, "", act="click"),
            _p(*SAVE_AS, "", via=(FILE_MENU,), act="click"),
            _p(
                NOTEPAD, "1001|Edit", "", via=(FILE_MENU, SAVE_AS),
                act="type", text=f"{W}\\memo.txt",
            ),
            _p(NOTEPAD, "1|Button", "", act="click"),
        ],
        "check": _file_is("memo.txt", "회의는 오후 3시"),
    },
    "btn_web": {
        "fixtures": ["signup.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\signup.html 열어줘", "run": True},
            _p(WEB["signup"], "name", "", act="type", text="홍길동"),
            _p(WEB["signup"], "email", "", act="type", text="hong@example.com"),
            _p(WEB["signup"], "dept", "", act="type", text="영업팀"),
            _p(WEB["signup"], "agree", "", act="click"),
            _p(WEB["signup"], "submit", "", act="click"),
            {"say": f"화면에 나온 결과 문구를 {W}\\pick_form.txt 에 저장해줘"},
        ],
        "check": _file_is("pick_form.txt", "가입 완료: 홍길동 / hong@example.com / 영업팀"),
    },
    "btn_web_drag": {
        "fixtures": ["drag.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\drag.html 열어줘", "run": True},
            _p(
                WEB["drag"], "card1", "", act="drag",
                dropOn={"window": WEB["drag"], "key": "done"},
            ),
            {"say": f"화면에 나온 이동 결과 문구를 {W}\\pick_drag.txt 에 저장해줘"},
        ],
        "check": _file_is("pick_drag.txt", "이동 완료: 견적서 보내기"),
    },
    # 녹화: 사람이 마우스·키보드로 한 동작을 그대로 기록해 다시 실행한다
    "record_notepad": {
        "requires": "no_notepad",
        "reset": "pick_reset_notepad.py",
        "recorded": True,
        "steps": [
            {"say": "", "record": ["rec_actions.py", f"{W}\\recorded.txt", "meeting 3pm"]}
        ],
        "remove_before_run": "recorded.txt",
        "check": _file_is("recorded.txt", "meeting 3pm"),
    },
    "pick_calc": {
        "steps": [
            {"say": "계산기 켜줘", "run": True},
            _p(CALC, "num7Button", "이 버튼 클릭해줘"),
            _p(CALC, "plusButton", "이 버튼 클릭해줘"),
            _p(CALC, "num3Button", "이 버튼 클릭해줘"),
            _p(CALC, "equalButton", "이 버튼 클릭해줘"),
            _p(CALC, "CalculatorResults", f"여기 나온 숫자를 {W}\\pick_calc.txt 에 저장해줘"),
        ],
        "check": _file_is("pick_calc.txt", "10"),
    },
    "pick_web_form": {
        "fixtures": ["signup.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\signup.html 열어줘", "run": True},
            _p(WEB["signup"], "name", "여기에 홍길동 입력해줘"),
            _p(WEB["signup"], "email", "여기에 hong@example.com 입력해줘"),
            _p(WEB["signup"], "dept", "여기서 영업팀 골라줘"),
            _p(WEB["signup"], "agree", "이거 체크해줘"),
            _p(WEB["signup"], "submit", "이 버튼 눌러줘"),
            {"say": f"화면에 나온 결과 문구를 {W}\\pick_form.txt 에 저장해줘"},
        ],
        "check": _file_is("pick_form.txt", "가입 완료: 홍길동 / hong@example.com / 영업팀"),
    },
    "pick_web_drag": {
        "fixtures": ["drag.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\drag.html 열어줘", "run": True},
            _p(WEB["drag"], "card1", "이 카드를 '완료' 칸으로 드래그해줘"),
            {"say": f"화면 아래에 나온 이동 결과 문구를 {W}\\pick_drag.txt 에 저장해줘"},
        ],
        "check": _file_is("pick_drag.txt", "이동 완료: 견적서 보내기"),
    },
    "pick_desktop_drag": {
        "app": "pick_slider_app.py",
        "steps": [_p("음량 조절 테스트", "name:음량", "이 슬라이더를 오른쪽 끝까지 드래그해줘")],
        "check": _slider,
    },
    "pick_mixed": {
        "fixtures": ["order.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\order.html 열어줘", "run": True},
            _p(WEB["order"], "qty", "이 값 읽어줘"),
            _p(WEB["order"], "price", "이 값도 읽어줘"),
            {"say": "계산기로 읽은 두 값을 곱해줘"},
            _p(WEB["order"], "total", "여기에 계산 결과 입력해줘"),
            _p(WEB["order"], "check", "이 버튼 눌러줘"),
            {"say": f"확인 메시지를 {W}\\pick_mixed.txt 에 저장해줘"},
        ],
        "check": _file_is("pick_mixed.txt", "확인 완료: 46250"),
    },
    **work_cases.SCENARIOS,
    **site_cases.SCENARIOS,
}
SCENARIOS["alt_download_sort"] = {
    **SCENARIOS["work_download_sort"],
    "steps": [
        {
            "say": f"{W}\\다운로드 안에 있는 파일들을 폴더별로 나눠줘. 송장은 '송장' 폴더에 넣으면서 파일명 앞에 2026-12_ 붙이고, "
            "사진 파일은 '사진', PDF 하고 엑셀 파일은 '문서', 남는 건 전부 '기타' 로"
        }
    ],
}
SCENARIOS["alt_dynamic_form"] = {
    **SCENARIOS["work_dynamic_form"],
    "steps": [
        *SCENARIOS["work_dynamic_form"]["steps"][:2],
        {"say": f"{W}\\고객.xlsx 에 있는 고객을 한 명씩 이 화면에 등록해줘. 한 명 넣을 때마다 제출 누르고, 칸 순서는 계속 바뀌어"},
        {"say": f"다 끝나고 나온 완료 메시지를 {W}\\form_result.txt 로 저장해"},
    ],
}
OFFICE = {"winword.exe", "powerpnt.exe", "excel.exe"}


def _office_left(pre_pids: set, procs: list) -> list:
    """생성 코드가 띄우고 끄지 않은 Office — 자동화로 띄운 것(-Embedding)만 정리한다."""
    left = [p for p in procs if p["name"] in OFFICE and p["pid"] not in pre_pids]
    for p in left:
        if "embedding" in p["cmd"].lower():
            subprocess.run(["taskkill", "/PID", str(p["pid"]), "/F"], capture_output=True)
    return [f"Office 가 꺼지지 않고 남음: {p['name']}" for p in left]


def run_once(name: str, idx: int) -> dict:
    sc = SCENARIOS[name]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    R.RUNS.mkdir(parents=True, exist_ok=True)
    base = R.RUNS / f"{stamp}_{name}"
    result: dict = {"scenario": name, "run": idx, "started": stamp}
    if R.screen_locked():
        return {**result, "skipped": "PC 화면이 잠겨 있음"}
    if S.WORK.exists():
        shutil.rmtree(S.WORK)
    S.WORK.mkdir(parents=True)
    for fx in sc.get("fixtures", []):
        S._copy_fixture(fx)
    if sc.get("prep"):
        sc["prep"]()
    if sc.get("requires") == "no_notepad" and not R.snapshot()["notepads"]:
        # 메모장은 지난 테스트의 글을 되살릴 수 있다 — 한 번 열어 테스트 탭을 닫고 시작한다
        subprocess.Popen(["notepad.exe"])
        time.sleep(4)
        subprocess.run([sys.executable, str(R.HERE / sc["reset"])], capture_output=True, timeout=60)
    office = {p["pid"] for p in R.processes() if p["name"] in OFFICE}
    if sc.get("office") and office:
        return {**result, "skipped": "워드·파워포인트·엑셀이 열려 있음 (사용자 문서 보호)"}
    pre = R.snapshot()
    if sc.get("requires") == "no_notepad" and pre["notepads"]:
        return {**result, "skipped": "메모장 창이 열려 있음"}
    titles = {s["pick"]["window"] for s in sc["steps"] if s.get("pick")} if sc.get("site") else set()
    mine = [v["title"] for v in pre["windows"].values() if any(re.search(t, v["title"]) for t in titles)]
    if mine:
        return {**result, "skipped": f"같은 사이트를 연 창이 이미 있음 (사용자 창 보호): {mine[:2]}"}
    since = dt.datetime.now()
    prompts, report_file = base.with_suffix(".prompts.json"), base.with_suffix(".report.json")
    prompts.write_text(json.dumps(sc["steps"], ensure_ascii=False), encoding="utf-8")
    settings = R.SETTINGS.read_bytes()
    target = None
    try:
        if sc.get("app"):
            target = subprocess.Popen(
                [sys.executable, str(R.HERE / sc["app"]), str(S.WORK / "volume.txt")]
            )
            time.sleep(3)
        drv = subprocess.run(
            [shutil.which("npx") or "npx", "tsx", "scenarios/ux/pick_runner.mts"],
            cwd=R.REPO / "devloop",
            env={
                **os.environ,
                "UX_PROMPTS": str(prompts),
                "UX_REPORT": str(report_file),
                "UX_SESSION_NAME": f"UX {name} #{idx}",
                "UX_REMOVE": str(S.WORK / sc["remove_before_run"])
                if sc.get("remove_before_run")
                else "",
                "UX_RESET": str(R.HERE / sc["reset"]) if sc.get("reset") else "",
                # 만드는 동안 생긴 결과를 지우고, 처음부터 다시 실행한 결과만 채점한다
                "UX_CLEAR_DIR": str(S.WORK) if sc.get("site") else "",
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5400 if sc.get("site") else 1500,
        )
        result["driver_log"] = (drv.stdout + drv.stderr)[-6000:]
    finally:
        R.SETTINGS.write_bytes(settings)
        if target:
            target.terminate()
            target.wait(10)
    time.sleep(2)
    report = json.loads(report_file.read_text(encoding="utf-8")) if report_file.exists() else {}
    post, procs = R.snapshot(), R.processes()
    for k in ("problem", "picks", "attempts", "toasts", "first", "looks", "app"):
        result[k] = report.get(k)
    result["steps"] = [
        {
            "id": s.get("step_id"),
            "status": s.get("status"),
            "request": s.get("user_request"),
            "code": s.get("step_code"),
            "result": s.get("execution_result"),
            "warnings": s.get("validation_warnings"),
        }
        for s in report.get("session", {}).get("steps", [])
    ]
    ok, detail = sc["check"]()
    bad = [s["id"] for s in result["steps"] if s["status"] != "completed"]
    count_ok = sc.get("recorded") or len(result["steps"]) == len(sc["steps"])
    done = bool(result["steps"]) and count_ok and not bad
    result["verify"] = {"ok": ok and done, "detail": f"{detail} 미완료 스텝={bad}"}
    result["notices"] = []
    result["isolation"] = R.isolation(
        pre, post, procs, R.crash_count(since), result["notices"]
    )
    result["isolation"] += _office_left(office, procs)
    if sc.get("reset"):  # 메모장이 테스트 탭을 다음 실행 때 되살리지 않게 탭까지 닫는다
        subprocess.run([sys.executable, str(R.HERE / sc["reset"])], capture_output=True, timeout=60)
    result["cleanup"] = R.cleanup(pre, since.astimezone().isoformat(), procs)
    if "PC 화면이 잠겨 있어" in json.dumps(result["steps"], ensure_ascii=False):
        result["skipped"] = "실행 중 PC 화면이 잠김"
    result["pass"] = result["verify"]["ok"] and not result["isolation"]
    base.with_suffix(".json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


def main() -> int:
    name = sys.argv[1]
    times = int(sys.argv[sys.argv.index("--times") + 1]) if "--times" in sys.argv else 1
    for i in range(1, times + 1):
        r = run_once(name, i)
        if r.get("skipped"):
            print(f"[{name} #{i}] 건너뜀: {r['skipped']}")
            return 2
        print(
            f"[{name} #{i}] {'PASS' if r['pass'] else 'FAIL'} 시도={r['attempts']} "
            f"판정={r['verify']} 격리={r['isolation'] or '이상 없음'} 문제={r['problem'] or '없음'} "
            f"정리={r['cleanup']} 참고={r['notices']}",
            flush=True,
        )
        if not r["pass"]:
            print(r.get("driver_log", "")[-2500:])
            for s in r["steps"]:
                res = s["result"] or {}
                print(f"--- {s['id']} {s['status']}: {s['request']}\n{(s['code'] or '')[-1800:]}")
                print(f"  출력: {(res.get('output') or '')[-400:]}\n  오류: {(res.get('error') or '')[-600:]}")
            return 1
    print(f"[{name}] {times}/{times} 연속 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
