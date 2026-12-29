import { useCallback, useEffect, useRef, useState } from "react";
import {
  connectProvider,
  discoverModels,
  isAdminRequiredError,
  listProviders,
  registerProvider,
  updateWorkspaceSettings,
} from "@/lib/api";
import { useStore } from "@/lib/store";
import type { Provider } from "@/lib/types";
import { Badge, Button, inputCls, Mono } from "./ui";

type Saved = Record<string, string[]>;
const storage = "gm.provider-library.v1";

export function ProviderPicker() {
  const s = useStore();
  const [catalog, setCatalog] = useState<Provider[]>([]);
  const [name, select] = useState("");
  const [models, setModels] = useState<string[] | null>(null);
  const [filter, setFilter] = useState("");
  const [customBase, setCustomBase] = useState("");
  const [customName, setCustomName] = useState("");
  const [registerWizard, setRegisterWizard] = useState(false);
  const [connectWizard, setConnectWizard] = useState(false);
  // The API key is session state only: never written to localStorage, logs or
  // the workspace. It is sent once, in the settings PUT body.
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const discoverAbortRef = useRef<AbortController | null>(null);
  useEffect(() => () => discoverAbortRef.current?.abort(), []);
  const [saved, save] = useState<Saved>(() => {
    try {
      const raw: unknown = JSON.parse(localStorage.getItem(storage) || "{}");
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
      return Object.fromEntries(
        Object.entries(raw).filter(
          ([, ids]) => Array.isArray(ids) && ids.every((id) => typeof id === "string"),
        ),
      );
    } catch {
      return {};
    }
  });

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    try {
      const list = await listProviders(signal);
      if (!Array.isArray(list)) throw new Error("Invalid provider catalog");
      setCatalog(list);
      select((current) => (list.some((p) => p.name === current) ? current : (list[0]?.name ?? "")));
      setModels(null);
    } catch (error) {
      if ((error as Error).name !== "AbortError") setMessage(String(error));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const provider = catalog.find((p) => p.name === name);
  const selected = provider ? (saved[provider.base] ?? []) : [];

  const formatErr = (error: unknown) => {
    if (isAdminRequiredError(error)) return s.t("adminTokenRequired");
    return error instanceof Error ? error.message : String(error);
  };

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await action();
    } catch (error) {
      if ((error as Error)?.name !== "AbortError") setMessage(formatErr(error));
    } finally {
      setBusy(false);
    }
  }

  function rememberModel(id: string, checked: boolean) {
    if (!provider) return;
    const next = {
      ...saved,
      [provider.base]: checked ? [...selected, id] : selected.filter((m) => m !== id),
    };
    try {
      localStorage.setItem(storage, JSON.stringify(next));
      save(next);
    } catch {
      setMessage(s.t("providerStorageUnavailable"));
    }
  }

  function applyModel(id: string) {
    if (!provider) return;
    void run(async () => {
      const patch: Record<string, unknown> = {
        llm_provider: "custom",
        llm_model_id: id,
        llm_api_base_url: provider.base,
        llm_api_key_env: provider.keyEnv,
      };
      // A key typed here is passed once and then cleared. Never persisted.
      if (apiKey.trim()) patch.llm_api_key = apiKey.trim();
      await updateWorkspaceSettings(patch);
      setApiKey("");
      s.updateSettings({ llmUrl: provider.base, llmModel: id });
      setMessage(s.t("providerApplied"));
      await Promise.all([s.refreshWorkspace(), s.refreshLive()]);
    });
  }

  return (
    <fieldset disabled={busy} className="space-y-3 border-b border-line pb-3">
      {(s.settings.llmModel || s.settings.llmUrl) && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-canvas px-2.5 py-2 text-[12px]">
          <Badge tone="brand">{s.t("providerActiveModel")}</Badge>
          <Mono className="font-medium text-ink">{s.settings.llmModel || "—"}</Mono>
          {s.settings.llmUrl && <Mono className="truncate text-muted">{s.settings.llmUrl}</Mono>}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        <Button
          onClick={() => {
            setRegisterWizard((v) => !v);
            setConnectWizard(false);
            setMessage("");
          }}
        >
          {s.t("providerAdd")}
        </Button>
        <Button
          onClick={() => {
            setConnectWizard((v) => !v);
            setRegisterWizard(false);
            setMessage("");
          }}
        >
          {s.t("providerCustom")}
        </Button>
      </div>

      {registerWizard && (
        <div className="space-y-2 rounded-md border border-line bg-canvas/50 p-2.5">
          <div className="text-[12px] font-medium text-ink">{s.t("providerRegisterHint")}</div>
          <label className="block text-[12px]">
            {s.t("providerName")}
            <input
              className={inputCls}
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              placeholder="Acme Research"
            />
          </label>
          <label className="block text-[12px]">
            {s.t("providerBase")}
            <input
              type="url"
              dir="ltr"
              className={inputCls}
              value={customBase}
              onChange={(e) => setCustomBase(e.target.value)}
              placeholder="https://provider.example/v1"
            />
          </label>
          <Button
            disabled={!customName.trim() || !customBase.trim()}
            onClick={() =>
              run(async () => {
                const entry = await registerProvider(customName.trim(), customBase.trim());
                setCatalog((prev) => [...prev.filter((p) => p.name !== entry.name), entry]);
                select(entry.name);
                setModels(null);
                setFilter("");
                setRegisterWizard(false);
                setCustomName("");
                setCustomBase("");
                setMessage(s.t("providerRegistered"));
              })
            }
          >
            {s.t("providerRegister")}
          </Button>
        </div>
      )}

      {connectWizard && (
        <div className="space-y-2 rounded-md border border-line bg-canvas/50 p-2.5">
          <div className="text-[12px] font-medium text-ink">{s.t("providerConnectDetail")}</div>
          <label className="block text-[12px]">
            {s.t("providerConnectHint")}
            <input
              type="url"
              dir="ltr"
              className={inputCls}
              value={customBase}
              onChange={(e) => setCustomBase(e.target.value)}
              placeholder="https://provider.example/v1"
            />
          </label>
          <Button
            disabled={!customBase.trim()}
            onClick={() =>
              run(async () => {
                const entry = await connectProvider(customBase.trim());
                setCatalog((prev) => [...prev.filter((p) => p.name !== entry.name), entry]);
                select(entry.name);
                setModels(null);
                setFilter("");
                setConnectWizard(false);
                setCustomBase("");
              })
            }
          >
            {s.t("providerConnect")}
          </Button>
        </div>
      )}

      {loading && <p role="status">{s.t("providerLoading")}</p>}
      {!loading && catalog.length === 0 && <p>{s.t("providerEmpty")}</p>}

      {provider && (
        <>
          <select
            aria-label={s.t("providerSelect")}
            className={inputCls}
            value={name}
            onChange={(e) => {
              select(e.target.value);
              setFilter("");
              setModels(null);
              setMessage("");
              setApiKey("");
            }}
          >
            {catalog.map((p) => (
              <option key={p.name} value={p.name}>
                {p.name}
              </option>
            ))}
          </select>
          <small dir="ltr" className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-muted">
            <Mono>{provider.base}</Mono>
            <Mono>{provider.keyEnv}</Mono>
            <Badge tone={provider.configured ? "ok" : "warn"}>
              {provider.configured ? s.t("providerConfigured") : s.t("providerKeyMissing")}
            </Badge>
          </small>
          <label className="block text-[12px]">
            {s.t("providerKeyLabel")}
            <input
              type="password"
              autoComplete="off"
              className={inputCls}
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
            />
          </label>
          <Button
            onClick={() =>
              run(async () => {
                discoverAbortRef.current?.abort();
                const controller = new AbortController();
                discoverAbortRef.current = controller;
                // Pass the session key so discovery works before the model is
                // applied; it is never persisted by the browser or the gateway.
                const list = await discoverModels(provider.name, controller.signal, apiKey);
                if (!controller.signal.aborted) setModels(list);
              })
            }
          >
            {s.t("providerFetchModels")}
          </Button>
          {models?.length === 0 && <p>{s.t("providerNoModels")}</p>}
          {models && models.length > 0 && (
            <input
              className={inputCls}
              aria-label={s.t("providerFilterModels")}
              placeholder={s.t("providerFilterModels")}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          )}
          <div className="max-h-40 overflow-auto">
            {models
              ?.filter((id) => id.toLowerCase().includes(filter.trim().toLowerCase()))
              .map((id) => (
                <label key={id} className="flex gap-2">
                  <input
                    type="checkbox"
                    checked={selected.includes(id)}
                    onChange={(e) => rememberModel(id, e.target.checked)}
                  />
                  <span dir="ltr">{id}</span>
                </label>
              ))}
          </div>
          {selected
            .filter((id) => models && !models.includes(id))
            .map((id) => (
              <Button key={id} onClick={() => rememberModel(id, false)}>
                {s.t("providerRemoveUnavailable")}: {id}
              </Button>
            ))}
          {selected
            .filter((id) => models?.includes(id))
            .map((id) => (
              <Button key={id} onClick={() => applyModel(id)}>
                {s.t("providerUse")}: {id}
              </Button>
            ))}
        </>
      )}
      <p role="status" dir="auto">{busy ? s.t("providerConnecting") : message}</p>
    </fieldset>
  );
}
