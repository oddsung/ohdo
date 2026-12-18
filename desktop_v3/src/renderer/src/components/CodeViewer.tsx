// SPDX-License-Identifier: AGPL-3.0-or-later
// Monaco 기반 코드 뷰어/편집기 (handoff §40 #2). 부모(App)가 넘기는 code 를 표시 — step 은
// §73 부터 그 step 의 코드(step_code 델타)만(누적 generated_code 아님), 블록은 library/initial.
// "편집" 토글 시 읽기 전용 해제 → 저장(PUT update_step = step_code 저장+체인 재구성) → invalidate.
import { useEffect, useState } from "react";
import Editor from "@monaco-editor/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Copy, PanelRightClose, Pencil, Save, X } from "lucide-react";
import { updateStepCode } from "@/api/client";
import { toast } from "@/store/toastStore";
import { useThemeStore } from "@/store/themeStore";
import { useUiStore } from "@/store/uiStore";
import { useLayoutStore } from "@/store/layoutStore";
import { Button } from "@/components/ui/button";

interface CodeViewerProps {
  sessionId: string;
  stepId: number | null;
  code: string;
  title?: string;
}

export function CodeViewer({ sessionId, stepId, code, title }: CodeViewerProps) {
  const qc = useQueryClient();
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(code);
  const theme = useThemeStore((st) => st.theme);
  const setCodeDirty = useUiStore((st) => st.setCodeDirty);
  const setPanels = useLayoutStore((st) => st.setPanels);

  const saveMut = useMutation({
    mutationFn: () => updateStepCode(sessionId, stepId as number, draft),
    onSuccess: () => {
      setEditing(false);
      toast.success(t("code.saved"));
      qc.invalidateQueries({ queryKey: ["session", sessionId] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
    },
    onError: (e) => toast.error(t("code.saveFailed", { message: (e as Error).message })),
  });
  const resetSave = saveMut.reset;

  // step 전환 / 외부 코드 변경 시 편집 상태 리셋 (편집 중 잘못된 step 의 코드 저장 방지).
  // 앞 단계의 저장 실패 안내도 함께 지운다.
  useEffect(() => {
    setEditing(false);
    setDraft(code);
    resetSave();
  }, [code, stepId, resetSave]);

  // 저장하지 않은 편집이 있으면 다른 단계·작업으로 옮기기 전에 묻는다 (uiStore 가 확인).
  useEffect(() => {
    setCodeDirty(editing && draft !== code);
  }, [editing, draft, code, setCodeDirty]);
  useEffect(() => () => setCodeDirty(false), [setCodeDirty]);

  // 빈 단계(코드 없음)도 직접 적어 넣을 수 있게 — 단계를 골랐으면 편집할 수 있다.
  const canEdit = stepId != null;

  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(editing ? draft : code);
      toast.success(t("code.copied"));
    } catch (e) {
      toast.error(t("code.copyFailed", { message: (e as Error).message }));
    }
  };

  return (
    <div className="flex h-full flex-col bg-discord-rail">
      <header className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-black/30 px-3 text-xs text-discord-muted">
        <span className="min-w-0 truncate">
          {title ?? t("code.title")} · {editing ? t("code.editing") : t("code.readOnly")}
        </span>
        <div className="flex shrink-0 items-center gap-1">
          {!!code && (
            <Button
              size="icon"
              variant="ghost"
              className="h-6 w-6"
              title={t("code.copy")}
              onClick={onCopy}
            >
              <Copy className="h-3.5 w-3.5" />
            </Button>
          )}
          {canEdit &&
            (editing ? (
              <>
                <Button
                  size="sm"
                  variant="secondary"
                  className="h-6 px-2 text-xs"
                  disabled={saveMut.isPending}
                  onClick={() => saveMut.mutate()}
                >
                  <Save className="mr-1 h-3 w-3" />
                  {saveMut.isPending ? t("common.saving") : t("common.save")}
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  className="h-6 w-6"
                  title={t("common.cancel")}
                  onClick={() => {
                    setEditing(false);
                    setDraft(code);
                    saveMut.reset();
                  }}
                >
                  <X className="h-3.5 w-3.5" />
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                variant="ghost"
                className="h-6 px-2 text-xs"
                onClick={() => setEditing(true)}
              >
                <Pencil className="mr-1 h-3 w-3" /> {t("code.edit")}
              </Button>
            ))}
          {/* 코드 창 접기 — 저장하지 않은 편집이 있으면 버려도 되는지 먼저 묻는다 (layoutStore) */}
          <Button
            size="icon"
            variant="ghost"
            className="h-6 w-6"
            title={t("layout.hideCode")}
            data-testid="code-collapse"
            onClick={() => setPanels({ codeVisible: false })}
          >
            <PanelRightClose className="h-3.5 w-3.5" />
          </Button>
        </div>
      </header>
      {saveMut.isError && (
        <div className="bg-red-100 px-3 py-1 text-xs text-red-800 dark:bg-red-950/30 dark:text-red-300">
          {t("code.saveFailed", { message: (saveMut.error as Error).message })}
        </div>
      )}
      <div className="flex-1">
        {code || editing ? (
          /* §78e: path 로 모델을 만들면 안 됨 — Monaco 모델은 전역·영속이라 스텝 전부
             삭제 후 재생성된 같은 step_id(또는 다른 세션의 같은 id)가 옛 모델을 재사용해
             이전 코드(예: 삭제된 Word 스텝)가 표시되는 stale-model 버그. value 단일 모델로. */
          <Editor
            height="100%"
            defaultLanguage="python"
            theme={theme === "dark" ? "vs-dark" : "vs"}
            value={editing ? draft : code}
            onChange={(v) => {
              if (editing) setDraft(v ?? "");
            }}
            options={{
              readOnly: !editing,
              fontSize: 13,
              minimap: { enabled: false },
              scrollBeyondLastLine: false,
              lineNumbers: "on",
              renderWhitespace: "none",
              automaticLayout: true,
            }}
          />
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-discord-muted">
            {t("code.selectStep")}
          </div>
        )}
      </div>
    </div>
  );
}
