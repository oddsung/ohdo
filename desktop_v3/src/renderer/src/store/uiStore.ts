// SPDX-License-Identifier: AGPL-3.0-or-later
// Zustand UI 상태 — 선택된 세션 + 선택된 step (Monaco 표시 대상).
import { create } from "zustand";
import i18n from "@/i18n";

// 코드 뷰어 대상: step(번호) 또는 파생 블록(Library/Initial). 셋은 상호 배타.
export type SelectedBlock = "library" | "initial" | null;

interface UiState {
  selectedSessionId: string | null;
  selectedStepId: number | null;
  selectedBlock: SelectedBlock;
  openTabs: string[]; // 열린 세션 탭 (§57, 멀티탭) — 순서 유지
  paletteOpen: boolean; // 커맨드 팔레트 (Ctrl+K, §51)
  settingsOpen: boolean; // 설정 다이얼로그 (사이드바 기어 + 팔레트 공용)
  envOpen: boolean; // 환경 점검 다이얼로그 (§53, 사이드바 + 팔레트 공용)
  onboardingOpen: boolean; // 온보딩 위저드 (§58, 사이드바 + 팔레트 + 첫 실행 자동)
  secretsOpen: boolean; // 시크릿 볼트 다이얼로그 (§61, 레일 + 팔레트)
  newSessionOpen: boolean; // 새 세션 이름 입력 다이얼로그 (§89 — 사이드바/메뉴/팔레트/빈화면 공용)
  aboutOpen: boolean; // About 다이얼로그 (§90 — 버전 표시 + 수동 업데이트 확인)
  shortcutsOpen: boolean; // 단축키 목록 (메뉴 + 명령 찾기)
  importStepsOpen: boolean; // 다른 작업의 단계 가져오기 (작업 화면 버튼 + 명령 찾기)
  chatBusy: boolean; // 지금 보는 작업에서 단계를 만들거나 바꾸는 중(실행·녹화 포함) — 명령 찾기가 겹치는 동작을 막는 데 쓴다
  codeDirty: boolean; // 코드 뷰어에 저장하지 않은 편집이 있다 — 다른 곳으로 옮기기 전에 묻는다
  setCodeDirty: (v: boolean) => void;
  selectSession: (id: string | null) => void;
  selectStep: (id: number | null) => void;
  selectBlock: (b: SelectedBlock) => void;
  closeTab: (id: string) => void;
  setPaletteOpen: (v: boolean) => void;
  togglePalette: () => void;
  setSettingsOpen: (v: boolean) => void;
  setEnvOpen: (v: boolean) => void;
  setOnboardingOpen: (v: boolean) => void;
  setSecretsOpen: (v: boolean) => void;
  setNewSessionOpen: (v: boolean) => void;
  setAboutOpen: (v: boolean) => void;
  setShortcutsOpen: (v: boolean) => void;
  setImportStepsOpen: (v: boolean) => void;
  setChatBusy: (v: boolean) => void;
}

// 저장하지 않은 코드 편집이 있으면 버려도 되는지 묻는다 (설정 창의 닫기 확인과 같은 방식).
export const mayLeave = (): boolean =>
  !useUiStore.getState().codeDirty || window.confirm(i18n.t("code.discard"));

export const useUiStore = create<UiState>((set, get) => ({
  selectedSessionId: null,
  selectedStepId: null,
  selectedBlock: null,
  openTabs: [],
  paletteOpen: false,
  settingsOpen: false,
  envOpen: false,
  onboardingOpen: false,
  secretsOpen: false,
  newSessionOpen: false,
  aboutOpen: false,
  shortcutsOpen: false,
  importStepsOpen: false,
  chatBusy: false,
  codeDirty: false,
  setCodeDirty: (v) => set({ codeDirty: v }),
  // 세션 선택 시 탭에 없으면 추가(끝에) + 활성화. null 이면 활성만 해제(탭 유지).
  selectSession: (id) => {
    if (id !== get().selectedSessionId && !mayLeave()) return;
    set((st) => {
      if (id == null) {
        return { selectedSessionId: null, selectedStepId: null, selectedBlock: null, codeDirty: false };
      }
      const openTabs = st.openTabs.includes(id) ? st.openTabs : [...st.openTabs, id];
      return { selectedSessionId: id, selectedStepId: null, selectedBlock: null, openTabs, codeDirty: false };
    });
  },
  selectStep: (id) => {
    if (id !== get().selectedStepId && !mayLeave()) return;
    set({ selectedStepId: id, selectedBlock: null });
  },
  selectBlock: (b) => {
    if (b !== get().selectedBlock && !mayLeave()) return;
    set({ selectedBlock: b, selectedStepId: null });
  },
  // 탭 닫기 — 활성 탭이면 인접 탭으로 전환(없으면 null). 비활성 탭이면 활성 유지.
  closeTab: (id) => {
    if (id === get().selectedSessionId && !mayLeave()) return;
    set((st) => {
      const idx = st.openTabs.indexOf(id);
      if (idx === -1) return st;
      const openTabs = st.openTabs.filter((t) => t !== id);
      if (st.selectedSessionId !== id) return { openTabs };
      const next = openTabs[Math.min(idx, openTabs.length - 1)] ?? null;
      return { openTabs, selectedSessionId: next, selectedStepId: null, selectedBlock: null, codeDirty: false };
    });
  },
  setPaletteOpen: (v) => set({ paletteOpen: v }),
  togglePalette: () => set((st) => ({ paletteOpen: !st.paletteOpen })),
  setSettingsOpen: (v) => set({ settingsOpen: v }),
  setEnvOpen: (v) => set({ envOpen: v }),
  setOnboardingOpen: (v) => set({ onboardingOpen: v }),
  setSecretsOpen: (v) => set({ secretsOpen: v }),
  setNewSessionOpen: (v) => set({ newSessionOpen: v }),
  setAboutOpen: (v) => set({ aboutOpen: v }),
  setShortcutsOpen: (v) => set({ shortcutsOpen: v }),
  setImportStepsOpen: (v) => set({ importStepsOpen: v }),
  setChatBusy: (v) => set({ chatBusy: v }),
}));
