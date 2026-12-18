// 앱 화면 점검 — 보이지 않는 크롬에 빌드된 화면을 띄우고 실제 서버·실행기에 연결한다 (마우스·창을 쓰지 않음).
//   npx tsx scenarios/ux/ui_check.mts [스크린샷 폴더]      먼저 desktop_v3 에서 npm run build
// 설정·작업 관리·단계 편집·대화 영역·그림 동작·내보내기·메뉴·화면 배치·폴더·단계 가져오기. AI 는 부르지 않는다.
import { spawn } from "child_process";
import { createServer } from "http";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "fs";
import { tmpdir } from "os";
import { extname, join } from "path";
import { chromium, type Page } from "playwright";
import { REPO_ROOT, VENV_PYTHON } from "../../src/paths";

const shots = process.argv[2] || join(REPO_ROOT, "devloop/runs/ui");
mkdirSync(shots, { recursive: true });
const tmp = mkdtempSync(join(tmpdir(), "ohdo_ui_"));
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const results: string[] = [];
let failed = 0;
const check = (ok: unknown, what: string, detail: unknown = "") => {
  if (!ok) failed++;
  results.push(`${ok ? "PASS" : "FAIL"} ${what}${ok ? "" : ` — ${JSON.stringify(detail)}`}`);
};

const py = spawn(
  VENV_PYTHON,
  ["-X", "utf8", "-u", "-m", "api_server", "--port", "8795", "--data-dir", join(tmp, "data"), "--config-dir", join(tmp, "config")],
  { cwd: REPO_ROOT, env: { ...process.env, OHDO_API_TOKEN: "probe" } },
);
let out = "";
py.stdout.on("data", (b) => (out += b));
py.stderr.on("data", (b) => (out += b));
const ui = join(REPO_ROOT, "desktop_v3/out/renderer");
const mime: Record<string, string> = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" };
const web = createServer((q, r) => {
  const name = decodeURIComponent((q.url || "/").split("?")[0]);
  const p = join(ui, name === "/" ? "index.html" : name);
  if (!existsSync(p)) return void r.writeHead(404).end();
  r.writeHead(200, { "Content-Type": mime[extname(p)] || "application/octet-stream" }).end(readFileSync(p));
}).listen(8796);
const browser = await chromium.launch({ channel: "chrome", headless: true });

try {
  while (!out.includes("OHDO_API_READY")) await sleep(200);
  const { port } = JSON.parse(out.split("OHDO_API_READY ")[1].split(/\r?\n/)[0]);
  const base = `http://127.0.0.1:${port}`;
  const call = async (path: string, body?: object, method = body ? "POST" : "GET") => {
    const r = await fetch(base + path, {
      method,
      headers: { Authorization: "Bearer probe", "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    });
    return (await r.json()) as any;
  };
  const exportDir = join(tmp, "내보낸 곳");
  mkdirSync(exportDir);
  const open = async (lang = "ko-KR", viewport = { width: 1280, height: 860 }): Promise<Page> => {
    const page = await browser.newPage({ viewport, locale: lang });
    page.on("pageerror", (e) => check(false, "화면 오류 없음", e.message));
    await page.addInitScript(`localStorage.setItem("ohdo.onboarded","1"); window.__calls=[];
      const image = ${JSON.stringify({ left: 0, top: 0, width: 40, height: 30 })};
      window.ohdo = new Proxy({
        getApiInfo: async () => (${JSON.stringify({ baseUrl: base, token: "probe", port })}),
        onUpdaterEvent: () => () => {}, getAppInfo: async () => ({ version: "0.1.4" }),
        pickDirectory: async () => { window.__calls.push("pickDirectory"); return ${JSON.stringify(exportDir)}; },
        runFxStart: async () => { window.__calls.push("fx"); }, captureRegion: async () => image,
        setZoom: (f) => { window.__zoom = f; },
      }, { get: (t, k) => t[k] ?? (async () => null) });`);
    await page.goto("http://127.0.0.1:8796/");
    await page.waitForTimeout(1200);
    return page;
  };
  const names = async (sid: string) => ((await call(`/sessions/${sid}`)).session.steps as any[]).map((s) => s.user_request);

  for (const n of ["출근 체크", "환율 모으기", "보도자료 정리", "송장 정리", "메일 초안", "주문 확인"]) await call("/sessions", { title: n });
  const sid = (await call("/sessions", { title: "점검용" })).session.session_id as string;
  // 그림 파일은 서버의 캡처 폴더에 직접 둔다 (실제 화면을 찍지 않으려고)
  const caps = join(tmp, "data/sessions", sid, "captures");
  mkdirSync(caps, { recursive: true });
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP8z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg==", "base64");
  writeFileSync(join(caps, "a.png"), png);
  for (const c of ["x = 1", "y = x + 1", "print('결과', y)"])
    await call(`/sessions/${sid}/steps/image-action`, { action: "click", image: "a.png" }).then(async (r) => {
      await call(`/sessions/${sid}/steps/${r.step.step_id}`, { generated_code: c }, "PUT");
    });
  const page = await open();

  // ── 작업 목록
  await page.getByTestId("session-search").fill("정리");
  check((await page.getByText(/보도자료 정리|송장 정리/).count()) === 2 && !(await page.getByText("환율 모으기").count()), "작업 찾기");
  await page.screenshot({ path: join(shots, "1_sessions.png") });
  await page.getByTestId("session-search").fill("");
  const row = page.getByRole("button", { name: /메일 초안/ }).first();
  await row.hover();
  await row.getByTitle("삭제").click();
  await page.getByText("되돌리기").click();
  await sleep(900);
  check(((await call("/sessions")).sessions as any[]).some((s) => s.title === "메일 초안"), "작업 지우고 되돌리기");

  // ── 단계: 복사·끌어서 이동·요청 고치기
  await page.getByText("점검용").first().click();
  await page.getByTestId("step-card-3").waitFor();
  await page.getByTestId("step-card-2").hover();
  await page.getByTestId("step-card-2").getByTitle("복사해서 아래에 넣기").click();
  await page.getByTestId("step-card-4").waitFor();
  const codes = async () => ((await call(`/sessions/${sid}`)).session.steps as any[]).map((s) => s.step_code.trim());
  check(JSON.stringify(await codes()) === JSON.stringify(["x = 1", "y = x + 1", "y = x + 1", "print('결과', y)"]), "단계 복사", await codes());
  await page.getByTestId("step-grip-4").dragTo(page.getByTestId("step-card-1"));
  await sleep(1000);
  check((await codes())[0].startsWith("print"), "끌어서 맨 위로", await codes());
  await page.mouse.move(5, 400);
  await page.getByTestId("step-grip-1").hover();
  await page.mouse.down();
  const to = (await page.getByTestId("step-card-3").boundingBox())!;
  await page.mouse.move(to.x + 60, to.y + to.height / 2, { steps: 12 });
  await page.screenshot({ path: join(shots, "2_drag.png") });
  await page.mouse.up();
  await sleep(1500);
  check((await codes())[2].startsWith("print"), "끌어서 아래로", await codes());
  check((await page.locator("aside").getByText("4단계").count()) === 1, "목록의 단계 수도 바뀜");
  await page.getByRole("button", { name: "전체 실행" }).first().click();
  await page.getByText(/실행 완료|단계가 실패/).first().waitFor({ timeout: 60_000 });
  await sleep(600);
  const ran = ((await call(`/sessions/${sid}`)).session.steps as any[]).map((s) => [s.status, s.execution_result?.output]);
  check(ran.every((r) => r[0] === "completed") && /결과 2/.test(ran[2][1]), "복사·이동한 뒤 전체 실행", ran);
  check(((await page.evaluate("window.__calls")) as string[]).includes("fx"), "실행 중 표시 (기본 켜짐)");
  await page.getByTestId("step-card-2").hover();
  await page.getByTestId("step-card-2").getByTitle("요청을 고쳐 다시 만들기").click();
  await page.getByTestId("step-request-2").fill("고친 요청");
  let sent = "";
  await page.route("**/regenerate", async (r) => {
    if (r.request().method() === "POST") sent = r.request().postData() ?? "";
    await r.fulfill({ status: 200, headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*" }, contentType: "application/json", body: '{"success":false,"error":"시험용"}' });
  });
  await page.screenshot({ path: join(shots, "2_steps.png") });
  await page.getByTestId("step-request-ok-2").click();
  await sleep(500);
  check(sent === '{"user_request":"고친 요청"}', "요청을 고쳐 다시 만들기", sent);

  // ── 대화: 한글 조합 중 Enter, 그만, 예시
  const box = page.getByRole("textbox", { name: /할 일을 적으세요/ });
  await box.fill("안녕");
  await box.dispatchEvent("keydown", { key: "Enter", isComposing: true, bubbles: true });
  await sleep(300);
  check((await box.inputValue()) === "안녕" && !(await page.getByTestId("stop-generate").count()), "한글 조합 중 Enter 는 보내지 않음");

  // ── 그림으로 잡기
  await page.route("**/capture/region", (r) =>
    r.fulfill({ status: 200, headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*" }, contentType: "application/json",
      body: JSON.stringify({ success: true, path: join(caps, "a.png"), width: 40, height: 30, warning: "똑같은 그림이 화면 2곳에 있어 어느 것인지 알 수 없습니다. 옆의 글자까지 넓게 다시 캡처하세요." }) }));
  await page.getByTitle(/그림으로 잡기/).click();
  await page.getByTestId("image-warning").waitFor();
  await page.screenshot({ path: join(shots, "3_image.png") });
  await page.getByTestId("image-action-type").click();
  await page.getByTestId("image-action-text").fill("홍길동");
  await page.getByTestId("image-action-type-add").click();
  await page.getByTestId("step-card-5").waitFor();
  check((await codes())[4] === "type_at_image('a.png', '홍길동')", "그림 자리에 입력 단계", await codes());
  check(!(await page.getByTestId("image-actions").count()), "쓴 그림은 첨부에서 빠짐");

  // ── 내보내기
  await page.locator("aside").getByRole("button", { name: /점검용/ }).first().hover();
  await page.locator("aside").getByRole("button", { name: /점검용/ }).first().getByTitle(/내보내기/).click();
  await page.getByText(/내보냈습니다/).waitFor({ timeout: 20_000 });
  const made = join(exportDir, "점검용");
  check(["main.py", "run.bat", "README.md", "requirements.txt", "session.json", "captures"].every((f) => readdirSync(made).includes(f)) && readdirSync(join(made, "captures")).join() === "a.png", "내보낸 폴더 내용", readdirSync(made));

  // ── 설정
  await page.getByTitle(/설정/).first().click();
  const dlg = page.getByRole("dialog", { name: "설정" });
  await dlg.waitFor();
  check(await dlg.getByTestId("settings-save").isDisabled(), "바꾼 것이 없으면 저장 안 됨");
  await dlg.getByTestId("engine-openai_compat").click();
  await dlg.locator("#set-service").selectOption("deepseek");
  await dlg.locator("#set-api_key").fill("  test-key  ");
  await page.screenshot({ path: join(shots, "4_settings_ai.png") });
  await dlg.locator("#set-service").selectOption("custom");
  await dlg.locator("#set-base_url").fill("http://127.0.0.1:9/v1");
  await dlg.getByTestId("test-ai").click();
  await dlg.getByTestId("test-ai-result").waitFor({ timeout: 90_000 });
  const answer = await dlg.getByTestId("test-ai-result").innerText();
  check(/주소에 연결할 수 없습니다/.test(answer) && !answer.includes("test-key"), "연결 확인 실패를 알림", answer);
  await dlg.locator("#set-delay").fill("");
  await dlg.locator("#set-delay").pressSequentially("0");
  await dlg.locator("#set-fx").uncheck();
  await dlg.getByRole("button", { name: "고르기" }).click();
  await dlg.locator("#set-readme").uncheck();
  await dlg.locator("#set-image").fill("85");
  await dlg.locator("#set-image").scrollIntoViewIfNeeded();
  await page.screenshot({ path: join(shots, "5_settings_run.png") });
  let asked = 0;
  page.on("dialog", (d) => {
    asked++;
    void d.dismiss();
  });
  await page.keyboard.press("Escape");
  await sleep(300);
  check(asked === 1 && (await dlg.count()) === 1, "저장 안 한 변경이 있으면 닫기 전에 물음", asked);
  await dlg.getByTestId("settings-save").click();
  await page.getByText("설정을 저장했습니다").waitFor({ timeout: 15_000 });
  const saved = JSON.parse(readFileSync(join(tmp, "config/settings.json"), "utf8"));
  check(saved.ai.selected === "openai_compat" && saved.ai.available_engines.openai_compat.api_key === "test-key", "AI 설정 저장 (앞뒤 공백 제거)");
  check(saved.execution.step_delay_ms === 0 && saved.execution.image_confidence === 0.85 && saved.visual_feedback.enabled === false, "실행 설정 저장", saved.execution);
  check(saved.logging && saved.image, "화면에 없는 옛 항목도 지우지 않음");
  await page.evaluate("window.__calls = []");
  await page.getByTestId("step-card-1").hover();
  await page.getByTestId("step-card-1").getByTitle("이 단계만 실행").click();
  await sleep(2500);
  check(!((await page.evaluate("window.__calls")) as string[]).includes("fx"), "실행 중 표시 끄기가 적용됨");
  await page.locator("aside").getByRole("button", { name: /점검용/ }).first().hover();
  await page.locator("aside").getByRole("button", { name: /점검용/ }).first().getByTitle(/내보내기/).click();
  await sleep(1500);
  const again = join(exportDir, "점검용_2");
  check(existsSync(again) && !existsSync(join(again, "README.md")) && !((await page.evaluate("window.__calls")) as string[]).includes("pickDirectory"), "내보내기 설정(폴더·설명 파일)이 적용됨", existsSync(again) && readdirSync(again));

  // ── 메뉴·화면 크기·패널·폴더·단계 가져오기 (새 창 — 묻는 창은 모두 "확인"으로 답한다)
  const p2 = await open();
  const asked2: string[] = [];
  p2.on("dialog", (d) => {
    asked2.push(d.message());
    void d.accept();
  });
  const store = (key: string) => p2.evaluate((k) => localStorage.getItem(k), key);
  const folderOf = async (title: string) => ((await call("/sessions")).sessions as any[]).find((x) => x.title === title)?.folder;
  const taskRow = (name: RegExp) => p2.locator("aside").getByRole("button", { name }).first();

  await p2.getByTestId("menu-button").click();
  const menu = p2.getByTestId("main-menu");
  const groups = await Promise.all(["task", "view", "tools", "help"].map((g) => menu.getByTestId(`menu-group-${g}`).count()));
  const items = await menu.getByRole("menuitem").allInnerTexts();
  check(groups.every((n) => n === 1) && ["새 작업", "작업 가져오기…", "비밀값 보관함", "환경 점검", "설정", "시작 안내", "단축키", "ohdo 정보"].every((w) => items.some((x) => x.includes(w))), "메뉴 묶음과 항목", items);
  check(!(await menu.getByText(/English|테마/).count()) && (await menu.getByText("Ctrl+N").count()) === 1 && (await menu.getByText("Ctrl+B").count()) === 1 && (await menu.getByText("Ctrl+,").count()) === 1, "메뉴에 언어·테마가 없고 단축키가 보임");
  check((await menu.getByTestId("menu-view-sidebar").getAttribute("aria-checked")) === "true", "보이는 패널에 체크 표시");
  await p2.keyboard.press("End");
  const atEnd = await p2.evaluate(() => document.activeElement?.getAttribute("data-testid"));
  await p2.keyboard.press("Home");
  await p2.keyboard.press("ArrowDown");
  const atSecond = await p2.evaluate(() => document.activeElement?.getAttribute("data-testid"));
  check(atEnd === "menu-about" && atSecond === "menu-import-task", "메뉴를 화살표·Home·End 로 옮김", [atEnd, atSecond]);
  await p2.screenshot({ path: join(shots, "10_menu.png") });
  await p2.keyboard.press("Escape");
  check(!(await menu.count()) && (await p2.evaluate(() => document.activeElement?.getAttribute("data-testid"))) === "menu-button", "Esc 로 메뉴를 닫으면 포커스가 메뉴 버튼으로");
  await p2.getByTestId("menu-button").click();
  await p2.mouse.click(900, 140);
  check(!(await menu.count()), "바깥을 누르면 메뉴가 닫힘");
  await p2.getByTestId("menu-button").click();
  await menu.getByTestId("menu-shortcuts").click();
  check((await p2.getByTestId("shortcuts-dialog").getByText("Ctrl").count()) >= 8, "단축키 안내 창");
  await p2.keyboard.press("Escape");

  // 화면 크기 — 메뉴·단축키, 다시 열어도 유지
  await p2.getByTestId("menu-button").click();
  await menu.getByTestId("menu-zoom-in").click();
  check((await menu.getByTestId("menu-zoom-value").innerText()) === "110%" && (await store("ohdo.zoom")) === "1.1" && (await p2.evaluate("window.__zoom")) === 1.1, "메뉴에서 화면 크게", await store("ohdo.zoom"));
  await p2.keyboard.press("Escape");
  await taskRow(/점검용/).click({ position: { x: 24, y: 12 } });
  await p2.getByTestId("step-card-1").waitFor();
  await p2.getByRole("textbox", { name: /할 일을 적으세요/ }).click();
  await p2.keyboard.press("Control+=");
  check((await store("ohdo.zoom")) === "1.25", "글을 적는 중에도 Ctrl+= 로 화면 크게", await store("ohdo.zoom"));
  await p2.reload();
  await p2.waitForTimeout(1200);
  check((await p2.evaluate("window.__zoom")) === 1.25, "다시 열어도 화면 크기 유지", await p2.evaluate("window.__zoom"));
  await p2.keyboard.press("Control+-");
  await p2.keyboard.press("Control+0");
  check((await store("ohdo.zoom")) === "1" && (await p2.evaluate("window.__zoom")) === 1, "Ctrl+0 으로 100%");

  // 작업 목록 — 숨기기·고정 풀기
  await p2.keyboard.press("Control+b");
  check(!(await p2.locator("aside").count()), "Ctrl+B 로 작업 목록 숨김");
  await p2.keyboard.press("Control+b");
  check((await p2.locator("aside").count()) === 1 && (await p2.getByTestId("sidebar-pin").getAttribute("aria-pressed")) === "true", "Ctrl+B 로 다시 보임");
  await p2.getByTestId("sidebar-pin").click();
  await p2.mouse.move(800, 400);
  await sleep(300);
  check(!(await p2.locator("aside").count()) && (await p2.getByTestId("sidebar-strip").count()) === 1, "고정을 풀면 왼쪽 띠만 남음");
  await p2.getByTestId("sidebar-strip").hover();
  await p2.getByTestId("sidebar-overlay").waitFor();
  await p2.screenshot({ path: join(shots, "11_sidebar_overlay.png") });
  await p2.mouse.move(120, 300);
  await p2.mouse.move(820, 400, { steps: 5 });
  await sleep(700);
  check(!(await p2.getByTestId("sidebar-overlay").count()), "마우스가 벗어나면 다시 접힘");
  await p2.keyboard.press("Control+b");
  await p2.getByTestId("sidebar-overlay").waitFor();
  await p2.keyboard.press("Escape");
  await sleep(200);
  check(!(await p2.getByTestId("sidebar-overlay").count()), "Ctrl+B 로 펼치고 Esc 로 접음");
  await p2.reload();
  await p2.waitForTimeout(1000);
  check((await p2.getByTestId("sidebar-strip").count()) === 1, "고정 풀림이 다시 열어도 유지");
  await p2.getByTestId("sidebar-strip").hover();
  await p2.getByTestId("sidebar-pin").click();
  check((await p2.getByTestId("sidebar-docked").count()) === 1 && JSON.parse((await store("ohdo.layout"))!).sidebarPinned === true, "다시 고정");

  // 코드 창·콘솔 — 접기와 되살리기, 경계선
  await taskRow(/점검용/).click({ position: { x: 24, y: 12 } });
  await p2.getByTestId("step-card-1").waitFor();
  await p2.getByTestId("code-collapse").click();
  check((await p2.getByTestId("code-restore").count()) === 1 && (await p2.getByTestId("console-panel").count()) === 1, "코드 창 접기 (콘솔은 남음)");
  await p2.getByTestId("console-collapse").click();
  check((await p2.getByTestId("right-strip").count()) === 1, "둘 다 접으면 가는 띠만 남음");
  await p2.screenshot({ path: join(shots, "12_panels_hidden.png") });
  await p2.getByTestId("code-restore").click();
  await p2.getByTestId("console-restore").click();
  check((await p2.getByTestId("code-collapse").count()) === 1 && (await p2.getByTestId("console-panel").count()) === 1, "띠에서 되살림");
  const wide0 = (await p2.getByTestId("sidebar-docked").boundingBox())!.width;
  await p2.getByTestId("splitter-sidebar").focus();
  await p2.keyboard.press("ArrowRight");
  const wide1 = (await p2.getByTestId("sidebar-docked").boundingBox())!.width;
  const bar = (await p2.getByTestId("splitter-sidebar").boundingBox())!;
  await p2.mouse.move(bar.x + 2, 400);
  await p2.mouse.down();
  await p2.mouse.move(bar.x + 2000, 400, { steps: 4 });
  await p2.mouse.up();
  const wide2 = (await p2.getByTestId("sidebar-docked").boundingBox())!.width;
  await p2.getByTestId("splitter-sidebar").dblclick();
  const wide3 = (await p2.getByTestId("sidebar-docked").boundingBox())!.width;
  check(wide0 === 240 && wide1 === 256 && wide2 === 420 && wide3 === 240, "작업 목록 경계선 — 화살표·끌기(최대 너비에서 멈춤)·두 번 눌러 처음으로", [wide0, wide1, wide2, wide3]);
  const code0 = (await p2.getByTestId("code-pane").boundingBox())!.width;
  await p2.getByTestId("splitter-code").focus();
  await p2.keyboard.press("End");
  const chatMin = (await p2.getByTestId("splitter-code").boundingBox())!.x - (await p2.getByTestId("splitter-sidebar").boundingBox())!.x;
  await p2.keyboard.press("ArrowLeft");
  await p2.getByTestId("splitter-code").dblclick();
  const code1 = (await p2.getByTestId("code-pane").boundingBox())!.width;
  check(chatMin >= 320 && Math.abs(code1 - code0) < 2, "코드 창 경계선 — 대화 영역이 320 아래로 줄지 않고, 두 번 누르면 처음 너비", [code0, chatMin, code1]);

  // 폴더 — 만들기·옮기기·끌어 넣기·접기·찾기·꺼내기·이름 바꾸기·풀기
  await taskRow(/출근 체크/).click({ button: "right" });
  await p2.getByTestId("session-new-folder").click();
  check(await p2.getByTestId("folder-name-ok").isDisabled(), "폴더 이름이 비면 확인할 수 없음");
  await p2.getByTestId("folder-name-input").fill("  정리함  ");
  await p2.getByTestId("folder-name-ok").click();
  await p2.getByTestId("folder-header-정리함").waitFor();
  await taskRow(/환율 모으기/).click({ button: "right" });
  await p2.getByTestId("session-move-folder-정리함").click();
  await p2.getByText("'정리함' 폴더로 옮겼습니다").first().waitFor();
  await taskRow(/송장 정리/).dragTo(p2.getByTestId("folder-header-정리함"));
  await sleep(800);
  const inside = await Promise.all(["출근 체크", "환율 모으기", "송장 정리"].map(folderOf));
  check(inside.every((f) => f === "정리함") && (await p2.getByTestId("folder-count-정리함").innerText()) === "3", "폴더를 만들고 메뉴·끌기로 작업을 옮김", inside);
  const order = await p2.locator("aside").evaluate((el) => el.innerText);
  check(order.indexOf("점검용") < order.indexOf("정리함") && order.indexOf("정리함") < order.indexOf("출근 체크"), "폴더 없는 작업이 먼저, 폴더는 그 아래");
  await p2.screenshot({ path: join(shots, "13_folders.png") });
  await p2.getByTestId("folder-header-정리함").click();
  check(!(await p2.locator("aside").getByText("환율 모으기").count()) && JSON.parse((await store("ohdo.layout"))!).collapsedFolders.includes("정리함"), "폴더 접기 (저장됨)");
  await p2.getByTestId("session-search").fill("환율");
  check((await p2.locator("aside").getByText("환율 모으기").count()) === 1 && !(await p2.locator("aside").getByText("출근 체크").count()), "찾으면 접힌 폴더의 작업도 보임");
  await p2.getByTestId("session-search").fill("");
  await p2.getByTestId("folder-header-정리함").click();
  await taskRow(/출근 체크/).click({ position: { x: 24, y: 12 } });
  await p2.getByTestId("menu-button").click();
  await p2.getByTestId("menu-new-task").click();
  check((await p2.getByTestId("new-session-folder").inputValue()) === "정리함", "새 작업의 폴더 처음 값 = 보고 있는 작업의 폴더");
  await p2.getByTestId("new-session-name").fill("폴더 안 새 작업");
  await p2.getByTestId("new-session-create").click();
  await p2.getByText("새 작업을 만들었습니다").waitFor();
  await sleep(500);
  check((await folderOf("폴더 안 새 작업")) === "정리함", "새 작업이 고른 폴더에 들어감");
  await taskRow(/환율 모으기/).click({ button: "right" });
  await p2.getByTestId("session-leave-folder").click();
  await p2.getByText("폴더에서 꺼냈습니다").first().waitFor();
  check((await folderOf("환율 모으기")) === "", "폴더에서 꺼내기");
  await p2.getByTestId("folder-header-정리함").hover();
  await p2.getByTestId("folder-menu-정리함").click();
  await p2.getByTestId("folder-rename").click();
  await p2.getByTestId("folder-name-input").fill("모음");
  await p2.getByTestId("folder-name-ok").click();
  await p2.getByTestId("folder-header-모음").waitFor();
  check((await folderOf("출근 체크")) === "모음" && (await folderOf("송장 정리")) === "모음", "폴더 이름 바꾸기");
  const before = ((await call("/sessions")).sessions as any[]).length;
  await p2.getByTestId("folder-header-모음").click({ button: "right" });
  await p2.getByTestId("folder-dissolve").click();
  await p2.getByText("폴더를 풀었습니다").waitFor();
  const after = (await call("/sessions")).sessions as any[];
  check(after.length === before && after.every((x) => x.folder === "") && /지워지지 않고/.test(asked2.at(-1) ?? ""), "폴더 풀기 — 작업은 지워지지 않고, 그렇게 알림", asked2.at(-1));

  // 다른 작업의 단계 가져오기
  const target = (after.find((x) => x.title === "보도자료 정리").session_id) as string;
  const emptyId = (after.find((x) => x.title === "메일 초안").session_id) as string;
  await taskRow(/보도자료 정리/).click({ position: { x: 24, y: 12 } });
  await p2.getByTestId("chat-empty").waitFor();
  await p2.getByTestId("import-steps-open").click();
  await p2.getByTestId("import-steps-search").fill("점검");
  check((await p2.getByTestId("import-steps-dialog").getByRole("option").count()) === 1 && (await p2.getByTestId("import-steps-confirm").isDisabled()), "가져올 작업 찾기 (고르기 전에는 가져올 수 없음)");
  await p2.getByTestId("import-steps-search").fill("");
  check(await p2.getByTestId(`import-steps-item-${emptyId}`).isDisabled(), "단계가 없는 작업은 고를 수 없음");
  await p2.getByTestId(`import-steps-item-${sid}`).click();
  const line = await p2.getByTestId("import-steps-summary").innerText();
  check(line === "'점검용' 의 5단계를 이 작업 끝에 붙입니다. 복사해 오는 것이라 원래 작업은 바뀌지 않습니다.", "가져오기 전에 알림", line);
  await p2.screenshot({ path: join(shots, "14_import_steps.png") });
  await p2.getByTestId("import-steps-confirm").click();
  await p2.getByText("5단계를 가져왔습니다").waitFor();
  await p2.getByTestId("step-card-5").waitFor();
  const got = (await call(`/sessions/${target}`)).session.steps as any[];
  check(got.length === 5 && got.every((x) => x.status === "pending") && got[4].step_code.trim() === "type_at_image('a.png', '홍길동')", "단계를 가져옴 (아직 실행하지 않은 상태)", got.map((x) => x.status));
  check(await p2.getByTestId("step-card-1").isVisible(), "가져온 첫 단계가 보임");
  await p2.getByTestId("import-steps-open").click();
  await p2.getByTestId(`import-steps-item-${sid}`).click();
  await p2.getByTestId("import-steps-confirm").click();
  await p2.getByTestId("step-card-10").waitFor();
  await sleep(400);
  const top = (await p2.getByTestId("step-card-6").boundingBox())!;
  check(top.y > 0 && top.y < 400 && (await p2.getByTestId("step-card-6").getAttribute("class"))!.includes("border-primary/60"), "두 번째로 가져오면 가져온 첫 단계(6)로 옮겨 가고 그 단계가 골라짐", top);

  // 실패한 단계 — 쉬운 안내를 먼저, 원래 오류는 "자세히" 뒤에
  await p2.route(`**/sessions/${target}`, async (r) => {
    if (r.request().method() !== "GET") return r.fallback();
    const res = await r.fetch();
    const body = await res.json();
    Object.assign(body.session.steps[0], { status: "failed", execution_result: { success: false, error: "Traceback: 원래 오류 글", hint: "창이 열려 있는지 확인한 뒤 다시 실행해 보세요." } });
    await r.fulfill({ response: res, json: body });
  });
  await taskRow(/점검용/).click({ position: { x: 24, y: 12 } });
  await taskRow(/보도자료 정리/).click({ position: { x: 24, y: 12 } });
  await p2.getByTestId("step-hint-1").waitFor();
  const hidden = await p2.getByTestId("step-error-1").count();
  await p2.getByTestId("step-error-toggle-1").click();
  check(!hidden && (await p2.getByTestId("step-hint-1").innerText()).startsWith("창이 열려") && (await p2.getByTestId("step-error-1").innerText()).includes("원래 오류 글") && (await p2.getByTestId("step-status-1").innerText()) === "실패", "실패 안내를 먼저, 원래 오류는 자세히 뒤에");
  await p2.screenshot({ path: join(shots, "15_failed_hint.png") });
  await p2.unroute(`**/sessions/${target}`);

  // 설정의 화면 — 저장해야 바뀌고, 취소하면 버려진다
  await p2.keyboard.press("Control+,");
  const dlg2 = p2.getByRole("dialog", { name: "설정" });
  await dlg2.waitFor();
  await dlg2.getByTestId("set-language").selectOption("en");
  await dlg2.getByTestId("set-zoom").selectOption("1.5");
  await dlg2.getByTestId("set-show-console").uncheck();
  await p2.screenshot({ path: join(shots, "16_settings_screen.png") });
  check((await p2.locator("aside").getByText("작업", { exact: true }).count()) === 1 && (await store("ohdo.zoom")) === "1" && !(await dlg2.getByTestId("settings-save").isDisabled()), "화면 설정은 저장 전에는 바뀌지 않음");
  const asks = asked2.length;
  await p2.keyboard.press("Escape");
  await sleep(300);
  check(asked2.length === asks + 1 && !(await dlg2.count()) && (await store("ohdo.zoom")) === "1" && (await p2.getByTestId("console-panel").count()) === 1, "취소하면(물어본 뒤) 화면 설정이 버려짐");
  await p2.keyboard.press("Control+,");
  await dlg2.getByTestId("set-language").selectOption("en");
  await dlg2.getByTestId("set-zoom").selectOption("1.5");
  await dlg2.getByTestId("set-show-console").uncheck();
  await dlg2.getByTestId("set-show-code").uncheck();
  await dlg2.getByTestId("set-pin-sidebar").uncheck();
  await dlg2.getByTestId("set-theme").selectOption("system");
  await p2.emulateMedia({ colorScheme: "light" });
  await dlg2.getByTestId("settings-save").click();
  await p2.getByText("Settings saved").waitFor();
  const cls = () => p2.evaluate(() => document.documentElement.className);
  check((await store("ohdo.lang")) === "en" && (await p2.getByTestId("menu-button").getAttribute("title")) === "Menu", "설정에서 언어를 바꾸고 저장하면 화면 글이 바뀜");
  check((await store("ohdo.zoom")) === "1.5" && (await p2.evaluate("window.__zoom")) === 1.5 && (await p2.getByTestId("right-strip").count()) === 1 && (await p2.getByTestId("sidebar-strip").count()) === 1, "설정의 화면 크기·패널이 적용됨");
  const light = await cls();
  await p2.emulateMedia({ colorScheme: "dark" });
  await sleep(200);
  check(light.includes("light") && (await cls()).includes("dark") && (await store("ohdo.theme")) === "system", "Windows 설정 따르기 — 바뀌면 바로 따라감", [light, await cls()]);
  await p2.keyboard.press("Control+,");
  const dlg3 = p2.getByRole("dialog", { name: "Settings" });
  await dlg3.getByRole("button", { name: "Defaults" }).click();
  check((await dlg3.getByTestId("set-zoom").inputValue()) === "1" && (await dlg3.getByTestId("set-theme").inputValue()) === "dark" && (await dlg3.getByTestId("set-show-code").isChecked()) && (await dlg3.getByTestId("set-language").inputValue()) === "en", "기본값으로 — 화면 설정도 되돌림 (언어는 그대로)");
  await dlg3.getByTestId("set-language").selectOption("ko");
  await dlg3.getByTestId("settings-save").click();
  await p2.getByText("설정을 저장했습니다").waitFor();
  check((await store("ohdo.zoom")) === "1" && (await cls()).includes("dark") && (await p2.locator("aside").count()) === 1 && (await p2.getByTestId("code-collapse").count()) === 1, "기본값 저장 뒤 화면이 처음 배치로");
  await p2.close();

  // ── 150% 로 키운 1024 창 (= 화면 너비 683) — 잘리는 버튼 없이 들어가야 한다. 밝은 화면·어두운 화면 모두 찍는다
  const small = await open("ko-KR", { width: 683, height: 560 });
  await small.locator("aside").getByRole("button", { name: /점검용/ }).first().click({ position: { x: 24, y: 12 } });
  await small.getByTestId("step-card-1").waitFor();
  const clipped = () => small.evaluate(() => {
    const w = window.innerWidth;
    const bad = [...document.querySelectorAll("button, [role=button], [role=separator]")]
      .map((el) => [el, el.getBoundingClientRect()] as const)
      .filter(([el, r]) => r.width > 0 && (r.left < -0.5 || r.right > w + 0.5) && !(el as HTMLElement).closest("[data-radix-scroll-area-viewport]"))
      .map(([el]) => (el as HTMLElement).title || (el as HTMLElement).innerText.slice(0, 20) || el.getAttribute("data-testid"));
    return { bad, scroll: document.documentElement.scrollWidth > w };
  });
  let fit = await clipped();
  const codeShown = await small.getByTestId("code-pane").isVisible();
  check(!fit.bad.length && !fit.scroll && !codeShown && (await small.getByTestId("import-steps-open").isVisible()) && (await small.getByRole("button", { name: "전체 실행" }).first().isVisible()), "좁은 화면(1024 창의 150%)에서 잘리는 버튼이 없고 코드 창은 감춤", fit);
  const rowFit = await small.locator("aside").getByRole("button", { name: /점검용/ }).first().evaluate((el) => {
    const r = el.getBoundingClientRect();
    return [...el.querySelectorAll("button")].every((b) => b.getBoundingClientRect().right <= r.right + 0.5);
  });
  check(rowFit, "작업 줄의 버튼이 목록 밖으로 잘리지 않음");
  await small.screenshot({ path: join(shots, "17_small_dark.png") });
  await small.setViewportSize({ width: 1024, height: 700 });
  await sleep(400);
  fit = await clipped();
  const pane = (await small.getByTestId("code-pane").boundingBox())!;
  check(!fit.bad.length && !fit.scroll && pane.x + pane.width <= 1024.5, "1024 창에서 작업 목록·대화·코드 창이 모두 들어감", [fit, pane]);
  await small.evaluate(`localStorage.setItem("ohdo.theme","light")`);
  await small.reload();
  await small.waitForTimeout(1000);
  await small.locator("aside").getByRole("button", { name: /점검용/ }).first().click({ position: { x: 24, y: 12 } });
  await small.getByTestId("step-card-1").waitFor();
  await small.getByTestId("menu-button").click();
  await small.screenshot({ path: join(shots, "18_1024_light_menu.png") });
  await small.keyboard.press("Escape");
  await small.locator("aside").getByRole("button", { name: /점검용/ }).first().click({ button: "right" });
  await small.screenshot({ path: join(shots, "19_1024_light_task_menu.png") });
  await small.keyboard.press("Escape");

  // 밝은 화면에서 — 명령 찾기의 말, 환경 점검, 비밀값 보관함, 새로 생긴 화면들
  await small.setViewportSize({ width: 1280, height: 860 });
  await small.keyboard.press("Control+k");
  const cmds = (await small.getByRole("dialog").getByRole("button").allInnerTexts()).join("|");
  check(["작업 가져오기", "현재 작업 내보내기", "버튼·칸 고르기", "설정 열기", "다른 작업의 단계 가져오기", "단축키", "코드 창 접기", "화면 크게"].every((w) => cmds.includes(w)) && !/언어 전환|프로젝트|요소 선택|세션/.test(cmds), "명령 찾기의 말이 앱의 다른 곳과 같음", cmds);
  await small.route("**/environment", (r) =>
    r.fulfill({ status: 200, headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*" }, contentType: "application/json",
      body: JSON.stringify({ success: true, system_info: { os: "Windows", os_version: "11", architecture: "AMD64", python_version: "3.12.4" }, python_version: "3.12.4 (bundled)",
        cli_ai: { installed: false, command: "agy", path: null, version: null, error: null, detail: null },
        packages: { all_required_installed: true, required: [{ package: "pywinauto", import_name: "pywinauto", installed: true, version: "bundled", error: null }], optional: [{ package: "openpyxl", import_name: "openpyxl", installed: false, version: null, error: "No module named 'openpyxl'" }] } }) }));
  await small.getByPlaceholder("명령을 입력하세요…").fill("환경");
  await small.keyboard.press("Enter");
  const envDlg = small.getByRole("dialog", { name: "환경 점검" });
  await envDlg.getByText("pywinauto").waitFor();
  const envText = await envDlg.innerText();
  check(envText.includes("3.12.4 (함께 설치됨)") && /pywinauto\s+함께 설치됨/.test(envText) && /openpyxl\s+없음 \(선택\)/.test(envText) && envText.includes("설치된 AI 프로그램 (agy)") && !/bundled|아키텍처|AMD64|CLI AI|No module/.test(envText), "환경 점검을 쉬운 말로", envText);
  await small.screenshot({ path: join(shots, "20_light_environment.png") });
  await small.keyboard.press("Escape");
  await small.keyboard.press("Control+k");
  await small.getByPlaceholder("명령을 입력하세요…").fill("비밀");
  await small.keyboard.press("Enter");
  const vault = small.getByRole("dialog", { name: "비밀값 보관함" });
  await vault.waitFor();
  await sleep(800);
  const vaultText = await vault.innerText();
  check(!vaultText.includes("라벨") && (!(await vault.getByPlaceholder("gmail_pw").count()) || /이름/.test(vaultText)), "비밀값 보관함은 '이름'이라고 부름", vaultText);
  await small.keyboard.press("Escape");
  const someId = ((await call("/sessions")).sessions as any[]).find((x) => x.title === "송장 정리").session_id as string;
  await call(`/sessions/${someId}`, { folder: "모음" }, "PATCH");
  await small.reload();
  await small.waitForTimeout(1000);
  await small.locator("aside").getByRole("button", { name: /보도자료 정리/ }).first().click({ position: { x: 24, y: 12 } });
  await small.getByTestId("step-card-1").waitFor();
  await small.getByTestId("import-steps-open").click();
  await small.getByTestId(`import-steps-item-${sid}`).click();
  await small.screenshot({ path: join(shots, "21_light_folders_import.png") });
  await small.keyboard.press("Escape");
  await small.getByTestId("menu-button").click();
  await small.getByTestId("menu-shortcuts").click();
  await small.screenshot({ path: join(shots, "22_light_shortcuts.png") });
  await small.keyboard.press("Escape");
  await small.keyboard.press("Control+,");
  await small.getByTestId("set-theme").waitFor();
  await small.screenshot({ path: join(shots, "23_light_settings.png") });
  await small.keyboard.press("Escape");
  await small.getByTestId("code-collapse").click();
  await small.getByTestId("console-collapse").click();
  await small.getByTestId("sidebar-pin").click();
  await small.mouse.move(800, 300);
  await sleep(300);
  await small.getByTestId("sidebar-strip").hover();
  await small.getByTestId("sidebar-overlay").waitFor();
  await small.locator("aside").getByRole("button", { name: /송장 정리/ }).first().click({ button: "right" });
  await small.screenshot({ path: join(shots, "24_light_overlay_strips.png") });
  await small.keyboard.press("Escape");
  check((await small.getByTestId("sidebar-overlay").count()) === 1, "메뉴를 Esc 로 닫아도 펼친 작업 목록은 그대로");
  await call(`/sessions/${someId}`, { folder: "" }, "PATCH");
  await small.close();

  // ── 첫 실행 안내 (밝은 화면) → 설정 → 첫 작업
  const first = await open();
  await first.evaluate(`localStorage.setItem("ohdo.theme","light")`);
  await first.addInitScript(`localStorage.removeItem("ohdo.onboarded")`);
  await first.reload();
  await first.getByRole("button", { name: "다음" }).click();
  await sleep(500);
  await first.getByRole("button", { name: "다음" }).click();
  await first.getByTestId("onboarding-settings").waitFor();
  await first.screenshot({ path: join(shots, "7_onboarding.png") });
  await first.getByTestId("onboarding-settings").click();
  await first.locator("#set-api_key").click({ timeout: 8000 });
  check(true, "첫 안내에서 키를 넣는 곳으로 감");
  await first.keyboard.press("Escape");
  await first.getByRole("button", { name: "다음" }).click();
  await first.getByRole("button", { name: "첫 작업 만들기" }).click();
  await first.getByTestId("chat-empty").waitFor({ timeout: 10_000 });
  const now = new Date();
  const made2 = ((await call("/sessions")).sessions as any[])[0].title as string;
  check(made2.includes(`${String(now.getHours()).padStart(2, "0")}:`), "새 작업 이름의 시각이 이 PC 시각", made2);
  await first.keyboard.press("Control+k");
  await first.getByPlaceholder(/.+/).last().fill("비밀");
  await sleep(300);
  await first.screenshot({ path: join(shots, "8_palette.png") });
  await first.keyboard.press("Enter");
  await sleep(1200);
  await first.screenshot({ path: join(shots, "9_secrets.png") });
  await first.close();

  // ── 빈 작업 + 영어·밝은 화면
  const en = await open("en-US");
  await en.evaluate(`localStorage.setItem("ohdo.lang","en"); localStorage.setItem("ohdo.theme","light")`);
  await en.reload();
  await en.waitForTimeout(1200);
  await en.getByText("주문 확인").first().click();
  await en.getByTestId("chat-empty").waitFor();
  await en.getByTestId("chat-empty").getByRole("button").first().click();
  check(/google/.test(await en.getByRole("textbox", { name: /Describe a task/ }).inputValue()), "예시를 누르면 입력창에 채움");
  const korean = await en.evaluate(() => (document.body.innerText.replace(/"?한국어"?/g, "").match(/[가-힣]+/g) ?? []).filter((w) => !"출근 체크 환율 모으기 보도자료 정리 송장 메일 초안 주문 확인 점검용 새 작업 폴더 안".includes(w)));
  check(korean.length === 0, "영어 화면에 한글 문구가 남지 않음", [korean, await en.evaluate(() => document.body.innerText.split("\n").filter((l) => /구/.test(l)))]);
  await en.screenshot({ path: join(shots, "6_english_light.png") });
  check((await names(sid)).length === 5, "단계 수 유지");
} catch (e) {
  check(false, "끝까지 진행", (e as Error).message.slice(0, 600));
  console.log(out.slice(-1200));
} finally {
  await browser.close();
  web.close();
  py.kill();
  await sleep(1500);
  rmSync(tmp, { recursive: true, force: true });
}
console.log(results.join("\n"));
console.log(failed ? `FAIL ${failed}건` : "모두 통과");
process.exit(failed ? 1 : 0);
