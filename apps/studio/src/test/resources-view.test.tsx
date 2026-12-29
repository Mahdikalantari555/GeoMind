// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeFormatters } from "@/lib/i18n";

const mocks = vi.hoisted(() => ({
  listUploadCollections: vi.fn(),
  createCollection: vi.fn(),
  archiveCollection: vi.fn(),
  buildIndex: vi.fn(),
  rebuildIndex: vi.fn(),
  refreshLive: vi.fn(),
  toast: vi.fn(),
  startJob: vi.fn(),
  store: {} as Record<string, unknown>,
}));

vi.mock("@/lib/api", () => ({
  isDemo: () => false,
  isAdminRequiredError: (err: unknown) => (err as { status?: number } | null)?.status === 403,
  listUploadCollections: mocks.listUploadCollections,
  createCollection: mocks.createCollection,
  archiveCollection: mocks.archiveCollection,
  buildIndex: mocks.buildIndex,
  rebuildIndex: mocks.rebuildIndex,
}));

vi.mock("@/lib/store", () => ({
  useStore: () => mocks.store,
}));

import { ResourcesView } from "@/views/ResourcesView";

beforeEach(() => {
  vi.clearAllMocks();
  mocks.listUploadCollections.mockResolvedValue([{ id: "col-1", name: "Reports", archived: false }]);
  mocks.createCollection.mockResolvedValue({ id: "col-2", name: "FieldNotes", archived: false });
  mocks.archiveCollection.mockResolvedValue({ archived: true, id: "col-1" });
  mocks.buildIndex.mockResolvedValue({ job_id: "idx-job-1", status: "pending", space_id: "text.onnx.v1" });
  mocks.rebuildIndex.mockResolvedValue({ job_id: "idx-job-2", status: "pending", space_id: "text.onnx.v1" });
  mocks.refreshLive.mockResolvedValue(undefined);
  mocks.store = {
    online: true,
    workspace: "/ws/karkheh",
    workspaceStatus: "open",
    lang: "en",
    dir: "ltr",
    t: (k: string) => k,
    fmt: makeFormatters("en"),
    collections: [{ id: "col-1", name: "Reports", archived: false }],
    indexManifest: { spaceId: "text.onnx.v1", exists: true, totalVectors: 12, totalSegments: 8 },
    assets: [],
    jobs: [],
    refreshLive: mocks.refreshLive,
    toast: mocks.toast,
    startJob: mocks.startJob,
    ingestFiles: vi.fn(),
    ingestDemoFiles: vi.fn(),
    removeAsset: vi.fn(),
    retryJob: vi.fn(),
  };
});

describe("ResourcesView collections and index actions", () => {
  it("creates a collection inline, auto-selects it, and refreshes lists", async () => {
    render(<ResourcesView />);
    await waitFor(() => expect(mocks.listUploadCollections).toHaveBeenCalledTimes(1));

    fireEvent.change(screen.getByLabelText("collectionName"), { target: { value: "FieldNotes" } });
    fireEvent.click(screen.getByRole("button", { name: "createCollection" }));

    await waitFor(() => expect(mocks.createCollection).toHaveBeenCalledWith("FieldNotes", ""));
    await waitFor(() => expect(mocks.refreshLive).toHaveBeenCalled());
    await waitFor(() => expect(mocks.listUploadCollections).toHaveBeenCalledTimes(2));
  });

  it("archives a collection via the accessible Modal dialog", async () => {
    render(<ResourcesView />);
    fireEvent.click(screen.getByRole("button", { name: "archiveCollection Reports" }));
    expect(screen.getByRole("dialog")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "archiveCollection" }));
    await waitFor(() => expect(mocks.archiveCollection).toHaveBeenCalledWith("col-1"));
  });

  it("queues 202 build and rebuild index jobs via startJob", async () => {
    render(<ResourcesView />);
    fireEvent.click(screen.getByRole("button", { name: "buildIndex" }));
    await waitFor(() => expect(mocks.buildIndex).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(mocks.startJob).toHaveBeenCalledWith(
      expect.objectContaining({ id: "idx-job-1", kind: "ingest", title: "buildIndex" }),
      expect.objectContaining({ onDone: expect.any(Function) }),
    ));
    expect(screen.getByText("idx-job-1")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "rebuildIndex" }));
    await waitFor(() => expect(mocks.rebuildIndex).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(mocks.startJob).toHaveBeenCalledWith(
      expect.objectContaining({ id: "idx-job-2", kind: "ingest", title: "rebuildIndex" }),
      expect.objectContaining({ onDone: expect.any(Function) }),
    ));
    expect(screen.getByText("idx-job-2")).toBeTruthy();
  });
});
