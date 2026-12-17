// SPDX-License-Identifier: AGPL-3.0-or-later
/** 캡처 이미지 썸네일 (handoff §66) — 인증 fetch→object URL 로 로드.
 * 고정 크기 상자 + object-contain → 이미지 크기와 무관하게 표시 영역이 일정하다. */
import { useEffect, useState } from "react";
import { ImageIcon } from "lucide-react";
import { fetchCaptureObjectUrl } from "@/api/client";

export function CaptureThumb({ sessionId, path, alt = "" }: { sessionId: string; path: string; alt?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    let obj: string | null = null;
    const filename = path.split(/[\\/]/).pop() ?? "";
    if (!filename) return;
    fetchCaptureObjectUrl(sessionId, filename)
      .then((u) => {
        if (active) {
          obj = u;
          setUrl(u);
        } else {
          URL.revokeObjectURL(u);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
      if (obj) URL.revokeObjectURL(obj);
    };
  }, [sessionId, path]);
  return (
    <div className="flex h-20 w-28 shrink-0 items-center justify-center overflow-hidden rounded border border-black/20 bg-black/30">
      {url ? (
        <img src={url} alt={alt} className="h-full w-full object-contain p-1" />
      ) : (
        <ImageIcon className="h-5 w-5 text-discord-muted/40" />
      )}
    </div>
  );
}
