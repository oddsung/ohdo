# SPDX-License-Identifier: AGPL-3.0-or-later
"""제품 버전 — 한 곳에만 적는다.

설치본의 실행 프로그램은 pyproject.toml 을 들고 다니지 않으므로 파일에서 읽지 않는다.
pyproject.toml · desktop_v3/package.json 과 같은 값이어야 한다(단위 시험이 지킨다).
"""

VERSION = "0.1.6"
