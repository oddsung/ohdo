// SPDX-License-Identifier: AGPL-3.0-or-later
// 폴더 이름 적기 — 새 폴더를 만들 때와 폴더 이름을 바꿀 때 같이 쓴다. Enter=확인, Esc=취소.
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { buttonVariants } from "@/components/ui/button";
import { useDialog } from "@/hooks/useDialog";
import { cleanFolder, FOLDER_NAME_MAX } from "@/lib/session";

interface Props {
  title: string;
  initial: string;
  /** 이미 있는 폴더 이름 — 대소문자만 다른 이름을 적으면 그 폴더로 합쳐진다고 알려 준다. */
  existing: string[];
  onSubmit: (name: string) => void;
  onClose: () => void;
}

export function FolderNameDialog({ title, initial, existing, onSubmit, onClose }: Props) {
  const { t } = useTranslation();
  const { backdrop } = useDialog(true, onClose);
  const [value, setValue] = useState(initial);
  const name = cleanFolder(value);
  const merges =
    !!name &&
    name.toLowerCase() !== initial.toLowerCase() &&
    existing.some((f) => f.toLowerCase() === name.toLowerCase());
  const ok = !!name && name !== initial;
  const submit = () => {
    if (ok) onSubmit(name);
  };
  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center bg-black/50 pt-[20vh]" {...backdrop}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-[min(24rem,92vw)] rounded-lg border border-black/30 bg-discord-sidebar p-4 shadow-xl"
      >
        <p className="text-sm font-semibold text-discord-text">{title}</p>
        <input
          autoFocus
          data-testid="folder-name-input"
          value={value}
          maxLength={FOLDER_NAME_MAX}
          onChange={(e) => setValue(e.target.value)}
          onFocus={(e) => e.currentTarget.select()}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) submit();
          }}
          placeholder={t("folder.namePlaceholder")}
          aria-label={t("folder.namePlaceholder")}
          className="mt-3 w-full rounded-md border border-black/30 bg-discord-card px-3 py-2 text-sm text-discord-text outline-none placeholder:text-discord-muted focus:border-discord-accent"
        />
        <p className="mt-1.5 min-h-4 text-xs text-discord-muted" data-testid="folder-name-note">
          {merges ? t("folder.merges") : t("folder.nameHint", { max: FOLDER_NAME_MAX })}
        </p>
        <div className="mt-3 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded px-3 py-1.5 text-xs text-discord-muted hover:text-discord-text"
          >
            {t("common.cancel")}
          </button>
          <button
            type="button"
            data-testid="folder-name-ok"
            disabled={!ok}
            onClick={submit}
            className={buttonVariants({ className: "h-8 px-3 text-xs" })}
          >
            {t("common.ok")}
          </button>
        </div>
      </div>
    </div>
  );
}
