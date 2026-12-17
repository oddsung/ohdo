"""전체 점검을 한 번에 — 고친 뒤나 배포 전에 돌린다.

    python devloop/check_all.py                 화면·마우스를 쓰지 않는 것만 (몇 분, 작업 중에도 가능)
    python devloop/check_all.py --screen        + 그림 찾기 (실제 마우스, 1분)
    python devloop/check_all.py --sites         + 실제 사이트 (실제 마우스, AI 사용, 사이트당 4~6분)

운영 DB·관리자 창이 열려 있으면 실제 마우스를 쓰는 시험은 시작하지 않는다.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
NPM, NPX = shutil.which("npm") or "npm", shutil.which("npx") or "npx"
PROTECTED = re.compile(r"PROD|MySQL|관리자|Administrator", re.I)
sys.stdout.reconfigure(encoding="utf-8")


def protected_windows() -> list[str]:
    sys.path.insert(0, str(ROOT / "devloop/scenarios/ux"))
    import run

    return [w["title"] for w in run.windows().values() if PROTECTED.search(w["title"])]


def main() -> int:
    screen = "--screen" in sys.argv or "--sites" in sys.argv
    jobs = [("문법 검사", [PY, "-m", "ruff", "check", "."], ROOT)]
    jobs += [
        (f"단위 테스트 {s}", [PY, "-X", "utf8", "-m", "tests.test_runner", "--suite", s], ROOT)
        for s in ("core", "scenarios", "recording_fixtures")
    ]
    jobs += [
        ("화면 코드 검사", [NPM, "run", "typecheck"], ROOT / "desktop_v3"),
        ("화면 빌드", [NPM, "run", "build"], ROOT / "desktop_v3"),
        ("화면 점검 (설정·세션·단계·그림·내보내기)", [NPX, "tsx", "scenarios/ux/ui_check.mts"], ROOT / "devloop"),
    ]
    ux = "devloop/scenarios/ux/"
    if (ROOT / "dist/ohdo-bridge/ohdo-bridge.exe").exists():
        jobs.append(("빌드된 실행기", [PY, "-X", "utf8", ux + "frozen_check.py"], ROOT))
    if screen:
        jobs.append(("그림 찾기 [마우스]", [PY, "-X", "utf8", ux + "image_check.py"], ROOT))
    if "--sites" in sys.argv:
        jobs += [
            (f"{s} [마우스·AI]", [PY, "-X", "utf8", ux + "pick_run.py", s], ROOT)
            for s in ("site_shop", "site_books", "site_wiki", "site_python", "site_korea")
        ]
    bad = 0
    for name, cmd, cwd in jobs:
        if "[마우스" in name and (found := protected_windows()):
            print(f"멈춤  {name} — 먼저 닫아 주세요: {found}")
            bad += 1
            break
        began = time.time()
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = r.returncode == 0 and not re.search(r"[1-9]\d* (?:failed|errors)", r.stdout)
        print(f"{'통과' if ok else '실패'}  {name} ({time.time() - began:.0f}초)", flush=True)
        if not ok:
            bad += 1
            lines = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()]
            key = [ln for ln in lines if re.search(r"FAIL|fail|error|오류|실패", ln)]
            print("\n".join("        " + ln[:240] for ln in (key or lines)[-8:]))
    print(f"\n{bad}건을 확인하세요" if bad else "\n모두 통과")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
