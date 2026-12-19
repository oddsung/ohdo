// SPDX-License-Identifier: AGPL-3.0-or-later
// 토스트 렌더러 (handoff §40 #4) — 우하단 스택. 콘솔이 열려 있으면 그 위에, 콘솔이 없고 입력 칸이 그 자리에 있으면 입력 칸 위에 띄운다.
import { useLayoutEffect, useState } from "react";
import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useToastStore } from "@/store/toastStore";

const ICON = {
  success: <CheckCircle2 className="h-4 w-4 text-discord-green" />,
  error: <XCircle className="h-4 w-4 text-red-600 dark:text-red-400" />,
  info: <Info className="h-4 w-4 text-primary" />,
};

export function Toaster() {
  // 토스트 항목 변수가 t 라서 번역 함수는 tr 로 별칭.
  const { t: tr } = useTranslation();
  const { toasts, dismiss } = useToastStore();
  // 콘솔이 열려 있으면 그 마지막 줄을 가리지 않는 자리에: 보통은 콘솔 바로 위,
  // 콘솔이 오른쪽 칸을 다 차지하면(코드 숨김) 콘솔 제목 줄 아래(오래된 줄 쪽).
  const [place, setPlace] = useState<{ top?: number; bottom?: number }>({ bottom: 16 });
  const shown = toasts.length > 0;
  useLayoutEffect(() => {
    if (!shown) return;
    const update = () => {
      const r = document.querySelector('[data-testid="console-panel"]')?.getBoundingClientRect();
      let next: { top?: number; bottom?: number } = { bottom: 16 };
      if (r && r.height > 0) {
        const above = window.innerHeight - r.top + 8;
        next = above <= window.innerHeight * 0.6 ? { bottom: above } : { top: r.top + 40 };
      } else {
        // 콘솔이 없고(좁은 창·큰 배율) 입력 칸이 알림 자리까지 뻗어 있으면 입력 칸 위에 — 보내기 버튼을 가리지 않게
        const c = document.querySelector('[data-testid="chat-composer"]')?.getBoundingClientRect();
        if (c && c.height > 0 && c.right > window.innerWidth - 16 - 320) {
          next = { bottom: window.innerHeight - c.top + 8 };
        }
      }
      setPlace((cur) => (cur.top === next.top && cur.bottom === next.bottom ? cur : next));
    };
    update();
    // 알림이 떠 있는 동안 콘솔을 접거나 끌어 크기를 바꿔도 따라가게
    const timer = window.setInterval(update, 250);
    return () => window.clearInterval(timer);
  }, [shown]);
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="toaster"
      style={place}
      className="pointer-events-none fixed right-4 z-[80] flex w-80 flex-col gap-2"
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          className="pointer-events-auto flex items-start gap-2 rounded-md border border-border bg-discord-card px-3 py-2 text-sm text-discord-text shadow-lg animate-in slide-in-from-bottom-2 duration-200"
        >
          <span className="mt-0.5 shrink-0">{ICON[t.kind]}</span>
          <span className="flex-1 break-words">{t.message}</span>
          {t.action && (
            <button
              onClick={() => {
                t.action?.run();
                dismiss(t.id);
              }}
              className="shrink-0 font-medium text-primary hover:underline"
            >
              {t.action.label}
            </button>
          )}
          <button
            onClick={() => dismiss(t.id)}
            className="shrink-0 text-discord-muted hover:text-discord-text"
            title={tr("common.close")}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
