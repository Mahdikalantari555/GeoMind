// @vitest-environment jsdom
import { createElement } from "react";
import { act, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  probeGateway: vi.fn(),
  getWorkspace: vi.fn(),
  fetchWorkspaceSuggestions: vi.fn(),
  listCollections: vi.fn(),
  getIndexManifest: vi.fn(),
  listAssets: vi.fn(),
  listCandidates: vi.fn(),
  listModelVersions: vi.fn(),
  listRois: vi.fn(),
  getHealth: vi.fn(),
  closeWorkspace: vi.fn(),
  ingestFile: vi.fn(),
  inspectAsset: vi.fn(),
  ingestedRasterTileUrl: vi.fn(),
  subscribeJob: vi.fn(),
  subscribeWorkspaceChanges: vi.fn(),
  openWorkspace: vi.fn(),
  createWorkspace: vi.fn(),
  updateWorkspaceSettings: vi.fn(),
  latestStore: null as null | ReturnType<typeof import("./store").useStore>,
}));

vi.mock("./api", () => ({
  API_BASE: "",
  DEMO_MODE: false,
  gatewayConfigured: true,
  probeGateway: mocks.probeGateway,
  getWorkspace: mocks.getWorkspace,
  fetchWorkspaceSuggestions: mocks.fetchWorkspaceSuggestions,
  listCollections: mocks.listCollections,
  getIndexManifest: mocks.getIndexManifest,
  listAssets: mocks.listAssets,
  listCandidates: mocks.listCandidates,
  listModelVersions: mocks.listModelVersions,
  listRois: mocks.listRois,
  getHealth: mocks.getHealth,
  closeWorkspace: mocks.closeWorkspace,
  ingestFile: mocks.ingestFile,
  inspectAsset: mocks.inspectAsset,
  ingestedRasterTileUrl: mocks.ingestedRasterTileUrl,
  subscribeJob: mocks.subscribeJob,
  subscribeWorkspaceChanges: mocks.subscribeWorkspaceChanges,
  openWorkspace: mocks.openWorkspace,
  createWorkspace: mocks.createWorkspace,
  updateWorkspaceSettings: mocks.updateWorkspaceSettings,
  createRoiRemote: vi.fn(),
  deleteRoiRemote: vi.fn(),
  recordFeedback: vi.fn(),
  requestTrain: vi.fn(),
  reviewCandidate: vi.fn(),
  rollbackModel: vi.fn(),
  isTerminalJob: (status?: string) => status === "complete" || status === "failed" || status === "cancelled",
  isWorkspaceRequiredError: () => false,
}));

import { StoreProvider, useStore } from "./store";

function Harness() {
  mocks.latestStore = useStore();
  return null;
}

function mountStore() {
  return render(createElement(StoreProvider, null, createElement(Harness)));
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  mocks.latestStore = null;
  mocks.probeGateway.mockResolvedValue(true);
  mocks.fetchWorkspaceSuggestions.mockResolvedValue([]);
  mocks.listCollections.mockResolvedValue([{ id: "c1", name: "Docs" }]);
  mocks.getIndexManifest.mockResolvedValue({ spaceId: "text.onnx.v1", exists: true });
  mocks.listAssets.mockResolvedValue([]);
  mocks.listCandidates.mockResolvedValue([]);
  mocks.listModelVersions.mockResolvedValue([]);
  mocks.listRois.mockResolvedValue([]);
  mocks.getHealth.mockResolvedValue({
    version: "1.0",
    llmKeyConfigured: true,
    llmProvider: "api",
    workspaceOpen: false,
    workspaceName: null,
  });
  mocks.subscribeWorkspaceChanges.mockReturnValue(() => {});
  mocks.closeWorkspace.mockResolvedValue({ status: "closed" });
  mocks.ingestedRasterTileUrl.mockResolvedValue(undefined);
});

describe("StoreProvider Wave B behaviors", () => {
  it("gates require_workspace calls when workspace is closed while keeping getHealth running", async () => {
    mocks.getWorkspace.mockResolvedValue({ status: "closed", path: null, name: null, settings: null });
    mountStore();

    await waitFor(() => expect(mocks.getHealth).toHaveBeenCalled());
    await waitFor(() => expect(mocks.latestStore?.workspaceStatus).toBe("closed"));

    expect(mocks.listCollections).not.toHaveBeenCalled();
    expect(mocks.getIndexManifest).not.toHaveBeenCalled();
    expect(mocks.listAssets).not.toHaveBeenCalled();
    expect(mocks.listCandidates).not.toHaveBeenCalled();
    expect(mocks.listModelVersions).not.toHaveBeenCalled();
    expect(mocks.listRois).not.toHaveBeenCalled();
  });

  it("hydrates extended settings and clears workspace state on closeWorkspaceAction", async () => {
    mocks.getWorkspace.mockResolvedValue({
      status: "open",
      path: "/ws/karkheh",
      name: "karkheh",
      settings: {
        name: "karkheh",
        llm_provider: "api",
        llm_model_id: "gpt-4o-mini",
        llm_api_base_url: "",
        batch_size: 16,
        thread_count: 8,
        offline: true,
        language: "fa",
      },
    });
    mountStore();

    await waitFor(() => expect(mocks.latestStore?.workspaceStatus).toBe("open"));
    expect(mocks.latestStore?.settings.llmUrl).toBe("");
    expect(mocks.latestStore?.settings.batchSize).toBe(16);
    expect(mocks.latestStore?.settings.threadCount).toBe(8);
    expect(mocks.latestStore?.lang).toBe("fa");

    await waitFor(() => expect(mocks.listCollections).toHaveBeenCalled());
    expect(mocks.latestStore?.collections).toHaveLength(1);

    await act(async () => {
      await mocks.latestStore!.closeWorkspaceAction();
    });

    expect(mocks.closeWorkspace).toHaveBeenCalledTimes(1);
    expect(mocks.latestStore?.workspaceStatus).toBe("closed");
    expect(mocks.latestStore?.workspace).toBe("");
    expect(mocks.latestStore?.collections).toEqual([]);
  });

  it("scopes registered toast to spatial files and emits ingestedAsset for non-spatial files", async () => {
    mocks.getWorkspace.mockResolvedValue({ status: "open", path: "/ws/a", name: "a", settings: { name: "a" } });
    mocks.ingestFile.mockResolvedValue({ job_id: "job-1" });
    mocks.inspectAsset.mockImplementation(async (id: string) => ({
      asset: { title: id === "a-txt" ? "notes.txt" : "scene.tif", created_at: "2026-01-01T00:00:00Z" },
      revision: { hash: "a".repeat(64), size_bytes: 10 },
      segments: [],
    }));
    const handlers: Array<(e: { progress: number; status?: string; result?: Record<string, unknown> }) => void> = [];
    mocks.subscribeJob.mockImplementation((_id: string, cb: (e: { progress: number; status?: string; result?: Record<string, unknown> }) => void) => {
      handlers.push(cb);
      return () => {};
    });

    mountStore();
    await waitFor(() => expect(mocks.latestStore?.workspaceStatus).toBe("open"));

    act(() => {
      mocks.latestStore!.ingestFiles([new File(["hello"], "notes.txt")], "c1");
    });
    await waitFor(() => expect(handlers.length).toBe(1));
    await act(async () => {
      handlers[0]({ progress: 100, status: "complete", result: { asset_id: "a-txt" } });
    });
    await waitFor(() => expect(mocks.latestStore?.toasts.some((t) => t.text.startsWith("Asset ingested:"))).toBe(true));
    expect(mocks.latestStore?.toasts.some((t) => t.text.startsWith("Layer registered in map tree:"))).toBe(false);

    mocks.ingestFile.mockResolvedValue({ job_id: "job-2" });
    act(() => {
      mocks.latestStore!.ingestFiles([new File(["tif"], "scene.TIF")], "c1");
    });
    await waitFor(() => expect(handlers.length).toBe(2));
    await act(async () => {
      handlers[1]({ progress: 100, status: "complete", result: { asset_id: "a-tif" } });
    });
    await waitFor(() => expect(mocks.latestStore?.toasts.some((t) => t.text.startsWith("Layer registered in map tree:"))).toBe(true));
  });

  it("persists theme overrides, tracks system changes, and syncs across tabs", async () => {
    mocks.getWorkspace.mockResolvedValue({ status: "closed", path: null, name: null, settings: null });
    const meta = document.createElement("meta");
    meta.setAttribute("name", "color-scheme");
    meta.setAttribute("content", "light dark");
    document.head.appendChild(meta);
    let systemDark = true;
    const listeners = new Set<(e: MediaQueryListEvent) => void>();
    const origMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation(() => ({
      get matches() { return systemDark; },
      addEventListener: (_: string, cb: (e: MediaQueryListEvent) => void) => listeners.add(cb),
      removeEventListener: (_: string, cb: (e: MediaQueryListEvent) => void) => listeners.delete(cb),
    })) as unknown as typeof window.matchMedia;

    try {
      mountStore();
      await waitFor(() => expect(mocks.latestStore?.theme).toBe("system"));
      expect(mocks.latestStore?.resolvedTheme).toBe("dark");
      expect(document.documentElement.classList.contains("dark")).toBe(true);
      expect(meta.getAttribute("content")).toBe("light dark");

      act(() => {
        systemDark = false;
        listeners.forEach((cb) => cb({ matches: false } as MediaQueryListEvent));
      });
      expect(mocks.latestStore?.resolvedTheme).toBe("light");
      expect(document.documentElement.classList.contains("dark")).toBe(false);

      act(() => mocks.latestStore!.setTheme("dark"));
      expect(localStorage.getItem("gm.theme")).toBe("dark");
      expect(meta.getAttribute("content")).toBe("dark");
      expect(document.documentElement.classList.contains("dark")).toBe(true);

      act(() => {
        localStorage.setItem("gm.theme", "light");
        window.dispatchEvent(new StorageEvent("storage", { key: "gm.theme", newValue: "light" }));
      });
      expect(mocks.latestStore?.theme).toBe("light");
      expect(meta.getAttribute("content")).toBe("light");
      expect(document.documentElement.classList.contains("dark")).toBe(false);

      act(() => mocks.latestStore!.setTheme("system"));
      expect(localStorage.getItem("gm.theme")).toBeNull();
      expect(meta.getAttribute("content")).toBe("light dark");
    } finally {
      window.matchMedia = origMatchMedia;
      document.documentElement.classList.remove("dark");
      meta.remove();
    }
  });
});
