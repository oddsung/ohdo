// SPDX-License-Identifier: AGPL-3.0-or-later
// 캡처한 그림에 할 동작 — 실행할 때 화면에서 그림을 찾아 누른다 (AI 호출 없음).
// 요소 선택이 안 되는 프로그램(게임·원격 화면·직접 그린 버튼)을 위한 방법.
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, Loader2, X } from "lucide-react";
import type { ImageAction } from "@/api/client";
import type { PendingImage } from "@/store/captureStore";
import { CaptureThumb } from "@/components/CaptureThumb";

interface Props {
  image: PendingImage;
  busy: boolean;
  onAction: (action: ImageAction, text?: string) => void;
  onRemove: () => void;
}

export function ImageActions({ image, busy, onAction, onRemove }: Props) {
  const { t } = useTranslation();
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState("");
  const cls =
    "rounded-md border border-primary/40 px-2 py-1 text-xs text-discord-text transition-colors hover:bg-primary/20 disabled:opacity-50";
  const add = () => {
    if (text && !busy) onAction("type", text);
  };
  return (
    <div className="flex gap-2 border-t border-black/20 px-3 pt-2" data-testid="image-actions">
      <div className="relative">
        <CaptureThumb sessionId={image.sessionId} path={image.path} alt={t("imageAction.alt")} />
        <button
          onClick={onRemove}
          disabled={busy}
          title={t("imageAction.remove")}
          className="absolute -right-1.5 -top-1.5 rounded-full border border-black/20 bg-discord-card p-0.5 text-discord-text hover:bg-red-500/40"
        >
          <X className="h-3 w-3" />
        </button>
      </div>
      <div className="min-w-0 flex-1 space-y-1.5">
        {image.warning ? (
          <p className="flex items-start gap-1 text-xs text-discord-text" data-testid="image-warning">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" />
            {image.warning}
          </p>
        ) : (
          <p className="text-xs text-discord-muted">{t("imageAction.title")}</p>
        )}
        <div className="flex flex-wrap items-center gap-1.5">
          {(["click", "double_click", "right_click", "wait"] as const).map((a) => (
            <button key={a} className={cls} disabled={busy} onClick={() => onAction(a)} data-testid={`image-action-${a}`}>
              {t(`imageAction.${a}`)}
            </button>
          ))}
          <button className={cls} disabled={busy} onClick={() => setTyping((v) => !v)} data-testid="image-action-type">
            {t("imageAction.type")}
          </button>
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin text-discord-muted" />}
        </div>
        {typing && (
          <div className="flex items-center gap-1.5">
            <input
              autoFocus
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing) add();
                if (e.key === "Escape") setTyping(false);
              }}
              placeholder={t("pickAction.typePlaceholder")}
              className="min-w-0 flex-1 rounded-md border border-black/30 bg-discord-active px-2 py-1 text-sm text-discord-text placeholder:text-discord-muted focus:outline-none"
              data-testid="image-action-text"
            />
            <button className={cls} disabled={busy || !text} onClick={add} data-testid="image-action-type-add">
              {t("pickAction.add")}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
