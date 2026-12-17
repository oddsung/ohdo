// 그림으로 잡기를 앱에서 사용자처럼 — 카메라 버튼 → 화면을 실제 마우스로 끌기 → 동작 버튼 → 전체 실행.
//   npx tsx scenarios/ux/image_app_check.mts <ohdo.exe> <시험용 사용자 폴더> <스크린샷 폴더>
// 주의: 실제 마우스를 쓴다. 시험 창은 image_check.py 의 것과 같다.
import { spawn, spawnSync } from "child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "fs";
import { tmpdir } from "os";
import { join } from "path";
import { _electron as electron } from "playwright";
import { REPO_ROOT, VENV_PYTHON, cleanElectronEnv } from "../../src/paths";

const [exe, userData, shots] = process.argv.slice(2);
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const tmp = mkdtempSync(join(tmpdir(), "ohdo_imgapp_"));
const events = join(tmp, "log.json");
const source = readFileSync(join(REPO_ROOT, "devloop/scenarios/ux/image_check.py"), "utf8");
writeFileSync(join(tmp, "app.py"), source.split("APP = r'''")[1].split("'''")[0]);
const py = (code: string) => {
  const r = spawnSync(VENV_PYTHON, ["-X", "utf8", "-c", code], { encoding: "utf8", cwd: REPO_ROOT });
  if (r.status) console.log(r.stderr.slice(-600));
  return (r.stdout || "").trim();
};
let failed = 0;
const check = (ok: unknown, what: string, detail: unknown = "") => {
  if (!ok) failed++;
  console.log(`${ok ? "PASS" : "FAIL"} ${what}${ok ? "" : ` — ${JSON.stringify(detail)}`}`);
};
const log = () => (existsSync(events) ? (JSON.parse(readFileSync(events, "utf8")) as string[][]) : []);
const windowAt = (x: number) => spawn(VENV_PYTHON, [join(tmp, "app.py"), events, String(x)], { stdio: "ignore" });
// 시험 창 안의 위치 → 화면 좌표
const ORIGIN = `import ctypes,ctypes.wintypes as w;ctypes.windll.shcore.SetProcessDpiAwareness(2);u=ctypes.windll.user32;h=u.FindWindowW(None,'그림 시험 창');p=w.POINT(0,0);u.ClientToScreen(h,ctypes.byref(p));`;

let target = windowAt(1250);
const app = await electron.launch({ executablePath: exe, args: [`--user-data-dir=${userData}`], env: cleanElectronEnv(), timeout: 90_000 });
try {
  const win = await app.firstWindow({ timeout: 90_000 });
  await win.waitForLoadState("domcontentloaded");
  const skip = win.getByRole("button", { name: /건너뛰기/ }).first();
  await skip.click({ timeout: 40_000 }).catch(() => {});
  const info = (await win.evaluate(() => (window as any).ohdo.getApiInfo())) as { baseUrl: string; token: string };
  const steps = async () => {
    const h = { headers: { Authorization: `Bearer ${info.token}` } };
    const list = (await (await fetch(`${info.baseUrl}/sessions`, h)).json()) as any;
    const id = list.sessions.find((s: any) => s.title === "그림 시험").session_id;
    return ((await (await fetch(`${info.baseUrl}/sessions/${id}`, h)).json()) as any).session.steps as any[];
  };
  await win.getByTestId("empty-create-session").click();
  await win.getByTestId("new-session-name").fill("그림 시험");
  await win.getByTestId("new-session-create").click();
  await win.getByTitle(/그림으로 잡기/).waitFor({ timeout: 20_000 });

  const capture = async (x: number, y: number, w: number, h: number) => {
    await win.getByTitle(/그림으로 잡기/).click();
    await sleep(2500);
    py(`${ORIGIN}import pyautogui as a;a.moveTo(p.x+${x},p.y+${y},0.4);a.mouseDown();a.moveTo(p.x+${x + w},p.y+${y + h},0.6);a.mouseUp()`);
    await win.getByTestId("image-actions").waitFor({ timeout: 20_000 });
    await sleep(800);
  };
  await capture(25, 245, 120, 50);
  check(/2곳/.test(await win.getByTestId("image-warning").innerText().catch(() => "")), "같은 버튼이 둘이면 캡처하자마자 알림");
  await win.screenshot({ path: join(shots, "app_image1.png") });
  await win.getByTitle("그림 빼기").click();
  await sleep(500);
  await capture(25, 35, 120, 50);
  check(!(await win.getByTestId("image-warning").count()), "구별되는 그림은 경고 없음", await win.getByTestId("image-actions").innerText());
  await win.screenshot({ path: join(shots, "app_image2.png") });
  await win.getByTestId("image-action-click").click();
  await win.getByTestId("step-card-1").waitFor({ timeout: 15_000 });

  // 창을 옮겨, ohdo 창이 대상을 가릴 수 있는 자리에 둔다
  target.kill();
  await sleep(600);
  rmSync(events, { force: true });
  target = windowAt(300);
  await sleep(2500);
  await win.getByRole("button", { name: "전체 실행" }).first().click();
  for (let i = 0; i < 60 && !(await steps())[0]?.execution_result; i++) await sleep(1000);
  await sleep(1500);
  const s = (await steps())[0];
  check(s.status === "completed" && log().some((e) => e[0] === "save"), "옮긴 창에서 그림을 찾아 클릭", [s.execution_result?.error, log()]);
  check(!/[\\/]/.test(s.step_code), "코드에 경로가 없음", s.step_code);
  await win.screenshot({ path: join(shots, "app_image3.png") });
} catch (e) {
  check(false, "끝까지 진행", (e as Error).message.slice(0, 500));
  for (const p of app.windows()) await p.screenshot({ path: join(shots, "app_image_fail.png") }).catch(() => {});
} finally {
  await app.close();
  target.kill();
  await sleep(500);
  rmSync(tmp, { recursive: true, force: true });
}
console.log(failed ? `FAIL ${failed}건` : "모두 통과");
process.exit(failed ? 1 : 0);
