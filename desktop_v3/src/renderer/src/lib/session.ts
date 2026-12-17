// SPDX-License-Identifier: AGPL-3.0-or-later
// 세션 이름·내보내기 — 사이드바·명령 찾기·첫 안내가 같은 동작을 쓴다.
import type { QueryClient } from "@tanstack/react-query";
import { exportSession, fetchSettings } from "@/api/client";
import i18n from "@/i18n";

/** "새 세션 12-17 22:05" — 이 PC 의 시각. */
export function suggestedName(): string {
  const d = new Date();
  const two = (n: number) => String(n).padStart(2, "0");
  const stamp = `${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`;
  return i18n.t("sidebar.newSessionName", { stamp });
}

/** 설정에 저장할 폴더가 있으면 그곳으로, 없으면 물어서 내보낸다. 취소하면 null. */
export async function exportTo(qc: QueryClient, sessionId: string): Promise<string | null> {
  const settings = await qc.fetchQuery({ queryKey: ["settings"], queryFn: fetchSettings }).catch(() => null);
  const saved = (settings?.settings.output_project as { default_output_dir?: string } | undefined)?.default_output_dir;
  const dir = saved || (await window.ohdo.pickDirectory());
  return dir ? exportSession(sessionId, dir) : null;
}
