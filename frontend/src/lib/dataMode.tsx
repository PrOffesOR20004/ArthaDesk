"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { API_BASE, apiFetch } from "@/lib/api";

export type DataMode = "GROWW_LIVE" | "DEMO_FEED" | "HISTORICAL" | "SIMULATION";

export interface DataModeInfo {
  mode: DataMode;
  label: string;
  provider_name: string;
  data_classification: string;
  badge: string;
  is_delayed: boolean;
  delay_minutes: number | null;
  delay_disclosure: string;
  live_actionable: boolean;
  stored_quote_symbols?: number;
  stored_candles?: number;
  last_updated_at?: string | null;
}

export interface DemoPollerStatus {
  enabled: boolean;
  interval_seconds: number;
  allowed_intervals: number[];
  provider_name: string;
  delay_disclosure: string;
  provider_health: string;
  observation_status: string;
  data_freshness: string;
  feed_status: string;
  market_phase: {
    phase: string;
    display_label?: string;
    is_open: boolean;
    reason?: string;
    ist_time?: string;
    next_session_open_ist?: string;
  };
  in_flight: boolean;
  active_loop_count: number;
  last_successful_retrieval_at: string | null;
  latest_observation_at: string | null;
  last_new_observation_at: string | null;
  last_price_change_at: string | null;
  next_scheduled_refresh_at: string | null;
  next_refresh_countdown_sec: number | null;
  last_error: string | null;
  consecutive_failures: number;
  backoff_until: string | null;
  last_cycle_refreshed: number;
  last_cycle_new: number;
  last_cycle_unchanged: number;
  last_cycle_price_changed: number;
  last_cycle_failed: number;
  cumulative_new_observations: number;
  cumulative_unchanged_observations: number;
  total_cycles_executed: number;
  automatic_cycles_executed: number;
  watchlist: string[];
  recent_cycles: any[];
}

export interface LiveTickEntry {
  symbol: string;
  exchange: string;
  ltp: number;
  provider_timestamp: string;
  received_at: string;
  is_index?: boolean;
}

interface DataModeContextValue {
  mode: DataMode;
  modeInfo: DataModeInfo | null;
  providers: Record<string, DataModeInfo>;
  pollerStatus: DemoPollerStatus | null;
  wsConnected: boolean;
  liveTicks: Record<string, LiveTickEntry>;
  tabVisible: boolean;
  loading: boolean;
  syncing: boolean;
  version: number;
  setMode: (next: DataMode) => Promise<void>;
  refreshMode: () => Promise<void>;
  refreshPollerStatus: () => Promise<void>;
  updatePollerConfig: (cfg: { enabled?: boolean; interval_seconds?: number; watchlist?: string[] }) => Promise<any>;
  triggerPollCycle: (opts?: { forceWhenClosed?: boolean; include5mCandles?: boolean }) => Promise<any>;
  syncDemoWatchlist: (opts?: { useStage1?: boolean; intervals?: string[] }) => Promise<any>;
  seedSimFixtures: () => Promise<any>;
}

const DEFAULT_INFO: DataModeInfo = {
  mode: "GROWW_LIVE",
  label: "GROWW LIVE",
  provider_name: "Groww Official Trading API",
  data_classification: "LIVE",
  badge: "LIVE",
  is_delayed: false,
  delay_minutes: 0,
  delay_disclosure: "Official Groww live market data (requires active Groww Trading API Market Data entitlement).",
  live_actionable: true,
};

const DataModeContext = createContext<DataModeContextValue>({
  mode: "GROWW_LIVE",
  modeInfo: DEFAULT_INFO,
  providers: {},
  pollerStatus: null,
  wsConnected: false,
  liveTicks: {},
  tabVisible: true,
  loading: true,
  syncing: false,
  version: 0,
  setMode: async () => {},
  refreshMode: async () => {},
  refreshPollerStatus: async () => {},
  updatePollerConfig: async () => null,
  triggerPollCycle: async () => null,
  syncDemoWatchlist: async () => null,
  seedSimFixtures: async () => null,
});

export function DataModeProvider({ children }: { children: React.ReactNode }) {
  const [mode, setModeState] = useState<DataMode>("GROWW_LIVE");
  const [modeInfo, setModeInfo] = useState<DataModeInfo | null>(DEFAULT_INFO);
  const [providers, setProviders] = useState<Record<string, DataModeInfo>>({});
  const [pollerStatus, setPollerStatus] = useState<DemoPollerStatus | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [liveTicks, setLiveTicks] = useState<Record<string, LiveTickEntry>>({});
  const [tabVisible, setTabVisible] = useState(true);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [version, setVersion] = useState(0);
  const inFlightStatusRef = useRef(false);

  const refreshMode = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/data-mode");
      const m = (res.active_mode || "GROWW_LIVE") as DataMode;
      setModeState(m);
      setModeInfo(res.active_mode_info || DEFAULT_INFO);
      setProviders(res.providers || {});
    } catch {
      // Backend offline handled gracefully
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshPollerStatus = useCallback(async () => {
    if (inFlightStatusRef.current) return;
    inFlightStatusRef.current = true;
    try {
      const st = await apiFetch<DemoPollerStatus>("/api/v1/demo/poller/status");
      setPollerStatus(st);
    } catch {
      // Handled gracefully
    } finally {
      inFlightStatusRef.current = false;
    }
  }, []);

  useEffect(() => {
    refreshMode();
    refreshPollerStatus();
  }, [refreshMode, refreshPollerStatus]);

  // Tab visibility awareness: pause unnecessary client polls when tab is hidden, resume when visible
  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisibility = () => {
      const vis = document.visibilityState === "visible";
      setTabVisible(vis);
      if (vis) {
        refreshMode();
        refreshPollerStatus();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, [refreshMode, refreshPollerStatus]);

  // Lightweight status refresh ONLY when DEMO_FEED is active and tab is visible (no duplicate loops)
  useEffect(() => {
    if (mode !== "DEMO_FEED" || !tabVisible) return;
    const id = setInterval(() => {
      refreshPollerStatus();
    }, 15000);
    return () => clearInterval(id);
  }, [mode, tabVisible, refreshPollerStatus]);

  // Single WebSocket connection to /ws/market so dashboards auto-update when DEMO_FEED_UPDATE arrives
  useEffect(() => {
    if (typeof window === "undefined") return;
    let closed = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (closed) return;
      try {
        const wsUrl = API_BASE.replace(/^http/, "ws") + "/ws/market";
        ws = new WebSocket(wsUrl);
        ws.onopen = () => {
          if (!closed) setWsConnected(true);
        };
        ws.onmessage = (evt) => {
          try {
            const msg = JSON.parse(evt.data);
            if (msg?.type === "DEMO_POLLER_STATUS" && msg.payload) {
              setPollerStatus(msg.payload);
            } else if (msg?.type === "DEMO_FEED_UPDATE") {
              refreshPollerStatus();
              refreshMode();
              const newCount = msg.payload?.new_observations_count ?? msg.payload?.new_observations ?? 0;
              const barsCount = msg.payload?.candles_inserted_new ?? msg.payload?.candles_added ?? 0;
              if (newCount > 0 || barsCount > 0) {
                setVersion((v) => v + 1);
              }
            } else if (msg?.type === "GROWW_WS_TICK" && msg.symbol && typeof msg.ltp === "number") {
              setLiveTicks((prev) => ({
                ...prev,
                [String(msg.symbol).toUpperCase()]: {
                  symbol: String(msg.symbol).toUpperCase(),
                  exchange: String(msg.exchange || "NSE"),
                  ltp: Number(msg.ltp),
                  provider_timestamp: String(msg.provider_timestamp || ""),
                  received_at: String(msg.received_at || ""),
                  is_index: Boolean(msg.is_index),
                },
              }));
            } else if (msg?.type === "GROWW_LIVE_QUOTE_REFRESH" || msg?.type === "UNIVERSE_SCAN_UPDATE") {
              refreshMode();
              setVersion((v) => v + 1);
            } else if (msg?.type === "PROACTIVE_INSIGHT" && msg.data) {
              if (typeof window !== "undefined") {
                window.dispatchEvent(new CustomEvent("arthadesk:proactive_insight", { detail: msg.data }));
              }
            }
          } catch {
            // ignore non-JSON frames
          }
        };
        ws.onclose = () => {
          if (!closed) {
            setWsConnected(false);
            reconnectTimer = setTimeout(connect, 10000);
          }
        };
        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        // WebSocket unavailable
      }
    };
    connect();

    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) ws.close();
    };
  }, [refreshMode, refreshPollerStatus]);

  const setMode = useCallback(
    async (next: DataMode) => {
      setModeState(next);
      try {
        await apiFetch("/api/v1/data-mode", {
          method: "PUT",
          body: JSON.stringify({ mode: next }),
        });
        await Promise.all([refreshMode(), refreshPollerStatus()]);
        setVersion((v) => v + 1);
      } catch {
        await refreshMode();
      }
    },
    [refreshMode, refreshPollerStatus]
  );

  const updatePollerConfig = useCallback(
    async (cfg: { enabled?: boolean; interval_seconds?: number; watchlist?: string[] }) => {
      const st = await apiFetch<DemoPollerStatus>("/api/v1/demo/poller/config", {
        method: "PUT",
        body: JSON.stringify(cfg),
      });
      setPollerStatus(st);
      return st;
    },
    []
  );

  const triggerPollCycle = useCallback(
    async (opts?: { forceWhenClosed?: boolean; include5mCandles?: boolean }) => {
      setSyncing(true);
      try {
        const res = await apiFetch("/api/v1/demo/poller/trigger", {
          method: "POST",
          body: JSON.stringify({
            force_when_closed: Boolean(opts?.forceWhenClosed),
            include_5m_candles: opts?.include5mCandles ?? true,
          }),
        });
        if (res?.poller_status) setPollerStatus(res.poller_status);
        await refreshMode();
        setVersion((v) => v + 1);
        return res;
      } finally {
        setSyncing(false);
      }
    },
    [refreshMode]
  );

  const syncDemoWatchlist = useCallback(
    async (opts?: { useStage1?: boolean; intervals?: string[] }) => {
      setSyncing(true);
      try {
        const res = await apiFetch("/api/v1/demo/sync-watchlist", {
          method: "POST",
          body: JSON.stringify({
            include_indices: true,
            intervals: opts?.intervals || ["5m", "1d"],
            use_stage1_universe: Boolean(opts?.useStage1),
          }),
        });
        await Promise.all([refreshMode(), refreshPollerStatus()]);
        setVersion((v) => v + 1);
        return res;
      } finally {
        setSyncing(false);
      }
    },
    [refreshMode, refreshPollerStatus]
  );

  const seedSimFixtures = useCallback(async () => {
    setSyncing(true);
    try {
      const res = await apiFetch("/api/v1/simulation/seed-fixture", { method: "POST" });
      await refreshMode();
      setVersion((v) => v + 1);
      return res;
    } finally {
      setSyncing(false);
    }
  }, [refreshMode]);

  return (
    <DataModeContext.Provider
      value={{
        mode,
        modeInfo,
        providers,
        pollerStatus,
        wsConnected,
        liveTicks,
        tabVisible,
        loading,
        syncing,
        version,
        setMode,
        refreshMode,
        refreshPollerStatus,
        updatePollerConfig,
        triggerPollCycle,
        syncDemoWatchlist,
        seedSimFixtures,
      }}
    >
      {children}
    </DataModeContext.Provider>
  );
}

export function useDataMode(): DataModeContextValue {
  return useContext(DataModeContext);
}
