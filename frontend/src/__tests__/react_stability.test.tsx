import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, act, fireEvent, cleanup } from "@testing-library/react";

// Mock Next.js navigation & Link cleanly for jsdom tests
const mockPush = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push: mockPush, replace: mockPush, back: vi.fn(), prefetch: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: any) => React.createElement("a", { href, ...rest }, children),
}));
// Stub floating AI drawer so AppShell tests focus strictly on shell/clock/provider stability
vi.mock("@/components/ArthaDeskAI", () => ({
  ArthaDeskAI: () => React.createElement("div", { "data-testid": "ai-stub" }),
}));

import { DataModeProvider, useDataMode, useSymbolTick, useLiveTicks, LiveTickStore } from "@/lib/dataMode";
import { AppShell } from "@/components/AppShell";
import IntradayTradingDeskPage from "@/app/desk/page";

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  url: string;
  readyState: number = MockWebSocket.CONNECTING;
  onopen: ((ev: any) => void) | null = null;
  onmessage: ((ev: any) => void) | null = null;
  onclose: ((ev: any) => void) | null = null;
  onerror: ((ev: any) => void) | null = null;
  closedCount = 0;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  simulateOpen() {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.({});
  }

  simulateMessage(data: unknown) {
    const raw = typeof data === "string" ? data : JSON.stringify(data);
    this.onmessage?.({ data: raw });
  }

  simulateClose() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({});
  }

  close() {
    this.closedCount += 1;
    this.readyState = MockWebSocket.CLOSED;
  }
}

describe("v0.7.5 React Stability & Maximum Update Depth Regression Suite", () => {
  const originalWebSocket = globalThis.WebSocket;
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    MockWebSocket.instances = [];
    (globalThis as any).WebSocket = MockWebSocket;
    globalThis.fetch = vi.fn(async (input: any) => {
      const url = String(input);
      let body: any = {};
      if (url.includes("/api/v1/data-mode")) {
        body = {
          active_mode: "GROWW_LIVE",
          active_mode_info: {
            mode: "GROWW_LIVE",
            label: "GROWW LIVE",
            provider_name: "Groww Official Trading API",
            data_classification: "LIVE",
            badge: "LIVE",
            is_delayed: false,
            delay_minutes: 0,
            delay_disclosure: "Official Groww live market data",
            live_actionable: true,
          },
          providers: {},
        };
      } else if (url.includes("/api/v1/demo/poller/status")) {
        body = {
          enabled: false,
          interval_seconds: 60,
          allowed_intervals: [30, 60, 120],
          provider_name: "Yahoo",
          delay_disclosure: "",
          provider_health: "IDLE",
          observation_status: "IDLE",
          data_freshness: "STALE",
          feed_status: "IDLE",
          market_phase: { phase: "CLOSED", display_label: "CLOSED / OVERNIGHT", is_open: false },
          in_flight: false,
          active_loop_count: 1,
          watchlist: [],
          recent_cycles: [],
        };
      } else if (url.includes("/api/v1/health")) {
        body = { status: "ok", market_phase: { phase: "CLOSED", display_label: "CLOSED / OVERNIGHT", is_open: false } };
      } else if (url.includes("/api/v1/groww/status")) {
        body = { status: "CONNECTED" };
      } else if (url.includes("/api/v1/workspace/alerts")) {
        body = { unacknowledged_count: 0 };
      } else if (url.includes("/api/v1/strategies/ranking")) {
        body = {
          current_regime: "SIDEWAYS",
          data_mode_info: { badge: "LIVE" },
          coverage: { universe_total: 100, stocks_scanned: 10, data_coverage_pct: 10.0, missing_instruments_count: 90 },
          rankings: {
            best_buy_candidates: [
              {
                symbol: "BELRISE",
                reference_price: 185.5,
                composite_score: 42,
                ml_approval_status: "MODEL NOT VALIDATED",
                long_strategy_hits: [{ strategy: "orb_breakout_v1", state: "CONFIRMED BY RULES", stop_loss: 181.0, target_2: 194.5 }],
                supporting_reasons: ["Completed 5m breakout above ORH"],
              },
            ],
            best_short_candidates: [],
            watchlist: [],
            avoid_today: [],
            existing_holdings_action_required: [],
          },
        };
      } else if (url.includes("/api/v1/paper/dashboard")) {
        body = { positions: [] };
      }
      return {
        ok: true,
        status: 200,
        json: async () => body,
      } as any;
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    (globalThis as any).WebSocket = originalWebSocket;
    globalThis.fetch = originalFetch;
  });

  it("LiveTickStore ignores identical ticks and invalid values while batching bursts cleanly", () => {
    vi.useFakeTimers();
    const store = new LiveTickStore(200);
    const allSpy = vi.fn();
    const relSpy = vi.fn();
    const tcsSpy = vi.fn();
    store.subscribe(allSpy);
    store.subscribeSymbol("RELIANCE", relSpy);
    store.subscribeSymbol("TCS", tcsSpy);

    expect(store.ingest({ symbol: "RELIANCE", exchange: "NSE", ltp: -5, provider_timestamp: "t1", received_at: "r1" })).toBe(false);
    expect(store.ingest({ symbol: "RELIANCE", exchange: "NSE", ltp: Number.NaN, provider_timestamp: "t1", received_at: "r1" })).toBe(false);

    // 100 rapid ticks coalesce into ONE flush notification
    for (let i = 0; i < 100; i++) {
      store.ingest({ symbol: "RELIANCE", exchange: "NSE", ltp: 1300 + i * 0.05, provider_timestamp: `t${i}`, received_at: "r" });
    }
    expect(allSpy).toHaveBeenCalledTimes(0);
    vi.advanceTimersByTime(250);
    expect(allSpy).toHaveBeenCalledTimes(1);
    expect(relSpy).toHaveBeenCalledTimes(1);
    expect(tcsSpy).toHaveBeenCalledTimes(0);
    expect(store.getSymbolTick("RELIANCE")?.ltp).toBeCloseTo(1304.95, 2);

    // Identical value must NOT re-trigger listeners
    const changed = store.ingest({ symbol: "RELIANCE", exchange: "NSE", ltp: store.getSymbolTick("RELIANCE")!.ltp, provider_timestamp: "t99", received_at: "r2" });
    expect(changed).toBe(false);
    vi.advanceTimersByTime(300);
    expect(allSpy).toHaveBeenCalledTimes(1);
    expect(relSpy).toHaveBeenCalledTimes(1);
  });

  it("DataModeProvider + AppShell survive 200 rapid WS ticks and 60s clock ticks without re-render storms or depth errors", async () => {
    vi.useFakeTimers();
    const consoleErr = vi.spyOn(console, "error").mockImplementation(() => {});

    let childRenderCount = 0;
    let relianceRenderCount = 0;
    let tcsRenderCount = 0;

    function StaticChild() {
      childRenderCount += 1;
      const { mode } = useDataMode();
      return React.createElement("div", { "data-testid": "static-child" }, mode);
    }

    function RelianceTicker() {
      relianceRenderCount += 1;
      const tick = useSymbolTick("RELIANCE");
      return React.createElement("div", { "data-testid": "rel-ltp" }, tick ? String(tick.ltp) : "none");
    }

    function TcsTicker() {
      tcsRenderCount += 1;
      const tick = useSymbolTick("TCS");
      return React.createElement("div", { "data-testid": "tcs-ltp" }, tick ? String(tick.ltp) : "none");
    }

    const { getByTestId, unmount } = render(
      React.createElement(
        AppShell,
        null,
        React.createElement(StaticChild),
        React.createElement(RelianceTicker),
        React.createElement(TcsTicker)
      )
    );

    // Let initial microtasks & WS open settle
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(MockWebSocket.instances.length).toBe(1);
    const ws = MockWebSocket.instances[0];
    await act(async () => {
      ws.simulateOpen();
    });

    const childCountAfterBoot = childRenderCount;
    const tcsCountAfterBoot = tcsRenderCount;

    // Fire 200 rapid GROWW_WS_TICK messages (RELIANCE + malformed frames + identical frames)
    await act(async () => {
      ws.simulateMessage("NOT_JSON{{{");
      ws.simulateMessage({ type: "GROWW_WS_TICK", symbol: "RELIANCE", ltp: "bad" });
      for (let i = 0; i < 200; i++) {
        ws.simulateMessage({
          type: "GROWW_WS_TICK",
          symbol: "RELIANCE",
          exchange: "NSE",
          ltp: 1350 + (i % 10) * 0.25,
          provider_timestamp: `2026-12-21T10:00:${String(i % 60).padStart(2, "0")}+05:30`,
        });
      }
      vi.advanceTimersByTime(300);
    });

    expect(getByTestId("rel-ltp").textContent).toBe("1352.25");
    expect(getByTestId("tcs-ltp").textContent).toBe("none");
    // StaticChild & TcsTicker must NOT have re-rendered due to RELIANCE ticks!
    expect(childRenderCount).toBe(childCountAfterBoot);
    expect(tcsRenderCount).toBe(tcsCountAfterBoot);
    expect(relianceRenderCount).toBeLessThanOrEqual(4);

    // Advance IST clock by 60 full seconds -> ISTClock updates, StaticChild MUST NOT re-render!
    const clockBefore = getByTestId("ist-clock").textContent;
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    expect(getByTestId("ist-clock").textContent).toContain("IST");
    expect(getByTestId("ist-clock").textContent).not.toBe("");
    // Allow minor initial poll check, but definitely ZERO per-second child renders (not 60!)
    expect(childRenderCount - childCountAfterBoot).toBeLessThan(3);

    // Verify zero duplicate WebSocket connections created across 60s of ticks + clock updates
    expect(MockWebSocket.instances.length).toBe(1);

    // Simulate WebSocket disconnect -> bounded backoff reconnect -> zero duplicates
    await act(async () => {
      ws.simulateClose();
    });
    // Should not reconnect immediately at 1000ms (initial backoff is 2000ms)
    await act(async () => {
      vi.advanceTimersByTime(1000);
    });
    expect(MockWebSocket.instances.length).toBe(1);

    // At 2100ms, exactly 1 reconnect attempt occurs
    await act(async () => {
      vi.advanceTimersByTime(1200);
    });
    expect(MockWebSocket.instances.length).toBe(2);
    const ws2 = MockWebSocket.instances[1];

    // Unmount cleanly closes active socket and cancels pending timers
    unmount();
    expect(ws2.closedCount).toBeGreaterThanOrEqual(1);

    // Zero React Maximum update depth errors logged
    const depthErrors = consoleErr.mock.calls.filter((args) =>
      args.some((a) => String(a).includes("Maximum update depth"))
    );
    expect(depthErrors).toHaveLength(0);
    consoleErr.mockRestore();
  });

  it("useLiveTicks receives valid ticks and Desk Load Plan populates & scrolls to the trade form", async () => {
    const scrollMock = vi.fn();
    Element.prototype.scrollIntoView = scrollMock;

    function TickReader() {
      const ticks = useLiveTicks();
      return React.createElement("div", { "data-testid": "tick-count" }, String(Object.keys(ticks).length));
    }

    const { findByText, getByDisplayValue, getByTestId } = render(
      <DataModeProvider tickFlushMs={10}>
        <TickReader />
        <IntradayTradingDeskPage />
      </DataModeProvider>
    );

    const loadBtn = await findByText("Load Plan");
    fireEvent.click(loadBtn);

    expect((getByDisplayValue("BELRISE") as HTMLInputElement).value).toBe("BELRISE");
    expect((getByDisplayValue("185.5") as HTMLInputElement).value).toBe("185.5");
    expect(scrollMock).toHaveBeenCalledTimes(1);
    expect(getByTestId("tick-count").textContent).toBe("0");
  });
});
