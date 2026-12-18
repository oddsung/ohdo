// SPDX-License-Identifier: AGPL-3.0-or-later
// 대화상자 공통 동작 — Esc 로 닫기(맨 위 창만), 열릴 때 포커스를 안으로·닫힐 때 원래 자리로,
// 바깥(배경)을 누르고 뗀 경우에만 닫기(입력칸에서 끌다가 배경에서 떼도 닫히지 않게).
// onClose 가 없으면(첫 안내) Esc·배경으로 닫지 않고 포커스만 다룬다.
import { useEffect, useRef, type MouseEvent, type RefObject } from "react";

const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

// 열려 있는 대화상자 (연 순서) — Esc 는 맨 위 것만 받는다.
const stack: symbol[] = [];

export interface BackdropProps {
  ref: RefObject<HTMLDivElement | null>;
  onMouseDown: (e: MouseEvent<HTMLDivElement>) => void;
  onMouseUp: (e: MouseEvent<HTMLDivElement>) => void;
}

/** backdrop: 배경 요소에 펼쳐 넣는 props (닫지 않는 창은 ref 만 쓴다). */
export function useDialog(open: boolean, onClose?: (() => void) | null): { backdrop: BackdropProps } {
  const ref = useRef<HTMLDivElement | null>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const pressed = useRef(false);

  useEffect(() => {
    if (!open) return;
    const id = Symbol("dialog");
    stack.push(id);
    const before = document.activeElement as HTMLElement | null;
    const root = ref.current;
    if (root && !root.contains(document.activeElement)) {
      const first = root.querySelector<HTMLElement>("[autofocus]") ?? root.querySelector<HTMLElement>(FOCUSABLE);
      first?.focus();
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing || stack[stack.length - 1] !== id) return;
      closeRef.current?.();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      const at = stack.indexOf(id);
      if (at >= 0) stack.splice(at, 1);
      // 이미 다른 대화상자 안으로 포커스가 옮겨 갔으면 건드리지 않는다
      const now = document.activeElement;
      const elsewhere = !!now && now !== document.body && !root?.contains(now);
      if (!elsewhere && before?.isConnected) before.focus();
    };
  }, [open]);

  return {
    backdrop: {
      ref,
      onMouseDown: (e) => {
        pressed.current = e.target === e.currentTarget;
      },
      onMouseUp: (e) => {
        const both = pressed.current && e.target === e.currentTarget;
        pressed.current = false;
        if (both) closeRef.current?.();
      },
    },
  };
}
