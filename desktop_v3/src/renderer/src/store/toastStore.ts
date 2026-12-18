// SPDX-License-Identifier: AGPL-3.0-or-later
// 경량 토스트 시스템 (handoff §40 #4) — 외부 의존 없이 zustand 로.
import { create } from "zustand";

export type ToastKind = "success" | "error" | "info";

export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
  action?: { label: string; run: () => void };
}

const MAX_SHOWN = 4;

interface ToastState {
  toasts: Toast[];
  _seq: number;
  push: (kind: ToastKind, message: string, ttlMs?: number, action?: Toast["action"]) => void;
  dismiss: (id: number) => void;
}

export const useToastStore = create<ToastState>((set, get) => ({
  toasts: [],
  _seq: 0,
  push: (kind, message, ttlMs = 3500, action) => {
    const id = get()._seq + 1;
    // 같은 알림은 하나만(새것으로 바꿈), 한 번에 보이는 것은 MAX_SHOWN 개까지 — 오래된 것부터 밀어낸다
    set((st) => ({
      _seq: id,
      toasts: [...st.toasts.filter((x) => x.message !== message || x.kind !== kind), { id, kind, message, action }].slice(
        -MAX_SHOWN,
      ),
    }));
    window.setTimeout(() => get().dismiss(id), ttlMs);
  },
  dismiss: (id) => set((st) => ({ toasts: st.toasts.filter((t) => t.id !== id) })),
}));

/** 컴포넌트 밖(스토어/훅)에서 호출용 헬퍼. */
export const toast = {
  success: (m: string) => useToastStore.getState().push("success", m),
  /** 오류는 읽을 시간을 더 준다. */
  error: (m: string) => useToastStore.getState().push("error", m, 8000),
  info: (m: string) => useToastStore.getState().push("info", m),
  /** 누를 수 있는 알림 (되돌리기 등) — 읽고 누를 시간을 준다. */
  action: (m: string, label: string, run: () => void) =>
    useToastStore.getState().push("info", m, 10_000, { label, run }),
};
