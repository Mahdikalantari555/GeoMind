import { useEffect, useState } from "react";
import { FolderOpen, PlusCircle, X } from "lucide-react";
import { useStore } from "@/lib/store";
import { Button, Field, inputCls } from "@/components/ui";
import { Modal } from "@/components/Modal";
import { cn } from "@/utils/cn";
import { fetchWorkspaceSuggestions, type WorkspaceSuggestion } from "@/lib/api";

type Tab = "create" | "open";

/**
 * First-run workspace setup (change: add-studio-first-run-workspace).
 * Blocking while the gateway has no open workspace — Create-new needs only a
 * name (path defaults to the platform root); Open-existing accepts a workspace
 * path or a parent directory and lists suggestions from the gateway.
 */
export function FirstRunDialog() {
  const s = useStore();
  const [tab, setTab] = useState<Tab>("create");
  const [name, setName] = useState("");
  const [createPath, setCreatePath] = useState("");
  const [openPath, setOpenPath] = useState("");
  const [suggestions, setSuggestions] = useState<WorkspaceSuggestion[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!s.wizardOpen) return;
    fetchWorkspaceSuggestions().then((list) => {
      setSuggestions(list);
      if (list[0]) setOpenPath((cur) => cur || list[0].path);
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.wizardOpen]);

  if (!s.wizardOpen) return null;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      if (tab === "create") await s.createWorkspaceAction(name.trim(), createPath.trim());
      else await s.openWorkspaceAction(openPath.trim());
    } catch (e) {
      setError(String((e as Error)?.message ?? e));
    } finally {
      setBusy(false);
    }
  };

  const closeWs = async () => {
    setBusy(true);
    setError(null);
    try {
      await s.closeWorkspaceAction();
    } catch (e) {
      setError(String((e as Error)?.message ?? e));
    } finally {
      setBusy(false);
    }
  };

  const canClose = s.workspaceStatus === "open";

  return (
    <Modal
      open={s.wizardOpen}
      onClose={canClose ? () => s.setWizardOpen(false) : undefined}
      label={s.t("firstRunTitle")}
      dir={s.dir}
      className="w-full max-w-md rounded-xl border border-line bg-surface shadow-lg"
    >
        <div className="flex items-start justify-between gap-2 border-b border-line px-4 py-3">
          <div>
            <div className="text-[14px] font-semibold text-ink">{s.t("firstRunTitle")}</div>
            <div className="mt-0.5 text-[11.5px] text-muted">{s.t("firstRunSub")}</div>
          </div>
          {canClose && (
            <button
              type="button"
              onClick={() => s.setWizardOpen(false)}
              aria-label={s.t("closePanel")}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-muted hover:bg-canvas hover:text-ink focus-visible:outline-2 focus-visible:outline-brand"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="flex gap-1 px-4 pt-3">
          {([["create", "tabCreate", PlusCircle], ["open", "tabOpen", FolderOpen]] as const).map(([id, key, Icon]) => (
            <button
              key={id}
              onClick={() => { setTab(id); setError(null); }}
              className={cn("inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-md text-[12.5px] font-medium focus-visible:outline-2 focus-visible:outline-brand", tab === id ? "bg-brand-50 text-brand-700" : "text-muted hover:bg-canvas")}
            >
              <Icon className="h-3.5 w-3.5" /> {s.t(key)}
            </button>
          ))}
        </div>
        <div className="space-y-3 px-4 py-3">
          {tab === "create" ? (
            <>
              <Field label={s.t("wsName")}>
                <input value={name} onChange={(e) => setName(e.target.value)} placeholder="karkheh-2026" autoFocus
                  className={cn(inputCls, "font-mono")} dir="ltr" onKeyDown={(e) => e.key === "Enter" && name.trim() && void submit()} />
              </Field>
              <Field label={s.t("wsPathOptional")}>
                <input value={createPath} onChange={(e) => setCreatePath(e.target.value)} placeholder={s.t("wsPathHint")}
                  className={cn(inputCls, "font-mono")} dir={createPath ? "ltr" : s.dir} />
              </Field>
            </>
          ) : (
            <>
              <Field label={s.t("openWsPath")}>
                <input value={openPath} onChange={(e) => setOpenPath(e.target.value)} placeholder={s.t("wsOpenHint")}
                  className={cn(inputCls, "font-mono")} dir={openPath ? "ltr" : s.dir} onKeyDown={(e) => e.key === "Enter" && openPath.trim() && void submit()} />
              </Field>
              {suggestions.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[11px] text-muted">{s.t("wsSuggestions")}</div>
                  {suggestions.map((w) => (
                    <button key={w.path} onClick={() => setOpenPath(w.path)}
                      className="flex w-full items-center gap-1.5 rounded-md border border-line px-2 py-1.5 text-start font-mono text-[11.5px] text-ink hover:border-brand hover:bg-canvas focus-visible:outline-2 focus-visible:outline-brand" dir="ltr">
                      <FolderOpen className="h-3.5 w-3.5 shrink-0 text-muted" />
                      <span className="truncate">{w.name}</span>
                    </button>
                  ))}
                </div>
              )}
              {suggestions.length === 0 && <div className="text-[11px] text-muted">{s.t("wsNoSuggestions")}</div>}
            </>
          )}
          {error && <div className="rounded-md border border-bad/30 bg-bad-50 px-2.5 py-1.5 text-[11.5px] text-bad" role="alert">{error}</div>}
          <Button variant="primary" className="w-full" disabled={busy || (tab === "create" ? !name.trim() : !openPath.trim())} onClick={() => void submit()}>
            {busy ? "…" : s.t(tab === "create" ? "createWs" : "openWs")}
          </Button>
          {canClose && (
            <Button variant="danger" className="w-full" disabled={busy} onClick={() => void closeWs()}>
              {s.t("closeWorkspace")}
            </Button>
          )}
        </div>
    </Modal>
  );
}
