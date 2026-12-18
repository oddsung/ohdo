// SPDX-License-Identifier: AGPL-3.0-or-later
// 테마 (handoff §40 #4) — 어두운 화면 / 밝은 화면 / Windows 설정 따르기. localStorage 에 둔다.
// mode = 사용자가 고른 것, theme = 지금 실제로 보이는 화면 (system 이면 Windows 설정에 따라 정해진다).
import { create } from "zustand";

export type Theme = "dark" | "light";
export type ThemeMode = Theme | "system";

const STORAGE_KEY = "ohdo.theme";
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

function readMode(): ThemeMode {
  const saved = localStorage.getItem(STORAGE_KEY);
  // 저장된 값이 없으면 어두운 화면 — 전부터 쓰던 사람의 화면이 바뀌지 않게.
  return saved === "light" || saved === "system" ? saved : "dark";
}

function resolve(mode: ThemeMode): Theme {
  return mode === "system" ? (systemDark.matches ? "dark" : "light") : mode;
}

function apply(theme: Theme): void {
  const root = document.documentElement;
  root.classList.toggle("dark", theme === "dark");
  root.classList.toggle("light", theme === "light");
  syncTitleBarOverlay();
}

/** CSS 변수(--d-rail/--d-text)를 읽어 WCO 캡션 버튼 영역 색을 main 에 동기화 (§78).
 *  변수는 "r g b" 채널 문자열 — hex 로 변환해 전달. 실패해도 UI 는 정상(오버레이 색만 유지). */
function syncTitleBarOverlay(): void {
  try {
    const css = getComputedStyle(document.documentElement);
    const toHex = (channels: string): string | null => {
      const m = channels.trim().match(/^(\d+)\s+(\d+)\s+(\d+)$/);
      if (!m) return null;
      return (
        "#" + [m[1], m[2], m[3]].map((v) => Number(v).toString(16).padStart(2, "0")).join("")
      );
    };
    const color = toHex(css.getPropertyValue("--d-rail"));
    const symbolColor = toHex(css.getPropertyValue("--d-text"));
    if (color && symbolColor) {
      window.ohdo?.setTitleBarTheme?.({ color, symbolColor });
    }
  } catch {
    /* preload 미노출(오버레이 창 등) — 무시 */
  }
}

interface ThemeState {
  mode: ThemeMode;
  theme: Theme;
  setMode: (mode: ThemeMode) => void;
  /** 제목 줄의 빠른 버튼 — 지금 보이는 화면의 반대로 바꾼다 (Windows 설정 따르기는 풀린다). */
  toggle: () => void;
}

export const useThemeStore = create<ThemeState>((set, get) => ({
  mode: readMode(),
  theme: resolve(readMode()),
  setMode: (mode) => {
    localStorage.setItem(STORAGE_KEY, mode);
    const theme = resolve(mode);
    apply(theme);
    set({ mode, theme });
  },
  toggle: () => get().setMode(get().theme === "dark" ? "light" : "dark"),
}));

// Windows 설정 따르기 — Windows 의 색 설정을 바꾸면 바로 따라간다.
systemDark.addEventListener("change", () => {
  const { mode, theme } = useThemeStore.getState();
  if (mode !== "system") return;
  const next = resolve("system");
  if (next === theme) return;
  apply(next);
  useThemeStore.setState({ theme: next });
});

// 모듈 로드 시 즉시 적용 (FOUC 최소화).
apply(resolve(readMode()));
// 스타일시트 적용 전이면 CSS 변수가 비어 동기화가 스킵될 수 있어 한 번 더 (§78).
setTimeout(syncTitleBarOverlay, 300);
