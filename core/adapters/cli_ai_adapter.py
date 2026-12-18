# SPDX-License-Identifier: AGPL-3.0-or-later
"""
일반 CLI AI 어댑터 — 2026-05-24 (handoff §36).

이전 ``gemini_cli_adapter`` 의 일반화 버전. preset 선택 또는 custom command 로
다양한 CLI AI 도구 지원: Agy (구 Gemini), Claude Code, OpenAI Codex CLI 등.

특징:
- ``subprocess`` 로 직접 호출 (PowerShell 우회)
- stdin pipe 로 프롬프트 전달 + 짧은 프롬프트는 prompt-as-arg fallback
- 이미지 첨부 (``@"path"`` 참조 prepend, Agy 호환 — 다른 preset 도 시도)
- model flag 가변 (``-m`` / ``--model`` 등 preset 별 다름)

기존 ``GeminiCLIAdapter`` 는 본 클래스의 alias 로 유지 (back-compat).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from .base_adapter import AIResponse, BaseAIAdapter


def _kill_tree(proc) -> None:
    """AI 프로그램과 그것이 띄운 프로세스를 함께 끝낸다.

    윈도우의 CLI 는 대개 cmd 묶음(.cmd) → node 로 이어진다. 맨 위만 끝내면 node 가 남아
    시간 초과·'그만' 뒤에도 계속 돌았다 (응답을 기다리며 토큰도 계속 쓴다).
    """
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )  # fmt: skip
        except Exception:  # noqa: BLE001 — 아래에서 한 번 더 끝낸다
            pass
    try:
        proc.kill()
    except OSError:
        pass

# 2026-05-29 (handoff §36 hotfix 3): Windows TTY 우회 — agy 등 Go TUI 라이브러리
# 기반 CLI 는 부모 콘솔을 상속하면 ``WriteConsoleW`` 같은 Win32 API 로 직접 쓸 수
# 있어 Python subprocess 의 stdout pipe 가 빈 채로 끝남. CREATE_NO_WINDOW 로
# 콘솔 상속 차단 → stdout pipe 가 정상 캡처되도록 강제.
_WIN_NO_CONSOLE_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

# 같은 의도의 환경변수 — TUI 라이브러리 (charmbracelet/bubbletea, termenv 등) 가
# 색상/raw escape sequence 출력 안 하도록 plain mode 유도.
_PLAIN_OUTPUT_ENV = {
    "NO_COLOR": "1",
    "TERM": "dumb",
    "CI": "1",  # 많은 CLI 가 CI 환경에서 자동으로 plain mode 전환
}

# ── CLI AI 프리셋 ─────────────────────────────────────────────
#
# 각 preset 은 명령어 + 모델 flag 형식 + 기본 모델 + 표시 라벨 정의. 사용자는
# Settings 다이얼로그에서 preset 선택 → command / model 자동 채움 (수동 override
# 가능). custom preset 은 사용자가 직접 command/args 입력.
#
# 추가하려면 새 preset entry 만 등록 — 어댑터 코드 수정 불필요.

CLI_AI_PRESETS: dict[str, dict] = {
    "agy": {
        # 2026-05-29 사용자 실측 + 디버깅으로 확정 (handoff §36 hotfix):
        # - agy 는 Go TUI 라이브러리 (Antigravity) 기반 — stdout 을 Win32 console
        #   API (WriteConsoleW) 로 직접 씀. 일반 Python subprocess pipe / PowerShell
        #   `>` 파일 redirect 모두 무력화 (응답이 빈 채로 캡처됨).
        # - 유일한 해결: ConPTY (pseudo TTY) 로 가짜 콘솔 제공.
        # - 추가 트릭: PTY 안에서 cmd 가 `type promptfile | agy -p ""` 호출하면
        #   agy 의 stdin 은 cmd pipe (non-TTY) → 정상 prompt 읽음, stdout 은
        #   cmd 의 TTY (PTY) → 우리가 PTY 로 캡처.
        # - 모델 지정 flag 없음 (CLI default).
        "display_name": "Agy CLI (Antigravity)",
        "command": "agy",
        "model_arg": None,
        "model": "",
        "prompt_arg": None,
        "supports_images": False,
        "always_args": [],
        "use_stdin": False,  # PTY path 가 stdin 처리 — 일반 stdin path 비활성
        "use_pty": True,  # ConPTY + cmd 우회 — Win32 console API 캡처
        # 2026-12-15 실측: agy 1.5.31 은 `type prompt | agy -p ""` 를 "empty prompt" 로 거부
        # 한다. stream-json 입력은 stdin 으로 긴 prompt 를 받고 일반 pipe 로 결과를 준다 →
        # 먼저 시도하고, 이 옵션이 없는 구버전에서만 PTY 로 폴백.
        "stream_json": True,
    },
    "claude_code": {
        "display_name": "Claude Code (Anthropic)",
        "command": "claude",
        "model_arg": "--model",
        "model": "claude-opus-4-7",
        "prompt_arg": "-p",
        "supports_images": False,
        "always_args": [],
        "use_stdin": True,
        "use_pty": False,
    },
    "codex": {
        "display_name": "OpenAI Codex CLI",
        "command": "codex",
        "model_arg": "--model",
        "model": "gpt-5-codex",
        "prompt_arg": None,  # stdin 만 — prompt-as-arg 미지원
        "supports_images": False,
        "always_args": [],
        "use_stdin": True,
        "use_pty": False,
    },
}

_DEFAULT_PRESET = "agy"


_QUOTA_RE = re.compile(r"quota|rate.?limit|too many requests|resource.?exhausted|\b429\b", re.I)
_RESET_RE = re.compile(r"resets? in ([0-9hms ]+)", re.I)


def cli_error_message(command: str, returncode, detail: str) -> str:
    """CLI 오류를 사용자에게 보일 문구로. 사용 한도 초과는 원문(영어) 앞에 한국어 안내를 붙인다.

    실측(2026-12-16): agy 'Individual quota reached … Resets in 1h2m58s' 가 영어 원문 그대로
    배너에 떠서, 비개발자는 무엇을 해야 할지 알기 어려웠다.
    """
    detail = (detail or "응답 없음")[:500]
    msg = f"{command} 오류 (코드 {returncode}): {detail}"
    if _QUOTA_RE.search(detail):
        m = _RESET_RE.search(detail)
        when = f" {m.group(1).strip()} 뒤 다시 쓸 수 있습니다." if m else ""
        msg = (
            f"AI 사용 한도에 도달했습니다.{when} 화면 위쪽 AI 엔진 선택에서 다른 엔진으로 바꾸거나 "
            f"잠시 뒤 다시 시도하세요. — {msg}"
        )
    return msg


def migrate_ai_settings(ai_settings: dict) -> dict:
    """[handoff §36 2026-05-24] 구 settings 를 새 구조로 자동 마이그레이션.

    - ``selected="gemini_cli"`` → ``"cli_ai"`` (새 default 엔진 키)
    - ``available_engines["gemini_cli"]`` → ``available_engines["cli_ai"]`` (없을 때만 신규)
    - ``command="gemini"`` → ``"agy"`` (Google rename)
    - ``preset`` 미명시 시 ``"agy"`` 채움

    원본 변형 X — 새 dict 반환. UI / AIEngineManager 양쪽에서 호출 가능 (UI 가
    ``core.ai_engine`` 직접 import 못 함 — ui-core KPI). 본 모듈 (``core.adapters.*``)
    은 banned 목록 제외.
    """
    import logging as _logging

    logger = _logging.getLogger(__name__)

    migrated = dict(ai_settings)
    engines = dict(migrated.get("available_engines", {}))

    legacy = engines.get("gemini_cli")
    if legacy and "cli_ai" not in engines:
        cli_cfg = dict(legacy)
        if cli_cfg.get("command") == "gemini":
            logger.info("AI settings migration: command 'gemini' → 'agy' (handoff §36)")
            cli_cfg["command"] = "agy"
        cli_cfg.setdefault("preset", "agy")
        engines["cli_ai"] = cli_cfg
        migrated["available_engines"] = engines

    if migrated.get("selected") == "gemini_cli":
        logger.info("AI settings migration: selected 'gemini_cli' → 'cli_ai' (handoff §36)")
        migrated["selected"] = "cli_ai"

    return migrated


_PROTOCOL_FIELDS = (
    "model_arg",
    "prompt_arg",
    "supports_images",
    "always_args",
    "use_stdin",
    "use_pty",
)
"""[handoff §36 2026-05-29] preset 이 항상 authoritative 하게 가져가는 protocol 필드.

CLI 별 specific flag 체계 — 사용자가 manual override 할 일 거의 없음 + 잘못된
값이면 invocation 자체가 실패 (예: agy 가 -m 미지원). 사용자가 진짜 customize
하려면 ``preset="custom"`` 선택.

- ``always_args``: preset 가 항상 포함시키는 mandatory flags (예: agy 의 ``--print``).
  ``extra_args`` (사용자 customizable) 와 분리 — 사용자 편집이 critical flag 제거하지
  못하도록.
"""


def _resolve_preset_config(config: dict) -> dict:
    """config 의 ``preset`` 키 기준으로 CLI_AI_PRESETS 의 default 값을 채움.

    필드 우선순위:
    - **Protocol 필드** (``model_arg`` / ``prompt_arg`` / ``supports_images``):
      preset 명시 시 **preset 이 항상 우선**. CLI specific flag 체계는 사용자가
      잘못 override 하면 invocation 자체가 실패하기 때문. 사용자 manual override
      는 ``preset="custom"`` 으로만.
    - 나머지 필드 (``command`` / ``model`` / ``timeout_seconds`` 등):
      사용자 config 값이 우선 (단 빈 값/None 은 preset default 로 채움).

    **Back-compat 정책** (handoff §36): ``preset`` 키가 config 에 명시 안 됨 → preset
    defaults 적용 안 함 (raw config 그대로). 이전 ``GeminiCLIAdapter({"command":
    "gemini"})`` 같이 model 미명시 호출을 그대로 보존 (model="" → ``-m`` flag 미추가).
    """
    if "preset" not in config:
        return dict(config)
    preset_name = (config.get("preset") or "").strip().lower()
    if not preset_name or preset_name == "custom":
        return dict(config)
    preset = CLI_AI_PRESETS.get(preset_name)
    if preset is None:
        return dict(config)
    # 1. preset default 로 시작
    merged = dict(preset)
    # 2. 사용자 config 의 non-empty 값을 덮어쓰기 — 단 protocol 필드는 skip
    for k, v in config.items():
        if k in _PROTOCOL_FIELDS:
            continue
        if v not in (None, ""):
            merged[k] = v
    # 3. preset 의 protocol 필드는 무조건 덮어쓰기 (사용자 stale 값 무력화)
    for k in _PROTOCOL_FIELDS:
        if k in preset:
            merged[k] = preset[k]
    return merged


class CliAIAdapter(BaseAIAdapter):
    """일반 CLI AI 어댑터.

    Config 필드:
    - ``preset``: ``"agy" | "claude_code" | "codex" | "custom"``. preset 선택 시
      command / model / model_arg / prompt_arg 자동 채움 (config 명시값이 override).
    - ``command``: 실행 binary 이름 (예: ``"agy"``, ``"claude"``, ``"codex"``).
    - ``model``: 모델 이름 (preset default 사용 가능).
    - ``model_arg``: 모델 전달 flag (예: ``"-m"`` 또는 ``"--model"``).
    - ``prompt_arg``: 짧은 prompt 를 인자로 전달할 flag (None 이면 stdin 만).
    - ``timeout_seconds`` (default 180), ``max_retries`` (default 3).
    - ``extra_args``: ``list[str]`` — 사용자 추가 flag (preset 후 append).
    """

    def __init__(self, config: dict):
        super().__init__(config)
        merged = _resolve_preset_config(config)
        self.preset = (config.get("preset") or _DEFAULT_PRESET).strip().lower()
        self.command = merged.get("command", "agy")
        self.timeout = int(merged.get("timeout_seconds", 180))
        self.max_retries = int(merged.get("max_retries", 3))
        self.model = merged.get("model", "")
        # preset 명시 시 model_arg/prompt_arg 가 None 이면 그대로 None (preset 의도).
        # preset 없으면 key 자체가 없으니 default "-m"/"-p" (back-compat).
        self.model_arg = merged.get("model_arg", "-m")
        self.prompt_arg = merged.get("prompt_arg", "-p")
        # always_args: preset-mandated, 사용자 편집 영향 X (protocol field).
        self.always_args = list(merged.get("always_args") or [])
        # extra_args: 사용자 customizable, preset 외 추가 flag.
        self.extra_args = list(merged.get("extra_args") or [])
        self.supports_images = bool(merged.get("supports_images", False))
        # use_stdin: stdin path 사용 여부. False 면 prompt_arg path 로 직행 (예: agy).
        self.use_stdin = bool(merged.get("use_stdin", True))
        # use_pty: ConPTY 우회 사용 — Win32 console API 로 stdout 우회하는 TUI CLI 용
        # (handoff §36 hotfix, agy). PyWinPty 필요 (Windows 전용).
        self.use_pty = bool(merged.get("use_pty", False))
        self._proc: Optional[subprocess.Popen] = None
        self._cancelled: bool = False

    def _build_args(self, cli_exec: str, *extra: str) -> list:
        """CLI 실행 인자 빌드.

        순서: command + model flag + always_args (preset 필수) + extra_args (사용자) + 호출자 추가.
        """
        args = [cli_exec]
        if self.model and self.model_arg:
            args.extend([self.model_arg, self.model])
        if self.always_args:
            args.extend(self.always_args)
        if self.extra_args:
            args.extend(self.extra_args)
        args.extend(extra)
        return args

    def cancel(self) -> None:
        """진행 중인 CLI 프로세스 강제 종료."""
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                _kill_tree(proc)
            except OSError:
                pass

    def get_name(self) -> str:
        preset_meta = CLI_AI_PRESETS.get(self.preset)
        if preset_meta:
            return preset_meta["display_name"]
        return f"CLI AI ({self.command})"

    def is_available(self) -> bool:
        """command 가 PATH 에 존재하는지 확인 (실 호출 없음)."""
        return shutil.which(self.command) is not None

    # ── ANSI 필터 (PTY path 용) ────────────────────────────────────
    _ANSI_OSC = re.compile(r"\x1B\][^\x07\x1B]*(?:\x07|\x1B\\)")
    _ANSI_CSI = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")
    # ESC + 단일 문자 (DECSC `\x1b7`, DECRC `\x1b8` 등 숫자/대문자/기호)
    _ANSI_ESC_SOLO = re.compile(r"\x1B[0-9@-Z\\-_]")

    def _strip_ansi(self, text: str) -> str:
        text = self._ANSI_OSC.sub("", text)
        text = self._ANSI_CSI.sub("", text)
        text = self._ANSI_ESC_SOLO.sub("", text)
        return text

    def _collapse_blank_lines(self, text: str, max_consecutive: int = 2) -> str:
        """선두 공백 라인 제거 + 연속 빈 줄 축소 (TUI screen clear 잔존 공백 제거)."""
        lines = text.replace("\r\n", "\n").split("\n")
        out: list[str] = []
        saw_content = False
        blank_run = 0
        for line in lines:
            stripped = line.rstrip()
            if not stripped:
                if saw_content and blank_run < max_consecutive:
                    out.append("")
                    blank_run += 1
            else:
                saw_content = True
                blank_run = 0
                out.append(stripped)
        return "\n".join(out).strip()

    def _invoke_via_pty(
        self, cli_exec: str, full_prompt: str, sandbox_dir: Path
    ) -> tuple[str, str, int]:
        """[handoff §36 hotfix 2026-05-29] ConPTY 우회 — agy 같은 TUI 기반 CLI 용.

        구조:
        1. prompt 를 UTF-8 BOM 파일로 sandbox 에 저장
        2. PtyProcess (ConPTY) 로 cmd.exe 를 spawn — agy 입장에서 stdout 은 TTY
        3. cmd 가 `type promptfile | <agy> -p ""` 실행
           - agy stdin = cmd pipe (non-TTY) → prompt 정상 읽음
           - agy stdout = cmd 의 TTY (PTY) → 우리가 PTY 로 캡처
        4. ANSI escape sequences 필터 + 선두/연속 공백 라인 정리

        반환: ``(raw_output, stderr_output, returncode)``. PtyProcess 는 stdout/stderr
        구분 안 되므로 stderr_output 은 항상 빈 문자열.
        """
        if sys.platform != "win32":
            raise RuntimeError("use_pty=True 는 현재 Windows (ConPTY) 만 지원")
        try:
            from winpty import PtyProcess
        except ImportError as exc:
            raise RuntimeError(
                "use_pty=True 는 pywinpty 필요 — `pip install pywinpty` 또는 `uv sync` 후 재시도"
            ) from exc

        # prompt 를 UTF-8 BOM 파일로 (cmd `type` 가 BOM 보면 UTF-8 인식)
        prompt_file = sandbox_dir / "prompt.txt"
        prompt_file.write_text(full_prompt, encoding="utf-8-sig")

        # 복잡한 quote escaping 회피 — bat 래퍼 파일에 명령 작성 후 실행.
        # cmd /c <bat_file> 은 단순 invocation 이라 quote 갈등 없음.
        flags_part = ""
        if self.always_args:
            flags_part += " " + " ".join(f'"{a}"' for a in self.always_args)
        bat_file = sandbox_dir / "run.bat"
        # chcp 65001 = cmd console codepage UTF-8. 한글 응답 garble 방지.
        bat_content = (
            "@echo off\r\n"
            "chcp 65001 >NUL\r\n"
            f'type "{prompt_file}" | {self.command}{flags_part} -p ""\r\n'
        )
        bat_file.write_text(bat_content, encoding="utf-8")

        proc = PtyProcess.spawn(
            ["cmd.exe", "/c", str(bat_file)],
            dimensions=(40, 200),
            cwd=str(sandbox_dir),
        )
        # 사용자 cancel 추적용 (cancel() 메서드에서 kill)
        self._pty_proc = proc

        output = ""
        deadline = time.time() + self.timeout
        last_data = time.time()
        try:
            while time.time() < deadline:
                if self._cancelled:
                    try:
                        proc.kill(9)
                    except Exception:
                        pass
                    break
                try:
                    chunk = proc.read(4096)
                    if chunk:
                        output += chunk
                        last_data = time.time()
                    elif not proc.isalive():
                        # drain remaining
                        try:
                            while True:
                                c = proc.read(4096)
                                if not c:
                                    break
                                output += c
                        except EOFError:
                            pass
                        break
                    else:
                        time.sleep(0.1)
                        # 3초간 데이터 없고 프로세스 종료됨 → 종료
                        if time.time() - last_data > 3.0 and not proc.isalive():
                            break
                except EOFError:
                    break
        finally:
            self._pty_proc = None

        rc = proc.exitstatus if proc.exitstatus is not None else 0

        # ANSI 스트립 + 공백 정리
        clean = self._strip_ansi(output)
        clean = self._collapse_blank_lines(clean)
        return (clean, "", rc)

    def _invoke_stream_json(
        self, cli_exec: str, full_prompt: str, sandbox_dir: Path
    ) -> Optional[tuple[str, str, int]]:
        """agy stream-json 호출 → ``(응답, 오류, returncode)``. 옵션 미지원 구버전이면 None."""
        args = ["--output-format", "stream-json", "--input-format", "stream-json", "--print="]
        message = {"event": "user", "message": {"role": "user", "content": full_prompt}}
        self._proc = subprocess.Popen(
            self._build_args(cli_exec) + args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            cwd=str(sandbox_dir),
            creationflags=_WIN_NO_CONSOLE_FLAGS,
            env={**os.environ, **_PLAIN_OUTPUT_ENV},
        )
        try:
            stdout, stderr = self._proc.communicate(
                input=json.dumps(message, ensure_ascii=False) + "\n", timeout=self.timeout
            )
            returncode = self._proc.returncode
        except subprocess.TimeoutExpired:
            _kill_tree(self._proc)
            self._proc.communicate()
            raise
        finally:
            self._proc = None

        for line in reversed((stdout or "").splitlines()):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("event") == "result":
                result = event.get("result") or {}
                response = (result.get("response") or "").strip()
                if result.get("status") == "SUCCESS" and response:
                    return response, "", 0
                return "", str(result.get("error") or "빈 응답"), returncode or 1

        error = (stderr or stdout or "").strip()
        if "flag provided but not defined" in error:
            return None
        return "", error, returncode or 1

    async def generate(
        self,
        prompt: str,
        images: Optional[list[str]] = None,
        system: Optional[str] = None,
    ) -> AIResponse:
        """CLI AI 호출. 별도 스레드에서 돈다 — 여기서 바로 기다리면 답이 올 때까지(최대 몇 분)
        서버 전체가 멈춰 '그만' 도 전달되지 않았다."""
        import asyncio

        return await asyncio.to_thread(self._generate_blocking, prompt, images, system)

    def _generate_blocking(
        self,
        prompt: str,
        images: Optional[list[str]] = None,
        system: Optional[str] = None,
    ) -> AIResponse:
        """CLI AI 호출 → AIResponse 반환.

        - system role 있으면 prompt 앞에 prepend (대부분 CLI 가 role 분리 미지원).
        - 이미지: ``supports_images=True`` preset 만 ``@"path"`` 참조 prepend 시도.
        - stdin pipe 우선, 실패 시 ``prompt_arg`` 가 있으면 prompt-as-arg fallback.
        """
        self._cancelled = False
        start_time = time.time()
        if system:
            prompt = system + "\n\n" + prompt

        cli_exec = shutil.which(self.command)
        if not cli_exec:
            return AIResponse(
                success=False,
                error=(
                    f"'{self.command}' 명령어를 찾을 수 없습니다. "
                    f"해당 CLI AI 도구를 설치하고 PATH 에 등록해주세요."
                ),
            )

        sandbox_dir = None

        try:
            sandbox_dir = (
                Path(tempfile.gettempdir())
                / f"cliai_rpa_{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
            )
            sandbox_dir.mkdir(parents=True, exist_ok=True)

            full_prompt = prompt
            if images and self.supports_images:
                img_refs = []
                for img_path in images:
                    if os.path.exists(img_path):
                        normalized = img_path.replace("\\", "/")
                        img_refs.append(f'@"{normalized}"')
                if img_refs:
                    full_prompt = " ".join(img_refs) + "\n\n" + prompt

            raw_output = ""
            stderr_output = ""
            returncode = -1

            # Path 0: PTY 우회 (use_pty=True — agy 같은 TUI CLI 용).
            # 다른 path 모두 스킵하고 PTY+cmd 경로로 직행.
            if self.use_pty:
                try:
                    result = None
                    if CLI_AI_PRESETS.get(self.preset, {}).get("stream_json"):
                        result = self._invoke_stream_json(cli_exec, full_prompt, sandbox_dir)
                    if result is None and not self._cancelled:
                        result = self._invoke_via_pty(cli_exec, full_prompt, sandbox_dir)
                    raw_output, stderr_output, returncode = result or ("", "", -1)
                except subprocess.TimeoutExpired:
                    raise
                except Exception as exc:  # noqa: BLE001
                    return AIResponse(
                        success=False,
                        error=f"{self.command} 호출 실패: {exc}",
                    )
                if self._cancelled:
                    return AIResponse(
                        success=False, cancelled=True, error="사용자가 요청을 취소했습니다."
                    )
                elapsed_ms = int((time.time() - start_time) * 1000)
                # PTY path 는 stdin/prompt_arg 우회 — 바로 결과 처리로
                if raw_output:
                    code = self.extract_code_from_response(raw_output)
                    if code:
                        code = self.restore_user_strings(code, full_prompt)
                    description = self.extract_description_from_response(raw_output)
                    packages = self.extract_packages_from_code(code) if code else []
                    is_partial = self.detect_partial_response(raw_output)
                    return AIResponse(
                        text=raw_output,
                        code=code,
                        description=description,
                        packages=packages,
                        raw_response=raw_output,
                        response_time_ms=elapsed_ms,
                        success=True,
                        partial=is_partial,
                    )
                else:
                    return AIResponse(
                        raw_response=stderr_output or "응답 없음",
                        response_time_ms=elapsed_ms,
                        success=False,
                        error=cli_error_message(
                            self.command, returncode, stderr_output or "응답 없음"
                        ),
                    )

            # 2026-05-29 (handoff §36 hotfix): Windows CreateProcess 명령어 인자
            # 길이 한계 (~32767). prompt_arg path 만 가능한 CLI (예: agy) 에서 긴
            # prompt 는 invocation 자체 불가 — 사전 차단 + 명확 가이드.
            _CMDLINE_SAFE_LIMIT = 30000  # 명령 + 인자 헤더 여유 두고 30k

            if not self.use_stdin and self.prompt_arg and len(full_prompt) > _CMDLINE_SAFE_LIMIT:
                return AIResponse(
                    success=False,
                    error=(
                        f"{self.command} CLI 는 stdin 으로 prompt 전달 미지원 + "
                        f"명령어 인자 길이 한계 ({_CMDLINE_SAFE_LIMIT} chars) 초과 "
                        f"({len(full_prompt)} chars). 더 짧은 요청으로 시도하거나 "
                        f"OpenAI 호환 API 엔진 (DeepSeek/OpenAI 등 — HTTP, 길이 제한 없음) "
                        f"으로 전환하세요."
                    ),
                )

            # 부모 env + plain output env 합쳐 child 에 주입 (color/TUI 비활성화 유도)
            child_env = {**os.environ, **_PLAIN_OUTPUT_ENV}

            # Path 1: stdin mode (use_stdin=True). 대부분 CLI 의 기본 호출 — 긴 prompt 도 지원.
            if self.use_stdin:
                self._proc = subprocess.Popen(
                    self._build_args(cli_exec),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    encoding="utf-8",
                    cwd=str(sandbox_dir),
                    creationflags=_WIN_NO_CONSOLE_FLAGS,
                    env=child_env,
                )
                try:
                    stdout, stderr = self._proc.communicate(input=full_prompt, timeout=self.timeout)
                    returncode = self._proc.returncode
                    raw_output = (stdout or "").strip()
                    stderr_output = (stderr or "").strip()
                except subprocess.TimeoutExpired:
                    _kill_tree(self._proc)
                    self._proc.communicate()
                    raise
                finally:
                    self._proc = None

            if self._cancelled:
                return AIResponse(
                    success=False, cancelled=True, error="사용자가 요청을 취소했습니다."
                )

            elapsed_ms = int((time.time() - start_time) * 1000)

            # Path 2: prompt_arg mode — stdin 미지원 CLI (agy 등) 의 primary path, 또는
            # stdin 실패 시 fallback. 길이 한계 초과는 위에서 이미 차단됨.
            need_prompt_arg = (not self.use_stdin) or (not raw_output) or (returncode != 0)
            if need_prompt_arg and self.prompt_arg and len(full_prompt) <= _CMDLINE_SAFE_LIMIT:
                self._proc = subprocess.Popen(
                    self._build_args(cli_exec, self.prompt_arg, full_prompt),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    encoding="utf-8",
                    cwd=str(sandbox_dir),
                    creationflags=_WIN_NO_CONSOLE_FLAGS,
                    env=child_env,
                )
                try:
                    stdout, stderr = self._proc.communicate(timeout=self.timeout)
                    returncode = self._proc.returncode
                    raw_output = (stdout or "").strip()
                    stderr_output = (stderr or "").strip()
                except subprocess.TimeoutExpired:
                    _kill_tree(self._proc)
                    self._proc.communicate()
                    raise
                finally:
                    self._proc = None

                if self._cancelled:
                    return AIResponse(
                        success=False, cancelled=True, error="사용자가 요청을 취소했습니다."
                    )
                elapsed_ms = int((time.time() - start_time) * 1000)

            if raw_output and returncode == 0:
                code = self.extract_code_from_response(raw_output)
                if code:
                    code = self.restore_user_strings(code, full_prompt)
                description = self.extract_description_from_response(raw_output)
                packages = self.extract_packages_from_code(code) if code else []
                is_partial = self.detect_partial_response(raw_output)

                return AIResponse(
                    text=raw_output,
                    code=code,
                    description=description,
                    packages=packages,
                    raw_response=raw_output,
                    response_time_ms=elapsed_ms,
                    success=True,
                    partial=is_partial,
                )
            else:
                error_msg = stderr_output or raw_output or "응답 없음"
                return AIResponse(
                    raw_response=error_msg,
                    response_time_ms=elapsed_ms,
                    success=False,
                    error=cli_error_message(self.command, returncode, error_msg),
                )

        except subprocess.TimeoutExpired:
            elapsed_ms = int((time.time() - start_time) * 1000)
            return AIResponse(
                response_time_ms=elapsed_ms,
                success=False,
                error=f"{self.command} 응답 시간 초과 ({self.timeout}초)",
            )

        except Exception as e:
            elapsed_ms = int((time.time() - start_time) * 1000)
            return AIResponse(
                response_time_ms=elapsed_ms,
                success=False,
                error=f"{self.command} 실행 중 예외: {str(e)}",
            )

        finally:
            if sandbox_dir and sandbox_dir.exists():
                try:
                    shutil.rmtree(sandbox_dir, ignore_errors=True)
                except OSError:
                    pass


# Back-compat — 기존 import 경로 유지.
# 2026-05-24: GeminiCLIAdapter 는 CliAIAdapter 의 alias. 기존 config 의
# selected="gemini_cli" + command="gemini" 는 ai_engine 의 alias 매핑 +
# 자동 마이그레이션으로 처리.
GeminiCLIAdapter = CliAIAdapter
