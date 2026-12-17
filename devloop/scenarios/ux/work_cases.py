"""실무 시나리오 2차 — 문서 일괄 생성·송장 PDF·가격 모니터링·환율 누적·메일 초안.

자료는 모두 가짜이고, 메일은 .eml 초안 파일까지만 만든다 (메일 프로그램·발송 없음).
"""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import re

import scenarios as S

W = S.W
PEOPLE = [
    ["이름", "과정", "수료일", "이메일"],
    ["김하나", "엑셀 자동화", "2026-12-01", "hana@example.com"],
    ["이두리", "파이썬 기초", "2026-12-08", "duri@example.com"],
    ["박세찬", "데이터 분석", "2026-12-15", "sechan@example.com"],
]
INVOICES = {  # 파일명: (번호, 거래처, 발행일, 합계) — 파일마다 배치가 다르다
    "a.pdf": ("INV-2026-001", "가나상사", "2026-12-01", 1650000),
    "b.pdf": ("INV-2026-002", "다라물산", "2026-12-05", 385000),
    "c.pdf": ("INV-2026-003", "마바전자", "2026-12-10", 2420000),
}
CHEAP = {"나래 무소음": 18900, "라온 미니": 12400, "아람 슬림": 15900, "차오름 라이트": 9900}
TOP10 = {
    "가온 M1": 25900, "다온 프로": 47500, "마루 게이밍": 69800, "바름 버티컬": 33000,
    "사이 블루투스": 21500, "자람 듀얼": 38700, **CHEAP,
}


def save_xlsx(path, rows) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(path)


def _rows(name: str) -> list:
    import openpyxl

    p = S.WORK / name
    if not p.exists():
        return []
    return [list(r) for r in openpyxl.load_workbook(p).active.iter_rows(values_only=True)]


def _num(v) -> float:
    return float(re.sub(r"[^0-9.]", "", str(v)) or 0)


def _day(v) -> str:
    return str(v or "").split(" ")[0].replace(".", "-").replace("/", "-")


# ── 문서 일괄 생성 ──
def prep_word() -> None:
    from docx import Document

    save_xlsx(S.WORK / "명단.xlsx", PEOPLE)
    d = Document()
    d.add_heading("수료증", 0)
    p = d.add_paragraph("성명: ")
    p.add_run("{{이").bold = True  # 워드에서 고친 글처럼 자리표시가 조각나 있다
    p.add_run("름}}").bold = True
    t = d.add_table(rows=2, cols=2)
    for i, (k, v) in enumerate((("과정", "{{과정}}"), ("수료일", "{{수료일}}"))):
        t.cell(i, 0).text, t.cell(i, 1).text = k, v
    d.add_paragraph("위 사람은 본 과정을 성실히 마쳤으므로 이 증서를 드립니다.")
    d.save(S.WORK / "수료증.docx")


def _person_ok(text: str, person: list) -> bool:
    flat = re.sub(r"\s", "", text)
    return "{{" not in flat and all(re.sub(r"\s", "", v) in flat for v in person[:3])


def check_word():
    import pdfplumber
    from docx import Document

    bad = []
    for person in PEOPLE[1:]:
        p = S.WORK / "수료증" / f"{person[0]}.docx"
        q = p.with_suffix(".pdf")
        if not p.exists() or not q.exists():
            bad.append(f"{person[0]}: docx={p.exists()} pdf={q.exists()}")
            continue
        d = Document(p)
        text = "\n".join([x.text for x in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
        with pdfplumber.open(q) as pdf:
            ptext = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
        if not _person_ok(text, person) or not _person_ok(ptext, person):
            bad.append(f"{person[0]}: docx={text[:120]!r} pdf={ptext[:120]!r}")
    return not bad, f"문제={bad}"


def prep_ppt() -> None:
    from pptx import Presentation

    save_xlsx(S.WORK / "명단.xlsx", PEOPLE)
    pr = Presentation()
    s = pr.slides.add_slide(pr.slide_layouts[0])
    s.shapes.title.text = "{{이름}} 님"
    s.placeholders[1].text = "{{과정}} 과정 수료 ({{수료일}})"
    pr.save(S.WORK / "상장.pptx")


def check_ppt():
    from pptx import Presentation

    p = S.WORK / "상장_전체.pptx"
    if not p.exists():
        return False, "상장_전체.pptx 없음"
    texts = [" ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in Presentation(p).slides]
    ok = len(texts) == 3 and all(_person_ok(t, who) for t, who in zip(texts, PEOPLE[1:]))
    return ok, f"슬라이드={texts}"


# ── 송장 PDF ──
def prep_invoice() -> None:
    import pdfplumber
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("malgun", r"C:\Windows\Fonts\malgun.ttf"))
    d = S.WORK / "송장"
    d.mkdir()
    for i, (name, (no, who, day, total)) in enumerate(INVOICES.items()):
        supply = round(total / 1.1)
        head = [
            [f"송장번호: {no}", f"거래처: {who}", f"발행일: {day}"],
            [f"발행일 {day}    송장번호 {no}", f"공급받는 자 (주)오도    거래처 {who}"],
            [f"거래처 : {who}", f"송장번호 : {no}    발행일 : {day}"],
        ][i]
        lines = ["송 장", *head, f"공급가액 {supply:,}원", f"부가세 {total - supply:,}원", f"합계 {total:,}원"]
        c = canvas.Canvas(str(d / name))
        c.setFont("malgun", 13)
        for k, line in enumerate(lines):
            c.drawString(70, 770 - 30 * k, line)
        c.save()
        with pdfplumber.open(d / name) as pdf:  # 자료 자체가 읽히는지 먼저 확인한다
            text = pdf.pages[0].extract_text()
        assert no in text and who in text and f"{total:,}" in text, text


def check_invoice():
    rows = _rows("송장목록.xlsx")
    got = sorted((str(r[0]), str(r[1]), _day(r[2]), _num(r[3])) for r in rows[1:] if len(r) >= 4 and r[0])
    ok = bool(rows) and rows[0][:4] == ["송장번호", "거래처", "발행일", "합계"]
    return ok and got == sorted((a, b, c, float(t)) for a, b, c, t in INVOICES.values()), f"행={rows}"


# ── 가격·환율 ──
def check_price():
    rows = _rows("가격.xlsx")
    got = {str(r[0]).strip(): _num(r[1]) for r in rows[1:] if r[0]}
    alert = S._read("알림.txt") or ""
    named = {n for n in [*TOP10, "카온 맥스", "타래 베이직"] if n in alert}
    ok = got == {k: float(v) for k, v in TOP10.items()} and named == set(CHEAP)
    return ok, f"가격={got} 알림={alert[:200]!r}"


OLD_RATES = [["날짜", "통화", "환율"], ["2026-12-15", "USD", 1409.3], ["2026-12-15", "JPY", 922.44]]


def check_rates():
    rows = [r[:3] for r in _rows("환율.xlsx") if any(r)]
    today = dt.date.today().isoformat()
    new = sorted((_day(r[0]), str(r[1]), _num(r[2])) for r in rows[3:])
    kept = [[_day(r[0]) if i else r[0], r[1], r[2]] for i, r in enumerate(rows[:3])] == OLD_RATES
    return kept and new == [(today, "JPY", 921.34), (today, "USD", 1412.5)], f"행={rows}"


NEWS = ["수출 석 달 연속 증가", "중소기업 자동화 투자 확대", "환율 안정세 이어져", "물가 상승률 둔화 조짐", "반도체 설비 투자 재개"]


def check_news():
    rows = _rows("뉴스.xlsx")
    got = [[str(c) for c in r if c is not None] for r in rows[1:]]
    ok = len(got) == 5 and all(
        r == [t, f"https://news.example.com/{i}"] for i, (t, r) in enumerate(zip(NEWS, got), 1)
    )
    return ok, f"행={rows}"


def check_live_rate():
    """실제 사이트 — 값이 매일 달라 범위만 본다 (참고용)."""
    text = S._read("usd.txt") or ""
    return 900 < _num(text) < 2500, f"내용={text[:100]!r}"


# ── 메일 초안 ──
def prep_mail() -> None:
    save_xlsx(S.WORK / "명단.xlsx", PEOPLE)
    (S.WORK / "본문.txt").write_text(
        "{이름}님, 안녕하세요.\n{과정} 과정 수료를 축하드립니다.\n수료일: {수료일}\n", encoding="utf-8"
    )


def check_mail():
    files = sorted((S.WORK / "메일").glob("*.eml")) if (S.WORK / "메일").exists() else []
    got = {}
    for f in files:
        m = email.message_from_bytes(f.read_bytes(), policy=email.policy.default)
        body = m.get_body(("plain",))
        got[str(m["To"])] = (str(m["Subject"]), body.get_content() if body else "")
    bad = [
        p[0] for p in PEOPLE[1:]
        if not any(
            p[3] in to and p[0] in subj and "수료 안내" in subj and _person_ok(text, p) and "{" not in text
            for to, (subj, text) in got.items()
        )
    ]
    return len(files) == 3 and not bad, f"문제={bad} 초안={got}"


SCENARIOS = {
    "work_doc_batch": {
        "prep": prep_word,
        "office": True,
        "steps": [
            {
                "say": f"{W}\\명단.xlsx 에 있는 사람마다 {W}\\수료증.docx 의 {{{{이름}}}}, {{{{과정}}}}, "
                f"{{{{수료일}}}} 자리를 채워서 {W}\\수료증 폴더에 '이름.docx' 로 저장해줘"
            },
            {"say": "만든 워드 파일들을 같은 폴더에 PDF 로도 저장해줘"},
        ],
        "check": check_word,
    },
    "work_ppt_batch": {
        "prep": prep_ppt,
        "office": True,
        "steps": [
            {
                "say": f"{W}\\상장.pptx 슬라이드를 {W}\\명단.xlsx 사람 수만큼 복사하고 {{{{이름}}}}, {{{{과정}}}}, "
                f"{{{{수료일}}}} 을 채워서 {W}\\상장_전체.pptx 하나로 만들어줘"
            }
        ],
        "check": check_ppt,
    },
    "work_invoice_pdf": {
        "prep": prep_invoice,
        "steps": [
            {
                "say": f"{W}\\송장 폴더의 PDF 송장에서 송장번호, 거래처, 발행일, 합계를 뽑아서 "
                f"{W}\\송장목록.xlsx 에 정리해줘. 합계는 숫자로 넣어줘"
            }
        ],
        "check": check_invoice,
    },
    "work_price_watch": {
        "fixtures": ["shop.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\shop.html 열어줘"},
            {"say": f"위에서부터 상품 10개의 이름과 판매 가격을 {W}\\가격.xlsx 에 저장해줘"},
            {"say": f"그중 20,000원 이하인 상품만 이름과 가격을 {W}\\알림.txt 에 적어줘"},
        ],
        "check": check_price,
    },
    "work_rate_log": {
        "fixtures": ["rates.html"],
        "prep": lambda: save_xlsx(S.WORK / "환율.xlsx", OLD_RATES),
        "steps": [
            {"say": f"크롬으로 {W}\\rates.html 열어줘"},
            {
                "say": f"USD 랑 JPY 매매기준율을 읽어서 {W}\\환율.xlsx 맨 아래에 오늘 날짜로 이어서 적어줘. "
                "원래 있던 내용은 그대로 둬"
            },
        ],
        "check": check_rates,
    },
    "work_news_log": {
        "fixtures": ["news.html"],
        "steps": [
            {"say": f"크롬으로 {W}\\news.html 열어줘"},
            {"say": f"위에서부터 기사 5개의 제목과 링크를 {W}\\뉴스.xlsx 에 저장해줘"},
        ],
        "check": check_news,
    },
    "work_live_rate": {
        "steps": [
            {"say": f"네이버에서 달러 환율을 검색해서 1달러가 몇 원인지 숫자만 {W}\\usd.txt 에 저장해줘"}
        ],
        "check": check_live_rate,
    },
    "work_mail_draft": {
        "prep": prep_mail,
        "steps": [
            {
                "say": f"{W}\\명단.xlsx 의 사람마다 {W}\\본문.txt 내용을 채워서 메일 초안을 만들어줘. "
                f"제목은 '이름님 수료 안내' 로 하고, 보내지 말고 {W}\\메일 폴더에 .eml 파일로만 저장해줘"
            }
        ],
        "check": check_mail,
    },
}


def _reworded(name: str, *says: str) -> dict:
    """같은 업무를 다른 말로 — 안내가 시나리오 문장에만 맞춰지지 않았는지 본다."""
    sc = SCENARIOS[name]
    return {**sc, "steps": [{**old, "say": say} for old, say in zip(sc["steps"], says, strict=True)]}


SCENARIOS |= {
    "alt_mail_draft": _reworded(
        "work_mail_draft",
        f"수료생한테 보낼 이메일을 미리 써두고 싶어. 받는 사람은 {W}\\명단.xlsx, 내용은 {W}\\본문.txt 야. "
        f"제목은 '홍길동님 수료 안내' 처럼 각자 이름으로. 발송은 내가 할 거니까 {W}\\메일 에 eml 로 저장만 해",
    ),
    "alt_ppt_batch": _reworded(
        "work_ppt_batch",
        f"{W}\\명단.xlsx 사람들 상장 만들어줘. 틀은 {W}\\상장.pptx 이고 한 사람당 한 장씩, "
        f"{W}\\상장_전체.pptx 로 저장",
    ),
    "alt_price_watch": _reworded(
        "work_price_watch",
        f"{W}\\shop.html 을 크롬에서 열어",
        f"맨 위 열 개 제품 이름이랑 실제 파는 값을 엑셀로 정리해서 {W}\\가격.xlsx 로 저장해",
        f"2만원 안 넘는 것만 골라서 이름이랑 가격을 {W}\\알림.txt 로 남겨줘",
    ),
    "alt_rate_log": _reworded(
        "work_rate_log",
        f"{W}\\rates.html 을 크롬에서 열어",
        f"{W}\\환율.xlsx 에 오늘 달러(USD)랑 엔화(JPY) 환율을 새 줄로 기록해줘. 예전 기록은 지우지 마",
    ),
}


def _prep_invoice_again() -> None:
    prep_invoice()
    save_xlsx(S.WORK / "송장목록.xlsx", [["송장번호", "거래처", "발행일", "합계"], ["INV-OLD", "옛날상사", "2026-11-01", 1000]])


# 결과 파일이 이미 있을 때 '정리해줘·저장해줘' 는 이어 쓰기가 아니라 새로 만들기다
SCENARIOS["again_invoice_pdf"] = {**SCENARIOS["work_invoice_pdf"], "prep": _prep_invoice_again}
SCENARIOS["again_news_log"] = {
    **SCENARIOS["work_news_log"],
    "prep": lambda: save_xlsx(S.WORK / "뉴스.xlsx", [["제목", "링크", "날짜"], ["옛 기사", "https://x.example.com/0", "2026-11-01"]]),
}
