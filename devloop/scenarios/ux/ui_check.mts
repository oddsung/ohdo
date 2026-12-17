// 앱 화면 점검 — 보이지 않는 크롬에 빌드된 화면을 띄우고 실제 서버·실행기에 연결한다 (마우스·창을 쓰지 않음).
//   npx tsx scenarios/ux/ui_check.mts [스크린샷 폴더]      먼저 desktop_v3 에서 npm run build
// 설정·세션 관리·단계 편집·대화 영역·그림 동작·내보내기. AI 는 부르지 않는다.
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
  const open = async (lang = "ko-KR"): Promise<Page> => {
    const page = await browser.newPage({ viewport: { width: 1280, height: 860 }, locale: lang });
    page.on("pageerror", (e) => check(false, "화면 오류 없음", e.message));
    await page.addInitScript(`localStorage.setItem("ohdo.onboarded","1"); window.__calls=[];
      const image = ${JSON.stringify({ left: 0, top: 0, width: 40, height: 30 })};
      window.ohdo = new Proxy({
        getApiInfo: async () => (${JSON.stringify({ baseUrl: base, token: "probe", port })}),
        onUpdaterEvent: () => () => {}, getAppInfo: async () => ({ version: "0.1.4" }),
        pickDirectory: async () => { window.__calls.push("pickDirectory"); return ${JSON.stringify(exportDir)}; },
        runFxStart: async () => { window.__calls.push("fx"); }, captureRegion: async () => image,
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

  // ── 세션
  await page.getByTestId("session-search").fill("정리");
  check((await page.getByText(/보도자료 정리|송장 정리/).count()) === 2 && !(await page.getByText("환율 모으기").count()), "세션 찾기");
  await page.screenshot({ path: join(shots, "1_sessions.png") });
  await page.getByTestId("session-search").fill("");
  const row = page.getByRole("button", { name: /메일 초안/ }).first();
  await row.hover();
  await row.getByTitle("삭제").click();
  await page.getByText("되돌리기").click();
  await sleep(900);
  check(((await call("/sessions")).sessions as any[]).some((s) => s.title === "메일 초안"), "세션 지우고 되돌리기");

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

  // ── 첫 실행 안내 (밝은 화면) → 설정 → 첫 세션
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
  await first.getByRole("button", { name: "첫 세션 만들기" }).click();
  await first.getByTestId("chat-empty").waitFor({ timeout: 10_000 });
  const now = new Date();
  const made2 = ((await call("/sessions")).sessions as any[])[0].title as string;
  check(made2.includes(`${String(now.getHours()).padStart(2, "0")}:`), "새 세션 이름의 시각이 이 PC 시각", made2);
  await first.keyboard.press("Control+k");
  await first.getByPlaceholder(/.+/).last().fill("비밀");
  await sleep(300);
  await first.screenshot({ path: join(shots, "8_palette.png") });
  await first.keyboard.press("Enter");
  await sleep(1200);
  await first.screenshot({ path: join(shots, "9_secrets.png") });
  await first.close();

  // ── 빈 세션 + 영어·밝은 화면
  const en = await open("en-US");
  await en.evaluate(`localStorage.setItem("ohdo.lang","en"); localStorage.setItem("ohdo.theme","light")`);
  await en.reload();
  await en.waitForTimeout(1200);
  await en.getByText("주문 확인").first().click();
  await en.getByTestId("chat-empty").waitFor();
  await en.getByTestId("chat-empty").getByRole("button").first().click();
  check(/google/.test(await en.getByRole("textbox", { name: /Describe a task/ }).inputValue()), "예시를 누르면 입력창에 채움");
  const korean = await en.evaluate(() => (document.body.innerText.replace(/"?한국어"?/g, "").match(/[가-힣]+/g) ?? []).filter((w) => !"출근 체크 환율 모으기 보도자료 정리 송장 메일 초안 주문 확인 점검용 새 세션".includes(w)));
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
