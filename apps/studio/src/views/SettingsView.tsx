import { useEffect, useState } from "react";
import { ChevronDown, Cpu, Download, FolderOpen, Languages, Monitor, Moon, RefreshCw, Save, Server, ShieldCheck, SlidersHorizontal, Sun } from "lucide-react";
import { ProviderPicker } from "@/components/ProviderPicker";
import { useStore } from "@/lib/store";
import {
  API_BASE,
  downloadModel,
  downloadVisionModel,
  gatewayConfigured,
  getDoctor,
  getEnvOverrides,
  isAdminRequiredError,
  listModels,
  setEnvOverrides,
  updateWorkspaceSettings,
} from "@/lib/api";
import type { DoctorCapabilities, EnvOverrides, ModelHubEntry, WorkspaceSettingsDto } from "@/lib/types";
import { Badge, Button, Card, Field, fmtBytes, inputCls, Mono, PageHeader, Toggle } from "@/components/ui";
import { cn } from "@/utils/cn";

const EMBEDDING_PROVIDERS: NonNullable<WorkspaceSettingsDto["embedding_provider"]>[] = [
  "onnx",
  "openai",
  "voyage",
  "custom",
  "hashing",
  "llama-cpp",
  "cloudflare",
];

const VECTOR_BACKENDS: NonNullable<WorkspaceSettingsDto["vector_backend"]>[] = [
  "lancedb",
  "local",
  "numpy",
  "qdrant",
  "sqlite-vec",
];

const PDF_PARSERS: NonNullable<WorkspaceSettingsDto["pdf_parser"]>[] = [
  "auto",
  "opendataloader",
  "pymupdf",
];

export function SettingsView() {
  const s = useStore();
  const st = s.settings;
  const u = s.updateSettings;

  // Explicit form draft synced from hydrated workspace settings.
  const [wsName, setWsName] = useState(st.workspaceName ?? "");
  const [wsLang, setWsLang] = useState<"en" | "fa">(st.workspaceLanguage ?? s.lang);
  const [offline, setOffline] = useState(Boolean(st.offline));
  const [grounding, setGrounding] = useState(st.groundingThreshold);
  const [classifier, setClassifier] = useState(st.classifierThreshold);
  const [embProvider, setEmbProvider] = useState<string>(st.embeddingProvider ?? "onnx");
  const [onnxModel, setOnnxModel] = useState(st.onnxModelName ?? "");
  const [stModel, setStModel] = useState(st.stModelName ?? "");
  const [batchSize, setBatchSize] = useState(String(st.batchSize ?? 32));
  const [threadCount, setThreadCount] = useState(String(st.threadCount ?? 4));
  const [contextWindow, setContextWindow] = useState(String(st.llmContextWindow ?? 128000));
  const [visionPath, setVisionPath] = useState(st.visionPath ?? "");
  const [vectorBackend, setVectorBackend] = useState<string>(st.vectorBackend ?? "sqlite-vec");
  const [pdfParser, setPdfParser] = useState<string>(st.pdfParser ?? "auto");

  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formMsg, setFormMsg] = useState<{ tone: "ok" | "bad" | "warn"; text: string } | null>(null);

  const [capabilities, setCapabilities] = useState<DoctorCapabilities | null>(null);
  const [models, setModels] = useState<ModelHubEntry[] | null>(null);
  const [scanning, setScanning] = useState(false);
  const [modelMsg, setModelMsg] = useState("");
  const [customRepo, setCustomRepo] = useState("");
  const [downloading, setDownloading] = useState<string | null>(null);

  const [envDraft, setEnvDraft] = useState<EnvOverrides>({
    HF_ENDPOINT: "",
    HF_HOME: "",
    GEOMEMORY_EMBEDDING_ROOT: "",
  });
  const [envMsg, setEnvMsg] = useState("");
  const [envBusy, setEnvBusy] = useState(false);

  useEffect(() => {
    setWsName(st.workspaceName ?? "");
    setWsLang(st.workspaceLanguage ?? s.lang);
    setOffline(Boolean(st.offline));
    setGrounding(st.groundingThreshold);
    setClassifier(st.classifierThreshold);
    setEmbProvider(st.embeddingProvider ?? "onnx");
    setOnnxModel(st.onnxModelName ?? "");
    setStModel(st.stModelName ?? "");
    if (st.batchSize !== undefined) setBatchSize(String(st.batchSize));
    if (st.threadCount !== undefined) setThreadCount(String(st.threadCount));
    if (st.llmContextWindow !== undefined) setContextWindow(String(st.llmContextWindow));
    setVisionPath(st.visionPath ?? "");
    if (st.vectorBackend) setVectorBackend(st.vectorBackend);
    if (st.pdfParser) setPdfParser(st.pdfParser);
  }, [
    st.workspaceName,
    st.workspaceLanguage,
    st.offline,
    st.groundingThreshold,
    st.classifierThreshold,
    st.embeddingProvider,
    st.onnxModelName,
    st.stModelName,
    st.batchSize,
    st.threadCount,
    st.llmContextWindow,
    st.visionPath,
    st.vectorBackend,
    st.pdfParser,
    s.lang,
  ]);

  useEffect(() => {
    if (!s.online) {
      setCapabilities(null);
      return;
    }
    const ctrl = new AbortController();
    void getDoctor(ctrl.signal)
      .then((d) => {
        if (!ctrl.signal.aborted && d.capabilities) setCapabilities(d.capabilities);
      })
      .catch(() => { /* capabilities remain unknown */ });
    void getEnvOverrides(ctrl.signal)
      .then((env) => {
        if (!ctrl.signal.aborted) {
          setEnvDraft({
            HF_ENDPOINT: env.HF_ENDPOINT ?? "",
            HF_HOME: env.HF_HOME ?? "",
            GEOMEMORY_EMBEDDING_ROOT: env.GEOMEMORY_EMBEDDING_ROOT ?? "",
          });
        }
      })
      .catch(() => { /* admin-gated or offline */ });
    return () => ctrl.abort();
  }, [s.online, s.workspaceStatus]);

  const formatError = (err: unknown) =>
    isAdminRequiredError(err) ? s.t("adminTokenRequired") : err instanceof Error ? err.message : String(err);

  const embChanged =
    (st.embeddingProvider && embProvider !== st.embeddingProvider) ||
    (st.onnxModelName !== undefined && onnxModel !== (st.onnxModelName ?? "")) ||
    (st.stModelName !== undefined && stModel !== (st.stModelName ?? ""));

  const validateBounds = (): { bs: number; tc: number; cw: number } | null => {
    const bs = Number(batchSize);
    const tc = Number(threadCount);
    const cw = Number(contextWindow);
    if (!Number.isInteger(bs) || bs < 1 || bs > 1024) return null;
    if (!Number.isInteger(tc) || tc < 1 || tc > 128) return null;
    if (!Number.isInteger(cw) || cw < 1024 || cw > 2_000_000) return null;
    if (!Number.isFinite(grounding) || grounding < 0 || grounding > 1) return null;
    if (!Number.isFinite(classifier) || classifier < 0 || classifier > 1) return null;
    return { bs, tc, cw };
  };

  const handleSave = async () => {
    setFormMsg(null);
    const bounds = validateBounds();
    if (!bounds) {
      setFormMsg({ tone: "bad", text: s.t("settingsValidationError") });
      return;
    }
    u({ groundingThreshold: grounding, classifierThreshold: classifier });
    if (!s.online || s.workspaceStatus !== "open") {
      setFormMsg({ tone: "ok", text: s.t("settingsSaved") });
      return;
    }
    setSaving(true);
    try {
      const patch: Partial<WorkspaceSettingsDto> = {
        name: wsName.trim() || undefined,
        language: wsLang,
        offline,
        grounding_threshold: grounding,
        classifier_threshold: classifier,
        embedding_provider: embProvider as WorkspaceSettingsDto["embedding_provider"],
        onnx_model_name: onnxModel.trim() || undefined,
        st_model_name: stModel.trim() || undefined,
        batch_size: bounds.bs,
        thread_count: bounds.tc,
        llm_context_window: bounds.cw,
        vision_path: visionPath.trim() || undefined,
        vector_backend: vectorBackend as WorkspaceSettingsDto["vector_backend"],
        pdf_parser: pdfParser as WorkspaceSettingsDto["pdf_parser"],
      };
      await updateWorkspaceSettings(patch);
      s.setLang(wsLang);
      await Promise.all([s.refreshWorkspace(), s.refreshLive()]);
      setFormMsg({ tone: "ok", text: s.t("settingsSaved") });
      s.toast(s.t("settingsSaved"), "ok");
    } catch (err) {
      const text = formatError(err);
      setFormMsg({ tone: "bad", text });
      s.toast(text, "bad");
    } finally {
      setSaving(false);
    }
  };

  const scanModels = async () => {
    setScanning(true);
    setModelMsg("");
    try {
      setModels(await listModels());
    } catch (err) {
      setModelMsg(formatError(err));
    } finally {
      setScanning(false);
    }
  };

  const triggerDownload = async (modelName: string, backend: string) => {
    if (offline) {
      setModelMsg(s.t("settingsDownloadBlockedOffline"));
      return;
    }
    setDownloading(modelName);
    setModelMsg("");
    try {
      const res = await downloadModel(modelName, backend);
      if ("status" in res && res.status === "already_downloaded") {
        setModelMsg(`${s.t("settingsAlreadyDownloaded")}: ${res.id}`);
      } else if ("job_id" in res) {
        s.startJob(
          {
            id: res.job_id,
            kind: "download",
            title: `Model ${res.model_name}`,
            steps: [{ label: res.backend, done: false }],
          },
          { onDone: () => void scanModels() },
        );
        setModelMsg(`${s.t("settingsModelQueued")}: ${res.job_id}`);
      }
    } catch (err) {
      setModelMsg(formatError(err));
    } finally {
      setDownloading(null);
    }
  };

  const triggerVisionDownload = async () => {
    if (offline) {
      setFormMsg({ tone: "warn", text: s.t("settingsDownloadBlockedOffline") });
      return;
    }
    setDownloading("olmoearth");
    setFormMsg(null);
    try {
      const res = await downloadVisionModel();
      s.startJob(
        {
          id: res.job_id,
          kind: "download",
          title: s.t("settingsVisionModel"),
          steps: [{ label: "vision", done: false }],
        },
        { onDone: () => void s.refreshWorkspace() },
      );
      setFormMsg({ tone: "ok", text: `${s.t("settingsModelQueued")}: ${res.job_id}` });
    } catch (err) {
      setFormMsg({ tone: "bad", text: formatError(err) });
    } finally {
      setDownloading(null);
    }
  };

  const saveEnv = async () => {
    setEnvBusy(true);
    setEnvMsg("");
    try {
      await setEnvOverrides(envDraft);
      setEnvMsg(s.t("settingsEnvSaved"));
    } catch (err) {
      setEnvMsg(formatError(err));
    } finally {
      setEnvBusy(false);
    }
  };

  const useStField = st.embeddingBackend === "sentence-transformers";
  const capLabel = (installed: boolean | undefined, base: string) =>
    installed === false ? `${base} (${s.t("settingsNotInstalled")})` : base;

  return (
    <div className="scroll-thin h-full overflow-y-auto p-5">
      <PageHeader
        title={s.t("settings")}
        subtitle={`${s.t("privacy")}: ${s.settings.llmUrl || "—"} (${s.settings.llmModel || "—"})`}
        actions={
          <Button variant="primary" disabled={saving} onClick={() => void handleSave()}>
            <Save className="h-3.5 w-3.5" /> {s.t("settingsSave")}
          </Button>
        }
      />

      {formMsg && (
        <div
          role={formMsg.tone === "bad" ? "alert" : "status"}
          className={cn(
            "mb-4 max-w-5xl rounded-md border px-3 py-2 text-[12.5px]",
            formMsg.tone === "ok" && "border-ok/30 bg-ok-50 text-ok",
            formMsg.tone === "warn" && "border-warn/30 bg-warn-50 text-warn",
            formMsg.tone === "bad" && "border-bad/30 bg-bad-50 text-bad",
          )}
        >
          {formMsg.text}
        </div>
      )}

      <div className="grid max-w-5xl gap-4 lg:grid-cols-2">
        {/* Workspace */}
        <Card title={<span className="flex items-center gap-2"><FolderOpen className="h-3.5 w-3.5" /> {s.t("settingsWorkspace")}</span>}>
          <div className="space-y-3 p-3">
            <Field label={s.t("workspaceRoot")}>
              <Mono className="break-all text-ink">{s.online ? s.workspace || "—" : s.t("unavailable")}</Mono>
            </Field>
            <Field label={s.t("settingsName")}>
              <input
                className={inputCls}
                value={wsName}
                disabled={!s.online || s.workspaceStatus !== "open"}
                onChange={(e) => setWsName(e.target.value)}
              />
            </Field>
            <Field label={s.t("language")}>
              <select
                className={inputCls}
                value={wsLang}
                onChange={(e) => setWsLang(e.target.value === "fa" ? "fa" : "en")}
              >
                <option value="en">English (LTR)</option>
                <option value="fa">فارسی (RTL)</option>
              </select>
            </Field>
            <Field as="group" label={s.t("settingsOfflineMode")} hint={s.t("settingsOfflineHint")}>
              <Toggle
                checked={offline}
                disabled={!s.online || s.workspaceStatus !== "open"}
                onChange={setOffline}
                label={offline ? s.t("offline") : s.t("connected")}
              />
            </Field>
            {s.workspaceStatus === "open" && s.online && (
              <Button variant="danger" size="sm" onClick={() => void s.closeWorkspaceAction()}>
                {s.t("closeWorkspace")}
              </Button>
            )}
          </div>
        </Card>

        {/* LLM & Providers */}
        <Card title={<span className="flex items-center gap-2"><Server className="h-3.5 w-3.5" /> {s.t("llm")}</span>}>
          <div className="space-y-3 p-3">
            <ProviderPicker />
            <Field label={s.t("groundingThreshold")} hint={s.t("groundingHint")}>
              <div className="flex items-center gap-3">
                <input
                  type="range"
                  aria-label={s.t("groundingThreshold")}
                  min={0}
                  max={1}
                  step={0.01}
                  value={grounding}
                  onChange={(e) => setGrounding(+e.target.value)}
                  className="flex-1"
                  dir="ltr"
                />
                <Mono className="w-10 text-end">{grounding.toFixed(2)}</Mono>
              </div>
            </Field>
            <Field label={s.t("classifierConfidence")}>
              <div className="flex items-center gap-3">
                <input
                  type="range"
                  aria-label={s.t("classifierConfidence")}
                  min={0}
                  max={1}
                  step={0.01}
                  value={classifier}
                  onChange={(e) => setClassifier(+e.target.value)}
                  className="flex-1"
                  dir="ltr"
                />
                <Mono className="w-10 text-end">{classifier.toFixed(2)}</Mono>
              </div>
            </Field>
          </div>
        </Card>

        {/* Embeddings & Index */}
        <Card
          title={<span className="flex items-center gap-2"><Cpu className="h-3.5 w-3.5" /> {s.t("settingsEmbeddings")}</span>}
          actions={
            <Button size="sm" disabled={!s.online || scanning} onClick={() => void scanModels()}>
              <RefreshCw className={cn("h-3.5 w-3.5", scanning && "animate-spin")} /> {s.t("settingsScanModels")}
            </Button>
          }
          className="lg:col-span-2"
        >
          <div className="space-y-3 p-3">
            <div className="grid gap-3 md:grid-cols-3">
              <Field label={s.t("settingsEmbeddingProvider")}>
                <select
                  className={inputCls}
                  value={embProvider}
                  onChange={(e) => setEmbProvider(e.target.value)}
                >
                  {EMBEDDING_PROVIDERS.map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </select>
              </Field>
              <Field label={`${s.t("settingsModelName")} (${useStField ? "sentence-transformers" : "onnx"})`}>
                <input
                  className={cn(inputCls, "font-mono")}
                  dir="ltr"
                  value={useStField ? stModel : onnxModel}
                  onChange={(e) => (useStField ? setStModel(e.target.value) : setOnnxModel(e.target.value))}
                  placeholder={useStField ? "BAAI/bge-m3" : "Xenova/all-MiniLM-L6-v2"}
                />
              </Field>
              <Field label={s.t("settingsActiveSpace")}>
                <div className="flex h-8 items-center rounded-md border border-line bg-canvas px-2.5">
                  <Mono className="truncate text-ink">{s.indexManifest?.spaceId || "—"}</Mono>
                </div>
              </Field>
            </div>

            <div className={cn("rounded-md border px-2.5 py-2 text-[11.5px]", embChanged ? "border-warn/40 bg-warn-50 text-warn" : "border-line bg-canvas text-muted")}>
              {s.t("settingsReindexWarning")}
            </div>

            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-60 flex-1">
                <Field label={s.t("settingsCustomHfRepo")}>
                  <input
                    className={cn(inputCls, "font-mono")}
                    dir="ltr"
                    value={customRepo}
                    onChange={(e) => setCustomRepo(e.target.value)}
                    placeholder="Xenova/all-MiniLM-L6-v2"
                  />
                </Field>
              </div>
              <Button
                disabled={!s.online || offline || !customRepo.trim() || downloading !== null}
                onClick={() => void triggerDownload(customRepo.trim(), useStField ? "st" : "onnx")}
              >
                <Download className="h-3.5 w-3.5" /> {s.t("settingsCustomDownload")}
              </Button>
            </div>

            {offline && <p className="text-[11.5px] text-warn">{s.t("settingsDownloadBlockedOffline")}</p>}
            {modelMsg && <p role="status" className="text-[12px] text-muted">{modelMsg}</p>}

            {models && (
              models.length === 0 ? (
                <p className="text-[12px] text-muted">{s.t("settingsNoHubModels")}</p>
              ) : (
                <ul className="divide-y divide-line rounded-md border border-line">
                  {models.map((m) => (
                    <li key={m.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-[12px]">
                      <Mono className="font-medium text-ink">{m.name}</Mono>
                      <Badge tone="neutral">{m.backend}</Badge>
                      <Mono className="text-muted">{fmtBytes(m.size_bytes)}</Mono>
                      <Badge tone={m.downloaded ? "ok" : "warn"}>
                        {s.t(m.downloaded ? "settingsDownloaded" : "settingsNotDownloaded")}
                      </Badge>
                      {!m.downloaded && (
                        <Button
                          size="sm"
                          className="ms-auto"
                          disabled={offline || downloading !== null}
                          onClick={() => void triggerDownload(m.name, m.backend)}
                        >
                          <Download className="h-3.5 w-3.5" /> {s.t("download")}
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )
            )}
          </div>
        </Card>

        {/* Appearance */}
        <Card title={<span className="flex items-center gap-2"><Languages className="h-3.5 w-3.5" /> {s.t("settingsAppearance")}</span>}>
          <div className="space-y-3 p-3">
            <Field as="group" label={s.t("theme")}>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant={s.theme === "system" ? "primary" : "secondary"}
                  aria-pressed={s.theme === "system"}
                  onClick={() => s.setTheme("system")}
                >
                  <Monitor className="h-3.5 w-3.5" />
                  {s.t("themeSystem")}
                  {s.theme === "system" && ` (${s.t(s.resolvedTheme === "dark" ? "themeCurrentlyDark" : "themeCurrentlyLight")})`}
                </Button>
                <Button
                  variant={s.theme === "light" ? "primary" : "secondary"}
                  aria-pressed={s.theme === "light"}
                  onClick={() => s.setTheme("light")}
                >
                  <Sun className="h-3.5 w-3.5" /> {s.t("themeLight")}
                </Button>
                <Button
                  variant={s.theme === "dark" ? "primary" : "secondary"}
                  aria-pressed={s.theme === "dark"}
                  onClick={() => s.setTheme("dark")}
                >
                  <Moon className="h-3.5 w-3.5" /> {s.t("themeDark")}
                </Button>
              </div>
            </Field>
            <Field as="group" label={s.t("language")}>
              <div className="flex gap-2">
                <Button variant={s.lang === "en" ? "primary" : "secondary"} onClick={() => s.setLang("en")}>English (LTR)</Button>
                <Button variant={s.lang === "fa" ? "primary" : "secondary"} onClick={() => s.setLang("fa")}>فارسی (RTL)</Button>
              </div>
            </Field>
            <Field as="group" label={s.t("density")}>
              <div className="flex gap-2">
                <Button variant={st.density === "compact" ? "primary" : "secondary"} onClick={() => u({ density: "compact" })}>{s.t("compact")}</Button>
                <Button variant={st.density === "comfortable" ? "primary" : "secondary"} onClick={() => u({ density: "comfortable" })}>{s.t("comfortable")}</Button>
              </div>
            </Field>
            <p className="text-[11.5px] text-muted">
              {s.t("epsg")} {s.fmt.date(Date.now(), { dateStyle: "medium" })}
            </p>
          </div>
        </Card>

        {/* Gateway */}
        <Card title={<span className="flex items-center gap-2"><ShieldCheck className="h-3.5 w-3.5" /> {s.t("gateway")}</span>}>
          <div className="space-y-2 p-3 text-[12.5px]">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-muted">VITE_GEOMIND_API</span>
              <Mono>{API_BASE || "Same origin /api/v1"}</Mono>
              <Badge tone={s.online ? "ok" : gatewayConfigured ? "bad" : "warn"} className="ms-auto">
                {s.online ? s.t("connected") : gatewayConfigured ? s.t("unreachable") : s.t("offlineSample")}
              </Badge>
            </div>
            <p className="text-muted">{s.t("gatewayExplain")}</p>
            <p className="rounded-md border border-line bg-canvas px-2.5 py-2 text-[11.5px] text-muted">
              {s.t("settingsPersistSecretsDisabled")}
            </p>
          </div>
        </Card>

        {/* Advanced (collapsible) */}
        <Card
          className="lg:col-span-2"
          title={
            <button
              type="button"
              onClick={() => setAdvancedOpen((o) => !o)}
              aria-expanded={advancedOpen}
              className="flex w-full items-center gap-2 text-start focus-visible:outline-2 focus-visible:outline-brand"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>{s.t("settingsAdvanced")}</span>
              <ChevronDown className={cn("ms-auto h-4 w-4 text-muted transition-transform", !advancedOpen && "-rotate-90 rtl:rotate-90")} />
            </button>
          }
        >
          {advancedOpen && (
            <div className="space-y-4 p-3">
              <div className="grid gap-3 md:grid-cols-3">
                <Field label={s.t("settingsBatchSize")} hint="1–1024">
                  <input
                    type="number"
                    min={1}
                    max={1024}
                    className={cn(inputCls, "font-mono")}
                    dir="ltr"
                    value={batchSize}
                    onChange={(e) => setBatchSize(e.target.value)}
                  />
                </Field>
                <Field label={s.t("settingsThreadCount")} hint="1–128">
                  <input
                    type="number"
                    min={1}
                    max={128}
                    className={cn(inputCls, "font-mono")}
                    dir="ltr"
                    value={threadCount}
                    onChange={(e) => setThreadCount(e.target.value)}
                  />
                </Field>
                <Field label={s.t("settingsContextWindow")} hint="1024–2000000">
                  <input
                    type="number"
                    min={1024}
                    max={2000000}
                    className={cn(inputCls, "font-mono")}
                    dir="ltr"
                    value={contextWindow}
                    onChange={(e) => setContextWindow(e.target.value)}
                  />
                </Field>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <Field label={s.t("settingsVectorBackend")}>
                  <select
                    className={inputCls}
                    value={vectorBackend}
                    onChange={(e) => setVectorBackend(e.target.value)}
                  >
                    {VECTOR_BACKENDS.map((vb) => {
                      const disabled =
                        (vb === "qdrant" && capabilities?.qdrant_installed === false) ||
                        (vb === "lancedb" && capabilities?.lancedb_installed === false) ||
                        (vb === "sqlite-vec" && capabilities?.sqlite_vec_installed === false);
                      return (
                        <option key={vb} value={vb} disabled={disabled && vb !== vectorBackend}>
                          {capLabel(
                            vb === "qdrant" ? capabilities?.qdrant_installed
                            : vb === "lancedb" ? capabilities?.lancedb_installed
                            : vb === "sqlite-vec" ? capabilities?.sqlite_vec_installed
                            : true,
                            vb,
                          )}
                        </option>
                      );
                    })}
                  </select>
                </Field>
                <Field label={s.t("settingsPdfParser")}>
                  <select
                    className={inputCls}
                    value={pdfParser}
                    onChange={(e) => setPdfParser(e.target.value)}
                  >
                    {PDF_PARSERS.map((pp) => {
                      const installed = pp === "opendataloader" ? capabilities?.opendataloader_installed : true;
                      return (
                        <option key={pp} value={pp} disabled={installed === false && pp !== pdfParser}>
                          {capLabel(installed, pp)}
                        </option>
                      );
                    })}
                  </select>
                </Field>
              </div>

              <div className="flex flex-wrap items-end gap-2">
                <div className="min-w-60 flex-1">
                  <Field
                    label={capLabel(capabilities?.vision_installed, s.t("settingsVisionModel"))}
                    hint={visionPath ? s.t("settingsVisionReady") : undefined}
                  >
                    <input
                      className={cn(inputCls, "font-mono")}
                      dir="ltr"
                      disabled={capabilities?.vision_installed === false}
                      value={visionPath}
                      onChange={(e) => setVisionPath(e.target.value)}
                      placeholder="/models/olmoearth"
                    />
                  </Field>
                </div>
                <Button
                  disabled={!s.online || offline || capabilities?.vision_installed === false || downloading !== null}
                  onClick={() => void triggerVisionDownload()}
                >
                  <Download className="h-3.5 w-3.5" /> {s.t("settingsDownloadVision")}
                </Button>
              </div>

              <div className="space-y-2 border-t border-line pt-3">
                <p className="text-[11.5px] text-muted">{s.t("settingsEnvOverridesHint")}</p>
                <div className="grid gap-3 md:grid-cols-3">
                  <Field label="HF_ENDPOINT">
                    <input
                      className={cn(inputCls, "font-mono")}
                      dir="ltr"
                      value={envDraft.HF_ENDPOINT ?? ""}
                      onChange={(e) => setEnvDraft((cur) => ({ ...cur, HF_ENDPOINT: e.target.value }))}
                      placeholder="https://huggingface.co"
                    />
                  </Field>
                  <Field label="HF_HOME">
                    <input
                      className={cn(inputCls, "font-mono")}
                      dir="ltr"
                      value={envDraft.HF_HOME ?? ""}
                      onChange={(e) => setEnvDraft((cur) => ({ ...cur, HF_HOME: e.target.value }))}
                    />
                  </Field>
                  <Field label="GEOMEMORY_EMBEDDING_ROOT">
                    <input
                      className={cn(inputCls, "font-mono")}
                      dir="ltr"
                      value={envDraft.GEOMEMORY_EMBEDDING_ROOT ?? ""}
                      onChange={(e) => setEnvDraft((cur) => ({ ...cur, GEOMEMORY_EMBEDDING_ROOT: e.target.value }))}
                    />
                  </Field>
                </div>
                <div className="flex items-center gap-2">
                  <Button size="sm" disabled={!s.online || envBusy} onClick={() => void saveEnv()}>
                    {s.t("settingsSaveEnv")}
                  </Button>
                  {envMsg && <span role="status" className="text-[12px] text-muted">{envMsg}</span>}
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
