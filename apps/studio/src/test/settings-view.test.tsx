// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeFormatters } from "@/lib/i18n";

const mocks = vi.hoisted(() => ({
  getDoctor: vi.fn(),
  getEnvOverrides: vi.fn(),
  setEnvOverrides: vi.fn(),
  listModels: vi.fn(),
  downloadModel: vi.fn(),
  downloadVisionModel: vi.fn(),
  updateWorkspaceSettings: vi.fn(),
  refreshWorkspace: vi.fn(),
  refreshLive: vi.fn(),
  closeWorkspaceAction: vi.fn(),
  updateSettings: vi.fn(),
  setLang: vi.fn(),
  setTheme: vi.fn(),
  toast: vi.fn(),
  startJob: vi.fn(),
  store: {} as Record<string, unknown>,
}));

vi.mock("@/components/ProviderPicker", () => ({
  ProviderPicker: () => <div data-testid="provider-picker">ProviderPicker</div>,
}));

vi.mock("@/lib/api", () => ({
  API_BASE: "",
  gatewayConfigured: true,
  isAdminRequiredError: (err: unknown) => (err as { status?: number } | null)?.status === 403,
  getDoctor: mocks.getDoctor,
  getEnvOverrides: mocks.getEnvOverrides,
  setEnvOverrides: mocks.setEnvOverrides,
  listModels: mocks.listModels,
  downloadModel: mocks.downloadModel,
  downloadVisionModel: mocks.downloadVisionModel,
  updateWorkspaceSettings: mocks.updateWorkspaceSettings,
}));

vi.mock("@/lib/store", () => ({
  useStore: () => mocks.store,
}));

import { SettingsView } from "@/views/SettingsView";

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getDoctor.mockResolvedValue({
    ok: true,
    checks: {},
    details: [],
    capabilities: {
      vision_installed: false,
      opendataloader_installed: false,
      qdrant_installed: false,
      lancedb_installed: true,
      sqlite_vec_installed: true,
    },
  });
  mocks.getEnvOverrides.mockResolvedValue({ HF_ENDPOINT: "https://hf.mirror", HF_HOME: null, GEOMEMORY_EMBEDDING_ROOT: null });
  mocks.setEnvOverrides.mockResolvedValue({ applied: {}, ignored: [] });
  mocks.listModels.mockResolvedValue([
    { id: "onnx:mini", name: "Xenova/all-MiniLM-L6-v2", backend: "onnx", size_bytes: 20_000_000, downloaded: false },
  ]);
  mocks.downloadModel.mockResolvedValue({ job_id: "dl-1", model_name: "Xenova/all-MiniLM-L6-v2", backend: "onnx" });
  mocks.updateWorkspaceSettings.mockResolvedValue({});
  mocks.refreshWorkspace.mockResolvedValue(undefined);
  mocks.refreshLive.mockResolvedValue(undefined);
  mocks.store = {
    lang: "en",
    setLang: mocks.setLang,
    theme: "system",
    setTheme: mocks.setTheme,
    resolvedTheme: "light",
    t: (k: string) => k,
    fmt: makeFormatters("en"),
    online: true,
    workspace: "/ws/karkheh",
    workspaceStatus: "open",
    indexManifest: { spaceId: "text.onnx.v1", exists: true },
    settings: {
      workspaceName: "karkheh",
      workspaceLanguage: "en",
      offline: false,
      llmUrl: "https://api.openai.com/v1",
      llmModel: "gpt-4o",
      density: "compact",
      groundingThreshold: 0.62,
      classifierThreshold: 0.62,
      embeddingProvider: "onnx",
      embeddingBackend: "onnx",
      onnxModelName: "Xenova/all-MiniLM-L6-v2",
      batchSize: 32,
      threadCount: 4,
      llmContextWindow: 128000,
      vectorBackend: "sqlite-vec",
      pdfParser: "auto",
    },
    updateSettings: mocks.updateSettings,
    refreshWorkspace: mocks.refreshWorkspace,
    refreshLive: mocks.refreshLive,
    closeWorkspaceAction: mocks.closeWorkspaceAction,
    toast: mocks.toast,
    startJob: mocks.startJob,
  };
});

describe("SettingsView overhaul", () => {
  it("submits explicit settings patch and refreshes workspace", async () => {
    render(<SettingsView />);
    fireEvent.click(screen.getByRole("button", { name: "settingsSave" }));

    await waitFor(() => expect(mocks.updateWorkspaceSettings).toHaveBeenCalledTimes(1));
    expect(mocks.updateWorkspaceSettings.mock.calls[0][0]).toMatchObject({
      name: "karkheh",
      embedding_provider: "onnx",
      batch_size: 32,
      thread_count: 4,
    });
    expect(mocks.refreshWorkspace).toHaveBeenCalled();
  });

  it("validates advanced bounds and surfaces 403 admin errors", async () => {
    render(<SettingsView />);
    fireEvent.click(screen.getByRole("button", { name: "settingsAdvanced" }));

    const batchInput = screen.getByLabelText(/settingsBatchSize/);
    fireEvent.change(batchInput, { target: { value: "5000" } });
    fireEvent.click(screen.getByRole("button", { name: "settingsSave" }));
    expect(await screen.findByText("settingsValidationError")).toBeTruthy();
    expect(mocks.updateWorkspaceSettings).not.toHaveBeenCalled();

    fireEvent.change(batchInput, { target: { value: "64" } });
    mocks.updateWorkspaceSettings.mockRejectedValueOnce(Object.assign(new Error("forbidden"), { status: 403 }));
    fireEvent.click(screen.getByRole("button", { name: "settingsSave" }));
    expect(await screen.findByText("adminTokenRequired")).toBeTruthy();
  });

  it("guards model download when offline mode is enabled and saves process-local env overrides", async () => {
    mocks.store.settings = { ...(mocks.store.settings as Record<string, unknown>), offline: true };
    render(<SettingsView />);
    fireEvent.click(screen.getByRole("button", { name: "settingsScanModels" }));
    await waitFor(() => expect(screen.getByText("Xenova/all-MiniLM-L6-v2")).toBeTruthy());
    const dlBtn = screen.getByRole("button", { name: "download" }) as HTMLButtonElement;
    expect(dlBtn.disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "settingsAdvanced" }));
    expect(screen.getByText("settingsEnvOverridesHint")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "settingsSaveEnv" }));
    await waitFor(() => expect(mocks.setEnvOverrides).toHaveBeenCalled());
  });

  it("switches theme between system, light, and dark", () => {
    render(<SettingsView />);
    expect(screen.getByRole("button", { name: /themeSystem \(themeCurrentlyLight\)/ }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: /themeDark/ }));
    expect(mocks.setTheme).toHaveBeenCalledWith("dark");
    fireEvent.click(screen.getByRole("button", { name: /themeLight/ }));
    expect(mocks.setTheme).toHaveBeenCalledWith("light");
    fireEvent.click(screen.getByRole("button", { name: /themeSystem/ }));
    expect(mocks.setTheme).toHaveBeenCalledWith("system");
  });

  it("omits current system label when an explicit theme override is active", () => {
    mocks.store.theme = "dark";
    mocks.store.resolvedTheme = "dark";
    render(<SettingsView />);
    const sysBtn = screen.getByRole("button", { name: "themeSystem" });
    expect(sysBtn.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByRole("button", { name: "themeDark" }).getAttribute("aria-pressed")).toBe("true");
  });
});
