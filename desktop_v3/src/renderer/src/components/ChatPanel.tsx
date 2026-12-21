// SPDX-License-Identifier: AGPL-3.0-or-later
// 중앙 채팅/스텝 패널 — 작업 상세(steps) 표시 + 자연어 요청 → AI 코드 생성.
// AI 생성은 /ws/generate 진행상황 스트리밍 (handoff §44). 완료 시 step 목록/코드 뷰어 갱신.
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bot,
  ChevronRight,
  ChevronsDown,
  Circle,
  Cog,
  Copy,
  Camera,
  Flag,
  GripVertical,
  Library,
  ListPlus,
  Loader2,
  MousePointerClick,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  SendHorizonal,
  Square,
  Trash2,
  User,
  X,
} from "lucide-react";
import {
  fetchSession,
  fetchBlocks,
  deleteStep,
  moveStep,
  insertStep,
  regenerateStep,
  confirmSaved,
  scanSecrets,
  attachStepCapture,
  addActionStep,
  addImageStep,
  copyStep,
  moveStepTo,
  type GenerateResult,
  type Step,
  type PendingElement,
  type PickAction,
  type ImageAction,
} from "@/api/client";
import { generateStream } from "@/api/ws";
import { useUiStore } from "@/store/uiStore";
import { usePickStore } from "@/store/pickStore";
import { PickActions } from "@/components/PickActions";
import { ImageActions } from "@/components/ImageActions";
import { CaptureThumb } from "@/components/CaptureThumb";
import { SavedCheck } from "@/components/SavedCheck";
import { failureReason } from "@/lib/failure";
import { useCaptureStore, type PendingImage } from "@/store/captureStore";
import { useRecordStore } from "@/store/recordStore";
import { toast } from "@/store/toastStore";
import { useExecution } from "@/hooks/useExecution";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { EngineSwitcher } from "@/components/EngineSwitcher";
import { SecretAutocomplete } from "@/components/SecretAutocomplete";
import { ImportStepsDialog } from "@/components/ImportStepsDialog";

interface StepCardProps {
  step: Step;
  sessionId: string;
  running: boolean;
  busy: boolean;
  regenerating: boolean;
  isFirst: boolean;
  isLast: boolean;
  onRun: (stepId: number) => void;
  onRunFrom: (stepId: number) => void;
  onRegenerate: (stepId: number, wrongResult?: string) => void;
  onConfirmSaved: (stepId: number) => void;
  onMove: (stepId: number, dir: "up" | "down") => void;
  onMoveTo: (stepId: number, to: number) => void;
  onCopy: (stepId: number) => void;
  onEditRequest: (stepId: number, request: string) => void;
  onInsert: (stepId: number) => void;
  onDelete: (stepId: number) => void;
}

/** step 카드 액션 아이콘 (div onClick 안에 중첩, stopPropagation). */
function CardAction({
  title,
  onClick,
  disabled,
  danger,
  children,
}: {
  title: string;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <Button
      size="icon"
      variant="ghost"
      className={`h-6 w-6 text-discord-muted ${danger ? "hover:text-red-600 dark:hover:text-red-400" : "hover:text-discord-text"}`}
      title={title}
      disabled={disabled}
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
    >
      {children}
    </Button>
  );
}

/** Library/Initial 파생 블록 카드 (§47 #11) — 선택 시 CodeViewer 에 read-only 표시. */
function BlockCard({ kind, active, onSelect }: { kind: "library" | "initial"; active: boolean; onSelect: () => void }) {
  const { t } = useTranslation();
  const Icon = kind === "library" ? Library : Cog;
  return (
    <div
      onClick={onSelect}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        // 카드 자체에 포커스가 있을 때만 — 안의 버튼·입력칸에서 누른 키는 받지 않는다
        if (e.target !== e.currentTarget) return;
        if (e.key === " ") e.preventDefault();
        if (e.key === "Enter" || e.key === " ") onSelect();
      }}
      className={`flex w-full cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-left transition-colors ${
        active
          ? "border-primary/60 bg-discord-card"
          : "border-transparent bg-discord-card/40 hover:bg-discord-card"
      }`}
    >
      <Icon className="h-4 w-4 shrink-0 text-discord-muted" />
      <div className="min-w-0">
        <div className="text-sm font-medium text-discord-text">{t(`blocks.${kind}`)}</div>
        <div className="truncate text-xs text-discord-muted">{t(`blocks.${kind}Desc`)}</div>
      </div>
    </div>
  );
}

function StepCard({
  step,
  sessionId,
  running,
  busy,
  regenerating,
  isFirst,
  isLast,
  onRun,
  onRunFrom,
  onRegenerate,
  onConfirmSaved,
  onMove,
  onMoveTo,
  onCopy,
  onEditRequest,
  onInsert,
  onDelete,
}: StepCardProps) {
  const { t } = useTranslation();
  const selectStep = useUiStore((st) => st.selectStep);
  const selectedStepId = useUiStore((st) => st.selectedStepId);
  const active = selectedStepId === step.step_id;
  const warnings = step.validation_warnings ?? [];
  const pkgs = step.required_packages ?? [];
  const blocked = running || busy || regenerating;
  const saved = step.status === "completed" ? (step.execution_result?.saved ?? []) : [];
  const needsCheck = saved.length > 0 && step.execution_result?.check === "needed";
  const [request, setRequest] = useState<string | null>(null); // 요청 고치는 중이면 그 글
  const [over, setOver] = useState(false); // 다른 단계를 끌어와 이 자리에 놓으려는 중
  const [showError, setShowError] = useState(false); // 실패 안내 아래의 원래 오류 글 펼침
  const submitRequest = () => {
    const text = (request ?? "").trim();
    if (!text || blocked) return;
    setRequest(null);
    onEditRequest(step.step_id, text);
  };
  const statusColor = needsCheck
    ? "bg-amber-500/30 text-discord-text"
    : step.status === "completed"
      ? "bg-discord-green/15 text-discord-green"
      : step.status === "failed"
        ? "bg-red-500/15 text-red-700 dark:text-red-300"
        : "bg-discord-muted/15 text-discord-muted";
  return (
    <div
      onClick={() => selectStep(step.step_id)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        // 카드 자체에 포커스가 있을 때만 — 안의 버튼·입력칸에서 누른 키는 받지 않는다
        if (e.target !== e.currentTarget) return;
        if (e.key === " ") e.preventDefault();
        if (e.key === "Enter" || e.key === " ") selectStep(step.step_id);
      }}
      data-testid={`step-card-${step.step_id}`}
      onDragOver={(e) => {
        if (blocked || !e.dataTransfer.types.includes("application/x-ohdo-step")) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        setOver(false);
        const from = Number(e.dataTransfer.getData("application/x-ohdo-step"));
        if (from && from !== step.step_id && !blocked) onMoveTo(from, step.step_id);
      }}
      className={`group w-full cursor-pointer rounded-md border p-3 text-left transition-colors ${
        over
          ? "border-primary bg-primary/10"
          : active
            ? "border-primary/60 bg-discord-card"
            : "border-transparent bg-discord-card/50 hover:bg-discord-card"
      }`}
    >
      <div className="mb-1 flex items-center justify-between gap-1">
        <span className="flex shrink-0 items-center gap-1 text-xs font-semibold text-discord-muted">
          <span
            draggable={!blocked}
            onDragStart={(e) => {
              e.dataTransfer.setData("application/x-ohdo-step", String(step.step_id));
              e.dataTransfer.effectAllowed = "move";
            }}
            onClick={(e) => e.stopPropagation()}
            title={t("chat.dragStep")}
            data-testid={`step-grip-${step.step_id}`}
            className="-ml-1.5 cursor-grab opacity-40 transition-opacity active:cursor-grabbing group-hover:opacity-100"
          >
            <GripVertical className="h-3.5 w-3.5" />
          </span>
          <span className="shrink-0">{t("chat.stepLabel", { id: step.step_id })}</span>
          {/* 상태는 단계 이름 바로 뒤의 작은 알약 — 오른쪽 버튼이 나타나도 자리가 움직이지 않는다 */}
          <span className={`ml-1 shrink-0 rounded-full px-1.5 py-0.5 text-[11px] font-medium leading-none ${statusColor}`} data-testid={`step-status-${step.step_id}`}>
            {needsCheck ? t("saved.badge") : t(`chat.status.${step.status}`, step.status)}
          </span>
          {(busy || regenerating) && (
            <Loader2 className="ml-0.5 h-3 w-3 shrink-0 animate-spin text-discord-muted" />
          )}
        </span>
        <div className="flex min-w-0 items-center justify-end">
          <div className="flex flex-wrap items-center justify-end opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
            <CardAction title={t("chat.runThisStep")} onClick={() => onRun(step.step_id)} disabled={blocked}>
              <Play className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.runFromHere")} onClick={() => onRunFrom(step.step_id)} disabled={blocked}>
              <ChevronsDown className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.regenerate")} onClick={() => onRegenerate(step.step_id)} disabled={blocked}>
              <RefreshCw className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.editRequest")} onClick={() => setRequest(step.user_request || "")} disabled={blocked}>
              <Pencil className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.copyStep")} onClick={() => onCopy(step.step_id)} disabled={blocked}>
              <Copy className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.moveUp")} onClick={() => onMove(step.step_id, "up")} disabled={blocked || isFirst}>
              <ArrowUp className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.moveDown")} onClick={() => onMove(step.step_id, "down")} disabled={blocked || isLast}>
              <ArrowDown className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.insertAfter")} onClick={() => onInsert(step.step_id)} disabled={blocked}>
              <Plus className="h-3.5 w-3.5" />
            </CardAction>
            <CardAction title={t("chat.deleteStep")} onClick={() => onDelete(step.step_id)} disabled={blocked} danger>
              <Trash2 className="h-3.5 w-3.5" />
            </CardAction>
          </div>
        </div>
      </div>
      {/* 선택 요소/영역 캡처 이미지 (handoff §66) — 고정 높이 영역(카드 크기 안정). */}
      {step.captures && step.captures.length > 0 && (
        <div className="mb-1.5 flex flex-wrap gap-1.5">
          {step.captures.map((c, i) => (
            <CaptureThumb key={`${c}-${i}`} sessionId={sessionId} path={c} />
          ))}
        </div>
      )}
      {request !== null && (
        <div className="space-y-1.5" onClick={(e) => e.stopPropagation()}>
          <textarea
            autoFocus
            rows={3}
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submitRequest();
              }
              if (e.key === "Escape") setRequest(null);
            }}
            aria-label={t("chat.editRequest")}
            data-testid={`step-request-${step.step_id}`}
            className="w-full resize-y rounded border border-primary/50 bg-discord-bg px-2 py-1.5 text-sm text-discord-text outline-none"
          />
          <div className="flex gap-1.5">
            <Button size="sm" className="h-7" disabled={blocked || !request.trim()} onClick={submitRequest} data-testid={`step-request-ok-${step.step_id}`}>
              {t("saved.redo")}
            </Button>
            <Button size="sm" variant="ghost" className="h-7" onClick={() => setRequest(null)}>
              {t("saved.cancel")}
            </Button>
          </div>
        </div>
      )}
      {request === null && step.user_request && (
        <p className="flex items-start gap-1.5 text-sm text-discord-text">
          <User className="mt-0.5 h-3.5 w-3.5 shrink-0 text-discord-muted" />
          <span className="min-w-0 break-words">{step.user_request}</span>
        </p>
      )}
      {step.status === "failed" && step.execution_result?.error && (
        <div
          className="mt-1 flex items-start gap-1.5 rounded bg-red-500/10 px-2 py-1 text-xs text-red-800 dark:text-red-300"
          data-testid={`step-failure-${step.step_id}`}
        >
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
          {step.execution_result.hint ? (
            // 무엇을 하면 되는지(hint)를 먼저 보이고, 원래 오류 글은 "자세히"를 눌러야 보인다
            <span className="min-w-0 flex-1">
              <span className="block break-words" data-testid={`step-hint-${step.step_id}`}>
                {step.execution_result.hint_code
                  ? t(`hints.${step.execution_result.hint_code}`, step.execution_result.hint)
                  : step.execution_result.hint}
              </span>
              <button
                type="button"
                aria-expanded={showError}
                data-testid={`step-error-toggle-${step.step_id}`}
                onClick={(e) => {
                  e.stopPropagation();
                  setShowError(!showError);
                }}
                className="mt-0.5 flex items-center gap-0.5 rounded text-[11px] underline-offset-2 opacity-80 hover:underline hover:opacity-100"
              >
                <ChevronRight className={`h-3 w-3 transition-transform ${showError ? "rotate-90" : ""}`} />
                {t("chat.errorDetails")}
              </button>
              {showError && (
                <span
                  className="mt-0.5 block max-h-40 overflow-y-auto whitespace-pre-wrap break-words font-mono text-[11px] opacity-90"
                  data-testid={`step-error-${step.step_id}`}
                >
                  {step.execution_result.error}
                </span>
              )}
            </span>
          ) : (
            <span className={`min-w-0 break-words ${active ? "" : "line-clamp-2"}`}>
              {failureReason(step.execution_result.error)}
            </span>
          )}
        </div>
      )}
      {saved.length > 0 && (needsCheck || active) && (
        <SavedCheck
          stepId={step.step_id}
          files={saved}
          needed={needsCheck}
          disabled={blocked}
          onConfirm={() => onConfirmSaved(step.step_id)}
          onWrong={(note) => onRegenerate(step.step_id, note)}
        />
      )}
      {/* AI 설명은 기본 숨김 (사용자 요청) — step 을 선택했을 때만 표시. */}
      {active && step.ai_description && (
        <p className="mt-1 flex items-start gap-1.5 text-xs text-discord-muted">
          <Bot className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span className="min-w-0 break-words">{step.ai_description}</span>
        </p>
      )}
      {warnings.length > 0 && (
        <p className="mt-1 flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
          <AlertTriangle className="h-3 w-3" />
          {t("chat.stepWarn", { count: warnings.length })}
        </p>
      )}
      {active && pkgs.length > 0 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1">
          <span className="text-[10px] uppercase tracking-wide text-discord-muted">
            {t("chat.packages")}
          </span>
          {pkgs.map((p) => (
            <span
              key={p}
              className="rounded bg-black/30 px-1.5 py-0.5 font-mono text-[10px] text-discord-text"
            >
              {p}
            </span>
          ))}
        </div>
      )}
      {active && warnings.length > 0 && (
        <div className="mt-1.5 rounded border border-amber-500/30 bg-amber-500/5 p-1.5">
          <div className="mb-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-400">
            {t("chat.warningsTitle", { count: warnings.length })}
          </div>
          <ul className="space-y-0.5">
            {warnings.map((w, i) => (
              <li key={i} className="flex gap-1 text-[11px] text-amber-800 dark:text-amber-300/90">
                <span className="min-w-0 flex-1 break-words">{w.message}</span>
                {w.line > 0 && (
                  <span className="shrink-0 text-amber-700/80 dark:text-amber-500/50">{t("chat.warningLine", { line: w.line })}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function ChatPanel({ sessionId }: { sessionId: string }) {
  const qc = useQueryClient();
  const { t } = useTranslation();
  const selectStep = useUiStore((st) => st.selectStep);
  const selectBlock = useUiStore((st) => st.selectBlock);
  const selectedBlock = useUiStore((st) => st.selectedBlock);
  const { running, run, stop } = useExecution(sessionId);
  const [input, setInput] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [progress, setProgress] = useState("");
  const [busyStepId, setBusyStepId] = useState<number | null>(null);
  const [regenStepId, setRegenStepId] = useState<number | null>(null);
  const endRef = useRef<HTMLDivElement>(null); // 목록 맨 끝 — 새 단계가 생기면 여기까지 내린다
  const revealStep = useRef<number | null>(null); // 가져온 단계의 첫 번째 — 목록이 바뀌면 맨 끝 대신 여기를 보인다
  const listRef = useRef<HTMLDivElement>(null);
  const importOpen = useUiStore((st) => st.importStepsOpen);
  const setImportOpen = useUiStore((st) => st.setImportStepsOpen);
  const setChatBusy = useUiStore((st) => st.setChatBusy);
  const sending = useRef(false); // 보내는 중 — Enter 를 빠르게 두 번 눌러도 단계가 하나만 생기게

  const { data: session, isLoading, isError, error: loadError, refetch } = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () => fetchSession(sessionId),
  });
  // 블록 카드 노출 여부 판단용 (비어있는 블록은 카드 숨김). CodePane 과 동일 키로 dedup.
  const { data: blocks } = useQuery({
    queryKey: ["blocks", sessionId, session?.updated_at],
    queryFn: () => fetchBlocks(sessionId),
    enabled: !!session,
  });

  const { picking, pending, error: pickError, startPick, clearPending } = usePickStore();
  const {
    capturing,
    images: pendingImages,
    startCapture,
    removeImage,
  } = useCaptureStore();
  const {
    recording,
    eventCount,
    busy: recBusy,
    start: startRec,
    marker: addMarker,
    stopReview: stopRec,
    cancel: cancelRec,
  } = useRecordStore();

  // 다른 작업으로 옮기면(App 이 key 로 새로 만든다) 고른 요소를 비운다 — 다른 작업에 붙지 않게.
  // alive: 떠난 뒤 끝난 만들기가 이 작업의 첨부·선택을 다른 작업 화면에 되살리지 않게 한다.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      usePickStore.setState({ pending: null, error: null });
    };
  }, []);

  const abortRef = useRef<AbortController | null>(null);
  const genMut = useMutation({
    // 진행상황 스트리밍 (handoff §44, /ws/generate). generateStream 을 Promise 로 감싸
    // onProgress 는 setProgress 로 라이브 표시, onDone/onError 로 resolve/reject.
    // 【§67 race fix】 pending/images 는 store 에서 lazy read 하지 않고 **send() 가 mutate
    // 호출 시점에 뜬 스냅샷**을 인자로 받는다. React Query 는 mutationFn 을 다음 microtask
    // 에 실행하는데, send() 가 mutate 직후 동기로 clearPending/clearImages 하므로 여기서
    // getState() 로 읽으면 이미 null/빈 값이었다(→ element_context 누락 + 이미지 미첨부).
    mutationFn: (args: { req: string; pendingEl: PendingElement | null; images: PendingImage[] }) =>
      new Promise<GenerateResult>((resolve, reject) => {
        const { req, pendingEl } = args;
        const images = args.images.map((im) => im.path);
        const elementImage = pendingEl?.imagePath; // pick 시 캡처된 요소 스크린샷(§66)
        setProgress("");
        abortRef.current = new AbortController();
        generateStream(
          sessionId,
          req,
          pendingEl,
          {
            onProgress: (m) => setProgress(m),
            onDone: async (result) => {
              // 선택 요소 스크린샷을 생성된 step 에 첨부 — 표시 전용(AI 무전송).
              if (result.success && result.step && elementImage) {
                try {
                  await attachStepCapture(sessionId, result.step.step_id, elementImage);
                } catch {
                  /* 표시용이라 실패는 무시 */
                }
              }
              resolve(result);
            },
            onError: (msg) => reject(new Error(msg)),
          },
          images,
          abortRef.current.signal,
        ).catch(reject);
      }),
    onSettled: () => {
      sending.current = false;
      setProgress("");
    },
    onSuccess: (result) => {
      if (!result.success) {
        setErrorMsg(result.error ?? t("chat.genFailed"));
        toast.error(t("chat.genFailed"));
        return;
      }
      setErrorMsg(null);
      setInput("");
      toast.success(t("chat.stepCreated", { id: result.step?.step_id }));
      qc.invalidateQueries({ queryKey: ["session", sessionId] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      if (result.step && alive.current) selectStep(result.step.step_id);
    },
    onError: (e, args) => {
      // 첨부는 보낼 때 치웠다 — 실패하거나 멈췄으면 되돌려 다시 고르지 않아도 되게
      if (args.pendingEl && alive.current && !usePickStore.getState().pending)
        usePickStore.setState({ pending: args.pendingEl });
      if (args.images.length && !useCaptureStore.getState().images.length)
        useCaptureStore.setState({ images: args.images });
      if ((e as Error).message === t("chat.stopped")) {
        toast.info(t("chat.stopped"));
        return;
      }
      setErrorMsg((e as Error).message);
      toast.error((e as Error).message);
    },
  });

  // ── step 변경 액션 (§47 (A)유형) — 공용 래퍼로 busy/에러/invalidate 처리 ──
  const runStepAction = async (
    stepId: number,
    fn: () => Promise<unknown>,
    okMsg: string,
  ) => {
    if (running || busyStepId !== null) return;
    setBusyStepId(stepId);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["session", sessionId] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      toast.success(okMsg);
    } catch (e) {
      toast.error(t("chat.actionFailed", { message: (e as Error).message }));
    } finally {
      setBusyStepId(null);
    }
  };
  const onDeleteStep = (stepId: number) => {
    if (!window.confirm(t("chat.confirmDeleteStep", { id: stepId }))) return;
    void runStepAction(stepId, () => deleteStep(sessionId, stepId), t("chat.stepDeleted", { id: stepId }));
  };
  const onMoveStep = (stepId: number, dir: "up" | "down") =>
    void runStepAction(stepId, () => moveStep(sessionId, stepId, dir), t("chat.stepMoved"));
  const onMoveTo = (stepId: number, to: number) =>
    void runStepAction(stepId, () => moveStepTo(sessionId, stepId, to), t("chat.stepMoved"));
  const onCopyStep = (stepId: number) =>
    void runStepAction(
      stepId,
      async () => {
        const r = await copyStep(sessionId, stepId);
        selectStep(r.new_step_id);
      },
      t("chat.stepCopied", { id: stepId }),
    );
  const onInsertStep = (stepId: number) =>
    void runStepAction(
      stepId,
      async () => {
        const r = await insertStep(sessionId, stepId);
        selectStep(r.new_step_id);
      },
      t("chat.stepInserted", { id: stepId }),
    );
  const onConfirmSaved = (stepId: number) =>
    void runStepAction(stepId, () => confirmSaved(sessionId, stepId), t("saved.confirmed", { id: stepId }));
  const onRegenerateStep = async (stepId: number, wrongResult?: string, request?: string) => {
    if (running || busyStepId !== null || regenStepId !== null) return;
    setRegenStepId(stepId);
    try {
      const res = await regenerateStep(sessionId, stepId, wrongResult, request);
      if (!res.success) {
        toast.error(res.error || t("chat.regenFailed"));
        return;
      }
      await qc.invalidateQueries({ queryKey: ["session", sessionId] });
      selectStep(stepId);
      toast.success(t(wrongResult === undefined ? "chat.stepRegenerated" : "saved.redone", { id: stepId }));
    } catch (e) {
      toast.error(t("chat.actionFailed", { message: (e as Error).message }));
    } finally {
      setRegenStepId(null);
    }
  };

  // 새 step 이 생기거나 만들기를 시작하면 맨 아래로 스크롤 (스크롤되는 곳은 ScrollArea 안쪽이라 끝 표식을 보이게 한다).
  const generating = genMut.isPending;
  useEffect(() => {
    const first = revealStep.current;
    const card = first == null ? null : listRef.current?.querySelector(`[data-testid="step-card-${first}"]`);
    if (card) {
      revealStep.current = null;
      card.scrollIntoView({ block: "start" });
      return;
    }
    endRef.current?.scrollIntoView({ block: "end" });
  }, [session?.steps.length, generating]);

  // 동작 버튼 — 고른 요소로 단계를 바로 만든다 (AI 호출 없음).
  const [acting, setActing] = useState(false);
  const onImageAction = async (image: PendingImage, action: ImageAction, text?: string) => {
    if (acting) return;
    setActing(true);
    try {
      const result = await addImageStep(sessionId, action, image.path, text);
      useCaptureStore.setState((st) => ({ images: st.images.filter((x) => x.path !== image.path) }));
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["session", sessionId] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      if (result.step) selectStep(result.step.step_id);
      toast.success(t("chat.stepCreated", { id: result.step?.step_id }));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setActing(false);
    }
  };

  const onPickAction = async (action: PickAction, text?: string) => {
    const from = usePickStore.getState().pending;
    if (!from || acting) return;
    setActing(true);
    try {
      let target: PendingElement | undefined;
      if (action === "drag") {
        await startPick(sessionId); // 놓을 곳을 이어서 고른다
        const to = usePickStore.getState().pending;
        if (!to || to === from) return; // 취소 — 처음 고른 요소는 그대로 둔다
        target = to;
      }
      const result = await addActionStep(sessionId, action, from, { text, target });
      clearPending();
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["session", sessionId] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      if (result.step) selectStep(result.step.step_id);
      toast.success(t("chat.stepCreated", { id: result.step?.step_id }));
    } catch (e) {
      if (action === "drag") usePickStore.setState({ pending: from });
      toast.error((e as Error).message);
    } finally {
      setActing(false);
    }
  };

  const busy = genMut.isPending || acting;
  // 단계를 만들거나 바꾸는 중에는 "단계 가져오기"를 열지 않는다 — 명령 찾기도 같은 값(chatBusy)을 본다.
  // 다른 작업으로 가면 열려 있던 창도 닫는다.
  const importBlocked = running || busy || recording || recBusy || busyStepId !== null || regenStepId !== null;
  useEffect(() => {
    setChatBusy(importBlocked);
    if (importBlocked) setImportOpen(false);
    return () => setChatBusy(false);
  }, [importBlocked, setChatBusy, setImportOpen]);
  useEffect(() => () => setImportOpen(false), [setImportOpen]);
  const send = (req: string) => {
    // 【§67 race fix】 mutate 가 mutationFn 을 microtask 로 지연 실행하므로, 여기서 pending/
    // images 스냅샷을 먼저 떠 mutate 인자로 동기 전달한 뒤 store 를 정리한다. (이전엔 mutate
    // 직후 clearPending 하고 mutationFn 이 나중에 getState 로 읽어 null 을 받는 race 가 있었다.)
    const pendingEl = usePickStore.getState().pending;
    const images = useCaptureStore.getState().images.filter((im) => im.sessionId === sessionId);
    genMut.mutate({ req, pendingEl, images });
    if (pendingEl) clearPending(); // 한 요청에 한 번만 첨부
    if (images.length) useCaptureStore.setState((st) => ({ images: st.images.filter((im) => im.sessionId !== sessionId) })); // 첨부 이미지도 한 요청에 한 번만
  };
  // 전송 — 평문 시크릿 감지(#21b) 후 발견되면 마스킹 권고 confirm. 이미 placeholder
  // ({{secret:...}})로 바꾼 부분은 detect 가 잡지 않으므로 자동완성 사용 시 경고 없음.
  const submit = async () => {
    const req = input.trim();
    if (!req || busy || sending.current) return;
    sending.current = true; // 아래 await 동안 다시 들어오지 못하게 (busy 는 그 뒤에야 켜진다)
    let sent = false;
    setErrorMsg(null);
    try {
      try {
        const { matches } = await scanSecrets(req);
        if (matches.length > 0) {
          const kinds = [...new Set(matches.map((m) => m.kind))].join(", ");
          const proceed = window.confirm(t("secrets.plaintextWarn", { count: matches.length, kinds }));
          if (!proceed) return; // 사용자가 취소 → 비밀값 보관함에 저장해 쓰도록 안내했다
        }
      } catch {
        /* 감지 실패는 무시하고 전송(감지는 보조 안전장치) */
      }
      send(req);
      sent = true; // 보냈으면 만들기가 끝날 때(onSettled) 푼다
    } finally {
      if (!sent) sending.current = false;
    }
  };

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col">
      {/* 좁은 창·큰 확대에서는 버튼이 잘리지 않게 다음 줄로 넘긴다 */}
      <header className="flex min-h-12 shrink-0 flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-black/20 px-4 py-1.5 shadow-sm">
        <span className="min-w-[6rem] flex-1 truncate font-semibold" title={session?.title}>
          {session ? session.title : isError ? t("common.loadFailed") : "…"}
        </span>
        <div className="flex flex-wrap items-center justify-end gap-1">
          {/* AI 엔진 퀵스위치 — 녹화 중엔 헤더 혼잡 줄이려 숨김. */}
          {!recording && <EngineSwitcher />}
          {/* 녹화 컨트롤 — step 수와 무관하게 항상 노출 (녹화로 step 생성). */}
          {recording ? (
            <>
              <span className="mr-1 flex items-center gap-1 text-xs text-red-600 dark:text-red-400">
                <Circle className="h-2.5 w-2.5 animate-pulse fill-red-500 text-red-500" />
                {t("chat.recording", { count: eventCount })}
              </span>
              <Button
                size="icon"
                variant="ghost"
                className="h-7 w-7"
                title={t("chat.addMarkerTitle")}
                disabled={recBusy}
                onClick={() => addMarker()}
              >
                <Flag className="h-3.5 w-3.5" />
              </Button>
              <Button
                size="sm"
                variant="secondary"
                className="h-7"
                disabled={recBusy}
                onClick={() => stopRec(sessionId)}
                title={t("chat.recordStopTitle")}
              >
                {recBusy ? (
                  <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Square className="mr-1 h-3.5 w-3.5" />
                )}
                {t("chat.recordStop")}
              </Button>
              <Button
                size="icon"
                variant="ghost"
                className="h-7 w-7 text-discord-muted"
                title={t("chat.recordCancelTitle")}
                disabled={recBusy}
                onClick={() => cancelRec()}
              >
                <X className="h-3.5 w-3.5" />
              </Button>
            </>
          ) : (
            <Button
              size="sm"
              variant="ghost"
              className="h-7 text-discord-muted hover:text-red-600 dark:hover:text-red-400"
              title={t("chat.recordStartTitle")}
              disabled={running || recBusy}
              onClick={() => startRec(sessionId)}
            >
              <Circle className="mr-1 h-3.5 w-3.5" /> {t("chat.record")}
            </Button>
          )}

          {/* 다른 작업의 단계 가져오기 — 만들어 둔 자동화를 이 작업 끝에 이어 붙인다. */}
          <Button
            size="icon"
            variant="ghost"
            className="h-7 w-7 text-discord-muted hover:text-discord-text"
            title={t("importSteps.title")}
            aria-label={t("importSteps.title")}
            data-testid="import-steps-open"
            disabled={importBlocked || !session}
            onClick={() => setImportOpen(true)}
          >
            <ListPlus className="h-4 w-4" />
          </Button>

          {/* 실행 컨트롤 — step 있을 때만, 녹화 중엔 숨김. */}
          {!recording &&
            session &&
            session.steps.length > 0 &&
            (running ? (
              <Button size="sm" variant="destructive" className="h-7" onClick={stop}>
                <Square className="mr-1 h-3.5 w-3.5" /> {t("chat.stop")}
              </Button>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                className="h-7"
                onClick={() => run("all", null)}
                title={t("chat.runAll")}
              >
                <Play className="mr-1 h-3.5 w-3.5" /> {t("chat.runAll")}
              </Button>
            ))}
        </div>
      </header>

      <ScrollArea className="flex-1">
        <div ref={listRef} className="space-y-2 p-3">
          {isLoading && <p className="text-sm text-discord-muted">{t("chat.loadingSession")}</p>}
          {isError && !session && (
            <div className="flex items-center gap-2 px-1 py-4 text-sm text-discord-text" data-testid="chat-load-failed">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-500" />
              <span>{/* 서버가 준 까닭(지워진 작업 등)이 있으면 그것을 보인다 */}
                {(loadError as Error | null)?.message || t("common.loadFailed")}</span>
              {/* 없는 작업(지워짐)은 다시 해도 같다 — 단추를 내지 않는다 */}
              {(loadError as { status?: number } | null)?.status !== 404 && (
                <Button size="sm" variant="secondary" className="h-7" onClick={() => void refetch()}>
                  {t("common.retry")}
                </Button>
              )}
            </div>
          )}
          {session && session.steps.length === 0 && (
            <div className="px-1 py-6 text-center text-sm text-discord-muted" data-testid="chat-empty">
              <p>{t("chat.emptyHint")}</p>
              <div className="mx-auto mt-3 flex max-w-md flex-col gap-1.5">
                {(["example1", "example2", "example3"] as const).map((k) => (
                  <button
                    key={k}
                    onClick={() => setInput(t(`chat.${k}`))}
                    className="rounded-md border border-black/10 bg-discord-card/60 px-3 py-1.5 text-left text-discord-text hover:bg-discord-card"
                  >
                    {t(`chat.${k}`)}
                  </button>
                ))}
              </div>
            </div>
          )}
          {session && session.steps.length > 0 && blocks?.library_code?.trim() && (
            <BlockCard
              kind="library"
              active={selectedBlock === "library"}
              onSelect={() => selectBlock("library")}
            />
          )}
          {session && session.steps.length > 0 && blocks?.initial_code?.trim() && (
            <BlockCard
              kind="initial"
              active={selectedBlock === "initial"}
              onSelect={() => selectBlock("initial")}
            />
          )}
          {session?.steps.map((s, i) => (
            <StepCard
              key={s.step_id}
              step={s}
              sessionId={sessionId}
              running={running}
              busy={busyStepId === s.step_id}
              regenerating={regenStepId === s.step_id}
              isFirst={i === 0}
              isLast={i === (session?.steps.length ?? 0) - 1}
              onRun={(id) => run("single", id)}
              onRunFrom={(id) => run("from", id)}
              onRegenerate={onRegenerateStep}
              onConfirmSaved={onConfirmSaved}
              onMove={onMoveStep}
              onMoveTo={onMoveTo}
              onCopy={onCopyStep}
              onEditRequest={(id, request) => void onRegenerateStep(id, undefined, request)}
              onInsert={onInsertStep}
              onDelete={onDeleteStep}
            />
          ))}
          {/* AI 로 만드는 동안에만 — 버튼 동작(AI 없이 바로 만드는 단계)에는 보이지 않는다 */}
          {genMut.isPending && (
            <div className="flex items-center gap-2 rounded-md bg-discord-card/50 p-3 text-sm text-discord-muted">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span className="flex-1">{progress || t("chat.generatingDefault")}</span>
              <Button size="sm" variant="ghost" className="h-7" onClick={() => abortRef.current?.abort()} data-testid="stop-generate">
                <Square className="mr-1 h-3 w-3" /> {t("chat.stopGenerate")}
              </Button>
            </div>
          )}
          <div ref={endRef} />
        </div>
      </ScrollArea>

      {errorMsg && (
        <div className="flex items-start gap-2 border-t border-red-300 bg-red-100 px-4 py-2 text-xs text-red-800 dark:border-red-900/40 dark:bg-red-950/30 dark:text-red-300">
          <span className="min-w-0 flex-1 break-words">⚠ {errorMsg}</span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="shrink-0 rounded p-0.5 hover:bg-black/10"
            title={t("common.close")}
            aria-label={t("common.close")}
            data-testid="chat-error-close"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {pickError && (
        <div className="flex items-center gap-2 border-t border-amber-300 bg-amber-100 px-4 py-1.5 text-xs text-discord-text dark:border-amber-900/40 dark:bg-amber-950/20">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
          <span className="flex-1">{t("chat.pickPrefix", { message: pickError })}</span>
          <Button size="sm" variant="ghost" className="h-7" disabled={busy || capturing} onClick={() => {
            usePickStore.setState({ error: null });
            void startCapture(sessionId);
          }} data-testid="pick-by-image">
            <Camera className="mr-1 h-3.5 w-3.5" /> {t("chat.pickByImage")}
          </Button>
        </div>
      )}

      {pending && (
        <div className="flex items-center gap-2 border-t border-black/20 px-3 pt-2">
          <span className="flex max-w-full items-center gap-1 rounded-full bg-primary/20 px-2 py-1 text-xs text-discord-text">
            <MousePointerClick className="h-3 w-3 shrink-0 text-primary" />
            <span className="truncate">
              {t("chat.attached", { label: pending.label.split("\n")[0].slice(0, 60) })}
            </span>
            <button
              onClick={clearPending}
              className="ml-1 shrink-0 hover:text-discord-text"
              title={t("chat.removeAttach")}
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        </div>
      )}

      {pending?.canAct && <PickActions key={pending.label} busy={busy || picking} onAction={onPickAction} />}

      {pendingImages
        .filter((im) => im.sessionId === sessionId)
        .map((im) => (
          <ImageActions
            key={im.path}
            image={im}
            busy={busy}
            onAction={(a, text) => void onImageAction(im, a, text)}
            onRemove={() => removeImage(im.path)}
          />
        ))}

      <div data-testid="chat-composer" className="border-t border-black/20 p-3">
        <div className="flex items-end gap-2">
          <Button
            size="icon"
            variant="ghost"
            className="h-[60px] w-10 shrink-0 text-discord-muted hover:text-primary"
            title={t("chat.pickElementTitle")}
            disabled={busy || picking}
            onClick={() => startPick(sessionId)}
          >
            <MousePointerClick className="h-5 w-5" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-[60px] w-10 shrink-0 text-discord-muted hover:text-blue-400"
            title={t("chat.captureTitle")}
            disabled={busy || capturing}
            onClick={() => startCapture(sessionId)}
          >
            {capturing ? <Loader2 className="h-5 w-5 animate-spin" /> : <Camera className="h-5 w-5" />}
          </Button>
          <SecretAutocomplete
            value={input}
            onChange={setInput}
            onSubmit={submit}
            disabled={busy}
            placeholder={t("chat.placeholder")}
          />
          <Button
            onClick={submit}
            disabled={busy || !input.trim()}
            size="icon"
            className="h-[60px] w-12"
            title={t("chat.send")}
          >
            {busy ? (
              <Loader2 className="h-5 w-5 animate-spin" />
            ) : (
              <SendHorizonal className="h-5 w-5" />
            )}
          </Button>
        </div>
      </div>
      {importOpen && session && !importBlocked && (
        <ImportStepsDialog
          sessionId={sessionId}
          onClose={() => setImportOpen(false)}
          onImported={(firstStepId) => {
            revealStep.current = firstStepId;
          }}
        />
      )}
    </div>
  );
}
