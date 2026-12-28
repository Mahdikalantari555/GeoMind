// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeFormatters } from "@/lib/i18n";

const mocks = vi.hoisted(() => ({
  getDoctor: vi.fn(),
  getWorkspaceStats: vi.fn(),
  probeLlmDoctor: vi.fn(),
  store: {} as Record<string, unknown>,
}));

vi.mock("@/lib/api", () => ({
  getDoctor: mocks.getDoctor,
  getWorkspaceStats: mocks.getWorkspaceStats,
  probeLlmDoctor: mocks.probeLlmDoctor,
  isAdminRequiredError: (err: unknown) => (err as { status?: number } | null)?.status === 403,
}));

vi.mock("@/lib/store", () => ({
  useStore: () => mocks.store,
}));

import { OpsView } from "@/views/OpsView";

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getDoctor.mockResolvedValue({
    ok: false,
    checks: { llm: null, embedding: true, vision: false, sqlite_vec: true },
    details: ["llm=api", "backend=onnx"],
  });
  mocks.getWorkspaceStats.mockResolvedValue({
    assets: 2,
    segments: 14,
    storageBytes: 2048,
    dbBytes: 1024,
    objectsBytes: 1024,
  });
  mocks.probeLlmDoctor.mockResolvedValue({
    provider: "api",
    key_env: "GEOMEMORY_LLM_API_KEY",
    key_configured: true,
    base_url: "https://api.openai.com/v1",
    model_id: "gpt-4o",
    context_window: 128000,
    ok: true,
    reachable: true,
    latency_ms: 145,
    status_code: 200,
  });
  mocks.store = {
    online: true,
    t: (k: string) => k,
    fmt: makeFormatters("en"),
    jobs: [
      {
        id: "j-1",
        kind: "ingest",
        title: "First job",
        status: "running",
        progress: 40,
        steps: [{ label: "parse", done: true }, { label: "embed", done: false }],
        createdAt: 1000,
        updatedAt: 2000,
        logs: [],
      },
      {
        id: "j-2",
        kind: "train",
        title: "Second job",
        status: "complete",
        progress: 100,
        steps: [{ label: "partial_fit", done: true }],
        createdAt: 1000,
        updatedAt: 3000,
        logs: ["[train] finished"],
      },
    ],
    cancelJob: vi.fn(),
    retryJob: vi.fn(),
  };
});

describe("OpsView diagnostics and keyboard access", () => {
  it("renders fallback stage logs when logs are empty and selects rows via keyboard", () => {
    render(<OpsView />);
    expect(screen.getByText(/\[status\] running \(40%\)/)).toBeTruthy();
    expect(screen.getByText(/\[stage\] parse: done/)).toBeTruthy();

    const secondBtn = screen.getByRole("button", { name: /Second job/ });
    secondBtn.focus();
    fireEvent.click(secondBtn);
    expect(screen.getByText(/\[train\] finished/)).toBeTruthy();
  });

  it("reruns diagnostics and probes LLM connection, handling 403 admin errors", async () => {
    render(<OpsView />);
    await waitFor(() => expect(mocks.getDoctor).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: "rerunDiagnostics" }));
    await waitFor(() => expect(mocks.getDoctor).toHaveBeenCalledTimes(2));

    fireEvent.click(screen.getByRole("button", { name: "testLlmConnection" }));
    await waitFor(() => expect(mocks.probeLlmDoctor).toHaveBeenCalledWith(true));
    expect((await screen.findAllByText("llmReachable")).length).toBe(2);
    expect(screen.getByText("145 ms")).toBeTruthy();

    mocks.probeLlmDoctor.mockRejectedValueOnce(Object.assign(new Error("forbidden"), { status: 403 }));
    fireEvent.click(screen.getByRole("button", { name: "testLlmConnection" }));
    expect(await screen.findByText("adminTokenRequired")).toBeTruthy();
  });
});
