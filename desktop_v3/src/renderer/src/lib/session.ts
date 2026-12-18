// SPDX-License-Identifier: AGPL-3.0-or-later
// 작업 이름·폴더·내보내기·가져오기 — 작업 목록·메뉴·명령 찾기·첫 안내가 같은 동작을 쓴다.
import type { QueryClient } from "@tanstack/react-query";
import { exportSession, fetchSettings, importSession, type SessionSummary } from "@/api/client";
import i18n from "@/i18n";
import { toast } from "@/store/toastStore";
import { useUiStore } from "@/store/uiStore";

export const FOLDER_NAME_MAX = 40;

/** 폴더 이름 다듬기 — 서버(core/session_manager.clean_folder)와 같은 규칙: 공백을 하나로, 40자까지. */
export function cleanFolder(name: string): string {
  return Array.from(name.split(/\s+/).filter(Boolean).join(" ")).slice(0, FOLDER_NAME_MAX).join("");
}

/** 작업들이 쓰는 폴더 이름 (이름순). */
export function folderNames(sessions: SessionSummary[] | undefined): string[] {
  const names = new Set((sessions ?? []).map((s) => s.folder || "").filter(Boolean));
  return [...names].sort((a, b) => a.localeCompare(b));
}

/** 대소문자만 다른 폴더가 이미 있으면 그 폴더의 이름을 돌려준다 (같은 폴더가 둘로 갈리지 않게). */
export function sameFolder(name: string, existing: string[]): string {
  const lower = name.toLowerCase();
  return existing.find((f) => f.toLowerCase() === lower) ?? name;
}

/** 내보낸 폴더를 골라 작업으로 가져온다 (작업 목록·메뉴·명령 찾기 공용). 고르기를 취소하면 아무 일도 없다. */
export async function importFromFolder(qc: QueryClient): Promise<void> {
  const dir = await window.ohdo.pickDirectory();
  if (!dir) return;
  try {
    const s = await importSession(dir);
    qc.invalidateQueries({ queryKey: ["sessions"] });
    useUiStore.getState().selectSession(s.session_id);
    toast.success(i18n.t("session.imported"));
  } catch (e) {
    toast.error(i18n.t("session.importFailed", { message: (e as Error).message }));
  }
}

/** "새 작업 12-17 22:05" — 이 PC 의 시각. */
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
