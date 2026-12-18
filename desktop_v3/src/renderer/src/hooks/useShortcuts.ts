// SPDX-License-Identifier: AGPL-3.0-or-later
// 전역 키보드 단축키 (handoff §40 #4 + §51). 화면에 보이는 표는 lib/shortcuts.ts — 함께 고친다.
//   Ctrl/Cmd+K : 커맨드 팔레트 토글 (텍스트 입력 중에도 동작)
//   Ctrl/Cmd+R : 전체 실행 / 실행 중이면 중단
//   Ctrl/Cmd+N : 새 작업
//   Ctrl/Cmd+B : 작업 목록 보이기/숨기기 (입력 중에도 동작)
//   Ctrl/Cmd+, : 설정 (입력 중에도 동작)
//   Ctrl/Cmd+= + - 0 : 화면 크게/작게/100% (입력 중·대화상자 안에서도 동작)
//   Esc        : 요소 선택 카운트다운 취소 (picking 중)
// 텍스트 입력(textarea/input) 포커스 중에는 실행·새 작업 단축키를 가로채지 않는다.
import { useEffect } from "react";

export interface ShortcutHandlers {
  onRunToggle?: () => void;
  onNewSession?: () => void;
  onEscape?: () => void;
  onCommandPalette?: () => void;
  onToggleSidebar?: () => void;
  onSettings?: () => void;
  /** 1 = 크게, -1 = 작게, 0 = 100% 로. */
  onZoom?: (dir: 1 | -1 | 0) => void;
}

/** 화면 크기 단축키인가 — 한글 입력 중에는 e.key 가 "Process" 라서 자판 위치(e.code)도 함께 본다. */
function zoomDir(e: KeyboardEvent): 1 | -1 | 0 | null {
  if (e.altKey) return null;
  if (e.key === "=" || e.key === "+" || e.code === "Equal" || e.code === "NumpadAdd") return 1;
  if (e.key === "-" || e.key === "_" || e.code === "Minus" || e.code === "NumpadSubtract") return -1;
  if (e.key === "0" || e.code === "Digit0" || e.code === "Numpad0") return 0;
  return null;
}

export function useShortcuts({
  onRunToggle,
  onNewSession,
  onEscape,
  onCommandPalette,
  onToggleSidebar,
  onSettings,
  onZoom,
}: ShortcutHandlers): void {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inEditable =
        !!target &&
        (target.tagName === "TEXTAREA" ||
          target.tagName === "INPUT" ||
          target.isContentEditable);

      if (e.key === "Escape") {
        onEscape?.();
        return;
      }
      const mod = e.ctrlKey || e.metaKey;
      // Ctrl/Cmd+K 는 입력 포커스와 무관하게 어디서든 팔레트 토글.
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onCommandPalette?.();
        return;
      }
      if (!mod) return;
      // 화면 크기는 어디서든 (입력 중·대화상자 안에서도) — 브라우저의 기본 확대는 막고 우리 값으로 바꾼다.
      const zoom = zoomDir(e);
      if (zoom !== null) {
        e.preventDefault();
        onZoom?.(zoom);
        return;
      }
      const key = e.key.toLowerCase();
      // Ctrl+R 은 어디서든 브라우저 새로고침으로 넘어가지 않게 막는다.
      if (key === "r") e.preventDefault();
      // 대화상자가 열려 있는 동안에는 뒤 화면의 단축키를 받지 않는다.
      const inDialog = !!document.querySelector('[role="dialog"][aria-modal="true"]');
      if (!e.shiftKey && !e.altKey && (key === "b" || e.code === "KeyB")) {
        e.preventDefault();
        if (!inDialog) onToggleSidebar?.();
        return;
      }
      if (!e.shiftKey && !e.altKey && (key === "," || e.code === "Comma")) {
        e.preventDefault();
        if (!inDialog) onSettings?.();
        return;
      }
      if (inEditable || inDialog) return;

      if (key === "r") {
        onRunToggle?.();
      } else if (key === "n") {
        e.preventDefault();
        onNewSession?.();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onRunToggle, onNewSession, onEscape, onCommandPalette, onToggleSidebar, onSettings, onZoom]);
}
