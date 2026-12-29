import { useCallback, useEffect, useRef, useState } from "react";
import { Ban, HardDrive, HeartPulse, RefreshCw, RotateCw, Server, Terminal } from "lucide-react";
import { useStore } from "@/lib/store";
import {
  getDoctor,
  getWorkspaceStats,
  isAdminRequiredError,
  probeLlmDoctor,
  type DoctorSnapshot,
  type WorkspaceStats,
} from "@/lib/api";
import { Badge, Button, Card, Mono, PageHeader, Progress, StatusBadge } from "@/components/ui";
import { cn } from "@/utils/cn";
import type { JobStatus, LlmDoctorProbe } from "@/lib/types";

const FILTERS: (JobStatus | "all")[] = ["all", "running", "queued", "complete", "failed", "cancelled"];

export function OpsView() {
  const s = useStore();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const [sel, setSel] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const jobs = s.jobs.filter((j) => filter === "all" || j.status === filter);
  const selected = jobs.find((j) => j.id === sel) ?? jobs[0];

  const fallbackLogs = selected
    ? [
        `[status] ${selected.status} (${selected.progress}%)`,
        ...selected.steps.map((st) => `[stage] ${st.label}: ${st.done ? "done" : "pending"}`),
      ]
    : [];
  const logLines = selected && selected.logs.length > 0 ? selected.logs : fallbackLogs;

  useEffect(() => {
    if (typeof logRef.current?.scrollTo === "function") {
      logRef.current.scrollTo({ top: logRef.current.scrollHeight });
    }
  }, [logLines.length]);

  const [doctor, setDoctor] = useState<DoctorSnapshot | null>(null);
  const [stats, setStats] = useState<WorkspaceStats | null>(null);
  const [diagLoading, setDiagLoading] = useState(false);
  const [diagError, setDiagError] = useState("");
  const [llmProbe, setLlmProbe] = useState<LlmDoctorProbe | null>(null);
  const [probing, setProbing] = useState(false);
  const [probeError, setProbeError] = useState("");

  const runDiagnostics = useCallback(async (signal?: AbortSignal) => {
    if (!s.online) {
      setDoctor(null);
      setStats(null);
      setDiagError("");
      return;
    }
    setDiagLoading(true);
    setDiagError("");
    try {
      const [d, st] = await Promise.all([getDoctor(signal), getWorkspaceStats(signal)]);
      if (!signal?.aborted) {
        setDoctor(d);
        setStats(st);
      }
    } catch (err) {
      if (!signal?.aborted && (err as Error)?.name !== "AbortError") {
        setDiagError(isAdminRequiredError(err) ? s.t("adminTokenRequired") : err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (!signal?.aborted) setDiagLoading(false);
    }
  }, [s.online, s.t]);

  useEffect(() => {
    const ctrl = new AbortController();
    void runDiagnostics(ctrl.signal);
    return () => ctrl.abort();
  }, [runDiagnostics]);

  const testLlm = async () => {
    setProbing(true);
    setProbeError("");
    try {
      const res = await probeLlmDoctor(true);
      setLlmProbe(res);
    } catch (err) {
      setLlmProbe(null);
      setProbeError(isAdminRequiredError(err) ? s.t("adminTokenRequired") : err instanceof Error ? err.message : String(err));
    } finally {
      setProbing(false);
    }
  };

  const tri = (value: boolean | string | null | undefined) =>
    value === undefined ? null : value === true ? true : value === false ? false : null;
  const statusText = (value: boolean | null) =>
    value === null ? s.t("healthNotInstrumented") : value ? s.t("healthOk") : s.t("healthDegraded");

  const llmOk = tri(llmProbe?.reachable ?? doctor?.checks.llm);
  const health: { name: string; ok: boolean | null; detail: string }[] = [
    {
      name: s.t("healthGateway"),
      ok: s.online,
      detail: s.online ? s.t("healthOk") : s.t("offline"),
    },
    {
      name: s.t("healthLlm"),
      ok: llmOk,
      detail: llmProbe
        ? s.t(llmProbe.reachable ? "llmReachable" : "llmUnreachable")
        : doctor?.details.find((d) => d.startsWith("llm=")) ?? statusText(tri(doctor?.checks.llm)),
    },
    {
      name: s.t("healthTextEmbedding"),
      ok: tri(doctor?.checks.embedding),
      detail: doctor?.details.find((d) => d.startsWith("backend=")) ?? s.t("healthNotInstrumented"),
    },
    { name: s.t("healthVision"), ok: tri(doctor?.checks.vision), detail: statusText(tri(doctor?.checks.vision)) },
    { name: s.t("healthSqliteVec"), ok: tri(doctor?.checks.sqlite_vec), detail: statusText(tri(doctor?.checks.sqlite_vec)) },
    { name: s.t("healthWorkerPool"), ok: null, detail: s.t("healthNotInstrumented") },
  ];

  const humanBytes = (n: number) =>
    n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GB`
    : n >= 1024 ** 2 ? `${(n / 1024 ** 2).toFixed(1)} MB`
    : n >= 1024 ? `${(n / 1024).toFixed(1)} KB`
    : `${n} B`;

  return (
    <div className="scroll-thin h-full overflow-y-auto p-5">
      <PageHeader
        title={s.t("nav_ops")}
        subtitle={s.t("opsSubtitle")}
        actions={
          <>
            <Button size="sm" disabled={!s.online || diagLoading} onClick={() => void runDiagnostics()}>
              <RefreshCw className={cn("h-3.5 w-3.5", diagLoading && "animate-spin")} /> {s.t("rerunDiagnostics")}
            </Button>
            <Button size="sm" variant="primary" disabled={!s.online || probing} onClick={() => void testLlm()}>
              <Server className={cn("h-3.5 w-3.5", probing && "animate-spin")} /> {s.t("testLlmConnection")}
            </Button>
          </>
        }
      />

      {diagError && (
        <div role="alert" className="mb-4 rounded-md border border-bad/30 bg-bad-50 px-3 py-2 text-[12px] text-bad">
          {diagError}
        </div>
      )}

      {(llmProbe || probeError) && (
        <Card className="mb-4" title={s.t("testLlmConnection")}>
          <div className="flex flex-wrap items-center gap-3 p-3 text-[12px]">
            {probeError ? (
              <span role="alert" className="text-bad">{probeError}</span>
            ) : llmProbe ? (
              <>
                <Badge tone={llmProbe.reachable ? "ok" : "bad"}>
                  {s.t(llmProbe.reachable ? "llmReachable" : "llmUnreachable")}
                </Badge>
                {llmProbe.model_id && <Mono>{llmProbe.model_id}</Mono>}
                {typeof llmProbe.latency_ms === "number" && (
                  <span className="text-muted">
                    {s.t("opsLatency")}: <Mono className="text-ink">{Math.round(llmProbe.latency_ms)} ms</Mono>
                  </span>
                )}
                {typeof llmProbe.status_code === "number" && (
                  <span className="text-muted">
                    HTTP <Mono className="text-ink">{llmProbe.status_code}</Mono>
                  </span>
                )}
                {llmProbe.error && <span className="text-bad">{llmProbe.error}</span>}
              </>
            ) : null}
          </div>
        </Card>
      )}

      <div className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <div className="space-y-4">
          <Card
            title={s.t("jobQueue")}
            actions={
              <div className="flex gap-0.5">
                {FILTERS.map((f) => (
                  <button key={f} onClick={() => setFilter(f)} className={cn("rounded px-1.5 py-0.5 text-[11px] focus-visible:outline-2 focus-visible:outline-brand", filter === f ? "bg-brand-50 text-brand-700" : "text-muted hover:bg-canvas")}>
                    {f === "all" ? s.t("all") : s.t(f)}
                  </button>
                ))}
              </div>
            }
          >
            <table className="w-full text-[12px]">
              <thead className="bg-canvas text-[11px] text-muted">
                <tr>
                  <th className="px-3 py-2 text-start font-medium">{s.t("job")}</th>
                  <th className="px-3 py-2 text-start font-medium">{s.t("status")}</th>
                  <th className="w-40 px-3 py-2 text-start font-medium">{s.t("progress")}</th>
                  <th className="px-3 py-2 text-start font-medium">{s.t("updated")}</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {jobs.map((j) => (
                  <tr
                    key={j.id}
                    aria-selected={selected?.id === j.id}
                    className={cn(
                      "hover:bg-canvas/60",
                      selected?.id === j.id && "bg-brand-50/40",
                    )}
                  >
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        onClick={() => setSel(j.id)}
                        className="block w-full rounded text-start focus-visible:outline-2 focus-visible:outline-brand"
                      >
                        <div className="truncate font-medium">{j.title}</div>
                        <div className="flex items-center gap-1.5">
                          <Mono className="text-muted">{j.id}</Mono>
                          <Badge tone="neutral">{j.kind}</Badge>
                        </div>
                      </button>
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge status={j.status} label={s.t(j.status)} />
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <Progress value={j.progress} tone={j.status === "failed" ? "bad" : j.status === "complete" ? "ok" : "brand"} />
                        <Mono className="w-8 text-end text-muted">{s.fmt.num(j.progress)}%</Mono>
                      </div>
                    </td>
                    <td className="px-3 py-2 text-muted">
                      {s.fmt.time(j.updatedAt)}{" "}
                      {j.reconnecting && <Badge tone="warn" className="ms-1">{s.t("reconnecting")}</Badge>}
                    </td>
                    <td className="px-3 py-2 text-end">
                      {!s.online && !j.meta?.serverJob && !j.meta?.liveUpload && (j.status === "running" || j.status === "queued") && (
                        <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); s.cancelJob(j.id); }}>
                          <Ban className="h-3.5 w-3.5" /> {s.t("cancel")}
                        </Button>
                      )}
                      {!s.online && !j.meta?.serverJob && !j.meta?.liveUpload && (j.status === "failed" || j.status === "cancelled") && (
                        <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); s.retryJob(j.id); }}>
                          <RotateCw className="h-3.5 w-3.5" /> {s.t("retry")}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
                {jobs.length === 0 && (
                  <tr>
                    <td colSpan={5} className="p-6 text-center text-muted">
                      {s.t("noResults")}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </Card>

          <Card
            title={
              <span className="flex items-center gap-2">
                <Terminal className="h-3.5 w-3.5" /> {s.t("logs")} {selected && <Mono className="text-muted">{selected.id}</Mono>}
              </span>
            }
          >
            <div ref={logRef} className="scroll-thin h-56 overflow-y-auto bg-console p-3 font-mono text-[11px] leading-relaxed text-emerald-200" dir="ltr">
              {logLines.length === 0 ? (
                <div className="text-emerald-200/75">{s.t("opsNoLogs")}</div>
              ) : (
                logLines.map((l, i) => (
                  <div key={i} className={cn(l.includes("fail") && "text-red-300", l.includes("complete") && "text-emerald-400")}>
                    <span className="text-emerald-400/75">{String(i + 1).padStart(3, "0")} </span>
                    {l}
                  </div>
                ))
              )}
              {selected?.status === "running" && <span className="pulse-dot inline-block h-3 w-1.5 bg-emerald-300 align-middle" />}
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card
            title={
              <span className="flex items-center gap-2">
                <HeartPulse className="h-3.5 w-3.5" /> {s.t("health")}
              </span>
            }
          >
            <ul className="divide-y divide-line">
              {health.map((h) => (
                <li key={h.name} className="flex items-center gap-2 px-3 py-2 text-[12px]">
                  <span className="font-medium">{h.name}</span>
                  <Badge tone={h.ok === true ? "ok" : h.ok === false ? "bad" : "neutral"} className="ms-auto">
                    {h.detail}
                  </Badge>
                </li>
              ))}
              {diagLoading && <li className="px-3 py-1.5 text-[10.5px] text-muted" role="status">…</li>}
            </ul>
          </Card>
          <Card
            title={
              <span className="flex items-center gap-2">
                <HardDrive className="h-3.5 w-3.5" /> {s.t("storage")}
              </span>
            }
          >
            {stats ? (
              <div className="space-y-2 p-3 text-[12px]">
                <div className="flex justify-between"><span className="text-muted">{s.t("storage")}</span><Mono>{humanBytes(stats.storageBytes)}</Mono></div>
                <div className="flex justify-between"><span className="text-muted">{s.t("assets")}</span><Mono>{s.fmt.num(stats.assets)}</Mono></div>
                <div className="flex justify-between"><span className="text-muted">{s.t("segments")}</span><Mono>{s.fmt.num(stats.segments)}</Mono></div>
                <div className="flex justify-between"><span className="text-muted">{s.t("dbBytes")}</span><Mono>{humanBytes(stats.dbBytes)}</Mono></div>
                <p className="pt-1 text-[10.5px] text-muted">{s.t("healthStorageDetail")}</p>
              </div>
            ) : (
              <p className="p-3 text-muted">{s.online ? s.t("healthNotInstrumented") : s.t("offline")}</p>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
