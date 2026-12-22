"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Crosshair,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import { apiFetch, formatINR, formatIST, formatNum, formatPct } from "@/lib/api";
import { useDataMode, useSymbolTick } from "@/lib/dataMode";
import { CandlestickChart } from "@/components/CandlestickChart";
import { LivePositionsPanel } from "@/components/LivePositionsPanel";
import { PlainEnglishDecisionBanner } from "@/components/PlainEnglishDecisionBanner";
import { Card, DataSourceBadge, StatusBadge } from "@/components/ui";

const SCANNER_TABS = [
  "TOP LONG WATCHLIST",
  "TOP SHORT WATCHLIST",
  "OPENING RANGE BREAKOUT",
  "OPENING RANGE BREAKDOWN",
  "VWAP RECLAIM",
  "VWAP BREAKDOWN",
  "HIGH RELATIVE VOLUME",
  "MOMENTUM",
  "REVERSAL WATCH",
  "AVOID",
  "INSUFFICIENT DATA",
] as const;

export default function IntradayCommandCentrePage() {
  const { mode, version } = useDataMode();
  const [selectedSymbol, setSelectedSymbol] = useState("RELIANCE");
  const [timeframe, setTimeframe] = useState<"1m" | "5m">("5m");
  const [activeBucket, setActiveBucket] = useState<(typeof SCANNER_TABS)[number]>("OPENING RANGE BREAKOUT");
  const [data, setData] = useState<any>(null);
  const [microScalp, setMicroScalp] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [syncingBroker, setSyncingBroker] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const liveTick = useSymbolTick(selectedSymbol);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const res = await apiFetch(
        `/api/v1/intraday/command-centre?mode=${encodeURIComponent(mode)}&symbol=${encodeURIComponent(selectedSymbol)}&timeframe=${timeframe}`
      );
      setData(res);
    } catch (e: any) {
      setError(e?.message || "Failed to load Intraday Command Centre");
    } finally {
      setLoading(false);
    }
  }, [mode, selectedSymbol, timeframe]);

  useEffect(() => {
    loadAll();
  }, [loadAll, version]);

  const handleBrokerSync = async () => {
    setSyncingBroker(true);
    try {
      await apiFetch("/api/v1/portfolio/surveillance/run?sync_broker=true", { method: "POST" });
      await loadAll();
    } catch (e: any) {
      setError(e?.message || "Groww reconciliation failed");
    } finally {
      setSyncingBroker(false);
    }
  };

  const runMicroScalpResearch = async () => {
    try {
      const res = await apiFetch(
        `/api/v1/intraday/micro-scalping?symbol=${encodeURIComponent(selectedSymbol)}&mode=${encodeURIComponent(mode)}`
      );
      setMicroScalp(res);
    } catch {
      setMicroScalp(null);
    }
  };

  const secA = data?.section_a_market_overview;
  const secB = data?.section_b_opening_range;
  const secC = data?.section_c_intraday_scanner;
  const secD = data?.section_d_actual_intraday_trades;
  const secE = data?.section_e_performance_review;
  const selAnalysis = secB?.selected_analysis;
  const orb = selAnalysis?.opening_range;

  const chartLevels = useMemo(
    () => ({
      orh: orb?.orh ?? null,
      orl: orb?.orl ?? null,
      midpoint: orb?.midpoint ?? null,
    }),
    [orb?.orh, orb?.orl, orb?.midpoint]
  );

  const bucketItems: any[] = secC?.buckets?.[activeBucket] || [];
  const reconStatus: string = secD?.reconciliation_status || "STALE";
  const reconTone =
    reconStatus === "SYNCED" ? "bull" : reconStatus === "ERROR" || reconStatus === "RECONCILIATION REQUIRED" ? "bear" : "warn";

  return (
    <div className="space-y-6 min-w-0 max-w-full">
      {/* Plain-English Decisions First (v0.8.0) */}
      <PlainEnglishDecisionBanner />

      {/* Prominent MY LIVE POSITIONS Panel (P0 — Always visible independent of scanner/filters) */}
      <LivePositionsPanel />

      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <Crosshair className="h-5 w-5 text-emerald-400" />
              Intraday Command Centre
            </h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
            <StatusBadge
              label={`FEED: ${secA?.data_freshness || "CHECKING"}`}
              tone={secA?.data_freshness === "LIVE" ? "bull" : "warn"}
            />
            <StatusBadge label="READ-ONLY · NO AUTO ORDERS" tone="info" />
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Live NSE intraday surveillance, 09:15–09:30 Opening Range analysis, verified stock scanner, and actual Groww intraday position monitoring.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/market-open"
            className="inline-flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 text-xs font-semibold text-sky-400 hover:bg-sky-500/20"
          >
            Market Open &amp; Candle Lab <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
          <button
            type="button"
            disabled={syncingBroker}
            onClick={handleBrokerSync}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncingBroker || loading ? "animate-spin" : ""}`} />
            {syncingBroker ? "Reconciling Groww..." : "Sync Actual Groww Positions"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* SECTION D (TOP PRIORITY): MY ACTUAL OPEN GROWW INTRADAY TRADES */}
      <Card className="p-4 border-emerald-500/30 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold uppercase tracking-wide text-emerald-400 flex items-center gap-1.5">
                <ShieldCheck className="h-4 w-4" />
                MY ACTUAL OPEN GROWW INTRADAY TRADES
              </h2>
              <StatusBadge label={`RECONCILIATION: ${reconStatus}`} tone={reconTone} />
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Strictly separate from Demat Holdings &amp; Paper Positions · Last Broker Sync: {formatIST(secD?.last_broker_sync_at)} ·{" "}
              {secD?.verified_margins?.mis_balance_available
                ? `Verified Groww MIS Free Cash: ${formatINR(secD.verified_margins.mis_balance_available)} (Clear Cash: ${formatINR(secD.verified_margins.clear_cash)})`
                : "Margins: Sync Groww to verify available MIS cash"}
            </p>
          </div>
          <span className="font-mono text-[10px] text-slate-500">
            Cadence: {secD?.update_cadence?.broker_sync_interval_sec || 30}s · {secD?.update_cadence?.live_feed_source || "Groww REST"}
          </span>
        </div>

        {secD?.reconciliation_error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-300 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>Broker reconciliation error (existing snapshot preserved): {secD.reconciliation_error}</span>
          </div>
        )}

        {(secD?.open_positions || []).length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-700 p-4 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="text-slate-200">0 Open Actual Groww Intraday Positions</strong>{" "}
              ({secD?.closed_positions_today?.length ?? 0} closed intraday trade(s) reconciled today).
              {reconStatus !== "SYNCED" && " Click 'Sync Actual Groww Positions' to confirm latest broker state."}
            </div>
            <Link href="/portfolio" className="text-sky-400 hover:underline font-mono text-[11px]">
              View Full Broker Reconciliation →
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {secD.open_positions.map((pos: any) => (
              <div
                key={`${pos.trading_symbol}-${pos.product}`}
                className="rounded-lg border border-slate-700 bg-slate-900/50 p-3 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-sm font-bold text-slate-100">{pos.trading_symbol}</span>{" "}
                    <span className="text-slate-400">{pos.company_name}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge label={`${pos.side} · QTY ${pos.net_quantity}`} tone={pos.side === "BUY" ? "bull" : "bear"} />
                    <StatusBadge
                      label={pos.suggested_action}
                      tone={
                        pos.suggested_action === "HOLD" || pos.suggested_action === "TARGET REACHED"
                          ? "bull"
                          : pos.suggested_action === "EXIT REVIEW" || pos.suggested_action === "STOP-LOSS AT RISK"
                          ? "bear"
                          : "warn"
                      }
                    />
                  </div>
                </div>
                <div className="grid grid-cols-3 sm:grid-cols-5 gap-2 font-mono text-[11px]">
                  <div>Avg: {formatINR(pos.average_entry_price)}</div>
                  <div>LTP: {pos.current_ltp != null ? formatINR(pos.current_ltp) : "STALE"}</div>
                  <div className={(pos.unrealised_pnl || 0) >= 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                    P&amp;L: {pos.unrealised_pnl != null ? `${formatINR(pos.unrealised_pnl)} (${formatPct(pos.pnl_pct)})` : "—"}
                  </div>
                  <div className="text-rose-400">SL: {pos.stop_loss ? formatINR(pos.stop_loss) : "UNSET"}</div>
                  <div className="text-emerald-400">TGT: {pos.target_price ? formatINR(pos.target_price) : "UNSET"}</div>
                </div>
                <p className="text-[11px] text-slate-300 bg-slate-800/70 rounded px-2.5 py-1.5">
                  {pos.briefing ? (
                    <>
                      <strong>What happened:</strong> {pos.briefing.what_happened}{" "}
                      <strong>Why:</strong> {pos.briefing.why_it_matters}{" "}
                      <strong>Monitor next:</strong> {pos.briefing.what_to_monitor_next}
                    </>
                  ) : (
                    pos.reason
                  )}
                </p>
                {pos.estimated_charges != null && (
                  <div className="text-[10px] font-mono text-slate-400">
                    Est. Charges: {formatINR(pos.estimated_charges)} · Est. Net P&amp;L: {pos.estimated_net_pnl != null ? formatINR(pos.estimated_net_pnl) : "—"} (indicative)
                  </div>
                )}
                <div className="flex flex-wrap justify-between text-[10px] font-mono text-slate-500">
                  <span>Source: {pos.price_source} · Price TS: {formatIST(pos.last_price_timestamp)}</span>
                  <span>Broker Sync: {formatIST(pos.last_broker_sync_timestamp)}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* SECTION A: LIVE MARKET OVERVIEW */}
      <section className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Activity className="h-3.5 w-3.5 text-sky-400" />
            A. Live Market Overview · Regime: {secA?.regime?.regime || "UNCERTAIN"} · Session: {secA?.market_phase?.display_label || secA?.market_phase?.phase || "—"}
          </h2>
          <span className="font-mono text-[11px] text-slate-400">
            Breadth: <span className="text-emerald-400">{secA?.breadth?.advancing ?? "N/A"} Adv</span> /{" "}
            <span className="text-rose-400">{secA?.breadth?.declining ?? "N/A"} Dec</span>
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
          {(secA?.indices || []).map((idx: any) => (
            <Card key={`${idx.exchange}-${idx.symbol}`} className="p-3">
              <div className="flex items-center justify-between gap-1 text-[11px] font-mono">
                <span className="font-bold truncate">{idx.name}</span>
                <span className={(idx.change_pct || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                  {idx.change_pct != null ? formatPct(idx.change_pct) : "—"}
                </span>
              </div>
              <div className="mt-1 font-mono text-base font-bold">{idx.value != null ? formatNum(idx.value) : "N/A"}</div>
              <div className="text-[10px] font-mono text-slate-500 truncate">
                {idx.source || "UNAVAILABLE"} · {formatIST(idx.timestamp || idx.retrieved_at)}
              </div>
            </Card>
          ))}
        </div>
      </section>

      {/* SECTION B: OPENING RANGE (09:15-09:30) & MORNING ANALYSIS */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-100">B. Opening Range (09:15–09:30 IST) &amp; Morning Analysis</h2>
            <p className="text-[11px] text-slate-400">
              Completed candles required for confirmed ORH/ORL breakouts; forming bars labelled PROVISIONAL.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select Opening Range Symbol"
              value={selectedSymbol}
              onChange={(e) => setSelectedSymbol(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1 font-mono text-xs text-slate-100"
            >
              {Array.from(
                new Set([
                  selectedSymbol,
                  "RELIANCE",
                  "DRREDDY",
                  "BELRISE",
                  "SIEMENS",
                  "TCS",
                  "INFY",
                  "HAL",
                  ...(secB?.opening_range_board || []).map((r: any) => r.symbol),
                ])
              ).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            {(["1m", "5m"] as const).map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`rounded px-2.5 py-1 font-mono text-xs border ${
                  timeframe === tf ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-400" : "border-slate-700 text-slate-400"
                }`}
              >
                {tf}
              </button>
            ))}
            <button
              type="button"
              onClick={runMicroScalpResearch}
              className="rounded-lg border border-violet-500/40 bg-violet-500/10 px-2.5 py-1 text-xs font-semibold text-violet-300 hover:bg-violet-500/20"
            >
              Run 1–2m Micro-Scalp Audit
            </button>
          </div>
        </div>

        {selAnalysis?.available && (
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 font-mono text-[11px]">
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">OPEN</div>
              <div className="font-bold">{formatINR(selAnalysis.opening_price)}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">ORH (15m)</div>
              <div className="font-bold text-emerald-400">{orb ? formatINR(orb.orh) : "—"}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">ORL (15m)</div>
              <div className="font-bold text-rose-400">{orb ? formatINR(orb.orl) : "—"}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">OR WIDTH</div>
              <div className="font-bold">{orb?.width_pct != null ? `${orb.width_pct}%` : "—"}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">VWAP</div>
              <div className="font-bold text-amber-400">{selAnalysis.vwap ? formatINR(selAnalysis.vwap) : "—"}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">REL VOL</div>
              <div className="font-bold">{selAnalysis.relative_volume != null ? `${selAnalysis.relative_volume}x` : "N/A"}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">RETEST</div>
              <div className="font-bold truncate">{selAnalysis.retest_status}</div>
            </div>
            <div className="rounded bg-slate-900/80 p-2">
              <div className="text-slate-500">CONFIRMATION</div>
              <div className="font-bold text-[10px] truncate">{selAnalysis.candle_confirmation}</div>
            </div>
          </div>
        )}

        <CandlestickChart
          symbol={`${selectedSymbol} · ${timeframe} · Opening Range (${selAnalysis?.session_date || "No session"})`}
          candles={selAnalysis?.candles_enriched || []}
          levels={chartLevels}
          livePrice={liveTick?.ltp ?? null}
          height={360}
        />

        {microScalp && (
          <div className="rounded-lg border border-violet-500/35 bg-violet-500/10 p-3 text-xs space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono font-bold text-violet-300">
                MICRO-SCALPING (1–2m Walk-Forward After Full NSE Costs) — {microScalp.symbol}
              </span>
              <StatusBadge label={microScalp.approval_status || microScalp.status || "RESEARCH ONLY"} tone="warn" />
            </div>
            <p className="text-slate-300">{microScalp.verdict || microScalp.reason}</p>
            {microScalp.out_of_sample && (
              <div className="font-mono text-[11px] text-slate-300 flex flex-wrap gap-4">
                <span>OOS Trades: {microScalp.out_of_sample.trades}</span>
                <span>Gross P&amp;L: {formatINR(microScalp.out_of_sample.gross_pnl)}</span>
                <span>Charges: {formatINR(microScalp.out_of_sample.total_charges)}</span>
                <span>Spread+Slip: {formatINR(microScalp.out_of_sample.total_spread_slippage)}</span>
                <span>Net P&amp;L: {formatINR(microScalp.out_of_sample.net_pnl)}</span>
                <span>PF: {microScalp.out_of_sample.profit_factor}</span>
              </div>
            )}
          </div>
        )}
      </Card>

      {/* SECTION C: LIVE INTRADAY STOCK SCANNER (11 HONEST SECTIONS) */}
      <Card className="p-4 space-y-3">
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-200 font-medium">
          {secC?.governance_banner || "NO APPROVED LIVE TRADE SIGNAL — 0/24 ML models, 0/20 intraday strategies & 0/2 micro-scalping strategies economically approved. Research watchlists only."}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
              <TrendingUp className="h-4 w-4 text-emerald-400" />
              C. Live Intraday Stock Scanner (Watchlists ≠ Approved Trade Calls)
            </h2>
            <p className="text-[11px] text-slate-400">{secC?.coverage_disclosure}</p>
          </div>
          <StatusBadge
            label={`ANALYSED: ${secC?.instruments_analysed ?? 0} / ${(secC?.total_eligible_nse_eq ?? 0).toLocaleString("en-IN")}`}
            tone="info"
          />
        </div>

        <div className="flex flex-wrap gap-1.5">
          {SCANNER_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setActiveBucket(tab)}
              className={`rounded-md px-2.5 py-1 font-mono text-[11px] border ${
                activeBucket === tab
                  ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300 font-semibold"
                  : "border-slate-700 text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab} ({secC?.bucket_counts?.[tab] ?? 0})
            </button>
          ))}
        </div>

        {bucketItems.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-700 p-5 text-center text-xs text-slate-400">
            No stocks currently qualify in <strong>{activeBucket}</strong>. ArthaDesk never invents signals to fill empty tabs.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {bucketItems.slice(0, 12).map((item: any) => (
              <div
                key={item.symbol}
                onClick={() => setSelectedSymbol(item.symbol)}
                className="cursor-pointer rounded-lg border border-slate-800 hover:border-sky-500/40 p-3 space-y-1.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono font-bold text-slate-100">{item.symbol}</span>{" "}
                    <span className="text-slate-400 text-[11px]">{item.company_name}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge label={item.direction} tone={item.direction === "LONG" ? "bull" : item.direction === "SHORT" ? "bear" : "neutral"} />
                    <StatusBadge label={item.model_approval_status} tone="warn" />
                  </div>
                </div>
                <div className="grid grid-cols-4 gap-2 font-mono text-[11px]">
                  <div>LTP: {formatINR(item.current_price)}</div>
                  <div className="text-rose-400">SL: {item.stop_loss ? formatINR(item.stop_loss) : "—"}</div>
                  <div className="text-emerald-400">T1: {item.target_1 ? formatINR(item.target_1) : "—"}</div>
                  <div>Net R:R: {item.estimated_net_rr ?? "—"}</div>
                </div>
                <div className="text-[11px] text-slate-400">
                  {item.vwap_relationship} · RelVol {item.relative_volume ?? "N/A"}x · {item.candle_confirmation} · Liq: {item.liquidity_status}
                  {item.breakeven_after_costs_qty1_pct != null && ` · Qty-1 Breakeven: +${item.breakeven_after_costs_qty1_pct}% (₹${item.breakeven_after_costs_qty1_inr})`}
                </div>
                {item.reasons_supporting?.[0] && (
                  <div className="text-[11px] text-emerald-300/90">For: {item.reasons_supporting[0]}</div>
                )}
                {item.reasons_against?.[0] && (
                  <div className="text-[11px] text-amber-300/90">Gate: {item.reasons_against[0]}</div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* SECTION E: INTRADAY PERFORMANCE REVIEW (ACTUAL VS PAPER SEPARATED) */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
            <ShieldAlert className="h-4 w-4 text-amber-400" />
            E. Today&apos;s Intraday Performance Review (Actual Groww Only — Separate from Paper)
          </h2>
          <span className="font-mono text-[11px] text-slate-400">
            Paper Simulator Trades (Separate): {secE?.paper_trading_separate?.recent_trades_count ?? 0}
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 font-mono text-xs">
          <div className="rounded-lg bg-slate-900/70 p-3">
            <div className="text-[10px] text-slate-500">CLOSED TRADES</div>
            <div className="text-base font-bold mt-0.5">{secE?.actual_groww_intraday?.closed_trades_count ?? 0}</div>
          </div>
          <div className="rounded-lg bg-slate-900/70 p-3">
            <div className="text-[10px] text-slate-500">WIN RATE</div>
            <div className="text-base font-bold mt-0.5">
              {secE?.actual_groww_intraday?.win_rate_pct != null ? `${secE.actual_groww_intraday.win_rate_pct}%` : "—"}
            </div>
          </div>
          <div className="rounded-lg bg-slate-900/70 p-3">
            <div className="text-[10px] text-slate-500">GROSS REALISED</div>
            <div className={`text-base font-bold mt-0.5 ${Number(secE?.actual_groww_intraday?.gross_realised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
              {formatINR(secE?.actual_groww_intraday?.gross_realised_pnl ?? 0)}
            </div>
          </div>
          <div className="rounded-lg bg-slate-900/70 p-3">
            <div className="text-[10px] text-slate-500">EST. CHARGES</div>
            <div className="text-base font-bold text-amber-400 mt-0.5">
              {formatINR(secE?.actual_groww_intraday?.estimated_charges ?? 0)}
            </div>
          </div>
          <div className="rounded-lg bg-slate-900/70 p-3">
            <div className="text-[10px] text-slate-500">EST. NET P&amp;L</div>
            <div className={`text-base font-bold mt-0.5 ${Number(secE?.actual_groww_intraday?.estimated_net_realised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
              {formatINR(secE?.actual_groww_intraday?.estimated_net_realised_pnl ?? 0)}
            </div>
          </div>
        </div>
        {(secD?.closed_positions_today || []).length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-left text-[11px] text-slate-500 font-mono">
                  <th className="py-2 pr-3">Symbol</th>
                  <th className="py-2 pr-3">Exchange</th>
                  <th className="py-2 pr-3">Product</th>
                  <th className="py-2 pr-3 text-right">Avg Entry</th>
                  <th className="py-2 pr-3 text-right">Gross Realised P&amp;L</th>
                  <th className="py-2 text-right">Synced (IST)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 font-mono">
                {secD.closed_positions_today.map((c: any) => (
                  <tr key={`${c.trading_symbol}-${c.exchange}`}>
                    <td className="py-2 pr-3 font-bold text-slate-100">{c.display_name || c.trading_symbol}</td>
                    <td className="py-2 pr-3 text-slate-400">{c.exchange}</td>
                    <td className="py-2 pr-3 text-slate-400">{c.product}</td>
                    <td className="py-2 pr-3 text-right">{formatINR(c.average_price)}</td>
                    <td className={`py-2 pr-3 text-right font-bold ${Number(c.realised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {formatINR(c.realised_pnl)}
                    </td>
                    <td className="py-2 text-right text-slate-400">{formatIST(c.synced_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
