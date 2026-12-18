// SPDX-License-Identifier: AGPL-3.0-or-later
// 다른 작업의 단계 가져오기 — 다른 작업을 하나 골라 그 단계를 모두 이 작업 끝에 복사해 붙인다.
// 복사라서 원래 작업은 바뀌지 않는다. 붙인 단계는 아직 실행하지 않은 상태(대기)로 들어온다.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Folder, Loader2, Search, X } from "lucide-react";
import { fetchSessions, importSteps } from "@/api/client";
import { Button } from "@/components/ui/button";
import { useDialog } from "@/hooks/useDialog";
import { toast } from "@/store/toastStore";
import { mayLeave, useUiStore } from "@/store/uiStore";

interface Props {
  sessionId: string;
  onClose: () => void;
  /** 붙인 단계 가운데 첫 번째의 번호 — 목록을 그 자리로 옮기는 데 쓴다. */
  onImported: (firstStepId: number) => void;
}

export function ImportStepsDialog({ sessionId, onClose, onImported }: Props) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { backdrop } = useDialog(true, onClose);
  const [query, setQuery] = useState("");
  const [pickedId, setPickedId] = useState<string | null>(null);
  const { data, isLoading, isError } = useQuery({ queryKey: ["sessions"], queryFn: fetchSessions });

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const others = (data ?? []).filter((s) => s.session_id !== sessionId);
  const shown = others.filter((s) =>
    words.every((w) => `${s.title || ""} ${s.folder || ""}`.toLowerCase().includes(w)),
  );
  const picked = others.find((s) => s.session_id === pickedId && s.total_steps > 0) ?? null;

  const mut = useMutation({
    mutationFn: (sourceId: string) => importSteps(sessionId, sourceId),
    onSuccess: async (res) => {
      const steps = res.session.steps;
      const first = steps[steps.length - res.added]?.step_id;
      if (res.added > 0 && first != null) onImported(first);
      await qc.invalidateQueries({ queryKey: ["session", sessionId] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      // 버리기로 한 편집 표시는 가져오기가 된 뒤에 지운다 (실패하면 편집이 그대로 남아 있으므로)
      useUiStore.getState().setCodeDirty(false);
      if (res.added > 0 && first != null) useUiStore.getState().selectStep(first);
      toast.success(t("importSteps.done", { count: res.added }));
      onClose();
    },
    onError: (e: Error) => toast.error(t("importSteps.failed", { message: e.message })),
  });

  const confirm = () => {
    if (!picked || mut.isPending) return;
    // 저장하지 않은 코드 편집이 있으면 버려도 되는지 먼저 묻는다 (앱의 다른 곳과 같은 물음)
    if (!mayLeave()) return;
    mut.mutate(picked.session_id);
  };

  return (
    <div
      className="fixed inset-0 z-[58] flex items-center justify-center bg-black/60 duration-150 animate-in fade-in"
      {...backdrop}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("importSteps.title")}
        data-testid="import-steps-dialog"
        className="flex max-h-[85vh] w-[min(520px,92vw)] flex-col overflow-hidden rounded-xl border border-black/20 bg-discord-bg shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-black/10 px-4 py-3">
          <h2 className="font-semibold text-discord-text">{t("importSteps.title")}</h2>
          <button
            type="button"
            onClick={onClose}
            title={t("common.close")}
            className="rounded p-1 text-discord-muted hover:bg-discord-card"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="relative px-4 pt-3">
          <Search className="pointer-events-none absolute left-6 top-[1.35rem] h-3.5 w-3.5 text-discord-muted" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("importSteps.search")}
            aria-label={t("importSteps.search")}
            data-testid="import-steps-search"
            className="w-full rounded border border-black/20 bg-discord-card py-1.5 pl-7 pr-2 text-sm text-discord-text placeholder:text-discord-muted outline-none focus:border-primary"
          />
        </div>

        <div
          role="listbox"
          aria-label={t("importSteps.listLabel")}
          className="mx-4 mt-2 min-h-[8rem] flex-1 space-y-0.5 overflow-y-auto rounded-lg border border-black/10 bg-discord-card/40 p-1"
        >
          {isLoading && (
            <p className="flex items-center gap-2 px-2 py-3 text-sm text-discord-muted">
              <Loader2 className="h-4 w-4 animate-spin" /> {t("sidebar.loading")}
            </p>
          )}
          {isError && <p className="px-2 py-3 text-sm text-red-600 dark:text-red-400">{t("common.loadFailed")}</p>}
          {data && others.length === 0 && (
            <p className="px-2 py-3 text-sm text-discord-muted">{t("importSteps.noOthers")}</p>
          )}
          {others.length > 0 && shown.length === 0 && (
            <p className="px-2 py-3 text-sm text-discord-muted">{t("session.noMatch")}</p>
          )}
          {shown.map((s) => {
            const empty = s.total_steps === 0;
            const on = picked?.session_id === s.session_id;
            return (
              <button
                key={s.session_id}
                type="button"
                role="option"
                aria-selected={on}
                disabled={empty}
                data-testid={`import-steps-item-${s.session_id}`}
                onClick={() => setPickedId(s.session_id)}
                onDoubleClick={confirm}
                className={`flex w-full items-center gap-2 rounded px-2 py-1.5 text-left outline-none transition-colors focus-visible:ring-1 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-50 ${
                  on ? "bg-primary/20 text-discord-text" : "text-discord-text hover:bg-discord-card"
                }`}
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{s.title || t("chat.untitled")}</span>
                  {s.folder && (
                    <span className="flex items-center gap-1 truncate text-xs text-discord-muted">
                      <Folder className="h-3 w-3 shrink-0" /> {s.folder}
                    </span>
                  )}
                </span>
                <span className="shrink-0 text-xs text-discord-muted">
                  {empty ? t("importSteps.noSteps") : t("chat.stepsInfo", { count: s.total_steps })}
                </span>
              </button>
            );
          })}
        </div>

        <p className="min-h-[2.75rem] px-4 pb-2 pt-2 text-xs text-discord-muted" data-testid="import-steps-summary" aria-live="polite">
          {picked
            ? t("importSteps.confirmLine", { name: picked.title || t("chat.untitled"), count: picked.total_steps })
            : t("importSteps.pickHint")}
        </p>

        <div className="flex items-center justify-end gap-2 border-t border-black/10 px-4 py-3">
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button onClick={confirm} disabled={!picked || mut.isPending} data-testid="import-steps-confirm">
            {mut.isPending && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
            {t("importSteps.confirm")}
          </Button>
        </div>
      </div>
    </div>
  );
}
