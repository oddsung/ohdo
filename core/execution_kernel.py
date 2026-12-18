# SPDX-License-Identifier: AGPL-3.0-or-later
"""
ExecutionKernel - 영속적 Python 커널 관리자

Jupyter/Colab 방식과 동일하게 한 번 시작된 Python 프로세스를
세션 동안 유지하여 변수 상태(driver, app 등)를 보존합니다.

주요 기능:
  - kernel_worker.py를 서브프로세스로 실행/관리
  - IPC(stdin/stdout)를 통한 코드 블럭 전송 및 결과 수신
  - 실행된 스텝 추적 (어느 스텝까지 실행됐는지)
  - 타임아웃 지원 (reader 스레드 + queue 방식, Windows 호환)
  - 스레드 안전 실행 (threading.Lock)
"""

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from core.secrets import SecretsVault

logger = logging.getLogger(__name__)

# 라이브러리 블럭의 가상 step_id
LIBRARY_BLOCK_STEP_ID = 0
# Initial 블럭 (변수/초기값 setup) 의 가상 step_id — Phase 2.5 단독 실행용.
# 사용자가 driver/options 등을 재정의하고 싶을 때 첫 step 안 돌리고 Initial 만 실행.
INITIAL_BLOCK_STEP_ID = -1


@dataclass
class StepResult:
    """단일 블럭 실행 결과 (workflow_engine.StepResult와 호환 구조)"""

    step_id: int = 0
    success: bool = False
    output: str = ""
    error: Optional[str] = None
    duration_ms: int = 0


def _children_named(parent_pid: int, name: str) -> list[int]:
    """parent_pid 가 직접 띄운 프로세스 가운데 이름이 name 인 것들의 번호 (윈도우 전용, 그 밖은 빈 목록)."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]  # fmt: skip

    found: list[int] = []
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == ctypes.c_void_p(-1).value:
            return []
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(entry))
            while ok:
                if entry.th32ParentProcessID == parent_pid and entry.szExeFile.lower() == name.lower():
                    found.append(int(entry.th32ProcessID))
                ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(entry))
        finally:
            k32.CloseHandle(ctypes.c_void_p(snap))
    except Exception as e:  # noqa: BLE001 — 정리는 되면 좋은 것, 실패해도 종료를 막지 않는다
        logger.debug("자식 프로세스 조회 실패: %s", e)
    return found


def _kill_pid(pid: int) -> None:
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=5, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
    except Exception as e:  # noqa: BLE001
        logger.debug("프로세스 종료 실패 (%s): %s", pid, e)


class ExecutionKernel:
    """
    영속적 Python 커널.

    start() 후 execute_block() 호출로 코드를 순차 실행합니다.
    동일 커널 안에서 실행된 모든 블럭은 같은 네임스페이스를 공유하므로
    이전 블럭에서 생성된 변수/객체를 이후 블럭에서 그대로 사용할 수 있습니다.
    """

    # IPC 프로토콜 센티넬 (kernel_worker.py와 동일해야 함)
    _SENTINEL_END = "<<<EXECUTE_END>>>"
    _RESULT_SUCCESS = "<<<SUCCESS>>>"
    _RESULT_ERROR = "<<<ERROR>>>"
    _RESULT_DONE = "<<<DONE>>>"
    _PING = "<<<PING>>>"
    _PONG = "<<<PONG>>>"
    # ADR 0003 Phase 2-c PR-6 — vault 시크릿 hot reload
    _SET_SECRETS = "<<<SET_SECRETS>>>"
    _SECRETS_OK = "<<<SECRETS_OK>>>"

    def __init__(
        self,
        python_exe: Optional[str] = None,
        default_timeout: int = 60,
        *,
        secrets_vault: Optional["SecretsVault"] = None,
    ):
        """
        Args:
            python_exe: Python 인터프리터 경로. None이면 현재 실행 중인 Python 사용
            default_timeout: execute_block() 기본 타임아웃(초)
            secrets_vault: ADR 0003 Phase 2-b — start() 시 vault 의 모든 시크릿을
                ``OHDO_SECRET_<label>`` 환경변수로 subprocess 에 주입. kernel_worker
                의 ``get_secret()`` helper 가 그 값을 읽음. None 이면 주입 없음
                (vault 가 없는 환경 — 평문 박힌 코드는 그대로 실행, AI 가이드만 효과).
        """
        self.python_exe = python_exe or sys.executable
        self.default_timeout = default_timeout
        self._secrets_vault = secrets_vault

        self._proc: Optional[subprocess.Popen] = None
        self._output_queue: queue.Queue = queue.Queue()
        self._reader_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._executed_steps: list[int] = []
        self.last_step_id: int = -1  # 가장 최근에 실행을 시도한 단계 (브라우저가 어느 단계 뒤의 화면인지)
        # 마지막으로 실행된 라이브러리 블럭 코드의 hash — workflow_engine 이
        # 라이브러리 변경 (예: 새 step 으로 helper 함수 추가) 감지해 재실행 결정.
        # 사용자 보고 (5/5): step 1 시점에 cached 된 후 step 2 의 helper 누락.
        self.library_hash: Optional[str] = None

    # ──────────────────────────────────────
    # 생명주기
    # ──────────────────────────────────────

    def _build_subprocess_env(self) -> dict:
        """kernel_worker subprocess 의 환경변수 dict 구성.

        분리된 메서드 — unit test 가 subprocess 시작 없이 env 내용 검증 가능.

        포함:
          - 부모 환경 전체 copy
          - ``PYTHONIOENCODING=utf-8``, ``PYTHONUNBUFFERED=1`` (출력 인코딩 / 실시간성)
          - ``OHDO_PARENT_PID`` (§4.5 Win11 ForegroundLock 우회 — kernel_worker 가
            매 step 종료 시 ``AllowSetForegroundWindow(parent_pid)`` 호출)
          - ``OHDO_SECRET_<label>`` (ADR 0003 Phase 2-b — vault 의 모든 시크릿.
            kernel_worker 의 ``get_secret()`` helper 가 읽음. vault 미주입이면 생략)
        """
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["OHDO_PARENT_PID"] = str(os.getpid())
        env.pop("OHDO_API_TOKEN", None)  # 자동화가 띄운 프로그램까지 물려받지 않게
        env.pop("OHDO_ELECTRON_PID", None)

        # ADR 0003 Phase 2-b — vault 의 모든 시크릿을 OHDO_SECRET_<label> 환경변수로
        # 주입. kernel_worker 의 get_secret() helper 가 그 값을 읽어 step 코드에
        # 평문 노출 없이 사용. start() 시점에 한 번 주입 — 이후 vault 변경은 다음
        # kernel restart 까지 미반영 (사용자가 시크릿 추가/변경 시 stop + start 권장).
        if self._secrets_vault is not None:
            try:
                all_labels = self._secrets_vault.list(namespace="secret")
                secret_env = self._secrets_vault.get_for_env(all_labels)
                env.update(secret_env)
                if secret_env:
                    logger.info(
                        "ExecutionKernel: vault 시크릿 %d개 환경변수 주입 (%s)",
                        len(secret_env),
                        ", ".join(sorted(lab.label for lab in all_labels)),
                    )
            except Exception as exc:  # noqa: BLE001 — vault 실패가 kernel 시작 막지 X
                logger.warning("ExecutionKernel: vault 주입 실패 (skip) — %s", exc)

        return env

    def start(self) -> None:
        """커널 프로세스를 시작합니다."""
        if self.is_alive:
            return

        # C.3: 이전에 죽은 프로세스 객체와 reader thread 참조 정리.
        # is_alive=False 인 두 경우 — (1) self._proc is None, (2) self._proc.poll() != None.
        # (2) 의 경우 객체 참조만 남아 있으니 None 으로 비워준다. reader thread 는
        # daemon 이라 stdout 닫힘 시 자연 종료되며, 새 thread 가 별도로 시작되어도 큐는
        # 새로 만들어지므로 (line 100) 데이터 충돌 없음.
        self._proc = None
        self._reader_thread = None

        worker_path = Path(__file__).parent / "kernel_worker.py"
        env = self._build_subprocess_env()

        # frozen(PyInstaller) 브리지에선 sys.executable 이 파이썬이 아니라 브리지 exe 다
        # (handoff §92). 이때는 exe 의 런너 모드(--run-kernel-worker, api_server.__main__)
        # 로 번들된 core.kernel_worker 모듈을 실행한다 — frozen 번들엔 kernel_worker.py
        # 가 파일로 존재하지 않아 경로 실행이 불가능하다. python_exe 를 명시적으로 다른
        # 인터프리터로 준 경우는 기존 경로 그대로 (v2/dev 무영향).
        if getattr(sys, "frozen", False) and self.python_exe == sys.executable:
            worker_cmd = [self.python_exe, "--run-kernel-worker"]
        else:
            worker_cmd = [self.python_exe, "-u", str(worker_path)]

        self._proc = subprocess.Popen(
            worker_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,  # stderr를 stdout으로 병합
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            bufsize=1,  # 라인 버퍼 (실시간 출력)
        )
        self._executed_steps = []
        self.last_step_id = -1
        self.library_hash = None
        self._output_queue = queue.Queue()

        # 비동기 reader 스레드 시작 (Windows에서 readline 블로킹 우회)
        self._reader_thread = threading.Thread(
            target=self._read_loop, daemon=True, name=f"KernelReader-{id(self)}"
        )
        self._reader_thread.start()
        logger.info("ExecutionKernel 시작 (PID=%s)", self._proc.pid)

    def stop(self) -> None:
        """커널 프로세스를 종료합니다.

        종료 단계 (C.1):
            1) stdin close → kernel_worker 가 EOF 받고 자발적 종료
            2) wait 0.5s — 못 끝나면 terminate (Unix SIGTERM, Windows TerminateProcess)
            3) wait 1.0s — 못 끝나면 kill (Unix SIGKILL; Windows 에선 terminate 와 동일)
            4) wait 2.0s — 그래도 못 끝나면 좀비 가능성으로 WARNING

        종료 결과는 logger 에 정확히 표시한다 (이전 코드는 좀비여도 "종료" 로그를
        출력하던 거짓 보고를 했음).
        """
        proc = self._proc
        self._proc = None
        self._reader_thread = None
        self._executed_steps = []
        self.last_step_id = -1
        self.library_hash = None

        if proc is not None:
            drivers = _children_named(proc.pid, "chromedriver.exe")
            terminated = self._terminate_proc_gracefully(proc)
            # 실행기가 띄운 크롬 드라이버는 실행기가 끝나도 남아 쌓였다. 드라이버만 끝낸다 —
            # 사용자가 보고 있을 수 있는 크롬 창은 닫지 않는다.
            for pid in drivers:
                _kill_pid(pid)
            if terminated:
                logger.info("ExecutionKernel 종료 (PID=%s)", proc.pid)
            else:
                logger.warning(
                    "ExecutionKernel 강제 종료 실패 — 좀비 프로세스 가능 (PID=%s)",
                    proc.pid,
                )

        # 큐에 종료 센티넬 삽입 (대기 중인 execute_block 해제)
        self._output_queue.put(None)

    @staticmethod
    def _terminate_proc_gracefully(proc: subprocess.Popen) -> bool:
        """프로세스를 단계적으로 종료. 종료가 확정되면 True, 좀비 가능성이면 False."""
        # 1) stdin close — kernel_worker.py 의 _run_loop 가 EOF 받고 break
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except (OSError, ValueError) as e:
            # 이미 닫혔거나 broken pipe — graceful path 가 막힌 것 뿐, kill 로 진행
            logger.debug("stdin close 실패 (무시): %s", e)

        # 2) 자발적 종료 대기
        try:
            proc.wait(timeout=0.5)
            return True
        except subprocess.TimeoutExpired:
            pass

        # 3) terminate (POSIX SIGTERM / Windows TerminateProcess)
        try:
            proc.terminate()
        except (OSError, ProcessLookupError) as e:
            logger.debug("terminate 실패: %s", e)

        try:
            proc.wait(timeout=1.0)
            return True
        except subprocess.TimeoutExpired:
            pass

        # 4) kill — Windows 에선 terminate 와 동일하지만 안전 한 번 더
        try:
            proc.kill()
        except (OSError, ProcessLookupError) as e:
            logger.debug("kill 실패: %s", e)

        try:
            proc.wait(timeout=2.0)
            return True
        except subprocess.TimeoutExpired:
            return False  # 좀비 가능성

    def reset(self) -> None:
        """커널을 재시작합니다 (변수 상태 초기화)."""
        self.stop()
        self.start()

    @property
    def is_alive(self) -> bool:
        """커널 프로세스가 실행 중인지 여부"""
        return self._proc is not None and self._proc.poll() is None

    @property
    def executed_steps(self) -> list[int]:
        """현재 커널 세션에서 실행 완료된 step_id 목록"""
        return list(self._executed_steps)

    # ──────────────────────────────────────
    # 코드 블럭 실행
    # ──────────────────────────────────────

    def push_secrets(self, timeout: float = 5.0) -> bool:
        """ADR 0003 PR-6 — vault 의 현재 시크릿을 kernel_worker 의 os.environ 에
        IPC 로 hot push. 성공 시 True.

        kernel 시작 후 vault.set / delete 가 발생해도 다음 execute_block 에 즉시
        반영되도록 함 — kernel 재시작 불필요. 호출자:
          - ``_execute_locked`` 가 매 블럭 실행 직전 자동 호출 (auto-refresh)
          - ``AppService.refresh_secrets`` 가 명시 호출 (vault.set 직후 등)
        """
        if not self.is_alive or self._secrets_vault is None:
            return False
        with self._lock:
            return self._push_secrets_unlocked(timeout)

    def _push_secrets_unlocked(self, timeout: float = 5.0) -> bool:
        """Lock 보유 상태에서 vault → kernel_worker IPC push 실행.

        IPC: ``<<<SET_SECRETS>>>\\n<json>\\n<<<EXECUTE_END>>>\\n`` →
             ``<<<SECRETS_OK>>>\\n<<<DONE>>>\\n``
        """
        if self._secrets_vault is None or self._proc is None or self._proc.stdin is None:
            return False

        try:
            labels = self._secrets_vault.list(namespace="secret")
            # 읽지 못한 값은 보내지 않는다 — 빈 글자로 보내면 빈 비밀번호를 입력하고 계속 진행했다
            payload = {}
            for lab in labels:
                value = self._secrets_vault.get(lab)
                if value is not None:
                    payload[lab.label] = value
            payload_json = json.dumps(payload, ensure_ascii=False)
            self._proc.stdin.write(self._SET_SECRETS + "\n")
            self._proc.stdin.write(payload_json + "\n")
            self._proc.stdin.write(self._SENTINEL_END + "\n")
            self._proc.stdin.flush()
        except (OSError, ValueError, AttributeError) as exc:
            logger.warning("push_secrets stdin 쓰기 실패: %s", exc)
            return False
        except Exception as exc:  # noqa: BLE001 — vault.list/get 실패 시
            logger.warning("push_secrets payload 생성 실패: %s", exc)
            return False

        deadline = time.time() + timeout
        seen_ok = False
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                logger.warning("push_secrets 응답 timeout (%ss)", timeout)
                return False
            try:
                line = self._output_queue.get(timeout=min(remaining, 1.0))
            except queue.Empty:
                continue
            if line is None:
                # 프로세스 종료 — 더 이상 IPC 불가
                return False
            if line == self._SECRETS_OK:
                seen_ok = True
            elif line == self._RESULT_DONE:
                return seen_ok
            elif line == self._RESULT_ERROR:
                # kernel 측 에러 — DONE 까지 마저 읽어 큐 비움
                while True:
                    try:
                        rest = self._output_queue.get(timeout=0.5)
                    except queue.Empty:
                        break
                    if rest is None or rest == self._RESULT_DONE:
                        break
                return False
            # 그 외 라인 (예상 외) 은 silently drop

    def execute_block(
        self,
        code: str,
        step_id: int = -1,
        timeout: Optional[int] = None,
        silent: bool = False,
    ) -> StepResult:
        """
        코드 블럭을 커널에서 실행합니다.

        Args:
            code: 실행할 Python 코드
            step_id: 스텝 ID (-1이면 추적 안 함, 0이면 라이브러리 블럭)
            timeout: 타임아웃(초). None이면 default_timeout 사용
            silent: True이면 출력을 StepResult에 포함하지 않음 (silent replay용)

        Returns:
            StepResult
        """
        if not self.is_alive:
            return StepResult(
                step_id=step_id,
                success=False,
                error="커널이 실행 중이 아닙니다. start()를 먼저 호출하세요.",
            )

        with self._lock:
            return self._execute_locked(code, step_id, timeout, silent)

    def execute_if_idle(self, code: str, timeout: int) -> Optional[StepResult]:
        """다른 블럭이 실행 중이면 기다리지 않고 None. 기록(executed_steps)에 남지 않는다."""
        if not self.is_alive or not self._lock.acquire(blocking=False):
            return None
        try:
            return self._execute_locked(code, -1, timeout, False)
        finally:
            self._lock.release()

    def ping(self, timeout: float = 3.0) -> bool:
        """커널 프로세스가 응답하는지 확인합니다."""
        if not self.is_alive:
            return False
        result = self.execute_block(self._PING, step_id=-1, timeout=int(timeout))
        return result.success

    # ──────────────────────────────────────
    # 내부 구현
    # ──────────────────────────────────────

    def _read_loop(self) -> None:
        """stdout을 비동기로 읽어 큐에 삽입하는 reader 스레드"""
        proc = self._proc
        try:
            while proc and proc.poll() is None:
                line = proc.stdout.readline()
                if not line:
                    break
                self._output_queue.put(line.rstrip("\r\n"))
        except (OSError, ValueError) as e:
            # ValueError: I/O on closed file (정상 종료 경로)
            # OSError: Windows 에서 broken pipe / Unix 에서 EBADF
            logger.debug("KernelReader 정상 종료: %s", e)
        finally:
            # 프로세스 종료 신호
            self._output_queue.put(None)

    def _execute_locked(
        self,
        code: str,
        step_id: int,
        timeout: Optional[int],
        silent: bool,
    ) -> StepResult:
        """Lock 내부에서 실행되는 실제 실행 로직"""
        start_time = time.time()
        t = timeout if timeout is not None else self.default_timeout
        if step_id >= 1:
            self.last_step_id = step_id

        # PING 명령이면 코드 대신 PING 센티넬 전송
        actual_code = self._PING if code.strip() == self._PING else code

        # ADR 0003 PR-6 — vault 가 있으면 매 실행 직전 시크릿 hot push.
        # kernel 시작 후 vault.set 한 시크릿도 다음 블럭에 즉시 반영됨 (재시작 X).
        # PING 은 스킵 — health check 만으로 시크릿 동기화 부담 X.
        if self._secrets_vault is not None and actual_code != self._PING:
            try:
                self._push_secrets_unlocked(timeout=5.0)
            except Exception as exc:  # noqa: BLE001 — push 실패해도 실행 진행
                logger.warning("auto push_secrets 실패 (실행 계속): %s", exc)

        try:
            # stdin으로 코드 전송
            self._proc.stdin.write(actual_code + "\n")
            self._proc.stdin.write(self._SENTINEL_END + "\n")
            self._proc.stdin.flush()
        except (OSError, ValueError, AttributeError) as e:
            # OSError: broken pipe (커널이 죽음) / ValueError: closed file
            # AttributeError: self._proc 가 race 로 None 이 된 경우
            return StepResult(
                step_id=step_id,
                success=False,
                error=f"커널 stdin 쓰기 오류: {e}",
                duration_ms=int((time.time() - start_time) * 1000),
            )

        # 결과 수신 (RESULT_DONE까지 읽기)
        output_lines = []
        success = True
        deadline = time.time() + t

        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                self.stop()  # 응답 없는 커널 강제 종료
                return StepResult(
                    step_id=step_id,
                    success=False,
                    output="" if silent else "\n".join(output_lines).strip()[-4000:],
                    error=f"실행 시간 초과: 이 단계가 {t}초 안에 끝나지 않아 중단했습니다. 더 오래 걸리는 "
                    "작업이면 설정에서 '단계 최대 실행 시간'을 늘리세요.",
                    duration_ms=int((time.time() - start_time) * 1000),
                )

            try:
                line = self._output_queue.get(timeout=min(remaining, 1.0))
            except queue.Empty:
                # 타임아웃 재확인
                if time.time() >= deadline:
                    self.stop()
                    return StepResult(
                        step_id=step_id,
                        success=False,
                        output="" if silent else "\n".join(output_lines).strip()[-4000:],
                    error=f"실행 시간 초과: 이 단계가 {t}초 안에 끝나지 않아 중단했습니다. 더 오래 걸리는 "
                    "작업이면 설정에서 '단계 최대 실행 시간'을 늘리세요.",
                        duration_ms=int((time.time() - start_time) * 1000),
                    )
                continue

            if line is None:
                # 프로세스 종료 신호
                return StepResult(
                    step_id=step_id,
                    success=False,
                    error="커널 프로세스가 예기치 않게 종료되었습니다.",
                    duration_ms=int((time.time() - start_time) * 1000),
                )

            if line == self._RESULT_DONE:
                break
            elif line == self._RESULT_SUCCESS or line == self._PONG:
                success = True
            elif line == self._RESULT_ERROR:
                success = False
            else:
                output_lines.append(line)

        elapsed_ms = int((time.time() - start_time) * 1000)
        output_text = "\n".join(output_lines).strip()

        # 성공 시 실행 스텝 기록
        if success and step_id >= 0:
            if step_id not in self._executed_steps:
                self._executed_steps.append(step_id)

        if success:
            return StepResult(
                step_id=step_id,
                success=True,
                output="" if silent else output_text,
                duration_ms=elapsed_ms,
            )
        else:
            return StepResult(
                step_id=step_id,
                success=False,
                output="" if silent else output_text.split("\n")[0] if output_text else "",
                error=output_text,
                duration_ms=elapsed_ms,
            )
