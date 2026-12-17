// AI 사용자 테스트 S1 (devloop/AI_USER_TEST.md §4) — 소스 빌드 ohdo 를 화면으로 조작한다.
//
// 흐름: ohdo 기동 → 세션 생성 → S1 요청 3개 채팅 전송 → '전체 실행' → 세션 기록 덤프.
// 판정은 이 드라이버가 하지 않는다 — 실행 전후 s1_probe.py 스냅샷(파일 수정시각·내용,
// 사용자 메모장 제목·본문)으로 판정한다. 엔진은 S1_ENGINE(기본 cli_ai=agy)으로 런타임 전환
// (전환 API 가 config/settings.json 을 갱신하므로 호출측이 백업·복원할 것).
//
// 실행: cd devloop && S1_REPORT=<보고.json> npx tsx scenarios/s1_notepad_desktop.mts
// 주의: 실행 단계에서 실제 마우스/키보드를 사용한다 — 그동안 PC 를 만지지 말 것.

import { writeFileSync } from "fs";
import { _electron as electron, type ElectronApplication, type Page } from "playwright";
import {
  DESKTOP_MAIN_ENTRY,
  DESKTOP_V3_DIR,
  REPO_ROOT,
  VENV_PYTHON,
  cleanElectronEnv,
  electronBinary,
} from "../src/paths";

const STEPS: string[] = [
  "메모장을 열어줘",
  "메모장에 '안녕하세요 ohdo 테스트입니다' 라고 입력해줘",
  "바탕화면에 ohdo_s1_test.txt 라는 이름으로 저장해줘",
];
const ENGINE = process.env.S1_ENGINE || "cli_ai";
const REPORT = process.env.S1_REPORT || "s1_report.json";
const SHOT = REPORT.replace(/\.json$/, "") + "_ohdo.png";
const GEN_TIMEOUT_MS = 300_000;
const RUN_TIMEOUT_MS = 240_000;

function log(msg: string): void {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  process.stdout.write(`[${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}] ${msg}\n`);
}

interface ApiInfo {
  baseUrl: string;
  token: string;
}

async function api<T>(info: ApiInfo, path: string): Promise<T> {
  const res = await fetch(`${info.baseUrl}${path}`, {
    headers: { Authorization: `Bearer ${info.token}` },
  });
  if (!res.ok) throw new Error(`GET ${path} → ${res.status}`);
  return (await res.json()) as T;
}

interface SessionLite {
  session_id: string;
  updated_at?: string;
}
interface StepLite {
  step_id: number;
  status: string;
  user_request?: string;
}

async function listSessionIds(info: ApiInfo): Promise<Set<string>> {
  const data = await api<{ sessions: SessionLite[] }>(info, "/sessions");
  return new Set(data.sessions.map((s) => s.session_id));
}

async function getSteps(info: ApiInfo, sid: string): Promise<StepLite[]> {
  const data = await api<{ session: { steps: StepLite[] } }>(info, `/sessions/${sid}`);
  return data.session.steps ?? [];
}

async function waitFor(predicate: () => Promise<boolean>, timeoutMs: number, label: string): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await predicate()) return true;
    await new Promise((r) => setTimeout(r, 1000));
  }
  log(`⏱  타임아웃: ${label} (${timeoutMs}ms)`);
  return false;
}

async function main(): Promise<number> {
  log(`S1 시작 — 엔진 ${ENGINE}`);
  log(`단계 ${STEPS.length}개: ${STEPS.map((s, i) => `(${i + 1}) ${s}`).join("  ")}`);

  log("ohdo 기동(headed, slowMo)…");
  const app: ElectronApplication = await electron.launch({
    executablePath: electronBinary(),
    args: [DESKTOP_MAIN_ENTRY],
    cwd: DESKTOP_V3_DIR,
    env: cleanElectronEnv({ OHDO_PYTHON: VENV_PYTHON, OHDO_PROJECT_ROOT: REPO_ROOT }),
    // 사람이 따라볼 수 있게 각 동작에 지연.
    // @ts-expect-error slowMo 는 launch 옵션으로 지원되지만 타입에 없을 수 있음.
    slowMo: 350,
  });

  const win: Page = await app.firstWindow();
  await win.waitForLoadState("domcontentloaded");
  await win.locator("#root").waitFor({ state: "attached", timeout: 20_000 });
  log("창 로드됨.");

  // ohdo 의 평문-시크릿 감지(#21b)는 따옴표로 감싼 일반 텍스트를 quoted_literal 로 오탐해
  // window.confirm 네이티브 모달을 띄워 자동화를 막는다(실측 발견). 사용자가 "그대로 전송"을
  // 누르는 것과 동등하게 confirm 을 자동 승인하도록 렌더러에 주입한다. (별도로: 이 오탐 자체가
  // ohdo 개선 후보 — 루프가 고칠 대상.)
  win.on("dialog", (d) => void d.accept().catch(() => {}));
  await win.evaluate(() => {
    window.confirm = () => true;
  });
  log("confirm 자동승인 주입(평문감지 모달 우회).");

  // 브리지 API 정보.
  const info = (await win.evaluate(async () => {
    const w = window as unknown as { ohdo?: { getApiInfo?: () => Promise<ApiInfo | null> } };
    return (await w.ohdo?.getApiInfo?.()) ?? null;
  })) as ApiInfo | null;
  if (!info) {
    log("🚨 브리지 API 정보를 못 받음 — 백엔드 미기동. 중단.");
    await app.close();
    return 1;
  }
  log(`브리지: ${info.baseUrl}`);
  const sw = await fetch(`${info.baseUrl}/ai/engine`, {
    method: "POST",
    headers: { Authorization: `Bearer ${info.token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ name: ENGINE }),
  });
  log(`엔진 전환 ${ENGINE}: HTTP ${sw.status}`);
  if (!sw.ok) {
    await app.close();
    return 1;
  }
  const genLog: { request: string; seconds: number }[] = [];

  // 세션 생성 (EmptyState CTA → 없으면 Ctrl+N).
  const before = await listSessionIds(info);
  const cta = win.getByTestId("empty-create-session");
  if (await cta.count()) {
    log("빈 상태 CTA '새 세션 만들기' 클릭…");
    await cta.click();
  } else {
    log("Ctrl+N 으로 세션 생성…");
    await win.mouse.click(640, 400);
    await win.keyboard.press("Control+n");
  }

  // 이름 입력 다이얼로그(§89) — S1 이름으로 생성.
  const nameBox = win.getByTestId("new-session-name");
  await nameBox.waitFor({ state: "visible", timeout: 10_000 });
  await nameBox.fill("테스트 S1 메모장 저장");
  await win.getByTestId("new-session-create").click();

  // 새 세션 id 확정.
  let sid = "";
  await waitFor(
    async () => {
      const now = await listSessionIds(info);
      for (const id of now) if (!before.has(id)) { sid = id; return true; }
      return false;
    },
    15_000,
    "새 세션 생성",
  );
  if (!sid) {
    log("🚨 새 세션 id 확정 실패. 중단.");
    await app.close();
    return 1;
  }
  log(`세션 생성됨: ${sid.slice(0, 8)}`);
  await win.locator("textarea").first().waitFor({ state: "visible", timeout: 20_000 });

  // ── 단계별 자연어 요청 → AI 코드 생성 ──────────────────────────────────────
  for (let i = 0; i < STEPS.length; i++) {
    const req = STEPS[i];
    log(`▶ 단계 ${i + 1}/${STEPS.length} 요청: ${req}`);
    const ta = win.locator("textarea").first();
    await ta.click();
    await ta.fill(req);
    await ta.press("Enter");

    const target = i + 1;
    const t0 = Date.now();
    const ok = await waitFor(
      async () => (await getSteps(info, sid)).length >= target,
      GEN_TIMEOUT_MS,
      `단계 ${target} 생성`,
    );
    if (!ok) {
      log(`🚨 단계 ${target} 코드 생성 실패/타임아웃 — 관찰 중단.`);
      break;
    }
    genLog.push({ request: req, seconds: Math.round((Date.now() - t0) / 1000) });
    log(`  ✓ 생성됨 (${genLog[i].seconds}s)`);
  }

  const genSteps = await getSteps(info, sid);
  log(`생성 완료 — 총 step ${genSteps.length}개. 5초 후 실행합니다 (메모장이 뜹니다, PC 만지지 마세요)…`);
  await new Promise((r) => setTimeout(r, 5000));

  // ── 실행 ("모두 실행") ──────────────────────────────────────────────────────
  if (genSteps.length === 0) {
    log("실행할 step 이 없음 — 중단.");
    await app.close();
    return 1;
  }
  const runBtn = win.getByRole("button", { name: /전체 실행|Run all/ });
  // busy(생성중) 가 남아 있으면 헤더에 Run 버튼이 안 보일 수 있어 잠깐 대기.
  const runReady = await runBtn
    .first()
    .waitFor({ state: "visible", timeout: 20_000 })
    .then(() => true)
    .catch(() => false);
  if (runReady) {
    log("'모두 실행' 클릭 → 생성 코드 실행 시작…");
    await runBtn.first().click();
  } else {
    log("🚨 '모두 실행' 버튼을 못 찾음 — 중단.");
    await app.close();
    return 1;
  }

  // 모든 step 이 pending 을 벗어날 때까지 대기.
  await waitFor(
    async () => {
      const s = await getSteps(info, sid);
      return s.length > 0 && s.every((st) => st.status !== "pending" && st.status !== "running");
    },
    RUN_TIMEOUT_MS,
    "전체 실행 완료",
  );

  // ── 기록 덤프 (판정은 호출측 스냅샷으로) ─────────────────────────────────
  await new Promise((r) => setTimeout(r, 3000));
  await win.screenshot({ path: SHOT }).catch(() => {});
  const full = await api<{ session: Record<string, unknown> }>(info, `/sessions/${sid}`);
  writeFileSync(REPORT, JSON.stringify({ engine: ENGINE, sid, genLog, session: full.session }, null, 2));
  for (const st of await getSteps(info, sid)) log(`  STEP ${st.step_id}: ${st.status}`);
  log(`기록: ${REPORT}`);
  await app.close();
  return 0;
}

main().then(
  (code) => process.exit(code),
  (err) => {
    log(`🚨 드라이버 예외: ${(err as Error).stack ?? err}`);
    process.exit(1);
  },
);
