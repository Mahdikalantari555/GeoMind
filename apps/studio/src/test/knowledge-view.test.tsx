// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeFormatters } from "@/lib/i18n";

const mocks = vi.hoisted(() => ({
  store: {} as Record<string, unknown>,
}));

vi.mock("@/lib/store", () => ({
  useStore: () => mocks.store,
}));

import { hitToPassage } from "@/lib/api";
import { KnowledgeView, ProvenanceDrawer } from "@/views/KnowledgeView";

beforeEach(() => {
  mocks.store = {
    lang: "en",
    t: (k: string) => k,
    fmt: makeFormatters("en"),
    online: true,
    settings: { llmUrl: "", groundingThreshold: 0.62 },
    collections: [],
    questionDraft: "",
    setQuestionDraft: vi.fn(),
    paletteHit: null,
    setPaletteHit: vi.fn(),
    setView: vi.fn(),
    requestFly: vi.fn(),
    toast: vi.fn(),
  };
});

describe("KnowledgeView and hitToPassage", () => {
  it("extracts basename from locator file/path/filename and falls back to segment", () => {
    expect(
      hitToPassage({ id: "s1", score: 0.8, text: "t", locator: { file: "/data/reports/hydro.pdf" }, metadata: {} }).assetName,
    ).toBe("hydro.pdf");
    expect(
      hitToPassage({ id: "s2", score: 0.7, text: "t", locator: { path: "C:\\ws\\salinity.txt" }, metadata: {} }).assetName,
    ).toBe("salinity.txt");
    expect(
      hitToPassage({ id: "s3", score: 0.6, text: "t", locator: { filename: "basin.csv" }, metadata: {} }).assetName,
    ).toBe("basin.csv");
    expect(
      hitToPassage({ id: "s4", score: 0.5, text: "t", locator: {}, metadata: {} }).assetName,
    ).toBe("segment");
  });

  it("renders passage.id with break-all in ProvenanceDrawer", () => {
    render(
      <ProvenanceDrawer
        passage={{ id: "seg-very-long-identifier-without-spaces-1234567890", assetId: "a1", assetName: "doc.pdf", text: "body", score: 0.9 }}
        index={0}
        onClose={vi.fn()}
      />,
    );
    const idEl = screen.getByText("seg-very-long-identifier-without-spaces-1234567890");
    expect(idEl.className).toContain("break-all");
  });

  it("labels dateRange as role=group and labels search input", () => {
    render(<KnowledgeView />);
    expect(screen.getByRole("group", { name: "dateRange" })).toBeTruthy();
    expect(screen.getByLabelText("ask")).toBeTruthy();
  });
});
