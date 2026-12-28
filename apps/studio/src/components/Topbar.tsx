import { Activity, Bot, ChevronDown, Command, Database, FlaskConical, Globe2, Layers, Library, Lock, Map as MapIcon, Settings, ShieldCheck, Wifi, WifiOff } from "lucide-react";
import { useStore } from "@/lib/store";
import type { View } from "@/lib/types";
import { cn } from "@/utils/cn";
import type { TKey } from "@/lib/i18n";

export const NAV: { id: View; key: TKey; icon: typeof MapIcon }[] = [
  { id: "map", key: "nav_map", icon: MapIcon },
  { id: "acquire", key: "nav_acquire", icon: Database },
  { id: "resources", key: "nav_resources", icon: Library },
  { id: "knowledge", key: "nav_knowledge", icon: Globe2 },
  { id: "training", key: "nav_training", icon: FlaskConical },
  { id: "ops", key: "nav_ops", icon: Activity },
  { id: "settings", key: "nav_settings", icon: Settings },
];

export function Topbar() {
  const s = useStore();
  const activeJobs = s.jobs.filter((j) => j.status === "running" || j.status === "queued").length;
  return (
    <header className="flex h-12 min-w-0 shrink-0 items-center gap-1.5 border-b border-line bg-surface px-2 sm:gap-2 sm:px-3">
      <div className="flex shrink-0 items-center gap-2 pe-1 sm:pe-2">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-brand text-white">
          <Layers className="h-4 w-4" />
        </div>
        <span className="hidden whitespace-nowrap text-[13.5px] font-semibold tracking-tight lg:inline">{s.t("appName")}</span>
      </div>

      <div className="relative min-w-0 shrink">
        {s.workspaceStatus === "open" ? (
          <button
            onClick={() => s.setWizardOpen(true)}
            className="flex h-8 max-w-28 min-w-0 items-center gap-1 rounded-md border border-line bg-canvas ps-2 pe-1.5 font-mono text-[12px] text-ink hover:border-brand focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand sm:max-w-36 sm:ps-2.5 sm:pe-2"
            title={s.workspace || s.t("workspace")}
          >
            <span className="truncate">{s.workspace.split(/[\\/]/).pop() || "—"}</span>
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted" />
          </button>
        ) : (
          <button
            onClick={() => s.setWizardOpen(true)}
            disabled={!s.online}
            className="flex h-8 max-w-28 min-w-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-dashed border-line bg-canvas px-2 text-[12px] text-muted hover:border-brand hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand disabled:opacity-50 sm:max-w-none sm:px-2.5"
            title={s.t("workspace")}
          >
            <span className="truncate">{s.online ? s.t("setupWorkspace") : "—"}</span>
          </button>
        )}
      </div>

      <nav className="ms-1 hidden min-w-0 shrink items-center gap-0.5 md:flex lg:ms-2">
        {NAV.map((n) => (
          <button
            aria-label={s.t(n.key)} aria-current={s.view === n.id ? "page" : undefined}
            key={n.id}
            onClick={() => s.setView(n.id)}
            className={cn(
              "flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 text-[12.5px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand xl:px-2.5",
              s.view === n.id ? "bg-brand-50 text-brand-700" : "text-muted hover:bg-canvas hover:text-ink",
            )}
          >
            <n.icon className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden xl:inline">{s.t(n.key)}</span>
          </button>
        ))}
      </nav>

      <button
        onClick={() => s.setPaletteOpen(true)}
        aria-label={s.t("search")}
        className="ms-auto flex h-8 w-8 shrink-0 items-center justify-center gap-2 rounded-md border border-line bg-canvas px-0 text-[12px] text-muted hover:border-brand/50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand sm:w-44 sm:justify-start sm:px-2.5 lg:w-56"
      >
        <Command className="h-3.5 w-3.5 shrink-0" />
        <span className="hidden flex-1 truncate text-start sm:inline">{s.t("search")}</span>
        <kbd className="hidden shrink-0 rounded border border-line bg-surface px-1 font-mono text-[10px] sm:inline">{/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl+K"}</kbd>
      </button>

      <button
        onClick={() => s.setView("ops")}
        className="relative flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-line px-1.5 text-[12px] text-muted hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand sm:gap-1.5 sm:px-2"
        title={s.t("jobQueue")}
        aria-label={s.t("jobQueue")}
      >
        <Activity className={cn("h-3.5 w-3.5 shrink-0", activeJobs > 0 && "text-info")} />
        <span className="tabular-nums">{s.fmt.num(activeJobs)}</span>
        <span className="hidden lg:inline">{s.t("jobs")}</span>
      </button>

      <div
        className={cn("hidden h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 text-[12px] font-medium sm:flex", s.online ? "bg-ok-50 text-ok" : "bg-warn-50 text-warn")}
        title={s.online ? `${s.t("gateway")} /api/v1` : s.t("offline")}
      >
        {s.online ? <Wifi className="h-3.5 w-3.5 shrink-0" /> : <WifiOff className="h-3.5 w-3.5 shrink-0" />}
        <span className="hidden lg:inline">{s.online ? s.t("gateway") : s.t("offline")}</span>
      </div>

      <button
        onClick={() => s.setView("settings")}
        className="hidden h-8 min-w-0 shrink items-center gap-1.5 whitespace-nowrap rounded-md border border-line px-2 text-[12px] text-muted hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand xl:flex"
        title={s.t("privacy")}
      >
        <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-ok" />
        <Lock className="h-3 w-3 shrink-0" />
        <span className="max-w-32 truncate font-mono text-[11px]" dir="ltr">
          {s.settings.llmModel || "—"}
        </span>
      </button>

      <div className="flex h-8 shrink-0 overflow-hidden whitespace-nowrap rounded-md border border-line text-[12px] font-medium">
        {(["en", "fa"] as const).map((l) => (
          <button
            key={l}
            onClick={() => s.setLang(l)}
            className={cn(
              "px-2 whitespace-nowrap focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-brand sm:px-2.5",
              s.lang === l ? "bg-brand text-white" : "text-muted hover:bg-canvas",
            )}
          >
            {l === "en" ? "EN" : "فا"}
          </button>
        ))}
      </div>

      <button
        onClick={() => s.setRailOpen((b) => !b)}
        title={s.t("toggleRail")}
        aria-label={s.t("toggleRail")}
        className={cn(
          "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand",
          s.railOpen ? "bg-brand-50 text-brand-700" : "text-muted hover:bg-canvas",
        )}
      >
        <Bot className="h-4 w-4" />
      </button>
    </header>
  );
}
