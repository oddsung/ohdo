# SPDX-License-Identifier: AGPL-3.0-or-later
"""방금 저장된 결과 파일의 앞뒤 몇 줄 — 사용자가 값이 맞는지 확인하게 한다.

실측(2026-12-17, 정책브리핑·네이버 증권): AI 는 화면 구조를 모른 채 값을 고르는 코드를 짜서, 부처 칸에
'명실상부' 를, 유가에 '2027.' 을 저장하고도 '완료' 로 끝났다. 코드만 보고는 틀린 값을 알 수 없으므로
사용자에게 보여 준다. 여기서 읽은 값은 화면 표시용이고 AI 로 보내지 않는다.
"""

from __future__ import annotations

import csv
import hashlib
import os
import re

_MAX_BYTES = 20_000_000
_MAX_FILES = 3
_HEAD, _TAIL, _COLS, _WIDTH = 4, 2, 8, 80
_DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]")
_EXT = re.compile(r"\.(xlsx|xlsm|csv|tsv|txt)(?![A-Za-z0-9])", re.I)


def code_key(step_code: str) -> str:
    """사용자가 '맞아요' 라고 한 코드인지 구별하는 값 — 코드를 고치면 다시 묻는다."""
    return hashlib.md5((step_code or "").strip().encode("utf-8")).hexdigest()  # noqa: S324 — 비교용


def _paths(text: str) -> list[str]:
    out: list[str] = []
    text = (text or "").replace("\\\\", "\\")  # 코드의 'C:\\a\\b.xlsx'
    for start in _DRIVE.finditer(text):
        tail = re.split(r"[\n\"'<>|*?]", text[start.start() :], maxsplit=1)[0][:400]
        for end in _EXT.finditer(tail):  # 이름에 공백이 있을 수 있어 짧은 것부터 확인
            path = os.path.normpath(tail[: end.end()])
            if os.path.isfile(path):
                if path not in out:
                    out.append(path)
                break
    return out


def _cell(value) -> str:
    text = "" if value is None else str(value)
    if text.endswith(" 00:00:00"):
        text = text[:-9]
    return text if len(text) <= _WIDTH else text[: _WIDTH - 1] + "…"


def _preview(name: str, rows: list, header: bool) -> dict:
    """제목 + 앞 몇 줄 + 끝 몇 줄 (이어 쓴 파일은 새 줄이 끝에 있다)."""
    head, body = (rows[0], rows[1:]) if header and rows else ([], rows)
    cut = len(body) > _HEAD + _TAIL
    shown = body[:_HEAD] + body[-_TAIL:] if cut else body
    return {
        "name": name,
        "columns": [_cell(c) for c in head[:_COLS]],
        "rows": [[_cell(c) for c in r[:_COLS]] for r in shown],
        "total": len(body),
        "gap": _HEAD if cut else None,  # 이 줄 뒤에 생략된 줄이 있다
    }


def _read(path: str) -> list[dict]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            tables = []
            for ws in wb.worksheets[:3]:
                rows = [r for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
                if rows:
                    tables.append(_preview(ws.title if len(wb.worksheets) > 1 else "", rows, True))
            return tables
        finally:
            wb.close()
    for encoding in ("utf-8-sig", "cp949"):
        try:
            with open(path, encoding=encoding, newline="") as f:
                text = f.read()
            break
        except UnicodeDecodeError:
            continue
    else:
        return []
    if ext == ".txt":
        return [_preview("", [[ln] for ln in text.splitlines() if ln.strip()], False)]
    rows = [r for r in csv.reader(text.splitlines(), delimiter="\t" if ext == ".tsv" else ",") if r]
    return [_preview("", rows, True)]


def saved_files(user_request: str, step_code: str, since: float) -> list[dict]:
    """요청·코드에 전체 경로로 적힌 파일 중 since 뒤에 저장된 것의 미리보기."""
    out = []
    for path in _paths(f"{step_code}\n{user_request}"):
        try:
            info = os.stat(path)
            if info.st_mtime < since - 1 or info.st_size > _MAX_BYTES:
                continue
            tables = _read(path)
        except Exception:
            continue  # 보여 주기용 — 읽지 못해도 실행 결과는 그대로다
        if tables:
            out.append({"path": path, "tables": tables})
        if len(out) >= _MAX_FILES:
            break
    return out


def review(step: dict, seen_code: str, since: float) -> dict:
    """execution_result 에 넣을 확인 정보. 웹을 쓰지 않는 작업이거나 저장한 파일이 없으면 빈 dict."""
    if "driver" not in seen_code:
        return {}
    code = step.get("step_code") or ""
    files = saved_files(step.get("user_request") or "", code, since)
    if not files:
        return {}
    before = step.get("execution_result") or {}
    key = code_key(code)
    ok = before.get("checked_code") == key
    return {"saved": files, "check": "ok" if ok else "needed", **({"checked_code": key} if ok else {})}


def confirm(step: dict) -> bool:
    """사용자가 '맞아요' 를 눌렀다. 확인할 것이 없으면 False."""
    result = step.get("execution_result") or {}
    if not result.get("saved"):
        return False
    result.update(check="ok", checked_code=code_key(step.get("step_code") or ""))
    step["execution_result"] = result
    return True


def without_preview(session: dict) -> dict:
    """세션 데이터에서 저장값 미리보기를 뺀다 (내보내기용)."""
    for step in session.get("steps") or []:
        result = step.get("execution_result") if isinstance(step, dict) else None
        if isinstance(result, dict):
            for key in ("saved", "check", "checked_code"):
                result.pop(key, None)
    return session
