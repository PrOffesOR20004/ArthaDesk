"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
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
  stale?: boolean;
}

/**
 * Isolated, batched external store for high-frequency WebSocket market ticks.
 *
 * Keeping tick state outside DataModeProvider's React state prevents high-frequency
 * GROWW_WS_TICK bursts from re-rendering AppShell, navigation, and every page on
 * every tick (which previously caused React "Maximum update depth exceeded").
 */
export class LiveTickStore {
  private snapshot: Record<string, LiveTickEntry> = {};
  private pending: Record<string, LiveTickEntry> = {};
  private listeners = new Set<() => void>();
  private symbolListeners = new Map<string, Set<() => void>>();
  private flushTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly flushIntervalMs: number;

  constructor(flushIntervalMs = 200) {
    this.flushIntervalMs = flushIntervalMs;
  }

  getSnapshot = (): Record<string, LiveTickEntry> => this.snapshot;

  getSymbolTick = (symbol: string): LiveTickEntry | undefined => {
    const key = symbol.trim().toUpperCase();
    return key ? this.snapshot[key] : undefined;
  };

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  subscribeSymbol = (symbol: string, listener: () => void): (() => void) => {
    const key = symbol.trim().toUpperCase();
    if (!key) return () => {};
    let set = this.symbolListeners.get(key);
    if (!set) {
      set = new Set();
      this.symbolListeners.set(key, set);
    }
    set.add(listener);
    return () => {
      const cur = this.symbolListeners.get(key);
      if (cur) {
        cur.delete(listener);
        if (cur.size === 0) this.symbolListeners.delete(key);
      }
    };
  };

  /**
   * Enqueue a validated market tick. Identical values are ignored so no redundant
   * object allocations or React renders occur.
   */
  ingest(entry: LiveTickEntry): boolean {
    const sym = String(entry.symbol || "").trim().toUpperCase();
    if (!sym || !Number.isFinite(entry.ltp) || entry.ltp <= 0) {
      return false;
    }
    const normalized: LiveTickEntry = {
      symbol: sym,
      exchange: String(entry.exchange || "NSE").trim().toUpperCase(),
      ltp: Number(entry.ltp),
      provider_timestamp: String(entry.provider_timestamp || ""),
      received_at: String(entry.received_at || new Date().toISOString()),
      is_index: Boolean(entry.is_index),
      stale: Boolean(entry.stale),
    };

    const existing = this.pending[sym] ?? this.snapshot[sym];
    if (
      existing &&
      existing.ltp === normalized.ltp &&
      existing.provider_timestamp === normalized.provider_timestamp &&
      existing.exchange === normalized.exchange &&
      Boolean(existing.stale) === Boolean(normalized.stale)
    ) {
      return false;
    }

    this.pending[sym] = normalized;
    if (!this.flushTimer) {
      this.flushTimer = setTimeout(() => {
        this.flush();
      }, this.flushIntervalMs);
    }
    return true;
  }

  flush(): void {
    if (this.flushTimer) {
      clearTimeout(this.flushTimer);
      this.flushTimer = null;
    }
    const changedSymbols = Object.keys(this.pending);
    if (changedSymbols.length === 0) return;

    const nextSnapshot: Record<string, LiveTickEntry> = { ...this.snapshot };
    for (const sym of changedSymbols) {
      nextSnapshot[sym] = this.pending[sym];
    }
    this.pending = {};
    this.snapshot = nextSnapshot;

    for (const sym of changedSymbols) {
      const subs = this.symbolListeners.get(sym);
      if (subs) {
        subs.forEach((fn) => fn());
      }
    }
    this.listeners.forEach((fn) => fn());
  }

  reset(): void {
    if (this.flushTimer) {
      clearTimeout(this.flushTimer);
      this.flushTimer = null;
    }
    this.pending = {};
    if (Object.keys(this.snapshot).length > 0) {
      const prevKeys = Object.keys(this.snapshot);
      this.snapshot = {};
      for (const sym of prevKeys) {
        this.symbolListeners.get(sym)?.forEach((fn) => fn());
      }
      this.listeners.forEach((fn) => fn());
    }
  }
}

const EMPTY_TICKS: Record<string, LiveTickEntry> = Object.freeze({});
const defaultTickStore = new LiveTickStore(200);

interface DataModeContextValue {
  mode: DataMode;
  modeInfo: DataModeInfo | null;
  providers: Record<string, DataModeInfo>;
  pollerStatus: DemoPollerStatus | null;
  wsConnected: boolean;
  /** Deprecated for high-frequency consumers; use useLiveTicks() or useSymbolTick(symbol). */
  liveTicks: Record<string, LiveTickEntry>;
  tickStore: LiveTickStore;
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
  liveTicks: EMPTY_TICKS,
  tickStore: defaultTickStore,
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

const WS_INITIAL_BACKOFF_MS = 2000;
const WS_MAX_BACKOFF_MS = 30000;

export function DataModeProvider({
  children,
  tickFlushMs = 200,
}: {
  children: React.ReactNode;
  tickFlushMs?: number;
}) {
  const [mode, setModeState] = useState<DataMode>("GROWW_LIVE");
  const [modeInfo, setModeInfo] = useState<DataModeInfo | null>(DEFAULT_INFO);
  const [providers, setProviders] = useState<Record<string, DataModeInfo>>({});
  const [pollerStatus, setPollerStatus] = useState<DemoPollerStatus | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [tabVisible, setTabVisible] = useState(true);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [version, setVersion] = useState(0);

  const tickStoreRef = useRef<LiveTickStore | null>(null);
  if (!tickStoreRef.current) {
    tickStoreRef.current = new LiveTickStore(tickFlushMs);
  }
  const tickStore = tickStoreRef.current;

  const inFlightModeRef = useRef(false);
  const inFlightStatusRef = useRef(false);
  const activeSocketRef = useRef<WebSocket | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      tickStore.reset();
    };
  }, [tickStore]);

  const refreshMode = useCallback(async () => {
    if (inFlightModeRef.current) return;
    inFlightModeRef.current = true;
    try {
      const res = await apiFetch("/api/v1/data-mode");
      if (!mountedRef.current) return;
      const m = (res?.active_mode || "GROWW_LIVE") as DataMode;
      setModeState((prev) => (prev === m ? prev : m));
      setModeInfo(res?.active_mode_info || DEFAULT_INFO);
      setProviders(res?.providers || {});
    } catch {
      // Backend offline handled gracefully
    } finally {
      inFlightModeRef.current = false;
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  const refreshPollerStatus = useCallback(async () => {
    if (inFlightStatusRef.current) return;
    inFlightStatusRef.current = true;
    try {
      const st = await apiFetch<DemoPollerStatus>("/api/v1/demo/poller/status");
      if (!mountedRef.current) return;
      setPollerStatus(st);
    } catch {
      // Handled gracefully
    } finally {
      inFlightStatusRef.current = false;
    }
  }, []);

  // Stable refs so WebSocket & visibility effects never reconnect on callback/state changes
  const refreshModeRef = useRef(refreshMode);
  const refreshPollerStatusRef = useRef(refreshPollerStatus);
  refreshModeRef.current = refreshMode;
  refreshPollerStatusRef.current = refreshPollerStatus;

  useEffect(() => {
    refreshModeRef.current();
    refreshPollerStatusRef.current();
  }, []);

  // Tab visibility awareness: pause unnecessary client polls when tab is hidden, resume when visible
  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisibility = () => {
      const vis = document.visibilityState === "visible";
      setTabVisible((prev) => (prev === vis ? prev : vis));
      if (vis) {
        refreshModeRef.current();
        refreshPollerStatusRef.current();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  // Lightweight status refresh ONLY when DEMO_FEED is active and tab is visible (no duplicate loops)
  useEffect(() => {
    if (mode !== "DEMO_FEED" || !tabVisible) return;
    const id = setInterval(() => {
      refreshPollerStatusRef.current();
    }, 15000);
    return () => clearInterval(id);
  }, [mode, tabVisible]);

  // Single WebSocket connection to /ws/market with bounded exponential backoff, duplicate prevention & clean teardown
  useEffect(() => {
    if (typeof window === "undefined" || typeof WebSocket === "undefined") return;
    let disposed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let reconnectAttempt = 0;

    const clearReconnect = () => {
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    const scheduleReconnect = () => {
      if (disposed || reconnectTimer) return;
      const delay = Math.min(WS_MAX_BACKOFF_MS, WS_INITIAL_BACKOFF_MS * 2 ** reconnectAttempt);
      reconnectAttempt = Math.min(reconnectAttempt + 1, 6);
      reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        connect();
      }, delay);
    };

    const connect = () => {
      if (disposed) return;
      const existing = activeSocketRef.current;
      if (
        existing &&
        (existing.readyState === WebSocket.CONNECTING || existing.readyState === WebSocket.OPEN)
      ) {
        return;
      }

      try {
        let cid = "anon";
        try {
          cid = window.sessionStorage.getItem("arthadesk_client_id") || "";
          if (!cid) {
            cid = `tab-${Math.random().toString(36).slice(2, 10)}`;
            window.sessionStorage.setItem("arthadesk_client_id", cid);
          }
        } catch {
          // ignore storage blocks
        }
        const wsUrl = API_BASE.replace(/^http/, "ws") + `/ws/market?client_id=${encodeURIComponent(cid)}`;
        const ws = new WebSocket(wsUrl);
        activeSocketRef.current = ws;

        ws.onopen = () => {
          if (disposed || activeSocketRef.current !== ws) {
            ws.close();
            return;
          }
          reconnectAttempt = 0;
          setWsConnected((prev) => (prev ? prev : true));
        };

        ws.onmessage = (evt) => {
          if (disposed || activeSocketRef.current !== ws) return;
          try {
            const msg = JSON.parse(evt.data);
            if (!msg || typeof msg !== "object") return;

            if (msg.type === "DEMO_POLLER_STATUS" && msg.payload) {
              setPollerStatus(msg.payload);
            } else if (msg.type === "DEMO_FEED_UPDATE") {
              refreshPollerStatusRef.current();
              refreshModeRef.current();
              const newCount = msg.payload?.new_observations_count ?? msg.payload?.new_observations ?? 0;
              const barsCount = msg.payload?.candles_inserted_new ?? msg.payload?.candles_added ?? 0;
              if (newCount > 0 || barsCount > 0) {
                setVersion((v) => v + 1);
              }
            } else if (
              msg.type === "GROWW_WS_TICK" &&
              typeof msg.symbol === "string" &&
              msg.symbol.trim() &&
              typeof msg.ltp === "number" &&
              Number.isFinite(msg.ltp) &&
              msg.ltp > 0
            ) {
              // Routed into the batched external store — ZERO root-context React re-renders!
              tickStore.ingest({
                symbol: msg.symbol,
                exchange: String(msg.exchange || "NSE"),
                ltp: Number(msg.ltp),
                provider_timestamp: String(msg.provider_timestamp || ""),
                received_at: String(msg.received_at || new Date().toISOString()),
                is_index: Boolean(msg.is_index),
                stale: Boolean(msg.stale),
              });
            } else if (
              msg.type === "GROWW_LIVE_QUOTE_REFRESH" ||
              msg.type === "UNIVERSE_SCAN_UPDATE" ||
              msg.type === "POSITION_SURVEILLANCE_UPDATE"
            ) {
              refreshModeRef.current();
              setVersion((v) => v + 1);
            } else if (msg.type === "PROACTIVE_INSIGHT" && msg.data) {
              window.dispatchEvent(new CustomEvent("arthadesk:proactive_insight", { detail: msg.data }));
            } else if (msg.type === "POSITION_SURVEILLANCE_ALERT" && msg.data) {
              window.dispatchEvent(new CustomEvent("arthadesk:position_alert", { detail: msg.data }));
              try {
                ws.send(JSON.stringify({ type: "ALERT_ACK_RECEIVED", id: msg.data.id ?? null }));
              } catch {
                // ignore closed socket
              }
            }
          } catch {
            // Safely ignore malformed / non-JSON frames without disconnecting
          }
        };

        ws.onclose = () => {
          if (activeSocketRef.current === ws) {
            activeSocketRef.current = null;
          }
          if (!disposed) {
            setWsConnected((prev) => (prev ? false : prev));
            scheduleReconnect();
          }
        };

        ws.onerror = () => {
          if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
            ws.close();
          }
        };
      } catch {
        scheduleReconnect();
      }
    };

    connect();

    return () => {
      disposed = true;
      clearReconnect();
      const ws = activeSocketRef.current;
      activeSocketRef.current = null;
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onclose = null;
        ws.onerror = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
      }
    };
  }, [tickStore]);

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

  const contextValue = useMemo<DataModeContextValue>(
    () => ({
      mode,
      modeInfo,
      providers,
      pollerStatus,
      wsConnected,
      liveTicks: EMPTY_TICKS,
      tickStore,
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
    }),
    [
      mode,
      modeInfo,
      providers,
      pollerStatus,
      wsConnected,
      tickStore,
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
    ]
  );

  return <DataModeContext.Provider value={contextValue}>{children}</DataModeContext.Provider>;
}

export function useDataMode(): DataModeContextValue {
  return useContext(DataModeContext);
}

/**
 * Subscribe to the batched map of all live WebSocket ticks without re-rendering
 * DataModeProvider or unrelated consumers.
 */
export function useLiveTicks(): Record<string, LiveTickEntry> {
  const { tickStore } = useDataMode();
  return useSyncExternalStore(tickStore.subscribe, tickStore.getSnapshot, () => EMPTY_TICKS);
}

/**
 * Subscribe strictly to a single symbol's live tick so updates to other symbols
 * trigger zero re-renders.
 */
export function useSymbolTick(symbol: string | null | undefined): LiveTickEntry | undefined {
  const { tickStore } = useDataMode();
  const normalized = (symbol || "").trim().toUpperCase();
  const subscribe = useCallback(
    (onStoreChange: () => void) =>
      normalized ? tickStore.subscribeSymbol(normalized, onStoreChange) : () => {},
    [tickStore, normalized]
  );
  const getSnapshot = useCallback(
    () => (normalized ? tickStore.getSymbolTick(normalized) : undefined),
    [tickStore, normalized]
  );
  return useSyncExternalStore(subscribe, getSnapshot, () => undefined);
}
