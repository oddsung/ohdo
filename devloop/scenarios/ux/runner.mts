// AI 사용자 테스트 — 범용 UI 드라이버 (devloop/scenarios/ux/run.py 가 호출).
//
// 흐름: 소스 빌드 ohdo 기동 → 새 세션 → UX_PROMPTS(JSON 배열 파일)의 요청을 채팅으로 차례로 전송
//      → '전체 실행' → 세션 기록을 UX_REPORT 에 덤프. 판정·격리 점검·정리는 run.py 가 한다.
// 엔진은 UX_ENGINE(기본 cli_ai=agy)으로 런타임 전환 — 전환 API 가 config/settings.json 을 갱신하므로
// run.py 가 백업·복원한다.
// 주의: 실행 단계에서 실제 마우스/키보드를 사용한다.

import { readFileSync, writeFileSync } from "fs";
import { _electron as electron, type ElectronApplication, type Page } from "playwright";
import {
  DESKTOP_MAIN_ENTRY,
  DESKTOP_V3_DIR,
  REPO_ROOT,
  VENV_PYTHON,
  cleanElectronEnv,
  electronBinary,
} from "../../src/paths";

const STEPS: string[] = JSON.parse(readFileSync(process.env.UX_PROMPTS || "", "utf8"));
const SESSION_NAME = process.env.UX_SESSION_NAME || "AI 사용자 테스트";
const ENGINE = process.env.UX_ENGINE || "cli_ai";
const REPORT = process.env.UX_REPORT || "ux_report.json";
const SHOT = REPORT.replace(/\.json$/, "") + "_ohdo.png";
const GEN_TIMEOUT_MS = 300_000;
const RUN_TIMEOUT_MS = 420_000;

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
  generated_code?: string;
  ai_description?: string;
  execution_result?: { success?: boolean; finished_at?: string } | null;
}

const REGEN_TRIES = Number(process.env.UX_REGEN_TRIES ?? "2");

/** 로컬 시각 "YYYY-MM-DDTHH:MM:SS" — execution_result.finished_at 과 같은 형식. */
function localStamp(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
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

/** 채팅 패널 아래 빨간 오류 배너 글자 (없으면 ""). AI 호출 실패가 여기에 뜬다. */
async function errorBanner(win: Page): Promise<string> {
  const texts = await win.locator("div.bg-red-950\\/30").allInnerTexts().catch(() => []);
  return texts.join(" ").trim();
}

/** 생성 대기 중 새 오류 배너가 뜨면 기다리지 않고 멈춘다 (사용 한도 등 — 실측 2026-12-16 300초 허비). */
async function waitGenerated(
  win: Page,
  done: () => Promise<boolean>,
  label: string,
): Promise<boolean> {
  const bannerBefore = await errorBanner(win);
  return waitFor(
    async () => {
      if (await done()) return true;
      const banner = await errorBanner(win);
      if (banner && banner !== bannerBefore) {
        log(`🚨 AI 오류 배너: ${banner.slice(0, 300)}`);
        throw new Error(`AI 오류 배너 — ${label}`);
      }
      return false;
    },
    GEN_TIMEOUT_MS,
    label,
  ).catch(() => false);
}

async function main(): Promise<number> {
  log(`시작 — ${SESSION_NAME}, 엔진 ${ENGINE}`);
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
  await nameBox.fill(SESSION_NAME);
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

  // 전환한 엔진이 실제로 쓰이는지 생성 직전에 확인 (실측 2026-12-16: 기동 경합으로 전환이 사라져
  // 일부 실행이 settings.json 엔진으로 생성됨 — 엔진이 섞인 통과를 막는다).
  const eng = await api<{ current?: string }>(info, "/ai/engines");
  if (eng.current !== ENGINE) {
    log(`🚨 엔진 불일치: 현재=${eng.current} 기대=${ENGINE}. 중단.`);
    await app.close();
    return 1;
  }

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
    const ok = await waitGenerated(
      win,
      async () => (await getSteps(info, sid)).length >= target,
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

  /** '전체 실행' 클릭 → 모든 스텝이 이번 실행 결과(finished_at ≥ 시작)를 가질 때까지 대기. */
  const runAll = async (label: string): Promise<boolean> => {
    const ready = await runBtn
      .first()
      .waitFor({ state: "visible", timeout: 20_000 })
      .then(() => true)
      .catch(() => false);
    if (!ready) {
      log("🚨 '모두 실행' 버튼을 못 찾음 — 중단.");
      return false;
    }
    await new Promise((r) => setTimeout(r, 1500)); // 초 단위 finished_at 비교 여유
    const since = localStamp();
    log(`'모두 실행' 클릭 (${label}) → 생성 코드 실행 시작…`);
    await runBtn.first().click();
    return waitFor(
      async () => {
        const s = await getSteps(info, sid);
        return (
          s.length > 0 &&
          s.every((st) => (st.execution_result?.finished_at ?? "") >= since)
        );
      },
      RUN_TIMEOUT_MS,
      "전체 실행 완료",
    );
  };

  const attempts: { label: string; statuses: string[] }[] = [];
  if (!(await runAll("1차"))) {
    await app.close();
    return 1;
  }
  attempts.push({ label: "1차", statuses: (await getSteps(info, sid)).map((x) => x.status) });

  // 실패하면 사용자처럼: 첫 번째 실패 스텝의 '재생성'(실행 오류가 AI 에 전달됨) → 다시 전체 실행.
  for (let t = 1; t <= REGEN_TRIES; t++) {
    const steps = await getSteps(info, sid);
    const failed = steps.find((x) => x.status === "failed");
    if (!failed) break;
    log(`⟳ 재생성 ${t}/${REGEN_TRIES}: STEP ${failed.step_id}`);
    const card = win
      .locator("div.group")
      .filter({ has: win.getByText(`STEP ${failed.step_id}`, { exact: true }) })
      .first();
    await card.hover();
    const before = failed.generated_code ?? "";
    const beforeDesc = failed.ai_description ?? "";
    await card.getByTitle(/재생성|Regenerate/).click();
    const regenerated = await waitGenerated(
      win,
      async () => {
        const now = (await getSteps(info, sid)).find((x) => x.step_id === failed.step_id);
        // AI 가 "코드를 유지합니다" 로 같은 코드를 줄 수 있다 — 설명이 바뀌어도 완료로 본다
        // (실측 2026-12-16 negative_missing #2: 코드 동일 → 300초 허비).
        return (
          !!now &&
          now.execution_result == null &&
          ((now.generated_code ?? "") !== before || (now.ai_description ?? "") !== beforeDesc)
        );
      },
      `STEP ${failed.step_id} 재생성`,
    );
    if (!regenerated) break;
    await new Promise((r) => setTimeout(r, 2000));
    const label = `재생성 ${t} 후`;
    if (!(await runAll(label))) break;
    attempts.push({ label, statuses: (await getSteps(info, sid)).map((x) => x.status) });
  }

  // ── 기록 덤프 (판정은 호출측 스냅샷으로) ─────────────────────────────────
  await new Promise((r) => setTimeout(r, 3000));
  await win.screenshot({ path: SHOT }).catch(() => {});
  const full = await api<{ session: Record<string, unknown> }>(info, `/sessions/${sid}`);
  writeFileSync(
    REPORT,
    JSON.stringify({ engine: ENGINE, sid, genLog, attempts, session: full.session }, null, 2),
  );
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
