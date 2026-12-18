"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, RefreshCw } from "lucide-react";
import { apiFetch, formatINR, formatIST, formatNum, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, EmptyState, MetricCard, StatusBadge, stateTone } from "@/components/ui";

export default function MarketOverviewPage() {
  const { mode, setMode, syncDemoWatchlist, syncing, version } = useDataMode();
  const [data, setData] = useState<any>(null);
  const [liveDash, setLiveDash] = useState<any>(null);
  const [liveBusy, setLiveBusy] = useState(false);
  const [stage, setStage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (s = stage, m = mode) => {
      setLoading(true);
      setError(null);
      try {
        const [res, liveRes] = await Promise.all([
          apiFetch(`/api/v1/market/overview?universe_stage=${s}&mode=${m}`),
          apiFetch("/api/v1/groww/live-dashboard-status").catch(() => null),
        ]);
        setData(res);
        setLiveDash(liveRes);
      } catch (e: any) {
        setError(e.message || "Failed to load market overview");
      } finally {
        setLoading(false);
      }
    },
    [stage, mode]
  );

  const triggerGrowwRefresh = async () => {
    setLiveBusy(true);
    setError(null);
    try {
      await apiFetch("/api/v1/groww/live/refresh?force_when_closed=true", { method: "POST" });
      await load(stage, mode);
    } catch (e: any) {
      setError(e.message || "Groww live refresh failed");
    } finally {
      setLiveBusy(false);
    }
  };

  useEffect(() => {
    load(stage, mode);
  }, [stage, mode, version, load]);

  const handleEnableDemoAndSync = async () => {
    setError(null);
    try {
      await setMode("DEMO_FEED");
      await syncDemoWatchlist({ useStage1: false, intervals: ["5m", "1d"] });
      await load(stage, "DEMO_FEED");
    } catch (e: any) {
      setError(e.message || "Demo watchlist sync failed");
    }
  };

  const breadth = data?.breadth;
  const hasBreadthData = Boolean(breadth?.data_available);
  const modeInfo = data?.data_mode_info;

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Market Overview</h1>
            <DataSourceBadge classification={modeInfo?.badge || mode} />
            {data?.market_phase?.display_label && (
              <StatusBadge label={`NSE: ${data.market_phase.display_label}`} tone={data.market_phase.is_open ? "bull" : "neutral"} />
            )}
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Active Provider: <span className="font-mono text-slate-700 dark:text-slate-300">{modeInfo?.provider_name || "—"}</span>
            {" · "}Data Timestamp: <span className="font-mono">{formatIST(data?.latest_data_timestamp)}</span>
            {" · "}Retrieved: <span className="font-mono">{formatIST(data?.last_updated_at)}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={stage}
            onChange={(e) => setStage(Number(e.target.value))}
            aria-label="Universe stage"
            className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#10151f] px-3 py-1.5 text-xs"
          >
            <option value={1}>Stage 1: NIFTY 50 + Leaders</option>
            <option value={2}>Stage 2: NIFTY 100</option>
            <option value={3}>Stage 3: NIFTY 200</option>
            <option value={4}>Stage 4: NIFTY 500</option>
            <option value={5}>Stage 5: All Active NSE Cash</option>
          </select>
          <button
            type="button"
            onClick={() => load(stage, mode)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#151c2a] px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {mode === "GROWW_LIVE" && liveDash && (
        <Card className="p-4 border-emerald-500/30 bg-emerald-500/5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                label={liveDash.groww_live_status || "GROWW LIVE"}
                tone={liveDash.groww_live_status === "GROWW LIVE" ? "bull" : "bear"}
              />
              <StatusBadge
                label={`AUTH: ${liveDash.connection_state || "UNKNOWN"}`}
                tone={liveDash.token_valid ? "bull" : liveDash.daily_approval_required ? "warn" : "bear"}
              />
              <StatusBadge
                label={`WS: ${liveDash.websocket?.status || "DISCONNECTED"}`}
                tone={liveDash.websocket?.status === "CONNECTED" ? "bull" : "warn"}
              />
              <StatusBadge
                label={`RECONCILIATION: ${liveDash.quality?.reconciliation_status || "PENDING"}`}
                tone={
                  liveDash.quality?.reconciliation_status === "VERIFIED"
                    ? "bull"
                    : liveDash.quality?.reconciliation_status === "DIVERGENT"
                    ? "bear"
                    : "info"
                }
              />
              <StatusBadge
                label={`ML MODEL: ${liveDash.model_approval_status || "MODEL NOT VALIDATED"}`}
                tone={liveDash.model_approval_status === "GROWW VALIDATED" ? "bull" : "warn"}
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={liveBusy}
                onClick={triggerGrowwRefresh}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-600/20 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-600/30 disabled:opacity-50"
              >
                <RefreshCw className={`h-3 w-3 ${liveBusy ? "animate-spin" : ""}`} />
                {liveBusy ? "Refreshing Groww..." : "Refresh Groww Quotes"}
              </button>
              <Link
                href="/groww-connection"
                className="text-[11px] font-medium text-sky-400 hover:underline"
              >
                Groww Health →
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2 text-[11px] font-mono">
            <div className="rounded bg-slate-900/60 px-2.5 py-1.5">
              <div className="text-slate-400">Token Expiry</div>
              <div className="text-slate-200 truncate">{formatIST(liveDash.token_expires_at)}</div>
            </div>
            <div className="rounded bg-slate-900/60 px-2.5 py-1.5">
              <div className="text-slate-400">Last Provider TS</div>
              <div className="text-slate-200 truncate">{formatIST(liveDash.timestamps?.last_provider_timestamp)}</div>
            </div>
            <div className="rounded bg-slate-900/60 px-2.5 py-1.5">
              <div className="text-slate-400">WS Delay / Ticks</div>
              <div className="text-slate-200 truncate">
                {liveDash.websocket?.avg_provider_delay_ms != null ? `${liveDash.websocket.avg_provider_delay_ms}ms` : "—"} ·{" "}
                {(liveDash.websocket?.equity_ticks_received || 0) + (liveDash.websocket?.index_ticks_received || 0)} ticks
              </div>
            </div>
            <div className="rounded bg-slate-900/60 px-2.5 py-1.5">
              <div className="text-slate-400">Candle / Vol Quality</div>
              <div className="text-slate-200 truncate">
                {liveDash.quality?.candle_quality_status || "UNVERIFIED"} / {liveDash.quality?.volume_quality_status || "UNVERIFIED"}
              </div>
            </div>
            <div className="rounded bg-slate-900/60 px-2.5 py-1.5">
              <div className="text-slate-400">Groww Candles</div>
              <div className="text-slate-200">{(liveDash.quality?.groww_candles_stored || 0).toLocaleString("en-IN")}</div>
            </div>
            <div className="rounded bg-slate-900/60 px-2.5 py-1.5">
              <div className="text-slate-400">Paper Forward Logs</div>
              <div className="text-slate-200">
                {liveDash.paper_forward_status?.groww_live_forward_predictions || 0} (Read-Only)
              </div>
            </div>
          </div>

          {(liveDash.data_warnings || []).length > 0 && (
            <div className="space-y-1">
              {liveDash.data_warnings.map((w: string, i: number) => (
                <div
                  key={i}
                  className="rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-200"
                >
                  {w}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {mode === "GROWW_LIVE" && !data?.groww_live_entitled && (
        <DomainBanner
          domain="DISCONNECTED"
          message="GROWW DISCONNECTED / DATA UNAVAILABLE: Groww live market-data entitlement or token is currently unavailable. Stale prices are never substituted and zero Yahoo fallback is permitted in GROWW_LIVE mode."
        />
      )}
      {mode === "DEMO_FEED" && (
        <DomainBanner
          domain="DEMO_FEED"
          message="Displaying external NSE/BSE market observations via Yahoo Finance Chart API v8 (SLN2310: BSE .BO 15m delayed; NSE .NS listed real-time via ICE Data Services, HTTP-polled, not tick-by-tick WebSocket). Live actionable recommendations remain blocked (WAIT / NO TRADE)."
        />
      )}
      {mode === "SIMULATION" && (
        <DomainBanner
          domain="SIMULATION"
          message="Displaying deterministic synthetic fixtures for offline testing. These are NOT real market observations."
        />
      )}
      {mode === "HISTORICAL" && (
        <DomainBanner
          domain="HISTORICAL_BACKTEST"
          message="Displaying archived PostgreSQL historical market observations for study, replay, and backtesting only."
        />
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {/* Supported Indices Strip */}
      <section>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Supported Benchmark Indices
          </h2>
          <span className="text-[11px] font-mono text-slate-500">
            Exchange: NSE / BSE · Timezone: IST · Source verified per tile
          </span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {(data?.indices || []).map((idx: any) => (
            <Card key={`${idx.exchange}-${idx.symbol}`} className="p-3.5 min-w-0">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-bold truncate" title={idx.name}>
                  {idx.symbol === "FINNIFTY"
                    ? "FINNIFTY"
                    : idx.symbol === "MIDCPNIFTY"
                    ? "MIDCAP SELECT"
                    : idx.name}
                </span>
                <div className="shrink-0">
                  <DataSourceBadge classification={idx.available ? idx.data_classification : "UNAVAILABLE"} />
                </div>
              </div>
              <div className="mt-2 font-mono text-lg font-bold tabular-nums">
                {idx.available ? formatNum(idx.value) : "N/A"}
              </div>
              <div className="mt-1 flex items-center justify-between text-[11px] font-mono">
                <span
                  className={
                    idx.change_pct === null
                      ? "text-slate-500"
                      : idx.change_pct >= 0
                      ? "text-emerald-400"
                      : "text-rose-400"
                  }
                >
                  {idx.available
                    ? formatPct(idx.change_pct)
                    : mode === "GROWW_LIVE"
                    ? "Groww live unavailable"
                    : "Not synced yet"}
                </span>
                <span className="text-slate-500">{idx.exchange}</span>
              </div>
              {idx.available && (
                <div className="mt-2 border-t border-slate-200 dark:border-slate-800/70 pt-1.5 text-[10px] text-slate-500 font-mono space-y-0.5">
                  <div>
                    H: {formatNum(idx.high)} · L: {formatNum(idx.low)}
                  </div>
                  <div className="truncate">
                    {idx.freshness_status} · {formatIST(idx.timestamp)}
                  </div>
                </div>
              )}
            </Card>
          ))}
        </div>
      </section>

      {/* Market Breadth & Regime */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 min-w-0">
        <Card className="p-4 lg:col-span-2 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold">Universe Market Breadth</h2>
              <p className="text-xs text-slate-500">
                {breadth?.universe_label || "Stage 1 (NIFTY 50 + Leaders)"} · Coverage ({mode.replace("_", " ")}):{" "}
                <span className="font-mono font-semibold text-slate-700 dark:text-slate-300">
                  {breadth?.covered_count ?? 0} / {breadth?.universe_total ?? 55} ({breadth?.coverage_pct ?? 0}%)
                </span>
              </p>
            </div>
            <Link
              href="/screener"
              className="inline-flex items-center gap-1 text-xs font-medium text-emerald-500 dark:text-emerald-400 hover:underline"
            >
              Open Screener <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <MetricCard
              label="Advancing"
              value={hasBreadthData && breadth?.advancing !== null ? String(breadth.advancing) : "N/A"}
              tone={hasBreadthData ? "bull" : "neutral"}
            />
            <MetricCard
              label="Declining"
              value={hasBreadthData && breadth?.declining !== null ? String(breadth.declining) : "N/A"}
              tone={hasBreadthData ? "bear" : "neutral"}
            />
            <MetricCard
              label="Unchanged"
              value={hasBreadthData && breadth?.unchanged !== null ? String(breadth.unchanged) : "N/A"}
              tone="neutral"
            />
            <MetricCard
              label="A/D Ratio"
              value={
                hasBreadthData && breadth?.ad_ratio !== null && breadth?.ad_ratio !== undefined
                  ? String(breadth.ad_ratio)
                  : "N/A"
              }
              tone={hasBreadthData ? "info" : "neutral"}
            />
          </div>
        </Card>

        <Card className="p-4 flex flex-col justify-between min-w-0">
          <div>
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Market Regime</h2>
              <StatusBadge
                label={data?.regime?.regime || "UNCERTAIN"}
                tone={stateTone(data?.regime?.regime || "UNCERTAIN")}
              />
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
              {data?.regime?.confidence_note || "Awaiting completed NIFTY 5m candles for deterministic regime detection."}
            </p>
            <div className="mt-3 rounded-lg bg-slate-100 dark:bg-[#141b28] p-2.5 text-xs space-y-1">
              <div className="text-[10px] font-mono uppercase text-slate-500">Adaptive Guidance</div>
              <div className="text-slate-700 dark:text-slate-200 font-medium">
                {mode !== "GROWW_LIVE"
                  ? "WAIT / NO TRADE (Live Blocked — Demo/Study Only)"
                  : data?.regime?.action_guidance || "WAIT / NO TRADE"}
              </div>
              {data?.regime?.mode_note && (
                <div className="text-[11px] text-amber-700 dark:text-amber-400">{data.regime.mode_note}</div>
              )}
            </div>
          </div>
          <Link
            href="/regime"
            className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-sky-500 dark:text-sky-400 hover:underline"
          >
            Inspect Regime Rules & Prioritisation <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </Card>
      </div>

      {/* Movers or Transparent Empty State */}
      {data?.empty_state_reason ? (
        <EmptyState
          title={`No ${mode.replace("_", " ")} Observations Stored Yet`}
          description={data.empty_state_reason}
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <button
                type="button"
                disabled={syncing}
                onClick={handleEnableDemoAndSync}
                className="rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50 transition"
              >
                {syncing ? "Syncing Demo Watchlist..." : "Switch to DEMO FEED & Sync 10 NSE Leaders"}
              </button>
              <Link
                href="/groww-connection"
                className="rounded-lg border border-slate-300 dark:border-slate-700 px-4 py-2 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 transition"
              >
                Groww API & Data Providers
              </Link>
              <Link
                href="/paper-trading"
                className="rounded-lg border border-amber-500/40 px-4 py-2 text-xs font-semibold text-amber-700 dark:text-amber-300 hover:bg-amber-500/10 transition"
              >
                Open Independent Paper Trading
              </Link>
            </div>
          }
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 min-w-0">
          {[
            { title: "Top Gainers", rows: data?.top_gainers || [] },
            { title: "Top Losers", rows: data?.top_losers || [] },
            { title: "Most Active (Traded Value)", rows: data?.most_active || [] },
          ].map((panel) => (
            <Card key={panel.title} className="overflow-hidden min-w-0">
              <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  {panel.title}
                </span>
                <DataSourceBadge classification={modeInfo?.data_classification || "UNAVAILABLE"} />
              </div>
              <div className="divide-y divide-slate-200 dark:divide-slate-800/70">
                {panel.rows.map((r: any) => (
                  <Link
                    key={r.symbol}
                    href={`/stock/${r.symbol}`}
                    className="flex items-center justify-between px-4 py-2.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800/40 transition"
                  >
                    <div className="min-w-0">
                      <div className="font-mono font-bold">{r.symbol}</div>
                      <div className="text-[11px] text-slate-500 truncate">
                        {r.sector} · {r.freshness_status}
                      </div>
                    </div>
                    <div className="text-right font-mono tabular-nums shrink-0 ml-2">
                      <div>{formatINR(r.ltp)}</div>
                      <div className={(r.change_pct || 0) >= 0 ? "text-emerald-500 dark:text-emerald-400" : "text-rose-500 dark:text-rose-400"}>
                        {formatPct(r.change_pct)}
                      </div>
                    </div>
                  </Link>
                ))}
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
