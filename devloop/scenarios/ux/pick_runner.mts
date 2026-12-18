// 요소 선택(클릭으로 object 지정) + 자연어 요청 UI 드라이버 — pick_run.py 가 호출.
// 단계: { say, pick?: {window, key}, run?: true(이 단계까지 전체 실행해 대상 앱을 띄움) }
// 주의: 실제 마우스/키보드를 사용한다.
import { spawn, spawnSync } from "child_process";
import { readdirSync, readFileSync, rmSync, writeFileSync } from "fs";
import { join } from "path";
import { _electron as electron, type Page } from "playwright";
import {
  DESKTOP_MAIN_ENTRY, DESKTOP_V3_DIR, DEVLOOP_DIR, REPO_ROOT, VENV_PYTHON, cleanElectronEnv, electronBinary,
} from "../../src/paths";

interface Target { window: string; key: string }
// via: 선택 전에 (F3 일시정지 상태로) 눌러 펼치는 대상들. reset: 최종 실행 전 사용자가 연 창 정리 명령.
// run1: 만든 단계를 바로 '이 단계 실행' 으로 돌리고, 실패하면 사용자처럼 재생성한다(2회까지).
// look: 저장된 값을 사람이 보듯 확인 — 틀리면 '틀려요' 에 note 를 적어 다시 만들고(2회까지), 맞으면 '맞아요'.
// act: 채팅 대신 동작 버튼으로 만든다 (dropOn: 드래그해서 놓을 곳)
interface Step { record?: string[]; act?: string; text?: string; dropOn?: Target; say: string; pick?: Target & { via?: Target[] }; run?: boolean; run1?: boolean; look?: { must?: string; never?: string; column?: string; note: string } }
interface ApiInfo { baseUrl: string; token: string }
interface StepLite {
  step_id: number; status: string; generated_code?: string; ai_description?: string;
  execution_result?: { finished_at?: string; error?: string; output?: string; check?: string; saved?: { tables: { columns: string[]; rows: string[][] }[] }[] } | null;
}
const STEPS: Step[] = JSON.parse(readFileSync(process.env.UX_PROMPTS || "", "utf8"));
const REPORT = process.env.UX_REPORT || "pick_report.json";
const ENGINE = process.env.UX_ENGINE || "openai_compat";
const SHOT = REPORT.replace(/\.json$/, "");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const log = (m: string) => process.stdout.write(`[${new Date().toTimeString().slice(0, 8)}] ${m}\n`);
const stamp = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 19);
};
async function waitFor(p: () => Promise<boolean>, ms: number, label: string): Promise<boolean> {
  const t = Date.now();
  while (Date.now() - t < ms) { if (await p()) return true; await sleep(700); }
  log(`⏱ 타임아웃: ${label}`);
  return false;
}

// 조회(GET)는 연결이 한 번 끊겨도 다시 시도하고 원인을 남긴다 (실측 2026-12-17 "fetch failed", 앱은 살아 있었음)
async function fetchRetry(url: string, init: RequestInit): Promise<Response> {
  for (let n = 1; ; n++) {
    try { return await fetch(url, init); } catch (e) {
      log(`  연결 실패 ${n}: ${(e as Error).message} / ${String((e as Error).cause)}`);
      const port = new URL(url).port;
      const ns = spawnSync("netstat", ["-ano", "-p", "tcp"], { encoding: "utf8" }).stdout.split(/\r?\n/);
      log(`  ${port} 상태: ${ns.filter((l) => l.includes(`:${port} `) && /LISTEN/.test(l)).join(" | ") || "듣고 있지 않음"}`);
      if (init.method !== "GET" || n >= 4) throw e;
      await sleep(1500);
    }
  }
}

async function main(): Promise<number> {
  // UX_APP: 포장된 앱(ohdo.exe)으로 같은 시나리오를 돌린다 — UX_USER_DATA 는 테스트 전용 사용자 폴더
  const packaged = process.env.UX_APP || "";
  if (packaged && !process.env.UX_USER_DATA) throw new Error("UX_USER_DATA 필요 (사용자 폴더 보호)");
  const app = await electron.launch(packaged
    ? { executablePath: packaged, args: [`--user-data-dir=${process.env.UX_USER_DATA}`], env: cleanElectronEnv(), timeout: 90_000 }
    : {
        executablePath: electronBinary(), args: [DESKTOP_MAIN_ENTRY], cwd: DESKTOP_V3_DIR,
        env: cleanElectronEnv({ OHDO_PYTHON: VENV_PYTHON, OHDO_PROJECT_ROOT: REPO_ROOT }),
      });
  // 서버 경고(요소 조회 실패 등)를 테스트 로그에 남긴다
  for (const ch of [app.process().stdout, app.process().stderr])
    ch?.on("data", (b: Buffer) => {
      for (const l of b.toString("utf8").split(/\r?\n/)) if (/요소 조회 실패|ElementFromPoint 실패/.test(l)) log(`  [server] ${l.slice(0, 300)}`);
    });
  const picks: object[] = [];
  const attempts: string[][] = [];
  const toasts: string[] = [];
  const kept: object[] = [];
  const first: { step: number; tries: number; ok: boolean; failed: { code?: string; output?: string; error: string }[] }[] = [];
  let sid = "";
  let info: ApiInfo | null = null;
  let problem = "";
  try {
    const win: Page = await app.firstWindow();
    await win.locator("#root").waitFor({ state: "attached", timeout: 20_000 });
    await win.evaluate(() => { window.confirm = () => true; });
    // 선택이 안 붙을 때 원인을 남긴다 — /pick 응답(성공 여부·오류·요소 종류)
    win.on("response", async (r) => {
      if (!/\/pick\/(click|cancel)/.test(r.url()) || r.request().method() === "OPTIONS") return;
      const b = (await r.json().catch(() => ({}))) as Record<string, unknown>;
      const el = b.element as Record<string, unknown> | undefined;
      log(`  [${r.url().split("/").pop()}] ${r.status()} ${JSON.stringify({ success: b.success, cancelled: b.cancelled, error: b.error, x: b.x, y: b.y, type: el?.control_type, name: el?.name })}`);
    });
    info = (await win.evaluate(async () =>
      (await (window as unknown as { ohdo?: { getApiInfo?: () => Promise<unknown> } }).ohdo?.getApiInfo?.()) ?? null,
    )) as ApiInfo | null;
    if (!info) throw new Error("브리지 미연결");
    const call = async (path: string, body?: object) => {
      const r = await fetchRetry(`${info!.baseUrl}${path}`, {
        method: body ? "POST" : "GET",
        headers: { Authorization: `Bearer ${info!.token}`, "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (!r.ok) throw new Error(`${path} → ${r.status}`);
      return r.json();
    };
    const ids = async () => ((await call("/sessions")).sessions as { session_id: string }[]).map((s) => s.session_id);
    const steps = async (): Promise<StepLite[]> => (await call(`/sessions/${sid}`)).session.steps ?? [];
    await call("/ai/engine", { name: ENGINE });

    const before = new Set(await ids());
    const cta = win.getByTestId("empty-create-session");
    if (await cta.count()) await cta.click();
    else { await win.mouse.click(640, 400); await win.keyboard.press("Control+n"); }
    await win.getByTestId("new-session-name").fill(process.env.UX_SESSION_NAME || "요소 선택 테스트");
    await win.getByTestId("new-session-create").click();
    await waitFor(async () => { sid = (await ids()).find((i) => !before.has(i)) ?? ""; return !!sid; }, 15_000, "세션 생성");
    if (!sid) throw new Error("세션 생성 실패");
    await win.locator("textarea").first().waitFor({ state: "visible", timeout: 20_000 });
    if ((await call("/ai/engines")).current !== ENGINE) throw new Error("엔진 불일치");
    log(`세션 ${sid.slice(0, 8)}, 엔진 ${ENGINE}`);

    const runAll = async (label: string) => {
      await sleep(1500);
      const since = stamp();
      log(`전체 실행 (${label})`);
      await win.getByRole("button", { name: /전체 실행|Run all/ }).first().click();
      // 사용자 결정(2026-12-17): 크롬의 유출 비밀번호 경고는 테스트 중에만 치운다 (제품은 그대로)
      const site = STEPS.find((s) => s.run1 && s.pick)?.pick?.window;
      const watcher = site ? spawn(VENV_PYTHON, [join(DEVLOOP_DIR, "scenarios/ux/pick_click.py"), "watch", site], { stdio: "ignore" }) : null;
      const done = await waitFor(
        async () => (await steps()).every((s) => (s.execution_result?.finished_at ?? "") >= since),
        STEPS.length > 8 ? 900_000 : 300_000, "전체 실행",
      ).finally(() => watcher?.kill());
      await sleep(1200);
      toasts.push(...(await win.locator("[data-sonner-toast]").allInnerTexts().catch(() => [])));
      const st = (await steps()).map((s) => s.status);
      log(`  상태 ${st.join(",")}`);
      for (const s of await steps())
        if (s.status === "failed") log(`  STEP ${s.step_id} 오류: ${(s.execution_result?.error ?? "").trim().slice(-500)}`);
      return done;
    };

    const cardOf = (id: number) =>
      win.getByTestId(`step-card-${id}`);
    const regenerate = async (id: number) => {
      log(`⟳ STEP ${id} 재생성`);
      const card = cardOf(id);
      await card.scrollIntoViewIfNeeded();
      await card.hover();
      await card.getByTitle(/^재생성$|같은 요청으로 다시 만들기|Regenerate with/).click();
      const ok = await waitFor(async () => {
        const n = (await steps()).find((x) => x.step_id === id);
        return !!n && n.execution_result == null;
      }, 240_000, "재생성");
      await sleep(1500);
      return ok;
    };
    // 방금 만든 단계만 실행 (사용자가 카드의 실행 버튼을 누르는 것)
    const looks = kept;
    const lookAt = async (index: number, look: NonNullable<Step["look"]>) => {
      for (let t = 0; t < 3; t++) {
        const s = (await steps())[index];
        const tables = (s.execution_result?.saved ?? []).flatMap((f) => f.tables);
        const cells = tables.flatMap((tb) => {
          const at = look.column ? tb.columns.findIndex((c) => new RegExp(look.column!).test(c)) : -1;
          return tb.rows.flatMap((r) => (look.column ? (at < 0 ? [] : [r[at] ?? ""]) : r));
        });
        const bad = !cells.length || cells.some((c) => look.never && new RegExp(look.never).test(c)) ||
          (look.must ? (look.column ? cells.some((c) => !new RegExp(look.must!).test(c)) : !cells.some((c) => new RegExp(look.must!).test(c))) : false);
        looks.push({ step: s.step_id, try: t + 1, bad, check: s.execution_result?.check, cells: cells.slice(0, 8) });
        log(`  값 확인 ${t + 1}: ${bad ? "틀림" : "맞음"} ${JSON.stringify(cells.slice(0, 8))}`);
        if (s.execution_result?.check !== "needed") return;
        if (!bad) { await win.getByTestId(`saved-ok-${s.step_id}`).click(); await sleep(800); return; }
        if (t === 2) return;
        await win.getByTestId(`saved-wrong-${s.step_id}`).click();
        await win.getByTestId(`saved-check-${s.step_id}`).locator("input").fill(look.note);
        await win.getByTestId(`saved-redo-${s.step_id}`).click();
        await waitFor(async () => (await steps())[index].execution_result == null, 240_000, "틀려요 재생성");
        await sleep(1500);
        await runNew(index);
      }
    };
    const runNew = async (index: number) => {
      const id = (await steps())[index].step_id;
      const failed: { code?: string; output?: string; error: string }[] = []; // 실패한 시도의 코드·오류 (원인 분석용)
      for (let t = 0; t < 3; t++) {
        const since = stamp();
        const card = cardOf(id);
        await card.scrollIntoViewIfNeeded();
        await card.hover();
        await card.getByTitle(/이 step 실행|이 단계만 실행|Run this step/i).click();
        const done = await waitFor(
          async () => ((await steps())[index].execution_result?.finished_at ?? "") >= since, 300_000, `단계 ${index + 1} 실행`);
        const s = (await steps())[index];
        const error = (s.execution_result?.error ?? "").trim();
        if (error) failed.push({ code: s.generated_code, output: s.execution_result?.output, error });
        log(`  실행 ${t + 1}: ${s.status}${error ? ` — ${error.split(/\r?\n/).filter((l) => !/chromedriver!|KERNEL32!|ntdll!/.test(l)).join("\n").slice(-700)}` : ""}`);
        if (done && s.status === "completed") { first.push({ step: index + 1, tries: t + 1, ok: true, failed }); return; }
        if (t === 2 || !done || !(await regenerate(id))) { first.push({ step: index + 1, tries: t + 1, ok: false, failed }); return; }
      }
    };

    for (const [i, s] of STEPS.entries()) {
      if (s.record) {
        // 녹화: 시작 버튼 → 실제 마우스·키보드 동작 → 종료 → 검토 창 → 저장
        await win.getByTitle(/작업 녹화 시작|Start recording/i).first().click();
        await sleep(2500);
        const r = spawnSync(VENV_PYTHON, [join(DEVLOOP_DIR, "scenarios/ux", s.record[0]), ...s.record.slice(1)], { encoding: "utf8" });
        log(`  녹화 동작:\n${((r.stdout || "") + (r.stderr || "")).trim().slice(-1800)}`);
        await sleep(1500);
        await win.evaluate(() =>
          (window as unknown as { ohdo: { restoreFromRecord: () => Promise<void> } }).ohdo.restoreFromRecord(),
        );
        await win.getByTitle(/녹화 끝내기|Finish recording/).first().click();
        await win.getByRole("button", { name: /^\d+단계 저장$/ }).waitFor({ state: "visible", timeout: 30_000 });
        await win.screenshot({ path: `${SHOT}_review.png` }).catch(() => {});
        await win.getByRole("button", { name: /^\d+단계 저장$/ }).click();
        await waitFor(async () => (await steps()).length > 0, 20_000, "녹화 저장");
        log(`  녹화된 단계 ${(await steps()).length}개`);
        continue;
      }
      if (s.pick) {
        if (s.run1) {
          const d = spawnSync(VENV_PYTHON, [join(DEVLOOP_DIR, "scenarios/ux/pick_click.py"), "dismiss", s.pick.window], { encoding: "utf8" });
          if (d.stdout?.trim()) log(`  ${d.stdout.trim()}`);
        }
        const btn = win.getByTitle(/UI 요소 선택|버튼·칸 고르기|UI element|Pick a button/i).first();
        let attached = "";
        for (let a = 1; a <= 2 && !attached; a++) {
          await btn.click();
          await sleep(2500); // 오버레이·후크 준비
          const r = spawnSync(VENV_PYTHON, [join(DEVLOOP_DIR, "scenarios/ux/pick_click.py"), "seq", JSON.stringify([...(s.pick.via ?? []), { window: s.pick.window, key: s.pick.key }])], { encoding: "utf8" });
          const clicked = ((r.stdout || "") + (r.stderr || "")).trim().slice(-400);
          log(`  선택 클릭: ${clicked}`);
          const chip = win.getByText(/첨부된 요소|Attached element/).first();
          if (await waitFor(async () => (await chip.count()) > 0, 20_000, "요소 첨부")) attached = await chip.innerText();
          else {
            const bars = await win.locator("div:has(> [data-testid=pick-by-image])").allInnerTexts().catch(() => []);
            log(`  첨부 안 됨: 안내=${JSON.stringify(bars)} 선택 버튼 활성=${await btn.isEnabled().catch(() => "?")}`);
            await call("/pick/cancel", {}).catch(() => {});
            await sleep(1500);
          }
          picks.push({ step: i + 1, attempt: a, clicked, attached });
        }
        log(`  첨부: ${attached || "실패"}`);
        if (!attached) throw new Error(`요소 선택 실패: ${s.pick.key}`);
        // 사용자는 요청을 쓰려고 ohdo 창을 클릭한다 → 펼쳐 둔 시작 메뉴 등이 닫힌다. Playwright 입력은 OS
        // 포커스를 옮기지 않고 focusMainWindow 도 시작 메뉴를 이기지 못해(실측) 실제 마우스로 누른다.
        const box = await win.getByText(/^(실행 프로그램 연결됨|Automation engine connected)/).first().boundingBox();
        const at = await win.evaluate((b) => {
          const edge = (window.outerWidth - window.innerWidth) / 2;
          const top = window.outerHeight - window.innerHeight - edge;
          const k = window.devicePixelRatio;
          return [(window.screenX + edge + b.x) * k, (window.screenY + top + b.y + 6) * k].map(Math.round);
        }, { x: (box?.x ?? 40) + 10, y: box?.y ?? 880 });
        const c = spawnSync(VENV_PYTHON, [join(DEVLOOP_DIR, "scenarios/ux/pick_click.py"), "focus", String(at[0]), String(at[1])], { encoding: "utf8" });
        log(`  ohdo 클릭 (${at}): ${((c.stdout || "") + (c.stderr || "")).trim().slice(-200)}`);
        await sleep(800);
        await win.screenshot({ path: `${SHOT}_pick${i + 1}.png` }).catch(() => {});
      }
      if (s.act) {
        log(`▶ ${i + 1}/${STEPS.length} [${s.act}] ${s.text ?? ""}`);
        const t0 = Date.now();
        await win.getByTestId(`pick-action-${s.act}`).click({ timeout: 5000 });
        if (s.act === "type") {
          await win.getByTestId("pick-action-text").fill(s.text ?? "");
          if (i % 2) await win.getByTestId("pick-action-text").press("Enter");
          else await win.getByTestId("pick-action-type-add").click();
        }
        if (s.dropOn) {
          await sleep(2500);
          const r = spawnSync(VENV_PYTHON, [join(DEVLOOP_DIR, "scenarios/ux/pick_click.py"), "seq", JSON.stringify([s.dropOn])], { encoding: "utf8" });
          log(`  놓을 곳 클릭: ${((r.stdout || "") + (r.stderr || "")).trim().slice(-300)}`);
        }
        if (!(await waitFor(async () => (await steps()).length > i, 20_000, `단계 ${i + 1} 추가`))) {
          const msg = await win.locator("[data-sonner-toast], [role=status]").allInnerTexts().catch(() => []);
          throw new Error(`단계 ${i + 1} 버튼 추가 실패 ${msg.join(" ")}`);
        }
        log(`  추가됨 (${Date.now() - t0}ms, AI 호출 없음)`);
        await sleep(800);
        if (s.run) await runAll(`${i + 1}단계까지`);
        continue;
      }
      log(`▶ ${i + 1}/${STEPS.length} ${s.say}`);
      const ta = win.locator("textarea").first();
      await ta.fill(s.say);
      await ta.press("Enter");
      const ok = await waitFor(async () => {
        const b = await win.locator("div.bg-red-950\\/30").allInnerTexts().catch(() => []);
        if (b.length) throw new Error(`AI 오류 배너: ${b.join(" ").slice(0, 200)}`);
        return (await steps()).length > i;
      }, 240_000, `단계 ${i + 1} 생성`);
      if (!ok) throw new Error(`단계 ${i + 1} 생성 실패`);
      await sleep(1500);
      if (s.run) await runAll(`${i + 1}단계까지`);
      if (s.run1) await runNew(i);
      if (s.look) await lookAt(i, s.look);
    }

    // 녹화하면서 만들어진 파일을 지워, 재실행이 만든 결과만 판정한다
    if (process.env.UX_REMOVE) rmSync(process.env.UX_REMOVE, { force: true });
    if (process.env.UX_CLEAR_DIR)
      for (const f of readdirSync(process.env.UX_CLEAR_DIR)) rmSync(join(process.env.UX_CLEAR_DIR, f), { force: true, recursive: true });
    if (process.env.UX_RESET) {
      const r = spawnSync(VENV_PYTHON, [process.env.UX_RESET], { encoding: "utf8" });
      log(`창 정리: ${((r.stdout || "") + (r.stderr || "")).trim().slice(-200)}`);
    }
    await runAll("최종");
    attempts.push((await steps()).map((s) => s.status));
    await win.screenshot({ path: `${SHOT}_run1.png` }).catch(() => {});
    for (let t = 0; t < 2; t++) {
      const f = (await steps()).find((s) => s.status === "failed");
      if (!f) break;
      if (!(await regenerate(f.step_id))) break;
      await runAll(`재생성 ${t + 1} 후`);
      attempts.push((await steps()).map((s) => s.status));
    }
    await win.screenshot({ path: `${SHOT}_final.png` }).catch(() => {});
  } catch (e) {
    problem = (e as Error).message;
    log(`🚨 ${problem}`);
  }
  let session: object = {};
  if (info && sid) {
    const r = await fetch(`${info.baseUrl}/sessions/${sid}`, { headers: { Authorization: `Bearer ${info.token}` } });
    if (r.ok) session = (await r.json()).session;
  }
  writeFileSync(REPORT, JSON.stringify({ engine: ENGINE, sid, app: packaged || "dev", problem, picks, attempts, toasts, first, looks: kept, session }, null, 2));
  await app.close();
  return problem ? 1 : 0;
}
main().then((c) => process.exit(c), (e) => { log(`🚨 ${e}`); process.exit(1); });
