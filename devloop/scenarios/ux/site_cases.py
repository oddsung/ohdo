"""실제 인터넷 사이트 시나리오 — 클릭으로 고르기 + 말로 시키기, 각 12단계 이상.

로그인이 필요하거나 실제로 주문·등록되는 사이트는 쓰지 않는다. saucedemo(테스트용 쇼핑몰, 계정이
화면에 공개돼 있음)와 books.toscrape(연습용 서점)는 자동화 연습용으로 운영되는 사이트다.
정답은 판정할 때 사이트에서 다시 읽어 비교한다 — 앱이 '완료' 라고 해도 값이 다르면 실패다.
"""

from __future__ import annotations

import re
import time
import urllib.parse
import urllib.request

import scenarios as S

W = S.W
SHOP, BOOKS, NAVER, WIKI = "Swag Labs", "Books to Scrape", "Npay 증권", "위키백과|Wikipedia"


def _p(window: str, key: str, say: str = "클릭해줘") -> dict:
    return {"pick": {"window": window, "key": key, "via": []}, "say": say, "run1": True}


def _say(text: str) -> dict:
    return {"say": text, "run1": True}


# ── 결과 파일 읽기 ───────────────────────────────────────────────────────────


def _cells(name: str) -> "list[list[str]]":
    """엑셀의 모든 시트를 글자로 (없으면 빈 목록)."""
    import openpyxl

    p = S.WORK / name
    if not p.exists():
        return []
    wb = openpyxl.load_workbook(p, data_only=True)
    return [
        [str(c) if c is not None else "" for c in r]
        for ws in wb.worksheets
        for r in ws.iter_rows(values_only=True)
        if any(c is not None for c in r)
    ]


def _nums(row: list) -> list:
    out = []
    for c in row:
        for m in re.findall(r"-?\d[\d,]*\.?\d*", c):
            try:
                out.append(float(m.replace(",", "")))
            except ValueError:
                pass
    return out


def _pairs_missing(rows: list, want: dict, tol: float = 0.0) -> list:
    """{이름: 숫자} 가 같은 줄에 있는지. tol: 시세처럼 움직이는 값의 허용 비율."""
    bad = []
    for name, value in want.items():
        hit = [r for r in rows if any(c.strip() == name for c in r)]
        if not any(abs(n - value) <= max(0.005, value * tol) for r in hit for n in _nums(r)):
            bad.append(f"{name}={value}" + (f" (실제 {hit[0]})" if hit else " (없음)"))
    return bad


def _result(problems: list, ok_note: str) -> "tuple[bool, str]":
    return not problems, " / ".join(problems)[:900] if problems else ok_note


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 — 고정된 https 주소
        return r.read().decode("utf-8")


def _page_text(url: str) -> str:
    """자바스크립트로 그리는 화면의 글자 (보이지 않는 크롬)."""
    from selenium import webdriver
    from selenium.webdriver.common.by import By

    o = webdriver.ChromeOptions()
    o.add_argument("--headless=new")
    o.add_argument("--window-size=1400,1000")
    d = webdriver.Chrome(options=o)
    try:
        d.get(url)
        time.sleep(5)
        return d.find_element(By.TAG_NAME, "body").text
    finally:
        d.quit()


# ── 쇼핑몰: 로그인 → 정렬 → 목록 저장 → 장바구니 → 주문 → 합계 ──────────────


def check_shop():
    bad = []
    want = {
        "Sauce Labs Onesie": 7.99,
        "Sauce Labs Bike Light": 9.99,
        "Sauce Labs Bolt T-Shirt": 15.99,
        "Test.allTheThings() T-Shirt (Red)": 15.99,
        "Sauce Labs Backpack": 29.99,
        "Sauce Labs Fleece Jacket": 49.99,
    }
    rows = _cells("상품.xlsx")
    bad += _pairs_missing(rows, want)
    prices = [v for r in rows for v in _nums(r[1:]) if v in want.values()]
    if prices != sorted(prices):
        bad.append(f"가격 낮은 순이 아님 {prices}")
    if len([r for r in rows if _nums(r[1:])]) != 6:
        bad.append(f"상품 6줄이 아님: {len(rows)}줄")
    total = S._read("합계.txt") or ""
    if "19.42" not in total:  # 7.99 + 9.99 + 세금 1.44
        bad.append(f"합계={total[:120]!r} 기대 19.42")
    done = S._read("완료.txt") or ""
    if "Thank you for your order" not in done:
        bad.append(f"완료 문구={done[:120]!r}")
    return _result(bad, "상품 6개·낮은 가격순·합계 19.42·완료 문구 일치")


# ── 서점: 분류 이동 → 목록 → 상세 → 여러 페이지 → 요약 ──────────────────────

BASE = "https://books.toscrape.com/catalogue/"


def _books(category: str) -> dict:
    """분류의 모든 페이지에서 {제목: 가격}."""
    from lxml import html

    out, page = {}, "index.html"
    while page:
        doc = html.fromstring(_get(f"{BASE}category/books/{category}/{page}"))
        for a in doc.xpath("//article[contains(@class,'product_pod')]"):
            price = a.xpath(".//*[contains(@class,'price_color')]")[0].text_content()
            out[a.xpath(".//h3/a")[0].get("title")] = float(re.search(r"[\d.]+", price).group())
        nxt = doc.xpath("//li[@class='next']/a")
        page = nxt[0].get("href") if nxt else ""
    return out


def check_books():
    bad = []
    travel, mystery = _books("travel_2"), _books("mystery_3")
    for name, want in (("여행.xlsx", travel), ("미스터리.xlsx", mystery)):
        rows = _cells(name)
        miss = _pairs_missing(rows, want)
        if miss:
            bad.append(f"{name}: {len(miss)}/{len(want)}권 틀림 예) {miss[0]}")
        n = len([r for r in rows if _nums(r[1:])])
        if n != len(want):
            bad.append(f"{name}: {n}줄 (기대 {len(want)})")
    info = S._read("책정보.txt") or ""
    for w in ("a22124811bfa8350", "45.17", "19"):
        if w not in info:
            bad.append(f"책정보.txt 에 {w} 없음: {info[:160]!r}")
    summary = S._read("요약.txt") or ""
    nums = _nums([summary])
    for label, books in (("여행", travel), ("미스터리", mystery)):
        avg = sum(books.values()) / len(books)
        if len(books) not in nums or not any(abs(n - avg) < 0.011 for n in nums):
            bad.append(f"요약 {label}: 기대 {len(books)}권 평균 {avg:.2f}, 실제 {summary[:200]!r}")
        if min(books, key=books.get) not in summary:
            bad.append(f"요약 {label}: 가장 싼 책 {min(books, key=books.get)!r} 없음")
    return _result(bad, f"여행 {len(travel)}권·미스터리 {len(mystery)}권·책 정보·요약 일치")


# ── 네이버 증권: 환율 → 유가 → 시가총액 순위 → 뉴스 ─────────────────────────


def check_naver():
    bad = []
    market = _page_text("https://stock.naver.com/market/marketindex")

    def price(label: str) -> "float | None":
        m = re.search(re.escape(label) + r"\n(?:[^\n]*(?:지연|실시간|USD/\w+)[^\n]*\n)?([\d,]+\.\d+)", market)
        return float(m.group(1).replace(",", "")) if m else None  # 저녁에는 로그인해야 보이는 시세가 있다

    rows = _cells("환율.xlsx")
    for code, label in (("USD", "미국 USD"), ("EUR", "유럽 EUR"), ("JPY", "일본 JPY"), ("CNY", "중국 CNY")):
        want = price(label)
        if want is None:
            bad.append(f"기준 {label} 을 읽지 못함")
            continue
        names = {"USD": ("미국", "달러"), "EUR": ("유럽", "유로"), "JPY": ("일본", "엔"), "CNY": ("중국", "위안")}[code]
        hit = [r for r in rows if code in " ".join(r).upper() or any(n in " ".join(r) for n in names)]
        if not any(abs(n - want) <= want * 0.02 for r in hit for n in _nums(r)):
            bad.append(f"환율 {label}: 기대 약 {want}, 실제 {hit[:1]}")
    oil = S._read("유가.txt") or ""
    wti = price("WTI")
    if wti is None:  # 사이트가 값을 가렸으면 앱도 값을 지어내지 않아야 한다
        if oil.strip():
            bad.append(f"유가: 사이트에 값이 없는데 {oil[:120]!r} 를 저장함")
    elif not any(abs(n - wti) <= wti * 0.03 for n in _nums([oil])):
        bad.append(f"유가: 기대 약 {wti}, 실제 {oil[:120]!r}")

    rank = _page_text("https://stock.naver.com/market/stock/kr/stocklist/capitalization")
    top = re.findall(r"\n(\d{1,2})\n([^\n]+)\n([\d,]+)\n[\d,]+\n\([+-]?[\d.]+%\)", rank)[:10]
    want = {n: float(p.replace(",", "")) for _, n, p in top}
    rows = _cells("시가총액.xlsx")
    if len(want) != 10:
        bad.append(f"기준 순위를 읽지 못함 {len(want)}")
    miss = _pairs_missing(rows, want, tol=0.03)
    if len(miss) > 1:  # 장중에 10·11위가 바뀔 수 있다
        bad.append(f"시가총액 {len(miss)}/10 틀림: {miss[:2]}")
    n = len([r for r in rows if _nums(r)])
    if n not in (10, 11):
        bad.append(f"시가총액 {n}줄 (기대 10)")

    news = [x.strip(" -·\t") for x in (S._read("뉴스.txt") or "").splitlines() if x.strip()]
    page = re.sub(r"\s+", "", _page_text("https://stock.naver.com/news"))
    body = [re.sub(r"^\d+[.)]\s*", "", x) for x in news]
    real = [x for x in body if re.sub(r"\s+", "", x) in page]
    if len(body) != 5 or len(real) < 4:
        bad.append(f"뉴스 제목 {len(real)}/{len(body)} 가 사이트에 있음: {news[:6]}")
    return _result(bad, f"환율 4종·WTI·시가총액 10위·뉴스 {len(real)}/5 일치")


# ── 위키백과: 검색 → 문서 → 정보 표 → 링크 이동 → 뒤로 → 다른 언어 ──────────


def check_wiki():
    from lxml import html

    def page(lang: str, title: str):
        url = f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title)}"
        doc = html.fromstring(_get(url))
        rows = {}
        for tr in doc.xpath("//*[contains(@class,'infobox')]//tr"):
            th, td = tr.xpath("./th"), tr.xpath("./td")
            if th and td:
                for sup in td[0].xpath(".//sup"):
                    if re.fullmatch(r"\[\d+\]", sup.text_content().strip()):
                        sup.drop_tree()
                rows[th[0].text_content().strip()] = td[0].text_content().strip()
        return doc, rows

    bad = []
    _, jeju = page("ko", "제주특별자치도")
    _, halla = page("ko", "한라산")
    text = " ".join(" ".join(r) for r in _cells("제주.xlsx")).replace(",", "")
    for label, src in (("면적", jeju), ("인구", jeju), ("고도", halla)):
        value = next((v for k, v in src.items() if k.startswith(label)), "")
        m = re.search(r"\d[\d,]*\.?\d*", value)
        if not m:
            bad.append(f"기준 {label} 을 읽지 못함")
        elif m.group().replace(",", "").split(".")[0] not in text:
            bad.append(f"{label}: 기대 {m.group()}, 실제 {text[:200]!r}")
    first = S._read("제주소개.txt") or ""
    if not ("제주" in first and "대한민국" in first and len(first) > 60):
        bad.append(f"첫 문단={first[:120]!r}")
    en = S._read("영어.txt") or ""
    if "Jeju" not in en or len(en) < 60:
        bad.append(f"영어 첫 문단={en[:120]!r}")
    return _result(bad, "면적·인구·높이·한국어/영어 첫 문단 일치")


# ── 맞춰 본 적 없는 사이트(site_korea): 결과를 보고 제품을 고쳤으면 다음에는 새 사이트를 고른다 ──
# site_python 은 2026-12-17 에 그렇게 쓰였고 지금은 회귀 확인용이다.


def check_korea():
    from selenium import webdriver
    from selenium.webdriver.common.by import By

    def squash(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip()

    def listed(d):
        rows = []
        for li in d.find_elements(By.XPATH, "//li[a[contains(@href,'pressReleaseView')]]"):
            spans = li.find_elements(By.CSS_SELECTOR, ".source span")
            if len(spans) >= 2:
                title = li.find_element(By.CSS_SELECTOR, "strong").text
                rows.append([squash(title), spans[0].text.strip(), spans[1].text.strip()])
        return rows

    o = webdriver.ChromeOptions()
    o.add_argument("--headless=new")
    o.add_argument("--window-size=1400,1000")
    d = webdriver.Chrome(options=o)
    try:
        d.get("https://www.korea.kr/main.do")
        time.sleep(4)
        main = squash(d.find_element(By.TAG_NAME, "body").text)
        d.get("https://www.korea.kr/briefing/pressReleaseList.do")
        time.sleep(3)
        latest = listed(d)
        box = d.find_element(By.ID, "srchKeyword")
        box.send_keys("예산\n")
        time.sleep(4)
        hits = listed(d)
        count = re.search(r"총\s*([\d,]+)\s*건", d.find_element(By.TAG_NAME, "body").text).group(1)
    finally:
        d.quit()

    def lines(name):
        return [squash(re.sub(r"^\d+(?:위|[.)])\s*", "", x)) for x in (S._read(name) or "").splitlines() if x.strip()]

    bad = []
    # 채점은 실행 몇 분 뒤라 새 글이 끼어들 수 있다 — 순위·최신 글은 대부분 일치하면 맞는 것으로 본다
    top = lines("인기.txt")
    if len(top) != 5 or sum(x in main for x in top) < 4:
        bad.append(f"인기뉴스: {top[:5]}")
    rows = [[squash(c) for c in r] for r in _cells("보도자료.xlsx")]
    # 부처별 시트도 함께 읽히므로 날짜가 든 줄만 목록으로 본다
    data = [r for r in rows if any(re.search(r"\d{4}[.-]\d{1,2}[.-]\d{1,2}", c) for c in r)]
    good = [r for r in data if any(w[0] in r and w[2] in r for w in latest)]
    if len(data) != 10 or len(good) < 7:
        bad.append(f"보도자료: {len(data)}줄 중 {len(good)}줄 일치, 예) {data[:1]} 기대 {latest[:1]}")
    tally: dict = {}
    for r in data:
        who = next((c for c in r if any(c == w[2] for w in latest)), "")
        tally[who] = tally.get(who, 0) + 1
    tables = [r for r in rows if r not in data]
    miss = [f"{k}={n}" for k, n in tally.items() if k and not any(k in r and str(n) in r for r in tables)]
    if miss or not tally:
        bad.append(f"부처별 건수 틀림: {miss} 실제 {tables[:6]}")
    got = _nums([S._read("건수.txt") or ""])
    want = float(count.replace(",", ""))
    if not any(abs(n - want) <= 5 for n in got):
        bad.append(f"건수: 기대 {count}, 실제 {(S._read('건수.txt') or '')[:80]!r}")
    found = lines("검색.txt")
    if len(found) != 5 or sum(any(x == h[0] for h in hits) for x in found) < 4:
        bad.append(f"검색 제목: {found[:5]} 기대 {[h[0] for h in hits[:5]]}")
    detail = squash(S._read("상세.txt") or "")
    if not any(h[0] in detail and h[2] in detail for h in hits[:3]):
        bad.append(f"상세: {detail[:200]!r} 기대 {hits[:1]}")
    return _result(bad, f"인기 5·보도자료 10·부처별·검색 {count}건·검색 제목 5·상세 일치")




def check_python():
    from lxml import html

    def squash(s: str) -> str:
        return re.sub(r"[\s\u00b6]+", " ", s).strip()

    bad = []
    home = html.fromstring(_get("https://www.python.org/"))
    news = [squash(a.text_content()) for a in home.xpath("//div[contains(@class,'blog-widget')]//li/a")]
    found = html.fromstring(_get("https://www.python.org/search/?q=csv"))
    hits = [squash(a.text_content()) for a in found.xpath("//ul[contains(@class,'list-recent-events')]//h3")][:5]
    for name, want in (("소식.txt", news[:5]), ("검색.txt", hits)):
        got = [squash(re.sub(r"^\d+[.)]\s*", "", x)) for x in (S._read(name) or "").splitlines() if x.strip()]
        if not want or got != want:
            bad.append(f"{name}: 실제 {got[:5]} 기대 {want}")
    doc = html.fromstring(_get("https://docs.python.org/3/library/struct.html"))
    for name, at in (("정렬표.xlsx", 0), ("형식표.xlsx", 1)):
        rows = _cells(name)
        table = doc.xpath("//table[.//th]")[at]
        want = [[squash(c.text_content()) for c in tr.xpath("./td")] for tr in table.xpath(".//tbody/tr")]
        # 첫 세 열이 같은 줄에 순서대로 있어야 한다
        miss = [w for w in want if not any([squash(c) for c in r[:3]] == w[:3] for r in rows)]
        if miss or len(rows) != len(want) + 1:
            bad.append(f"{name}: {len(miss)}/{len(want)}줄 틀림, 저장 {len(rows)}줄, 예) {miss[:1]} 실제 {rows[:2]}")
    if "Comma Separated Values" not in (S._read("csv설명.txt") or ""):
        bad.append(f"csv설명={(S._read('csv설명.txt') or '')[:150]!r}")
    return _result(bad, "소식 5·검색 5·표 2개·설명 일치")

# ── 맞춰 본 적 없는 사이트 2 (site_quotes, 2026-12-18): 화면 구조 알려 주기를 설치본으로 볼 때 처음 썼다 ──
# quotes.toscrape.com 은 자동화 연습용으로 운영되는 사이트다.


def check_quotes():
    from lxml import html

    def squash(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip().strip("“”\"")

    def quotes(url: str) -> list:
        page = html.fromstring(_get(url))
        return [
            [
                squash(q.xpath("string(.//span[@class='text'])")),
                squash(q.xpath("string(.//small[@class='author'])")),
                [squash(t.text_content()) for t in q.xpath(".//a[@class='tag']")],
                q.xpath(".//a[contains(@href,'/author/')]/@href")[0],
            ]
            for q in page.xpath("//div[@class='quote']")
        ]

    bad = []
    home, love = quotes("https://quotes.toscrape.com/"), quotes("https://quotes.toscrape.com/tag/love/")
    rows = [" ".join(squash(c) for c in r) for r in _cells("명언.xlsx")]
    hit = [q for q in home[:5] if any(q[0] in r and q[1] in r for r in rows)]
    if len(hit) != 5 or not 5 <= len(rows) <= 6:
        bad.append(f"명언: 5개 중 {len(hit)}개 일치, 저장 {len(rows)}줄, 예) {rows[:2]}")
    who = html.fromstring(_get("https://quotes.toscrape.com" + home[0][3]))
    want = [squash(who.xpath(f"string(//*[@class='{c}'])")) for c in ("author-title", "author-born-date")]
    place = re.sub(r"^in\s+", "", squash(who.xpath("string(//*[@class='author-born-location'])")))
    got = squash(S._read("작가.txt") or "")
    miss = [w for w in (*want, place) if w not in got]
    if miss or len(got) > 300:
        bad.append(f"작가: 빠진 값 {miss}, 저장 {got[:200]!r}")
    count = _nums([S._read("개수.txt") or ""])
    if len(love) not in count:
        bad.append(f"개수: 기대 {len(love)}, 실제 {(S._read('개수.txt') or '')[:80]!r}")
    tags = squash(S._read("태그.txt") or "")
    lost = [t for t in (love[0][1], *love[0][2]) if t not in tags]
    extra = [t for q in love[1:] for t in q[2] if t not in love[0][2] and re.search(rf"\b{re.escape(t)}\b", tags)]
    if lost or extra:
        bad.append(f"태그: 빠짐 {lost}, 다른 명언의 태그 {extra[:4]}, 저장 {tags[:200]!r}")
    return _result(bad, f"명언 5·작가·사랑 명언 {len(love)}개·첫 명언 태그 일치")


PY, DOCS = "Welcome to Python.org", r"^Python [\d.]+ documentation"
KR = "대한민국 정책브리핑"
QUOTES = "Quotes to Scrape"
# 사람이 보면 아는 부처 이름 (값 확인에서 눈 역할)
DEPT = (
    r"(외교|법무|국방|통일|국토교통|보건복지|고용노동|교육|환경|행정안전|문화체육관광|농림축산식품|해양수산|산업통상|중소벤처기업"
    r"|재정경제|기획재정|기후에너지환경|과학기술정보통신|성평등가족|국가보훈)부|(법제|식품의약품안전|인사혁신|기획예산|국가데이터|지식재산)처"
    # 화면 쪽(JS)에서도 쓰이는 식이다 — JS 의 \w 는 한글을 못 읽으므로 [가-힣] 로 적는다
    r"|[가-힣]+(청|위원회)$|국무조정실"
)
SCENARIOS = {
    "site_korea": {
        "steps": [
            _say("크롬으로 https://www.korea.kr 열어줘"),
            _say(f"실시간 인기뉴스 제목을 위에서부터 5개 {W}\\인기.txt 에 한 줄에 하나씩 저장해줘"),
            _say("https://www.korea.kr/briefing/pressReleaseList.do 로 이동해줘"),
            {**_say(f"보도자료 목록에서 제목, 날짜, 부처를 위에서부터 10개 {W}\\보도자료.xlsx 에 저장해줘"), "look": {"column": "부처", "must": DEPT, "note": "부처 칸에 부처 이름이 아닌 낱말이 들어갔어요"}},
            _p(KR, "srchKeyword", "여기에 예산 입력해줘"),
            _p(KR, "name:검색|Button"),
            _say(f"검색 결과가 모두 몇 건인지 {W}\\건수.txt 에 저장해줘"),
            _say(f"검색된 보도자료 제목을 위에서부터 5개 {W}\\검색.txt 에 한 줄에 하나씩 저장해줘"),
            _say("목록의 첫 번째 보도자료를 열어줘"),
            {**_say(f"이 보도자료의 제목, 부처, 날짜를 {W}\\상세.txt 에 저장해줘"), "look": {"must": DEPT, "never": "바로가기", "note": "부처가 틀렸어요. 이 보도자료를 낸 부처 이름이어야 해요"}},
            _say("이전 페이지로 돌아가줘"),
            _say(f"{W}\\보도자료.xlsx 에 부처별로 몇 건인지 세어서 '부처별' 시트로 추가해줘"),
        ],
        "check": check_korea,
    },
    "site_quotes": {
        "steps": [
            _say("크롬으로 https://quotes.toscrape.com 열어줘"),
            _say(f"명언과 그 명언을 말한 사람을 위에서부터 5개 {W}\\명언.xlsx 에 저장해줘"),
            _p(QUOTES, "name:(about)|Hyperlink"),
            {**_say(f"이 사람의 이름, 태어난 날짜, 태어난 곳을 {W}\\작가.txt 에 저장해줘"), "look": {"must": r"\d{4}", "note": "태어난 날짜가 없어요"}},
            _say("이전 페이지로 돌아가줘"),
            _p(QUOTES, "name:love|Hyperlink"),
            _say(f"이 화면에 명언이 모두 몇 개 있는지 {W}\\개수.txt 에 저장해줘"),
            _say(f"첫 번째 명언을 말한 사람과 그 명언에 붙은 태그들을 {W}\\태그.txt 에 저장해줘"),
        ],
        "check": check_quotes,
    },
    "site_python": {
        "steps": [
            _say("크롬으로 https://www.python.org 열어줘"),
            _say(f"Latest News 에 있는 글 제목 5개를 {W}\\소식.txt 에 한 줄에 하나씩 저장해줘"),
            _p(PY, "id-search-field", "여기에 csv 입력해줘"),
            _p(PY, "submit"),
            _say(f"검색 결과 제목을 위에서부터 5개 {W}\\검색.txt 에 한 줄에 하나씩 저장해줘"),
            _say("https://docs.python.org/3/library/struct.html 로 이동해줘"),
            _say(f"첫 번째 표에서 Character, Byte order, Size 를 전부 {W}\\정렬표.xlsx 에 저장해줘"),
            _say(f"그 아래 Format 표에서 Format, C Type, Python type 도 전부 {W}\\형식표.xlsx 에 저장해줘"),
            _say("https://docs.python.org/3/ 로 이동해줘"),
            _p(DOCS, "name:Library reference|Hyperlink"),
            _say("csv 모듈 설명 페이지로 들어가줘"),
            _say(f"Source code 줄 다음에 나오는 첫 설명 문단을 {W}\\csv설명.txt 에 저장해줘"),
        ],
        "check": check_python,
    },
    "site_shop": {
        "steps": [
            _say("크롬으로 https://www.saucedemo.com 열어줘"),
            _p(SHOP, "user-name", "여기에 standard_user 입력해줘"),
            _p(SHOP, "password", "여기에 secret_sauce 입력해줘"),
            _p(SHOP, "login-button"),
            _p(SHOP, "name:Sort products|ComboBox", "가격 낮은 순으로 바꿔줘"),
            _say(f"화면에 있는 상품 이름과 가격을 전부 {W}\\상품.xlsx 에 저장해줘"),
            _p(SHOP, "add-to-cart-sauce-labs-onesie"),
            _p(SHOP, "add-to-cart-sauce-labs-bike-light"),
            _p(SHOP, "name:Cart, 2 items|Button"),
            _p(SHOP, "checkout"),
            _say("First Name 에 길동, Last Name 에 홍, Zip 에 04524 입력해줘"),
            _p(SHOP, "continue"),
            _say(f"세금까지 포함된 최종 합계 금액을 {W}\\합계.txt 에 저장해줘"),
            _p(SHOP, "finish"),
            _say(f"주문 완료 화면에 나온 문구를 {W}\\완료.txt 에 저장해줘"),
        ],
        "check": check_shop,
    },
    "site_books": {
        "steps": [
            _say("크롬으로 https://books.toscrape.com 열어줘"),
            _p(BOOKS, "name:Travel|Hyperlink"),
            _say(f"이 분류에 있는 책 제목과 가격을 전부 {W}\\여행.xlsx 에 저장해줘. 제목이 잘린 건 전체 제목으로"),
            _p(BOOKS, "name:It's Only the Himalayas|Hyperlink"),
            _say(f"이 책의 UPC, 가격, 재고 수량을 {W}\\책정보.txt 에 저장해줘"),
            _p(BOOKS, "name:Home|Hyperlink"),
            _p(BOOKS, "name:Mystery|Hyperlink"),
            _say(
                f"여기 책들 제목이랑 가격을 {W}\\미스터리.xlsx 에 저장해줘. 다음 페이지가 있으면 끝까지 넘기면서 "
                "전부. 제목은 잘리지 않은 전체 제목으로"
            ),
            _p(BOOKS, "name:Books to Scrape|Hyperlink"),
            _say(f"{W}\\여행.xlsx 랑 {W}\\미스터리.xlsx 에서 각각 책이 몇 권인지, 평균 가격은 얼마인지 계산해줘"),
            _say("각 파일에서 가장 싼 책도 찾아줘"),
            _say(f"권수, 평균 가격(소수점 둘째 자리까지), 가장 싼 책 제목을 분류별로 정리해서 {W}\\요약.txt 에 저장해줘"),
        ],
        "check": check_books,
    },
    "site_naver": {
        "steps": [
            _say("크롬으로 https://stock.naver.com 열어줘"),
            _p(NAVER, "name:시장지표|Hyperlink"),
            _p(NAVER, "name:환율|Hyperlink"),
            _say(f"미국 달러, 유로, 일본 엔, 중국 위안 환율을 {W}\\환율.xlsx 에 저장해줘"),
            _p(NAVER, "name:에너지|Hyperlink"),
            _say(f"WTI 현재가를 {W}\\유가.txt 에 저장해줘"),
            _p(NAVER, "name:국내|Hyperlink"),
            _p(NAVER, "name:실시간 랭킹|Hyperlink"),
            _say("시가총액 순으로 보여줘"),
            _say(f"1위부터 10위까지 순위, 종목명, 현재가를 {W}\\시가총액.xlsx 에 저장해줘"),
            _p(NAVER, "name:뉴스|Hyperlink"),
            _say(f"많이 본 뉴스 제목 5개를 {W}\\뉴스.txt 에 한 줄에 하나씩 저장해줘"),
        ],
        "check": check_naver,
    },
    "site_wiki": {
        "steps": [
            _say("크롬으로 https://ko.wikipedia.org 열어줘"),
            _p(WIKI, "name:검색|Hyperlink"),
            _say("검색창에 제주특별자치도 입력하고 엔터 쳐줘"),
            _say(f"이 문서의 첫 문단을 {W}\\제주소개.txt 에 저장해줘"),
            _say(f"오른쪽 표에 있는 면적이랑 인구를 {W}\\제주.xlsx 에 항목, 값 두 열로 저장해줘"),
            _p(WIKI, "name:한라산|Hyperlink"),
            _say(f"한라산 높이를 {W}\\제주.xlsx 맨 아래에 한 줄 추가해줘"),
            _say("이전 페이지로 돌아가줘"),
            _p(WIKI, "p-lang-btn-checkbox"),
            _say("영어 문서로 이동해줘"),
            _say(f"영어 문서 첫 문단을 {W}\\영어.txt 에 저장해줘"),
            _say(f"{W}\\제주.xlsx 첫 줄 제목을 굵게 하고 열 너비를 내용에 맞춰줘"),
        ],
        "check": check_wiki,
    },
}
for _sc in SCENARIOS.values():
    _sc["site"] = True
