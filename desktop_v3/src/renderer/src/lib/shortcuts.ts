// SPDX-License-Identifier: AGPL-3.0-or-later
// 단축키 표 — 메뉴·명령 찾기의 오른쪽 표시와 단축키 안내 창이 모두 이 표를 쓴다
// (실제 동작은 hooks/useShortcuts.ts). 키를 바꾸면 여기와 useShortcuts 를 함께 고친다.
export const KEYS = {
  palette: "Ctrl+K",
  newTask: "Ctrl+N",
  runToggle: "Ctrl+R",
  sidebar: "Ctrl+B",
  settings: "Ctrl+,",
  zoomIn: "Ctrl+=",
  zoomOut: "Ctrl+-",
  zoomReset: "Ctrl+0",
  send: "Enter",
  newline: "Shift+Enter",
  cancel: "Esc",
} as const;

export type ShortcutId = keyof typeof KEYS;

/** 안내 창에 보이는 순서 — 묶음(group)별로 나눠 보여 준다. 글은 shortcuts.<id> 에 있다. */
export const SHORTCUT_GROUPS: { group: "general" | "view" | "chat"; ids: ShortcutId[] }[] = [
  { group: "general", ids: ["palette", "newTask", "runToggle", "settings", "cancel"] },
  { group: "view", ids: ["sidebar", "zoomIn", "zoomOut", "zoomReset"] },
  { group: "chat", ids: ["send", "newline"] },
];
