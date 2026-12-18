// SPDX-License-Identifier: AGPL-3.0-or-later
// 실행 상태 — live 로그 + 실행 중 여부 (handoff §40 #1).
import { create } from "zustand";

export interface LogLine {
  id: number;
  kind: "log" | "step_done" | "done" | "error";
  text: string;
}

interface ExecState {
  running: boolean;
  logs: LogLine[];
  _seq: number;
  setRunning: (v: boolean) => void;
  appendLog: (kind: LogLine["kind"], text: string) => void;
  clearLogs: () => void;
}

export const useExecStore = create<ExecState>((set) => ({
  running: false,
  logs: [],
  _seq: 0,
  // 콘솔을 보일지는 화면 배치(layoutStore)가 정한다 — 접어 두었으면 실행해도 접힌 채로 두고,
  // 접힌 줄의 초록 점과 줄 수로 실행 중임을 알린다.
  setRunning: (v) => set({ running: v }),
  appendLog: (kind, text) =>
    set((st) => ({
      _seq: st._seq + 1,
      logs: [...st.logs, { id: st._seq + 1, kind, text }].slice(-500),
    })),
  clearLogs: () => set({ logs: [] }),
}));
