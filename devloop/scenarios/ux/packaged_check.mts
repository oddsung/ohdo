// 포장된 앱(win-unpacked/ohdo.exe)을 별도 사용자 폴더로 띄워, 심어 둔 세션을 앱의 실행 경로로 돌려 본다.
//   npx tsx scenarios/ux/packaged_check.mts <ohdo.exe> <user-data-dir> <session_id>
import { _electron as electron } from "playwright";
import { cleanElectronEnv } from "../../src/paths";

const [exe, userData, sessionId] = process.argv.slice(2);
const app = await electron.launch({
  executablePath: exe,
  args: [`--user-data-dir=${userData}`],
  env: cleanElectronEnv(),
  timeout: 90_000,
});
let failed = true;
try {
  console.log("userData:", await app.evaluate(({ app: a }) => a.getPath("userData")));
  const page = await app.firstWindow({ timeout: 90_000 });
  await page.waitForLoadState("domcontentloaded");
  const result = await page.evaluate(async (sid) => {
    const info = await (window as any).ohdo.getApiInfo();
    const url = `${info.baseUrl.replace("http", "ws")}/ws/execute?token=${info.token}&session_id=${sid}&mode=all`;
    return await new Promise<any[]>((resolve, reject) => {
      const steps: any[] = [];
      const ws = new WebSocket(url);
      const timer = setTimeout(() => reject(new Error("시간 초과")), 180_000);
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);
        if (m.type === "step_done") steps.push({ id: m.step_id, ...m.result });
        if (m.type === "done" || m.type === "error") {
          clearTimeout(timer);
          resolve(m.type === "error" ? [...steps, m] : steps);
        }
      };
      ws.onerror = () => reject(new Error("연결 실패"));
    });
  }, sessionId);
  for (const s of result) console.log(JSON.stringify(s).slice(0, 700));
  failed = !result.length || result.some((s) => s.success !== true);
} finally {
  await app.close();
}
console.log(failed ? "FAIL" : "PASS");
process.exit(failed ? 1 : 0);
