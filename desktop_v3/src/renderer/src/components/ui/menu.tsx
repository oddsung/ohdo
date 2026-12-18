// SPDX-License-Identifier: AGPL-3.0-or-later
// 메뉴 공통 동작 — 제목 줄의 메뉴와 작업·폴더의 메뉴가 같이 쓴다.
// ↑↓ 로 옮기고 Home/End 로 처음·끝, Esc 로 닫으며 포커스를 열기 전 자리로 돌려놓는다. 바깥을 누르면 닫힌다.
// 화면 끝에서 잘리지 않게 body 에 붙여(portal) 고정 위치로 그리고, 넘치면 안쪽으로 당긴다.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { Check } from "lucide-react";

const ITEMS = '[role="menuitem"]:not([disabled]), [role="menuitemcheckbox"]:not([disabled])';

interface MenuPopupProps {
  /** 메뉴를 붙일 자리 (화면 좌표). */
  at: { x: number; y: number };
  label: string;
  onClose: () => void;
  /** 메뉴를 연 버튼 — 이 버튼을 누른 것은 바깥 클릭으로 치지 않는다 (버튼이 스스로 여닫는다). */
  trigger?: RefObject<HTMLElement | null>;
  width?: number;
  testId?: string;
  children: ReactNode;
}

export function MenuPopup({ at, label, onClose, trigger, width = 240, testId, children }: MenuPopupProps) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const [pos, setPos] = useState(at);
  // 닫힐 때 포커스를 돌려줄지 — 바깥을 눌러 닫은 때에는 누른 곳에 포커스를 그대로 둔다.
  const giveBack = useRef(true);

  // 화면 밖으로 나가면 안으로 당긴다.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const x = Math.max(4, Math.min(at.x, window.innerWidth - r.width - 4));
    const y = Math.max(4, Math.min(at.y, window.innerHeight - r.height - 4));
    setPos({ x, y });
  }, [at.x, at.y]);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>(ITEMS)?.focus();
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (ref.current?.contains(target) || trigger?.current?.contains(target)) return;
      giveBack.current = false;
      closeRef.current();
    };
    const onResize = () => closeRef.current();
    window.addEventListener("mousedown", onDown, true);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("mousedown", onDown, true);
      window.removeEventListener("resize", onResize);
      if (giveBack.current && before?.isConnected) before.focus();
    };
    // 열릴 때 한 번만 — trigger 는 ref 라 바뀌지 않는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.nativeEvent.isComposing) return;
    const items = Array.from(ref.current?.querySelectorAll<HTMLElement>(ITEMS) ?? []);
    const at = items.indexOf(document.activeElement as HTMLElement);
    let next: HTMLElement | undefined;
    if (e.key === "ArrowDown") next = items[(at + 1) % items.length];
    else if (e.key === "ArrowUp") next = items[at <= 0 ? items.length - 1 : at - 1];
    else if (e.key === "Home") next = items[0];
    else if (e.key === "End") next = items[items.length - 1];
    else if (e.key === "Escape" || e.key === "Tab") {
      // 뒤의 대화상자·화면이 같은 Esc 를 받지 않게 여기서 끝낸다
      e.preventDefault();
      e.stopPropagation();
      closeRef.current();
      return;
    } else return;
    e.preventDefault();
    e.stopPropagation();
    next?.focus();
  };

  return createPortal(
    <div
      ref={ref}
      role="menu"
      tabIndex={-1}
      aria-label={label}
      data-testid={testId}
      onKeyDown={onKeyDown}
      onContextMenu={(e) => e.preventDefault()}
      style={{ left: pos.x, top: pos.y, width }}
      className="app-region-no-drag fixed z-[75] outline-none max-h-[calc(100vh-8px)] overflow-y-auto rounded-lg border border-black/20 bg-discord-sidebar p-1.5 shadow-xl"
    >
      {children}
    </div>,
    document.body,
  );
}

interface MenuItemProps {
  label: string;
  onSelect: () => void;
  icon?: ReactNode;
  /** 오른쪽에 보이는 단축키. */
  hint?: string;
  /** 켜고 끄는 항목이면 true/false (체크 표시). 보통 항목은 비워 둔다. */
  checked?: boolean;
  disabled?: boolean;
  danger?: boolean;
  testId?: string;
}

export function MenuItem({ label, onSelect, icon, hint, checked, disabled, danger, testId }: MenuItemProps) {
  const toggle = checked !== undefined;
  return (
    <button
      type="button"
      role={toggle ? "menuitemcheckbox" : "menuitem"}
      aria-checked={toggle ? checked : undefined}
      disabled={disabled}
      data-testid={testId}
      onClick={onSelect}
      className={`flex w-full items-center gap-2.5 rounded px-2.5 py-1.5 text-left text-sm outline-none transition-colors hover:bg-discord-card focus-visible:bg-discord-card disabled:opacity-50 ${
        danger ? "text-red-600 dark:text-red-400" : "text-discord-text"
      }`}
    >
      <span className="flex h-4 w-4 shrink-0 items-center justify-center text-discord-muted">
        {toggle ? checked && <Check className="h-4 w-4" /> : icon}
      </span>
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {hint && <span className="shrink-0 pl-3 text-xs text-discord-muted">{hint}</span>}
    </button>
  );
}

export function MenuLabel({ children, testId }: { children: ReactNode; testId?: string }) {
  return (
    <div data-testid={testId} className="px-2.5 pb-0.5 pt-1.5 text-xs font-semibold text-discord-muted">
      {children}
    </div>
  );
}

export function MenuSeparator() {
  return <div role="separator" className="my-1 h-px bg-discord-muted/20" />;
}
