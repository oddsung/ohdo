// SPDX-License-Identifier: AGPL-3.0-or-later
// 작업 목록이 놓이는 자리 — 고정이면 왼쪽 기둥(경계선으로 너비 조절), 고정을 풀면 왼쪽 끝의 가는 띠만 남고
// 띠에 마우스를 올리거나 Ctrl+B 를 누르면 화면 위에 겹쳐 펼친다. 마우스가 벗어나거나 Esc 를 누르면 다시 접는다
// (메뉴·이름 고치기·대화상자가 열려 있는 동안에는 접지 않는다).
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { ChevronRight } from "lucide-react";
import { SessionSidebar } from "@/components/SessionSidebar";
import { Splitter } from "@/components/Splitter";
import { KEYS } from "@/lib/shortcuts";
import { SIDEBAR_WIDTH, useLayoutStore } from "@/store/layoutStore";

/** 접으면 안 되는 때 — 목록의 메뉴나 대화상자가 떠 있거나, 목록 안의 입력칸에 글을 적는 중. */
function held(panel: HTMLElement | null): boolean {
  if (document.querySelector('[role="menu"], [role="dialog"][aria-modal="true"]')) return true;
  const el = document.activeElement;
  return !!panel && !!el && el.tagName === "INPUT" && panel.contains(el);
}

export function SidebarDock() {
  const { t } = useTranslation();
  const visible = useLayoutStore((st) => st.sidebarVisible);
  const pinned = useLayoutStore((st) => st.sidebarPinned);
  const peek = useLayoutStore((st) => st.sidebarPeek);
  const width = useLayoutStore((st) => st.sidebarWidth);
  const setPeek = useLayoutStore((st) => st.setSidebarPeek);
  const setWidth = useLayoutStore((st) => st.setSidebarWidth);
  const panel = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLButtonElement>(null);
  // 마우스가 한 번 목록 위에 올라온 뒤에만 "벗어나면 접기"를 한다 (Ctrl+B 로 펼친 직후 바로 접히지 않게).
  const entered = useRef(false);

  const overlay = visible && !pinned && peek;
  useEffect(() => {
    if (!overlay) return;
    let timer: number | undefined;
    const close = () => setPeek(false);
    const inside = (target: EventTarget | null) =>
      target instanceof Node && (!!panel.current?.contains(target) || !!strip.current?.contains(target));
    const onMove = (e: MouseEvent) => {
      window.clearTimeout(timer);
      if (inside(e.target)) {
        entered.current = true;
        return;
      }
      if (!entered.current || e.buttons !== 0) return; // 끄는 중(작업을 폴더로 옮기기 등)에는 그대로 둔다
      timer = window.setTimeout(() => {
        if (!held(panel.current)) close();
      }, 350);
    };
    const onDown = (e: MouseEvent) => {
      if (inside(e.target) || held(panel.current)) return;
      close();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing) return;
      // 찾기·이름 고치기 칸의 Esc 는 그 칸의 것 (지우기·취소)
      if ((e.target as HTMLElement | null)?.tagName === "INPUT" || held(panel.current)) return;
      close();
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      entered.current = false;
      // 키보드로 쓰던 중이면 포커스가 사라지지 않게 띠로 돌려놓는다
      if (document.activeElement === document.body) strip.current?.focus({ preventScroll: true });
      window.clearTimeout(timer);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [overlay, setPeek]);

  if (!visible) return null;

  if (pinned)
    return (
      <>
        {/* 저장된 너비가 지금 창보다 넓으면(창을 줄였거나 크게 확대) 대화 영역이 남도록 줄여서 그린다 */}
        <div
          ref={panel}
          className="h-full shrink-0"
          style={{ width, minWidth: SIDEBAR_WIDTH.min, maxWidth: "calc(100vw - 420px)" }}
          data-testid="sidebar-docked"
        >
          <SessionSidebar />
        </div>
        <Splitter
          label={t("layout.resizeSidebar")}
          side="left"
          measure={() => panel.current?.getBoundingClientRect().width ?? width}
          min={SIDEBAR_WIDTH.min}
          max={() => Math.min(SIDEBAR_WIDTH.max, window.innerWidth - 420)}
          onChange={setWidth}
          onReset={() => setWidth(SIDEBAR_WIDTH.initial)}
          testId="splitter-sidebar"
        />
      </>
    );

  return (
    <>
      <button
        ref={strip}
        type="button"
        data-testid="sidebar-strip"
        title={`${t("layout.showSidebar")} (${KEYS.sidebar})`}
        aria-label={t("layout.showSidebar")}
        aria-expanded={peek}
        onMouseEnter={() => {
          entered.current = true;
          setPeek(true);
        }}
        onClick={() => {
          entered.current = false;
          setPeek(!peek);
        }}
        className="flex h-full w-3 shrink-0 items-center justify-center border-r border-black/20 bg-discord-sidebar text-discord-muted transition-colors hover:bg-discord-card hover:text-discord-text focus-visible:bg-discord-card"
      >
        <ChevronRight className="h-3 w-3" />
      </button>
      {peek && (
        <div
          ref={panel}
          data-testid="sidebar-overlay"
          className="absolute inset-y-0 left-3 z-30 border-r border-black/30 shadow-2xl duration-150 animate-in fade-in slide-in-from-left-2"
          style={{ width: Math.min(width, window.innerWidth - 80) }}
          onMouseEnter={() => (entered.current = true)}
        >
          <SessionSidebar />
        </div>
      )}
    </>
  );
}
