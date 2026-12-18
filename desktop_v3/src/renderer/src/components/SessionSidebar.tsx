// SPDX-License-Identifier: AGPL-3.0-or-later
// 왼쪽 작업 목록 — 찾기, 폴더별 묶음, 새 작업·가져오기, 이름 변경·복제·내보내기·삭제, 실행 프로그램 연결 상태.
// 폴더는 작업에 붙인 이름표일 뿐이다 (서버의 folder 값). 폴더 안의 작업이 없어지면 폴더도 없어진다.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import {
  ChevronRight,
  Copy,
  Folder,
  FolderInput,
  FolderMinus,
  FolderOutput,
  FolderPlus,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import {
  deleteSession,
  duplicateSession,
  fetchHealth,
  fetchSessions,
  renameSession,
  restoreSession,
  updateSession,
  type SessionSummary,
} from "@/api/client";
import { FolderNameDialog } from "@/components/FolderNameDialog";
import { MenuItem, MenuLabel, MenuPopup, MenuSeparator } from "@/components/ui/menu";
import { exportTo, folderNames, importFromFolder, sameFolder } from "@/lib/session";
import { useLayoutStore } from "@/store/layoutStore";
import { useUiStore } from "@/store/uiStore";
import { toast } from "@/store/toastStore";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";

/** 작업을 끌어 폴더로 옮길 때 쓰는 종류 이름 — 단계 끌기(application/x-ohdo-step)와 섞이지 않게 따로 둔다. */
const DRAG_TASK = "application/x-ohdo-task";

function HealthDot() {
  const { t } = useTranslation();
  // 5초마다 다시 확인 — 실행 프로그램이 죽거나 되살아난 것이 점에 바로 보이게.
  const { data, isError } = useQuery({ queryKey: ["health"], queryFn: fetchHealth, refetchInterval: 5000 });
  const ok = !!data && !isError && data.status === "ok";
  return (
    <div className="flex items-center gap-2 text-xs text-discord-muted">
      <span
        className={`inline-block h-2 w-2 rounded-full ${ok ? "bg-discord-green" : "bg-red-500"}`}
        title={ok ? t("bridge.online") : t("bridge.offline")}
      />
      {ok ? t("bridge.online") : t("bridge.offline")}
    </div>
  );
}

/** "방금", "5분 전", "어제"… 오래되면 날짜. */
function timeAgo(iso: string, t: TFunction, lang: string): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const min = Math.floor((Date.now() - at.getTime()) / 60_000);
  if (min < 1) return t("session.justNow");
  if (min < 60) return t("session.minutesAgo", { count: min });
  if (min < 24 * 60) return t("session.hoursAgo", { count: Math.floor(min / 60) });
  if (min < 7 * 24 * 60) return t("session.daysAgo", { count: Math.floor(min / 1440) });
  return at.toLocaleDateString(lang);
}

/** 작업 이름을 줄 안에서 바로 고치는 칸 (§89) — Electron 은 window.prompt 가 없다. Enter=저장, Esc·다른 곳 누르기=취소. */
function RenameInput({
  initial,
  label,
  onCommit,
  onCancel,
}: {
  initial: string;
  label: string;
  onCommit: (title: string) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState(initial);
  return (
    <input
      autoFocus
      data-testid="session-rename-input"
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onClick={(e) => e.stopPropagation()}
      onFocus={(e) => e.currentTarget.select()}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter" && !e.nativeEvent.isComposing) onCommit(draft);
        if (e.key === "Escape") onCancel();
      }}
      onBlur={onCancel}
      aria-label={label}
      className="w-0 flex-1 rounded border border-discord-accent bg-discord-card px-1.5 py-0.5 text-sm text-discord-text outline-none"
    />
  );
}

function SessionRow({
  s,
  busy,
  editing,
  onEditingChange,
  onRenameSubmit,
  onDuplicate,
  onExport,
  onDelete,
  onMenu,
  onDragState,
}: {
  s: SessionSummary;
  busy: boolean;
  editing: boolean;
  onEditingChange: (v: boolean) => void;
  onRenameSubmit: (title: string) => void;
  onDuplicate: () => void;
  onExport: () => void;
  onDelete: () => void;
  /** 메뉴 열기 — at 은 메뉴를 붙일 화면 좌표. */
  onMenu: (at: { x: number; y: number }) => void;
  onDragState: (dragging: boolean) => void;
}) {
  const { t, i18n } = useTranslation();
  const selectedId = useUiStore((st) => st.selectedSessionId);
  const select = useUiStore((st) => st.selectSession);
  const active = selectedId === s.session_id;
  const commitEdit = (draft: string) => {
    const title = draft.trim();
    onEditingChange(false);
    if (!title || title === s.title) return;
    onRenameSubmit(title);
  };
  return (
    <div
      role="button"
      tabIndex={0}
      draggable={!editing && !busy}
      onDragStart={(e) => {
        e.dataTransfer.setData(DRAG_TASK, s.session_id);
        e.dataTransfer.effectAllowed = "move";
        onDragState(true);
      }}
      onDragEnd={() => onDragState(false)}
      onClick={() => select(s.session_id)}
      onContextMenu={(e) => {
        e.preventDefault();
        onMenu({ x: e.clientX, y: e.clientY });
      }}
      onKeyDown={(e) => {
        // 안의 버튼(이름 변경·삭제 등)에서 누른 Enter/Space 는 행 선택으로 받지 않는다
        if (e.target !== e.currentTarget) return;
        if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) {
          e.preventDefault();
          const r = e.currentTarget.getBoundingClientRect();
          onMenu({ x: r.left + 24, y: r.bottom - 4 });
          return;
        }
        if (e.key === " ") e.preventDefault();
        if (!editing && (e.key === "Enter" || e.key === " ")) select(s.session_id);
      }}
      data-testid={`session-row-${s.session_id}`}
      className={`group w-full cursor-pointer rounded px-2 py-2 text-left transition-colors ${
        active ? "bg-discord-card text-discord-text" : "text-discord-muted hover:bg-discord-card/60"
      }`}
    >
      <div className="flex items-center gap-1">
        {editing ? (
          <RenameInput
            initial={s.title || ""}
            label={t("session.namePlaceholder")}
            onCommit={commitEdit}
            onCancel={() => onEditingChange(false)}
          />
        ) : (
          <span className="flex-1 truncate text-sm font-medium" title={s.title || undefined}>
            {s.title || t("chat.untitled")}
          </span>
        )}
        {/* 마우스를 올리거나 키보드로 들어왔을 때만 자리를 차지한다 — 평소에는 이름이 줄 전체를 쓴다 */}
        <span className="flex w-0 items-center overflow-hidden opacity-0 transition-opacity focus-within:w-auto focus-within:opacity-100 group-hover:w-auto group-hover:opacity-100 group-focus-within:w-auto group-focus-within:opacity-100">
          <Button
            size="icon"
            variant="ghost"
            className="h-5 w-5 text-discord-muted hover:text-discord-text"
            title={t("session.rename")}
            disabled={busy}
            onClick={(e) => {
              e.stopPropagation();
              onEditingChange(true);
            }}
          >
            <Pencil className="h-3 w-3" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-5 w-5 text-discord-muted hover:text-discord-text"
            title={t("session.duplicate")}
            disabled={busy}
            onClick={(e) => {
              e.stopPropagation();
              onDuplicate();
            }}
          >
            <Copy className="h-3 w-3" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-5 w-5 text-discord-muted hover:text-discord-text"
            title={t("session.export")}
            disabled={busy}
            onClick={(e) => {
              e.stopPropagation();
              onExport();
            }}
          >
            <FolderOutput className="h-3 w-3" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-5 w-5 text-discord-muted hover:text-red-600 dark:hover:text-red-400"
            title={t("session.delete")}
            disabled={busy}
            onClick={(e) => {
              e.stopPropagation();
              onDelete();
            }}
          >
            <Trash2 className="h-3 w-3" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-5 w-5 text-discord-muted hover:text-discord-text"
            title={t("session.more")}
            aria-haspopup="menu"
            data-testid="session-more"
            disabled={busy}
            onClick={(e) => {
              e.stopPropagation();
              const r = e.currentTarget.getBoundingClientRect();
              onMenu({ x: r.left, y: r.bottom + 2 });
            }}
          >
            <MoreHorizontal className="h-3 w-3" />
          </Button>
        </span>
      </div>
      <div className="mt-0.5 text-xs text-discord-muted">
        {t("chat.stepsInfo", { count: s.total_steps })} · {timeAgo(s.updated_at, t, i18n.language)}
      </div>
    </div>
  );
}

type OpenMenu =
  | { kind: "task"; s: SessionSummary; at: { x: number; y: number } }
  | { kind: "folder"; name: string; at: { x: number; y: number } };

type NameDialog = { mode: "new"; s: SessionSummary } | { mode: "rename"; folder: string };

export function SessionSidebar() {
  const qc = useQueryClient();
  const { t } = useTranslation();
  const select = useUiStore((st) => st.selectSession);
  const closeTab = useUiStore((st) => st.closeTab);
  // 새 작업은 이름 입력 다이얼로그(§89, NewSessionDialog)를 연다 — 생성 로직은 그쪽.
  const setNewSessionOpen = useUiStore((st) => st.setNewSessionOpen);
  const pinned = useLayoutStore((st) => st.sidebarPinned);
  const setPanels = useLayoutStore((st) => st.setPanels);
  const collapsed = useLayoutStore((st) => st.collapsedFolders);
  const toggleFolder = useLayoutStore((st) => st.toggleFolder);
  const renameFolderState = useLayoutStore((st) => st.renameFolderState);
  const [query, setQuery] = useState("");
  const [menu, setMenu] = useState<OpenMenu | null>(null);
  const [nameDialog, setNameDialog] = useState<NameDialog | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [dropOn, setDropOn] = useState<string | null>(null); // 끌어온 작업을 놓으려는 곳 ("" = 폴더 밖)
  const [importing, setImporting] = useState(false);
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["sessions"],
    queryFn: fetchSessions,
  });

  // ── 작업 이름변경 / 삭제 (§47 (A)유형) ──
  const renameMut = useMutation({
    mutationFn: (vars: { id: string; title: string }) => renameSession(vars.id, vars.title),
    onSuccess: (_d, vars) => {
      qc.invalidateQueries({ queryKey: ["sessions"] });
      qc.invalidateQueries({ queryKey: ["session", vars.id] });
      toast.success(t("session.renamed"));
    },
    onError: (e: Error) => toast.error(t("session.renameFailed", { message: e.message })),
  });
  const deleteMut = useMutation({
    mutationFn: (id: string) => deleteSession(id),
    onSuccess: (_d, id) => {
      qc.invalidateQueries({ queryKey: ["sessions"] });
      closeTab(id); // 탭에서 제거 + 활성 탭이었으면 인접 탭으로 전환
      toast.action(t("session.deleted"), t("session.undo"), () => {
        restoreSession(id)
          .then(() => {
            qc.invalidateQueries({ queryKey: ["sessions"] });
            select(id);
          })
          .catch((e: Error) => toast.error(t("session.restoreFailed", { message: e.message })));
      });
    },
    onError: (e: Error) => toast.error(t("session.deleteFailed", { message: e.message })),
  });
  const duplicateMut = useMutation({
    mutationFn: (s: SessionSummary) =>
      duplicateSession(
        s.session_id,
        `${s.title || t("chat.untitled")} ${t("session.copySuffix")}`,
      ),
    onSuccess: (session) => {
      qc.invalidateQueries({ queryKey: ["sessions"] });
      select(session.session_id);
      toast.success(t("session.duplicated"));
    },
    onError: (e: Error) => toast.error(t("session.duplicateFailed", { message: e.message })),
  });
  // ── 내보내기 (§47 #15) — 네이티브 폴더 선택 후 브리지 호출 ──
  const exportMut = useMutation({
    mutationFn: (vars: { id: string }) => exportTo(qc, vars.id),
    onSuccess: (path) => {
      if (!path) return; // 폴더 고르기를 취소
      toast.success(t("session.exported"));
      void window.ohdo.revealPath(path).catch(() => {});
    },
    onError: (e: Error) => toast.error(t("session.exportFailed", { message: e.message })),
  });
  // ── 폴더 — 작업 하나 또는 폴더 안의 작업 모두의 folder 값을 바꾼다 ──
  const folderMut = useMutation({
    mutationFn: async (vars: { ids: string[]; folder: string; done: string }) => {
      const results = await Promise.allSettled(vars.ids.map((id) => updateSession(id, { folder: vars.folder })));
      const failed = results.find((r): r is PromiseRejectedResult => r.status === "rejected");
      if (failed) throw failed.reason as Error;
    },
    onSuccess: (_d, vars) => toast.success(vars.done),
    onError: (e: Error) => toast.error(t("folder.moveFailed", { message: e.message })),
    // 일부만 바뀌었더라도 목록은 실제 상태로 다시 그린다
    onSettled: (_d, _e, vars) => {
      qc.invalidateQueries({ queryKey: ["sessions"] });
      for (const id of vars.ids) qc.invalidateQueries({ queryKey: ["session", id] });
    },
  });

  const all = data ?? [];
  const folders = folderNames(all);
  const inFolder = (name: string) => all.filter((s) => (s.folder || "") === name);
  const moveTo = (s: SessionSummary, folder: string) => {
    if ((s.folder || "") === folder || folderMut.isPending) return;
    folderMut.mutate({
      ids: [s.session_id],
      folder,
      done: folder ? t("folder.moved", { folder }) : t("folder.left"),
    });
  };
  const renameFolder = (from: string, to: string) => {
    if (to === from) return;
    renameFolderState(from, to);
    folderMut.mutate({ ids: inFolder(from).map((s) => s.session_id), folder: to, done: t("folder.renamed") });
  };
  const dissolveFolder = (name: string) => {
    const items = inFolder(name);
    if (!window.confirm(t("folder.dissolveConfirm", { folder: name, count: items.length }))) return;
    folderMut.mutate({ ids: items.map((s) => s.session_id), folder: "", done: t("folder.dissolved") });
  };
  const onImport = async () => {
    setImporting(true);
    try {
      await importFromFolder(qc);
    } finally {
      setImporting(false);
    }
  };

  // 끌어다 놓기 — 폴더 머리글이나 폴더 밖 자리에 놓으면 그곳으로 옮긴다.
  const dropProps = (folder: string) => ({
    onDragOver: (e: React.DragEvent) => {
      if (!e.dataTransfer.types.includes(DRAG_TASK)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      if (dropOn !== folder) setDropOn(folder);
    },
    onDragLeave: (e: React.DragEvent) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropOn((cur) => (cur === folder ? null : cur));
    },
    onDrop: (e: React.DragEvent) => {
      const id = e.dataTransfer.getData(DRAG_TASK);
      setDropOn(null);
      setDragging(false);
      const s = all.find((x) => x.session_id === id);
      if (!s) return;
      e.preventDefault();
      moveTo(s, folder);
    },
  });

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((s) => words.every((w) => (s.title || "").toLowerCase().includes(w)));
  const loose = shown.filter((s) => !s.folder);
  const groups = folderNames(shown).map((name) => ({ name, items: shown.filter((s) => s.folder === name) }));
  const busyIds = new Set<string>(
    [
      renameMut.isPending ? renameMut.variables?.id : undefined,
      deleteMut.isPending ? deleteMut.variables : undefined,
      duplicateMut.isPending ? duplicateMut.variables?.session_id : undefined,
      exportMut.isPending ? exportMut.variables?.id : undefined,
      ...(folderMut.isPending ? (folderMut.variables?.ids ?? []) : []),
    ].filter((x): x is string => !!x),
  );

  const row = (s: SessionSummary) => (
    <SessionRow
      key={s.session_id}
      s={s}
      busy={busyIds.has(s.session_id)}
      editing={editingId === s.session_id}
      onEditingChange={(v) => setEditingId(v ? s.session_id : null)}
      onRenameSubmit={(title) => renameMut.mutate({ id: s.session_id, title })}
      onDuplicate={() => duplicateMut.mutate(s)}
      onExport={() => exportMut.mutate({ id: s.session_id })}
      onDelete={() => deleteMut.mutate(s.session_id)}
      onMenu={(at) => setMenu({ kind: "task", s, at })}
      onDragState={(v) => {
        // 끌기를 시작하는 그 순간에 목록 모양이 바뀌면 끌기가 취소될 수 있어 한 박자 늦춘다
        if (v) window.setTimeout(() => setDragging(true), 0);
        else {
          setDragging(false);
          setDropOn(null);
        }
      }}
    />
  );
  const closeMenu = () => setMenu(null);
  const pick = (fn: () => void) => () => {
    closeMenu();
    fn();
  };

  return (
    <aside className="flex h-full w-full flex-col bg-discord-sidebar" aria-label={t("sidebar.sessions")}>
      <header className="flex h-12 shrink-0 items-center justify-between gap-1 border-b border-black/20 pl-4 pr-2 shadow-sm">
        <span className="truncate font-semibold">{t("sidebar.sessions")}</span>
        <div className="flex shrink-0 items-center gap-0.5">
          <Button
            size="icon"
            variant="ghost"
            className="h-7 w-7 text-discord-muted hover:text-discord-text"
            title={t("session.import")}
            disabled={importing}
            onClick={() => void onImport()}
          >
            <FolderInput className="h-4 w-4" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-7 w-7 text-discord-muted hover:text-discord-text"
            title={t("sidebar.newSession")}
            onClick={() => setNewSessionOpen(true)}
          >
            <Plus className="h-4 w-4" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className={`h-7 w-7 hover:text-discord-text ${pinned ? "text-discord-muted" : "text-discord-accent"}`}
            title={pinned ? t("sidebar.unpin") : t("sidebar.pin")}
            aria-pressed={pinned}
            data-testid="sidebar-pin"
            onClick={() => setPanels({ sidebarPinned: !pinned })}
          >
            {pinned ? <Pin className="h-4 w-4" /> : <PinOff className="h-4 w-4" />}
          </Button>
        </div>
      </header>
      {all.length > 5 && (
        <div className="relative px-2 pt-2">
          <Search className="pointer-events-none absolute left-4 top-[1.1rem] h-3.5 w-3.5 text-discord-muted" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQuery("")}
            placeholder={t("session.search")}
            aria-label={t("session.search")}
            data-testid="session-search"
            className="w-full rounded border border-black/10 bg-discord-bg py-1 pl-7 pr-2 text-sm text-discord-text placeholder:text-discord-muted outline-none focus:border-primary/60"
          />
        </div>
      )}
      <ScrollArea className="flex-1">
        <div className="space-y-1 p-2">
          {isLoading && (
            <p className="px-2 py-4 text-sm text-discord-muted">{t("sidebar.loading")}</p>
          )}
          {isError && (
            <p className="px-2 py-4 text-sm text-red-600 dark:text-red-400">
              {t("sidebar.error", { message: (error as Error).message })}
            </p>
          )}
          {data && data.length === 0 && (
            <p className="px-2 py-4 text-sm text-discord-muted">{t("sidebar.empty")}</p>
          )}
          {shown.length === 0 && query && (
            <p className="px-2 py-4 text-sm text-discord-muted">{t("session.noMatch")}</p>
          )}
          {/* 폴더에 넣지 않은 작업 — 먼저 보인다. 폴더 안의 작업을 여기로 끌어다 놓으면 폴더에서 꺼낸다. */}
          {(loose.length > 0 || (dragging && groups.length > 0)) && (
            <div
              data-testid="folder-none"
              {...dropProps("")}
              className={`space-y-1 rounded ${dropOn === "" ? "bg-discord-accent/10 outline-dashed outline-1 outline-discord-accent" : ""}`}
            >
              {loose.map(row)}
              {loose.length === 0 && (
                <p className="px-2 py-2 text-xs text-discord-muted">{t("folder.dropOut")}</p>
              )}
            </div>
          )}
          {groups.map((g) => {
            // 찾는 중에는 맞는 작업이 든 폴더를 펼쳐 보인다 (접어 둔 것은 그대로 기억한다)
            const open = !!query || !collapsed.includes(g.name);
            return (
              <section key={g.name} aria-label={g.name} {...dropProps(g.name)}>
                <div
                  onContextMenu={(e) => {
                    e.preventDefault();
                    setMenu({ kind: "folder", name: g.name, at: { x: e.clientX, y: e.clientY } });
                  }}
                  className={`group flex items-center rounded text-discord-muted hover:bg-discord-card/60 ${
                    dropOn === g.name ? "bg-discord-accent/10 outline-dashed outline-1 outline-discord-accent" : ""
                  }`}
                >
                  <button
                    type="button"
                    data-testid={`folder-header-${g.name}`}
                    aria-expanded={open}
                    onClick={() => toggleFolder(g.name)}
                    onKeyDown={(e) => {
                      if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) {
                        e.preventDefault();
                        const r = e.currentTarget.getBoundingClientRect();
                        setMenu({ kind: "folder", name: g.name, at: { x: r.left + 24, y: r.bottom } });
                      }
                    }}
                    className="flex min-w-0 flex-1 items-center gap-1.5 rounded px-1.5 py-1.5 text-left text-xs font-semibold hover:text-discord-text"
                  >
                    <ChevronRight className={`h-3.5 w-3.5 shrink-0 transition-transform ${open ? "rotate-90" : ""}`} />
                    <Folder className="h-3.5 w-3.5 shrink-0" />
                    <span className="min-w-0 truncate" title={g.name}>
                      {g.name}
                    </span>
                    <span
                      className="shrink-0 rounded-full bg-discord-card px-1.5 text-[11px] font-normal text-discord-muted"
                      aria-label={t("folder.count", { count: g.items.length })}
                      data-testid={`folder-count-${g.name}`}
                    >
                      {g.items.length}
                    </span>
                  </button>
                  <Button
                    size="icon"
                    variant="ghost"
                    className="mr-1 h-5 w-5 shrink-0 text-discord-muted opacity-0 hover:text-discord-text focus-visible:opacity-100 group-hover:opacity-100"
                    title={t("folder.menu")}
                    aria-haspopup="menu"
                    data-testid={`folder-menu-${g.name}`}
                    onClick={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      setMenu({ kind: "folder", name: g.name, at: { x: r.left, y: r.bottom + 2 } });
                    }}
                  >
                    <MoreHorizontal className="h-3 w-3" />
                  </Button>
                </div>
                {open && <div className="ml-2 space-y-1 border-l border-discord-muted/20 pl-1.5 pt-1">{g.items.map(row)}</div>}
              </section>
            );
          })}
        </div>
      </ScrollArea>
      <footer className="flex shrink-0 items-center border-t border-black/20 px-4 py-2">
        {/* 전역 유틸(도움말/환경/설정)은 상단 TitleBar 메뉴로 이동(§59→§78). 여기는 실행 프로그램 연결 상태만. */}
        <HealthDot />
      </footer>

      {menu?.kind === "task" && (
        <MenuPopup at={menu.at} label={menu.s.title || t("chat.untitled")} onClose={closeMenu} testId="session-menu">
          <MenuItem
            label={t("session.rename")}
            icon={<Pencil className="h-4 w-4" />}
            onSelect={() => {
              // 메뉴가 닫히며 포커스를 돌려놓은 뒤에 입력칸을 연다 (먼저 열면 포커스를 빼앗겨 바로 닫힌다)
              const id = menu.s.session_id;
              closeMenu();
              window.setTimeout(() => setEditingId(id), 0);
            }}
          />
          <MenuItem
            label={t("session.duplicate")}
            icon={<Copy className="h-4 w-4" />}
            onSelect={pick(() => duplicateMut.mutate(menu.s))}
          />
          <MenuItem
            label={t("session.exportShort")}
            icon={<FolderOutput className="h-4 w-4" />}
            onSelect={pick(() => exportMut.mutate({ id: menu.s.session_id }))}
          />
          <MenuSeparator />
          <div data-testid="session-move-folder" role="group" aria-label={t("folder.moveTo")}>
            <MenuLabel>{t("folder.moveTo")}</MenuLabel>
            {folders
              .filter((f) => f !== menu.s.folder)
              .map((f) => (
                <MenuItem
                  key={f}
                  label={f}
                  icon={<Folder className="h-4 w-4" />}
                  testId={`session-move-folder-${f}`}
                  onSelect={pick(() => moveTo(menu.s, f))}
                />
              ))}
            <MenuItem
              label={t("folder.new")}
              icon={<FolderPlus className="h-4 w-4" />}
              testId="session-new-folder"
              onSelect={pick(() => setNameDialog({ mode: "new", s: menu.s }))}
            />
            {menu.s.folder && (
              <MenuItem
                label={t("folder.leave")}
                icon={<FolderMinus className="h-4 w-4" />}
                testId="session-leave-folder"
                onSelect={pick(() => moveTo(menu.s, ""))}
              />
            )}
          </div>
          <MenuSeparator />
          <MenuItem
            label={t("session.delete")}
            icon={<Trash2 className="h-4 w-4" />}
            danger
            onSelect={pick(() => deleteMut.mutate(menu.s.session_id))}
          />
        </MenuPopup>
      )}
      {menu?.kind === "folder" && (
        <MenuPopup at={menu.at} label={menu.name} onClose={closeMenu} width={200} testId="folder-menu">
          <MenuItem
            label={t("folder.rename")}
            icon={<Pencil className="h-4 w-4" />}
            testId="folder-rename"
            onSelect={pick(() => setNameDialog({ mode: "rename", folder: menu.name }))}
          />
          <MenuItem
            label={t("folder.dissolve")}
            icon={<FolderMinus className="h-4 w-4" />}
            testId="folder-dissolve"
            onSelect={pick(() => dissolveFolder(menu.name))}
          />
        </MenuPopup>
      )}
      {nameDialog && (
        <FolderNameDialog
          title={nameDialog.mode === "new" ? t("folder.newTitle") : t("folder.rename")}
          initial={nameDialog.mode === "rename" ? nameDialog.folder : ""}
          existing={folders}
          onClose={() => setNameDialog(null)}
          onSubmit={(name) => {
            const target = sameFolder(name, folders.filter((f) => nameDialog.mode !== "rename" || f !== nameDialog.folder));
            if (nameDialog.mode === "new") moveTo(nameDialog.s, target);
            else renameFolder(nameDialog.folder, target);
            setNameDialog(null);
          }}
        />
      )}
    </aside>
  );
}
