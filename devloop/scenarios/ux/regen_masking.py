"""실패한 스텝 재생성 — 실행 결과를 가린 경우와 가리지 않은 경우의 성공률 비교 (실제 AI 호출, 화면 사용 없음).

    .venv/Scripts/python.exe -X utf8 devloop/scenarios/ux/regen_masking.py [반복 수]

자료는 모두 가짜. 앱과 같은 프롬프트·재생성 경로를 쓰되 세션은 임시 폴더에 둔다.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import openpyxl  # noqa: E402

from api_server.routes.steps import failure_context  # noqa: E402
from core.app_service import AppService, PromptBuilder  # noqa: E402
from core.automation_shim import AUTOMATION_HELPERS_SRC  # noqa: E402
from core.session_manager import Step  # noqa: E402

ROWS = [["거래일", "물건", "개수", "매출액"], ["2026-12-01", "노트북", 3, 4500000], ["2026-12-02", "키보드", 10, 300000]]
OPEN = (
    "from selenium import webdriver\nfrom selenium.webdriver.chrome.options import Options\n"
    "options = Options()\noptions.add_argument('--headless=new')\n"
    "driver = webdriver.Chrome(options=options)\ndriver.get(r'{page}')\nprint('페이지 열림')"
)


def xlsx(path: Path, rows, sheet="Sheet", first=None) -> None:
    path.parent.mkdir(exist_ok=True)
    wb = openpyxl.Workbook()
    if first:
        wb.active.title = first
        wb.create_sheet(sheet)
    else:
        wb.active.title = sheet
    for r in rows:
        wb[sheet].append(r)
    wb.save(path)


# 이름: (준비, 첫 스텝 페이지, 요청, 실패하는 코드, 결과 파일에 있어야 할 글자)
def cases(d: Path) -> dict:
    out = d / "결과.txt"
    return {
        "엑셀 열 이름이 다름": (
            lambda: xlsx(d / "지점" / "서울.xlsx", ROWS),
            "",
            f"{d}\\지점 안의 엑셀을 모두 읽어서 판매 금액 합계를 {out} 에 적어줘",
            f"import glob\nimport pandas as pd\nrows = pd.concat([pd.read_excel(f) for f in glob.glob(r'{d}\\지점\\*.xlsx')])\n"
            f"print(rows.to_string())\ntotal = rows['판매금액'].sum()\nopen(r'{out}', 'w', encoding='utf-8').write(str(total))",
            ["4800000"],
        ),
        "자료가 다른 시트에 있음": (
            lambda: xlsx(d / "실적" / "12월.xlsx", ROWS, "상세내역", first="표지"),
            "",
            f"{d}\\실적 안의 엑셀에서 물건별 매출액을 {out} 에 한 줄씩 적어줘",
            f"import glob\nimport openpyxl\nwb = openpyxl.load_workbook(glob.glob(r'{d}\\실적\\*.xlsx')[0])\n"
            "print('시트:', wb.sheetnames)\nws = wb['Sheet1']\nprint(ws.max_row)",
            ["노트북", "4500000", "키보드", "300000"],
        ),
        "화면의 이름이 다름": (
            lambda: (d / "a.html").write_text(
                "<meta charset=utf-8><h1>주문서</h1><p>받는 분: 김하나</p>"
                "<table><tr><td>결제 예정액</td><td>37,500원</td></tr></table>", encoding="utf-8"),
            "a.html",
            f"이 화면에서 주문 금액을 읽어서 {out} 에 숫자만 적어줘",
            "from selenium.webdriver.common.by import By\nprint(driver.find_element(By.TAG_NAME, 'body').text)\n"
            "amount = labeled_value(driver, '주문 금액', number=True)\n"
            f"open(r'{out}', 'w', encoding='utf-8').write(str(amount))",
            ["37"],
        ),
        "입력칸 이름이 다름": (
            lambda: (d / "b.html").write_text(
                "<meta charset=utf-8><label>성함 <input id=x1></label><label>휴대폰 번호 <input id=x2></label>"
                "<button onclick=\"document.title=x1.value+'/'+x2.value\">저장</button>", encoding="utf-8"),
            "b.html",
            f"화면에 이름 '김하나', 전화번호 '02-111-2222' 를 넣고 저장을 누른 다음 페이지 제목을 {out} 에 적어줘",
            "fill_form(driver, {'이름': '김하나', '전화번호': '02-111-2222'})",
            ["김하나/02-111-2222"],
        ),
    }


def raw_context(step) -> str:
    """가리기 전의 실패 내용 (비교용)."""
    r = step["execution_result"]
    return (
        "이 스텝의 이전 코드가 실행 중 실패했습니다. 아래 실행 결과를 근거로 고치세요.\n\n"
        f"[이전 코드]\n{step['step_code']}\n\n[오류]\n{r['error'][-2000:]}"
    )


async def attempt(service, name: str, masked: bool) -> str:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d = Path(tmp)
        prep, page, request, bad, want = cases(d)[name]
        prep()
        kernel = service.create_kernel()
        kernel.start()
        try:
            kernel.execute_block(AUTOMATION_HELPERS_SRC, timeout=60)
            session = service.create_session(f"regen {name}", "auto")
            sid = session.session_id
            if page:
                code = OPEN.format(page=(d / page).as_uri())
                assert kernel.execute_block(code, timeout=90).success, "브라우저 준비 실패"
                service.add_step(sid, Step(status="completed", user_request="페이지 열어줘", step_code=code, generated_code=code))
            service.add_step(sid, Step(status="pending", user_request=request, step_code=bad, generated_code=bad))
            for n in (1, 2):
                step = service.get_session(sid).steps[-1]
                if n == 1:
                    result = kernel.execute_block(step["step_code"], timeout=90)
                    assert not result.success, "처음 코드는 실패해야 한다"
                step["execution_result"] = {"success": False, "output": "", "error": result.error}
                context = failure_context(step, request) if masked else raw_context(step)
                new, resp = await service.generate_step(
                    session=service.get_session(sid), user_request=request, prompt_builder=service.prompt_builder,
                    replaces_step_id=step["step_id"], error_context=context,
                )
                if new is None:
                    return f"생성 실패: {resp.error}"
                imports = "\n".join(new.step_imports or [])
                result = kernel.execute_block(imports + "\n" + new.step_code, timeout=120)
                if result.success:
                    out = d / "결과.txt"
                    got = out.read_text(encoding="utf-8-sig") if out.exists() else "(파일 없음)"
                    ok = all(w in got.replace(",", "") for w in want)
                    return f"{n}회째 성공" if ok else f"틀린 결과로 완료: {got[:80]!r}"
            return f"2회 모두 실패: {(result.error or '')[-200:]}"
        finally:
            kernel.execute_block("globals().get('driver') and driver.quit()", timeout=30)
            kernel.stop()


async def main(times: int) -> None:
    settings = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8"))
    settings["ai"]["engine"] = "openai_compat"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        service = AppService.create_default(data_dir=data, settings=settings)
        service.set_prompt_builder(
            PromptBuilder(json.loads((ROOT / "config" / "prompts.json").read_text(encoding="utf-8")))
        )
        for name in cases(Path("x")):
            for masked in (False, True):
                got = [await attempt(service, name, masked) for _ in range(times)]
                print(f"{name} | {'가림' if masked else '그대로'} | {got}", flush=True)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 3))
