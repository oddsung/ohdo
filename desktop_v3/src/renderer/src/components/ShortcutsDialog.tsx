// SPDX-License-Identifier: AGPL-3.0-or-later
// 단축키 안내 — 쓸 수 있는 단축키를 묶음별로 보여 준다 (표는 lib/shortcuts.ts).
import { useTranslation } from "react-i18next";
import { X } from "lucide-react";
import { useDialog } from "@/hooks/useDialog";
import { KEYS, SHORTCUT_GROUPS } from "@/lib/shortcuts";

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const { backdrop } = useDialog(true, onClose);
  return (
    <div
      className="fixed inset-0 z-[58] flex items-center justify-center bg-black/60 duration-150 animate-in fade-in"
      {...backdrop}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("shortcuts.title")}
        data-testid="shortcuts-dialog"
        className="flex max-h-[85vh] w-[min(440px,92vw)] flex-col overflow-hidden rounded-xl border border-black/20 bg-discord-bg shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-black/10 px-4 py-3">
          <h2 className="font-semibold text-discord-text">{t("shortcuts.title")}</h2>
          <button
            type="button"
            onClick={onClose}
            title={t("common.close")}
            className="rounded p-1 text-discord-muted hover:bg-discord-card"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="space-y-4 overflow-y-auto px-4 py-3">
          {SHORTCUT_GROUPS.map(({ group, ids }) => (
            <section key={group}>
              <h3 className="mb-1 text-xs font-semibold text-discord-muted">{t(`shortcuts.group.${group}`)}</h3>
              <dl className="rounded-lg border border-black/10 bg-discord-card/50 px-3 py-1">
                {ids.map((id) => (
                  <div key={id} className="flex items-center justify-between gap-4 py-1.5">
                    <dt className="text-sm text-discord-text">{t(`shortcuts.${id}`)}</dt>
                    <dd className="flex shrink-0 gap-1">
                      {KEYS[id].split("+").map((k, i) => (
                        <kbd
                          key={i}
                          className="rounded border border-black/20 bg-discord-bg px-1.5 py-0.5 font-sans text-xs text-discord-text"
                        >
                          {k || "+"}
                        </kbd>
                      ))}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
