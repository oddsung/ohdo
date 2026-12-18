// SPDX-License-Identifier: AGPL-3.0-or-later
// 화면 배치 — 작업 목록·코드 창·콘솔을 보일지, 각 너비, 화면 크기(확대·축소), 접어 둔 폴더.
// 이 PC 의 취향이라 서버로 보내지 않고 localStorage 에만 둔다.
import { create } from "zustand";
import { mayLeave } from "@/store/uiStore";

const LAYOUT_KEY = "ohdo.layout";
const ZOOM_KEY = "ohdo.zoom";

/** 고를 수 있는 화면 크기 — 단축키도 이 값들을 차례로 오간다 (설정의 목록과 늘 맞도록). */
export const ZOOM_STEPS = [0.8, 0.9, 1, 1.1, 1.25, 1.5];

export const SIDEBAR_WIDTH = { min: 200, max: 420, initial: 240 };
/** 코드 창 — 너비를 정한 적이 없으면(null) 화면의 44%. 대화 영역은 늘 CHAT_MIN 이상 남긴다. */
export const CODE_WIDTH = { min: 360, max: 1200 };
export const CHAT_MIN = 320;

export interface PanelPrefs {
  sidebarVisible: boolean;
  sidebarPinned: boolean;
  codeVisible: boolean;
  consoleVisible: boolean;
}

export const DEFAULT_PANELS: PanelPrefs = {
  sidebarVisible: true,
  sidebarPinned: true,
  codeVisible: true,
  consoleVisible: true,
};

interface Saved extends PanelPrefs {
  sidebarWidth: number;
  codeWidth: number | null;
  collapsedFolders: string[];
}

interface LayoutState extends Saved {
  zoom: number;
  /** 고정하지 않은 작업 목록을 잠깐 펼쳐 둔 상태 (저장하지 않는다). */
  sidebarPeek: boolean;
  setPanels: (p: Partial<PanelPrefs>) => void;
  /** Ctrl+B · 메뉴. 고정이면 보이기/숨기기, 고정이 아니면 잠깐 펼치기/접기. */
  toggleSidebar: () => void;
  setSidebarPeek: (v: boolean) => void;
  setSidebarWidth: (px: number) => void;
  setCodeWidth: (px: number | null) => void;
  setZoom: (factor: number) => void;
  /** 한 칸 크게(+1)/작게(-1). */
  stepZoom: (dir: 1 | -1) => void;
  toggleFolder: (name: string) => void;
  renameFolderState: (from: string, to: string) => void;
}

const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n));

function readSaved(): Saved {
  const base: Saved = {
    ...DEFAULT_PANELS,
    sidebarWidth: SIDEBAR_WIDTH.initial,
    codeWidth: null,
    collapsedFolders: [],
  };
  try {
    const raw = JSON.parse(localStorage.getItem(LAYOUT_KEY) || "{}") as Partial<Saved>;
    const bool = (v: unknown, d: boolean) => (typeof v === "boolean" ? v : d);
    return {
      sidebarVisible: bool(raw.sidebarVisible, base.sidebarVisible),
      sidebarPinned: bool(raw.sidebarPinned, base.sidebarPinned),
      codeVisible: bool(raw.codeVisible, base.codeVisible),
      consoleVisible: bool(raw.consoleVisible, base.consoleVisible),
      sidebarWidth:
        typeof raw.sidebarWidth === "number"
          ? clamp(raw.sidebarWidth, SIDEBAR_WIDTH.min, SIDEBAR_WIDTH.max)
          : base.sidebarWidth,
      codeWidth:
        typeof raw.codeWidth === "number" ? clamp(raw.codeWidth, CODE_WIDTH.min, CODE_WIDTH.max) : null,
      collapsedFolders: Array.isArray(raw.collapsedFolders)
        ? raw.collapsedFolders.filter((x): x is string => typeof x === "string")
        : [],
    };
  } catch {
    return base; // 저장된 값이 깨졌으면 기본 배치로
  }
}

function readZoom(): number {
  const n = Number(localStorage.getItem(ZOOM_KEY));
  return Number.isFinite(n) && n > 0 ? clamp(n, 0.8, 1.5) : 1;
}

function applyZoom(factor: number): void {
  try {
    window.ohdo?.setZoom?.(factor);
  } catch {
    /* 미리 보기 창 등 — 확대 기능이 없으면 그대로 둔다 */
  }
}

export const useLayoutStore = create<LayoutState>((set, get) => {
  const save = () => {
    const { sidebarVisible, sidebarPinned, codeVisible, consoleVisible, sidebarWidth, codeWidth, collapsedFolders } =
      get();
    const data: Saved = {
      sidebarVisible,
      sidebarPinned,
      codeVisible,
      consoleVisible,
      sidebarWidth,
      codeWidth,
      collapsedFolders,
    };
    localStorage.setItem(LAYOUT_KEY, JSON.stringify(data));
  };
  return {
    ...readSaved(),
    zoom: readZoom(),
    sidebarPeek: false,
    setPanels: (p) => {
      // 코드 창을 숨기면 편집 중인 코드가 사라진다 — 저장하지 않은 편집이 있으면 먼저 묻는다
      if (p.codeVisible === false && get().codeVisible && !mayLeave()) p = { ...p, codeVisible: true };
      set(p);
      if (p.sidebarPinned || p.sidebarVisible === false) set({ sidebarPeek: false });
      save();
    },
    toggleSidebar: () => {
      const st = get();
      if (st.sidebarPinned) set({ sidebarVisible: !st.sidebarVisible });
      else if (!st.sidebarVisible) set({ sidebarVisible: true, sidebarPeek: true });
      else set({ sidebarPeek: !st.sidebarPeek });
      save();
    },
    setSidebarPeek: (v) => set({ sidebarPeek: v }),
    setSidebarWidth: (px) => {
      set({ sidebarWidth: Math.round(clamp(px, SIDEBAR_WIDTH.min, SIDEBAR_WIDTH.max)) });
      save();
    },
    setCodeWidth: (px) => {
      set({ codeWidth: px == null ? null : Math.round(clamp(px, CODE_WIDTH.min, CODE_WIDTH.max)) });
      save();
    },
    setZoom: (factor) => {
      const zoom = Number.isFinite(factor) ? clamp(factor, 0.8, 1.5) : 1;
      localStorage.setItem(ZOOM_KEY, String(zoom));
      applyZoom(zoom);
      set({ zoom });
    },
    stepZoom: (dir) => {
      const now = get().zoom;
      const next =
        dir > 0
          ? (ZOOM_STEPS.find((z) => z > now + 0.001) ?? ZOOM_STEPS[ZOOM_STEPS.length - 1])
          : ([...ZOOM_STEPS].reverse().find((z) => z < now - 0.001) ?? ZOOM_STEPS[0]);
      get().setZoom(next);
    },
    toggleFolder: (name) => {
      const cur = get().collapsedFolders;
      set({ collapsedFolders: cur.includes(name) ? cur.filter((x) => x !== name) : [...cur, name] });
      save();
    },
    renameFolderState: (from, to) => {
      const cur = get().collapsedFolders;
      if (!cur.includes(from)) return;
      set({ collapsedFolders: [...new Set(cur.map((x) => (x === from ? to : x)))] });
      save();
    },
  };
});

// 시작할 때 저장된 화면 크기를 바로 적용한다 (확대 값은 창을 새로 열면 100% 로 돌아가므로).
applyZoom(readZoom());
