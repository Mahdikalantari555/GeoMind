// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { dict } from "@/lib/i18n";

type StreamEvent = {
  event: string;
  text?: string;
  id?: string;
  tool?: string;
  status?: string;
  code?: string;
  message?: string;
  conversationId?: string;
  final?: boolean;
};

const mocks = vi.hoisted(() => ({
  streamAgentChat: vi.fn(),
  getConversation: vi.fn(),
  listPlaybooks: vi.fn(),
  savePlaybook: vi.fn(),
  runPlaybook: vi.fn(),
  setMessages: vi.fn(),
  setConversationId: vi.fn(),
  setAgentDraft: vi.fn(),
  setRailOpen: vi.fn(),
  toast: vi.fn(),
  store: {} as Record<string, unknown>,
  messages: [] as unknown[],
  rerender: () => {},
}));

vi.mock("@/lib/api", () => ({
  streamAgentChat: mocks.streamAgentChat,
  getConversation: mocks.getConversation,
  listPlaybooks: mocks.listPlaybooks,
  runPlaybook: mocks.runPlaybook,
  savePlaybook: mocks.savePlaybook,
  normalizeCitationMarkers: (t: string) => t.replace(/\[S(\d+)\]/g, (_m: string, n: string) => `[${n}]`),
  stripInvalidCitations: (t: string) => ({ text: t, invalid: [] }),
}));

vi.mock("@/lib/store", async () => {
  const React = await import("react");
  return {
    useStore: () => {
      const [, force] = React.useState(0);
      mocks.rerender = () => force((n: number) => n + 1);
      return { ...mocks.store, messages: mocks.messages };
    },
    uid: (p: string) => `${p}-test`,
  };
});

vi.mock("@/views/KnowledgeView", () => ({
  ProvenanceDrawer: () => null,
  renderWithChips: (t: string) => t,
}));

import { AgentRail } from "@/components/AgentRail";

function setStore(overrides: Record<string, unknown> = {}) {
  mocks.messages = [];
  mocks.setMessages.mockImplementation((fn: (m: unknown[]) => unknown[]) => {
    mocks.messages = fn(mocks.messages);
    mocks.rerender();
  });
  mocks.setAgentDraft.mockImplementation((v: string) => {
    mocks.store.agentDraft = v;
    mocks.rerender();
  });
  Object.assign(mocks.store, {
    online: true,
    llmReady: true,
    setMessages: mocks.setMessages,
    agentDraft: "",
    setAgentDraft: mocks.setAgentDraft,
    conversationId: undefined,
    setConversationId: mocks.setConversationId,
    setRailOpen: mocks.setRailOpen,
    settings: { llmModel: "gpt-4o", groundingThreshold: 0.62 },
    lang: "en",
    t: (k: string) => k,
    toast: mocks.toast,
    activeRoi: null,
    ...overrides,
  });
}

const sse = (e: StreamEvent) => e;

beforeEach(() => {
  vi.clearAllMocks();
  mocks.listPlaybooks.mockResolvedValue([]);
  mocks.getConversation.mockResolvedValue({ tool_runs: [] });
  mocks.streamAgentChat.mockResolvedValue(undefined);
  setStore();
});

describe("AgentRail live chat (F-095)", () => {
  it("renders SSE tokens, tool cards and the conversation id handoff", async () => {
    mocks.streamAgentChat.mockImplementation(
      async (_text: string, onEvent: (e: StreamEvent) => void) => {
        onEvent(sse({ event: "conversation", conversationId: "conv-1" }));
        onEvent(sse({ event: "tool_start", id: "tc-1", tool: "geo_search" }));
        onEvent(sse({ event: "tool_end", id: "tc-1", tool: "geo_search", status: "ok (2 citations)" }));
        onEvent(sse({ event: "message", text: "Grounded [S1] answer", final: true }));
        onEvent(sse({ event: "done" }));
      },
    );
    mocks.getConversation.mockResolvedValue({
      tool_runs: [{
        id: "tc-1", tool: "geo_search", args_json: '{"q":"et"}', status: "ok",
        latency_ms: 42, error: null, from_cache: false,
      }],
    });

    render(<AgentRail />);
    fireEvent.change(screen.getByPlaceholderText("typeMessage"), { target: { value: "What is ET?" } });
    fireEvent.click(screen.getByRole("button", { name: /Send message/ }));

    await waitFor(() => expect(mocks.streamAgentChat).toHaveBeenCalledTimes(1));
    expect(mocks.setConversationId).toHaveBeenCalledWith("conv-1");
    expect(screen.getByText("Grounded [1] answer")).toBeTruthy();
    await waitFor(() => expect(screen.getByText("geo_search")).toBeTruthy());
    await waitFor(() => expect(mocks.getConversation).toHaveBeenCalledWith("conv-1"));
    await waitFor(() => expect(screen.getByText("42 ms")).toBeTruthy());
  });

  it("sets the degraded state when the gateway reports no LLM", async () => {
    mocks.streamAgentChat.mockImplementation(
      async (_text: string, onEvent: (e: StreamEvent) => void) => {
        onEvent(sse({ event: "error", code: "agent_not_ready", message: "Agent not initialized" }));
        onEvent(sse({ event: "done" }));
      },
    );
    render(<AgentRail />);
    fireEvent.change(screen.getByPlaceholderText("typeMessage"), { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: /Send message/ }));

    await waitFor(() => {
      const matches = screen.getAllByText("Agent not initialized");
      expect(matches).toHaveLength(2);
      expect(matches.some((el) => el.tagName === "DIV")).toBe(true);
      expect(matches.some((el) => el.tagName === "LI")).toBe(true);
    });
    expect(screen.getByText("configureLlm")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /savePlaybook/ })).toBeNull();
  });

  it("hides savePlaybook on error caveats and shows em-dash when llmModel is empty", async () => {
    setStore({ settings: { llmModel: "", groundingThreshold: 0.62 } });
    mocks.messages = [
      { id: "m1", role: "agent", text: "Request failed", caveats: ["Upstream timeout"] },
    ];
    render(<AgentRail />);
    expect(screen.getByText("—")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /savePlaybook/ })).toBeNull();
  });

  it("renders a mobile close button that closes the rail", () => {
    render(<AgentRail />);
    fireEvent.click(screen.getByRole("button", { name: "closePanel" }));
    expect(mocks.setRailOpen).toHaveBeenCalledWith(false);
  });

  it("never uses a scripted reply when the gateway is offline", async () => {
    setStore({ online: false });
    render(<AgentRail />);
    fireEvent.change(screen.getByPlaceholderText("typeMessage"), { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: /Send message/ }));
    expect(mocks.streamAgentChat).not.toHaveBeenCalled();
    expect(mocks.toast).toHaveBeenCalledWith("gatewayOfflineHint", "bad");
  });

  it("isolates Latin tokens in RTL suggestion pills without BiDi control characters", async () => {
    const prompt = dict.fa.suggestEt;
    setStore({
      lang: "fa",
      dir: "rtl",
      t: (k: keyof typeof dict.fa) => dict.fa[k],
    });
    render(<AgentRail />);
    const pill = screen.getByRole("button", { name: /METRIC/ });
    expect(pill.getAttribute("dir")).toBe("rtl");
    const bdi = pill.querySelector("bdi");
    expect(bdi?.getAttribute("dir")).toBe("ltr");
    expect(bdi?.textContent).toBe("METRIC");
    expect(prompt).not.toMatch(/[\u2066-\u2069\u202a-\u202e\u200e\u200f]/);
    fireEvent.click(pill);
    await waitFor(() => expect(mocks.streamAgentChat).toHaveBeenCalledWith(prompt, expect.any(Function), undefined, expect.any(AbortSignal)));
  });
});
