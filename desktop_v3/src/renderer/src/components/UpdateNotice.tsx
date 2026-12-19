// SPDX-License-Identifier: AGPL-3.0-or-later
// 자동 업데이트 알림 — 받는 동안에는 오른쪽 아래에 작은 진행 표시, 다 받으면 "재시작" 안내.
// 실행·녹화 중에는 안내를 띄우지 않고(자동화가 누르는 자리를 가릴 수 있다) 끝난 뒤에 띄운다.
// "재시작" → quitAndInstall. "나중에" → 안내만 닫음 (앱을 끌 때 자동으로 설치).
import { useEffect, useState } from "react";
import { DownloadCloud } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useExecStore } from "@/store/execStore";
import { useRecordStore } from "@/store/recordStore";

export function UpdateNotice() {
  const { t } = useTranslation();
  const [version, setVersion] = useState<string | null>(null);
  const [percent, setPercent] = useState<number | null>(null);
  const [ready, setReady] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const running = useExecStore((st) => st.running);
  const recording = useRecordStore((st) => st.recording);
  const busy = running || recording;

  useEffect(() => {
    // 브라우저 단독 dev 등 preload 미주입 환경 방어.
    if (!window.ohdo?.onUpdaterEvent) return;
    return window.ohdo.onUpdaterEvent((e) => {
      if (e.status === "available") {
        setVersion(e.info?.version ?? "");
        setPercent(0);
      } else if (e.status === "progress") {
        setPercent(Math.max(0, Math.min(100, Math.round(e.info?.percent ?? 0))));
      } else if (e.status === "downloaded") {
        setVersion(e.info?.version ?? "");
        setPercent(null);
        setReady(true);
        setDismissed(false);
      }
    });
  }, []);

  if (version === null || busy) return null;

  if (!ready) {
    if (percent === null) return null;
    return (
      <div
        role="status"
        data-testid="update-progress"
        className="pointer-events-none fixed bottom-3 left-1/2 z-[70] flex -translate-x-1/2 items-center gap-2 rounded-full border border-border bg-discord-card px-3 py-1 text-xs text-discord-muted shadow"
      >
        <DownloadCloud className="h-3.5 w-3.5 text-primary" />
        {t("updater.downloading", { version, percent })}
      </div>
    );
  }
  if (dismissed) return null;

  return (
    <div
      role="status"
      data-testid="update-ready"
      className="fixed bottom-4 left-1/2 z-[70] w-[26rem] max-w-[92vw] -translate-x-1/2 rounded-md border border-border bg-discord-card px-4 py-3 text-sm text-discord-text shadow-lg duration-200 animate-in slide-in-from-bottom-2"
    >
      <div className="flex items-start gap-2">
        <DownloadCloud className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <div className="flex-1">
          <p className="font-medium">{t("updater.downloaded", { version })}</p>
          <p className="mt-0.5 text-xs text-discord-muted">{t("updater.detail")}</p>
        </div>
      </div>
      <div className="mt-2 flex justify-end gap-2">
        <button
          type="button"
          onClick={() => setDismissed(true)}
          className="rounded px-2 py-1 text-xs text-discord-muted hover:text-discord-text"
        >
          {t("updater.later")}
        </button>
        <button
          type="button"
          onClick={() => void window.ohdo.installUpdate()}
          className="rounded bg-primary px-2 py-1 text-xs font-medium text-white hover:opacity-90"
        >
          {t("updater.restart")}
        </button>
      </div>
    </div>
  );
}
