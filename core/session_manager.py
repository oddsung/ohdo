# SPDX-License-Identifier: AGPL-3.0-or-later
"""
세션 매니저

세션 JSON 파일의 생성, 읽기, 수정, 삭제, 목록 조회를 담당합니다.
각 세션은 data/sessions/{session_id}/ 폴더에 저장됩니다.
"""

import json
import logging
import os
import re
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from .package_names import PIP_NAMES
from .ui_text import tr


def _task_gone() -> str:
    return tr("작업을 찾을 수 없습니다. 이미 지워졌을 수 있습니다.", "This task was not found. It may have been deleted.")

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────


@dataclass
class CaptureInfo:
    """캡처 이미지 정보"""

    type: str = "screen"  # "screen" | "object"
    path: str = ""  # 상대 경로
    timestamp: str = ""
    resolution: str = ""
    selector_info: Optional[dict] = None  # 객체 선택 정보


@dataclass
class PromptLog:
    """AI 프롬프트/응답 로그"""

    system_prompt: str = ""
    full_prompt: str = ""
    raw_response: str = ""
    tokens_used: int = 0
    response_time_ms: int = 0


@dataclass
class ExecutionResult:
    """코드 실행 결과"""

    success: bool = False
    output: str = ""
    error: Optional[str] = None
    duration_ms: int = 0
    error_screenshot: Optional[str] = None


@dataclass
class ConversationMessage:
    """대화 메시지"""

    role: str = ""  # "user" | "assistant" | "system"
    content: str = ""
    timestamp: str = ""


@dataclass
class Step:
    """워크플로우의 하나의 스텝"""

    step_id: int = 0
    status: str = "pending"  # "pending" | "completed" | "failed"
    created_at: str = ""
    conversation: list = field(default_factory=list)
    generated_code: str = ""
    required_packages: list = field(default_factory=list)
    captures: list = field(default_factory=list)
    prompt_log: Optional[dict] = None
    execution_result: Optional[dict] = None
    # import 분리 필드 (Phase 1)
    step_code: str = ""  # 이 스텝만의 로직 (import 제외)
    step_imports: list = field(default_factory=list)  # 이 스텝이 추가한 import 문
    # Step 후 대기시간 (ms). None 이면 settings.execution.step_delay_ms 사용 (default).
    # 양수면 이 step 만 override.
    wait_after_ms: Optional[int] = None
    # D3 (UI redesign): 사용자 요청과 AI 설명을 코드와 분리 저장.
    # 새 UI v2 의 step 카드가 "👤 사용자 요청 / 🤖 AI 설명 / 💻 코드" 통합 표시에 사용.
    # 기존 v1 은 conversation 리스트에서 같은 정보 추출 — 양쪽 호환.
    user_request: str = ""
    ai_description: str = ""
    # G7-B (Phase 1.8): code_validator.validate_step_code 의 결과 메타. 차단 X.
    # 각 원소: {"kind": "syntax"|"redefined_var"|"missing_try"|"import_misplaced",
    #          "message": str, "line": int}. UI 표시 / 재생성은 G7-C/D.
    validation_warnings: list = field(default_factory=list)
    # PR-19d (2026-05-24): 작업 녹화 step 의 element 메타 보존. recorder_transform
    # 이 batch 의 첫 click element_meta (control_type / name / automation_id /
    # class_name / window_title / hwnd / process_id / exe_name / rect /
    # is_password_field) 를 그대로 저장. AI 재생성 시 element_context 로 변환되어
    # selector / 창 정보가 전달됨. 녹화로 생성 안 된 step (사용자 채팅 path) 은
    # None — 기존 _pending_elements (F3 picker) path 그대로 동작.
    element_meta: Optional[dict] = None


@dataclass
class Session:
    """하나의 RPA 세션 (워크플로우)"""

    session_id: str = ""
    version: str = "2.0"
    created_at: str = ""
    updated_at: str = ""
    title: str = ""
    description: str = ""
    project_type: str = "desktop"  # "desktop" | "web"
    folder: str = ""  # 목록에서 묶어 보여 줄 폴더 이름 (빈 값 = 폴더 없음). 화면 표시용 이름표일 뿐 디스크 경로가 아니다

    settings: dict = field(
        default_factory=lambda: {
            "ai_engine": "gemini_cli",
            "image_quality": 60,
            # step_delay_ms: None = 글로벌 settings.execution.step_delay_ms 사용 (default)
            # int = 이 세션만의 default (개별 step 의 wait_after_ms 보다 낮은 우선순위)
            "step_delay_ms": None,
        }
    )

    steps: list = field(default_factory=list)

    workflow_metadata: dict = field(
        default_factory=lambda: {
            "total_steps": 0,
            "completed_steps": 0,
            "total_execution_time_ms": 0,
            "ai_total_tokens": 0,
            "run_count": 0,
        }
    )

    # PR-19f (2026-05-24): 작업 녹화로 commit 된 step 들의 metadata 리스트.
    # 한 세션에 여러 번 녹화 append 가능 — 각 commit_recording 호출이 하나의 entry
    # 추가. 사후 분석/디버깅 용 (raw event count, 녹화 시간, transform 결과 step 수,
    # 사용된 transform options 등). 녹화 안 거친 세션 (수동 채팅 path) 은 빈 list.
    # 각 entry 형식: {recording_session_id, started_at, stopped_at, duration_sec,
    # raw_event_count, transformed_step_count, committed_step_ids, opts}.
    recording_meta: list = field(default_factory=list)


@dataclass
class SessionSummary:
    """세션 목록 표시용 요약 정보"""

    session_id: str
    title: str
    description: str
    project_type: str
    created_at: str
    updated_at: str
    total_steps: int
    completed_steps: int
    folder: str = ""


# ──────────────────────────────────────────────
# 세션 매니저
# ──────────────────────────────────────────────


def _retry_locked(fn, timeout: float = 3.0):
    """Windows 에서 다른 스레드가 파일을 열고 있는 짧은 순간(PermissionError)만 다시 시도한다."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


class SessionDamaged(Exception):
    """세션 파일이 손상되어 열 수 없다."""

    def __init__(self, session_id: str):
        super().__init__("이 작업의 파일이 손상되어 열 수 없습니다. 지운 뒤 새로 만들어 주세요.")
        self.session_id = session_id


def _session_from(data) -> "Session":
    """session.json 의 내용 → Session. 모양이 맞지 않으면 ValueError."""
    if not isinstance(data, dict) or not data.get("session_id"):
        raise ValueError(tr("내보낸 작업 파일(session.json)의 모양이 맞지 않습니다.", "The exported task file (session.json) is not in the expected form."))
    session = Session(**{k: v for k, v in data.items() if k in Session.__dataclass_fields__})
    if not isinstance(session.steps, list) or not all(isinstance(s, dict) for s in session.steps):
        raise ValueError(tr("내보낸 작업 파일에 단계 목록이 없습니다.", "The exported task file has no list of steps."))
    if not isinstance(session.workflow_metadata, dict):
        session.workflow_metadata = {}
    if not isinstance(session.title, str) or not session.title.strip():
        session.title = "제목 없음"
    session.folder = clean_folder(session.folder)
    return session


def clean_folder(name) -> str:
    """폴더 이름 다듬기 — 글자가 아니면 빈 값, 줄바꿈·앞뒤 공백 제거, 40자까지."""
    if not isinstance(name, str):
        return ""
    return " ".join(name.split())[:40]


class SessionManager:
    """
    세션 JSON 파일 CRUD 관리자.

    세션은 다음 경로에 저장됩니다:
        data/sessions/{session_id}/
            ├── session.json
            ├── captures/
            └── scripts/
    """

    def __init__(self, data_dir: Optional[Path] = None):
        """
        Args:
            data_dir: data 디렉터리 경로. None이면 프로젝트 기본 경로 사용
        """
        if data_dir is None:
            data_dir = Path(__file__).parent.parent / "data"
        self.sessions_dir = data_dir / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def create_session(
        self, title: str, project_type: str = "desktop", description: str = ""
    ) -> Session:
        """
        새로운 세션을 생성합니다.

        Args:
            title: 세션 제목
            project_type: "desktop" 또는 "web"
            description: 세션 설명
        """
        now = datetime.now().isoformat()
        session = Session(
            session_id=str(uuid.uuid4()),
            created_at=now,
            updated_at=now,
            title=title,
            description=description,
            project_type=project_type,
        )

        # 세션 폴더 구조 생성
        session_dir = self.sessions_dir / session.session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / "captures").mkdir(exist_ok=True)
        (session_dir / "scripts").mkdir(exist_ok=True)

        # 즉시 저장
        self.save_session(session)
        logger.info(f"새 세션 생성: {title} ({session.session_id})")

        return session

    def _folder(self, session_id: str, base: "Path | None" = None) -> Path:
        """세션 번호 → 폴더. 번호에 경로가 섞여 있으면(\\ / : ..) 없는 세션으로 본다 —
        그대로 이어 붙이면 저장소 밖의 폴더를 읽거나 지울 수 있다."""
        if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", session_id):
            raise FileNotFoundError(_task_gone())
        return (base or self.sessions_dir) / session_id

    def save_session(self, session: Session):
        """세션을 JSON 파일로 저장합니다."""
        # 실행 결과(status)만 바꾸고 저장하는 경로가 있어, 목록의 '완료/전체' 가 0/N 으로
        # 남았다(실측 2026-12-16) — 저장 시점에 항상 다시 센다.
        self._update_step_metadata(session)
        session.updated_at = datetime.now().isoformat()

        session_dir = self._folder(session.session_id)
        session_dir.mkdir(parents=True, exist_ok=True)

        session_file = session_dir / "session.json"
        data = asdict(session)

        # 다 쓴 뒤 한 번에 바꾼다 — 쓰는 도중에 다른 요청이 읽으면 잘린 JSON 을 읽어 오류가 났다
        # (실측 2026-12-17: 저장과 겹친 읽기 63회 중 38회 실패). 저장 중 종료돼도 원본이 남는다.
        tmp = session_dir / f"session.{uuid.uuid4().hex}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            _retry_locked(lambda: os.replace(tmp, session_file))
        finally:
            tmp.unlink(missing_ok=True)

        logger.debug(f"세션 저장: {session.session_id}")

    def load_session(self, session_id: str) -> Session:
        """세션 JSON 파일을 읽어 Session 객체로 반환합니다."""
        session_file = self._folder(session_id) / "session.json"

        if not session_file.exists():
            raise FileNotFoundError(_task_gone())

        try:
            data = json.loads(_retry_locked(lambda: session_file.read_text(encoding="utf-8")))
            session = _session_from(data)
        except (ValueError, TypeError, AttributeError) as e:
            raise SessionDamaged(session_id) from e

        logger.info(f"세션 로드: {session.title} ({session_id})")
        return session

    def list_sessions(self) -> list[SessionSummary]:
        """저장된 모든 세션의 요약 목록을 반환합니다."""
        summaries = []

        for session_dir in self.sessions_dir.iterdir():
            if not session_dir.is_dir():
                continue
            session_file = session_dir / "session.json"
            if not session_file.exists():
                continue

            try:
                data = json.loads(_retry_locked(lambda f=session_file: f.read_text(encoding="utf-8")))

                metadata = data.get("workflow_metadata") or {}
                summaries.append(
                    SessionSummary(
                        session_id=session_dir.name,
                        title=str(data.get("title") or "제목 없음"),
                        description=str(data.get("description") or ""),
                        project_type=str(data.get("project_type") or "desktop"),
                        created_at=str(data.get("created_at") or ""),
                        updated_at=str(data.get("updated_at") or ""),
                        total_steps=int(metadata.get("total_steps") or len(data.get("steps") or [])),
                        completed_steps=int(metadata.get("completed_steps") or 0),
                        folder=clean_folder(data.get("folder")),
                    )
                )
            except Exception as e:  # noqa: BLE001 — 손상된 파일 하나 때문에 목록 전체가 사라지면 안 된다
                logger.warning(f"세션 파일 읽기 실패: {session_file} - {e}")

        # 최신순 정렬
        summaries.sort(key=lambda s: s.updated_at, reverse=True)
        return summaries

    def delete_session(self, session_id: str):
        """세션 폴더 전체를 삭제합니다."""
        import gc
        import time

        session_dir = self._folder(session_id)
        if not session_dir.exists():
            logger.warning(f"삭제할 세션을 찾을 수 없습니다: {session_id}")
            return

        # subprocess가 CWD로 scripts/ 폴더를 잡고 있을 수 있으므로 GC 후 재시도
        gc.collect()

        last_error = None
        for attempt in range(3):
            try:
                shutil.rmtree(session_dir)
                logger.info(f"세션 삭제: {session_id}")
                return
            except PermissionError as e:
                last_error = e
                logger.warning(f"세션 삭제 재시도 {attempt + 1}/3 (파일 사용 중): {e}")
                gc.collect()
                time.sleep(0.5)

        # 최종 실패: 삭제 가능한 파일만이라도 정리
        logger.error(f"세션 폴더 삭제 실패 (일부 파일 사용 중): {last_error}")
        try:
            shutil.rmtree(session_dir, ignore_errors=True)
        except Exception:
            pass

    # ── 휴지통 — 지운 세션은 30일 동안 되살릴 수 있다 ──

    @property
    def trash_dir(self) -> Path:
        return self.sessions_dir.parent / "trash"

    def trash_session(self, session_id: str) -> None:
        """세션 폴더를 휴지통으로 옮긴다 (되돌리기용)."""
        src = self._folder(session_id)
        if not src.exists():
            raise FileNotFoundError(_task_gone())
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        dst = self._folder(session_id, self.trash_dir)
        if dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        _retry_locked(lambda: os.replace(src, dst))
        os.utime(dst)  # 지운 시각 — purge_trash 가 본다

    def restore_session(self, session_id: str) -> Session:
        src, dst = self._folder(session_id, self.trash_dir), self._folder(session_id)
        if not src.exists():
            raise FileNotFoundError(tr("되살릴 작업이 휴지통에 없습니다.", "The task to restore is no longer in the trash."))
        if dst.exists():
            raise ValueError(tr("같은 작업이 이미 있습니다.", "The same task already exists."))
        _retry_locked(lambda: os.replace(src, dst))
        return self.load_session(session_id)

    def purge_trash(self, days: int = 30) -> int:
        """휴지통에서 days 일이 지난 세션을 완전히 지운다."""
        if not self.trash_dir.exists():
            return 0
        limit, removed = datetime.now().timestamp() - days * 86400, 0
        for folder in self.trash_dir.iterdir():
            if folder.is_dir() and folder.stat().st_mtime < limit:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        return removed

    # ── 캡처 그림 ──

    @staticmethod
    def used_captures(session: Session) -> set[str]:
        """단계의 첨부나 코드에서 쓰는 캡처 파일 이름."""
        used: set[str] = set()
        for step in session.steps:
            s = step if isinstance(step, dict) else asdict(step)
            used |= {re.split(r"[\\/]", str(c))[-1] for c in s.get("captures") or []}
            used |= set(re.findall(r"[\w.\-]+\.(?:png|jpe?g|bmp)", s.get("step_code") or "", re.I))
        return used

    def remove_unused_captures(self, session: Session, names) -> list[str]:
        """names 중 어느 단계도 쓰지 않는 캡처 파일을 지운다."""
        used, removed = self.used_captures(session), []
        for name in names:
            name = re.split(r"[\\/]", str(name))[-1]
            path = self.sessions_dir / session.session_id / "captures" / name
            if name and name not in used and path.is_file():
                try:
                    path.unlink()
                    removed.append(name)
                except OSError:
                    pass
        return removed

    def copy_step(self, session: Session, step_id: int) -> int:
        """단계를 바로 아래에 복사한다. 실행 결과는 빼고, 캡처 그림은 같은 파일을 함께 쓴다."""
        for i, s in enumerate(session.steps):
            data = s if isinstance(s, dict) else asdict(s)
            if data.get("step_id") == step_id:
                new = json.loads(json.dumps(data, ensure_ascii=False))
                new.update(status="pending", execution_result=None, created_at=datetime.now().isoformat())
                session.steps.insert(i + 1, new)
                self._renumber_steps(session)
                self.save_session(session)
                return i + 2
        raise FileNotFoundError(tr("단계를 찾을 수 없습니다. 이미 지워졌을 수 있습니다.", "This step was not found. It may have been deleted."))

    def import_steps(self, session: Session, source: Session) -> int:
        """다른 작업의 단계를 이 작업의 끝에 복사해 붙인다 → 붙인 단계 수.

        실행 결과는 빼고(아직 실행하지 않은 상태), 단계가 쓰는 캡처 그림은 이 작업의 폴더로 함께 복사한다.
        복사이므로 원본을 나중에 고쳐도 이 작업은 바뀌지 않는다.
        """
        import shutil

        if source.session_id == session.session_id:
            raise ValueError(tr("같은 작업의 단계는 가져올 수 없습니다.", "Steps cannot be brought in from the same task."))
        added = []
        for s in source.steps:
            data = s if isinstance(s, dict) else asdict(s)
            new = json.loads(json.dumps(data, ensure_ascii=False))
            new.update(status="pending", execution_result=None, created_at=datetime.now().isoformat())
            new["captures"] = [
                str(c).replace(source.session_id, session.session_id) for c in new.get("captures") or []
            ]
            added.append(new)
        if not added:
            return 0
        src_dir = self._folder(source.session_id) / "captures"
        dst_dir = self.get_captures_dir(session.session_id)
        for name in self.used_captures(source):
            src = src_dir / name
            if src.is_file() and not (dst_dir / name).exists():
                try:
                    shutil.copy2(src, dst_dir / name)
                except OSError as e:
                    logger.warning(f"캡처 복사 실패: {src} - {e}")
        session.steps.extend(added)
        self._renumber_steps(session)
        self._update_step_metadata(session)
        self.save_session(session)
        return len(added)

    def add_step(self, session: Session, step: Step):
        """세션에 새로운 스텝을 추가하고 저장합니다."""
        step.step_id = len(session.steps) + 1
        if not step.created_at:
            step.created_at = datetime.now().isoformat()

        session.steps.append(asdict(step))
        session.workflow_metadata["total_steps"] = len(session.steps)

        # 완료 스텝 수 업데이트
        completed = sum(
            1
            for s in session.steps
            if (s.get("status") if isinstance(s, dict) else s.status) == "completed"
        )
        session.workflow_metadata["completed_steps"] = completed

        self.save_session(session)
        logger.info(f"스텝 추가: #{step.step_id} ({session.session_id})")

    def update_step(self, session: Session, step_id: int, updates: dict):
        """특정 스텝의 정보를 업데이트합니다."""
        for i, step in enumerate(session.steps):
            if isinstance(step, dict):
                if step.get("step_id") == step_id:
                    step.update(updates)
                    break
            else:
                # dataclass → dict으로 교체하여 업데이트 내용 반영
                step_dict = asdict(step)
                if step_dict.get("step_id") == step_id:
                    step_dict.update(updates)
                    session.steps[i] = step_dict
                    break

        self.save_session(session)

    def delete_step(self, session: Session, step_id: int) -> bool:
        """
        특정 스텝을 삭제하고 step_id를 재정렬합니다.

        Returns:
            삭제 성공 여부
        """
        original_len = len(session.steps)

        session.steps = [
            s
            for s in session.steps
            if (s.get("step_id") if isinstance(s, dict) else s.step_id) != step_id
        ]

        if len(session.steps) == original_len:
            logger.warning(f"삭제할 스텝을 찾을 수 없습니다: #{step_id}")
            return False

        # step_id 재정렬 (1부터 시작)
        self._renumber_steps(session)
        self._update_step_metadata(session)
        self.save_session(session)

        logger.info(f"스텝 삭제: #{step_id} ({session.session_id})")
        return True

    def insert_step(
        self, session: Session, after_step_id: int, code: str = "", description: str = "삽입된 스텝"
    ) -> int:
        """
        특정 스텝 뒤에 새 스텝을 삽입합니다.

        Args:
            session: 대상 세션
            after_step_id: 이 스텝 다음에 삽입
            code: 삽입할 코드 (빈 문자열이면 빈 스텝)
            description: 스텝 설명

        Returns:
            삽입된 스텝의 새 step_id
        """
        # 삽입 위치 찾기
        insert_idx = 0
        for i, s in enumerate(session.steps):
            sid = s.get("step_id") if isinstance(s, dict) else s.step_id
            if sid == after_step_id:
                insert_idx = i + 1
                break

        new_step = asdict(
            Step(
                step_id=0,  # 재정렬에서 설정됨
                status="pending",
                created_at=datetime.now().isoformat(),
                generated_code=code,
                conversation=[
                    {
                        "role": "system",
                        "content": description,
                        "timestamp": datetime.now().isoformat(),
                    }
                ],
            )
        )

        session.steps.insert(insert_idx, new_step)

        # step_id 재정렬
        self._renumber_steps(session)
        self._update_step_metadata(session)
        self.save_session(session)

        new_id = insert_idx + 1
        logger.info(f"스텝 삽입: after #{after_step_id} → new #{new_id} ({session.session_id})")
        return new_id

    def move_step(self, session: Session, step_id: int, direction: str) -> bool:
        """
        스텝을 위/아래로 이동합니다.

        Args:
            session: 대상 세션
            step_id: 이동할 스텝 ID
            direction: "up" 또는 "down"

        Returns:
            이동 성공 여부
        """
        # 스텝 인덱스 찾기
        target_idx = None
        for i, s in enumerate(session.steps):
            sid = s.get("step_id") if isinstance(s, dict) else s.step_id
            if sid == step_id:
                target_idx = i
                break

        if target_idx is None:
            logger.warning(f"이동할 스텝을 찾을 수 없습니다: #{step_id}")
            return False

        if direction == "up" and target_idx > 0:
            swap_idx = target_idx - 1
        elif direction == "down" and target_idx < len(session.steps) - 1:
            swap_idx = target_idx + 1
        else:
            logger.warning(f"스텝을 더 이상 이동할 수 없습니다: #{step_id} {direction}")
            return False

        # 위치 교환
        session.steps[target_idx], session.steps[swap_idx] = (
            session.steps[swap_idx],
            session.steps[target_idx],
        )

        # step_id 재정렬
        self._renumber_steps(session)
        self.save_session(session)

        logger.info(f"스텝 이동: #{step_id} {direction} ({session.session_id})")
        return True

    def _renumber_steps(self, session: Session):
        """스텝 ID를 1부터 순차적으로 재정렬합니다."""
        for i, step in enumerate(session.steps):
            if isinstance(step, dict):
                step["step_id"] = i + 1
            else:
                step.step_id = i + 1

    def _update_step_metadata(self, session: Session):
        """스텝 메타데이터를 업데이트합니다."""
        session.workflow_metadata["total_steps"] = len(session.steps)
        completed = sum(
            1
            for s in session.steps
            if (s.get("status") if isinstance(s, dict) else s.status) == "completed"
        )
        session.workflow_metadata["completed_steps"] = completed

    def get_session_dir(self, session_id: str) -> Path:
        """세션 디렉터리 경로를 반환합니다."""
        return self._folder(session_id)

    def get_captures_dir(self, session_id: str) -> Path:
        """세션의 캡처 이미지 디렉터리 경로를 반환합니다."""
        captures_dir = self._folder(session_id) / "captures"
        captures_dir.mkdir(parents=True, exist_ok=True)
        return captures_dir

    def get_scripts_dir(self, session_id: str) -> Path:
        """세션의 스크립트 디렉터리 경로를 반환합니다."""
        scripts_dir = self._folder(session_id) / "scripts"
        scripts_dir.mkdir(parents=True, exist_ok=True)
        return scripts_dir

    @staticmethod
    def _step_title(step: dict) -> str:
        """단계의 요청 문장 (옛 세션은 conversation 에 있다)."""
        if step.get("user_request"):
            return " ".join(step["user_request"].split())
        for msg in step.get("conversation") or []:
            if isinstance(msg, dict) and msg.get("role") == "user":
                return " ".join((msg.get("content") or "").split())
        return ""

    def export_workflow(self, session: Session) -> str:
        """
        세션의 모든 스텝 코드를 하나의 독립 실행 가능한 Python 파일로 결합합니다.

        Returns:
            결합된 Python 코드 문자열
        """
        from core.import_manager import assemble_script, extract_imports, merge_imports
        from core.workflow_engine import with_runtime_helpers

        # 주석으로 적는다 — 문서 문자열에 넣으면 제목의 \\U, \\x, 따옴표 때문에 문법 오류가 났다
        title = " ".join(str(session.title).split())
        header = (
            "#!/usr/bin/env python3\n"
            f"# ohdo 로 만든 자동화: {title}\n"
            f"# 만든 날: {session.created_at}\n"
            f"# 단계 수: {len(session.steps)}\n"
        )

        all_imports = []
        step_entries = []  # (step_id, task_name, code) 튜플 리스트

        for step_data in session.steps:
            step = step_data if isinstance(step_data, dict) else asdict(step_data)

            # step_code/step_imports가 있으면 사용, 없으면 generated_code에서 추출
            step_imports = step.get("step_imports", [])
            step_code = step.get("step_code", "")

            if step_code:
                all_imports.append(step_imports)
                body = step_code
            else:
                code = step.get("generated_code", "")
                if code:
                    imports, body = extract_imports(code)
                    all_imports.append(imports)
                else:
                    continue

            task_name = self._step_title(step) or f"작업 {step.get('step_id', '?')}"

            step_entries.append((step.get("step_id", 0), task_name, body))

        merged_imports = merge_imports(all_imports)
        script_body = assemble_script(merged_imports, step_entries)

        return header + "\n" + with_runtime_helpers(script_body)

    def export_as_project(
        self,
        session: Session,
        output_dir: Path,
        settings: dict = None,
        ai_generated_readme: str = None,
    ) -> Path:
        """
        세션 워크플로우를 독립 실행 가능한 프로젝트 폴더로 내보냅니다.

        생성 구조:
            {output_dir}/
            ├── main.py              # 실행 가능한 메인 코드
            ├── requirements.txt     # 필요 패키지 목록
            ├── README.md            # 프로젝트 설명 및 실행 가이드
            ├── run.bat              # 윈도우 실행 스크립트
            ├── session.json         # import_session_folder 로 재가져오기 위한 메타
            ├── captures/            # 스크린샷 (있을 때)
            └── scripts/             # 원본 스크립트 (있을 때)

        Args:
            session: 내보낼 세션
            output_dir: 출력 프로젝트 폴더 경로
            settings: output_project 설정 (settings.json)
            ai_generated_readme: AI가 생성한 README 내용 (선택)

        Returns:
            생성된 프로젝트 폴더 경로
        """
        if settings is None:
            settings = {}

        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # ── 1. main.py 생성 ──
        main_code = self.export_workflow(session)
        (output_dir / "main.py").write_text(main_code, encoding="utf-8")
        logger.info(f"main.py 생성 완료: {output_dir / 'main.py'}")

        # ── 2. requirements.txt 생성 ──
        # run.bat 이 이 파일로 설치하므로 항상 만든다 (없으면 내보낸 프로그램이 실행되지 않는다)
        packages = self._collect_all_packages(session)
        req_content = self._generate_requirements(packages)
        (output_dir / "requirements.txt").write_text(req_content, encoding="utf-8")
        logger.info(f"requirements.txt 생성 완료 ({len(packages)}개 패키지)")

        # ── 3. README.md 생성 ──
        if settings.get("auto_readme", True):
            if ai_generated_readme:
                readme_content = ai_generated_readme
            else:
                readme_content = self._generate_default_readme(session, packages)
            (output_dir / "README.md").write_text(readme_content, encoding="utf-8")
            logger.info("README.md 생성 완료")

        # ── 4. run.bat 실행 스크립트 생성 ──
        if settings.get("include_run_script", True):
            bat_content = self._generate_run_script(session.title)
            (output_dir / "run.bat").write_bytes(bat_content.replace("\n", "\r\n").encode("utf-8"))
            logger.info("run.bat 생성 완료")

        # ── 5. session.json + captures/ + scripts/ — import_session_folder 재가져오기용 ──
        # export 폴더가 실행 가능 + 백업/이전 가능 (다른 PC) 둘 다 cover.
        # session.json 안 절대 경로는 import 시 새 session_id 로 자동 재작성됨.
        src_dir = self.sessions_dir / session.session_id
        src_session_json = src_dir / "session.json"
        if src_session_json.exists():
            # 저장값 미리보기는 이 PC 의 사용자에게 보여 주려는 것 — 남에게 줄 폴더에는 넣지 않는다
            from .saved_preview import without_preview

            data = without_preview(json.loads(src_session_json.read_text(encoding="utf-8")))
            # 이 PC 에서 실행한 결과(화면에서 읽은 값·오류 글)도 넣지 않는다 — 남에게 주는 폴더다
            for step in data.get("steps") or []:
                if isinstance(step, dict):
                    step["execution_result"] = None
                    step["status"] = "pending"
            (output_dir / "session.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            for sub in ("captures", "scripts"):
                src_sub = src_dir / sub
                if src_sub.exists() and src_sub.is_dir():
                    dst_sub = output_dir / sub
                    if dst_sub.exists():
                        shutil.rmtree(dst_sub, ignore_errors=True)
                    if sub == "captures":  # 쓰지 않는 캡처(다른 화면이 찍혔을 수 있다)는 내보내지 않는다
                        names = [n for n in self.used_captures(session) if (src_sub / n).is_file()]
                        if names:
                            dst_sub.mkdir(parents=True)
                        for n in names:
                            shutil.copy2(src_sub / n, dst_sub / n)
                    else:
                        shutil.copytree(src_sub, dst_sub)
            logger.info("session.json + captures/scripts 포함 (import 재가져오기 가능)")

        logger.info(f"프로젝트 내보내기 완료: {output_dir}")
        return output_dir

    def import_session_folder(
        self,
        source_dir: Path,
        new_title: Optional[str] = None,
    ) -> Session:
        """외부 export 폴더로부터 세션을 임포트합니다.

        ``export_as_project`` 결과 폴더에 포함된 ``session.json`` + ``captures/`` +
        ``scripts/`` 를 ``data/sessions/<new_uuid>/`` 로 복사. 새 UUID 를 발급해
        기존 세션과 충돌하지 않게 하고, ``session.json`` 안의 ``session_id`` +
        ``captures`` 절대 경로의 옛 UUID 를 새 UUID 로 일괄 치환.

        Args:
            source_dir: ``session.json`` 이 들어있는 폴더 (예: 사용자가 다른 PC 에서
                내보낸 ``ohdo_export_*`` 폴더).
            new_title: 임포트 후 세션 제목을 변경할 때 지정. ``None`` 이면 원본 제목 유지.

        Returns:
            새로 만든 세션 (``Session``).

        Raises:
            FileNotFoundError: ``source_dir`` 또는 그 안의 ``session.json`` 이 없을 때.
            ValueError: ``session.json`` 이 손상돼 ``session_id`` 를 못 읽을 때.
        """
        source_dir = Path(source_dir)
        if not source_dir.exists() or not source_dir.is_dir():
            raise FileNotFoundError(tr(f"폴더가 없습니다: {source_dir}", f"The folder does not exist: {source_dir}"))

        src_session_json = source_dir / "session.json"
        if not src_session_json.exists():
            raise FileNotFoundError(tr(f"내보낸 작업 폴더가 아닙니다(session.json 이 없음): {source_dir}", f"This is not an exported task folder (no session.json): {source_dir}"))

        # 먼저 읽어서 확인한다 — 전에는 확인 없이 저장소에 써서, 깨진 파일을 가져오면 오류가 난 뒤에도
        # 그 파일이 남아 세션 목록 전체가 열리지 않았다.
        try:
            data = json.loads(src_session_json.read_text(encoding="utf-8-sig"))
            session = _session_from(data)
        except (ValueError, TypeError, AttributeError) as e:
            raise ValueError(tr("ohdo 에서 내보낸 폴더가 아니거나 파일이 손상되었습니다.", "This is not a folder exported from ohdo, or its file is damaged.")) from e
        old_id = session.session_id

        # 충돌 방지 — 항상 새 번호. 임시 폴더에서 다 만든 뒤 한 번에 옮긴다 (중간에 실패하면 남지 않는다).
        new_id = str(uuid.uuid4())
        new_dir = self.sessions_dir / new_id
        work = self.sessions_dir.parent / f"import-{new_id}"
        try:
            work.mkdir(parents=True)
            for sub in ("captures", "scripts"):
                src_sub = source_dir / sub
                if src_sub.is_dir():
                    shutil.copytree(src_sub, work / sub)
                else:
                    (work / sub).mkdir()
            session.session_id = new_id
            if new_title:
                session.title = new_title
            # 다른 PC 에서 내보낸 폴더면 그림 경로의 앞부분이 다르다 — 이 PC 의 경로로 맞춘다
            for s in session.steps:
                if s.get("captures"):
                    names = [re.split(r"[\\/]", str(c))[-1] for c in s["captures"]]
                    s["captures"] = [str(new_dir / "captures" / n) for n in names]
            (work / "session.json").write_text(
                json.dumps(asdict(session), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            _retry_locked(lambda: os.replace(work, new_dir))
        finally:
            shutil.rmtree(work, ignore_errors=True)
        session = self.load_session(new_id)
        self.save_session(session)
        logger.info(f"세션 임포트: {old_id} → {new_id}")
        return session

    def _collect_all_packages(self, session: Session) -> list[str]:
        """세션의 모든 스텝에서 사용된 외부 패키지를 수집합니다."""
        from core.import_manager import extract_imports, extract_package_names

        all_imports = []

        for step_data in session.steps:
            step = step_data if isinstance(step_data, dict) else asdict(step_data)

            # step_imports가 있으면 사용
            step_imports = step.get("step_imports", [])
            if step_imports:
                all_imports.extend(step_imports)
            else:
                # generated_code에서 추출
                code = step.get("generated_code", "")
                if code:
                    imports, _ = extract_imports(code)
                    all_imports.extend(imports)

            # required_packages 필드도 수집
            for pkg in step.get("required_packages", []):
                if pkg:
                    all_imports.append(f"import {pkg}")

        # 주입 헬퍼(open_app_window 등)를 쓰는 코드는 헬퍼가 요구하는 패키지도 필요하다.
        if "def open_app_window(" in self.export_workflow(session):
            all_imports += ["import pyautogui", "import pyperclip", "import pywinauto", "import uiautomation"]
        code = "\n".join((s if isinstance(s, dict) else asdict(s)).get("step_code") or "" for s in session.steps)
        if re.search(r"\b(?:find|click|wait|type_at)_image\(", code):
            all_imports += ["import cv2", "import mss", "import numpy"]
        if "to_excel" in code or "read_excel" in code:
            all_imports.append("import openpyxl")

        return extract_package_names(all_imports)

    def _generate_requirements(self, packages: list[str]) -> str:
        """requirements.txt 내용을 생성합니다."""
        lines = [
            "# ===========================================",
            "# ohdo 가 만든 패키지 목록",
            f"# 생성일: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "# ===========================================",
            "",
        ]

        seen = set()
        for pkg in packages:
            pip_name = PIP_NAMES.get(pkg, pkg)
            if pip_name not in seen:
                lines.append(pip_name)
                seen.add(pip_name)

        return "\n".join(lines) + "\n"

    def _generate_default_readme(self, session: Session, packages: list[str]) -> str:
        """기본 README.md — 받은 사람이 이것만 보고 실행할 수 있게."""
        steps = [s if isinstance(s, dict) else asdict(s) for s in session.steps]
        code = "\n".join(s.get("step_code") or s.get("generated_code") or "" for s in steps)
        title = session.title or "자동화 프로그램"
        listing = "\n".join(
            f"{n}. {self._step_title(s)[:120] or '(설명 없음)'}" for n, s in enumerate(steps, 1)
        )
        notes = ["- 실행하는 동안 마우스와 키보드를 만지지 마세요."]
        if self.used_captures(session):
            notes.append(
                "- `captures` 폴더의 그림을 화면에서 찾아 동작합니다. 폴더를 지우거나 그림 이름을 바꾸지 마세요. "
                "화면 배율·테마가 다른 PC 에서는 그림을 다시 캡처해야 할 수 있습니다."
            )
        secrets = sorted(set(re.findall(r"get_secret\(\s*['\"]([^'\"]+)", code)))
        if secrets:
            notes.append(
                f"- 비밀값({', '.join(secrets)})은 이 폴더에 들어 있지 않습니다. 실행하면 물어보며, "
                "환경 변수 `OHDO_SECRET_<이름>` 으로 미리 넣어 둘 수도 있습니다."
            )
        paths = sorted(set(re.findall(r"[A-Za-z]:\\[^'\"\n]+", code.replace("\\\\", "\\"))))
        if paths:
            notes.append("- 아래 경로를 사용합니다. 다른 PC 에서는 `main.py` 에서 알맞게 고치세요.")
            notes += [f"  - `{p}`" for p in paths[:15]]
        if "webdriver" in code:
            notes.append("- 크롬이 설치되어 있어야 합니다.")
        return f"""# {title}

{session.description or "ohdo 로 만든 자동화 프로그램입니다."}

## 실행 방법

1. [Python](https://www.python.org/downloads/) 3.10 이상을 설치합니다. 설치할 때 **Add Python to PATH** 를 체크하세요.
2. `run.bat` 을 더블클릭합니다. 처음 한 번은 필요한 패키지를 설치하느라 몇 분 걸립니다.

직접 실행하려면: `pip install -r requirements.txt` 뒤에 `python main.py`

## 하는 일

{listing}

## 주의

{chr(10).join(notes)}

`session.json` 은 ohdo 에서 "프로젝트 가져오기" 로 다시 열 때 쓰는 파일입니다.
"""

    def _generate_run_script(self, title: str) -> str:
        """Windows용 run.bat. UTF-8 로 저장하고 첫 줄에서 코드 페이지를 맞춘다."""
        name = re.sub(r"[%&|<>^\"!]", " ", title or "ohdo").strip()
        return f"""@echo off
chcp 65001 >nul
cd /d "%~dp0"
title {name}
set PYTHONUTF8=1

if exist "venv\\Scripts\\python.exe" goto run
where python >nul 2>nul
if errorlevel 1 (
    echo [오류] Python 이 설치되어 있지 않습니다. README.md 의 실행 방법을 보세요.
    pause
    exit /b 1
)
echo 처음 실행입니다. 필요한 패키지를 설치합니다. 몇 분 걸릴 수 있습니다.
python -m venv venv
"venv\\Scripts\\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo [오류] 패키지를 설치하지 못했습니다. 인터넷 연결을 확인하고 다시 실행하세요.
    rmdir /s /q venv
    pause
    exit /b 1
)

:run
"venv\\Scripts\\python.exe" main.py
if errorlevel 1 (
    echo.
    echo [실패] 위의 오류를 확인하세요.
    pause
    exit /b 1
)
echo.
echo [완료] 자동화가 끝났습니다.
pause
"""
