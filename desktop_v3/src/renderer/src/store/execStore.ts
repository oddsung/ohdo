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
  consoleOpen: boolean;
  _seq: number;
  setRunning: (v: boolean) => void;
  appendLog: (kind: LogLine["kind"], text: string) => void;
  clearLogs: () => void;
  toggleConsole: (open?: boolean) => void;
}

export const useExecStore = create<ExecState>((set) => ({
  running: false,
  logs: [],
  consoleOpen: true,
  _seq: 0,
  // 콘솔은 실행을 시작할 때만 펼친다 — 실행 중에 접어 두면 접힌 채로 둔다.
  setRunning: (v) => set(v ? { running: true, consoleOpen: true } : { running: false }),
  appendLog: (kind, text) =>
    set((st) => ({
      _seq: st._seq + 1,
      logs: [...st.logs, { id: st._seq + 1, kind, text }].slice(-500),
    })),
  clearLogs: () => set({ logs: [] }),
  toggleConsole: (open) => set((st) => ({ consoleOpen: open ?? !st.consoleOpen })),
}));
