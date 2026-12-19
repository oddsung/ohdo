# SPDX-License-Identifier: AGPL-3.0-or-later
"""지금 열려 있는 웹 화면의 구조를 AI 에 알려 줄 글로 만든다 — 값은 가린다.

AI 는 화면을 보지 못하고 코드를 짠다. 이름표 없이 놓인 값(기사 상세의 작성 부서 등)은 구조를 모르면 짐작할
수밖에 없고, '틀려요' 로 다시 만들어도 고치지 못했다 (실측 2026-12-17, 정책브리핑).

보내는 것: 태그, 영문 id·class, 반복 횟수, 글자의 모양(<한글 5자>, <날짜>).
보내지 않는 것: 화면의 글자, 주소(URL), 링크, 입력된 값, 그림 설명, 네 자리 이상 숫자가 든 id·class.
"""

from __future__ import annotations

import re

_MARK = "__OHDO_OUTLINE__"
_MAX_CHARS = 4000

_READS = re.compile(
    r"저장|읽|가져|적어|정리|뽑|복사|추출|모아|모으|기록|옮겨|긁|알려|"
    r"\b(?:save|read|extract|copy|collect|get|scrape|write|fetch)\b",
    re.I,
)

_JS = r"""
function shape(t) {
  t = t.replace(/\s+/g, ' ').trim();
  if (!t) return '';
  var colon = /[:：]$/.test(t) ? ' + 쌍점' : '';
  if (/^\D{0,6}\d{4}\s*[.\-\/년]\s*\d{1,2}\s*[.\-\/월]\s*\d{1,2}/.test(t) && t.length < 40) return '<날짜>';
  if (/^[₩$€£¥￥]?\s*[\d,.]+\s*(?:원|달러|円|元|€)$/.test(t) || /^[₩$€£¥￥]\s*[\d,.]+$/.test(t)) return '<금액>';
  if (/^[\d\s,.%+\-:()\/]+$/.test(t)) return '<숫자>';
  if (!/[\p{L}\p{N}]/u.test(t)) return '<기호>';
  return '<' + (/[가-힣]/.test(t) ? '한글 ' : '글자 ') + t.length + '자' + colon + '>';
}
function safe(v) { return /^[A-Za-z_][\w\-]{0,40}$/.test(v) && !/\d{4}/.test(v); }
function name(e) {
  var s = e.tagName.toLowerCase();
  if (e.id && safe(e.id)) s += '#' + e.id;
  Array.from(e.classList).filter(safe).slice(0, 3).forEach(function (c) { s += '.' + c; });
  return s;
}
function shown(e) {
  if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG|LINK|META|BR|HR|OPTION)$/i.test(e.tagName)) return false;
  if (/^(NAV|FOOTER)$/.test(e.tagName)) return false;
  if (e.tagName === 'HEADER' && !e.closest('article,main,[role=main]')) return false;
  var st = getComputedStyle(e);
  return st.display !== 'none' && st.visibility !== 'hidden';
}
function own(e) {
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName)) return '';
  return Array.from(e.childNodes).filter(function (n) { return n.nodeType === 3; })
    .map(function (n) { return shape(n.nodeValue); }).filter(Boolean).slice(0, 3).join(' ');
}
var LIMIT = 220, lines = [];
function walk(e, depth, path) {
  if (lines.length >= LIMIT) return;
  var kids = Array.from(e.children).filter(shown), text = own(e), label = path + name(e);
  var content = /^(IFRAME|INPUT|TEXTAREA|SELECT|BUTTON|IMG)$/.test(e.tagName);
  if (!text && !kids.length && !content) return;
  if (!text && kids.length === 1 && label.length < 120) { walk(kids[0], depth, label + ' > '); return; }
  lines.push('  '.repeat(Math.min(depth, 12)) + label + (text ? ' ' + text : ''));
  var count = {}, used = {};
  kids.forEach(function (k) { var n = name(k); count[n] = (count[n] || 0) + 1; });
  kids.forEach(function (k) {
    var n = name(k), many = count[n] > 3;
    used[n] = (used[n] || 0) + 1;
    if (many && used[n] > 1) return;
    if (many) lines.push('  '.repeat(Math.min(depth + 1, 12)) + '(아래와 같은 ' + n + ' 이 ' + count[n] + '개)');
    walk(k, depth + 1, '');
  });
}
// 본문으로 표시된 곳이 있으면 거기만 — 없으면 전체
var all = Array.from(document.querySelectorAll('main,[role=main],article')).filter(shown);
var top1 = all.filter(function (e) { return !all.some(function (o) { return o !== e && o.contains(e); }); });
var root = top1.length === 1 && top1[0].innerText.trim().length > 100 ? top1[0] : document.body;
if (root) walk(root, 0, '');
return lines;
"""

# 실행기 안에서 돈다. 화면을 바꾸지 않고, 알림창이 떠 있으면 건드리지 않으며(읽기만 해도 닫힌다), 4초 안에 끝낸다.
_COLLECT = f"""
def _ohdo_collect_outline():
    import json, threading
    found = globals().get("driver")
    if not hasattr(found, "execute_script"):
        found = next((v for v in list(globals().values())
                      if hasattr(v, "execute_script") and hasattr(v, "session_id")), None)
    if found is None or not getattr(found, "session_id", None):
        return
    box = []
    def read():
        try:
            from selenium.common.exceptions import NoAlertPresentException
            try:
                found.switch_to.alert
                return
            except NoAlertPresentException:
                pass
            box.append(found.execute_script({_JS!r}))
        except Exception:
            pass
    worker = threading.Thread(target=read, daemon=True)
    worker.start()
    worker.join(4)
    if box:
        print({_MARK!r} + json.dumps(box[0], ensure_ascii=True))
try:
    _ohdo_collect_outline()
finally:
    del _ohdo_collect_outline
"""


def wants_outline(user_request: str, regenerating: bool = False) -> bool:
    """값을 읽는 요청이거나 다시 만드는 요청일 때만 — 나머지는 토큰만 는다."""
    return regenerating or bool(_READS.search(user_request or ""))


def read_outline(kernel) -> str:
    """실행기가 쥔 브라우저의 구조. 브라우저가 없거나 실행 중이거나 읽지 못하면 ''."""
    import json

    if kernel is None or not kernel.is_alive:
        return ""
    result = kernel.execute_if_idle(_COLLECT, timeout=30)
    if result is None or not result.success:
        return ""
    line = next((ln for ln in result.output.splitlines() if ln.startswith(_MARK)), "")
    if not line:
        return ""
    try:
        lines = json.loads(line[len(_MARK):])
    except ValueError:
        return ""
    return format_outline(lines)


def format_outline(lines: list) -> str:
    if not lines:
        return ""
    body, size = [], 0
    for ln in lines:
        size += len(ln) + 1
        if size > _MAX_CHARS:
            body.append("… (아래 생략)")
            break
        body.append(str(ln))
    return (
        "## 지금 브라우저에 열려 있는 화면의 구조 (글자는 가렸습니다: <한글 5자> = 한글이 든 5글자)\n"
        "이 단계가 **지금 열린 화면**을 읽는 것이면 선택자를 짐작하지 말고 아래 구조에서 고르세요. 이름표가 없는 값은 "
        "글자의 모양·길이와 놓인 순서로 판단하고, 읽은 값의 모양이 아래와 다르면 예외를 내세요. 다른 화면으로 이동한 "
        "뒤에 읽는 것이면 이 구조는 맞지 않으니 쓰지 마세요.\n"
        "- 제목·이름만 읽는 목록과 표는 이 구조가 있어도 page_items / page_table 로 읽으세요. 직접 고른 선택자는 "
        "제목의 일부(링크 글자만)를 읽기 쉽습니다. 항목마다 여러 값을 따로 읽어야 할 때만 아래 구조로 선택자를 만들고, "
        "제목은 링크(a)가 아니라 제목 요소 전체의 글자를 읽으세요.\n"
        "- 요청이 '○○ 다음', '○○ 아래' 처럼 글자를 기준으로 위치를 말하면, 구조의 순서로 짐작하지 말고 그 글자를 "
        "화면에서 찾아 기준으로 삼으세요 (아래에는 글자가 가려져 있어 어느 요소가 그 글자인지 알 수 없습니다 — "
        "링크 안인지 굵은 글자 안인지 짐작한 선택자는 틀립니다). 그 글자 다음의 글을 읽을 때는 "
        "`text_after(driver, '그 글자')` 를 쓰세요 (다음 문단·줄의 글자를 돌려줍니다. 여러 줄이면 count=N).\n"
        "- 요청한 내용이 여러 요소에 나뉘어 있으면(큰 글자 제목과 그 아래 설명처럼) 하나만 고르지 말고 모두 읽으세요.\n"
        "```\n" + "\n".join(body) + "\n```"
    )
