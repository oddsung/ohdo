// SPDX-License-Identifier: AGPL-3.0-or-later
// 커맨드 팔레트 (handoff §51, 백로그 #16) — Ctrl+K 로 열어 작업 전환/실행/녹화/요소선택/
// 보기(작업 목록·코드 창·콘솔·화면 크기)/설정 등 주요 동작을 검색·실행. 제목 줄 메뉴의 기능이 여기에도 모두 있다.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  Activity,
  Circle,
  Copy,
  Download,
  Hash,
  HelpCircle,
  Info,
  Keyboard,
  KeyRound,
  ListPlus,
  Moon,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Pin,
  MousePointerClick,
  Play,
  Plus,
  Settings,
  Square,
  Sun,
  Upload,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { duplicateSession, fetchSessions } from "@/api/client";
import { exportTo, importFromFolder } from "@/lib/session";
import { KEYS } from "@/lib/shortcuts";
import { useLayoutStore } from "@/store/layoutStore";
import { useUiStore } from "@/store/uiStore";
import { usePickStore } from "@/store/pickStore";
import { useRecordStore } from "@/store/recordStore";
import { useThemeStore } from "@/store/themeStore";
import { useExecution } from "@/hooks/useExecution";
import { useDialog } from "@/hooks/useDialog";
import { toast } from "@/store/toastStore";

interface Command {
  id: string;
  label: string;
  hint?: string;
  icon: ReactNode;
  run: () => void;
}

export function CommandPalette() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const open = useUiStore((s) => s.paletteOpen);
  const setOpen = useUiStore((s) => s.setPaletteOpen);
  const setSettingsOpen = useUiStore((s) => s.setSettingsOpen);
  const setEnvOpen = useUiStore((s) => s.setEnvOpen);
  const setOnboardingOpen = useUiStore((s) => s.setOnboardingOpen);
  const setSecretsOpen = useUiStore((s) => s.setSecretsOpen);
  const selectedSessionId = useUiStore((s) => s.selectedSessionId);
  const selectSession = useUiStore((s) => s.selectSession);

  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const activeRef = useRef<HTMLButtonElement>(null);

  const { data: sessions } = useQuery({
    queryKey: ["sessions"],
    queryFn: fetchSessions,
    enabled: open,
  });
  const { running, run, stop } = useExecution(selectedSessionId ?? "");
  const recording = useRecordStore((s) => s.recording);
  const startRec = useRecordStore((s) => s.start);
  const stopRec = useRecordStore((s) => s.stopReview);
  const startPick = usePickStore((s) => s.startPick);
  const theme = useThemeStore((s) => s.theme);
  const toggleTheme = useThemeStore((s) => s.toggle);
  const setAboutOpen = useUiStore((s) => s.setAboutOpen);
  const setShortcutsOpen = useUiStore((s) => s.setShortcutsOpen);
  const setImportStepsOpen = useUiStore((s) => s.setImportStepsOpen);
  const chatBusy = useUiStore((s) => s.chatBusy);
  const layout = useLayoutStore();

  // 새 작업은 이름 입력 다이얼로그(§89, NewSessionDialog)를 연다.
  const setNewSessionOpen = useUiStore((s) => s.setNewSessionOpen);

  // 팔레트 열릴 때 검색어/선택 리셋 + 입력 포커스.
  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  const close = () => setOpen(false);
  const { backdrop } = useDialog(open, close); // Esc 는 입력칸 밖에 포커스가 있어도 닫는다

  // 컨텍스트(작업 선택/실행/녹화 상태)에 따라 사용 가능한 명령만 구성.
  const commands: Command[] = [];
  commands.push({
    id: "new-session",
    label: t("palette.newSession"),
    hint: KEYS.newTask,
    icon: <Plus className="h-4 w-4" />,
    run: () => setNewSessionOpen(true),
  });
  if (selectedSessionId && !recording) {
    commands.push(
      running
        ? { id: "stop", label: t("palette.stop"), hint: KEYS.runToggle, icon: <Square className="h-4 w-4" />, run: () => stop() }
        : { id: "run-all", label: t("palette.runAll"), hint: KEYS.runToggle, icon: <Play className="h-4 w-4" />, run: () => run("all", null) },
    );
  }
  if (selectedSessionId && !running) {
    commands.push(
      recording
        ? {
            id: "stop-rec",
            label: t("palette.stopRecording"),
            icon: <Square className="h-4 w-4" />,
            run: () => stopRec(selectedSessionId),
          }
        : { id: "start-rec", label: t("palette.startRecording"), icon: <Circle className="h-4 w-4" />, run: () => startRec(selectedSessionId) },
    );
  }
  if (selectedSessionId && !recording) {
    commands.push({
      id: "pick",
      label: t("palette.pickElement"),
      icon: <MousePointerClick className="h-4 w-4" />,
      run: () => startPick(selectedSessionId ?? undefined),
    });
  }
  if (selectedSessionId && !running && !recording && !chatBusy) {
    commands.push({
      id: "import-steps",
      label: t("importSteps.title"),
      icon: <ListPlus className="h-4 w-4" />,
      run: () => setImportStepsOpen(true),
    });
  }
  if (selectedSessionId) {
    const cur = (sessions ?? []).find((x) => x.session_id === selectedSessionId);
    commands.push({
      id: "duplicate",
      label: t("palette.duplicateSession"),
      icon: <Copy className="h-4 w-4" />,
      run: () =>
        duplicateSession(
          selectedSessionId,
          `${cur?.title || t("chat.untitled")} ${t("session.copySuffix")}`,
        )
          .then((s) => {
            qc.invalidateQueries({ queryKey: ["sessions"] });
            selectSession(s.session_id);
            toast.success(t("session.duplicated"));
          })
          .catch((e) => toast.error(t("session.duplicateFailed", { message: (e as Error).message }))),
    });
    commands.push({
      id: "export",
      label: t("palette.exportSession"),
      icon: <Download className="h-4 w-4" />,
      run: async () => {
        try {
          const path = await exportTo(qc, selectedSessionId);
          if (!path) return;
          toast.success(t("session.exported"));
          void window.ohdo.revealPath(path).catch(() => {});
        } catch (e) {
          toast.error(t("session.exportFailed", { message: (e as Error).message }));
        }
      },
    });
  }
  commands.push({
    id: "import",
    label: t("palette.importProject"),
    icon: <Upload className="h-4 w-4" />,
    run: () => void importFromFolder(qc),
  });
  // ── 보기 — 제목 줄 메뉴의 "보기" 묶음과 같은 동작 ──
  commands.push({
    id: "view-sidebar",
    label: t(layout.sidebarVisible && (layout.sidebarPinned || layout.sidebarPeek) ? "palette.hideSidebar" : "palette.showSidebar"),
    hint: KEYS.sidebar,
    icon: <PanelLeft className="h-4 w-4" />,
    run: () => layout.toggleSidebar(),
  });
  if (layout.sidebarVisible) {
    commands.push({
      id: "pin-sidebar",
      label: t(layout.sidebarPinned ? "sidebar.unpin" : "sidebar.pin"),
      icon: <Pin className="h-4 w-4" />,
      run: () => layout.setPanels({ sidebarPinned: !layout.sidebarPinned }),
    });
  }
  commands.push({
    id: "view-code",
    label: t(layout.codeVisible ? "layout.hideCode" : "layout.showCode"),
    icon: <PanelRight className="h-4 w-4" />,
    run: () => layout.setPanels({ codeVisible: !layout.codeVisible }),
  });
  commands.push({
    id: "view-console",
    label: t(layout.consoleVisible ? "layout.hideConsole" : "layout.showConsole"),
    icon: <PanelBottom className="h-4 w-4" />,
    run: () => layout.setPanels({ consoleVisible: !layout.consoleVisible }),
  });
  commands.push({
    id: "zoom-in",
    label: t("menu.zoomIn"),
    hint: KEYS.zoomIn,
    icon: <ZoomIn className="h-4 w-4" />,
    run: () => layout.stepZoom(1),
  });
  commands.push({
    id: "zoom-out",
    label: t("menu.zoomOut"),
    hint: KEYS.zoomOut,
    icon: <ZoomOut className="h-4 w-4" />,
    run: () => layout.stepZoom(-1),
  });
  commands.push({
    id: "zoom-reset",
    label: t("menu.zoomReset"),
    hint: KEYS.zoomReset,
    icon: <ZoomIn className="h-4 w-4" />,
    run: () => layout.setZoom(1),
  });
  commands.push({
    id: "environment",
    label: t("palette.environment"),
    icon: <Activity className="h-4 w-4" />,
    run: () => setEnvOpen(true),
  });
  commands.push({
    id: "secrets",
    label: t("palette.secrets"),
    icon: <KeyRound className="h-4 w-4" />,
    run: () => setSecretsOpen(true),
  });
  commands.push({
    id: "onboarding",
    label: t("palette.onboarding"),
    icon: <HelpCircle className="h-4 w-4" />,
    run: () => setOnboardingOpen(true),
  });
  commands.push({
    id: "settings",
    label: t("palette.settings"),
    hint: KEYS.settings,
    icon: <Settings className="h-4 w-4" />,
    run: () => setSettingsOpen(true),
  });
  commands.push({
    id: "theme",
    label: t("palette.toggleTheme"),
    icon: theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />,
    run: () => toggleTheme(),
  });
  commands.push({
    id: "shortcuts",
    label: t("shortcuts.title"),
    icon: <Keyboard className="h-4 w-4" />,
    run: () => setShortcutsOpen(true),
  });
  commands.push({
    id: "about",
    label: t("about.title"),
    icon: <Info className="h-4 w-4" />,
    run: () => setAboutOpen(true),
  });
  for (const s of sessions ?? []) {
    if (s.session_id === selectedSessionId) continue;
    commands.push({
      id: `go-${s.session_id}`,
      label: t("palette.goToSession", { title: s.title || t("chat.untitled") }),
      icon: <Hash className="h-4 w-4" />,
      run: () => selectSession(s.session_id),
    });
  }

  const q = query.trim().toLowerCase();
  const filtered = q ? commands.filter((c) => c.label.toLowerCase().includes(q)) : commands;
  const activeIdx = Math.min(active, Math.max(filtered.length - 1, 0));

  // 활성 항목이 보이는 영역 밖(특히 아래쪽)으로 가면 스크롤로 따라가게.
  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: "nearest" });
  }, [activeIdx]);

  if (!open) return null;

  const execute = (cmd?: Command) => {
    if (!cmd) return;
    close();
    cmd.run();
  };

  return (
    <div
      className="fixed inset-0 z-[60] flex items-start justify-center bg-black/50 pt-[18vh] animate-in fade-in duration-100"
      {...backdrop}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("palette.placeholder")}
        className="w-[min(560px,92vw)] overflow-hidden rounded-xl border border-black/10 bg-discord-bg shadow-2xl"
      >
        <input
          ref={inputRef}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((a) => Math.min(a + 1, filtered.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((a) => Math.max(a - 1, 0));
            } else if (e.key === "Enter") {
              e.preventDefault();
              execute(filtered[activeIdx]);
            }
          }}
          placeholder={t("palette.placeholder")}
          aria-label={t("palette.placeholder")}
          className="w-full border-b border-black/10 bg-transparent px-4 py-3 text-sm text-discord-text placeholder:text-discord-muted focus:outline-none"
        />
        <ul className="max-h-[50vh] overflow-y-auto py-1">
          {filtered.length === 0 && (
            <li className="px-4 py-6 text-center text-sm text-discord-muted">{t("palette.empty")}</li>
          )}
          {filtered.map((c, i) => (
            <li key={c.id}>
              <button
                type="button"
                ref={i === activeIdx ? activeRef : null}
                onMouseEnter={() => setActive(i)}
                onClick={() => execute(c)}
                data-testid={`palette-${c.id}`}
                className={`flex w-full items-center gap-3 px-4 py-2 text-left text-sm ${
                  i === activeIdx ? "bg-indigo-600/30 text-discord-text" : "text-discord-text hover:bg-discord-card"
                }`}
              >
                <span className="shrink-0 text-discord-muted">{c.icon}</span>
                <span className="flex-1 truncate">{c.label}</span>
                {c.hint && <span className="shrink-0 font-mono text-[11px] text-discord-muted">{c.hint}</span>}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
