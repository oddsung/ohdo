// SPDX-License-Identifier: AGPL-3.0-or-later
// 새 작업 이름 입력 다이얼로그 (handoff §89) — 자동 추천 이름을 프리필하고 사용자가
// 원하는 이름으로 고쳐 생성한다. 작업 목록 "+" / 타이틀바 메뉴 / 팔레트 / 빈 화면 공용
// (uiStore.newSessionOpen). Enter=생성, Esc=취소.
// 폴더가 하나라도 있으면 넣을 폴더도 고를 수 있다 (처음 값 = 지금 보고 있는 작업의 폴더).
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Loader2, Plus } from "lucide-react";
import { createSession, fetchSessions, updateSession } from "@/api/client";
import { folderNames, suggestedName } from "@/lib/session";
import { useUiStore } from "@/store/uiStore";
import { toast } from "@/store/toastStore";
import { buttonVariants } from "@/components/ui/button";
import { useDialog } from "@/hooks/useDialog";

export function NewSessionDialog() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const selectSession = useUiStore((st) => st.selectSession);
  const setOpen = useUiStore((st) => st.setNewSessionOpen);
  const inputRef = useRef<HTMLInputElement>(null);
  const { backdrop } = useDialog(true, () => setOpen(false));

  // 추천 이름 프리필 — 열릴 때 1회 생성, 전체 선택 상태라 바로 타이핑하면 대체된다.
  const [title, setTitle] = useState(suggestedName);

  useEffect(() => {
    requestAnimationFrame(() => {
      inputRef.current?.focus();
      inputRef.current?.select();
    });
  }, []);

  // 넣을 폴더 — 고르기 전에는 지금 보고 있는 작업의 폴더를 따른다.
  const { data: sessions } = useQuery({ queryKey: ["sessions"], queryFn: fetchSessions });
  const selectedId = useUiStore((st) => st.selectedSessionId);
  const folders = folderNames(sessions);
  const [picked, setPicked] = useState<string | null>(null);
  const current = sessions?.find((x) => x.session_id === selectedId)?.folder || "";
  const folder = picked ?? (folders.includes(current) ? current : "");

  const createMut = useMutation({
    mutationFn: async (name: string) => {
      const created = await createSession(name);
      if (!folder) return created;
      // 만들 때는 폴더를 받지 않아 만든 뒤에 넣는다 — 넣지 못해도 작업은 만들어졌으니 열어 준다.
      try {
        await updateSession(created.session_id, { folder });
      } catch (e) {
        toast.error(t("folder.moveFailed", { message: (e as Error).message }));
      }
      return created;
    },
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["sessions"] });
      selectSession(s.session_id);
      toast.success(t("session.created"));
      setOpen(false);
    },
    onError: (e) => toast.error(t("session.createFailed", { message: (e as Error).message })),
  });

  const submit = () => {
    const name = title.trim();
    if (!name || createMut.isPending) return;
    createMut.mutate(name);
  };

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center bg-black/50 pt-[20vh]"
      {...backdrop}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("app.createSession")}
        className="w-[min(24rem,92vw)] rounded-lg border border-black/30 bg-discord-sidebar p-4 shadow-xl"
      >
        <p className="text-sm font-semibold text-discord-text">{t("app.createSession")}</p>
        <input
          ref={inputRef}
          data-testid="new-session-name"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) submit();
          }}
          placeholder={t("session.namePlaceholder")}
          aria-label={t("session.namePlaceholder")}
          className="mt-3 w-full rounded-md border border-black/30 bg-discord-card px-3 py-2 text-sm text-discord-text outline-none focus:border-discord-accent"
        />
        {folders.length > 0 && (
          <label className="mt-3 block text-xs text-discord-muted">
            {t("folder.label")}
            <select
              data-testid="new-session-folder"
              value={folder}
              onChange={(e) => setPicked(e.target.value)}
              className="mt-1 w-full rounded-md border border-black/30 bg-discord-card px-3 py-2 text-sm text-discord-text outline-none focus:border-discord-accent"
            >
              <option value="">{t("folder.none")}</option>
              {folders.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="mt-3 flex justify-end gap-2">
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="rounded px-3 py-1.5 text-xs text-discord-muted hover:text-discord-text"
          >
            {t("common.cancel")}
          </button>
          <button
            type="button"
            data-testid="new-session-create"
            disabled={!title.trim() || createMut.isPending}
            onClick={submit}
            className={buttonVariants({ className: "h-8 px-3 text-xs" })}
          >
            {createMut.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Plus className="h-3.5 w-3.5" />
            )}
            {t("common.create")}
          </button>
        </div>
      </div>
    </div>
  );
}
