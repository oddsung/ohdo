// SPDX-License-Identifier: AGPL-3.0-or-later
// Python 브리지 HTTP 클라이언트. main 프로세스가 보유한 {baseUrl, token} 를
// preload(window.ohdo) 를 통해 받아 Authorization 헤더를 붙인다.
import i18n from "@/i18n";

export interface SessionSummary {
  session_id: string;
  title: string;
  description: string;
  project_type: string;
  created_at: string;
  updated_at: string;
  total_steps: number;
  completed_steps: number;
  folder: string; // 목록에서 묶어 보여 줄 폴더 이름 ("" = 폴더 없음). 이름표일 뿐 디스크 경로가 아니다
}

// core/saved_preview.py — gap: 이 줄 수 뒤에 생략된 줄이 있다
export interface SavedTable {
  name: string;
  columns: string[];
  rows: string[][];
  total: number;
  gap: number | null;
}
export interface SavedFile {
  path: string;
  tables: SavedTable[];
}

// core/session_manager.py 의 Step dataclass (asdict) 미러 — Phase B 에서 쓰는 필드만.
export interface Step {
  step_id: number;
  status: string; // "pending" | "completed" | "failed"
  user_request: string;
  ai_description: string;
  generated_code: string;
  step_code: string;
  required_packages: string[];
  validation_warnings: { kind: string; message: string; line: number }[];
  execution_result?: {
    success?: boolean;
    error?: string | null;
    hint_code?: string; // 안내의 이름 — 화면 언어에 맞는 문구(hints.<이름>)를 고른다. 없으면 hint 를 그대로 보인다
    hint?: string; // 실패했을 때 무엇을 하면 되는지 쉬운 말로 적은 한 줄 (서버가 붙인다, 없을 수 있음)
    output?: string;
    saved?: SavedFile[]; // 웹 작업에서 방금 저장된 파일의 앞뒤 몇 줄 (이 PC 에서만 표시)
    check?: "needed" | "ok";
  } | null;
  captures?: string[]; // 요소/영역 캡처 이미지 절대경로 (handoff §60/§66) — 표시용
}

export interface SessionDetail {
  session_id: string;
  title: string;
  description: string;
  project_type: string;
  created_at: string;
  updated_at: string;
  folder?: string;
  steps: Step[];
  settings?: Record<string, unknown>;
  workflow_metadata?: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  auth_required: boolean;
}

export interface GenerateResult {
  success: boolean;
  step?: Step;
  session?: SessionDetail;
  description?: string;
  error?: string;
  partial?: boolean;
}

async function apiInfo(): Promise<{ baseUrl: string; token: string }> {
  const info = await window.ohdo.getApiInfo();
  if (!info) throw new Error(i18n.t("bridge.disconnected"));
  return info;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const { baseUrl, token } = await apiInfo();
  let res: Response;
  try {
    res = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${token}`,
        "X-Ohdo-Lang": i18n.language, // 서버가 주는 오류 문장을 화면 언어로 받는다
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch (e) {
    console.warn(`[api] ${path} → network error`, e);
    throw new Error(i18n.t("bridge.disconnected"));
  }
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = (await res.json())?.detail;
    } catch {
      /* non-JSON error body */
    }
    // 경로·상태 코드는 기록에만 남기고, 화면에는 서버가 준 문장이나 쉬운 말만 보인다.
    console.warn(`[api] ${path} → HTTP ${res.status}`, detail ?? "");
    const s = res.status;
    if (typeof detail === "string" && detail.trim()) throw Object.assign(new Error(detail), { status: s });
    const key =
      s === 401 || s === 403 ? "errors.auth" : s === 404 ? "errors.notFound" : s >= 500 ? "errors.server" : "errors.request";
    throw Object.assign(new Error(i18n.t(key)), { status: s });
  }
  return res.json() as Promise<T>;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/health");
}

export async function fetchSessions(): Promise<SessionSummary[]> {
  const data = await apiFetch<{ sessions: SessionSummary[]; count: number }>("/sessions");
  return data.sessions;
}

export async function fetchSession(sessionId: string): Promise<SessionDetail> {
  const data = await apiFetch<{ session: SessionDetail }>(`/sessions/${sessionId}`);
  return data.session;
}

export async function createSession(
  title: string,
  projectType = "desktop",
): Promise<SessionDetail> {
  const data = await apiFetch<{ session: SessionDetail }>("/sessions", {
    method: "POST",
    body: JSON.stringify({ title, project_type: projectType }),
  });
  return data.session;
}

export interface PickResult {
  success: boolean;
  x: number;
  y: number;
  element?: Record<string, unknown>;
  label?: string;
  is_browser_element?: boolean;
  image?: string; // 선택 요소 스크린샷 절대경로 (handoff §66, session_id 줬을 때)
  can_act?: boolean; // 동작 버튼으로 AI 없이 단계를 만들 수 있는 요소인가
  element_context?: string; // AI 프롬프트용 풍부한 "## 선택된 UI 요소" 컨텍스트 (handoff §67)
  error?: string;
  cancelled?: boolean;
}

export interface PendingElement {
  label: string; // 한 줄 라벨 (칩 표시용)
  isBrowser: boolean;
  imagePath?: string; // pick 시 캡처된 요소 스크린샷 경로 (생성 후 step 에 attach)
  element?: Record<string, unknown>; // 고른 요소 정보 — 동작 버튼이 서버로 되돌려 보낸다
  canAct?: boolean;
  elementContext?: string; // AI 에 보낼 풍부한 컨텍스트 (없으면 label 폴백, handoff §67)
}

export type PickAction = "click" | "double_click" | "right_click" | "type" | "drag";

/** 고른 요소 + 동작 → 단계 추가 (AI 호출 없음). drag 는 target(놓을 곳) 필요. */
export function addActionStep(
  sessionId: string,
  action: PickAction,
  pending: PendingElement,
  opts: { text?: string; target?: PendingElement } = {},
): Promise<GenerateResult> {
  return apiFetch<GenerateResult>(`/sessions/${sessionId}/steps/action`, {
    method: "POST",
    body: JSON.stringify({
      action,
      element: pending.element ?? {},
      target: opts.target?.element ?? null,
      text: opts.text ?? "",
      image: pending.imagePath ?? null,
    }),
  });
}

export function generateStep(
  sessionId: string,
  userRequest: string,
  pending?: PendingElement | null,
): Promise<GenerateResult> {
  return apiFetch<GenerateResult>(`/sessions/${sessionId}/generate`, {
    method: "POST",
    body: JSON.stringify({
      user_request: userRequest,
      element_context: pending?.label ?? null,
      is_browser_element: pending?.isBrowser ?? false,
    }),
  });
}

/** 현재 커서 위치의 element 캡처 (카운트다운 후 호출). */
export function pickElement(): Promise<PickResult> {
  return apiFetch<PickResult>("/pick", { method: "POST" });
}

/** 클릭 시 캡처 (§48 절충안) — 다음 좌클릭까지 블록 후 그 위치 element 반환.
 * sessionId 를 주면 선택 요소 스크린샷도 그 세션 captures 에 저장(§66, result.image). */
export function pickElementOnClick(sessionId?: string): Promise<PickResult> {
  return apiFetch<PickResult>("/pick/click", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId ?? null }),
  });
}

/** 생성된 step 에 캡처 이미지 경로를 첨부 (§66, 표시 전용 — AI 무전송). */
export function attachStepCapture(
  sessionId: string,
  stepId: number,
  path: string,
): Promise<{ success: boolean; captures: string[] }> {
  return apiFetch(`/sessions/${sessionId}/steps/${stepId}/capture`, {
    method: "POST",
    body: JSON.stringify({ path }),
  });
}

/** 세션 captures 의 이미지를 인증 fetch → object URL 로 로드 (§66, <img src> 용).
 * 호출자가 더이상 안 쓰면 ``URL.revokeObjectURL`` 해야 한다. */
export async function fetchCaptureObjectUrl(sessionId: string, filename: string): Promise<string> {
  const { baseUrl, token } = await apiInfo();
  const res = await fetch(`${baseUrl}/sessions/${sessionId}/captures/${encodeURIComponent(filename)}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error(i18n.t("common.loadFailed"));
  return URL.createObjectURL(await res.blob());
}

/** 진행 중인 클릭 캡처 취소. */
export function cancelPick(): Promise<{ cancelled: boolean }> {
  return apiFetch("/pick/cancel", { method: "POST" });
}

// ── 스크린 영역 캡처 (handoff §60, 백로그 #13) ──────────

export interface CaptureResult {
  success: boolean;
  path: string;
  width: number;
  height: number;
  warning?: string | null; // 화면에서 하나로 찾을 수 없는 그림이면 그 이유
}

/** 드래그한 영역(물리 픽셀)을 grab → 세션 captures 에 PNG 저장. 저장 경로 반환. */
export function captureRegion(
  sessionId: string,
  rect: { left: number; top: number; width: number; height: number },
): Promise<CaptureResult> {
  return apiFetch<CaptureResult>("/capture/region", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, ...rect }),
  });
}

export interface SessionBlocks {
  library_code: string;
  initial_code: string;
}

/** Library/Initial 파생 블록 코드 (§47 #11) — read-only 표시용. */
export function fetchBlocks(sessionId: string): Promise<SessionBlocks> {
  return apiFetch<SessionBlocks>(`/sessions/${sessionId}/blocks`);
}

export async function updateStepCode(
  sessionId: string,
  stepId: number,
  generatedCode: string,
): Promise<SessionDetail> {
  const data = await apiFetch<{ success: boolean; session: SessionDetail }>(
    `/sessions/${sessionId}/steps/${stepId}`,
    { method: "PUT", body: JSON.stringify({ generated_code: generatedCode }) },
  );
  return data.session;
}

// ── 작업 녹화 (recording) — handoff §41 #3 ──────────────

export interface RecordingStatus {
  is_recording: boolean;
  event_count: number;
}

export function recordingStart(sessionId: string): Promise<{ recording_session_id: string }> {
  return apiFetch(`/sessions/${sessionId}/recording/start`, { method: "POST" });
}

export function recordingStatus(): Promise<RecordingStatus> {
  return apiFetch<RecordingStatus>("/recording/status");
}

export function recordingMarker(): Promise<{ success: boolean }> {
  return apiFetch("/recording/marker", { method: "POST" });
}

export function recordingStopCommit(
  sessionId: string,
): Promise<{ step_count: number; session: SessionDetail }> {
  return apiFetch(`/sessions/${sessionId}/recording/stop_commit`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function recordingCancel(): Promise<{ success: boolean; was_recording: boolean }> {
  return apiFetch("/recording/cancel", { method: "POST" });
}

/** 녹화 종료 + 변환된 step 을 commit 없이 반환 (handoff §63, 백로그 #22 review). */
export function recordingStopPreview(sessionId: string): Promise<{ steps: Step[] }> {
  return apiFetch(`/sessions/${sessionId}/recording/stop_preview`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

/** review 후 확정 step 을 세션에 커밋 (handoff §63). 빈 목록이면 모두 버림. */
export function recordingCommit(
  sessionId: string,
  steps: Step[],
): Promise<{ step_count: number; session: SessionDetail }> {
  return apiFetch(`/sessions/${sessionId}/recording/commit`, {
    method: "POST",
    body: JSON.stringify({ steps }),
  });
}

// ── v3 패리티 (A)유형 세션/step 변경 (§47) ───────────

/** 작업의 이름·폴더 바꾸기 — 준 것만 바뀐다. folder 가 "" 이면 폴더에서 꺼낸다. */
export async function updateSession(
  sessionId: string,
  change: { title?: string; folder?: string },
): Promise<SessionDetail> {
  const data = await apiFetch<{ session: SessionDetail }>(`/sessions/${sessionId}`, {
    method: "PATCH",
    body: JSON.stringify(change),
  });
  return data.session;
}

export function renameSession(sessionId: string, title: string): Promise<SessionDetail> {
  return updateSession(sessionId, { title });
}

/** 다른 작업(sourceId)의 단계를 모두 이 작업 끝에 복사해 붙인다. added = 붙인 단계 수. */
export function importSteps(
  sessionId: string,
  sourceId: string,
): Promise<{ success: boolean; added: number; session: SessionDetail }> {
  return apiFetch(`/sessions/${sessionId}/import-steps`, {
    method: "POST",
    body: JSON.stringify({ source_id: sourceId }),
  });
}

export async function deleteSession(sessionId: string): Promise<void> {
  await apiFetch(`/sessions/${sessionId}`, { method: "DELETE" });
}

/** 세션 복제 (§47 #12) — steps/코드 포함 새 세션 생성. title 은 locale 별로 프론트가 전달. */
export async function duplicateSession(sessionId: string, title?: string): Promise<SessionDetail> {
  const data = await apiFetch<{ session: SessionDetail }>(`/sessions/${sessionId}/duplicate`, {
    method: "POST",
    body: JSON.stringify({ title: title ?? null }),
  });
  return data.session;
}

export async function deleteStep(sessionId: string, stepId: number): Promise<SessionDetail> {
  const data = await apiFetch<{ session: SessionDetail }>(
    `/sessions/${sessionId}/steps/${stepId}`,
    { method: "DELETE" },
  );
  return data.session;
}

export async function moveStep(
  sessionId: string,
  stepId: number,
  direction: "up" | "down",
): Promise<SessionDetail> {
  const data = await apiFetch<{ session: SessionDetail }>(
    `/sessions/${sessionId}/steps/${stepId}/move`,
    { method: "POST", body: JSON.stringify({ direction }) },
  );
  return data.session;
}

export async function insertStep(
  sessionId: string,
  afterStepId: number,
): Promise<{ session: SessionDetail; new_step_id: number }> {
  return apiFetch<{ session: SessionDetail; new_step_id: number }>(
    `/sessions/${sessionId}/steps/${afterStepId}/insert`,
    { method: "POST", body: JSON.stringify({}) },
  );
}

/** wrongResult: 저장된 값이 틀렸을 때 사용자가 적은 설명 (빈 글 가능). 저장된 값 자체는 보내지 않는다. */
export function regenerateStep(
  sessionId: string,
  stepId: number,
  wrongResult?: string,
  userRequest?: string, // 고친 요청 문장 (없으면 원래 요청 그대로)
): Promise<GenerateResult> {
  return apiFetch<GenerateResult>(`/sessions/${sessionId}/steps/${stepId}/regenerate`, {
    method: "POST",
    body: JSON.stringify({
      ...(wrongResult === undefined ? {} : { wrong_result: wrongResult }),
      ...(userRequest === undefined ? {} : { user_request: userRequest }),
    }),
  });
}

/** 단계를 to 번 자리로 옮기기 (끌어다 놓기). */
export function moveStepTo(sessionId: string, stepId: number, to: number): Promise<unknown> {
  return apiFetch(`/sessions/${sessionId}/steps/${stepId}/move`, {
    method: "POST",
    body: JSON.stringify({ to }),
  });
}

export function copyStep(sessionId: string, stepId: number): Promise<{ new_step_id: number }> {
  return apiFetch(`/sessions/${sessionId}/steps/${stepId}/copy`, { method: "POST" });
}

export function restoreSession(sessionId: string): Promise<{ session: SessionDetail }> {
  return apiFetch(`/sessions/${sessionId}/restore`, { method: "POST" });
}

export type ImageAction = "click" | "double_click" | "right_click" | "type" | "wait";

/** 캡처한 그림을 화면에서 찾아 하는 동작 → 단계 추가 (AI 호출 없음). */
export function addImageStep(
  sessionId: string,
  action: ImageAction,
  image: string,
  text = "",
): Promise<GenerateResult> {
  return apiFetch<GenerateResult>(`/sessions/${sessionId}/steps/image-action`, {
    method: "POST",
    body: JSON.stringify({ action, image, text }),
  });
}

/** 첨부를 취소한 캡처 파일 지우기 (단계가 쓰는 그림은 서버가 남긴다). */
export function deleteCapture(sessionId: string, path: string): Promise<unknown> {
  const name = path.split(/[\\/]/).pop() ?? "";
  return apiFetch(`/sessions/${sessionId}/captures/${encodeURIComponent(name)}`, { method: "DELETE" });
}

/** 저장하기 전의 설정으로 AI 연결 확인. */
export function testAi(settings: AppSettings): Promise<{ success: boolean; error: string; kind: string; seconds: number }> {
  return apiFetch("/settings/test-ai", { method: "POST", body: JSON.stringify({ settings }) });
}

export function confirmSaved(sessionId: string, stepId: number): Promise<{ success: boolean }> {
  return apiFetch(`/sessions/${sessionId}/steps/${stepId}/confirm-saved`, { method: "POST" });
}

// ── 프로젝트 내보내기/가져오기 (§47 #15) ─────────────

/** 세션을 output_dir(부모) 아래 독립 프로젝트 폴더로 내보내기. 생성 경로 반환. */
export async function exportSession(sessionId: string, outputDir: string): Promise<string> {
  const data = await apiFetch<{ success: boolean; path: string }>(
    `/sessions/${sessionId}/export`,
    { method: "POST", body: JSON.stringify({ output_dir: outputDir }) },
  );
  return data.path;
}

/** export 폴더(session.json 포함)에서 세션 가져오기. 새 세션 반환. */
export async function importSession(sourceDir: string): Promise<SessionDetail> {
  const data = await apiFetch<{ success: boolean; session: SessionDetail }>("/sessions/import", {
    method: "POST",
    body: JSON.stringify({ source_dir: sourceDir }),
  });
  return data.session;
}

// ── AI 엔진 퀵스위치 (§47 #14) ───────────────────────

export interface AiEngine {
  name: string;
  display_name: string;
  available: boolean;
  is_current: boolean;
}

export interface AiEnginesResponse {
  engines: AiEngine[];
  current: string | null;
}

export function fetchAiEngines(): Promise<AiEnginesResponse> {
  return apiFetch<AiEnginesResponse>("/ai/engines");
}

export function switchAiEngine(
  name: string,
): Promise<{ success: boolean; current: string | null }> {
  return apiFetch("/ai/engine", { method: "POST", body: JSON.stringify({ name }) });
}

// ── 환경 점검 (§47 #18) ──────────────────────────────

export interface PackageStatus {
  package: string;
  import_name: string;
  installed: boolean;
  version: string | null;
  error: string | null;
}

export interface CliAiStatus {
  installed: boolean;
  command: string;
  path: string | null;
  version: string | null;
  error: string | null;
  detail: string | null;
}

export interface EnvironmentInfo {
  success: boolean;
  error?: string;
  system_info?: {
    os: string;
    os_version: string;
    architecture: string;
    python_version: string;
    hostname: string;
    username: string;
    [k: string]: unknown;
  };
  python_path?: string;
  python_version?: string;
  packages?: {
    required: PackageStatus[];
    optional: PackageStatus[];
    all_required_installed: boolean;
  };
  cli_ai?: CliAiStatus;
  scan_time?: string;
}

/** 전체 환경 스캔 (Python/패키지/CLI AI). 수초 걸릴 수 있어 on-demand 호출. */
export function fetchEnvironment(): Promise<EnvironmentInfo> {
  return apiFetch<EnvironmentInfo>("/environment");
}

// ── 시크릿 볼트 (handoff §61, 백로그 #21) ─────────────

export interface SecretsListResponse {
  available: boolean; // keyring 사용 가능 여부 (false면 등록/삭제 불가)
  labels: string[]; // 등록된 시크릿 label 목록 (값은 절대 노출 안 됨)
  error?: string;
}

/** 등록된 시크릿 label 목록 (값 X). 코드에서 get_secret('label') 로 참조. */
export function fetchSecrets(): Promise<SecretsListResponse> {
  return apiFetch<SecretsListResponse>("/secrets");
}

/** 시크릿 등록/덮어쓰기. label 은 [a-z0-9_]{1,32}. 값은 keyring 에만 저장. */
export function setSecret(label: string, value: string): Promise<{ success: boolean; label: string }> {
  return apiFetch("/secrets", { method: "POST", body: JSON.stringify({ label, value }) });
}

/** 시크릿 삭제. */
export function deleteSecret(label: string): Promise<{ success: boolean; label: string }> {
  return apiFetch(`/secrets/${encodeURIComponent(label)}`, { method: "DELETE" });
}

export interface SecretScanMatch {
  start: number;
  end: number;
  kind: string;
  confidence: number;
  suggested_label: string;
  preview: string; // 앞 2자 + 마스킹 (원값 아님)
}

/** 전송 전 평문 시크릿 감지 (handoff §62, #21b). 값은 응답에 미포함(미리보기만). */
export function scanSecrets(text: string): Promise<{ matches: SecretScanMatch[]; error?: string }> {
  return apiFetch("/secrets/scan", { method: "POST", body: JSON.stringify({ text }) });
}

// ── 설정 (§47 #20) ──────────────────────────────────

export type AppSettings = Record<string, unknown>;

export interface SettingsResponse {
  settings: AppSettings;
  defaults: AppSettings;
}

export function fetchSettings(): Promise<SettingsResponse> {
  return apiFetch<SettingsResponse>("/settings");
}

export async function saveSettings(settings: AppSettings): Promise<void> {
  await apiFetch("/settings", { method: "PUT", body: JSON.stringify({ settings }) });
}
