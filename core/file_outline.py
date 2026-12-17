# SPDX-License-Identifier: AGPL-3.0-or-later
"""요청에 적힌 파일의 구조 — 엑셀 제목과 문서의 빈칸 이름만 읽는다.

AI 는 코드를 만들 때 파일 속을 보지 못해 제목·빈칸을 짐작했다(실측 2026-12-17). 사용자가
허용한 범위(제목·빈칸 이름)만 AI 로 보낸다. 셀 값·본문·시트 이름·폴더 속 파일 이름은 보내지
않는다. 제목 줄이 아닐 수 있으면(제목 없이 자료부터 시작하는 표) 보내지 않는다.
"""

from __future__ import annotations

import os
import re
import zipfile
from datetime import date, datetime, time
from xml.etree import ElementTree

_MAX_BYTES = 20_000_000
_MAX_FILES = 6
_MAX_NAMES = 40

# 한글 조사가 바로 붙는다("명단.xlsx의") — \b 로는 끝을 찾지 못한다
_EXT = re.compile(r"\.(xlsx|xlsm|docx|pptx|txt)(?![A-Za-z0-9])", re.I)
_DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]")
# automation_shim 의 fill_placeholders 와 같은 모양
_SLOT = re.compile(r"\{\{\s*([^{}\n]{1,40}?)\s*\}\}|\{\s*([^\W\d][\w ]{0,39}?)\s*\}")

_DATE = re.compile(r"\d{1,4}\s*[-./년]\s*\d{1,2}")
_WORDS = re.compile(
    r"(?:no\.?|id|name|date|email|e-mail|phone|price|amount|qty|total|번호|순번|이름|성명|성함|날짜|일자|이메일"
    r"|메일|전화|연락처|휴대폰|주소|회사|회사명|거래처|부서|직급|직책|품목|상품|상품명|제품명|제목"
    r"|링크|수량|단가|가격|금액|합계|비고|메모|상태|구분|분류|내용)"
    r"|.*(?:번호|날짜|일자|금액|주소|코드|수량|가격|여부|구분|단가|합계|이름)",
    re.I,
)


# "….xlsx 에/로 저장해줘" — 새로 만들 결과 파일. 이미 있는 예전 결과의 제목을 보내면 AI 가 새로 만들지 않고
# 예전 내용 뒤에 이어 썼다(실측 2026-12-17). 이어 쓰라는 말이 있으면 제목이 필요하다.
_RESULT = re.compile(r"\s*(?:하나)?\s*(?:에|으?로)(?![가-힣]).{0,40}?(?:저장|정리|만들|내보내|뽑)", re.S)
_ADD = re.compile(r"이어|추가|누적|덧붙|맨\s*아래|새\s*줄|기존|원래|예전|지우지|그대로\s*두")


def _is_result(text: str, path: str) -> bool:
    after = text[text.find(path) + len(path) :]
    return bool(_RESULT.match(after)) and not _ADD.search(text)


def request_files(text: str) -> list[str]:
    """요청에 전체 경로로 적혀 있고 실제로 있는 문서 파일 (네트워크 경로 제외)."""
    found: list[str] = []
    for start in _DRIVE.finditer(text):
        tail = re.split(r"[\n\"<>|*?]", text[start.start() :], maxsplit=1)[0][:400]
        for end in _EXT.finditer(tail):  # 폴더·파일 이름에 공백이 있을 수 있어 짧은 것부터 확인
            path = tail[: end.end()]
            if os.path.isfile(path):
                if path not in found:
                    found.append(path)
                break
    return found[:_MAX_FILES]


def is_label(value) -> bool:
    """제목·빈칸 이름으로 볼 수 있는 짧은 글자인가 (이메일·전화·날짜·숫자는 자료)."""
    if not isinstance(value, str):
        return False
    s = value.strip()
    return (
        0 < len(s) <= 30
        and "@" not in s
        and "\n" not in s
        and sum(c.isdigit() for c in s) <= 4
        and not _DATE.search(s)
        and bool(re.search(r"[^\W\d_]", s))
    )


def _is_data(value) -> bool:
    if isinstance(value, (int, float, date, datetime, time)):
        return True
    s = str(value)
    return "@" in s or bool(_DATE.search(s)) or sum(c.isdigit() for c in s) >= 3


def _bold(cell) -> bool:
    return bool(getattr(getattr(cell, "font", None), "bold", False))


def excel_header(path: str) -> "tuple[int, list[str]] | None":
    """(줄 번호, 제목들). 제목 줄이라는 근거가 없으면 None."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = []
        for row in wb.active.iter_rows(max_row=15, max_col=60):
            cells = [c for c in row if c.value is not None and str(c.value).strip()]
            if cells:
                rows.append(cells)
        # 표 위에 큰 제목 한 칸만 있는 줄은 건너뛴다 (그 글자는 보내지 않는다)
        while len(rows) > 1 and len(rows[0]) == 1 and max(map(len, rows)) > 1:
            rows.pop(0)
        if not rows:
            return None
        head, below = rows[0], rows[1:6]
        names = [str(c.value).strip() for c in head]
        if not all(is_label(c.value) for c in head) or len(set(names)) != len(names):
            return None
        known = sum(bool(_WORDS.fullmatch(n)) for n in names) * 2 >= len(names)
        styled = bool(below) and all(map(_bold, head)) and not any(map(_bold, below[0]))
        contrast = False
        for c in head:  # 제목은 글자인데 아래는 모두 숫자·날짜·이메일인 열이 있다
            values = [x.value for r in below for x in r if x.column == c.column]
            contrast = contrast or (bool(values) and all(map(_is_data, values)))
        if not (known or styled or contrast):
            return None
        return head[0].row, names[:_MAX_NAMES]
    finally:
        wb.close()


def _paragraphs(path: str) -> list[str]:
    """워드·PPT 의 문단 글자 — 문서 라이브러리 없이 읽는다 (배포본에는 없다)."""
    want = re.compile(r"word/(?:document|header\d*|footer\d*)\.xml|ppt/slides/slide\d+\.xml")
    out, left = [], _MAX_BYTES
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if not want.fullmatch(info.filename) or info.file_size > left:
                continue
            left -= info.file_size
            for p in ElementTree.fromstring(z.read(info)).iter():
                if p.tag.endswith("}p"):
                    out.append("".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")))
    return out


def slot_names(path: str) -> list[str]:
    """문서의 {{이름}} / {이름} 빈칸 이름들."""
    if path.lower().endswith(".txt"):
        with open(path, "rb") as f:
            raw = f.read(_MAX_BYTES)
        try:
            texts = [raw.decode("utf-8-sig")]
        except UnicodeDecodeError:
            texts = [raw.decode("cp949", errors="replace")]
    else:
        texts = _paragraphs(path)
    names = [(m.group(1) or m.group(2)).strip() for t in texts for m in _SLOT.finditer(t)]
    return [n for n in dict.fromkeys(names) if is_label(n)][:_MAX_NAMES]


def file_outline(user_request: str) -> str:
    """AI 프롬프트에 넣을 파일 구조 안내. 해당 파일이 없으면 빈 문자열. 예외를 내지 않는다."""
    lines = []
    for path in request_files(user_request or ""):
        ext = path.rsplit(".", 1)[1].lower()
        try:
            if os.path.getsize(path) > _MAX_BYTES:
                continue
            if ext in ("xlsx", "xlsm"):
                if _is_result(user_request, path):
                    continue
                found = excel_header(path)
                if found:
                    lines.append(
                        f"- {path}: {found[0]}번째 줄이 제목 {found[1]} — 열은 이 이름 그대로 쓰세요. "
                        "기존 내용에 이어 쓰라는 요청일 때만 `append_rows(경로, [{제목: 값}, ...])`"
                    )
                else:
                    lines.append(f"- {path}: 제목 줄을 확인하지 못함 — 짐작하지 말고 실행할 때 읽어 확인하세요")
            elif names := slot_names(path):
                how = (
                    "사람·항목마다 한 장이면 `fill_slides(prs, rows)`"
                    if ext == "pptx"
                    else "`fill_placeholders(글자, row)`"
                    if ext == "txt"
                    else "`fill_placeholders(Document, row)`"
                )
                lines.append(f"- {path}: 채울 빈칸 {names} — 빠짐없이 채우세요: {how}")
        except Exception:  # 잠김·손상·암호 — 안내 없이 진행한다
            continue
    if not lines:
        return ""
    return "\n".join(
        ["## 요청에 나온 파일의 구조 (이 PC 에서 읽은 제목·빈칸 이름. 내용은 포함하지 않음):", *lines]
    )


def _request_folders(text: str) -> list[str]:
    """요청에 적힌 폴더들. 없는 폴더를 적었을 때 그 위 폴더로 넘어가지 않는다."""
    starts = [m.start() for m in _DRIVE.finditer(text)]
    found = []
    for at, nxt in zip(starts, [*starts[1:], len(text)]):
        tail = re.split(r"[\n\"<>|*?]", text[at:nxt], maxsplit=1)[0][:400]
        last = max(tail.rfind("\\"), tail.rfind("/"))
        for end in range(len(tail), last + 1, -1):
            path = tail[:end]
            if path == path.rstrip() and os.path.isdir(path):
                found.append(path)
                break
    return list(dict.fromkeys(found))


def folder_headers(user_request: str, code: str) -> str:
    """엑셀을 읽다 실패한 스텝용 — 요청에 적힌 폴더 바로 안 엑셀들의 제목 (파일 이름은 넣지 않음).

    가린 오류에는 실제 제목이 없어 같은 짐작을 되풀이했다(비교 실측 2026-12-17: 3/3 → 0/3).
    폴더를 정리하는 일처럼 엑셀 속을 읽지 않는 코드면 열어 보지 않는다.
    """
    if not re.search(r"엑셀|excel|\.xls", user_request, re.I) or not re.search(
        r"read_excel|load_workbook|ExcelFile", code
    ):
        return ""
    lines = []
    for folder in _request_folders(user_request):
        seen: list = []
        try:
            files = sorted(
                f.path
                for f in os.scandir(folder)
                if f.name.lower().endswith((".xlsx", ".xlsm")) and not f.name.startswith("~$")
            )
        except OSError:
            continue
        for path in files[:10]:
            try:
                found = excel_header(path) if os.path.getsize(path) <= _MAX_BYTES else None
            except Exception:
                continue
            if found and found not in seen:
                seen.append(found)
        lines += [f"- {folder} 안의 엑셀: {row}번째 줄이 제목 {names}" for row, names in seen]
    return "\n".join(lines)
