// electron-builder beforePack — 실행기가 없거나 낡은 채로 설치본을 만들지 않는다.
// (2026-12-17: 실행기 빌드가 실패했는데 빈 설치 파일이 만들어졌다)
const { existsSync, readdirSync, statSync } = require("fs");
const { join } = require("path");

function newest(dir) {
  let t = 0;
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (e.name === "__pycache__") continue;
    const p = join(dir, e.name);
    t = Math.max(t, e.isDirectory() ? newest(p) : statSync(p).mtimeMs);
  }
  return t;
}

exports.default = async () => {
  const bridge = join(__dirname, "pybridge");
  const exe = join(bridge, "ohdo-bridge.exe");
  const how = "docs/BUILD.md 1~2단계(실행기 만들기·복사)를 다시 하세요.";
  if (!existsSync(exe)) throw new Error(`실행기가 없습니다: ${exe}\n${how}`);
  if (existsSync(join(bridge, "_internal/config/settings.json")))
    throw new Error("실행기에 이 PC 의 settings.json(API 키)이 들어 있습니다. 배포하면 안 됩니다.");
  const root = join(__dirname, "../..");
  const source = Math.max(newest(join(root, "core")), newest(join(root, "api_server")));
  if (statSync(exe).mtimeMs < source) throw new Error(`실행기가 소스보다 오래됐습니다.\n${how}`);
};
