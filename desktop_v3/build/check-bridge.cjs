// electron-builder beforePack — 실행기가 없거나 낡은 채로 설치본을 만들지 않는다.
// (2026-12-17: 실행기 빌드가 실패했는데 빈 설치 파일이 만들어졌다)
const { existsSync, readdirSync, statSync } = require("fs");
const { join } = require("path");

function newest(dir) {
  let t = 0;
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (["__pycache__", "settings.json", "prompts_archive"].includes(e.name)) continue; // settings.json 은 이 PC 의 설정
    const p = join(dir, e.name);
    t = Math.max(t, e.isDirectory() ? newest(p) : statSync(p).mtimeMs);
  }
  return t;
}

function find(dir, name) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (e.isDirectory() ? find(join(dir, e.name), name) : e.name === name) return true;
  }
  return false;
}

exports.default = async () => {
  const bridge = join(__dirname, "pybridge");
  const exe = join(bridge, "ohdo-bridge.exe");
  const how = "docs/BUILD.md 1~2단계(실행기 만들기·복사)를 다시 하세요.";
  if (!existsSync(exe)) throw new Error(`실행기가 없습니다: ${exe}\n${how}`);
  if (find(bridge, "settings.json"))
    throw new Error("실행기에 이 PC 의 settings.json(API 키)이 들어 있습니다. 배포하면 안 됩니다.");
  for (const mine of ["_internal/data", "_internal/tmp"])
    if (existsSync(join(bridge, mine)))
      throw new Error(`실행기에 이 PC 에서 쓴 흔적(${mine})이 들어 있습니다. ${how}`);
  const root = join(__dirname, "../..");
  const source = Math.max(
    newest(join(root, "core")),
    newest(join(root, "api_server")),
    newest(join(root, "config")),
    statSync(join(__dirname, "ohdo-bridge.spec")).mtimeMs,
    statSync(join(__dirname, "bridge_entry.py")).mtimeMs,
  );
  if (statSync(exe).mtimeMs < source) throw new Error(`실행기가 소스보다 오래됐습니다.\n${how}`);
};
