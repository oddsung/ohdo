// SPDX-License-Identifier: AGPL-3.0-or-later
// 커스텀 타이틀바 — VS Code/Cursor/OpenCode 스타일 IDE 셸 (titleBarStyle:hidden + WCO).
//
// 구성(좌→우): oh 로고(홈) · 햄버거 메뉴 · 작업 탭(TabBar 임베드) · 우측 퀵유틸(설정/테마) · [OS 캡션 버튼 영역].
// 메뉴는 묶음 넷 — 작업 / 보기(작업 목록·코드 창·콘솔·화면 크기) / 도구 / 도움말. 언어와 테마는 설정의 "화면"에 있다.
// 이전 좌측 ServerRail(§59)의 유틸 그룹을 이 상단 바로 이전했다(사용자 결정, §78).
// 바탕은 -webkit-app-region: drag 로 창 드래그, 상호작용 요소는 no-drag.
// 우측 paddingRight 는 env(titlebar-area-width) 로 네이티브 캡션 버튼 밑 겹침을 예약한다.
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  Activity,
  FolderInput,
  HelpCircle,
  Info,
  Keyboard,
  KeyRound,
  Menu,
  Minus,
  Moon,
  Plus,
  Settings,
  Sun,
} from "lucide-react";
import { MenuItem, MenuLabel, MenuPopup, MenuSeparator } from "@/components/ui/menu";
import { importFromFolder } from "@/lib/session";
import { KEYS } from "@/lib/shortcuts";
import { useLayoutStore, ZOOM_STEPS } from "@/store/layoutStore";
import { useUiStore } from "@/store/uiStore";
import { useThemeStore } from "@/store/themeStore";
import { TabBar } from "./TabBar";

function IconButton({
  title,
  onClick,
  children,
}: {
  title: string;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      title={title}
      onClick={onClick}
      className="app-region-no-drag flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-discord-muted transition-colors hover:bg-discord-card hover:text-discord-text"
    >
      {children}
    </button>
  );
}

/** 메뉴 안의 "화면 크기  −  100%  +" 줄 — 눌러도 메뉴가 닫히지 않아 여러 번 누를 수 있다. */
function ZoomRow() {
  const { t } = useTranslation();
  const zoom = useLayoutStore((st) => st.zoom);
  const stepZoom = useLayoutStore((st) => st.stepZoom);
  const setZoom = useLayoutStore((st) => st.setZoom);
  const percent = Math.round(zoom * 100);
  const btn =
    "flex h-6 items-center justify-center rounded text-discord-text outline-none transition-colors hover:bg-discord-card focus-visible:bg-discord-card disabled:opacity-40";
  return (
    <div className="flex items-center gap-1 px-2.5 py-1" role="group" aria-label={t("menu.zoom")} data-testid="menu-zoom">
      <span className="h-4 w-4 shrink-0" />
      <span className="ml-1.5 min-w-0 flex-1 truncate text-sm text-discord-text">{t("menu.zoom")}</span>
      <button
        type="button"
        role="menuitem"
        title={`${t("menu.zoomOut")} (${KEYS.zoomOut})`}
        aria-label={t("menu.zoomOut")}
        data-testid="menu-zoom-out"
        disabled={zoom <= ZOOM_STEPS[0] + 0.001}
        onClick={() => stepZoom(-1)}
        className={`${btn} w-6`}
      >
        <Minus className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        role="menuitem"
        title={`${t("menu.zoomReset")} (${KEYS.zoomReset})`}
        aria-label={`${percent}% — ${t("menu.zoomReset")}`}
        data-testid="menu-zoom-value"
        onClick={() => setZoom(1)}
        className={`${btn} w-12 text-xs tabular-nums`}
      >
        {percent}%
      </button>
      <button
        type="button"
        role="menuitem"
        title={`${t("menu.zoomIn")} (${KEYS.zoomIn})`}
        aria-label={t("menu.zoomIn")}
        data-testid="menu-zoom-in"
        disabled={zoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1] - 0.001}
        onClick={() => stepZoom(1)}
        className={`${btn} w-6`}
      >
        <Plus className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

export function TitleBar({ onNewSession }: { onNewSession: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [menuAt, setMenuAt] = useState<{ x: number; y: number } | null>(null);
  const menuButton = useRef<HTMLButtonElement>(null);
  const selectSession = useUiStore((st) => st.selectSession);
  const setSettingsOpen = useUiStore((st) => st.setSettingsOpen);
  const setEnvOpen = useUiStore((st) => st.setEnvOpen);
  const setOnboardingOpen = useUiStore((st) => st.setOnboardingOpen);
  const setSecretsOpen = useUiStore((st) => st.setSecretsOpen);
  const setAboutOpen = useUiStore((st) => st.setAboutOpen);
  const setShortcutsOpen = useUiStore((st) => st.setShortcutsOpen);
  const theme = useThemeStore((st) => st.theme);
  const toggleTheme = useThemeStore((st) => st.toggle);
  const sidebarVisible = useLayoutStore((st) => st.sidebarVisible);
  const codeVisible = useLayoutStore((st) => st.codeVisible);
  const consoleVisible = useLayoutStore((st) => st.consoleVisible);
  const toggleSidebar = useLayoutStore((st) => st.toggleSidebar);
  const setPanels = useLayoutStore((st) => st.setPanels);
  const menuOpen = menuAt !== null;

  const closeMenu = () => setMenuAt(null);
  const pick = (fn: () => void) => () => {
    closeMenu();
    fn();
  };
  const toggleMenu = () => {
    if (menuOpen) return closeMenu();
    const r = menuButton.current?.getBoundingClientRect();
    setMenuAt({ x: r?.left ?? 0, y: (r?.bottom ?? 28) + 4 });
  };

  return (
    <div
      className="app-region-drag relative z-40 flex w-full shrink-0 items-center gap-1 border-b border-black/30 bg-discord-rail pl-1.5"
      style={{
        // 높이 — 화면을 작게(80%) 해도 OS 가 그리는 캡션 버튼보다 낮아지지 않게 한다.
        height: "max(2.25rem, env(titlebar-area-height, 2.25rem))",
        // WCO 네이티브 캡션 버튼(최소화/최대화/닫기) 영역만큼 우측 여백 예약.
        paddingRight: "calc(100vw - env(titlebar-area-width, 100vw) + 6px)",
      }}
    >
      {/* 로고 = 홈(작업 선택 해제 → EmptyState). */}
      <button
        type="button"
        title={t("sidebar.home")}
        onClick={() => selectSession(null)}
        className="app-region-no-drag flex h-6 w-8 shrink-0 items-center justify-center rounded-md bg-discord-accent text-xs font-bold text-white hover:opacity-90"
      >
        oh
      </button>

      {/* 햄버거 메뉴 — 전역 기능의 진입점. 묶음: 작업 / 보기 / 도구 / 도움말. */}
      <button
        ref={menuButton}
        type="button"
        title={t("menu.open")}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        data-testid="menu-button"
        onClick={toggleMenu}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" && !menuOpen) {
            e.preventDefault();
            toggleMenu();
          }
        }}
        className={`app-region-no-drag flex h-7 w-7 shrink-0 items-center justify-center rounded-md transition-colors hover:bg-discord-card hover:text-discord-text ${
          menuOpen ? "bg-discord-card text-discord-text" : "text-discord-muted"
        }`}
      >
        <Menu className="h-4 w-4" />
      </button>
      {menuAt && (
        <MenuPopup at={menuAt} label={t("menu.open")} onClose={closeMenu} trigger={menuButton} width={264} testId="main-menu">
          <MenuLabel testId="menu-group-task">{t("menu.groupTask")}</MenuLabel>
          <MenuItem
            label={t("sidebar.newSession")}
            icon={<Plus className="h-4 w-4" />}
            hint={KEYS.newTask}
            testId="menu-new-task"
            onSelect={pick(onNewSession)}
          />
          <MenuItem
            label={t("menu.importTask")}
            icon={<FolderInput className="h-4 w-4" />}
            testId="menu-import-task"
            onSelect={pick(() => void importFromFolder(qc))}
          />
          <MenuSeparator />
          <MenuLabel testId="menu-group-view">{t("menu.groupView")}</MenuLabel>
          <MenuItem
            label={t("layout.sidebar")}
            hint={KEYS.sidebar}
            checked={sidebarVisible}
            testId="menu-view-sidebar"
            onSelect={toggleSidebar}
          />
          <MenuItem
            label={t("layout.code")}
            checked={codeVisible}
            testId="menu-view-code"
            onSelect={() => setPanels({ codeVisible: !codeVisible })}
          />
          <MenuItem
            label={t("layout.console")}
            checked={consoleVisible}
            testId="menu-view-console"
            onSelect={() => setPanels({ consoleVisible: !consoleVisible })}
          />
          <ZoomRow />
          <MenuSeparator />
          <MenuLabel testId="menu-group-tools">{t("menu.groupTools")}</MenuLabel>
          <MenuItem
            label={t("secrets.title")}
            icon={<KeyRound className="h-4 w-4" />}
            testId="menu-secrets"
            onSelect={pick(() => setSecretsOpen(true))}
          />
          <MenuItem
            label={t("env.title")}
            icon={<Activity className="h-4 w-4" />}
            testId="menu-environment"
            onSelect={pick(() => setEnvOpen(true))}
          />
          <MenuItem
            label={t("settings.title")}
            icon={<Settings className="h-4 w-4" />}
            hint={KEYS.settings}
            testId="menu-settings"
            onSelect={pick(() => setSettingsOpen(true))}
          />
          <MenuSeparator />
          <MenuLabel testId="menu-group-help">{t("menu.groupHelp")}</MenuLabel>
          <MenuItem
            label={t("menu.guide")}
            icon={<HelpCircle className="h-4 w-4" />}
            testId="menu-guide"
            onSelect={pick(() => setOnboardingOpen(true))}
          />
          <MenuItem
            label={t("shortcuts.title")}
            icon={<Keyboard className="h-4 w-4" />}
            testId="menu-shortcuts"
            onSelect={pick(() => setShortcutsOpen(true))}
          />
          <MenuItem
            label={t("about.title")}
            icon={<Info className="h-4 w-4" />}
            testId="menu-about"
            onSelect={pick(() => setAboutOpen(true))}
          />
        </MenuPopup>
      )}

      {/* 새 작업 퀵버튼은 제거(§89 — 작업 목록의 "+" 와 중복, 사용자 결정). 메뉴 항목은 유지. */}
      <div className="mx-0.5 h-4 w-px shrink-0 bg-discord-muted/20" />

      {/* 작업 탭 — 남는 영역은 드래그 유지(TabBar 자체만 no-drag). */}
      <div className="flex h-full min-w-0 flex-1 items-end overflow-hidden">
        <TabBar />
      </div>

      {/* 우측 퀵유틸 — 자주 쓰는 설정/테마만 노출(나머지는 메뉴/팔레트). */}
      <IconButton title={`${t("settings.title")} (${KEYS.settings})`} onClick={() => setSettingsOpen(true)}>
        <Settings className="h-4 w-4" />
      </IconButton>
      <IconButton
        title={theme === "dark" ? t("sidebar.toLightTheme") : t("sidebar.toDarkTheme")}
        onClick={toggleTheme}
      >
        {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </IconButton>
    </div>
  );
}
