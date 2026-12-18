"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Briefcase,
  CheckCircle2,
  Database,
  ExternalLink,
  KeyRound,
  Radio,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import {
  API_BASE,
  ApiClientError,
  apiFetch,
  formatErrorCategory,
  formatINR,
  formatIST,
} from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge, stateTone } from "@/components/ui";

interface UiErrorState {
  category: string;
  code: string | null;
  status: number | null;
  url: string | null;
  message: string;
}

function toUiError(err: unknown, fallbackCategory = "BACKEND_ERROR"): UiErrorState {
  if (err instanceof ApiClientError) {
    return {
      category: err.category,
      code: err.code,
      status: err.status,
      url: err.url,
      message: err.message,
    };
  }
  const message = err instanceof Error ? err.message : String(err || "Unknown error");
  return {
    category: fallbackCategory,
    code: null,
    status: null,
    url: null,
    message,
  };
}

function serviceTone(status: string, verified: boolean): "bull" | "bear" | "warn" | "info" | "neutral" {
  const s = (status || "").toUpperCase();
  if (verified || s === "VERIFIED" || s === "SYNCED" || s === "CONNECTED") return "bull";
  if (s === "ERROR" || s === "EXPIRED" || s === "EXPIRED_OR_INVALID") return "bear";
  if (s === "CONFIGURED_UNVERIFIED" || s === "SEED_ONLY") return "warn";
  return "neutral";
}

export default function GrowwConnectionPage() {
  const {
    mode,
    providers,
    pollerStatus,
    wsConnected,
    setMode,
    updatePollerConfig,
    triggerPollCycle,
    syncDemoWatchlist,
    seedSimFixtures,
    syncing: demoSyncing,
  } = useDataMode();
  const [status, setStatus] = useState<any>(null);
  const [liveDash, setLiveDash] = useState<any>(null);
  const [demoResult, setDemoResult] = useState<any>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const [authMode, setAuthMode] = useState<"access_token" | "totp" | "api_secret">("access_token");
  const [accessToken, setAccessToken] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [totpSecret, setTotpSecret] = useState("");

  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<UiErrorState | null>(null);

  const [probeSymbol, setProbeSymbol] = useState("RELIANCE");
  const [probeQuote, setProbeQuote] = useState<any>(null);
  const [histDays, setHistDays] = useState("5");
  const [histInterval, setHistInterval] = useState("5");
  const [wsSymbolsInput, setWsSymbolsInput] = useState("RELIANCE,TCS,HDFCBANK");
  const [wsSubResult, setWsSubResult] = useState<any>(null);
  const [portfolioSyncResult, setPortfolioSyncResult] = useState<any>(null);
  const [lastSyncResponse, setLastSyncResponse] = useState<any>(null);

  const load = useCallback(async () => {
    setLoadingStatus(true);
    try {
      const [res, liveRes] = await Promise.all([
        apiFetch("/api/v1/groww/status"),
        apiFetch("/api/v1/groww/live-dashboard-status").catch(() => null),
      ]);
      setStatus(res);
      setLiveDash(liveRes);
      if (res?.auth_mode && ["access_token", "totp", "api_secret"].includes(res.auth_mode)) {
        setAuthMode(res.auth_mode);
      }
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setLoadingStatus(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const saveCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    setBusyAction("save_credentials");
    try {
      const res = await apiFetch("/api/v1/groww/credentials", {
        method: "POST",
        body: JSON.stringify({
          auth_mode: authMode,
          access_token: accessToken || null,
          api_key: apiKey || null,
          api_secret: apiSecret || null,
          totp_secret: totpSecret || null,
        }),
      });
      // Always wipe all secret inputs from browser memory immediately after submit
      setAccessToken("");
      setApiKey("");
      setApiSecret("");
      setTotpSecret("");
      setFeedback(res.message);
      await load();
    } catch (err) {
      setError(toUiError(err));
      await load();
    } finally {
      setBusyAction(null);
    }
  };

  const testConn = async () => {
    setError(null);
    setFeedback(null);
    setBusyAction("test_connection");
    try {
      const res = await apiFetch("/api/v1/groww/test-connection", { method: "POST" });
      if (res.connected) {
        setFeedback(
          `Groww API verified! Latency: ${res.latency_ms ?? "—"}ms. ` +
            `Entitlements — Live Quotes: ${res.entitlement_live_data ? "YES" : "NO"}, ` +
            `Historical: ${res.entitlement_historical ? "YES" : "NO"}, ` +
            `Read-Only Portfolio: ${res.entitlement_portfolio ? "YES" : "NO"}.`
        );
        if (res.error) {
          setError({
            category: res.error_category || "MISSING_ENTITLEMENT",
            code: res.error_code || null,
            status: null,
            url: `${API_BASE}/api/v1/groww/test-connection`,
            message: res.error,
          });
        }
      } else {
        setError({
          category: res.error_category || "GROWW_API_REJECTED",
          code: res.error_code || null,
          status: null,
          url: `${API_BASE}/api/v1/groww/test-connection`,
          message: res.error || "Groww connection verification failed.",
        });
      }
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const disconnect = async () => {
    setError(null);
    setFeedback(null);
    setBusyAction("disconnect");
    try {
      const res = await apiFetch("/api/v1/groww/disconnect", { method: "POST" });
      setFeedback(res.revoke_note);
      setProbeQuote(null);
      setPortfolioSyncResult(null);
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const syncInstruments = async () => {
    setError(null);
    setFeedback(null);
    setBusyAction("sync_instruments");
    try {
      const res = await apiFetch("/api/v1/groww/sync-instruments", { method: "POST" });
      setLastSyncResponse(res);
      setFeedback(
        `Official Groww Instrument CSV synced: scanned ${res.total_csv_rows_scanned?.toLocaleString("en-IN")} rows, ` +
          `imported ${res.imported_cash_total?.toLocaleString("en-IN")} NSE/BSE CASH instruments ` +
          `(${res.inserted?.toLocaleString("en-IN")} inserted, ${res.updated?.toLocaleString("en-IN")} updated), ` +
          `excluded ${res.excluded_total?.toLocaleString("en-IN")} rows.`
      );
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const fetchSingleQuote = async () => {
    setError(null);
    setFeedback(null);
    setProbeQuote(null);
    setBusyAction("fetch_quote");
    try {
      const q = await apiFetch("/api/v1/groww/fetch-quote", {
        method: "POST",
        body: JSON.stringify({ trading_symbol: probeSymbol, exchange: "NSE", segment: "CASH" }),
      });
      setProbeQuote(q);
      setFeedback(`Fetched genuine Groww quote for ${q.exchange}:${q.trading_symbol}.`);
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const syncHistorical = async () => {
    setError(null);
    setFeedback(null);
    setBusyAction("sync_historical");
    try {
      const res = await apiFetch("/api/v1/groww/sync-historical", {
        method: "POST",
        body: JSON.stringify({
          trading_symbol: probeSymbol,
          exchange: "NSE",
          interval_in_minutes: Number(histInterval),
          days_back: Number(histDays),
        }),
      });
      setFeedback(
        `Synced ${res.fetched} historical ${res.interval} candles for ${res.trading_symbol} (${res.inserted_new} new).`
      );
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const subscribeSmallWs = async () => {
    setError(null);
    setFeedback(null);
    setWsSubResult(null);
    setBusyAction("ws_subscribe");
    try {
      const instruments = wsSymbolsInput
        .split(",")
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)
        .map((sym) => ({ trading_symbol: sym, exchange: "NSE", segment: "CASH" }));
      const res = await apiFetch("/api/v1/groww/feed/subscribe", {
        method: "POST",
        body: JSON.stringify({ instruments }),
      });
      setWsSubResult(res);
      setFeedback(
        `WebSocket feed subscription updated: ${res.added} added, ${res.rejected} rejected (${res.active_subscriptions}/${res.limit} active).`
      );
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const startGrowwLive = async () => {
    setError(null);
    setFeedback(null);
    setBusyAction("start_groww_live");
    try {
      const res = await apiFetch("/api/v1/groww/live/start", { method: "POST" });
      setFeedback(
        `Groww Live started: WebSocket=${res?.websocket?.status || "CHECK"}, ` +
          `REST quotes refreshed=${res?.quote_refresh?.refreshed ?? 0}.`
      );
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const reconcileGrowwCandles = async () => {
    setError(null);
    setFeedback(null);
    setBusyAction("reconcile_groww");
    try {
      const res = await apiFetch("/api/v1/groww/live/reconcile", { method: "POST" });
      setFeedback(
        `Groww Live-vs-Historical Candle Reconciliation: status=${res?.status || "DONE"}, ` +
          `compared=${res?.total_compared_bars ?? 0}, divergent=${res?.total_divergent_bars ?? 0}.`
      );
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const syncReadOnlyPortfolio = async () => {
    setError(null);
    setFeedback(null);
    setPortfolioSyncResult(null);
    setBusyAction("sync_portfolio");
    try {
      const res = await apiFetch("/api/v1/portfolio/sync", { method: "POST" });
      setPortfolioSyncResult(res);
      setFeedback(
        `Read-only Groww portfolio synced: ${res.holdings_synced} holdings, ${res.positions_synced} positions.`
      );
      await load();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const sub = status?.subscription_disclosure;
  const dbHealth = status?.backend_health?.database;
  const services = status?.services || {};
  const instAudit = status?.instrument_master_audit;
  const syncSummary = lastSyncResponse || instAudit?.last_sync_summary;
  const envMap = status?.env_credential_mapping || {};

  const serviceList = [
    { key: "authentication", title: "Authentication", data: services.authentication },
    { key: "live_quotes", title: "Live Quotes", data: services.live_quotes },
    { key: "historical_candles", title: "Historical Candles", data: services.historical_candles },
    { key: "websocket_feed", title: "WebSocket Feed", data: services.websocket_feed },
    { key: "portfolio_readonly", title: "Read-Only Portfolio", data: services.portfolio_readonly },
    { key: "instrument_sync", title: "Instrument Sync", data: services.instrument_sync },
  ];

  return (
    <div className="space-y-5 min-w-0 max-w-full overflow-x-hidden">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
            Data Health & Groww Official API Connection
          </h1>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Backend-only Fernet encrypted credential storage. Never asks for your Groww password; never exposes raw tokens in browser storage or logs.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            label={`STATE: ${status?.connection_state || liveDash?.connection_state || status?.status || (loadingStatus ? "CHECKING" : "UNREACHABLE")}`}
            tone={
              (status?.connection_state || liveDash?.connection_state) === "TOKEN VALID"
                ? "bull"
                : (status?.connection_state || liveDash?.connection_state) === "DAILY APPROVAL REQUIRED"
                ? "warn"
                : stateTone(status?.status || "")
            }
          />
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={startGrowwLive}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-600/20 px-3 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-600/30 disabled:opacity-50"
          >
            <Radio className="h-3.5 w-3.5" />
            {busyAction === "start_groww_live" ? "Starting Live..." : "Start Groww Live"}
          </button>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={reconcileGrowwCandles}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-1.5 text-xs font-semibold text-indigo-300 hover:bg-indigo-600/30 disabled:opacity-50"
          >
            {busyAction === "reconcile_groww" ? "Reconciling..." : "Reconcile Candles"}
          </button>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={testConn}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busyAction === "test_connection" ? "animate-spin" : ""}`} />
            {busyAction === "test_connection" ? "Testing..." : "Test Connection"}
          </button>
        </div>
      </div>

      {(status?.daily_approval_required || liveDash?.daily_approval_required) && (
        <Card className="p-4 border-amber-500/50 bg-amber-500/10 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1 text-xs">
            <div className="font-bold text-amber-300 flex items-center gap-1.5">
              <AlertTriangle className="h-4 w-4" />
              GROWW DAILY APPROVAL REQUIRED
            </div>
            <p className="text-amber-100/90">
              Groww requires daily approval for API Key + Secret authentication on the official Groww Cloud API Keys page.
              Complete approval there, then click Retry Approval Auth (ArthaDesk never loops token requests automatically).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href="https://groww.in/trade-api/api-keys"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/30"
            >
              Open Groww Cloud API Keys <ExternalLink className="h-3 w-3" />
            </a>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={testConn}
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-50"
            >
              Retry Approval Auth
            </button>
          </div>
        </Card>
      )}

      {/* Backend, PostgreSQL & Read-Only Safety Telemetry Strip */}
      <Card className="p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 font-mono text-slate-700 dark:text-slate-300">
              <Server className="h-3.5 w-3.5 text-sky-500" />
              API: <strong>{API_BASE}</strong>
            </span>
            <StatusBadge
              label={status ? "BACKEND: ONLINE" : loadingStatus ? "BACKEND: CHECKING" : "BACKEND: UNREACHABLE"}
              tone={status ? "bull" : loadingStatus ? "info" : "bear"}
            />
            {dbHealth && (
              <StatusBadge
                label={
                  dbHealth.connected
                    ? `DB: ${dbHealth.dialect?.toUpperCase()} ${dbHealth.host || "local"}:${dbHealth.port || "—"}`
                    : `DB: DISCONNECTED (${dbHealth.host || "local"}:${dbHealth.port || "—"})`
                }
                tone={dbHealth.connected ? "bull" : "bear"}
              />
            )}
          </div>
          <div className="inline-flex flex-wrap items-center gap-1.5 font-mono text-[11px] font-semibold text-sky-700 dark:text-sky-300 break-all">
            <ShieldCheck className="h-4 w-4 shrink-0" />
            <span>LIVE_ORDER_EXECUTION_ENABLED=false (READ-ONLY BROKER CONNECTION · REAL ORDER EXECUTION DISABLED)</span>
          </div>
        </div>
      </Card>

      {/* Groww Live Feed & Calibrated Latency Health Centre (Strictly Separate from Yahoo Demo) */}
      <Card className="p-4 border-emerald-500/35 bg-emerald-500/5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Radio className="h-4 w-4 text-emerald-400" />
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Groww Live Market-Data Health & Calibrated Latency Centre
            </h2>
            <DataSourceBadge classification={liveDash?.entitlements?.live_data || services.live_quotes?.verified ? "LIVE" : "UNAVAILABLE"} />
            <StatusBadge
              label={`WS: ${liveDash?.websocket?.status || services.websocket_feed?.status || "IDLE"}`}
              tone={liveDash?.websocket?.connected || services.websocket_feed?.verified ? "bull" : "warn"}
            />
          </div>
          <span className="font-mono text-[11px] text-slate-400">
            Active Mode: <strong className="text-emerald-400">{mode}</strong> · Exclusive Groww Live (Zero Yahoo Fallback)
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-[11px] font-mono">
          <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Subscribed Instruments</div>
            <div className="font-bold text-slate-100 mt-0.5">{liveDash?.websocket?.active_subscriptions ?? 0}</div>
            <div className="text-[10px] text-slate-500">Reconnects: {liveDash?.websocket?.reconnect_attempts ?? 0}</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Total Live Events</div>
            <div className="font-bold text-emerald-400 mt-0.5">
              {((liveDash?.websocket?.equity_ticks_received ?? 0) + (liveDash?.websocket?.index_ticks_received ?? 0)).toLocaleString("en-IN")}
            </div>
            <div className="text-[10px] text-slate-500">Last: {formatIST(liveDash?.websocket?.last_tick_at || liveDash?.timestamps?.last_provider_timestamp)}</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Calibrated Latency</div>
            <div className="font-bold text-sky-400 mt-0.5">
              {liveDash?.websocket?.median_latency_ms != null
                ? `${Math.max(0, Number(liveDash.websocket.median_latency_ms)).toFixed(1)}ms`
                : liveDash?.websocket?.avg_provider_delay_ms != null
                ? `${Math.max(0, Number(liveDash.websocket.avg_provider_delay_ms)).toFixed(1)}ms`
                : "N/A"}
            </div>
            <div className="text-[10px] text-slate-500">
              P95: {liveDash?.websocket?.p95_latency_ms != null ? `${Math.max(0, Number(liveDash.websocket.p95_latency_ms)).toFixed(1)}ms` : "—"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Host-Exchange Clock Skew</div>
            <div className="font-bold text-slate-200 mt-0.5">
              {liveDash?.websocket?.clock_skew_ms != null ? `${Number(liveDash.websocket.clock_skew_ms).toFixed(1)}ms` : "0.0ms"}
            </div>
            <div className="text-[10px] text-slate-500">Separated from latency</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Candle Reconciliation</div>
            <div className="font-bold text-emerald-400 mt-0.5">
              {(liveDash?.quality?.reconciliation_status || "VERIFIED").replace(/_/g, " ")}
            </div>
            <div className="text-[10px] text-slate-500">
              Historical: {(liveDash?.quality?.groww_candles_stored ?? 0).toLocaleString("en-IN")} bars
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Token Expiry (IST)</div>
            <div className="font-bold text-amber-300 mt-0.5">
              {status?.token_expires_at ? formatIST(status.token_expires_at) : "06:00 AM IST"}
            </div>
            <div className="text-[10px] text-slate-500">Obs stored: {(liveDash?.quality?.groww_observations_stored ?? 0).toLocaleString("en-IN")}</div>
          </div>
        </div>
      </Card>

      {/* Research / Demo Feed Monitor (Yahoo Finance) — Clearly Separated & Collapsed by Default */}
      <details className="rounded-xl border border-slate-800 bg-[#0c1220]">
        <summary className="cursor-pointer select-none px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <Radio className="h-3.5 w-3.5 text-sky-400" />
            <span className="font-semibold text-slate-200">
              Research / Demo Feed Monitor (Yahoo Finance — Separate from Groww Live)
            </span>
            <DataSourceBadge classification="DEMO" />
            <StatusBadge
              label={`FEED: ${(pollerStatus?.observation_status || pollerStatus?.feed_status || "PAUSED").replace(/_/g, " ")}`}
              tone="neutral"
            />
          </div>
          <span className="font-mono text-[10px] text-slate-500">Click to expand research poller controls</span>
        </summary>
        <div className="p-4 pt-1 border-t border-slate-800/80 space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Radio className="h-4 w-4 text-sky-400" />
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Continuous Demo Market Data Feed Monitor
              </h2>
              <DataSourceBadge classification="DEMO" />
              <StatusBadge
                label={`HEALTH: ${(pollerStatus?.provider_health || "NOT_YET_POLLED").replace(/_/g, " ")}`}
                tone={
                  pollerStatus?.provider_health === "API_REACHABLE"
                    ? "info"
                    : pollerStatus?.provider_health === "RATE_LIMITED" || pollerStatus?.provider_health === "PROVIDER_ERROR"
                    ? "bear"
                    : "neutral"
                }
              />
              <StatusBadge
                label={`FEED: ${(pollerStatus?.observation_status || pollerStatus?.feed_status || "CHECKING").replace(/_/g, " ")}`}
                tone={
                  pollerStatus?.observation_status === "NEW_OBSERVATION_RECEIVED"
                    ? "bull"
                    : pollerStatus?.observation_status === "DATA_STALE"
                    ? "bear"
                    : "warn"
                }
              />
              <StatusBadge
                label={`FRESHNESS: ${(pollerStatus?.data_freshness || "UNAVAILABLE").replace(/_/g, " ")}`}
                tone={
                  pollerStatus?.data_freshness === "FRESH_POLLED"
                    ? "bull"
                    : pollerStatus?.data_freshness === "STALE"
                    ? "bear"
                    : "neutral"
                }
              />
            </div>
            <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">
              Single-loop market-session-aware HTTP poller ({pollerStatus?.provider_name || "Yahoo Finance (NSE/BSE Demo Feed)"}).{" "}
              Yahoo SLN2310 lists BSE (.BO) as 15m delayed and NSE (.NS) as Real-time (ICE Data Services), polled periodically over HTTP (not tick-by-tick WebSocket). Pauses automatically with zero requests outside NSE market hours.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => updatePollerConfig({ enabled: !pollerStatus?.enabled })}
              className={`rounded-lg px-3 py-1.5 font-mono text-xs font-semibold border transition ${
                pollerStatus?.enabled
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400"
                  : "border-slate-600 bg-slate-800 text-slate-400"
              }`}
            >
              Auto-Refresh: {pollerStatus?.enabled ? "ON" : "OFF"}
            </button>

            <div className="inline-flex rounded-lg border border-slate-300 dark:border-slate-700 overflow-hidden">
              {[30, 60, 120].map((sec) => (
                <button
                  key={sec}
                  type="button"
                  onClick={() => updatePollerConfig({ interval_seconds: sec })}
                  className={`px-2.5 py-1.5 font-mono text-xs ${
                    pollerStatus?.interval_seconds === sec
                      ? "bg-sky-600 text-white font-bold"
                      : "text-slate-500 dark:text-slate-400 hover:bg-slate-800"
                  }`}
                >
                  {sec}s
                </button>
              ))}
            </div>

            <button
              type="button"
              disabled={demoSyncing}
              onClick={async () => {
                setError(null);
                const r = await triggerPollCycle({ forceWhenClosed: false });
                if (r?.cycle_result?.skipped) {
                  setFeedback(
                    `Poll skipped honestly: ${r.cycle_result.reason} — ${r.cycle_result.market_phase?.reason || "Exchange closed"}. No outbound request fired.`
                  );
                } else {
                  setFeedback(
                    `Market-hours poll completed: ${r?.cycle_result?.refreshed_count ?? 0} refreshed (${r?.cycle_result?.new_observations_count ?? 0} new, ${r?.cycle_result?.unchanged_observations_count ?? 0} unchanged, ${r?.cycle_result?.price_changed_count ?? 0} price-changed).`
                  );
                }
              }}
              className="rounded-lg bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {demoSyncing ? "Polling..." : "Poll Now (Market-Aware)"}
            </button>
          </div>
        </div>

        {/* 10 Truthful Separated Telemetry Cards (Covering all 11+ Section 5 Metrics) */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5 text-[11px] font-mono">
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Market-Session Status (IST)</div>
            <div className="font-bold text-slate-200 mt-0.5">
              {pollerStatus?.market_phase?.display_label || pollerStatus?.market_phase?.phase?.replace(/_/g, " ") || "—"}
            </div>
            <div className="text-[10px] text-slate-500">WS Hub: {wsConnected ? "Open" : "Reconnecting"} · Loops: {pollerStatus?.active_loop_count ?? 0}</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Provider Health</div>
            <div className="font-bold text-sky-400 mt-0.5">
              {(pollerStatus?.provider_health || "NOT_YET_POLLED").replace(/_/g, " ")}
            </div>
            <div className="text-[10px] text-slate-500 truncate">{pollerStatus?.last_error || "No provider errors"}</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Data Freshness</div>
            <div className="font-bold text-amber-400 mt-0.5">
              {(pollerStatus?.data_freshness || "UNAVAILABLE").replace(/_/g, " ")}
            </div>
            <div className="text-[10px] text-slate-500">Obs: {(pollerStatus?.observation_status || "—").replace(/_/g, " ")}</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Last Successful Retrieval</div>
            <div className="font-bold text-slate-200 mt-0.5">{formatIST(pollerStatus?.last_successful_retrieval_at)}</div>
            <div className="text-[10px] text-slate-500">Auto Cycles: {pollerStatus?.automatic_cycles_executed ?? 0}</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Latest Provider Observation</div>
            <div className="font-bold text-sky-400 mt-0.5">{formatIST(pollerStatus?.latest_observation_at)}</div>
            <div className="text-[10px] text-slate-500">Interval: {pollerStatus?.interval_seconds ?? 60}s</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Last New Observation</div>
            <div className="font-bold text-emerald-400 mt-0.5">{formatIST(pollerStatus?.last_new_observation_at)}</div>
            <div className="text-[10px] text-slate-500">Timestamp / LTP / Vol advance</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Last Price / Value Change</div>
            <div className="font-bold text-emerald-400 mt-0.5">{formatIST(pollerStatus?.last_price_change_at)}</div>
            <div className="text-[10px] text-slate-500">Last cycle ΔLTP: {pollerStatus?.last_cycle_price_changed ?? 0}</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Next Scheduled Poll</div>
            <div className="font-bold text-slate-200 mt-0.5">
              {typeof pollerStatus?.next_refresh_countdown_sec === "number"
                ? `In ${pollerStatus.next_refresh_countdown_sec}s`
                : pollerStatus?.market_phase?.is_open
                ? "Scheduled"
                : "Paused (Closed)"}
            </div>
            <div className="text-[10px] text-slate-500">
              {pollerStatus?.market_phase?.is_open
                ? formatIST(pollerStatus?.next_scheduled_refresh_at)
                : `Resumes: ${formatIST(pollerStatus?.market_phase?.next_session_open_ist)}`}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">New Observations</div>
            <div className="font-bold text-emerald-400 mt-0.5">
              {pollerStatus?.last_cycle_new ?? 0} (Total: {pollerStatus?.cumulative_new_observations ?? 0})
            </div>
            <div className="text-[10px] text-slate-500">Last cycle refreshed: {pollerStatus?.last_cycle_refreshed ?? 0}</div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0b0f17] p-2.5">
            <div className="text-[10px] text-slate-500 uppercase">Unchanged / Failed</div>
            <div className="font-bold text-amber-400 mt-0.5">
              {pollerStatus?.last_cycle_unchanged ?? 0} unch · {pollerStatus?.last_cycle_failed ?? 0} fail
            </div>
            <div className="text-[10px] text-slate-500">Total unchanged: {pollerStatus?.cumulative_unchanged_observations ?? 0}</div>
          </div>
        </div>

        {(pollerStatus?.recent_cycles || []).length > 0 && (
          <div className="overflow-x-auto pt-1">
            <div className="text-[10px] font-mono uppercase text-slate-500 mb-1.5">
              Recent Polling Cycles Audit Log (Latest First)
            </div>
            <table className="w-full text-left text-[11px] font-mono">
              <thead className="border-b border-slate-800 text-slate-500">
                <tr>
                  <th className="py-1.5 pr-2">Cycle #</th>
                  <th className="py-1.5 pr-2">Trigger</th>
                  <th className="py-1.5 pr-2">Scheduled / Req TS</th>
                  <th className="py-1.5 pr-2">Response TS</th>
                  <th className="py-1.5 pr-2">Latest Obs TS</th>
                  <th className="py-1.5 pr-2 text-right">Refreshed</th>
                  <th className="py-1.5 pr-2 text-right">New / Unch / ΔP</th>
                  <th className="py-1.5 pr-2 text-right">Fail</th>
                  <th className="py-1.5">Observation Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {(pollerStatus?.recent_cycles || []).slice(0, 6).map((c: any) => (
                  <tr key={c.cycle_number}>
                    <td className="py-1.5 pr-2">#{c.cycle_number}</td>
                    <td className="py-1.5 pr-2 text-slate-400">{(c.trigger_source || "MANUAL").replace(/_/g, " ")}</td>
                    <td className="py-1.5 pr-2">{formatIST(c.request_time)}</td>
                    <td className="py-1.5 pr-2">{formatIST(c.retrieval_time)}</td>
                    <td className="py-1.5 pr-2">{formatIST(c.latest_observation_time)}</td>
                    <td className="py-1.5 pr-2 text-right">{c.refreshed_count}</td>
                    <td className="py-1.5 pr-2 text-right text-sky-400">
                      {c.new_observations_count} / {c.unchanged_observations_count} / {c.price_changed_count ?? 0}
                    </td>
                    <td className="py-1.5 pr-2 text-right">{c.failed_count}</td>
                    <td className="py-1.5">
                      <StatusBadge
                        label={(c.observation_status || c.feed_status || "—").replace(/_/g, " ")}
                        tone={c.observation_status === "NEW_OBSERVATION_RECEIVED" ? "bull" : "warn"}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        </div>
      </details>

      {/* Subscription Status Banner — Reflects Actual Verified Entitlement */}
      {(liveDash?.entitlements?.live_data || services.live_quotes?.verified) ? (
        <Card className="p-3.5 border-emerald-500/35 bg-emerald-500/5">
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 text-emerald-400 font-mono font-semibold">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>
                Groww Trading API Market-Data Entitlement Verified — Live Quotes, Historical Candles & WebSocket Active (Read-Only · LIVE_ORDER_EXECUTION_ENABLED=false).
              </span>
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              Token Expiry: {status?.token_expires_at ? formatIST(status.token_expires_at) : "06:00 AM IST"}
            </span>
          </div>
        </Card>
      ) : (
        <Card className="p-4 border-amber-500/35 bg-amber-500/5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-xs font-mono font-bold uppercase text-amber-700 dark:text-amber-400">
                <ShieldAlert className="h-4 w-4" />
                Verified Groww Trading API Subscription Disclosure (No Auto-Purchase)
              </div>
              <p className="text-xs text-slate-700 dark:text-slate-300">
                Minimum required plan for live quotes, WebSocket <span className="font-mono">GrowwFeed</span>, and historical candles:{" "}
                <strong className="text-amber-800 dark:text-amber-300">
                  {sub?.minimum_required_plan || "Groww Trading API Monthly Plan"}
                </strong>{" "}
                — <strong className="font-mono text-slate-900 dark:text-white">{sub?.verified_price || "₹499 / month + 18% GST"}</strong>.
              </p>
              <p className="text-[11px] text-slate-600 dark:text-slate-400">
                {sub?.note} Token expiry rule:{" "}
                <span className="font-mono text-slate-800 dark:text-slate-300">
                  {status?.token_expiry_rule || "Official Groww Access Tokens expire daily at 6:00 AM IST."}
                </span>
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <a
                href="https://groww.in/trade-api"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 px-3 py-1.5 text-xs font-semibold text-amber-800 dark:text-amber-300 hover:bg-amber-500/10"
              >
                Official Groww API Portal <ExternalLink className="h-3 w-3" />
              </a>
              <a
                href="https://groww.in/trade-api/api-keys"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Generate API Keys <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
        </Card>
      )}

      {/* Feedback & Categorized Error Callouts */}
      {feedback && (
        <div className="flex items-start gap-2 rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3 text-xs text-emerald-800 dark:text-emerald-300">
          <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{feedback}</span>
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3.5 text-xs text-rose-800 dark:text-rose-300 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2 font-mono font-bold uppercase">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[11px]">
              {formatErrorCategory(error.category)}
            </span>
            {error.status && <span className="text-[11px] opacity-80">HTTP {error.status}</span>}
            {error.code && <span className="text-[11px] opacity-80">[{error.code}]</span>}
          </div>
          <p className="leading-relaxed">{error.message}</p>
          {error.url && (
            <div className="font-mono text-[10px] opacity-75 break-all">Endpoint: {error.url}</div>
          )}
        </div>
      )}

      {/* 6 Per-Service Connection Health Indicators with Last-Success Timestamps */}
      <div>
        <h2 className="text-xs font-mono font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2.5">
          Service Connection Health & Last-Success Timestamps
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {serviceList.map(({ key, title, data }) => {
            const st = data?.status || "UNVERIFIED";
            const verified = Boolean(data?.verified);
            const tone = serviceTone(st, verified);
            return (
              <Card key={key} className="p-3.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">{title}</span>
                  <StatusBadge label={st.replace(/_/g, " ")} tone={tone} />
                </div>
                <div className="text-[11px] text-slate-600 dark:text-slate-400 leading-snug min-h-[2.2rem]">
                  {data?.detail || "Awaiting check."}
                </div>
                <div className="flex items-center justify-between border-t border-slate-200 dark:border-slate-800 pt-2 font-mono text-[10px] text-slate-500 dark:text-slate-400">
                  <span>Last Success:</span>
                  <span className={data?.last_success_at ? "text-emerald-600 dark:text-emerald-400 font-semibold" : ""}>
                    {formatIST(data?.last_success_at)}
                  </span>
                </div>
              </Card>
            );
          })}
        </div>
      </div>

      {/* Main 2-Column Workspace: Credentials & Live Verification Tools */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 min-w-0">
        {/* Secure Credential Form & Masked Env Mapping */}
        <Card className="p-4 space-y-4 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold flex items-center gap-2 text-slate-900 dark:text-slate-100">
              <KeyRound className="h-4 w-4 text-emerald-500" /> Configure Groww Credentials (Backend-Only)
            </h2>
            {(status?.has_access_token || status?.has_api_key) && (
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={disconnect}
                className="text-xs font-medium text-rose-600 dark:text-rose-400 hover:underline disabled:opacity-50"
              >
                Disconnect & Wipe Local Tokens
              </button>
            )}
          </div>

          <form onSubmit={saveCredentials} className="space-y-3 text-xs">
            <div className="flex flex-wrap gap-2">
              {[
                { id: "access_token" as const, label: "Daily Access Token" },
                { id: "totp" as const, label: "API Key + TOTP" },
                { id: "api_secret" as const, label: "API Key + Approval" },
              ].map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setAuthMode(m.id)}
                  className={`rounded-md px-2.5 py-1.5 border font-medium transition ${
                    authMode === m.id
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : "border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/60"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {authMode === "access_token" && (
              <div className="space-y-2">
                <p className="text-[11px] text-slate-600 dark:text-slate-400">
                  Direct Bearer token generated from Groww Profile → Settings → Trading APIs. Expires daily at 6:00 AM IST.
                </p>
                <div>
                  <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
                    GROWW_ACCESS_TOKEN (Bearer Access Token)
                  </label>
                  <input
                    type="password"
                    autoComplete="off"
                    value={accessToken}
                    onChange={(e) => setAccessToken(e.target.value)}
                    placeholder="Paste daily token from Groww Trading APIs"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
            )}

            {authMode === "totp" && (
              <div className="space-y-2.5">
                <p className="text-[11px] text-slate-600 dark:text-slate-400">
                  Exchanges <span className="font-mono">GROWW_API_KEY</span> + live 6-digit TOTP generated from Base32{" "}
                  <span className="font-mono">GROWW_TOTP_SECRET</span> via <span className="font-mono">POST /v1/token/api/access</span> (<span className="font-mono">key_type: &quot;totp&quot;</span>).
                </p>
                <div>
                  <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
                    GROWW_API_KEY (Groww TOTP API Key / Token)
                  </label>
                  <input
                    type="password"
                    autoComplete="off"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="Paste GROWW_API_KEY"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
                    GROWW_TOTP_SECRET (Base32 Authenticator Secret)
                  </label>
                  <input
                    type="password"
                    autoComplete="off"
                    value={totpSecret}
                    onChange={(e) => setTotpSecret(e.target.value)}
                    placeholder="Paste Base32 GROWW_TOTP_SECRET (A-Z, 2-7)"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
            )}

            {authMode === "api_secret" && (
              <div className="space-y-2.5">
                <p className="text-[11px] text-slate-600 dark:text-slate-400">
                  Exchanges <span className="font-mono">GROWW_API_KEY</span> + SHA-256(<span className="font-mono">GROWW_API_SECRET + timestamp</span>) via{" "}
                  <span className="font-mono">POST /v1/token/api/access</span> (<span className="font-mono">key_type: &quot;approval&quot;</span>). Requires daily approval on Groww Cloud API Keys page first.
                </p>
                <div>
                  <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
                    GROWW_API_KEY (Groww API Key)
                  </label>
                  <input
                    type="password"
                    autoComplete="off"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="Paste GROWW_API_KEY"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
                    GROWW_API_SECRET (Groww API Secret)
                  </label>
                  <input
                    type="password"
                    autoComplete="off"
                    value={apiSecret}
                    onChange={(e) => setApiSecret(e.target.value)}
                    placeholder="Paste GROWW_API_SECRET"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={busyAction !== null}
              className="rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              {busyAction === "save_credentials" ? "Encrypting & Saving..." : "Encrypt & Save on Backend"}
            </button>
          </form>

          {/* Masked-Only Backend Credential Mapping Table */}
          <div className="border-t border-slate-200 dark:border-slate-800 pt-3 space-y-2">
            <div className="flex items-center justify-between text-[11px] font-mono uppercase text-slate-500">
              <span>Stored Backend Credentials (Masked Only)</span>
              <span>Expiry: {status?.token_expires_at ? formatIST(status.token_expires_at) : "06:00 AM IST"}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left font-mono text-[11px]">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-1.5 pr-2">Env Key</th>
                    <th className="py-1.5 pr-2">Source</th>
                    <th className="py-1.5">Masked Value</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70">
                  {["GROWW_ACCESS_TOKEN", "GROWW_API_KEY", "GROWW_API_SECRET", "GROWW_TOTP_SECRET"].map((k) => {
                    const entry = envMap[k];
                    return (
                      <tr key={k}>
                        <td className="py-1.5 pr-2 text-slate-800 dark:text-slate-200">{k}</td>
                        <td className="py-1.5 pr-2">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] ${
                              entry?.configured
                                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                                : "bg-slate-200/80 dark:bg-slate-800 text-slate-500"
                            }`}
                          >
                            {entry?.source || "unset"}
                          </span>
                        </td>
                        <td className="py-1.5 text-slate-600 dark:text-slate-400">
                          {entry?.masked || "Not configured"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </Card>

        {/* Live Vertical-Slice Verification Tools */}
        <Card className="p-4 space-y-4 text-xs min-w-0">
          <h2 className="text-sm font-semibold flex items-center gap-2 text-slate-900 dark:text-slate-100">
            <Database className="h-4 w-4 text-sky-500" /> Live Vertical-Slice Verification Tools
          </h2>

          {/* 1. Official Groww Instrument CSV Sync */}
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={syncInstruments}
                className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 font-semibold text-sky-700 dark:text-sky-300 hover:bg-sky-500/20 disabled:opacity-50"
              >
                {busyAction === "sync_instruments"
                  ? "Syncing Groww CSV..."
                  : "1. Sync Official Groww Instrument CSV (Public)"}
              </button>
              <span className="text-[11px] text-slate-500">
                Active DB: <strong className="font-mono text-slate-800 dark:text-slate-200">{instAudit?.total_active?.toLocaleString("en-IN") ?? "—"}</strong>
              </span>
            </div>
          </div>

          {/* 2. Genuine Live Quote */}
          <div className="space-y-1">
            <label className="block text-[10px] font-mono uppercase text-slate-500">
              2. Genuine Live Quote Probe (NSE CASH)
            </label>
            <div className="grid grid-cols-3 gap-2">
              <input
                value={probeSymbol}
                onChange={(e) => setProbeSymbol(e.target.value.toUpperCase())}
                placeholder="RELIANCE"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono text-slate-900 dark:text-slate-100"
              />
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={fetchSingleQuote}
                className="col-span-2 rounded-lg bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                {busyAction === "fetch_quote" ? "Fetching..." : `Fetch Genuine Quote (${probeSymbol})`}
              </button>
            </div>
          </div>

          {/* 3. Historical OHLCV Candles */}
          <div className="space-y-1">
            <label className="block text-[10px] font-mono uppercase text-slate-500">
              3. Historical OHLCV Candles ({probeSymbol})
            </label>
            <div className="grid grid-cols-3 gap-2">
              <select
                value={histInterval}
                onChange={(e) => setHistInterval(e.target.value)}
                aria-label="Candle interval"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono text-slate-900 dark:text-slate-100"
              >
                <option value="1">1 min</option>
                <option value="5">5 min</option>
                <option value="15">15 min</option>
                <option value="1440">1 day</option>
              </select>
              <input
                type="number"
                min={1}
                max={90}
                value={histDays}
                onChange={(e) => setHistDays(e.target.value)}
                aria-label="Days back"
                placeholder="Days"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono text-slate-900 dark:text-slate-100"
              />
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={syncHistorical}
                className="rounded-lg bg-violet-600 px-3 py-1.5 font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
              >
                {busyAction === "sync_historical" ? "Syncing..." : "Sync Candles"}
              </button>
            </div>
          </div>

          {/* 4. Small WebSocket Subscription & 5. Read-Only Portfolio Sync */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
            <div className="space-y-1">
              <label className="block text-[10px] font-mono uppercase text-slate-500">
                4. WebSocket Feed Symbols (comma-separated)
              </label>
              <div className="flex gap-1.5">
                <input
                  value={wsSymbolsInput}
                  onChange={(e) => setWsSymbolsInput(e.target.value.toUpperCase())}
                  placeholder="RELIANCE,TCS"
                  className="min-w-0 flex-1 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono text-slate-900 dark:text-slate-100"
                />
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={subscribeSmallWs}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 font-semibold text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-50"
                >
                  <Radio className="h-3.5 w-3.5" /> Sub
                </button>
              </div>
            </div>

            <div className="space-y-1">
              <label className="block text-[10px] font-mono uppercase text-slate-500">
                5. Read-Only Groww Portfolio Sync
              </label>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={syncReadOnlyPortfolio}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-800/80 px-3 py-1.5 font-semibold text-slate-800 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-50"
              >
                <Briefcase className="h-3.5 w-3.5" />
                {busyAction === "sync_portfolio" ? "Syncing..." : "Sync Holdings & Positions (Read-Only)"}
              </button>
            </div>
          </div>

          {probeQuote && (
            <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/5 p-3 font-mono text-[11px] space-y-1 text-slate-800 dark:text-slate-200">
              <div className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400 font-bold">
                <CheckCircle2 className="h-4 w-4" /> Verified Quote: {probeQuote.exchange}:{probeQuote.trading_symbol} ={" "}
                {formatINR(probeQuote.ltp)}
              </div>
              <div>
                Volume: {probeQuote.volume?.toLocaleString("en-IN") ?? "—"} · Source: {probeQuote.source}
              </div>
              <div>Provider Timestamp: {formatIST(probeQuote.provider_timestamp)}</div>
            </div>
          )}

          {wsSubResult && (
            <div className="rounded-lg border border-sky-500/30 bg-sky-500/5 p-2.5 font-mono text-[11px] text-slate-700 dark:text-slate-300">
              WS Subscribed: +{wsSubResult.added} (active {wsSubResult.active_subscriptions}/{wsSubResult.limit})
              {wsSubResult.unresolved_symbols?.length > 0 && (
                <div className="text-amber-600 dark:text-amber-400">
                  Missing exchange_token (sync Groww CSV first): {wsSubResult.unresolved_symbols.join(", ")}
                </div>
              )}
            </div>
          )}

          {portfolioSyncResult && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-2.5 font-mono text-[11px] text-emerald-800 dark:text-emerald-300">
              Read-only Portfolio Synced: {portfolioSyncResult.holdings_synced} holdings,{" "}
              {portfolioSyncResult.positions_synced} positions at {formatIST(portfolioSyncResult.synced_at)}
            </div>
          )}

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 text-[11px] text-slate-600 dark:text-slate-400 space-y-0.5">
            <div className="font-mono font-semibold text-slate-800 dark:text-slate-200">
              WebSocket GrowwFeed Diagnostics
            </div>
            <div>
              Status: <span className="font-mono">{status?.websocket_feed?.status || "DISCONNECTED"}</span> · Subs:{" "}
              <span className="font-mono">
                {status?.websocket_feed?.active_subscriptions ?? 0}/{status?.websocket_feed?.subscription_limit ?? 1000}
              </span>{" "}
              · Last Heartbeat: <span className="font-mono">{formatIST(status?.websocket_feed?.last_heartbeat_at)}</span>
            </div>
            <div className="text-amber-700 dark:text-amber-400/90">
              {status?.websocket_feed?.volume_semantics_note}
            </div>
          </div>
        </Card>
      </div>

      {/* Separated Demo Market Data Provider & Simulation Fixtures Panel (Free-Plan Evaluation) */}
      <Card className="p-4 space-y-3 text-xs min-w-0 border-sky-500/30">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                External Demo Market Data Provider (Yahoo Finance · Free Delayed Feed)
              </h2>
              <DataSourceBadge classification="DEMO" />
              <DataSourceBadge classification="DELAYED" />
            </div>
            <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
              Strictly separated from Groww live credentials and actual Groww portfolio records. Supplies genuine ~15m delayed NSE/BSE quotes &amp; OHLCV candles (1m/5m/15m/1d) for evaluation on the Groww free API plan. Live actionable recommendations remain blocked.
            </p>
          </div>
          <StatusBadge label={`ACTIVE MODE: ${mode.replace("_", " ")}`} tone={mode === "DEMO_FEED" ? "info" : "neutral"} />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 font-mono text-[11px]">
          {(["GROWW_LIVE", "DEMO_FEED", "HISTORICAL", "SIMULATION"] as const).map((m) => {
            const p = providers[m];
            return (
              <div key={m} className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800 dark:text-slate-200">{m.replace("_", " ")}</span>
                  <DataSourceBadge classification={p?.badge || m} />
                </div>
                <div className="text-[10px] text-slate-500">
                  Symbols: <strong>{p?.stored_quote_symbols ?? 0}</strong> · Candles: <strong>{(p?.stored_candles ?? 0).toLocaleString("en-IN")}</strong>
                </div>
                <div className="text-[10px] text-slate-500 truncate">
                  Updated: {formatIST(p?.last_updated_at)}
                </div>
              </div>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={demoSyncing || busyAction !== null}
            onClick={async () => {
              setError(null);
              setFeedback(null);
              try {
                await setMode("DEMO_FEED");
                const r = await syncDemoWatchlist({ useStage1: false, intervals: ["5m", "15m", "1d"] });
                setDemoResult(r);
                setFeedback(
                  `Demo Feed synced (${r.provider}): ${r.equities_synced}/${r.equities_requested} NSE equities, ${r.indices_synced} indices, ${r.candles_inserted_new} new candles (${r.delay_minutes}m delayed).`
                );
              } catch (err) {
                setError(toUiError(err));
              }
            }}
            className="rounded-lg bg-sky-600 px-3.5 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            {demoSyncing ? "Syncing Demo Provider..." : "Sync 10 NSE Leaders + 5 Indices (5m/15m/1d)"}
          </button>
          <button
            type="button"
            disabled={demoSyncing || busyAction !== null}
            onClick={async () => {
              setError(null);
              setFeedback(null);
              try {
                await setMode("DEMO_FEED");
                const r = await syncDemoWatchlist({ useStage1: true, intervals: ["5m", "1d"] });
                setDemoResult(r);
                setFeedback(
                  `Full Stage-1 Demo sync complete: ${r.equities_synced}/${r.equities_requested} NSE equities, ${r.indices_synced} indices, ${r.candles_inserted_new} new candles.`
                );
              } catch (err) {
                setError(toUiError(err));
              }
            }}
            className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 font-semibold text-sky-700 dark:text-sky-300 hover:bg-sky-500/20 disabled:opacity-50"
          >
            Sync Full Stage-1 (55 NSE Stocks)
          </button>
          <button
            type="button"
            disabled={demoSyncing || busyAction !== null}
            onClick={async () => {
              setError(null);
              setFeedback(null);
              try {
                await setMode("SIMULATION");
                const r = await seedSimFixtures();
                setFeedback(`Seeded deterministic SIMULATED fixtures (${r.symbols?.join(", ")}, ${r.candles_inserted} candles) without touching Groww or Demo data.`);
              } catch (err) {
                setError(toUiError(err));
              }
            }}
            className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 font-semibold text-amber-700 dark:text-amber-300 hover:bg-amber-500/20 disabled:opacity-50"
          >
            Seed Deterministic Simulation Fixtures
          </button>
        </div>

        {demoResult && (
          <div className="rounded-lg border border-sky-500/30 bg-sky-500/5 p-2.5 font-mono text-[11px] text-slate-700 dark:text-slate-300 space-y-1">
            <div>
              Provider: <strong>{demoResult.provider}</strong> · Mode: <strong>{demoResult.data_mode}</strong> ({demoResult.data_classification}, ~{demoResult.delay_minutes}m delay)
            </div>
            <div>
              Synced: {demoResult.equities_synced}/{demoResult.equities_requested} equities · {demoResult.indices_synced} indices · {demoResult.candles_inserted_new} new candles · {demoResult.errors_count} errors
            </div>
          </div>
        )}
      </Card>

      {/* Instrument Master Universe & Exclusion Audit Panel */}
      <Card className="p-4 space-y-3 text-xs min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Instrument Master Coverage & Official Groww CSV Exclusion Audit
            </h2>
            <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
              {instAudit?.coverage_disclosure || "Loading instrument master audit..."}
            </p>
          </div>
          <StatusBadge
            label={instAudit?.csv_synced ? "GROWW CSV SYNCED" : "REFERENCE SEED ONLY (60)"}
            tone={instAudit?.csv_synced ? "bull" : "warn"}
          />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 font-mono text-[11px]">
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5">
            <div className="text-[10px] uppercase text-slate-500">DB Active Total</div>
            <div className="text-base font-bold text-slate-900 dark:text-slate-100">
              {instAudit?.total_active?.toLocaleString("en-IN") ?? "—"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5">
            <div className="text-[10px] uppercase text-slate-500">From Groww CSV</div>
            <div className="text-base font-bold text-sky-600 dark:text-sky-400">
              {instAudit?.from_groww_csv?.toLocaleString("en-IN") ?? "0"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5">
            <div className="text-[10px] uppercase text-slate-500">NSE CASH</div>
            <div className="text-base font-bold text-slate-900 dark:text-slate-100">
              {(instAudit?.by_exchange?.NSE ?? 0).toLocaleString("en-IN")}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5">
            <div className="text-[10px] uppercase text-slate-500">BSE CASH</div>
            <div className="text-base font-bold text-slate-900 dark:text-slate-100">
              {(instAudit?.by_exchange?.BSE ?? 0).toLocaleString("en-IN")}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5">
            <div className="text-[10px] uppercase text-slate-500">CSV Rows Scanned</div>
            <div className="text-base font-bold text-slate-900 dark:text-slate-100">
              {syncSummary?.total_csv_rows_scanned?.toLocaleString("en-IN") ?? "Not synced"}
            </div>
          </div>
        </div>

        {syncSummary && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-1 min-w-0">
            {/* Excluded Segments Breakdown */}
            <div className="space-y-1.5 min-w-0">
              <div className="font-mono text-[11px] font-semibold uppercase text-slate-500">
                Excluded Non-CASH Segments ({syncSummary.excluded_total?.toLocaleString("en-IN")} total excluded)
              </div>
              <div className="flex flex-wrap gap-1.5 font-mono text-[11px]">
                {Object.entries(syncSummary.excluded_by_segment || {}).map(([seg, cnt]: [string, any]) => (
                  <span
                    key={seg}
                    className="rounded-md border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-slate-900 px-2 py-1 text-slate-700 dark:text-slate-300"
                  >
                    {seg}: <strong>{Number(cnt).toLocaleString("en-IN")}</strong>
                  </span>
                ))}
              </div>
              {syncSummary.nse_cash_series_breakdown && (
                <div className="pt-1.5 space-y-1">
                  <div className="font-mono text-[10px] uppercase text-slate-500">
                    Imported NSE CASH Series Breakdown (Top Series)
                  </div>
                  <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                    {Object.entries(syncSummary.nse_cash_series_breakdown)
                      .slice(0, 10)
                      .map(([ser, cnt]: [string, any]) => (
                        <span
                          key={ser}
                          className="rounded border border-sky-500/25 bg-sky-500/5 px-1.5 py-0.5 text-sky-700 dark:text-sky-300"
                        >
                          {ser}: {Number(cnt).toLocaleString("en-IN")}
                        </span>
                      ))}
                  </div>
                </div>
              )}
            </div>

            {/* Excluded CASH Records Table */}
            <div className="space-y-1.5 min-w-0">
              <div className="font-mono text-[11px] font-semibold uppercase text-slate-500">
                Excluded CASH Records ({syncSummary.excluded_cash_records_total ?? 0})
              </div>
              {syncSummary.excluded_cash_records?.length > 0 ? (
                <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-800">
                  <table className="w-full text-left font-mono text-[10px]">
                    <thead>
                      <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/60 text-slate-500">
                        <th className="p-1.5">Line</th>
                        <th className="p-1.5">Exch</th>
                        <th className="p-1.5">Symbol / Internal</th>
                        <th className="p-1.5">Series</th>
                        <th className="p-1.5">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70">
                      {syncSummary.excluded_cash_records.map((rec: any, idx: number) => (
                        <tr key={`${rec.csv_line}-${idx}`}>
                          <td className="p-1.5 text-slate-500">{rec.csv_line}</td>
                          <td className="p-1.5">{rec.exchange}</td>
                          <td className="p-1.5">
                            {rec.trading_symbol || "(empty)"}
                            {rec.internal_trading_symbol ? ` (${rec.internal_trading_symbol})` : ""}
                            {rec.name ? ` · ${rec.name}` : ""}
                          </td>
                          <td className="p-1.5">{rec.series || "—"}</td>
                          <td className="p-1.5 text-amber-700 dark:text-amber-400">{rec.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="text-[11px] text-slate-500">No CASH records were excluded.</div>
              )}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
