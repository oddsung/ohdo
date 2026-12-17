// SPDX-License-Identifier: AGPL-3.0-or-later
// 웹에서 읽어 저장한 값을 사용자가 확인하는 상자 — 코드가 오류 없이 끝나도 값이 틀릴 수 있다.
import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, Check, FileSpreadsheet, X } from "lucide-react";
import type { SavedFile, SavedTable } from "@/api/client";
import { Button } from "@/components/ui/button";

interface Props {
  stepId: number;
  files: SavedFile[];
  needed: boolean;
  disabled: boolean;
  onConfirm: () => void;
  onWrong: (note: string) => void;
}

function PreviewTable({ table }: { table: SavedTable }) {
  const { t } = useTranslation();
  const width = Math.max(table.columns.length, ...table.rows.map((r) => r.length), 1);
  return (
    <div className="mt-1 overflow-x-auto">
      <table className="text-left text-[11px] text-discord-text">
        {table.columns.length > 0 && (
          <thead>
            <tr>
              {table.columns.map((c, i) => (
                <th key={i} className="whitespace-nowrap border-b border-white/10 px-1.5 py-0.5 font-medium text-discord-muted">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {table.rows.map((r, i) => (
            <Fragment key={i}>
              {table.gap === i && (
                <tr>
                  <td colSpan={width} className="px-1.5 text-discord-muted">
                    {t("saved.gap", { count: table.total - table.rows.length })}
                  </td>
                </tr>
              )}
              <tr>
                {r.map((c, j) => (
                  <td key={j} className="max-w-[18rem] truncate px-1.5 py-0.5" title={c}>
                    {c || <span className="rounded bg-amber-500/30 px-1">{t("saved.empty")}</span>}
                  </td>
                ))}
              </tr>
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SavedCheck({ stepId, files, needed, disabled, onConfirm, onWrong }: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const show = needed || open;
  return (
    <div
      onClick={(e) => e.stopPropagation()}
      data-testid={`saved-check-${stepId}`}
      className={`mt-1.5 cursor-default rounded border px-2 py-1.5 text-xs ${
        needed ? "border-amber-500/40 bg-amber-500/10" : "border-white/10 bg-black/20"
      }`}
    >
      {needed ? (
        <p className="flex items-center gap-1 font-medium text-discord-text">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
          {t("saved.title")}
        </p>
      ) : (
        <button type="button" className="text-discord-muted hover:text-discord-text" onClick={() => setOpen(!open)}>
          {open ? t("saved.hide") : t("saved.show")}
        </button>
      )}
      {show &&
        files.map((f) => (
          <div key={f.path} className="mt-1.5">
            <button
              type="button"
              className="flex max-w-full items-center gap-1 text-discord-muted underline-offset-2 hover:text-discord-text hover:underline"
              title={t("saved.reveal", { path: f.path })}
              onClick={() => void window.ohdo.revealPath(f.path).catch(() => {})}
            >
              <FileSpreadsheet className="h-3 w-3 shrink-0" />
              <span className="truncate">{f.path.split(/[\\/]/).pop()}</span>
            </button>
            {f.tables.map((tb, i) => (
              <div key={i} className="mt-0.5">
                <span className="text-[11px] text-discord-muted">
                  {tb.name ? `${tb.name} · ` : ""}
                  {t("saved.count", { count: tb.total })}
                </span>
                <PreviewTable table={tb} />
              </div>
            ))}
          </div>
        ))}
      {needed && note === null && (
        <div className="mt-2 flex gap-1.5">
          <Button size="sm" className="h-7" disabled={disabled} onClick={onConfirm} data-testid={`saved-ok-${stepId}`}>
            <Check className="mr-1 h-3.5 w-3.5" />
            {t("saved.ok")}
          </Button>
          <Button size="sm" variant="ghost" className="h-7" disabled={disabled} onClick={() => setNote("")} data-testid={`saved-wrong-${stepId}`}>
            <X className="mr-1 h-3.5 w-3.5" />
            {t("saved.wrong")}
          </Button>
        </div>
      )}
      {needed && note !== null && (
        <div className="mt-2 space-y-1.5">
          <label className="block text-discord-text" htmlFor={`saved-note-${stepId}`}>
            {t("saved.ask")}
          </label>
          <input
            id={`saved-note-${stepId}`}
            autoFocus
            value={note}
            maxLength={500}
            placeholder={t("saved.placeholder")}
            onChange={(e) => setNote(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing && !disabled) onWrong(note);
              if (e.key === "Escape") setNote(null);
            }}
            className="w-full rounded border border-white/10 bg-black/30 px-2 py-1 text-xs text-discord-text outline-none focus:border-primary/60"
          />
          <p className="text-[11px] text-discord-muted">{t("saved.privacy")}</p>
          <div className="flex gap-1.5">
            <Button size="sm" className="h-7" disabled={disabled} onClick={() => onWrong(note)} data-testid={`saved-redo-${stepId}`}>
              {t("saved.redo")}
            </Button>
            <Button size="sm" variant="ghost" className="h-7" onClick={() => setNote(null)}>
              {t("saved.cancel")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
