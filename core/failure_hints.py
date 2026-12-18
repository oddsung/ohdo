# SPDX-License-Identifier: AGPL-3.0-or-later
"""실패한 단계의 오류 → 사용자가 할 일을 알려 주는 한 줄.

오류 원문(영어 예외 이름과 호출 기록)은 코드를 모르는 사람에게 아무것도 알려 주지 않는다. 자주 나오는
원인만 골라 무엇을 하면 되는지 적는다. 모르는 오류에는 아무 말도 붙이지 않는다(틀린 안내보다 낫다).
"""

from __future__ import annotations

import re

# (이름, 오류 원문에서 찾을 모양, 안내). 이름은 화면이 자기 언어의 문구를 고르는 데 쓴다. 위에서부터 처음 맞는 것 하나만 쓴다 — 구체적인 것을 앞에 둔다.
_HINTS: tuple[tuple[str, str, str], ...] = (
    ("timeout", r"실행 시간 초과", ""),  # 실행기가 이미 쉬운 말로 안내한다
    (
        "driver_version",
        r"only supports Chrome version|session not created",
        "크롬과 크롬을 움직이는 프로그램의 버전이 맞지 않습니다. 크롬을 최신으로 업데이트한 뒤 다시 실행해 주세요.",
    ),
    (
        "chrome_missing",
        r"cannot find Chrome binary|chrome.{0,20}not found|Unable to obtain driver|unable to locate.{0,20}chrome",
        "크롬을 찾지 못했습니다. 이 PC 에 크롬이 설치되어 있는지 확인해 주세요.",
    ),
    (
        "window_closed",
        r"no such window|invalid session id|chrome not reachable|disconnected: not connected|target window already closed"
        r"|web view not found|NoSuchWindowException|Max retries exceeded.{0,80}(127\.0\.0\.1|localhost)",
        "자동화가 쓰던 크롬 창이 닫혔습니다. '전체 실행' 으로 처음부터 다시 실행해 주세요.",
    ),
    (
        "network",
        r"net::ERR_|getaddrinfo failed|Name or service not known|ConnectionError|ConnectTimeout|ERR_INTERNET_DISCONNECTED",
        "사이트에 연결하지 못했습니다. 인터넷 연결과 주소를 확인해 주세요.",
    ),
    (
        "file_locked",
        r"PermissionError|\[Errno 13\]|WinError 32|being used by another process",
        "파일이 다른 프로그램(엑셀 등)에서 열려 있거나 쓸 수 없는 곳입니다. 그 파일을 닫고 다시 실행해 주세요.",
    ),
    (
        "file_missing",
        r"FileNotFoundError|\[Errno 2\]|WinError [23]\b",
        "파일이나 폴더를 찾지 못했습니다. 요청에 적은 경로와 파일 이름을 확인해 주세요.",
    ),
    (
        "module_missing",
        r"ModuleNotFoundError|No module named",
        "이 작업에 필요한 구성 요소가 설치되어 있지 않습니다. 메뉴의 '환경 점검' 에서 확인해 주세요.",
    ),
    (
        "app_window_missing",
        r"ElementNotFoundError|창을 찾지 못|window.{0,20}not found|could not find.{0,30}window",
        "프로그램 창을 찾지 못했습니다. 그 프로그램이 열려 있는지 확인하고 다시 실행해 주세요.",
    ),
    (
        "not_found",
        r"NoSuchElementException|TimeoutException|ElementNotInteractableException|StaleElementReferenceException"
        r"|ElementClickInterceptedException|찾지 못했습니다",
        "화면에서 찾으려던 것이 없습니다. 화면이 바뀌었거나 아직 다 뜨지 않았을 수 있습니다. "
        "화면을 그 상태로 둔 채 '같은 요청으로 다시 만들기' 를 눌러 보세요.",
    ),
    (
        "encoding",
        r"UnicodeDecodeError|UnicodeEncodeError",
        "파일의 글자 형식을 읽지 못했습니다. 파일을 엑셀이나 메모장에서 'UTF-8' 로 다시 저장해 보세요.",
    ),
)
_COMPILED = tuple((code, re.compile(p, re.IGNORECASE), text) for code, p, text in _HINTS)


def hint_code_for(error: str | None) -> tuple[str, str]:
    """오류 원문 → (이름, 할 일 안내 한 줄). 알 수 없는 오류면 ("", "")."""
    if not error:
        return "", ""
    for code, pattern, text in _COMPILED:
        if pattern.search(error):
            return (code, text) if text else ("", "")
    return "", ""


def hint_for(error: str | None) -> str:
    """오류 원문 → 할 일 안내 한 줄. 알 수 없는 오류면 빈 글자."""
    return hint_code_for(error)[1]
