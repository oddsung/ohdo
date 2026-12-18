// SPDX-License-Identifier: AGPL-3.0-or-later
// IDE 셸 (§78): 상단 커스텀 타이틀바(로고+메뉴+작업 탭+유틸, WCO) 아래 Discord-like
// 컬럼 — 작업 목록 + 채팅/스텝 + Monaco 코드 뷰어 + 콘솔. 구 좌측 ServerRail(§59)의
// 유틸은 타이틀바로 이전. 전역: 단축키(useShortcuts) + PickOverlay + Toaster.
// 작업 목록·코드 창·콘솔은 숨기거나 너비를 바꿀 수 있다 (store/layoutStore — 이 PC 에 저장).
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Code2, PanelRightOpen, Plus, Terminal } from "lucide-react";
import { fetchSession, fetchBlocks } from "./api/client";
import { buttonVariants } from "./components/ui/button";
import { useUiStore } from "./store/uiStore";
import { usePickStore } from "./store/pickStore";
import { useExecStore } from "./store/execStore";
import "./store/themeStore"; // 모듈 로드 시 테마 적용 (FOUC 방지)
import { useShortcuts } from "./hooks/useShortcuts";
import { useExecution } from "./hooks/useExecution";
import { SidebarDock } from "./components/SidebarDock";
import { Splitter } from "./components/Splitter";
import { SettingsDialog } from "./components/SettingsDialog";
import { EnvironmentDialog } from "./components/EnvironmentDialog";
import { SecretsDialog } from "./components/SecretsDialog";
import { ShortcutsDialog } from "./components/ShortcutsDialog";
import { CHAT_MIN, CODE_WIDTH, useLayoutStore } from "./store/layoutStore";
import { ChatPanel } from "./components/ChatPanel";
import { CodeViewer } from "./components/CodeViewer";
import { LogConsole } from "./components/LogConsole";
import { PickOverlay } from "./components/PickOverlay";
import { CommandPalette } from "./components/CommandPalette";
import { OnboardingWizard, shouldShowOnboarding } from "./components/OnboardingWizard";
import { RecordingReviewDialog } from "./components/RecordingReviewDialog";
import { TitleBar } from "./components/TitleBar";
import { Toaster } from "./components/Toaster";
import { UpdateNotice } from "./components/UpdateNotice";
import { NewSessionDialog } from "./components/NewSessionDialog";
import { AboutDialog } from "./components/AboutDialog";

/** 오른쪽 기둥 — 코드 창(위)과 콘솔(아래). 둘 다 숨기면 다시 펼치는 가는 띠만 남는다.
 *  row: 대화 영역과 함께 놓인 줄 — 좁아서 둘을 나란히 둘 수 없으면 기둥 전체를 감춘다. */
function CodePane({ sessionId, row }: { sessionId: string; row: HTMLDivElement | null }) {
  const { t } = useTranslation();
  const codeVisible = useLayoutStore((st) => st.codeVisible);
  const consoleVisible = useLayoutStore((st) => st.consoleVisible);
  const codeWidth = useLayoutStore((st) => st.codeWidth);
  const setCodeWidth = useLayoutStore((st) => st.setCodeWidth);
  const setPanels = useLayoutStore((st) => st.setPanels);
  const pane = useRef<HTMLDivElement>(null);
  // 줄이 좁으면(창을 줄였거나 크게 확대했을 때) 코드 창을 감춘다 — 편집 중인 코드를 잃지 않게 없애지 않고 가리기만 한다.
  const [roomy, setRoomy] = useState(true);
  useLayoutEffect(() => {
    const el = row;
    if (!el) return;
    const fit = () => setRoomy(el.clientWidth >= CODE_WIDTH.min + CHAT_MIN);
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [row]);
  const show = roomy ? "flex" : "hidden";
  const selectedStepId = useUiStore((st) => st.selectedStepId);
  const selectedBlock = useUiStore((st) => st.selectedBlock);
  const { data: session } = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () => fetchSession(sessionId),
  });
  // 블록 코드는 step 변경 시 함께 바뀌므로 updated_at 을 키에 넣어 자동 갱신.
  const { data: blocks } = useQuery({
    queryKey: ["blocks", sessionId, session?.updated_at],
    queryFn: () => fetchBlocks(sessionId),
    enabled: !!session,
  });
  const step = session?.steps.find((s) => s.step_id === selectedStepId);

  // 표시 대상 결정: 블록 선택 > step 선택. 블록은 stepId=null 로 넘겨 read-only 강제.
  // §73: step 은 누적 generated_code(이전 step 전부 + import) 대신 **그 step 의 코드만**
  // (step_code = 실행 델타, v2 의 블록 단위 표시와 동등). step_code 가 비면 generated_code 폴백.
  let stepId: number | null = step?.step_id ?? null;
  let code = step?.step_code || step?.generated_code || "";
  let title: string | undefined = step ? t("chat.stepLabel", { id: step.step_id }) : undefined;
  if (selectedBlock === "library") {
    stepId = null;
    code = blocks?.library_code ?? "";
    title = t("blocks.libraryTitle");
  } else if (selectedBlock === "initial") {
    stepId = null;
    code = blocks?.initial_code ?? "";
    title = t("blocks.initialTitle");
  }
  if (!codeVisible && !consoleVisible)
    return (
      <div
        className={`${show} w-8 shrink-0 flex-col items-center gap-1 border-l border-black/30 bg-discord-rail py-1.5`}
        data-testid="right-strip"
      >
        <button
          type="button"
          title={t("layout.showCode")}
          data-testid="code-restore"
          onClick={() => setPanels({ codeVisible: true })}
          className="flex h-7 w-7 items-center justify-center rounded text-discord-muted hover:bg-discord-card hover:text-discord-text"
        >
          <Code2 className="h-4 w-4" />
        </button>
        <button
          type="button"
          title={t("layout.showConsole")}
          data-testid="console-restore"
          onClick={() => setPanels({ consoleVisible: true })}
          className="flex h-7 w-7 items-center justify-center rounded text-discord-muted hover:bg-discord-card hover:text-discord-text"
        >
          <Terminal className="h-4 w-4" />
        </button>
      </div>
    );
  return (
    <>
      <Splitter
        label={t("layout.resizeCode")}
        side="right"
        measure={() => pane.current?.getBoundingClientRect().width ?? CODE_WIDTH.min}
        min={CODE_WIDTH.min}
        max={() => Math.min(CODE_WIDTH.max, (row?.clientWidth ?? 0) - CHAT_MIN)}
        onChange={setCodeWidth}
        onReset={() => setCodeWidth(null)}
        className={roomy ? "" : "hidden"}
        testId="splitter-code"
      />
      <div
        ref={pane}
        data-testid="code-pane"
        className={`${show} shrink-0 flex-col`}
        style={{ width: codeWidth ?? "44%", minWidth: CODE_WIDTH.min, maxWidth: `max(${CODE_WIDTH.min}px, calc(100% - ${CHAT_MIN}px))` }}
      >
        {codeVisible ? (
          <div className="min-h-0 flex-1">
            <CodeViewer sessionId={sessionId} stepId={stepId} code={code} title={title} />
          </div>
        ) : (
          <button
            type="button"
            data-testid="code-restore"
            onClick={() => setPanels({ codeVisible: true })}
            className="flex h-8 w-full shrink-0 items-center gap-2 border-b border-black/30 bg-discord-rail px-3 text-xs text-discord-muted hover:text-discord-text"
          >
            <PanelRightOpen className="h-3.5 w-3.5" />
            {t("layout.showCode")}
          </button>
        )}
        <LogConsole fill={!codeVisible} />
      </div>
    </>
  );
}

function EmptyState({ onCreate }: { onCreate: () => void }) {
  const { t } = useTranslation();
  return (
    <main className="flex h-full flex-1 items-center justify-center">
      <div className="flex flex-col items-center text-center text-discord-muted">
        <p className="text-lg">{t("app.welcome")}</p>
        <p className="mt-2 text-sm">{t("app.pickOrCreate")}</p>
        <p className="mt-1 text-xs">{t("app.hint")}</p>
        {/* 빈 상태에서도 곧장 시작할 수 있는 1차 행동 — 이름 입력 다이얼로그(§89)를 연다. */}
        <button
          type="button"
          data-testid="empty-create-session"
          onClick={onCreate}
          className={buttonVariants({ className: "mt-5" })}
        >
          <Plus className="h-4 w-4" />
          {t("app.createSession")}
        </button>
      </div>
    </main>
  );
}

export default function App() {
  const selectedSessionId = useUiStore((st) => st.selectedSessionId);
  const togglePalette = useUiStore((st) => st.togglePalette);
  const onboardingOpen = useUiStore((st) => st.onboardingOpen);
  const setOnboardingOpen = useUiStore((st) => st.setOnboardingOpen);
  const cancelPick = usePickStore((st) => st.cancelPick);

  // 첫 실행이면 온보딩 위저드 자동 오픈 (localStorage 플래그로 1회만).
  useEffect(() => {
    if (shouldShowOnboarding()) setOnboardingOpen(true);
  }, [setOnboardingOpen]);

  // 전역 단축키용 실행 훅 — 작업 미선택 시 빈 문자열(핸들러에서 가드).
  const { run, stop } = useExecution(selectedSessionId ?? "");

  // 새 작업은 이름 입력 다이얼로그(§89)를 거친다 — 생성 로직은 NewSessionDialog 내부.
  const newSessionOpen = useUiStore((st) => st.newSessionOpen);
  const setNewSessionOpen = useUiStore((st) => st.setNewSessionOpen);
  const aboutOpen = useUiStore((st) => st.aboutOpen);
  const setAboutOpen = useUiStore((st) => st.setAboutOpen);
  const settingsOpen = useUiStore((st) => st.settingsOpen);
  const setSettingsOpen = useUiStore((st) => st.setSettingsOpen);
  const envOpen = useUiStore((st) => st.envOpen);
  const setEnvOpen = useUiStore((st) => st.setEnvOpen);
  const secretsOpen = useUiStore((st) => st.secretsOpen);
  const setSecretsOpen = useUiStore((st) => st.setSecretsOpen);
  const shortcutsOpen = useUiStore((st) => st.shortcutsOpen);
  const setShortcutsOpen = useUiStore((st) => st.setShortcutsOpen);
  // 대화 영역과 코드 창이 놓인 줄 — 코드 창이 이 줄의 너비를 보고 들어갈 자리가 있는지 정한다
  const [row, setRow] = useState<HTMLDivElement | null>(null);

  useShortcuts({
    onRunToggle: () => {
      if (!selectedSessionId) return;
      if (useExecStore.getState().running) stop();
      else run("all", null);
    },
    onNewSession: () => setNewSessionOpen(true),
    onEscape: () => cancelPick(),
    onCommandPalette: () => togglePalette(),
    onToggleSidebar: () => useLayoutStore.getState().toggleSidebar(),
    onSettings: () => setSettingsOpen(true),
    onZoom: (dir) => {
      const layout = useLayoutStore.getState();
      if (dir === 0) layout.setZoom(1);
      else layout.stepZoom(dir);
    },
  });

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden">
      <TitleBar onNewSession={() => setNewSessionOpen(true)} />
      <div className="relative flex min-h-0 flex-1">
        <SidebarDock />
        <div className="flex min-w-0 flex-1 flex-col">
          {selectedSessionId ? (
            <div ref={setRow} className="flex min-h-0 min-w-0 flex-1">
              {/* key: 작업을 바꾸면 적던 글·오류 안내·진행 표시가 따라가지 않게 새로 만든다 */}
              <ChatPanel key={selectedSessionId} sessionId={selectedSessionId} />
              <CodePane sessionId={selectedSessionId} row={row} />
            </div>
          ) : (
            <EmptyState onCreate={() => setNewSessionOpen(true)} />
          )}
        </div>
      </div>
      {newSessionOpen && <NewSessionDialog />}
      {aboutOpen && <AboutDialog onClose={() => setAboutOpen(false)} />}
      {/* 작업 목록을 숨겨도 열 수 있게 이 창들은 목록이 아니라 여기에 둔다 */}
      {settingsOpen && <SettingsDialog onClose={() => setSettingsOpen(false)} />}
      {envOpen && <EnvironmentDialog onClose={() => setEnvOpen(false)} />}
      {secretsOpen && <SecretsDialog onClose={() => setSecretsOpen(false)} />}
      {shortcutsOpen && <ShortcutsDialog onClose={() => setShortcutsOpen(false)} />}
      <PickOverlay />
      <CommandPalette />
      {onboardingOpen && <OnboardingWizard onClose={() => setOnboardingOpen(false)} />}
      <RecordingReviewDialog />
      <Toaster />
      <UpdateNotice />
    </div>
  );
}
