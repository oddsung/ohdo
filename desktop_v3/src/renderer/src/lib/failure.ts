// SPDX-License-Identifier: AGPL-3.0-or-later
// 실행 오류(파이썬 traceback) → 사용자가 읽을 한 문장. 전체 내용은 콘솔에 그대로 남는다.
import i18n from "@/i18n";

const LINE = /^([A-Za-z_][\w.]*(?:Error|Exception|Timeout|Interrupt|Warning|Exit))(?::\s*(.*))?$/;

const KNOWN: [RegExp, string][] = [
  [/Timeout/i, "failure.timeout"],
  [/NoSuchElement|ElementNotFound/i, "failure.notFound"],
  [/SessionNotCreated|InvalidSessionId|NoSuchWindow/i, "failure.browser"],
  [/FileNotFound/i, "failure.file"],
  [/PermissionError/i, "failure.permission"],
  [/ModuleNotFound/i, "failure.library"],
  [/NameError|SyntaxError|IndentationError|AttributeError|TypeError|KeyError|IndexError|ImportError/i, "failure.code"],
];

export function failureReason(error?: string | null): string {
  if (!error) return i18n.t("failure.unknown");
  const lines = error.split(/\r?\n/).map((l) => l.trim());
  for (let i = lines.length - 1; i >= 0; i--) {
    const m = LINE.exec(lines[i]);
    if (!m) continue;
    const type = m[1].split(".").pop() ?? m[1];
    const message = (m[2] ?? "").trim();
    // 자동화 헬퍼·생성 코드가 한국어로 설명한 오류는 그대로 보여준다
    if (/[가-힣]/.test(message)) return message;
    const known = KNOWN.find(([re]) => re.test(type));
    if (known) return message ? `${i18n.t(known[1])} (${message.slice(0, 160)})` : i18n.t(known[1]);
    return message || type;
  }
  return lines.filter(Boolean).pop() ?? i18n.t("failure.unknown");
}
