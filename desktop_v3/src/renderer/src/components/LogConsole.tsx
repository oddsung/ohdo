// SPDX-License-Identifier: AGPL-3.0-or-later
// live 실행 로그 콘솔 — WS 스트리밍 출력 (handoff §40 #1).
// 접으면 한 줄짜리 띠만 남는다 (다시 펼치는 자리). 보일지 여부는 화면 배치(layoutStore)에 저장한다.
import { useEffect, useRef } from "react";
import { ChevronDown, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useExecStore } from "@/store/execStore";
import { useLayoutStore } from "@/store/layoutStore";
import { Button } from "@/components/ui/button";

/** fill: 코드 창을 숨겼을 때 — 남는 높이를 콘솔이 모두 쓴다. */
export function LogConsole({ fill = false }: { fill?: boolean }) {
  const { t } = useTranslation();
  const { logs, clearLogs, running } = useExecStore();
  const consoleOpen = useLayoutStore((st) => st.consoleVisible);
  const setPanels = useLayoutStore((st) => st.setPanels);
  const toggleConsole = (open: boolean) => setPanels({ consoleVisible: open });
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs.length]);

  if (!consoleOpen) {
    return (
      <button
        type="button"
        onClick={() => toggleConsole(true)}
        title={t("layout.showConsole")}
        data-testid="console-restore"
        className={`${fill ? "mt-auto " : ""}flex h-8 w-full shrink-0 items-center gap-2 border-t border-black/30 bg-discord-rail px-3 text-xs text-discord-muted hover:text-discord-text`}
      >
        <span
          className={`h-2 w-2 rounded-full ${running ? "animate-pulse bg-discord-green" : "bg-discord-muted"}`}
        />
        {t("console.label")} {logs.length > 0 ? `(${logs.length})` : ""} ▲
      </button>
    );
  }

  return (
    <div
      data-testid="console-panel"
      className={`flex ${fill ? "min-h-0 flex-1" : "h-44 shrink-0"} flex-col border-t border-black/30 bg-discord-rail animate-in slide-in-from-bottom-2 duration-200`}
    >
      <header className="flex h-8 items-center justify-between border-b border-black/30 px-3">
        <div className="flex items-center gap-2 text-xs text-discord-muted">
          <span
            className={`h-2 w-2 rounded-full ${running ? "animate-pulse bg-discord-green" : "bg-discord-muted"}`}
          />
          {t("console.label")} {running ? t("console.running") : ""}
        </div>
        <div className="flex items-center gap-1 text-discord-muted">
          <Button
            size="icon"
            variant="ghost"
            className="h-6 w-6"
            title={t("common.clear")}
            onClick={clearLogs}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="h-6 w-6"
            title={t("console.collapse")}
            data-testid="console-collapse"
            onClick={() => toggleConsole(false)}
          >
            <ChevronDown className="h-3.5 w-3.5" />
          </Button>
        </div>
      </header>
      <div className="flex-1 overflow-y-auto px-3 py-2 font-mono text-xs leading-relaxed">
        {logs.length === 0 && <p className="text-discord-muted">{t("console.emptyHint")}</p>}
        {logs.map((l) => (
          <div
            key={l.id}
            className={
              l.kind === "error"
                ? "text-red-600 dark:text-red-400"
                : l.kind === "step_done"
                  ? "text-discord-green"
                  : l.kind === "done"
                    ? "text-discord-muted"
                    : "text-discord-text"
            }
          >
            {l.text}
          </div>
        ))}
        <div ref={endRef} />
      </div>
    </div>
  );
}
