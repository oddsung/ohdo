# SPDX-License-Identifier: AGPL-3.0-or-later
"""화면에 그대로 보이는 오류 문장과, 요청마다 화면 언어를 정하는 미들웨어.

화면은 서버가 준 문장(detail)을 알림에 그대로 보여 준다. 그래서 'session not found: 3f2a…' 같은
개발자 말 대신 쉬운 문장을, 화면 언어에 맞춰 준다.
"""

from __future__ import annotations

from urllib.parse import parse_qs

from core.ui_text import set_language, tr

LANG_HEADER = b"x-ohdo-lang"


class UiLanguageMiddleware:
    """요청의 X-Ohdo-Lang 을 읽어 그 요청을 처리하는 동안의 언어로 삼는다. 없으면 한국어.

    순수 ASGI 미들웨어여야 한다 — 같은 흐름에서 값을 정해야 뒤의 처리(스레드로 넘긴 것 포함)에 전해진다.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            lang = None
            for key, value in scope.get("headers") or ():
                if key == LANG_HEADER:
                    lang = value.decode("latin-1")
                    break
            set_language(lang)
        elif scope["type"] == "websocket":  # 웹소켓은 머리말을 붙일 수 없어 주소의 lang 으로 받는다
            query = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
            set_language((query.get("lang") or [None])[0])
        await self.app(scope, receive, send)


def session_gone() -> str:
    return tr(
        "작업을 찾을 수 없습니다. 이미 지워졌을 수 있습니다.",
        "This task was not found. It may have been deleted.",
    )


def step_gone() -> str:
    return tr(
        "단계를 찾을 수 없습니다. 이미 지워졌을 수 있습니다.",
        "This step was not found. It may have been deleted.",
    )


def no_ai_engine() -> str:
    return tr(
        "AI 가 아직 설정되지 않았습니다. 설정에서 AI 를 골라 주세요.",
        "No AI is set up yet. Choose one in Settings.",
    )
