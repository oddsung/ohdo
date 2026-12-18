// SPDX-License-Identifier: AGPL-3.0-or-later
// 설정 — 실제로 동작에 영향을 주는 항목만 보여 준다 (옛 화면의 쓰이지 않는 항목은 파일에 그대로 남는다).
// 맨 위 "화면"(언어·테마·화면 크기·패널)은 이 PC 의 취향이라 서버가 아니라 localStorage 에 둔다.
// 그래도 다른 항목과 똑같이 저장을 눌러야 적용되고, 취소하면 버려진다.
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { CheckCircle2, ChevronDown, Eye, EyeOff, Loader2, X, XCircle } from "lucide-react";
import { fetchSettings, saveSettings, testAi, type AppSettings } from "@/api/client";
import { currentLang, setLang, type Lang } from "@/i18n";
import { toast } from "@/store/toastStore";
import { useThemeStore, type ThemeMode } from "@/store/themeStore";
import { DEFAULT_PANELS, useLayoutStore, ZOOM_STEPS, type PanelPrefs } from "@/store/layoutStore";
import { Button } from "@/components/ui/button";
import { useDialog } from "@/hooks/useDialog";

type Dict = Record<string, unknown>;

/** 이 PC 에만 두는 화면 설정 (서버로 보내지 않는다). */
interface ScreenPrefs extends PanelPrefs {
  language: Lang;
  theme: ThemeMode;
  zoom: number;
}

function readScreen(): ScreenPrefs {
  const { sidebarVisible, sidebarPinned, codeVisible, consoleVisible, zoom } = useLayoutStore.getState();
  return {
    language: currentLang(),
    theme: useThemeStore.getState().mode,
    zoom,
    sidebarVisible,
    sidebarPinned,
    codeVisible,
    consoleVisible,
  };
}

/** 창을 연 뒤 바꾼 항목만 적용한다 — 창이 열린 동안 단축키로 바꾼 값(화면 크기 등)을 되돌리지 않게. */
function applyScreen(from: ScreenPrefs, to: ScreenPrefs): void {
  if (to.language !== from.language) setLang(to.language);
  if (to.theme !== from.theme) useThemeStore.getState().setMode(to.theme);
  if (to.zoom !== from.zoom) useLayoutStore.getState().setZoom(to.zoom);
  const panels: Partial<PanelPrefs> = {};
  for (const k of ["sidebarVisible", "sidebarPinned", "codeVisible", "consoleVisible"] as const)
    if (to[k] !== from[k]) panels[k] = to[k];
  if (Object.keys(panels).length) useLayoutStore.getState().setPanels(panels);
}

const INPUT =
  "w-full rounded border border-black/20 bg-discord-bg px-2 py-1.5 text-sm text-discord-text placeholder:text-discord-muted outline-none focus:border-primary";

/** 주소를 외울 필요가 없게 — 고르면 주소를 채운다. */
const SERVICES = [
  { id: "openai", name: "OpenAI", url: "https://api.openai.com/v1" },
  { id: "deepseek", name: "DeepSeek", url: "https://api.deepseek.com/v1" },
  { id: "gemini", name: "Google Gemini", url: "https://generativelanguage.googleapis.com/v1beta/openai" },
  { id: "openrouter", name: "OpenRouter", url: "https://openrouter.ai/api/v1" },
  { id: "ollama", name: "Ollama", url: "http://localhost:11434/v1" },
];

function Row({ label, hint, children, id }: { label: string; hint?: string; id?: string; children: React.ReactNode }) {
  return (
    <div className="py-1.5">
      <label htmlFor={id} className="mb-1 block text-sm text-discord-text">
        {label}
      </label>
      {children}
      {hint && <p className="mt-1 text-xs text-discord-muted">{hint}</p>}
    </div>
  );
}

interface ToggleProps {
  id: string;
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}

function Toggle({ label, hint, checked, onChange, id }: ToggleProps) {
  return (
    <label htmlFor={id} className="flex cursor-pointer items-start gap-2 py-1.5">
      <input
        id={id}
        data-testid={id}
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-4 w-4 accent-indigo-500"
      />
      <span>
        <span className="block text-sm text-discord-text">{label}</span>
        {hint && <span className="block text-xs text-discord-muted">{hint}</span>}
      </span>
    </label>
  );
}

interface NumberProps {
  id: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (v: number) => void;
}

/** 숫자 칸 — 지우는 중에도 값이 튀지 않고, 벗어날 때 범위에 맞춘다. */
function NumberInput({ id, value, min, max, step = 1, onChange }: NumberProps) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  return (
    <input
      id={id}
      type="number"
      min={min}
      max={max}
      step={step}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        const n = Number(e.target.value);
        if (e.target.value !== "" && n >= min && n <= max) onChange(n);
      }}
      onBlur={() => {
        const n = text === "" || Number.isNaN(Number(text)) ? value : Math.min(max, Math.max(min, Number(text)));
        setText(String(n));
        onChange(n);
      }}
      className={`${INPUT} w-32`}
    />
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-1 text-sm font-semibold text-discord-text">{title}</h3>
      <div className="rounded-lg border border-black/10 bg-discord-card/50 px-3 py-1.5">{children}</div>
    </section>
  );
}

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  // 화면 설정 — 열 때의 값(screenOrigin)과 고치는 중인 값(screen).
  const [screenOrigin] = useState(readScreen);
  const [screen, setScreen] = useState(screenOrigin);
  const setScr = <K extends keyof ScreenPrefs>(k: K, v: ScreenPrefs[K]) => setScreen((cur) => ({ ...cur, [k]: v }));
  const { data, isLoading, isError, error } = useQuery({ queryKey: ["settings"], queryFn: fetchSettings });
  const [draft, setDraft] = useState<AppSettings | null>(null);
  const [showKey, setShowKey] = useState(false);
  const [more, setMore] = useState(false);
  const origin = useRef("");

  useEffect(() => {
    if (!data?.settings) return;
    origin.current = JSON.stringify(data.settings);
    setDraft(structuredClone(data.settings));
  }, [data]);

  const serverDirty = !!draft && JSON.stringify(draft) !== origin.current;
  const screenDirty = JSON.stringify(screen) !== JSON.stringify(screenOrigin);
  const dirty = serverDirty || screenDirty;
  const close = () => {
    if (dirty && !window.confirm(t("settings.discard"))) return;
    onClose();
  };
  // Esc·배경 클릭 모두 저장 안 한 변경을 먼저 묻는 close 를 거친다.
  const { backdrop } = useDialog(true, close);

  const saveMut = useMutation({
    mutationFn: (s: AppSettings) => saveSettings(s),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["aiEngines"] });
      finish();
    },
    onError: (e: Error) => toast.error(t("settings.saveFailed", { message: e.message })),
  });
  // 화면 설정을 적용하고 닫는다 — 알림은 새로 고른 언어로 보인다.
  const finish = () => {
    applyScreen(screenOrigin, screen);
    toast.success(t("settings.saved", { lng: screen.language }));
    onClose();
  };
  const save = () => {
    if (!draft || saveMut.isPending) return;
    if (serverDirty) saveMut.mutate(draft);
    else finish(); // 화면 설정만 바꿨으면 서버에 보낼 것이 없다
  };
  const testMut = useMutation({ mutationFn: (s: AppSettings) => testAi(s) });

  const get = (path: string[]): unknown =>
    path.reduce<unknown>((cur, k) => (cur && typeof cur === "object" ? (cur as Dict)[k] : undefined), draft);
  const set = (path: string[], v: unknown) => {
    if (path[0] === "ai") testMut.reset(); // 바꾼 설정에는 전의 확인 결과가 맞지 않는다
    setDraft((d) => {
      if (!d) return d;
      const next = structuredClone(d) as Dict;
      let cur = next;
      for (const k of path.slice(0, -1)) cur = (cur[k] ??= {}) as Dict;
      cur[path[path.length - 1]] = v;
      return next as AppSettings;
    });
  };
  const str = (path: string[]) => String(get(path) ?? "");
  const num = (path: string[], fallback: number) => {
    const v = get(path);
    const n = Number(v);
    return v != null && v !== "" && Number.isFinite(n) ? n : fallback;
  };

  const engines = (get(["ai", "available_engines"]) as Record<string, Dict> | undefined) ?? {};
  const selected = str(["ai", "selected"]) || Object.keys(engines)[0] || "";
  const eng = (k: string) => ["ai", "available_engines", selected, k];
  const url = str(eng("base_url"));
  const service = SERVICES.find((s) => url.replace(/\/+$/, "") === s.url)?.id ?? "custom";
  const percent = Math.round(num(["execution", "image_confidence"], 0.9) * 100);
  const exportDir = str(["output_project", "default_output_dir"]);

  const reset = () => {
    const d = data?.defaults as Dict | undefined;
    if (!d || !window.confirm(t("settings.resetConfirm"))) return;
    const keys: Record<string, string[]> = {
      execution: ["step_delay_ms", "step_timeout_seconds", "image_confidence"],
      visual_feedback: ["enabled"],
      output_project: ["default_output_dir", "auto_readme", "include_run_script"],
    };
    for (const [section, names] of Object.entries(keys))
      for (const k of names) set([section, k], (d[section] as Dict)?.[k]);
    // 화면 — 언어는 그대로 두고 테마·화면 크기·패널만 처음 값으로
    setScreen((cur) => ({ ...cur, theme: "dark", zoom: 1, ...DEFAULT_PANELS }));
  };

  return (
    <div
      className="fixed inset-0 z-[58] flex items-center justify-center bg-black/60 duration-150 animate-in fade-in"
      {...backdrop}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("settings.title")}
        className="flex max-h-[85vh] w-[min(600px,92vw)] flex-col overflow-hidden rounded-xl border border-black/20 bg-discord-bg shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-black/10 px-4 py-3">
          <h2 className="font-semibold text-discord-text">{t("settings.title")}</h2>
          <button
            type="button"
            onClick={close}
            title={t("common.close")}
            className="rounded p-1 text-discord-muted hover:bg-discord-card"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-3">
          {isLoading && (
            <div className="flex items-center gap-2 text-sm text-discord-muted">
              <Loader2 className="h-4 w-4 animate-spin" /> {t("settings.loading")}
            </div>
          )}
          {isError && (
            <p className="text-sm text-red-400">
              {t("settings.loadFailed", { message: (error as Error)?.message ?? "" })}
            </p>
          )}
          {draft && (
            <>
              <Section title={t("settings.screen")}>
                <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-3">
                  <Row label={t("settings.language")} id="set-language">
                    <select
                      id="set-language"
                      data-testid="set-language"
                      value={screen.language}
                      onChange={(e) => setScr("language", e.target.value as Lang)}
                      className={INPUT}
                    >
                      <option value="ko">한국어</option>
                      <option value="en">English</option>
                    </select>
                  </Row>
                  <Row label={t("settings.theme")} id="set-theme">
                    <select
                      id="set-theme"
                      data-testid="set-theme"
                      value={screen.theme}
                      onChange={(e) => setScr("theme", e.target.value as ThemeMode)}
                      className={INPUT}
                    >
                      <option value="dark">{t("settings.dark")}</option>
                      <option value="light">{t("settings.light")}</option>
                      <option value="system">{t("settings.system")}</option>
                    </select>
                  </Row>
                  <Row label={t("settings.zoom")} id="set-zoom">
                    <select
                      id="set-zoom"
                      data-testid="set-zoom"
                      value={String(screen.zoom)}
                      onChange={(e) => setScr("zoom", Number(e.target.value))}
                      className={INPUT}
                    >
                      {/* 목록에 없는 값이 저장돼 있으면(옛 값 등) 그것도 보여 준다 */}
                      {[...new Set([...ZOOM_STEPS, screen.zoom])].sort((a, b) => a - b).map((z) => (
                        <option key={z} value={String(z)}>
                          {Math.round(z * 100)}%
                        </option>
                      ))}
                    </select>
                  </Row>
                </div>
                <fieldset className="pt-1">
                  <legend className="text-sm text-discord-text">{t("settings.panels")}</legend>
                  <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
                    <Toggle
                      id="set-show-sidebar"
                      label={t("settings.showSidebar")}
                      checked={screen.sidebarVisible}
                      onChange={(v) => setScr("sidebarVisible", v)}
                    />
                    <Toggle
                      id="set-pin-sidebar"
                      label={t("settings.pinSidebar")}
                      hint={t("settings.pinSidebarHint")}
                      checked={screen.sidebarPinned}
                      onChange={(v) => setScr("sidebarPinned", v)}
                    />
                    <Toggle
                      id="set-show-code"
                      label={t("settings.showCode")}
                      checked={screen.codeVisible}
                      onChange={(v) => setScr("codeVisible", v)}
                    />
                    <Toggle
                      id="set-show-console"
                      label={t("settings.showConsole")}
                      checked={screen.consoleVisible}
                      onChange={(v) => setScr("consoleVisible", v)}
                    />
                  </div>
                </fieldset>
                <p className="pb-1.5 pt-1 text-xs text-discord-muted">{t("settings.screenHint")}</p>
              </Section>

              <Section title={t("settings.ai")}>
                <div className="grid gap-2 py-1.5 sm:grid-cols-2" role="radiogroup" aria-label={t("settings.ai")}>
                  {Object.keys(engines).map((k) => (
                    <button
                      key={k}
                      type="button"
                      role="radio"
                      aria-checked={k === selected}
                      data-testid={`engine-${k}`}
                      onClick={() => set(["ai", "selected"], k)}
                      className={`rounded-lg border px-3 py-2 text-left ${
                        k === selected ? "border-primary bg-primary/10" : "border-black/10 hover:bg-discord-card"
                      }`}
                    >
                      <span className="block text-sm font-medium text-discord-text">
                        {t(`settings.engine.${k}`, k)}
                      </span>
                      <span className="block text-xs text-discord-muted">{t(`settings.engineHint.${k}`, "")}</span>
                    </button>
                  ))}
                </div>

                {selected === "openai_compat" && (
                  <>
                    <Row label={t("settings.service")} id="set-service">
                      <select
                        id="set-service"
                        value={service}
                        onChange={(e) => {
                          const s = SERVICES.find((x) => x.id === e.target.value);
                          set(eng("base_url"), s?.url ?? "");
                        }}
                        className={INPUT}
                      >
                        {SERVICES.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                        <option value="custom">{t("settings.serviceCustom")}</option>
                      </select>
                    </Row>
                    {service === "custom" && (
                      <Row label={t("settings.baseUrl")} id="set-base_url">
                        <input
                          id="set-base_url"
                          value={url}
                          onChange={(e) => set(eng("base_url"), e.target.value.trim())}
                          placeholder="https://…/v1"
                          className={INPUT}
                        />
                      </Row>
                    )}
                    <Row label={t("settings.apiKey")} hint={t("settings.apiKeyHint")} id="set-api_key">
                      <div className="flex gap-1.5">
                        <input
                          id="set-api_key"
                          type={showKey ? "text" : "password"}
                          autoComplete="off"
                          spellCheck={false}
                          value={str(eng("api_key"))}
                          onChange={(e) => set(eng("api_key"), e.target.value.trim())}
                          className={INPUT}
                        />
                        <Button
                          size="icon"
                          variant="ghost"
                          className="h-8 w-8 shrink-0"
                          title={t(showKey ? "settings.hideKey" : "settings.showKey")}
                          onClick={() => setShowKey(!showKey)}
                        >
                          {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </Button>
                      </div>
                    </Row>
                  </>
                )}
                {selected === "cli_ai" && (
                  <Row label={t("settings.command")} hint={t("settings.commandHint")} id="set-command">
                    <input
                      id="set-command"
                      value={str(eng("command"))}
                      onChange={(e) => set(eng("command"), e.target.value.trim())}
                      className={INPUT}
                    />
                  </Row>
                )}
                <Row
                  label={t("settings.model")}
                  hint={selected === "cli_ai" ? t("settings.modelHint") : undefined}
                  id="set-model"
                >
                  <input
                    id="set-model"
                    value={str(eng("model"))}
                    onChange={(e) => set(eng("model"), e.target.value.trim())}
                    className={INPUT}
                  />
                </Row>

                <button
                  type="button"
                  onClick={() => setMore(!more)}
                  aria-expanded={more}
                  className="flex items-center gap-1 py-1.5 text-xs text-discord-muted hover:text-discord-text"
                >
                  <ChevronDown className={`h-3.5 w-3.5 transition-transform ${more ? "rotate-180" : ""}`} />{" "}
                  {t("settings.more")}
                </button>
                {more && (
                  <div className="grid grid-cols-2 gap-x-4">
                    <Row label={t("settings.timeout")} id="set-timeout_seconds">
                      <NumberInput
                        id="set-timeout_seconds"
                        value={num(eng("timeout_seconds"), 180)}
                        min={10}
                        max={1800}
                        onChange={(v) => set(eng("timeout_seconds"), v)}
                      />
                    </Row>
                    <Row label={t("settings.retries")} id="set-max_retries">
                      <NumberInput
                        id="set-max_retries"
                        value={num(eng("max_retries"), 3)}
                        min={0}
                        max={10}
                        onChange={(v) => set(eng("max_retries"), v)}
                      />
                    </Row>
                    {selected === "openai_compat" && (
                      <>
                        <Row label={t("settings.maxTokens")} id="set-max_tokens">
                          <NumberInput
                            id="set-max_tokens"
                            value={num(eng("max_tokens"), 4096)}
                            min={256}
                            max={200000}
                            step={256}
                            onChange={(v) => set(eng("max_tokens"), v)}
                          />
                        </Row>
                        <Row label={t("settings.temperature")} id="set-temperature">
                          <NumberInput
                            id="set-temperature"
                            value={num(eng("temperature"), 0.3)}
                            min={0}
                            max={2}
                            step={0.1}
                            onChange={(v) => set(eng("temperature"), v)}
                          />
                        </Row>
                      </>
                    )}
                  </div>
                )}

                <div className="flex items-start gap-2 py-1.5">
                  <Button
                    size="sm"
                    variant="secondary"
                    className="h-8 shrink-0"
                    disabled={testMut.isPending}
                    onClick={() => testMut.mutate(draft)}
                    data-testid="test-ai"
                  >
                    {testMut.isPending && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
                    {t("settings.test")}
                  </Button>
                  {(testMut.data || testMut.error) && (
                    <p
                      className="flex min-w-0 items-start gap-1 pt-1.5 text-xs text-discord-text"
                      data-testid="test-ai-result"
                    >
                      {testMut.data?.success ? (
                        <>
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-discord-green" />
                          {t("settings.testOk", { seconds: testMut.data.seconds })}
                        </>
                      ) : (
                        <>
                          <XCircle className="h-3.5 w-3.5 shrink-0 text-red-400" />
                          <span className="min-w-0 break-words" title={testMut.data?.error}>
                            {t("settings.testFailed", {
                              message: testMut.data?.kind
                                ? t(`settings.testKind.${testMut.data.kind}`)
                                : testMut.data?.error || (testMut.error as Error | null)?.message || "",
                            })}
                          </span>
                        </>
                      )}
                    </p>
                  )}
                </div>
              </Section>

              <Section title={t("settings.run")}>
                <Row label={t("settings.delay")} hint={t("settings.delayHint")} id="set-delay">
                  <NumberInput
                    id="set-delay"
                    value={num(["execution", "step_delay_ms"], 500) / 1000}
                    min={0}
                    max={60}
                    step={0.5}
                    onChange={(v) => set(["execution", "step_delay_ms"], Math.round(v * 1000))}
                  />
                </Row>
                <Row label={t("settings.stepTimeout")} hint={t("settings.stepTimeoutHint")} id="set-timeout">
                  <NumberInput
                    id="set-timeout"
                    value={num(["execution", "step_timeout_seconds"], 300) / 60}
                    min={0.5}
                    max={60}
                    step={0.5}
                    onChange={(v) => set(["execution", "step_timeout_seconds"], Math.round(v * 60))}
                  />
                </Row>
                <Row label={t("settings.image", { percent })} hint={t("settings.imageHint")} id="set-image">
                  <input
                    id="set-image"
                    type="range"
                    min={60}
                    max={99}
                    value={percent}
                    onChange={(e) => set(["execution", "image_confidence"], Number(e.target.value) / 100)}
                    className="w-full accent-indigo-500"
                  />
                </Row>
                <Toggle
                  id="set-fx"
                  label={t("settings.fx")}
                  hint={t("settings.fxHint")}
                  checked={get(["visual_feedback", "enabled"]) !== false}
                  onChange={(v) => set(["visual_feedback", "enabled"], v)}
                />
              </Section>

              <Section title={t("settings.export")}>
                <Row label={t("settings.exportDir")} hint={t("settings.exportDirHint")} id="set-dir">
                  <div className="flex gap-1.5">
                    <input id="set-dir" readOnly value={exportDir} placeholder={t("settings.exportAsk")} className={INPUT} />
                    <Button
                      size="sm"
                      variant="secondary"
                      className="h-8 shrink-0"
                      onClick={async () => {
                        const dir = await window.ohdo.pickDirectory();
                        if (dir) set(["output_project", "default_output_dir"], dir);
                      }}
                    >
                      {t("settings.choose")}
                    </Button>
                    {exportDir && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-8 shrink-0"
                        onClick={() => set(["output_project", "default_output_dir"], "")}
                      >
                        {t("settings.clear")}
                      </Button>
                    )}
                  </div>
                </Row>
                <Toggle
                  id="set-readme"
                  label={t("settings.readme")}
                  checked={get(["output_project", "auto_readme"]) !== false}
                  onChange={(v) => set(["output_project", "auto_readme"], v)}
                />
                <Toggle
                  id="set-bat"
                  label={t("settings.bat")}
                  hint={t("settings.batHint")}
                  checked={get(["output_project", "include_run_script"]) !== false}
                  onChange={(v) => set(["output_project", "include_run_script"], v)}
                />
              </Section>
            </>
          )}
        </div>

        <div className="flex items-center gap-2 border-t border-black/10 px-4 py-3">
          <Button variant="ghost" size="sm" onClick={reset} disabled={!draft}>
            {t("settings.reset")}
          </Button>
          <span className="flex-1" />
          <Button variant="ghost" onClick={close}>
            {t("common.cancel")}
          </Button>
          <Button
            onClick={save}
            disabled={!dirty || saveMut.isPending}
            data-testid="settings-save"
          >
            {saveMut.isPending && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
            {t("common.save")}
          </Button>
        </div>
      </div>
    </div>
  );
}
