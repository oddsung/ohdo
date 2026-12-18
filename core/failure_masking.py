# SPDX-License-Identifier: AGPL-3.0-or-later
"""재생성 때 AI 로 보내는 실행 출력·오류 가리기.

이름·회사·주소는 모양으로 알아볼 수 없다. 그래서 반대로 **AI 가 이미 아는 말만 남긴다**:
사용자의 요청, 함께 보내는 이전 코드, 공개된 주입 함수의 문구, 이미 보낸 엑셀 제목·빈칸 이름.
나머지 글자·숫자는 <글자>·<숫자> 로 바꾼다. 실측(2026-12-17): print 한 고객 명단이 통째로
오류 칸에 들어가 AI 로 갔다(가짜 자료).
"""

from __future__ import annotations

import ast
import builtins
import functools
import re

MASK_NOTE = (
    "실행 중에 나온 실제 값은 <글자>·<숫자>·<이메일> 로 가렸습니다(개인정보 보호). "
    "이 표시를 코드에 쓰지 마세요. 출력해도 다음에 실제 값을 볼 수 없으니 살펴보기만 하는 코드로 끝내지 말고, "
    "실행 중에 모든 후보(시트·열·요소)를 확인해 조건에 맞는 것을 골라 요청한 작업을 끝까지 하세요. "
    "맞는 것이 없으면 `raise` 하세요."
)

_TRACE = "Traceback (most recent call last):"
_CHAINED = (
    "During handling of the above exception, another exception occurred:",
    "The above exception was the direct cause of the following exception:",
)
_TOKEN = re.compile(
    r"(?P<mail>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"
    r"|(?P<num>\d+(?:[.,:/\-]\d+)*)"
    r"|(?P<word>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<text>[^\W\dA-Za-z_]+)"
)
_UNIT = re.compile(r"번째|[개건번줄행원초명월일년장칸점]")
_PARTICLE = re.compile(r"(?:에서|으로|까지|부터|에는|에게|[은는이가을를에의로과와도만])")
_FRAME = re.compile(r'^\s*File "([^"]+)", line (\d+)(?:, in (\S+))?')
_QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"")
_PATH = re.compile(r"[A-Za-z]:[\\/][^\n\"'<>|*?]*")  # 경로 안의 이름(윈도우 사용자 이름 등)도 값이다
_EXC = re.compile(r"^([\w.]*(?:Error|Exception|Warning|Interrupt|Exit)\w*)(?=:|$)")
# 이 오류들이 따옴표로 알리는 것은 코드 이름(변수·모듈·속성)이다
_CODE_NAME_ERRORS = ("AttributeError", "NameError", "ImportError", "ModuleNotFoundError", "TypeError")
# 화면 구조(칸 이름)를 알리는 주입 함수의 문구 — 그 함수가 낸 오류일 때만 남긴다
_STRUCTURE = {
    "fill_form": "화면의 칸 이름: ",
    "type_into": "페이지의 입력칸: ",
    "page_table": "표의 제목: ",
}
_VOCAB = frozenset(
    """NoneType Message Unable Could Cannot Invalid No Permission File Errno WinError Excel Word
    PowerPoint Element Other Expected Unknown Timed Stacktrace Session http https www com kr
    html id css xpath name class tag selector method document window GetHandleVerifier
    Worksheet does not exist utf cp949 euc_kr ascii xlsx xlsm xls csv txt pdf docx pptx eml""".split()
) | frozenset(dir(builtins))


# 실행기(execution_kernel)가 직접 내는 안내 — 가리면 시간 초과인지도 알 수 없다
_KERNEL_TEXTS = (
    "실행 시간 초과 초 실행을 중단했습니다 앞 단계 을 다시 실행하다 에서 실행기가 멈춰 이 단계는 실행하지 못했습니다 커널 프로세스가 예기치 않게 종료되었습니다 "
    "커널이 실행 중이 아닙니다 start 를 먼저 호출하세요 커널 stdin 쓰기 오류 "
    "앞의 단계를 단계에서 실패했습니다 The runner stopped while re-running step so this did not run at Re-running failed"
)


@functools.cache
def _helper_words() -> frozenset:
    """주입 함수가 내는 문구의 낱말 (설명문의 예시는 제외)."""
    from .automation_shim import AUTOMATION_HELPERS_SRC

    tree = ast.parse(AUTOMATION_HELPERS_SRC)
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.body and isinstance(n.body[0], ast.Expr)
    }
    words: set = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            words |= {m.group() for m in _TOKEN.finditer(n.value) if not m.group("num")}
    return frozenset(words)


def _known_words(*texts: str) -> set:
    known: set = set()
    for text in texts:
        for m in _TOKEN.finditer((text or "").replace("\\n", " ").replace("\\t", " ")):
            known.add(m.group())
    return known


def _mask(text: str, known, lower_ok: bool = False) -> str:
    """known 에 없는 낱말·숫자를 가린다. lower_ok: 따옴표 밖의 영어 소문자(파이썬 오류 문장)는 남긴다."""
    quoted = [m.span() for p in (_QUOTED, _PATH) for m in p.finditer(text)] if lower_ok else []
    last_number = -1

    def put(m):
        nonlocal last_number
        word = m.group()
        if word in known:
            if m.group("num"):
                last_number = m.end()
            return word
        if m.group("mail"):
            return "<이메일>"
        if m.group("num"):
            last_number = m.end()
            return word if word.isdigit() and len(word) <= 2 else "<숫자>"
        if m.group("word"):
            if word in _VOCAB or (
                lower_ok and word.islower() and not re.search(r"\d", word) and not any(a <= m.start() < b for a, b in quoted)
            ):
                return word
            return "<글자>"
        if m.start() == last_number and _UNIT.fullmatch(word):
            return word
        for cut in (1, 2):
            if len(word) - cut >= 2 and word[:-cut] in known and _PARTICLE.fullmatch(word[-cut:]):
                return word
        return "<글자>"

    out = _TOKEN.sub(put, text)
    return re.sub(r"<글자>(?:[ \t]*<글자>)+", "<글자>", out)


def _split_trace(error: str) -> tuple[str, str]:
    """(스텝이 print 한 부분, 파이썬이 붙인 추적 정보). 스텝이 직접 찍은 추적 정보는 앞쪽에 둔다."""
    at = error.rfind(_TRACE)
    if at < 0:
        return error, ""
    while True:
        before = error[:at].rstrip()
        prev = before.rfind(_TRACE)
        if prev < 0 or not before.endswith(_CHAINED):
            return error[:at], error[at:]
        at = prev


def _mask_message(text: str, known, func: str, strict: bool) -> str:
    exc = _EXC.match(text)
    kind = exc.group(1).rsplit(".", 1)[-1] if exc else ""
    head = exc.group(1) if exc else ""
    body = text[len(head) :]
    mark = _STRUCTURE.get(func, "")
    if mark and mark in body:
        said, _, names = body.partition(mark)
        # 칸 이름 안의 이메일·긴 숫자는 그래도 가린다
        names = _TOKEN.sub(
            lambda m: "<이메일>"
            if m.group("mail")
            else "<숫자>"
            if m.group("num") and len(m.group()) > 2
            else m.group(),
            names,
        )
        return head + _mask(said, known) + mark + names
    if kind in _CODE_NAME_ERRORS:
        known = known | {w for q in _QUOTED.findall(body) if (w := q[1:-1]).isidentifier() and w.isascii()}
    return head + _mask(body, known, lower_ok=not strict)


def _mask_trace(trace: str, known) -> str:
    out, func, in_step, skip_source, strict = [], "", True, False, False
    for line in trace.splitlines():
        frame = _FRAME.match(line)
        if frame:
            path, no, func = frame.group(1), frame.group(2), frame.group(3) or ""
            in_step = path == "<kernel_block>"
            skip_source = not in_step  # 라이브러리의 소스 줄은 필요 없다
            if not path.endswith("kernel_worker.py"):
                name = path if in_step else re.split(r"[\\/]", path)[-1]
                out.append(f'  File "{name}", line {no}' + (f", in {func}" if func else ""))
        elif line.strip() in (_TRACE, *_CHAINED):
            skip_source = strict = False
            out.append(line.strip())
        elif line.startswith("    ") and (skip_source or not line.strip(" ^~")):
            continue
        else:
            skip_source = False
            exc = _EXC.match(line)
            if exc:  # 스텝이 직접 낸 오류의 문장은 코드에 있으므로, 코드에 없는 영어는 값이다 (이어지는 줄도)
                kind = exc.group(1).rsplit(".", 1)[-1]
                strict = strict or (in_step and kind in ("RuntimeError", "Exception", "AssertionError"))
            out.append(_mask_message(line, known, func, strict))
    return "\n".join(out)


def mask_failure(output: str, error: str, *sent: str) -> tuple[str, str]:
    """(가린 출력, 가린 오류). sent: 같은 프롬프트로 AI 에 이미 보내는 글 (요청·코드·파일 구조)."""
    known = _known_words(*sent, _KERNEL_TEXTS) | _helper_words()
    printed, trace = _split_trace(error or "")
    parts = [_mask(printed.strip(), known), _mask_trace(trace, known)]
    return _mask(output or "", known), "\n".join(p for p in parts if p)
