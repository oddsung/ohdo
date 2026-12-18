/// <reference types="vite/client" />

// preload(src/preload/index.ts) 가 contextBridge 로 노출한 window.ohdo 의 타입.
// renderer 번들은 preload 모듈을 직접 import 하지 않으므로(런타임 분리), 여기서
// 구조적으로 동일한 인터페이스를 선언한다.
export interface ApiInfo {
  baseUrl: string;
  token: string;
}

export interface OhdoBridge {
  getApiInfo: () => Promise<ApiInfo | null>;
  // element picker 투명 오버레이 제어 (handoff §49).
  startPickOverlay: () => Promise<void>;
  stopPickOverlay: () => Promise<void>;
  // 스크린 영역 캡처 (handoff §60) — 드래그 오버레이 → 물리 픽셀 사각형(취소 시 null).
  captureRegion: () => Promise<{ left: number; top: number; width: number; height: number } | null>;
  // 작업 녹화 시 메인 윈도우 최소화/복원 (§49).
  minimizeForRecord: () => Promise<void>;
  restoreFromRecord: () => Promise<void>;
  // 코드 실행 완료 후 메인 윈도우를 앞으로 (§49).
  focusMainWindow: () => Promise<void>;
  // 프로젝트 내보내기/가져오기 (§47 #15).
  pickDirectory: () => Promise<string | null>;
  revealPath: (p: string) => Promise<void>;
  // 커스텀 타이틀바(WCO) 캡션 버튼 색 동기화.
  setTitleBarTheme: (colors: { color: string; symbolColor: string }) => Promise<void>;
  // 실행 중 시각 효과 (run FX, handoff §79).
  runFxStart: () => Promise<void>;
  runFxProgress: (p: { current: number; total: number; label: string }) => Promise<void>;
  runFxStop: (r?: { success?: boolean | null }) => Promise<void>;
  // 자동 업데이트 (handoff §82) — 이벤트 구독(해제 함수 반환) + 재시작 설치.
  onUpdaterEvent: (
    cb: (e: { status: string; info?: { version?: string; message?: string; percent?: number } }) => void,
  ) => () => void;
  installUpdate: () => Promise<void>;
  // About 다이얼로그 (handoff §90).
  getAppInfo: () => Promise<{
    version: string;
    electron: string;
    chrome: string;
    node: string;
    platform: string;
    packaged: boolean;
  }>;
  checkForUpdates: () => Promise<{ status: string; version?: string; message?: string }>;
  openRepo: () => Promise<void>;
  openLogs: () => Promise<void>;
  // 화면 크기(확대·축소, 0.8~1.5) — 이 창에만 적용.
  setZoom: (factor: number) => void;
}

declare global {
  interface Window {
    ohdo: OhdoBridge;
  }
}

// Vite ?worker 임포트 — vite/client 가 선언하지만 tsconfig types:["node"] 로
// 자동 로드가 제한될 수 있어 명시 선언 (Monaco worker 번들용).
declare module "*?worker" {
  const workerConstructor: { new (): Worker };
  export default workerConstructor;
}

export {};
