// SPDX-License-Identifier: AGPL-3.0-or-later
// 실행 오케스트레이션 훅 — WS 실행 시작/중단 + 로그 스토어 + 완료 시 세션 invalidate.
import { useCallback } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { fetchSettings, type SessionDetail } from "@/api/client";
import { runExecution, type ExecHandle, type RunMode } from "@/api/ws";
import { useExecStore } from "@/store/execStore";
import { toast } from "@/store/toastStore";
import { failureReason } from "@/lib/failure";
import i18n from "@/i18n";

// 실행은 앱 전체에 하나 — 훅을 쓰는 곳(App·ChatPanel·CommandPalette)이 같은 핸들을 봐야
// 어디서 시작했든 어디서나 멈출 수 있다.
let activeHandle: ExecHandle | null = null;
let runSeq = 0; // 시작·중단마다 올린다 — 연결을 기다리는 사이 중단했는지, 지난 실행의 알림인지 가린다

export function useExecution(sessionId: string) {
  const qc = useQueryClient();
  const { running, setRunning, appendLog, clearLogs } = useExecStore();

  const run = useCallback(
    async (mode: RunMode, stepId: number | null) => {
      if (useExecStore.getState().running) return;
      clearLogs();
      setRunning(true);
      const seq = ++runSeq;
      const live = () => seq === runSeq;
      appendLog("log", i18n.t("console.runStart", { mode: i18n.t(`console.mode.${mode}`, { id: stepId }) }));
      // 실행 FX (§79) — 화면 테두리/HUD/커서 링/클릭 리플 오버레이 시작 + 진행 보고.
      // total: 전체 실행이면 세션 step 수(캐시), 단일이면 1. 실패해도 실행엔 영향 없음.
      const cached = qc.getQueryData<{ steps?: unknown[] }>(["session", sessionId]);
      const fxTotal = mode === "all" ? (cached?.steps?.length ?? 0) : 1;
      let fxDone = 0;
      let failed = 0;
      const fxProgress = () =>
        void window.ohdo
          .runFxProgress({
            current: fxDone,
            total: fxTotal,
            label: i18n.t("runfx.hud", { done: fxDone, total: fxTotal || "?" }),
          })
          .catch(() => {});
      const settings = await qc.fetchQuery({ queryKey: ["settings"], queryFn: fetchSettings }).catch(() => null);
      if (!live()) return; // 설정을 읽는 사이 중단했다
      const fx = (settings?.settings.visual_feedback as { enabled?: boolean } | undefined)?.enabled !== false;
      if (fx) void window.ohdo.runFxStart().catch(() => {});
      if (fx) fxProgress();
      try {
        const handle = await runExecution(sessionId, mode, stepId, {
          onLog: (m) => {
            if (live()) appendLog("log", m);
          },
          onStepDone: (sid, r) => {
            if (!live()) return;
            fxDone += 1;
            if (fx) fxProgress();
            if (r.success) {
              appendLog("step_done", i18n.t("console.stepResult", { id: sid }));
            } else {
              // 전체 오류는 바로 위 실행 로그에 이미 있다 — 여기엔 이유 한 줄만.
              failed += 1;
              appendLog(
                "error",
                i18n.t("console.stepFailed", { id: sid, reason: failureReason(r.error as string) }),
              );
            }
          },
          onError: (m) => {
            if (!live()) return;
            activeHandle = null;
            appendLog("error", `⚠ ${m}`);
            toast.error(i18n.t("console.runError", { message: m }));
            setRunning(false);
            void window.ohdo.runFxStop({ success: false }).catch(() => {});
            qc.invalidateQueries({ queryKey: ["session", sessionId] });
            // 실행된 코드가 띄운 대상 앱이 포커스를 가져갔으므로 ohdo 창을 앞으로 (§49).
            void window.ohdo.focusMainWindow().catch(() => {});
          },
          onDone: () => {
            if (!live()) {
              // 중단한 실행 — 화면 정리는 stop() 이 했다. 바뀐 단계 상태만 다시 읽는다.
              qc.invalidateQueries({ queryKey: ["session", sessionId] });
              qc.invalidateQueries({ queryKey: ["sessions"] });
              return;
            }
            activeHandle = null;
            if (useExecStore.getState().running) {
              appendLog("done", i18n.t("console.runEnd"));
              if (failed) toast.error(i18n.t("console.runFailed", { count: failed }));
              else toast.success(i18n.t("console.runComplete"));
            }
            setRunning(false);
            void window.ohdo.runFxStop({ success: failed === 0 }).catch(() => {});
            void qc.invalidateQueries({ queryKey: ["session", sessionId] }).then(() => {
              // 오류 없이 끝났어도 저장된 값이 틀릴 수 있다 — 확인할 단계가 있으면 알린다
              const now = qc.getQueryData<SessionDetail>(["session", sessionId]);
              const count = (now?.steps ?? []).filter(
                (s) => s.status === "completed" && s.execution_result?.check === "needed",
              ).length;
              if (count) toast.info(i18n.t("saved.runCheck", { count }));
            });
            qc.invalidateQueries({ queryKey: ["sessions"] });
            // 실행된 코드가 띄운 대상 앱이 포커스를 가져갔으므로 ohdo 창을 앞으로 (§49).
            void window.ohdo.focusMainWindow().catch(() => {});
          },
        });
        // 연결을 기다리는 사이 중단을 눌렀으면 방금 시작된 실행을 바로 멈춘다.
        if (live()) activeHandle = handle;
        else handle.stop();
      } catch (e) {
        if (!live()) return;
        appendLog("error", `⚠ ${(e as Error).message}`);
        setRunning(false);
        void window.ohdo.runFxStop({ success: false }).catch(() => {});
      }
    },
    [sessionId, appendLog, clearLogs, setRunning, qc],
  );

  const stop = useCallback(() => {
    runSeq += 1;
    activeHandle?.stop();
    activeHandle = null;
    appendLog("log", i18n.t("console.stopReq"));
    setRunning(false);
    // 수동 중지 — 성공/실패 플래시 없이 오버레이 정리.
    void window.ohdo.runFxStop({ success: null }).catch(() => {});
  }, [appendLog, setRunning]);

  return { running, run, stop };
}
