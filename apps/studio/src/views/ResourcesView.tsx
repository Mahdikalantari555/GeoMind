import { useEffect, useRef, useState } from "react";
import { Archive, Database, FileText, Image as ImageIcon, Map as MapIcon, Plus, RotateCcw, ShieldAlert, Table2, Trash2, UploadCloud } from "lucide-react";
import { useStore } from "@/lib/store";
import {
  archiveCollection,
  buildIndex,
  createCollection,
  isAdminRequiredError,
  isDemo,
  listUploadCollections,
  rebuildIndex,
  type UploadCollection,
} from "@/lib/api";
import { Modal } from "@/components/Modal";
import { Badge, Button, Card, Field, fmtBytes, inputCls, Mono, PageHeader, Progress, StatusBadge } from "@/components/ui";
import type { Asset, Collection } from "@/lib/types";
import { cn } from "@/utils/cn";

const typeIcon: Record<Asset["type"], typeof FileText> = { pdf: FileText, tif: ImageIcon, geojson: MapIcon, csv: Table2, txt: FileText };
const modalityTone: Record<Asset["modality"], "info" | "brand" | "warn" | "ok"> = { text: "info", vision: "brand", vector: "warn", table: "ok" };

const ACCEPTED_EXT = /\.(txt|pdf|tiff?|geojson|csv)$/i;

/** Split dropped files into accepted + rejected (per-file error reason). */
export function splitFiles(files: File[]): { accepted: File[]; rejected: { name: string; reason: string }[] } {
  const accepted: File[] = [];
  const rejected: { name: string; reason: string }[] = [];
  for (const f of files) {
    if (ACCEPTED_EXT.test(f.name)) accepted.push(f);
    else rejected.push({ name: f.name, reason: `unsupported extension — accepted: .txt, .pdf, .tif/.tiff, .geojson, .csv` });
  }
  return { accepted, rejected };
}

export function ResourcesView() {
  const s = useStore();
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const [del, setDel] = useState<Asset | null>(null);
  const [confirm, setConfirm] = useState("");
  const [rejected, setRejected] = useState<{ name: string; reason: string }[]>([]);
  const [collections, setCollections] = useState<UploadCollection[]>([]);
  const [collectionId, setCollectionId] = useState("");
  const [collectionError, setCollectionError] = useState("");
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);

  const [newColName, setNewColName] = useState("");
  const [newColDesc, setNewColDesc] = useState("");
  const [colBusy, setColBusy] = useState(false);
  const [archiveTarget, setArchiveTarget] = useState<Collection | null>(null);
  const [indexBusy, setIndexBusy] = useState(false);
  const [indexMsg, setIndexMsg] = useState("");

  const demo = !s.online && isDemo();
  const canUpload = demo || (s.online && !loading && collections.some((c) => c.id === collectionId));
  const failedJobs = s.jobs.filter((j) => j.kind === "ingest" && j.status === "failed");

  useEffect(() => {
    setCollections([]);
    setCollectionError("");
    if (!s.online || s.workspaceStatus !== "open") {
      setCollectionId("");
      return;
    }
    const ctrl = new AbortController();
    setLoading(true);
    void listUploadCollections(ctrl.signal)
      .then((items) => {
        if (ctrl.signal.aborted) return;
        setCollections(items);
        setCollectionId((cur) => (items.some((c) => c.id === cur) ? cur : ""));
      })
      .catch((error) => { if (!ctrl.signal.aborted) setCollectionError(String(error)); })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
    return () => ctrl.abort();
  }, [s.online, s.workspaceStatus, refresh]);

  const handleCreateCollection = async () => {
    const trimmed = newColName.trim();
    if (!trimmed || trimmed.length > 200) {
      setCollectionError(s.t("collectionCreateError"));
      return;
    }
    setColBusy(true);
    setCollectionError("");
    try {
      const created = await createCollection(trimmed, newColDesc.trim());
      setNewColName("");
      setNewColDesc("");
      setCollectionId(created.id);
      setRefresh((n) => n + 1);
      await s.refreshLive();
      s.toast(`${s.t("collectionCreated")}: ${created.name}`, "ok");
    } catch (err) {
      setCollectionError(isAdminRequiredError(err) ? s.t("adminTokenRequired") : String(err));
    } finally {
      setColBusy(false);
    }
  };

  const handleArchiveCollection = async () => {
    if (!archiveTarget) return;
    setColBusy(true);
    setCollectionError("");
    try {
      await archiveCollection(archiveTarget.id);
      if (collectionId === archiveTarget.id) setCollectionId("");
      s.toast(`${s.t("collectionArchived")}: ${archiveTarget.name}`, "info");
      setArchiveTarget(null);
      setRefresh((n) => n + 1);
      await s.refreshLive();
    } catch (err) {
      setCollectionError(isAdminRequiredError(err) ? s.t("adminTokenRequired") : String(err));
      setArchiveTarget(null);
    } finally {
      setColBusy(false);
    }
  };

  const runIndexAction = async (kind: "build" | "rebuild") => {
    setIndexBusy(true);
    setIndexMsg("");
    try {
      const res = (kind === "build" ? await buildIndex() : await rebuildIndex()) as {
        status?: string;
        space_id?: string;
        job_id?: string;
      };
      if (res.job_id) {
        s.startJob(
          {
            id: res.job_id,
            kind: "ingest",
            title: s.t(kind === "build" ? "buildIndex" : "rebuildIndex"),
            steps: [{ label: kind, done: false }],
          },
          { onDone: () => void s.refreshLive() },
        );
        setIndexMsg(`${res.job_id}`);
      } else {
        const label = s.t(kind === "build" ? "indexBuilt" : "indexRebuilt");
        setIndexMsg(`${label}${res.space_id ? `: ${res.space_id}` : ""}`);
        s.toast(label, "ok");
        await s.refreshLive();
      }
    } catch (err) {
      const msg = isAdminRequiredError(err) ? s.t("adminTokenRequired") : err instanceof Error ? err.message : String(err);
      setIndexMsg(msg);
      s.toast(msg, "bad");
    } finally {
      setIndexBusy(false);
    }
  };

  const ingestJobs = s.jobs.filter((j) => j.kind === "ingest" && (j.meta?.liveUpload || demo)).slice(0, 6);
  const handleFiles = (list: FileList | null) => {
    if (!list?.length || !canUpload) return;
    const { accepted, rejected: bad } = splitFiles(Array.from(list));
    setRejected((prev) => [...prev.filter((row) => !bad.some((b) => b.name === row.name)), ...bad]);
    if (bad.length) s.toast(`${s.t("unsupportedType")}: ${bad.map((b) => b.name).join(", ")}`, "warn");
    if (accepted.length) s.ingestFiles(accepted, collectionId);
  };
  const addDemo = () => s.ingestDemoFiles([{ name: "Bastiaanssen_1998_SEBAL.pdf", size: 2_410_000 }, { name: "S2B_38SNA_20240503_B08.tif", size: 182_000_000 }]);
  const assets = s.assets.filter((asset) => asset.live || demo);
  const totalBytes = assets.reduce((a, x) => a + x.sizeBytes, 0);
  const manifest = s.indexManifest;

  return (
    <div className="scroll-thin h-full overflow-y-auto p-5">
      <PageHeader
        title={s.t("nav_resources")}
        subtitle="Ingestion manager, modality-isolated embeddings (text.* vs vision.*), content-addressed by SHA-256"
        actions={
          <>
            {s.online && <Button size="sm" onClick={() => void s.refreshLive()}><RotateCcw className="h-3.5 w-3.5" /> {s.t("syncRois")}</Button>}
            {demo && <Button size="sm" onClick={addDemo}>{s.t("demoFiles")}</Button>}
          </>
        }
      />
      {s.online && (
        <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Card title={s.t("collections")}>
            <div className="space-y-2 p-3 text-[12px]">
              {s.collections.length === 0 ? (
                <span className="text-muted">—</span>
              ) : (
                <ul className="space-y-1">
                  {s.collections.map((c) => (
                    <li key={c.id} className="flex items-center gap-2">
                      <Database className="h-3.5 w-3.5 shrink-0 text-muted" />
                      <Mono className="truncate font-medium text-ink">{c.name}</Mono>
                      {c.archived ? (
                        <Badge tone="neutral" className="ms-auto">{s.t("archived")}</Badge>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setArchiveTarget(c)}
                          aria-label={`${s.t("archiveCollection")} ${c.name}`}
                          title={s.t("archiveCollection")}
                          className="ms-auto text-muted hover:text-bad focus-visible:outline-2 focus-visible:outline-brand"
                        >
                          <Archive className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>

          <Card
            title={s.t("indexStats")}
            actions={
              <div className="flex gap-1">
                <Button size="sm" variant="ghost" disabled={indexBusy || s.workspaceStatus !== "open"} onClick={() => void runIndexAction("build")}>
                  {s.t("buildIndex")}
                </Button>
                <Button size="sm" variant="ghost" disabled={indexBusy || s.workspaceStatus !== "open"} onClick={() => void runIndexAction("rebuild")}>
                  {s.t("rebuildIndex")}
                </Button>
              </div>
            }
          >
            <div className="space-y-1.5 p-3 text-[12px]">
              {manifest?.exists ? (
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                  <dt className="text-muted">{s.t("indexSpace")}</dt>
                  <dd><Mono>{manifest.spaceId}</Mono></dd>
                  {manifest.totalVectors !== undefined && (
                    <>
                      <dt className="text-muted">{s.t("indexVectors")}</dt>
                      <dd><Mono>{s.fmt.num(manifest.totalVectors)}</Mono></dd>
                    </>
                  )}
                  {manifest.totalSegments !== undefined && (
                    <>
                      <dt className="text-muted">{s.t("segments")}</dt>
                      <dd><Mono>{s.fmt.num(manifest.totalSegments)}</Mono></dd>
                    </>
                  )}
                  {manifest.modalities && (
                    <>
                      <dt className="text-muted">{s.t("indexModalities")}</dt>
                      <dd><Mono>{manifest.modalities.join(", ")}</Mono></dd>
                    </>
                  )}
                </dl>
              ) : (
                <span className="text-muted">{s.t("noIndexBuilt")}</span>
              )}
              {indexMsg && <p role="status" className="text-[11px] text-muted">{indexMsg}</p>}
            </div>
          </Card>

          <Card title={s.t("collection")}>
            <div className="flex items-baseline gap-2 p-3 text-[12px] text-muted">
              <Mono className="text-[15px] font-medium text-ink">{s.fmt.num(s.assets.length)}</Mono>
              <span>{s.t("assets")}</span>
              <span className="ms-auto">{fmtBytes(totalBytes)}</span>
            </div>
          </Card>

          <Card title={s.t("status")}>
            <div className="p-3 text-[12px] text-muted">
              {failedJobs.length > 0 ? (
                <span className="text-bad">{s.fmt.num(failedJobs.length)} {s.t("failedRetryBelow")}</span>
              ) : (
                <span className="text-ok">{s.t("allBatchesComplete")}</span>
              )}
            </div>
          </Card>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <div className="space-y-4">
          {s.online && (
            <Card
              title={s.t("uploadCollection")}
              actions={
                <Button size="sm" variant="ghost" disabled={loading} onClick={() => setRefresh((n) => n + 1)}>
                  {s.t("refreshCollections")}
                </Button>
              }
            >
              <div className="space-y-3 p-3">
                <select
                  aria-label={s.t("uploadCollection")}
                  className={inputCls}
                  value={collectionId}
                  disabled={loading || collections.length === 0}
                  onChange={(e) => setCollectionId(e.target.value)}
                >
                  <option value="">{s.t(loading ? "loadingCollections" : "chooseUploadCollection")}</option>
                  {collections.map((collection) => <option key={collection.id} value={collection.id}>{collection.name}</option>)}
                </select>
                {collectionError ? (
                  <p role="alert" className="text-[12px] text-bad">{collectionError}</p>
                ) : (
                  !loading && collections.length === 0 && <p className="text-[12px] text-muted">{s.t("noUploadCollections")}</p>
                )}

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void handleCreateCollection();
                  }}
                  className="space-y-2 border-t border-line pt-3"
                >
                  <div className="text-[12px] font-medium text-ink">{s.t("createCollection")}</div>
                  <Field label={s.t("collectionName")}>
                    <input
                      className={inputCls}
                      maxLength={200}
                      value={newColName}
                      onChange={(e) => setNewColName(e.target.value)}
                      disabled={colBusy || s.workspaceStatus !== "open"}
                    />
                  </Field>
                  <Field label={s.t("collectionDesc")}>
                    <input
                      className={inputCls}
                      maxLength={2000}
                      value={newColDesc}
                      onChange={(e) => setNewColDesc(e.target.value)}
                      disabled={colBusy || s.workspaceStatus !== "open"}
                    />
                  </Field>
                  <Button type="submit" size="sm" variant="secondary" disabled={colBusy || !newColName.trim() || s.workspaceStatus !== "open"}>
                    <Plus className="h-3.5 w-3.5" /> {s.t("createCollection")}
                  </Button>
                </form>
              </div>
            </Card>
          )}

          <div
            onDragOver={(e) => {
              e.preventDefault();
              if (canUpload) setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              handleFiles(e.dataTransfer.files);
            }}
            className={cn(
              "rounded-lg border-2 border-dashed p-8 text-center transition-colors",
              drag ? "border-brand bg-brand-50" : "border-line bg-surface hover:border-brand/50",
            )}
          >
            <UploadCloud className={cn("mx-auto mb-2 h-8 w-8", drag ? "text-brand" : "text-muted")} />
            <p className="text-[13px] font-medium">{s.t("dropZone")}</p>
            {!s.online && !demo && <p role="status" className="mt-1 text-[12px] text-muted">{s.t("uploadOffline")}</p>}
            <Button className="mt-2" size="sm" disabled={!canUpload} onClick={() => inputRef.current?.click()}>
              {s.t("browse")}
            </Button>
            <input ref={inputRef} type="file" multiple accept=".txt,.pdf,.tif,.tiff,.geojson,.csv" className="hidden" onChange={(e) => {
              handleFiles(e.currentTarget.files);
              e.currentTarget.value = "";
            }} />
          </div>

          {rejected.length > 0 && (
            <Card title={s.t("unsupportedType")}>
              <ul className="divide-y divide-line">
                {rejected.map((r) => (
                  <li key={r.name} className="p-3 text-[12px]">
                    <Mono className="font-medium text-bad">{r.name}</Mono>
                    <div className="mt-0.5 text-muted">{r.reason}</div>
                    <label>{s.t("replaceRetry")} <input disabled={!canUpload} type="file" onChange={(e) => {
                      const f = e.currentTarget.files?.[0]; if (!f) return;
                      e.currentTarget.value = ""; const check = splitFiles([f]);
                      setRejected((rows) => rows.flatMap((row) => row.name !== r.name ? [row] : check.rejected));
                      if (check.accepted.length) s.ingestFiles(check.accepted, collectionId);
                    }} /></label>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title={s.t("pipeline")}>
            <div className="divide-y divide-line">
              {ingestJobs.length === 0 && <p className="p-3 text-[12px] text-muted">{s.t("idleDrop")}</p>}
              {ingestJobs.map((j) => (
                <div key={j.id} className="p-3">
                  <div className="flex items-center justify-between gap-2">
                    <Mono className="truncate text-ink">{String(j.meta?.file ?? j.title)}</Mono>
                    <StatusBadge status={j.status} label={s.t(j.reconnecting ? "reconnecting" : j.status)} />
                  </div>
                  {j.meta?.liveUpload === true && <Mono className="text-[10px] text-muted">{j.id}</Mono>}
                  {j.status === "failed" && j.logs.length > 0 && <p role="alert" className="break-words text-[11px] text-bad">{j.logs.at(-1)}</p>}
                  <Progress value={j.progress} className="mt-2" tone={j.status === "failed" ? "bad" : "brand"} />
                  {j.status === "failed" && !j.meta?.liveUpload && (
                    <Button size="sm" className="mt-2" onClick={() => s.retryJob(j.id)}>
                      <RotateCcw className="h-3.5 w-3.5" /> {s.t("retryFile")}
                    </Button>
                  )}
                  <ol className="mt-2 grid grid-cols-4 gap-1">
                    {j.steps.map((st, i) => {
                      const current = !st.done && j.steps.slice(0, i).every((x) => x.done);
                      return (
                        <li key={st.label} className={cn("rounded px-1 py-0.5 text-center font-mono text-[9.5px] leading-tight", st.done ? "bg-ok-50 text-ok" : current ? "bg-info-50 text-info" : "bg-canvas text-muted")}>
                          {st.label}
                        </li>
                      );
                    })}
                  </ol>
                </div>
              ))}
            </div>
          </Card>
        </div>

        <Card
          title={
            <span className="flex items-center gap-2">
              {s.t("collection")} <Badge tone="neutral">{s.fmt.num(assets.length)}</Badge>
            </span>
          }
          actions={<span className="text-[11px] text-muted">{fmtBytes(totalBytes)}</span>}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-[12px]">
              <thead className="bg-canvas text-start text-[11px] text-muted">
                <tr>
                  <th className="px-3 py-2 text-start font-medium">{s.t("asset")}</th>
                  <th className="px-3 py-2 text-start font-medium">{s.t("fingerprint")}</th>
                  <th className="px-3 py-2 text-end font-medium">{s.t("segments")}</th>
                  <th className="px-3 py-2 text-end font-medium">{s.t("size")}</th>
                  <th className="px-3 py-2 text-start font-medium">{s.t("recentlyAdded")}</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {assets.map((a) => {
                  const Icon = typeIcon[a.type];
                  return (
                    <tr key={a.id} className="hover:bg-canvas/60">
                      <td className="px-3 py-2">
                        <div className="flex items-center gap-2">
                          <Icon className="h-4 w-4 shrink-0 text-muted" />
                          <div className="min-w-0">
                            <Mono className="block truncate font-medium text-ink">{a.name}</Mono>
                            <Badge tone={modalityTone[a.modality]} className="mt-0.5">
                              {a.modality}.*
                            </Badge>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-2">
                        <Mono className="text-muted">{a.sha256 ? `${a.sha256.slice(0, 12)}…${a.sha256.slice(-6)}` : "—"}</Mono>
                      </td>
                      <td className="px-3 py-2 text-end tabular-nums">{a.segments === null ? "—" : s.fmt.num(a.segments)}</td>
                      <td className="px-3 py-2 text-end tabular-nums">{fmtBytes(a.sizeBytes)}</td>
                      <td className="px-3 py-2 text-muted">{s.fmt.date(a.addedAt)}</td>
                      <td className="px-3 py-2 text-end">
                        {!a.live && (
                          <button
                            onClick={() => { setDel(a); setConfirm(""); }}
                            className="text-muted hover:text-bad focus-visible:outline-2 focus-visible:outline-brand"
                            aria-label={`${s.t("delete")} ${a.name}`}
                            title={s.t("delete")}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <Modal
        open={del !== null}
        onClose={() => setDel(null)}
        label={s.t("delete")}
        dir={s.dir}
        className="w-full max-w-[420px] rounded-xl border border-line bg-surface p-4 shadow-2xl"
      >
        {del && (
          <>
            <div className="flex items-center gap-2 text-bad">
              <ShieldAlert className="h-5 w-5" />
              <h3 className="font-semibold">{s.t("delete")}</h3>
            </div>
            <p className="mt-2 text-[12.5px] text-muted">
              This removes <Mono className="text-ink">{del.segments ?? 0}</Mono> indexed segments and any citations pointing at <Mono className="text-ink">{del.sha256.slice(0, 16)}…</Mono>. Existing answers will lose provenance.
            </p>
            <p className="mt-1 text-[12px] text-muted">
              {s.t("workspace")}: <Mono className="text-ink">{s.workspace || "—"}</Mono>
            </p>
            <div className="mt-2">
              <Field label={s.t("confirmDelete")}>
                <input
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  className={cn(inputCls, "mt-1 font-mono")}
                  dir="ltr"
                  placeholder={s.t("typeConfirm")}
                />
              </Field>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <Button onClick={() => setDel(null)}>{s.t("cancel")}</Button>
              <Button
                variant="danger"
                disabled={confirm !== del.name}
                onClick={() => {
                  s.removeAsset(del.id);
                  setDel(null);
                  s.toast(`${s.t("deleted")} ${del.name}`, "warn");
                }}
              >
                {s.t("delete")}
              </Button>
            </div>
          </>
        )}
      </Modal>

      <Modal
        open={archiveTarget !== null}
        onClose={() => setArchiveTarget(null)}
        label={s.t("archiveCollection")}
        dir={s.dir}
        className="w-full max-w-[400px] rounded-xl border border-line bg-surface p-4 shadow-2xl"
      >
        {archiveTarget && (
          <>
            <h3 className="text-[14px] font-semibold text-ink">{s.t("archiveCollection")}</h3>
            <p className="mt-2 text-[12.5px] text-muted">{s.t("confirmArchiveCollection")}</p>
            <p className="mt-1 text-[12px]">
              <Mono className="font-medium text-ink">{archiveTarget.name}</Mono>
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <Button onClick={() => setArchiveTarget(null)}>{s.t("cancel")}</Button>
              <Button variant="danger" disabled={colBusy} onClick={() => void handleArchiveCollection()}>
                {s.t("archiveCollection")}
              </Button>
            </div>
          </>
        )}
      </Modal>
    </div>
  );
}
