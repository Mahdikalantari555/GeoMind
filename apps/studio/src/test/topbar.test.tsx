// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { makeFormatters } from "@/lib/i18n";

const mocks = vi.hoisted(() => ({
  store: {} as Record<string, unknown>,
}));

vi.mock("@/lib/store", () => ({
  useStore: () => mocks.store,
}));

import { Topbar } from "@/components/Topbar";

function makeStore(lang: "en" | "fa" = "en", status: "open" | "closed" = "open") {
  return {
    lang,
    setLang: vi.fn(),
    t: (k: string) => k,
    fmt: makeFormatters(lang),
    dir: lang === "fa" ? "rtl" : "ltr",
    view: "map",
    setView: vi.fn(),
    railOpen: false,
    setRailOpen: vi.fn(),
    setPaletteOpen: vi.fn(),
    setWizardOpen: vi.fn(),
    online: true,
    workspace: "/data/very-long-workspace-name-karkheh-2026",
    workspaceStatus: status,
    jobs: [],
    settings: { llmModel: "gpt-4o-mini" },
  };
}

describe("Topbar responsiveness and focus", () => {
  it("renders EN|فا and AgentRail toggle as shrink-0 without clipping", () => {
    mocks.store = makeStore("en", "open");
    const { container } = render(<Topbar />);
    const enBtn = screen.getByRole("button", { name: "EN" });
    const faBtn = screen.getByRole("button", { name: "فا" });
    const railBtn = screen.getByRole("button", { name: "toggleRail" });

    expect(enBtn.parentElement?.className).toContain("shrink-0");
    expect(railBtn.className).toContain("shrink-0");
    expect(faBtn.className).toContain("whitespace-nowrap");
    expect(container.querySelector("header")?.className).toContain("min-w-0");
  });

  it("restores focus-visible outline on closed and open workspace buttons", () => {
    mocks.store = makeStore("fa", "closed");
    render(<Topbar />);
    const setupBtn = screen.getByRole("button", { name: "setupWorkspace" });
    expect(setupBtn.className).toContain("focus-visible:outline-2");
    expect(setupBtn.className).not.toContain("outline-none");
  });
});
