// SPDX-License-Identifier: AGPL-3.0-or-later
// 패널 사이의 경계선 — 마우스로 끌거나, 포커스를 두고 ←→ 로 너비를 바꾼다. 두 번 누르면 처음 너비로.
import { useRef, useState } from "react";

interface SplitterProps {
  label: string;
  /** 너비가 바뀌는 패널이 경계선의 어느 쪽에 있는가. */
  side: "left" | "right";
  /** 지금 너비(px) — 끌기 시작할 때 실제 크기를 잰다. */
  measure: () => number;
  min: number;
  max: () => number;
  onChange: (px: number) => void;
  onReset: () => void;
  className?: string;
  testId?: string;
}

export function Splitter({ label, side, measure, min, max, onChange, onReset, className = "", testId }: SplitterProps) {
  const start = useRef<{ x: number; width: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [now, setNow] = useState<number | null>(null);
  const sign = side === "left" ? 1 : -1;
  const apply = (px: number) => {
    const v = Math.round(Math.min(Math.max(min, max()), Math.max(min, px)));
    setNow(v);
    onChange(v);
  };
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={Math.round(Math.max(min, max()))}
      aria-valuenow={now ?? undefined}
      title={label}
      tabIndex={0}
      data-testid={testId}
      onFocus={() => setNow(Math.round(measure()))}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId);
        start.current = { x: e.clientX, width: measure() };
        setDragging(true);
      }}
      onPointerMove={(e) => {
        if (!start.current) return;
        apply(start.current.width + (e.clientX - start.current.x) * sign);
      }}
      onPointerUp={(e) => {
        start.current = null;
        setDragging(false);
        if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
      }}
      onPointerCancel={() => {
        start.current = null;
        setDragging(false);
      }}
      onDoubleClick={() => {
        onReset();
        setNow(null);
      }}
      onKeyDown={(e) => {
        const step = e.shiftKey ? 48 : 16;
        if (e.key === "ArrowLeft") apply(measure() - step * sign);
        else if (e.key === "ArrowRight") apply(measure() + step * sign);
        else if (e.key === "Home") apply(min);
        else if (e.key === "End") apply(max());
        else if (e.key === "Enter") {
          onReset();
          setNow(null);
        } else return;
        e.preventDefault();
      }}
      className={`group relative z-10 w-1 shrink-0 cursor-col-resize touch-none outline-none ${className}`}
    >
      {/* 잡기 쉽게 보이는 선보다 넓게 받는다 */}
      <span className="absolute inset-y-0 -left-1 -right-1" />
      <span
        className={`absolute inset-y-0 left-0 w-full transition-colors group-hover:bg-discord-accent/70 group-focus-visible:bg-discord-accent ${
          dragging ? "bg-discord-accent" : "bg-black/20"
        }`}
      />
    </div>
  );
}
