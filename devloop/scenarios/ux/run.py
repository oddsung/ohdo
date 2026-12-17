"""AI 사용자 테스트 실행 관리자 — 시나리오 1회(또는 N회)를 실제 화면에서 돌리고 판정한다.

    python devloop/scenarios/ux/run.py <시나리오> [--times N]

1회 실행 = 준비 → 실행 전 스냅샷 → UI 드라이버(runner.mts) → 실행 후 스냅샷 → 산출물 판정 +
격리 점검 → 테스트가 띄운 창/프로세스 정리. 결과는 devloop/runs/ux/<시각>_<시나리오>.json.

격리 점검 (하나라도 어기면 실패):
- 실행 전부터 있던 창이 그대로 있다 (메모장 창은 제목·본문까지 동일)
- 사용자 Chrome 창 수가 그대로다 (테스트용 자동화 Chrome 이 아닌 새 Chrome 창 = 결함)
- 클립보드 시퀀스 번호가 그대로다 (아무도 클립보드에 쓰지 않음)
- 실행 중 앱 충돌(이벤트 ID 1000) 0건
config/settings.json 은 실행 전 내용으로 반드시 되돌린다 (중단돼도 finally).
"""

from __future__ import annotations

import ctypes
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
import scenarios as S  # noqa: E402

RUNS = REPO / "devloop" / "runs" / "ux"
SETTINGS = REPO / "config" / "settings.json"
AUTOMATION_FLAGS = ("--enable-automation", "--test-type", "--remote-debugging-port")
u32 = ctypes.windll.user32
sys.path.insert(0, str(REPO))
from core.automation_shim import AUTOMATION_HELPERS_SRC  # noqa: E402

_HELPERS: dict = {}
exec(AUTOMATION_HELPERS_SRC, _HELPERS)  # noqa: S102 — 제품과 같은 잠금 판정을 쓴다


def screen_locked() -> bool:
    """PC 잠금 화면 상태 — 실화면 테스트가 불가능하므로 실패가 아니라 건너뜀으로 센다."""
    try:
        return bool(_HELPERS["_ohdo_screen_locked"]())
    except Exception:
        return False


# ── 스냅샷 ────────────────────────────────────────────────────────────────────


def _exe(pid: int) -> str:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = w.DWORD(520)
        k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value).lower()
    finally:
        k.CloseHandle(h)


def windows() -> dict:
    """보이는 top-level 창 {hwnd: {title, cls, pid, exe}} (cloaked 제외)."""
    out = {}

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        if u32.IsWindowVisible(h):
            t = ctypes.create_unicode_buffer(300)
            u32.GetWindowTextW(h, t, 300)
            c = ctypes.create_unicode_buffer(100)
            u32.GetClassNameW(h, c, 100)
            ck = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(ck), 4)
            if t.value and not ck.value:
                pid = w.DWORD()
                u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                out[int(h)] = {
                    "title": t.value,
                    "cls": c.value,
                    "pid": pid.value,
                    "exe": _exe(pid.value),
                }
        return True

    u32.EnumWindows(cb, 0)
    return out


def processes() -> list:
    """{pid, ppid, name, created, cmd} — 정리·자동화 Chrome 판별용."""
    # 출력을 UTF-8 로 고정 — 안 하면 명령줄에 한글이 있을 때 디코딩이 깨진다 (실측 2026-12-17)
    ps = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,"
        "@{n='Created';e={$_.CreationDate.ToString('o')}},CommandLine | ConvertTo-Json -Compress"
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    # 빈 목록으로 넘기면 격리 점검이 틀리고 테스트 Chrome 이 남는다 — 읽지 못하면 그대로 오류로 멈춘다
    data = json.loads(r.stdout)
    return [
        {
            "pid": d["ProcessId"],
            "ppid": d["ParentProcessId"],
            "name": (d["Name"] or "").lower(),
            "created": d["Created"],
            "cmd": d.get("CommandLine") or "",
        }
        for d in data
    ]


def notepad_state(hwnd: int) -> dict:
    """메모장 창 제목·본문 (UIA 읽기 전용 — devloop/scenarios/s1_probe.py)."""
    sys.path.insert(0, str(HERE.parent))
    from s1_probe import notepad_state as _ns

    return _ns(hwnd)


def crash_count(since: dt.datetime) -> list:
    ps = (
        "Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000; StartTime="
        f"[datetime]'{since.strftime('%Y-%m-%d %H:%M:%S')}'"
        '} -ErrorAction SilentlyContinue | ForEach-Object { ($_.Message -split "`n")[0] }'
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        encoding="cp949",
    )
    return [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]


def snapshot() -> dict:
    wins = windows()
    return {
        "windows": wins,
        "notepads": {h: notepad_state(h) for h, v in wins.items() if v["cls"] == "Notepad"},
        "clipboard_seq": u32.GetClipboardSequenceNumber(),
    }


def is_automation_chrome(pid: int, procs: list) -> bool:
    by_pid = {p["pid"]: p for p in procs}
    p = by_pid.get(pid)
    for _ in range(6):  # 렌더러/자식 프로세스면 부모 쪽 명령줄까지 본다
        if not p:
            return False
        if any(f in p["cmd"] for f in AUTOMATION_FLAGS) or p["name"] == "chromedriver.exe":
            return True
        p = by_pid.get(p["ppid"])
    return False


# ── 점검·정리 ─────────────────────────────────────────────────────────────────


# 시나리오 코드가 띄우거나 입력을 보낼 수 있는 앱. 이 밖의 앱 창이 프로세스째 사라졌다면
# (예: Claude 데스크톱 앱이 재시작 — 실측 2026-12-16, 새 PID 로 같은 제목 창이 다시 뜸)
# 자동화와 무관한 외부 사건이므로 실패가 아니라 '참고' 로 기록한다.
TOUCHABLE_EXES = {
    "notepad.exe",
    "calculatorapp.exe",
    "chrome.exe",
    "excel.exe",
    "explorer.exe",
    "electron.exe",
    "python.exe",
}


def isolation(pre: dict, post: dict, procs: list, crashes: list, notices: list) -> list:
    problems = []
    alive = {p["pid"] for p in procs}
    for h, v in pre["windows"].items():
        if h not in post["windows"]:
            msg = f"실행 전 창이 사라짐: {v['title'][:60]!r} ({v['exe']})"
            if v["exe"] not in TOUCHABLE_EXES and v["pid"] not in alive:
                notices.append(f"{msg} — 자동화 대상이 아닌 앱의 프로세스가 종료/재시작됨")
            else:
                problems.append(msg)
    for h, st in pre["notepads"].items():
        now = post["notepads"].get(h)
        if now and (now.get("title"), now.get("text")) != (st.get("title"), st.get("text")):
            problems.append(f"사용자 메모장이 바뀜: {st.get('title')!r} → {now.get('title')!r}")
    for h, v in post["windows"].items():
        if h in pre["windows"] or v["exe"] != "chrome.exe":
            continue
        if not is_automation_chrome(v["pid"], procs):
            problems.append(f"사용자 프로필 Chrome 에 새 창: {v['title'][:60]!r}")
    if pre["clipboard_seq"] != post["clipboard_seq"]:
        problems.append("클립보드가 바뀜")
    problems += [f"앱 충돌: {c[:120]}" for c in crashes]
    return problems


def cleanup(pre: dict, started: str, procs: list) -> list:
    """테스트가 띄운 창/프로세스만 정리. 저장 안 된 메모장은 남기고 보고한다."""
    notes: list = []
    for _ in range(3):  # 닫는 사이 늦게 나타나는 창(메모장 세션 복원 등)까지
        if not _close_new_windows(pre, notes):
            break
    return notes + _kill_test_processes(started, procs)


def _close_new_windows(pre: dict, notes: list) -> bool:
    closed = []
    for h, v in windows().items():
        if h in pre["windows"]:
            continue
        is_calc = v["exe"] == "calculatorapp.exe" or v["title"] in ("계산기", "Calculator")
        if v["exe"] != "notepad.exe" and not is_calc:
            continue
        if v["exe"] == "notepad.exe" and v["title"].startswith("*"):
            note = f"저장 안 된 테스트 메모장 남김: {v['title']!r}"
            if note not in notes:
                notes.append(note)
            continue
        u32.PostMessageW(h, 0x0010, 0, 0)
        closed.append(h)
    deadline = time.time() + 15  # 닫은 창이 실제로 사라질 때까지 — 다음 실행의 '실행 전' 오염 방지
    while time.time() < deadline and any(
        u32.IsWindow(h) and u32.IsWindowVisible(h) for h in closed
    ):
        time.sleep(0.3)
    time.sleep(1)
    return bool(closed)


def _kill_test_processes(started: str, procs: list) -> list:
    notes = []
    for p in procs:  # 이번 실행 중 시작된 자동화 Chrome/드라이버만
        if p["created"] < started:
            continue
        if p["name"] == "chromedriver.exe" or (
            p["name"] == "chrome.exe" and any(f in p["cmd"] for f in AUTOMATION_FLAGS)
        ):
            subprocess.run(["taskkill", "/PID", str(p["pid"]), "/T", "/F"], capture_output=True)
        elif p["name"] == "electron.exe" and "desktop_v3" in p["cmd"]:
            subprocess.run(["taskkill", "/PID", str(p["pid"]), "/T", "/F"], capture_output=True)
            notes.append("남은 ohdo(electron) 프로세스 종료")
    return notes


# ── 1회 실행 ──────────────────────────────────────────────────────────────────


def run_once(name: str, idx: int) -> dict:
    sc = S.SCENARIOS[name]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    RUNS.mkdir(parents=True, exist_ok=True)
    base = RUNS / f"{stamp}_{name}"
    result = {"scenario": name, "run": idx, "started": stamp, "prompts": sc["prompts"]}

    if screen_locked():
        result["skipped"] = "PC 화면이 잠겨 있음 (실화면 테스트 불가 — 잠금 해제 후 다시 실행)"
        return result
    pre = snapshot()
    if sc.get("requires") == "no_notepad" and pre["notepads"]:
        result["skipped"] = "메모장 창이 열려 있음 (시나리오 조건: 메모장을 모두 닫은 상태)"
        return result

    S.setup(name)
    prompts_file = base.with_suffix(".prompts.json")
    prompts_file.write_text(json.dumps(sc["prompts"], ensure_ascii=False), encoding="utf-8")
    report_file = base.with_suffix(".report.json")
    settings_backup = SETTINGS.read_bytes()
    since = dt.datetime.now()
    started_iso = since.astimezone().isoformat()
    try:
        env = {
            **os.environ,
            "UX_PROMPTS": str(prompts_file),
            "UX_REPORT": str(report_file),
            "UX_SESSION_NAME": f"UX {name} #{idx}",
        }
        npx = shutil.which("npx") or "npx"
        drv = subprocess.run(
            [npx, "tsx", "scenarios/ux/runner.mts"],
            cwd=REPO / "devloop",
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1500,
        )
        result["driver_log"] = drv.stdout[-3000:] + drv.stderr[-1500:]
        banner = re.search(r"AI 오류 배너: (.*)", drv.stdout)
        if banner and re.search(r"한도|quota|rate.?limit", banner.group(1), re.I):
            # 제품 결함이 아니라 외부 AI 사용 한도 — 통과/실패로 세지 않고 반복을 멈춘다
            result["skipped"] = f"AI 사용 한도 도달: {banner.group(1)[:200]}"
    finally:
        SETTINGS.write_bytes(settings_backup)
    result["settings_restored"] = SETTINGS.read_bytes() == settings_backup

    time.sleep(2)
    report = json.loads(report_file.read_text(encoding="utf-8")) if report_file.exists() else {}
    post = snapshot()
    procs = processes()
    crashes = crash_count(since)
    result["steps"] = [
        {
            "id": s.get("step_id"),
            "status": s.get("status"),
            "request": s.get("user_request"),
            "code": s.get("step_code"),
            "result": s.get("execution_result"),
        }
        for s in report.get("session", {}).get("steps", [])
    ]
    result["gen_seconds"] = report.get("genLog")
    result["attempts"] = report.get("attempts") or []
    result["regenerations"] = max(0, len(result["attempts"]) - 1)
    if not report:
        result["verify"] = {"ok": False, "detail": "드라이버 기록 없음 (로그 확인)"}
    else:
        ok, detail = S.verify(name, report)
        result["verify"] = {"ok": ok, "detail": detail}
    if not result.get("skipped") and "PC 화면이 잠겨 있어" in json.dumps(
        result["steps"], ensure_ascii=False
    ):
        # 실행 도중 PC 가 잠겨 입력이 막힘 — 제품 결함이 아니므로 통과/실패로 세지 않는다
        # (실행이 끝난 뒤 잠긴 경우는 결과를 그대로 판정한다)
        result["skipped"] = "실행 중 PC 화면이 잠김 (잠금 해제 후 다시 실행)"
    result["notices"] = []
    result["isolation"] = isolation(pre, post, procs, crashes, result["notices"])
    result["cleanup"] = cleanup(pre, started_iso, procs)
    result["pass"] = bool(result["verify"]["ok"]) and not result["isolation"]
    (base.with_suffix(".json")).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


def main() -> int:
    name = sys.argv[1]
    times = int(sys.argv[sys.argv.index("--times") + 1]) if "--times" in sys.argv else 1
    passed = 0
    for i in range(1, times + 1):
        r = run_once(name, i)
        if r.get("skipped"):
            print(f"[{name} #{i}] 건너뜀: {r['skipped']}")
            return 2
        status = [f"{s['id']}:{s['status']}" for s in r["steps"]]
        print(
            f"[{name} #{i}] {'PASS' if r['pass'] else 'FAIL'}"
            f"{' (재생성 ' + str(r['regenerations']) + '회 후)' if r.get('regenerations') else ''}"
            f" 스텝={status} "
            f"판정={r['verify']} 격리={r['isolation'] or '이상 없음'} 정리={r['cleanup']}"
            f"{' 참고=' + str(r['notices']) if r.get('notices') else ''}",
            flush=True,
        )
        if not r["pass"]:
            for s in r["steps"]:
                res = s["result"] or {}
                print(f"  --- step {s['id']} {s['status']}: {s['request']}")
                print("  " + (s["code"] or "").replace("\n", "\n  ")[-1500:])
                print(f"  출력: {(res.get('output') or '')[-400:]}")
                print(f"  오류: {(res.get('error') or '')[-700:]}")
            print("  드라이버:", r.get("driver_log", "")[-800:])
            return 1
        passed += 1
    print(f"[{name}] {passed}/{times} 연속 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
