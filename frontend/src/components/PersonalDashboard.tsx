"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  Briefcase,
  ChevronDown,
  ChevronRight,
  Crosshair,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { apiFetch, formatINR, formatIST, formatNum, formatPct } from "@/lib/api";
import { useDataMode, useLiveTicks } from "@/lib/dataMode";
import { CandlestickChart } from "@/components/CandlestickChart";
import { LivePositionsPanel } from "@/components/LivePositionsPanel";
import { PlainEnglishDecisionBanner } from "@/components/PlainEnglishDecisionBanner";
import { Card, DataSourceBadge, StatusBadge } from "@/components/ui";

const CHART_TIMEFRAMES = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "1d"] as const;

export function PersonalDashboard() {
  const { mode, version } = useDataMode();
  const liveTicks = useLiveTicks();
  const [home, setHome] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  // Interactive Large Live Chart state
  const [selectedSymbol, setSelectedSymbol] = useState<string>("");
  const [timeframe, setTimeframe] = useState<string>("5m");
  const [chartData, setChartData] = useState<any>(null);
  const [chartLoading, setChartLoading] = useState(false);
  const [oppTab, setOppTab] = useState<"buy" | "short" | "exits" | "watch" | "rejected">("buy");
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [readiness, setReadiness] = useState<any>(null);
  const [aiBrief, setAiBrief] = useState<{ status: any; insights: any[]; unread: number }>({
    status: null,
    insights: [],
    unread: 0,
  });

  useEffect(() => {
    Promise.all([
      apiFetch("/api/v1/ai/status").catch(() => null),
      apiFetch("/api/v1/ai/proactive/insights?limit=5").catch(() => null),
      apiFetch("/api/v1/readiness/pre-open").catch(() => null),
    ]).then(([st, ins, rdy]) => {
      const b = st?.provider?.banner;
      setAiBrief({
        status: b ? { banner: `${b.ai_provider} · ${b.model} · ${b.connection}` } : null,
        insights: ins?.insights || ins?.items || [],
        unread: Number(ins?.unread_count || 0),
      });
      if (rdy) setReadiness(rdy);
    });
  }, [version]);

  const openAssistant = (prompt?: string, tab?: "chat" | "insights", autoSend?: boolean) => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("arthadesk:open_ai", { detail: { prompt, tab, autoSend } }));
    }
  };

  const loadHome = useCallback(async () => {
    setError(null);
    try {
      // Fast first paint: load portfolio + market overview (~120ms) while full dashboard/home resolves
      const [fastPortfolio, fastOverview] = await Promise.all([
        apiFetch("/api/v1/portfolio").catch(() => null),
        apiFetch(`/api/v1/market/overview?mode=${mode}`).catch(() => null),
      ]);
      if (fastPortfolio || fastOverview) {
        setHome((prev: any) => ({
          ...(prev || {}),
          data_mode: mode,
          portfolio: fastPortfolio || prev?.portfolio,
          market_overview: fastOverview || prev?.market_overview,
        }));
        const fastSym =
          fastPortfolio?.open_positions?.[0]?.trading_symbol ||
          fastPortfolio?.holdings?.[0]?.trading_symbol ||
          "RELIANCE";
        setSelectedSymbol((prev) => prev || fastSym);
        setLoading(false);
      }

      const res = await apiFetch(`/api/v1/dashboard/home?mode=${mode}`);
      setHome(res);
      setSelectedSymbol((prev) => prev || res?.default_chart_symbol || "RELIANCE");
    } catch (e: any) {
      setError(e.message || "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, [mode]);

  useEffect(() => {
    loadHome();
  }, [loadHome, version]);

  const loadChart = useCallback(
    async (sym: string, tf: string, m: string) => {
      if (!sym) return;
      setChartLoading(true);
      try {
        const baseIv = ["1m", "5m", "15m", "1d"].includes(tf) ? tf : "5m";
        const [res, canon] = await Promise.all([
          apiFetch(
            `/api/v1/market/stock/${encodeURIComponent(sym)}?interval=${encodeURIComponent(baseIv)}&mode=${encodeURIComponent(m)}`
          ),
          apiFetch(
            `/api/v1/market/canonical-candles/${encodeURIComponent(sym)}?timeframe=${encodeURIComponent(tf)}&mode=${encodeURIComponent(m)}`
          ).catch(() => null),
        ]);
        if (canon?.available && canon.candles?.length) {
          res.candles = canon.candles.map((c: any) => ({
            timestamp: c.interval_start,
            open: c.open,
            high: c.high,
            low: c.low,
            close: c.close,
            volume: c.volume,
          }));
        }
        setChartData(res);
      } catch {
        setChartData(null);
      } finally {
        setChartLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (selectedSymbol) {
      loadChart(selectedSymbol, timeframe, mode);
    }
  }, [selectedSymbol, timeframe, mode, version, loadChart]);

  const handleRefreshAll = async () => {
    setRefreshing(true);
    try {
      if (mode === "GROWW_LIVE") {
        await apiFetch("/api/v1/groww/live/refresh?force_when_closed=true", { method: "POST" }).catch(() => null);
      }
      await loadHome();
      if (selectedSymbol) await loadChart(selectedSymbol, timeframe, mode);
    } finally {
      setRefreshing(false);
    }
  };

  const portfolio = home?.portfolio;
  const pSummary = portfolio?.summary;
  const conc = portfolio?.analytics?.concentration_risk;
  const holdings: any[] = portfolio?.holdings || [];
  const openPositions: any[] = portfolio?.open_positions || [];
  const closedPositions: any[] = portfolio?.closed_positions || [];
  const overview = home?.market_overview;
  const indices: any[] = overview?.indices || [];
  const breadth = overview?.breadth;
  const regime = overview?.regime;
  const candidates = home?.candidates;
  const coverage = candidates?.universe_coverage;
  const liveStatus = home?.live_status;
  const alerts: any[] = home?.alerts || [];

  // Build context-aware chart selector options: Actual Holdings -> Positions -> Core Candidates
  const selectorSymbols = useMemo(() => {
    const opts: { symbol: string; label: string; group: string }[] = [];
    const seen = new Set<string>();
    for (const h of holdings) {
      if (!seen.has(h.trading_symbol)) {
        seen.add(h.trading_symbol);
        opts.push({ symbol: h.trading_symbol, label: `${h.display_name || h.trading_symbol} · Holding`, group: "My Holdings" });
      }
    }
    for (const p of [...openPositions, ...closedPositions]) {
      if (!seen.has(p.trading_symbol)) {
        seen.add(p.trading_symbol);
        opts.push({ symbol: p.trading_symbol, label: `${p.display_name || p.trading_symbol} · Position`, group: "Positions" });
      }
    }
    for (const sym of ["RELIANCE", "JPL", "SIEMENS", "TCS", "HDFCBANK", "SBIN", "ICICIBANK", "INFY"]) {
      if (!seen.has(sym)) {
        seen.add(sym);
        opts.push({ symbol: sym, label: sym, group: "Core NSE" });
      }
    }
    return opts;
  }, [holdings, openPositions, closedPositions]);

  const chartLevels = useMemo(
    () => ({
      orh: chartData?.opening_range?.orh,
      orl: chartData?.opening_range?.orl,
      midpoint: chartData?.opening_range?.midpoint,
      entry: chartData?.strategies?.[0]?.entry_reference,
      stopLoss: chartData?.strategies?.[0]?.stop_loss,
      target1: chartData?.strategies?.[0]?.target_1,
      target2: chartData?.strategies?.[0]?.target_2,
    }),
    [chartData]
  );

  // Live tick price override from WebSocket when available
  const activeLiveTick = selectedSymbol ? liveTicks[selectedSymbol.toUpperCase()] : undefined;
  const displayedChartLtp = activeLiveTick?.ltp ?? chartData?.quote?.ltp ?? null;

  // Compute live-adjusted holding values when live WebSocket ticks arrive
  const liveHoldings = useMemo(() => {
    return holdings.map((h) => {
      const tick = liveTicks[String(h.trading_symbol).toUpperCase()];
      const ltp = tick?.ltp ?? (h.current_price != null ? Number(h.current_price) : null);
      const inv = Number(h.invested_value || 0);
      const currVal = ltp != null ? ltp * Number(h.quantity || 0) : null;
      const unr = currVal != null ? currVal - inv : null;
      const pct = unr != null && inv > 0 ? (unr / inv) * 100 : null;
      return { ...h, liveLtp: ltp, liveCurrVal: currVal, liveUnr: unr, livePct: pct };
    });
  }, [holdings, liveTicks]);

  const totalInvestedNum = Number(pSummary?.total_invested || 0);
  const allHoldingsPriced = liveHoldings.length > 0 && liveHoldings.every((h) => h.liveCurrVal != null);
  const totalCurrValNum = allHoldingsPriced ? liveHoldings.reduce((acc, h) => acc + (h.liveCurrVal || 0), 0) : null;
  const totalUnrNum = totalCurrValNum != null ? totalCurrValNum - totalInvestedNum : null;
  const totalRetPct = totalUnrNum != null && totalInvestedNum > 0 ? (totalUnrNum / totalInvestedNum) * 100 : null;

  const oppRows =
    oppTab === "buy"
      ? candidates?.buy_candidates || []
      : oppTab === "short"
      ? candidates?.short_candidates || []
      : oppTab === "exits"
      ? candidates?.exit_monitoring || []
      : oppTab === "watch"
      ? candidates?.watch_candidates || []
      : candidates?.rejected_by_risk || [];

  const anomalyFunnel = home?.anomaly_funnel;
  const survSummary = home?.surveillance_summary;
  const yahooBackup = home?.yahoo_backup_status;
  const apiBudget = home?.api_rate_limiter;
  const activeWarn = survSummary?.active_warnings || {};
  const liveDataReqs = apiBudget?.total_requests_by_category?.live_data ?? 0;
  const liveDataRemaining = apiBudget?.remaining_minute_budget?.live_data ?? 300;

  return (
    <div className="space-y-5 min-w-0 max-w-full">
      {/* Terminal Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
              My Trading Dashboard
            </h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
            {liveStatus?.groww_live_status && mode === "GROWW_LIVE" && (
              <StatusBadge
                label={liveStatus.groww_live_status}
                tone={liveStatus.groww_live_status === "GROWW LIVE" ? "bull" : "bear"}
              />
            )}
            {liveStatus?.model_approval_status && (
              <StatusBadge
                label={`ML: ${liveStatus.model_approval_status}`}
                tone={liveStatus.model_approval_status === "GROWW VALIDATED" ? "bull" : "warn"}
              />
            )}
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            {mode === "GROWW_LIVE" ? "Exclusive Groww Official API" : mode} · Eligible NSE EQ Universe:{" "}
            <strong className="font-mono text-slate-700 dark:text-slate-200">
              {(coverage?.total_eligible_nse_eq || 0).toLocaleString("en-IN")}
            </strong>{" "}
            ({(coverage?.ltp_covered || 0).toLocaleString("en-IN")} LTP covered) · Read-Only Broker (No Auto Orders)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => openAssistant("Give me a concise briefing of my holdings, market status, and top risks today.")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/12 px-2.5 py-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask ArthaDesk AI
          </button>
          <button
            type="button"
            onClick={() => setShowDiagnostics((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111622] px-2.5 py-1.5 text-xs text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            {showDiagnostics ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            Diagnostics
          </button>
          <button
            type="button"
            disabled={refreshing}
            onClick={handleRefreshAll}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing || loading ? "animate-spin" : ""}`} />
            {refreshing ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </div>

      {/* Plain-English Decisions First (v0.8.0) */}
      <PlainEnglishDecisionBanner />

      {/* Prominent MY LIVE POSITIONS Panel (P0 — Actual Groww Intraday + Voice Alerts) */}
      <LivePositionsPanel compact />

      {/* 3-Stage Full-NSE Anomaly Funnel & Position Surveillance Monitoring Strip */}
      {anomalyFunnel && (
        <Card className="p-3.5 border-slate-200/80 dark:border-slate-800/80">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-200">
                NSE Anomaly Funnel &amp; Position Surveillance
              </span>
              <StatusBadge
                label={mode === "GROWW_LIVE" ? "PRIMARY: GROWW" : `MODE: ${mode}`}
                tone={mode === "GROWW_LIVE" ? "bull" : "warn"}
              />
              <StatusBadge
                label={`BACKUP YAHOO: ${yahooBackup?.status || "STANDBY"} (DELAYED)`}
                tone="neutral"
              />
              <span className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
                API: {liveDataReqs} used · {liveDataRemaining}/300 min budget
              </span>
            </div>
            <span className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
              Last Scan: {formatIST(anomalyFunnel.last_full_cycle_completed_at_ist || home?.generated_at_ist)}
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-xs">
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Scanned</div>
              <div className="font-mono font-bold text-slate-900 dark:text-slate-100">
                {(anomalyFunnel.stocks_scanned_last_cycle || 0).toLocaleString("en-IN")} / {(anomalyFunnel.universe_eligible_nse_eq || 0).toLocaleString("en-IN")}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Promoted (S2)</div>
              <div className="font-mono font-bold text-sky-600 dark:text-sky-400">
                {anomalyFunnel.stocks_promoted_stage2 ?? 0}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Validated (S3)</div>
              <div className="font-mono font-bold text-emerald-600 dark:text-emerald-400">
                {anomalyFunnel.stocks_passed_stage3 ?? 0} / {anomalyFunnel.stocks_validated_stage3 ?? 0}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Surveilled Pos</div>
              <div className="font-mono font-bold text-slate-900 dark:text-slate-100">
                {survSummary?.total_positions_under_surveillance ?? 0}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Heavy Selling</div>
              <div className={`font-mono font-bold ${(activeWarn.heavy_selling_warnings || 0) > 0 ? "text-rose-500" : "text-slate-600 dark:text-slate-300"}`}>
                {activeWarn.heavy_selling_warnings ?? 0}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Order-Book</div>
              <div className={`font-mono font-bold ${(activeWarn.order_book_imbalance_warnings || 0) > 0 ? "text-amber-500" : "text-slate-600 dark:text-slate-300"}`}>
                {activeWarn.order_book_imbalance_warnings ?? 0}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">MFE Giveback</div>
              <div className={`font-mono font-bold ${(activeWarn.mfe_giveback_warnings || 0) > 0 ? "text-rose-500" : "text-slate-600 dark:text-slate-300"}`}>
                {activeWarn.mfe_giveback_warnings ?? 0}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2">
              <div className="text-[10px] text-slate-500 uppercase">Mkt Weakness</div>
              <div className={`font-mono font-bold ${(activeWarn.market_weakness_warnings || 0) > 0 ? "text-rose-500" : "text-slate-600 dark:text-slate-300"}`}>
                {activeWarn.market_weakness_warnings ?? 0}
              </div>
            </div>
          </div>
        </Card>
      )}

      {/* ArthaDesk AI Daily Attention & Proactive Monitor Strip */}
      <Card className="p-3.5 border-emerald-500/25 bg-gradient-to-r from-emerald-500/[0.06] via-transparent to-sky-500/[0.06]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-500 to-sky-600 text-white shadow">
              <Sparkles className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-bold text-slate-900 dark:text-slate-100">
                  ArthaDesk AI Assistant &amp; Proactive Attention
                </span>
                <span className="font-mono text-[10px] rounded border border-slate-300 dark:border-slate-700 px-1.5 py-0.5 text-slate-600 dark:text-slate-300">
                  {aiBrief.status?.banner || "AI Assistant Active"}
                </span>
                {aiBrief.unread > 0 && (
                  <StatusBadge label={`${aiBrief.unread} UNREAD INSIGHTS`} tone="warn" />
                )}
              </div>
              <p className="mt-1 text-xs text-slate-600 dark:text-slate-300 truncate max-w-3xl">
                {aiBrief.insights[0]
                  ? `${aiBrief.insights[0].priority || aiBrief.insights[0].severity}: ${aiBrief.insights[0].title} — ${aiBrief.insights[0].deterministic_summary || aiBrief.insights[0].summary}`
                  : "Proactive monitor is watching your real Groww holdings, stop-loss protection plans, ML drift gates, and Groww session health."}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => openAssistant("Good morning. Give me the complete briefing.", "chat", true)}
              className="rounded-lg bg-emerald-600 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-500"
            >
              Morning Briefing
            </button>
            <button
              type="button"
              onClick={() => openAssistant("Review my real Groww holdings (JPL, RELIANCE), concentration risk, and stop-loss protection.", "chat", true)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#111827] px-2.5 py-1.5 text-[11px] font-medium hover:border-emerald-500"
            >
              Review Holdings
            </button>
            <button
              type="button"
              onClick={() => openAssistant(undefined, "insights")}
              className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] font-semibold text-amber-600 dark:text-amber-300 hover:bg-amber-500/20"
            >
              Proactive Insights ({aiBrief.unread})
            </button>
          </div>
        </div>
      </Card>

      {/* Expandable Technical Diagnostics (keeps primary screen clean & institutional) */}
      {showDiagnostics && liveStatus && (
        <Card className="p-3.5 text-xs font-mono space-y-2 border-slate-700/70">
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2 text-[11px]">
            <div>
              <span className="text-slate-500 block">Auth State</span>
              <span className="text-slate-200">{liveStatus.connection_state}</span>
            </div>
            <div>
              <span className="text-slate-500 block">Token Expiry</span>
              <span className="text-slate-200">{formatIST(liveStatus.token_expires_at)}</span>
            </div>
            <div>
              <span className="text-slate-500 block">WebSocket</span>
              <span className="text-slate-200">
                {liveStatus.websocket?.status} ({((liveStatus.websocket?.equity_ticks_received || 0) + (liveStatus.websocket?.index_ticks_received || 0)).toLocaleString("en-IN")} ticks)
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">Calibrated Latency</span>
              <span className="text-slate-200">
                {liveStatus.websocket?.median_latency_ms != null ? `${liveStatus.websocket.median_latency_ms}ms p50` : "—"}
                {liveStatus.websocket?.clock_skew_ms ? ` (skew ${liveStatus.websocket.clock_skew_ms}ms)` : ""}
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">Reconciliation</span>
              <span className="text-slate-200">{liveStatus.quality?.reconciliation_status || "PENDING"}</span>
            </div>
            <div>
              <span className="text-slate-500 block">Groww Candles</span>
              <span className="text-slate-200">{(liveStatus.quality?.groww_candles_stored || 0).toLocaleString("en-IN")}</span>
            </div>
          </div>
          {(liveStatus.data_warnings || []).length > 0 && (
            <div className="space-y-1">
              {liveStatus.data_warnings.map((w: string, i: number) => (
                <div key={i} className="rounded bg-amber-500/10 border border-amber-500/30 px-2.5 py-1 text-[11px] text-amber-200">
                  {w}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {/* MY ACTUAL OPEN GROWW INTRADAY TRADES (Reconciliation Strip) */}
      {readiness && (
        <Card className="p-3 border-amber-500/25 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <span className="font-mono font-bold uppercase text-amber-300">
              Pre-Open Readiness ({readiness.next_trading_session_date})
            </span>
            <StatusBadge
              label={`OVERALL: ${readiness.overall_readiness}`}
              tone={readiness.overall_readiness === "GREEN" ? "bull" : readiness.overall_readiness === "RED" ? "bear" : "warn"}
            />
            <StatusBadge
              label={`GROWW: ${readiness.groww_connection?.state || "DISCONNECTED"}`}
              tone={readiness.groww_connection?.token_valid ? "bull" : "bear"}
            />
            <span className="font-mono text-[11px] text-slate-400">
              G:{readiness.counts?.GREEN ?? 0} · A:{readiness.counts?.AMBER ?? 0} · R:{readiness.counts?.RED ?? 0}
            </span>
          </div>
          <Link href="/system-health" className="text-sky-400 hover:underline font-mono text-[11px]">
            17-Point Checklist &amp; Live Canary →
          </Link>
        </Card>
      )}
      <Card className="p-3.5 border-sky-500/25 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="space-y-0.5 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono font-bold uppercase text-sky-400">MY ACTUAL OPEN GROWW INTRADAY TRADES</span>
            <StatusBadge
              label={`RECONCILIATION: ${portfolio?.reconciliation_status || "STALE"}`}
              tone={portfolio?.reconciliation_status === "SYNCED" ? "bull" : "warn"}
            />
            <span className="font-mono text-slate-300">
              Open: <strong>{openPositions.length}</strong> · Closed Today: <strong>{closedPositions.length}</strong>
            </span>
          </div>
          <div className="text-[11px] text-slate-400 font-mono">
            Last Broker Sync: {formatIST(portfolio?.last_portfolio_sync_at)} ·{" "}
            {portfolio?.verified_margins?.mis_balance_available
              ? `Verified Groww MIS Free Cash: ${formatINR(portfolio.verified_margins.mis_balance_available)} (Clear Cash: ${formatINR(portfolio.verified_margins.clear_cash)})`
              : "Sync Groww to verify free cash & margins"}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/intraday"
            className="rounded-lg bg-sky-600 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-sky-500"
          >
            Open Intraday Command Centre →
          </Link>
        </div>
      </Card>

      {/* SECTION 1: MY PORTFOLIO (Actual Groww Financial Summary) */}
      <section aria-label="My Portfolio">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
            <Briefcase className="h-3.5 w-3.5 text-emerald-400" />
            My Portfolio (Actual Groww — Separate from Paper Simulator)
          </h2>
          <Link href="/portfolio" className="text-xs text-sky-400 hover:underline inline-flex items-center gap-0.5">
            Full Accounting <ArrowUpRight className="h-3 w-3" />
          </Link>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <Card className="p-3.5">
            <div className="text-[11px] text-slate-500 uppercase tracking-wide">Invested Cost</div>
            <div className="mt-1 font-mono text-lg font-bold tabular-nums">{formatINR(pSummary?.total_invested)}</div>
            <div className="text-[11px] text-slate-500 mt-0.5">{pSummary?.holdings_count ?? 0} demat holdings</div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[11px] text-slate-500 uppercase tracking-wide">Current Value</div>
            <div className="mt-1 font-mono text-lg font-bold tabular-nums">
              {totalCurrValNum != null ? formatINR(totalCurrValNum) : "N/A"}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">Groww live LTP basis</div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[11px] text-slate-500 uppercase tracking-wide">Holdings Unrealised</div>
            <div
              className={`mt-1 font-mono text-lg font-bold tabular-nums ${
                totalUnrNum == null ? "text-slate-400" : totalUnrNum >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {totalUnrNum != null ? `${totalUnrNum >= 0 ? "+" : ""}${formatINR(totalUnrNum)}` : "N/A"}
            </div>
            <div className="text-[11px] font-mono text-slate-400 mt-0.5">
              {totalRetPct != null ? formatPct(totalRetPct) : "Awaiting Groww LTP"}
            </div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[11px] text-slate-500 uppercase tracking-wide">Today Realised (Gross)</div>
            <div
              className={`mt-1 font-mono text-lg font-bold tabular-nums ${
                Number(pSummary?.today_realised_pnl_gross || 0) >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {formatINR(pSummary?.today_realised_pnl_gross ?? 0)}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">
              {pSummary?.closed_positions_today_count ?? 0} closed · before charges
            </div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[11px] text-slate-500 uppercase tracking-wide">Open Positions</div>
            <div className="mt-1 font-mono text-lg font-bold tabular-nums">{pSummary?.open_positions_count ?? 0}</div>
            <div className="text-[11px] text-slate-500 mt-0.5">
              Open P&L: {formatINR(pSummary?.open_positions_unrealised_pnl ?? 0)}
            </div>
          </Card>
          <Card className={`p-3.5 ${conc?.breached ? "border-amber-500/40 bg-amber-500/5" : ""}`}>
            <div className="text-[11px] text-slate-500 uppercase tracking-wide">Concentration Risk</div>
            <div className={`mt-1 font-mono text-lg font-bold ${conc?.breached ? "text-amber-400" : "text-emerald-400"}`}>
              {conc?.breached ? `${conc.breached_count} Breaches` : "Within Limit"}
            </div>
            <div className="text-[11px] text-slate-400 mt-0.5 truncate">
              {conc?.breached
                ? (conc.breached_holdings || []).map((b: any) => `${b.symbol} ${b.invested_weight_pct}%`).join(" · ")
                : `Limit <= ${conc?.threshold_pct ?? 25}%`}
            </div>
          </Card>
        </div>
      </section>

      {/* SECTION 2: MARKET OVERVIEW STRIP */}
      <section aria-label="Market Overview">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Market Pulse · Regime:{" "}
            <span className="font-mono text-slate-900 dark:text-slate-100">{regime?.regime || "UNCERTAIN"}</span>
            {" · "}Breadth:{" "}
            <span className="font-mono text-emerald-400">{breadth?.advancing ?? "N/A"} Adv</span> /{" "}
            <span className="font-mono text-rose-400">{breadth?.declining ?? "N/A"} Dec</span>
          </h2>
          <Link href="/market-overview" className="text-xs text-sky-400 hover:underline inline-flex items-center gap-0.5">
            Market Overview <ArrowUpRight className="h-3 w-3" />
          </Link>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
          {indices.map((idx) => {
            const liveIdx = liveTicks[String(idx.symbol).toUpperCase()];
            const val = liveIdx?.ltp ?? idx.value;
            return (
              <Card key={`${idx.exchange}-${idx.symbol}`} className="p-3 min-w-0">
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono text-[11px] font-bold truncate">
                    {idx.symbol === "MIDCPNIFTY" ? "MIDCAP SELECT" : idx.name}
                  </span>
                  <span
                    className={`font-mono text-[11px] font-semibold ${
                      idx.change_pct == null ? "text-slate-500" : idx.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {idx.change_pct != null ? formatPct(idx.change_pct) : "—"}
                  </span>
                </div>
                <div className="mt-1 font-mono text-base font-bold tabular-nums">
                  {val != null ? formatNum(val) : "N/A"}
                </div>
                <div className="mt-0.5 text-[10px] font-mono text-slate-500 truncate">
                  {idx.available ? `${idx.source} · ${formatIST(idx.timestamp || idx.retrieved_at)}` : "UNAVAILABLE"}
                </div>
              </Card>
            );
          })}
        </div>
      </section>

      {/* SECTION 5 (PROMINENT ABOVE-FOLD): LARGE LIVE INTERACTIVE CHART */}
      <section aria-label="Large Live Interactive Chart" className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Live Interactive Chart
            </h2>
            <select
              aria-label="Select chart stock"
              value={selectedSymbol}
              onChange={(e) => setSelectedSymbol(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#111622] px-2.5 py-1 font-mono text-xs font-semibold text-slate-900 dark:text-slate-100"
            >
              {selectorSymbols.map((opt) => (
                <option key={opt.symbol} value={opt.symbol}>
                  {opt.label}
                </option>
              ))}
            </select>
            {displayedChartLtp != null && (
              <span className="font-mono text-sm font-bold text-slate-900 dark:text-slate-100">
                {formatINR(displayedChartLtp)}
              </span>
            )}
            {chartData?.quote?.change_pct != null && (
              <span
                className={`font-mono text-xs font-semibold ${
                  chartData.quote.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {formatPct(chartData.quote.change_pct)}
              </span>
            )}
            <Link
              href={`/stock/${encodeURIComponent(selectedSymbol || "RELIANCE")}`}
              className="text-xs text-sky-400 hover:underline inline-flex items-center gap-0.5"
            >
              Full Analysis <ArrowUpRight className="h-3 w-3" />
            </Link>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {CHART_TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`rounded px-2 py-1 font-mono text-[11px] border transition-colors ${
                  timeframe === tf
                    ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-400 font-semibold"
                    : "border-slate-300 dark:border-slate-800 text-slate-500 hover:text-slate-200"
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>

        <CandlestickChart
          symbol={`${chartData?.instrument?.company_name || selectedSymbol} (${selectedSymbol} · ${timeframe} · ${mode.replace("_", " ")})`}
          candles={chartData?.candles || []}
          height={420}
          livePrice={activeLiveTick?.ltp ?? null}
          levels={chartLevels}
        />
        {chartLoading && <div className="text-[11px] font-mono text-slate-500">Loading verified Groww candles...</div>}
      </section>

      {/* SECTIONS 3 & 4: MY INVESTMENTS & POSITIONS + TODAY'S OPPORTUNITIES */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* SECTION 4: MY INVESTMENTS & POSITIONS */}
        <Card className="xl:col-span-6 p-4 space-y-3 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              My Investments & Positions (Actual Groww)
            </h2>
            <Link href="/portfolio" className="text-xs text-sky-400 hover:underline">
              Manage →
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-left text-[11px] text-slate-500">
                  <th className="pb-2 pr-3">Security</th>
                  <th className="pb-2 pr-3 text-right">Qty</th>
                  <th className="pb-2 pr-3 text-right">Avg</th>
                  <th className="pb-2 pr-3 text-right">LTP</th>
                  <th className="pb-2 pr-3 text-right">P&L</th>
                  <th className="pb-2 text-right">Weight</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70">
                {liveHoldings.map((h) => (
                  <tr
                    key={h.trading_symbol}
                    onClick={() => setSelectedSymbol(h.trading_symbol)}
                    className="cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800/40"
                  >
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-slate-900 dark:text-slate-100">{h.display_name || h.trading_symbol}</div>
                      <div className="text-[10px] font-mono text-slate-500">
                        {h.sector} · ISIN {h.isin || "—"}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3 text-right font-mono">{h.quantity}</td>
                    <td className="py-2.5 pr-3 text-right font-mono">{formatINR(h.average_price)}</td>
                    <td className="py-2.5 pr-3 text-right font-mono font-semibold">
                      {h.liveLtp != null ? formatINR(h.liveLtp) : "N/A"}
                    </td>
                    <td
                      className={`py-2.5 pr-3 text-right font-mono font-semibold ${
                        h.liveUnr == null ? "text-slate-400" : h.liveUnr >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {h.liveUnr != null ? `${h.liveUnr >= 0 ? "+" : ""}${formatINR(h.liveUnr)}` : "N/A"}
                      {h.livePct != null && <div className="text-[10px]">{formatPct(h.livePct)}</div>}
                    </td>
                    <td className="py-2.5 text-right font-mono">
                      <span className={h.concentration_breached ? "text-amber-400 font-semibold" : "text-slate-400"}>
                        {h.invested_weight_pct ?? h.weight_pct}%
                      </span>
                    </td>
                  </tr>
                ))}
                {closedPositions.map((p) => (
                  <tr
                    key={`closed-${p.trading_symbol}`}
                    onClick={() => setSelectedSymbol(p.trading_symbol)}
                    className="cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800/40 bg-slate-500/5"
                  >
                    <td className="py-2 pr-3">
                      <div className="font-semibold text-slate-800 dark:text-slate-200">{p.display_name || p.trading_symbol}</div>
                      <div className="text-[10px] font-mono text-slate-500">MIS Closed Today (Qty 0)</div>
                    </td>
                    <td className="py-2 pr-3 text-right font-mono">0</td>
                    <td className="py-2 pr-3 text-right font-mono">{formatINR(p.average_price)}</td>
                    <td className="py-2 pr-3 text-right font-mono">{p.current_price ? formatINR(p.current_price) : "—"}</td>
                    <td
                      className={`py-2 pr-3 text-right font-mono font-semibold ${
                        Number(p.realised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {formatINR(p.realised_pnl)}
                      <div className="text-[10px] text-slate-500">Gross</div>
                    </td>
                    <td className="py-2 text-right font-mono text-[10px] text-slate-500">CLOSED</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        {/* SECTION 3: TODAY'S OPPORTUNITIES (Authoritative Central Engine) */}
        <Card className="xl:col-span-6 p-4 space-y-3 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
              <Crosshair className="h-4 w-4 text-sky-400" />
              Today&apos;s Opportunities (Central Risk Engine)
            </h2>
            <Link href="/scanner" className="text-xs text-sky-400 hover:underline">
              Full NSE Scanner →
            </Link>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              { id: "buy", label: `Buy (${candidates?.counts?.buy_candidates ?? 0})` },
              { id: "short", label: `Short (${candidates?.counts?.short_candidates ?? 0})` },
              { id: "exits", label: `Holding Exits (${candidates?.counts?.exit_monitoring ?? 0})` },
              { id: "watch", label: `Watch (${candidates?.counts?.watch_candidates ?? 0})` },
              { id: "rejected", label: `Rejected (${candidates?.counts?.rejected_by_risk ?? 0})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setOppTab(tab.id as any)}
                className={`rounded-md px-2.5 py-1 text-[11px] font-medium border ${
                  oppTab === tab.id
                    ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                    : "border-slate-300 dark:border-slate-800 text-slate-500 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {oppRows.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-700/80 p-5 text-center text-xs text-slate-400">
              <div className="font-semibold text-slate-200">WAIT / NO TRADE</div>
              <p className="mt-1">
                No symbols currently qualify in this bucket under strict Groww data-quality, risk veto, and model-validation gates.
                ArthaDesk never invents signals to fill empty panels.
              </p>
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {oppRows.slice(0, 8).map((item: any, idx: number) => (
                <div
                  key={`${item.symbol}-${idx}`}
                  onClick={() => setSelectedSymbol(item.symbol)}
                  className="cursor-pointer rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 hover:border-sky-500/40 transition-colors"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-xs text-slate-900 dark:text-slate-100">
                        {item.display_name || item.symbol}
                      </span>
                      <StatusBadge
                        label={item.status || item.classification || "NO TRADE"}
                        tone={
                          item.status === "RISK APPROVED"
                            ? "bull"
                            : item.status === "REJECTED BY RISK"
                            ? "bear"
                            : "warn"
                        }
                      />
                    </div>
                    <span className="font-mono text-xs font-semibold">
                      {item.current_ltp != null
                        ? formatINR(item.current_ltp)
                        : item.reference_price != null
                        ? formatINR(item.reference_price)
                        : "—"}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400 flex flex-wrap gap-x-3 gap-y-0.5">
                    {item.strategy && <span>Strategy: {item.strategy}</span>}
                    {item.stop_loss && <span>SL: {formatINR(item.stop_loss)}</span>}
                    {item.target_1 && <span>T1: {formatINR(item.target_1)}</span>}
                    {item.quantity_display && <span>Qty: {item.quantity_display}</span>}
                    {item.model_status && <span>ML: {item.model_status}</span>}
                  </div>
                  {(item.rejection_reasons?.[0] || item.risk_flags?.[0] || item.reasons?.[0]) && (
                    <div className="mt-1 text-[11px] text-amber-400/90 truncate">
                      {item.rejection_reasons?.[0] || item.risk_flags?.[0] || item.reasons?.[0]}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* SECTIONS 6 & 7: POSITIONS & RISK + NOTIFICATIONS & SYSTEM INTELLIGENCE */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* SECTION 6: POSITIONS & RISK */}
        <Card className="xl:col-span-6 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
              <ShieldAlert className="h-4 w-4 text-amber-400" />
              Positions & Risk Protection
            </h2>
            <Link href="/position-protection" className="text-xs text-sky-400 hover:underline">
              Protection Centre →
            </Link>
          </div>
          <div className="grid grid-cols-2 gap-2.5 text-xs">
            <div className="rounded-lg bg-slate-100 dark:bg-slate-900/70 p-3">
              <div className="text-slate-500 text-[11px]">Intraday Square-Off Guard</div>
              <div className="font-mono font-bold mt-0.5 text-slate-900 dark:text-slate-100">15:15 IST Mandatory</div>
              <div className="text-[11px] text-slate-500 mt-0.5">No naked overnight cash shorts</div>
            </div>
            <div className="rounded-lg bg-slate-100 dark:bg-slate-900/70 p-3">
              <div className="text-slate-500 text-[11px]">Trading Capital Config</div>
              <div className="font-mono font-bold mt-0.5 text-slate-900 dark:text-slate-100">
                {pSummary?.configured_capital ? formatINR(pSummary.configured_capital) : "UNCONFIGURED"}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                {pSummary?.configured_capital ? "Risk sizing active" : "Set in /settings for qty sizing"}
              </div>
            </div>
          </div>
          {conc?.breached && (
            <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 p-3 text-xs space-y-1">
              <div className="font-semibold text-amber-300 flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5" />
                Portfolio Concentration Limit ({conc.threshold_pct}%) Breached by ALL {conc.breached_count} Holdings
              </div>
              {(conc.breached_holdings || []).map((b: any) => (
                <div key={b.symbol} className="font-mono text-[11px] text-amber-100/90">
                  • {b.display_name}: Invested {b.invested_weight_pct}%
                  {b.market_value_weight_pct != null ? ` · Market Value ${b.market_value_weight_pct}%` : ""} (+{b.excess_pct}% over limit)
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* SECTION 7: NOTIFICATIONS & SYSTEM INTELLIGENCE */}
        <Card className="xl:col-span-6 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
              <Bell className="h-4 w-4 text-sky-400" />
              What Needs My Attention Right Now
            </h2>
            <Link href="/alerts" className="text-xs text-sky-400 hover:underline">
              All Alerts →
            </Link>
          </div>
          {alerts.length === 0 ? (
            <div className="rounded-lg border border-slate-800 p-4 text-xs text-slate-400 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              No active unacknowledged alerts. Groww feed, portfolio reconciliation, and risk checks are monitored automatically.
            </div>
          ) : (
            <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
              {alerts.slice(0, 6).map((a) => (
                <div
                  key={a.id}
                  className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 text-xs flex items-start justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-900 dark:text-slate-100 truncate">
                      {a.symbol ? `[${a.symbol}] ` : ""}
                      {a.title}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400 line-clamp-2">{a.message}</div>
                  </div>
                  <span className="shrink-0 font-mono text-[10px] text-slate-500">{formatIST(a.triggered_at)}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* SECTION 8: MISSED OPPORTUNITIES & FULL-NSE SCANNER AUDIT (Categories A-H) */}
      {home?.missed_opportunity_audit && (
        <Card className="p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Missed Opportunities &amp; Full-NSE Scanner Audit (Independent of Watchlist)
              </h2>
              <p className="text-[11px] text-slate-500">
                Audits NSE equities with &ge;{home.missed_opportunity_audit.min_move_threshold_pct}% intraday move/range across all{" "}
                {(coverage?.total_eligible_nse_eq || 0).toLocaleString("en-IN")} eligible stocks · Failure classes A–H
              </p>
            </div>
            <span className="font-mono text-[11px] text-slate-500">
              Audited: {home.missed_opportunity_audit.total_big_movers_audited ?? 0} movers · Date:{" "}
              {home.missed_opportunity_audit.session_date}
            </span>
          </div>
          {(home.missed_opportunity_audit.items || []).length === 0 ? (
            <div className="text-xs text-slate-500">No big intraday movers (&ge;2.5%) recorded for this session yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left font-mono">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Symbol</th>
                    <th className="py-2 pr-3 text-right">LTP</th>
                    <th className="py-2 pr-3 text-right">Max Move</th>
                    <th className="py-2 pr-3">Legs</th>
                    <th className="py-2 pr-3">Continuation</th>
                    <th className="py-2 pr-3">Audit Class</th>
                    <th className="py-2">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70">
                  {(home.missed_opportunity_audit.items || []).slice(0, 12).map((m: any) => (
                    <tr
                      key={m.symbol}
                      onClick={() => setSelectedSymbol(m.symbol)}
                      className="cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800/40"
                    >
                      <td className="py-1.5 pr-3 font-bold text-slate-900 dark:text-slate-100">{m.symbol}</td>
                      <td className="py-1.5 pr-3 text-right">{formatINR(m.ltp)}</td>
                      <td className="py-1.5 pr-3 text-right text-emerald-500 font-semibold">+{m.max_intraday_move_pct}%</td>
                      <td className="py-1.5 pr-3">{m.momentum_legs}</td>
                      <td className="py-1.5 pr-3">
                        <StatusBadge
                          label={m.continuation_status}
                          tone={
                            m.continuation_status === "FRESH_CONTINUATION_ENTRY"
                              ? "bull"
                              : m.continuation_status === "TOO_EXTENDED_DO_NOT_CHASE"
                              ? "warn"
                              : "neutral"
                          }
                        />
                      </td>
                      <td className="py-1.5 pr-3 text-[11px]">{m.failure_classification}</td>
                      <td className="py-1.5 text-[11px] text-slate-500 truncate max-w-xs">{m.why_missed_or_status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
