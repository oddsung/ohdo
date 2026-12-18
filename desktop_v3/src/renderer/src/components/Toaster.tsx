// SPDX-License-Identifier: AGPL-3.0-or-later
// 토스트 렌더러 (handoff §40 #4) — 우하단 스택. 콘솔이 열려 있으면 그 위에 띄워 마지막 줄을 가리지 않는다.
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
  const [bottom, setBottom] = useState(16);
  const shown = toasts.length > 0;
  useLayoutEffect(() => {
    if (!shown) return;
    const place = () => {
      const r = document.querySelector('[data-testid="console-panel"]')?.getBoundingClientRect();
      const above = r && r.height > 0 ? window.innerHeight - r.top + 8 : 16;
      // 콘솔이 오른쪽 칸을 다 차지하면(코드 숨김) 위에 둘 자리가 없다 — 그때는 원래 자리
      setBottom(r && above <= window.innerHeight * 0.6 ? above : 16);
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [shown, toasts.length]);
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="toaster"
      style={{ bottom }}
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
