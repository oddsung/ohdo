// SPDX-License-Identifier: AGPL-3.0-or-later
// 고른 요소에 할 동작 버튼 — AI 호출 없이 바로 단계를 만든다.
// 드래그는 놓을 곳을 이어서 한 번 더 고른다. 복잡한 동작은 아래 입력창에 적어 요청한다.
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import type { PickAction } from "@/api/client";

interface Props {
  busy: boolean;
  onAction: (action: PickAction, text?: string) => void;
}

export function PickActions({ busy, onAction }: Props) {
  const { t } = useTranslation();
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState("");
  const cls =
    "rounded-md border border-primary/40 px-2 py-1 text-xs text-discord-text transition-colors hover:bg-primary/20 disabled:opacity-50";
  const add = () => {
    if (text && !busy) onAction("type", text);
  };
  return (
    <div className="flex flex-wrap items-center gap-1.5 px-3 pt-2" data-testid="pick-actions">
      {(["click", "double_click", "right_click"] as const).map((a) => (
        <button key={a} className={cls} disabled={busy} onClick={() => onAction(a)} data-testid={`pick-action-${a}`}>
          {t(`pickAction.${a}`)}
        </button>
      ))}
      <button className={cls} disabled={busy} onClick={() => setTyping((v) => !v)} data-testid="pick-action-type">
        {t("pickAction.type")}
      </button>
      <button
        className={cls}
        disabled={busy}
        title={t("pickAction.dragTitle")}
        onClick={() => onAction("drag")}
        data-testid="pick-action-drag"
      >
        {t("pickAction.drag")}
      </button>
      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin text-discord-muted" />}
      {typing && (
        <div className="flex w-full items-center gap-1.5">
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
            data-testid="pick-action-text"
          />
          <button className={cls} disabled={busy || !text} onClick={add} data-testid="pick-action-type-add">
            {t("pickAction.add")}
          </button>
        </div>
      )}
      {!typing && <span className="text-[11px] text-discord-muted">{t("pickAction.hint")}</span>}
    </div>
  );
}
