# SPDX-License-Identifier: AGPL-3.0-or-later
"""사용자에게 보이는 서버 문구의 언어 고르기.

화면(영어/한국어)은 요청마다 자기 언어를 알려 준다. 서버는 그 요청을 처리하는 동안만 그 언어를 쓴다
(contextvars — 요청마다 따로, asyncio.to_thread 로 넘긴 작업에도 그대로 전해진다). 알려 주지 않으면 한국어.
"""

from __future__ import annotations

import contextvars

_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("ohdo_ui_lang", default="ko")


def set_language(lang: str | None) -> None:
    """이 요청의 화면 언어. 'en' 으로 시작하면 영어, 그 밖은 한국어."""
    _LANG.set("en" if str(lang or "").lower().startswith("en") else "ko")


def language() -> str:
    return _LANG.get()


def tr(ko: str, en: str) -> str:
    """화면 언어에 맞는 쪽을 돌려준다."""
    return en if _LANG.get() == "en" else ko
