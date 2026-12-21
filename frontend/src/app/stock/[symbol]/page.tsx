"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { apiFetch, formatINR, formatIST, formatNum, formatPct } from "@/lib/api";
import { useDataMode, useSymbolTick } from "@/lib/dataMode";
import { CandlestickChart } from "@/components/CandlestickChart";
import { Card, DataSourceBadge, DomainBanner, MetricCard, ScoreBar, StatusBadge, stateTone } from "@/components/ui";

export default function IndividualStockAnalysisPage() {
  const params = useParams();
  const symbol = decodeURIComponent(String(params?.symbol || "RELIANCE")).toUpperCase();
  const { mode, version } = useDataMode();
  const symbolTick = useSymbolTick(symbol);
  const liveTick = mode === "GROWW_LIVE" ? symbolTick ?? null : null;
  const [interval, setInterval] = useState("5m");
  const [data, setData] = useState<any>(null);
  const [canonPack, setCanonPack] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const baseIv = ["1m", "5m", "15m", "1d"].includes(interval) ? interval : "5m";
      const [res, canon] = await Promise.all([
        apiFetch(`/api/v1/market/stock/${encodeURIComponent(symbol)}?interval=${baseIv}&mode=${mode}`),
        apiFetch(`/api/v1/market/canonical-candles/${encodeURIComponent(symbol)}?timeframe=${interval}&mode=${mode}`),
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
      setCanonPack(canon);
      setData(res);
    } catch (e: any) {
      setError(e.message);
    }
  }, [symbol, interval, mode]);

  useEffect(() => {
    load();
  }, [load, version]);

  const syncSingleDemo = async () => {
    setSyncing(true);
    setError(null);
    try {
      await apiFetch("/api/v1/demo/sync-symbol", {
        method: "POST",
        body: JSON.stringify({ trading_symbol: symbol, exchange: "NSE", interval }),
      });
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSyncing(false);
    }
  };

  if (error) {
    return (
      <Card className="p-6 text-center space-y-3">
        <div className="text-sm font-semibold text-rose-400">{error}</div>
        <Link href="/screener" className="inline-block rounded-lg bg-slate-800 px-4 py-2 text-xs text-white">
          Return to Screener
        </Link>
      </Card>
    );
  }

  const inst = data?.instrument;
  const quote = data?.quote;
  const orb = data?.opening_range;
  const ind = data?.latest_indicators;
  const score = data?.combined_score;
  const primary = data?.strategies?.[0];
  const portConn = data?.portfolio_connection;
  const supportedIntervals: string[] = data?.supported_intervals || [];

  return (
    <div className="space-y-5 min-w-0">
      {/* Quick Navigation Strip — Directory & Holdings */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <Link href="/stock" className="rounded-lg border border-slate-700 px-2.5 py-1 font-mono text-[11px] text-slate-300 hover:bg-slate-800">
            ← All Stocks &amp; Holdings Directory
          </Link>
          {["JPL", "RELIANCE", "TCS", "SIEMENS", "SBIN"].map((quickSym) => (
            <Link
              key={quickSym}
              href={`/stock/${quickSym}`}
              className={`rounded-md px-2 py-1 font-mono text-[11px] border ${
                symbol === quickSym
                  ? "border-sky-500/60 bg-sky-500/15 text-sky-300 font-bold"
                  : "border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
              }`}
            >
              {quickSym}
            </Link>
          ))}
        </div>
        <span className="font-mono text-[10px] text-slate-500">
          ISIN: {inst?.isin || "—"} · Token: {inst?.exchange_token || "—"} · Mapping: {data?.mapping_status || "CHECKING"}
        </span>
      </div>

      {/* Honest Unsupported Mapping Banner (Section 2.1) */}
      {data?.unavailable_banner && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200">
          <div className="font-mono font-bold text-rose-300">{data.unavailable_banner}</div>
          <p className="mt-1 text-rose-200/80">
            ArthaDesk will never substitute another security&apos;s chart or fabricate candles when a verified market instrument mapping is unavailable.
          </p>
        </div>
      )}

      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-mono text-2xl font-bold tracking-tight">{inst?.symbol || symbol}</h1>
            <StatusBadge label={inst?.exchange || "NSE"} tone="info" />
            {inst?.sector && <StatusBadge label={inst.sector} tone="neutral" />}
            <DataSourceBadge classification={quote?.available ? quote.data_classification : "UNAVAILABLE"} />
            {quote?.freshness_status && (
              <StatusBadge
                label={quote.freshness_status}
                tone={quote.freshness_status === "FRESH_LIVE" ? "bull" : quote.freshness_status === "LAST_SESSION_CLOSE" ? "info" : "warn"}
              />
            )}
            {mode === "DEMO_FEED" && <DataSourceBadge classification="DEMO" />}
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            {inst?.company_name || "Loading..."} · Provider:{" "}
            <span className="font-mono text-slate-700 dark:text-slate-300">{quote?.provider_name || "UNAVAILABLE"}</span>
            {" · "}Interval: <span className="font-mono">{interval}</span> · TZ: <span className="font-mono">IST</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {["1m", "3m", "5m", "10m", "15m", "30m", "60m", "1d"].map((tf) => {
            const isSupported = supportedIntervals.length === 0 || supportedIntervals.includes(tf);
            return (
              <button
                key={tf}
                type="button"
                disabled={!isSupported}
                title={isSupported ? `Switch to ${tf}` : `No verified ${tf} candles stored for ${symbol}`}
                onClick={() => isSupported && setInterval(tf)}
                className={`rounded-md px-2 py-1 font-mono text-xs border ${
                  interval === tf
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-500 dark:text-emerald-400"
                    : isSupported
                    ? "border-slate-300 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:bg-slate-800/50"
                    : "border-slate-800/60 text-slate-600 opacity-40 cursor-not-allowed"
                }`}
              >
                {tf}
              </button>
            );
          })}
          {mode === "DEMO_FEED" && (
            <button
              type="button"
              disabled={syncing}
              onClick={syncSingleDemo}
              className="rounded-md bg-sky-600 px-3 py-1 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {syncing ? "Syncing..." : `Sync Demo ${interval}`}
            </button>
          )}
        </div>
      </div>

      {/* Unified Actual Groww Portfolio Connection Card (Section 2.3 & 9 — identical calculation to /portfolio) */}
      {portConn?.is_held && (
        <Card className="p-4 border-sky-500/35 bg-sky-500/5 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-sky-300">Actual Groww Demat Holding — {portConn.display_name || symbol}</h2>
              <StatusBadge label="ACTUAL GROWW · READ-ONLY" tone="info" />
              {portConn.concentration_breach && (
                <StatusBadge label={`CONCENTRATION BREACH (> ${portConn.concentration_limit_pct}%)`} tone="warn" />
              )}
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px]">
              <Link href="/portfolio" className="text-sky-400 hover:underline">Portfolio →</Link>
              <Link href="/sell-opportunities" className="text-rose-400 hover:underline">Exit Monitoring →</Link>
            </div>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5 font-mono text-[11px]">
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Quantity</div>
              <div className="font-bold text-slate-100">{portConn.quantity}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Avg Buy Price</div>
              <div className="font-bold text-slate-100">{formatINR(portConn.average_buy_price)}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Invested Value</div>
              <div className="font-bold text-slate-100">{formatINR(portConn.invested_value)}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Current Value</div>
              <div className="font-bold text-slate-100">{portConn.current_value != null ? formatINR(portConn.current_value) : "N/A"}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Unrealised P&amp;L</div>
              <div className={`font-bold ${(portConn.unrealised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                {portConn.unrealised_pnl != null ? formatINR(portConn.unrealised_pnl) : "N/A"}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Return %</div>
              <div className={`font-bold ${(portConn.unrealised_return_pct || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                {portConn.unrealised_return_pct != null ? formatPct(portConn.unrealised_return_pct) : "N/A"}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Weight (Cost / MV)</div>
              <div className="font-bold text-amber-300">
                {portConn.portfolio_weight_cost_pct ?? "—"}% / {portConn.portfolio_weight_mv_pct ?? "—"}%
              </div>
            </div>
          </div>
          <div className="text-[11px] text-amber-200/90">
            {portConn.risk_note} · Source: <span className="font-mono">{portConn.price_source}</span> · Updated: <span className="font-mono">{formatIST(portConn.observation_timestamp)}</span>
          </div>
        </Card>
      )}

      {/* Full Observation Provenance Strip (Section 2.2) */}
      <Card className="p-3 text-[11px] font-mono text-slate-600 dark:text-slate-400 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <span>Mode: <strong className="text-slate-900 dark:text-slate-100">{mode}</strong></span>
          <span>Data TS: <strong>{formatIST(quote?.timestamp)}</strong></span>
          <span>Retrieved: <strong>{formatIST(quote?.retrieved_at)}</strong></span>
          <span>Volume: <strong>{quote?.volume ? quote.volume.toLocaleString("en-IN") : "N/A"}</strong></span>
          <span>Freshness: <strong>{quote?.freshness_status || "UNAVAILABLE"}</strong></span>
          <span>
            Delay:{" "}
            <strong>
              {quote?.delay_minutes != null
                ? quote.delay_minutes === 0
                  ? "0m (SLN2310 NSE real-time, HTTP-polled)"
                  : `~${quote.delay_minutes}m delayed`
                : quote?.documented_delay_status || "Per-exchange / Unknown off-hours"}
            </strong>
          </span>
        </div>
        <span>
          Candles loaded: <strong>{data?.candles?.length ?? 0}</strong>
          {canonPack?.quality && (
            <> · Quality: <strong>{canonPack.quality.score}/100 ({canonPack.quality.grade})</strong></>
          )}
        </span>
      </Card>

      {mode === "DEMO_FEED" && (
        <DomainBanner
          domain="DEMO_FEED"
          message="DEMO DATA (Yahoo Finance HTTP-polled feed — SLN2310: BSE .BO 15m delayed, NSE .NS listed real-time via ICE Data Services, not tick-by-tick WebSocket): Live trading recommendations are blocked (WAIT / NO TRADE). Indicators, ORB, and strategies below are computed strictly for evaluation and paper simulation."
        />
      )}
      {mode === "SIMULATION" && (
        <DomainBanner
          domain="SIMULATION"
          message="SIMULATED FIXTURES: Deterministic synthetic candles for offline verification only."
        />
      )}

      {/* Key Quote & Indicator Metrics */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
        <MetricCard
          label="LTP"
          value={liveTick?.ltp != null ? formatINR(liveTick.ltp) : quote?.available ? formatINR(quote.ltp) : "N/A"}
          sub={
            liveTick?.ltp != null
              ? `Live Tick · ${formatIST(liveTick.received_at)}`
              : quote?.available
              ? formatPct(quote.change_pct)
              : `No ${mode} quote`
          }
          tone={(quote?.change_pct || 0) >= 0 ? "bull" : "bear"}
        />
        <MetricCard
          label="15m ORH"
          value={orb?.is_complete ? formatINR(orb.orh) : "—"}
          sub={orb?.is_complete ? "Opening Range High" : "Incomplete / N/A"}
          tone="bull"
        />
        <MetricCard
          label="15m ORL"
          value={orb?.is_complete ? formatINR(orb.orl) : "—"}
          sub={orb?.is_complete ? "Opening Range Low" : "Incomplete / N/A"}
          tone="bear"
        />
        <MetricCard
          label="Session VWAP"
          value={ind?.vwap ? formatINR(ind.vwap) : "—"}
          sub={`EMA 9/21/50/200: ${formatNum(ind?.ema9, 1)} / ${formatNum(ind?.ema21, 1)} / ${formatNum(ind?.ema50, 1)} / ${formatNum(ind?.ema200, 1)}`}
          tone="warn"
        />
        <MetricCard
          label="RSI(14) / MACD"
          value={`${formatNum(ind?.rsi14, 1)} / ${ind?.macd != null ? formatNum(ind.macd, 2) : "—"}`}
          sub={`ADX: ${formatNum(ind?.adx14, 1)} · ATR: ${formatNum(ind?.atr14, 2)} · RVOL: ${ind?.rvol ?? "—"}`}
          tone="info"
        />
        <MetricCard
          label="Data Accuracy & Decision"
          value={(data?.data_accuracy?.quality_classification || data?.data_quality_gate?.quality_status || "—").replace(/_/g, " ")}
          sub={
            data?.stock_decision?.classification
              ? `Decision: ${data.stock_decision.classification} (${(data.data_accuracy?.source_verification_label || "SINGLE_SOURCE").replace(/_/g, " ")})`
              : "Signals Disabled"
          }
          tone={data?.data_quality_gate?.signal_allowed ? "bull" : "warn"}
        />
      </div>

      {/* Interactive Chart */}
      <CandlestickChart
        symbol={`${symbol} (${interval} · ${mode.replace("_", " ")})`}
        candles={data?.candles || []}
        livePrice={liveTick?.ltp ?? null}
        levels={{
          orh: orb?.orh,
          orl: orb?.orl,
          midpoint: orb?.midpoint,
          entry: primary?.entry_reference,
          stopLoss: primary?.stop_loss,
          target1: primary?.target_1,
          target2: primary?.target_2,
        }}
      />

      {/* Stock Decision Intelligence Summary */}
      {data?.stock_decision && (
        <Card className="p-4 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold">Stock Decision Intelligence</h2>
              <StatusBadge
                label={data.stock_decision.classification}
                tone={
                  data.stock_decision.classification === "CONSIDER"
                    ? "bull"
                    : data.stock_decision.classification === "AVOID"
                    ? "bear"
                    : "warn"
                }
              />
              {!data.stock_decision.live_actionable && (
                <StatusBadge label="LIVE: WAIT / NO TRADE" tone="warn" />
              )}
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px]">
              <span>Composite: <strong>{data.stock_decision.composite_score ?? "N/A"}</strong></span>
              <Link href="/decisions" className="text-sky-400 hover:underline">
                Full 7-Factor Breakdown →
              </Link>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[11px]">
            <div>
              <span className="font-mono text-[10px] uppercase text-emerald-400 font-bold">Supporting: </span>
              <span className="text-slate-300">
                {(data.stock_decision.supporting_reasons || []).join(" · ") || "None"}
              </span>
            </div>
            <div>
              <span className="font-mono text-[10px] uppercase text-rose-400 font-bold">Contradicting / Risks: </span>
              <span className="text-slate-300">
                {[...(data.stock_decision.contradicting_reasons || []), ...(data.stock_decision.main_risks || [])]
                  .slice(0, 3)
                  .join(" · ") || "None"}
              </span>
            </div>
          </div>
          <div className="text-[10px] text-slate-500">
            {data.stock_decision.fundamentals_status}
          </div>
        </Card>
      )}

      {/* Multi-Strategy & Experimental Score */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 min-w-0">
        <Card className="p-4 lg:col-span-2 space-y-3 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">5-Strategy Rule Evaluation Breakdown</h2>
            <StatusBadge
              label={mode === "GROWW_LIVE" ? "LIVE MODE" : `${mode.replace("_", " ")} · LIVE ACTION: WAIT / NO TRADE`}
              tone={mode === "GROWW_LIVE" ? "bull" : "warn"}
            />
          </div>
          <div className="space-y-2.5">
            {(data?.strategies || []).map((s: any) => (
              <div key={s.strategy_code} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-xs space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono font-bold">{s.strategy_code}</span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {s.signal_badge && <DataSourceBadge classification={s.signal_badge} />}
                    <StatusBadge label={s.direction} tone={stateTone(s.direction)} />
                    <StatusBadge label={`Rule: ${s.evaluated_rule_state || s.state}`} tone={stateTone(s.state)} />
                    {!s.live_actionable && <StatusBadge label="LIVE: WAIT / NO TRADE" tone="warn" />}
                  </div>
                </div>
                {s.entry_reference && (
                  <div className="font-mono text-[11px] text-slate-600 dark:text-slate-300">
                    Entry: {formatINR(s.entry_reference)} · SL: {formatINR(s.stop_loss)} · T1: {formatINR(s.target_1)} · T2: {formatINR(s.target_2)}
                  </div>
                )}
                {s.invalidation_reason && (
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">{s.invalidation_reason}</p>
                )}
              </div>
            ))}
          </div>
        </Card>

        <div className="space-y-4 min-w-0">
          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Combined Score</h2>
              <StatusBadge
                label={score?.score_status || "INCOMPLETE"}
                tone={score?.score_status === "EXPERIMENTAL_COMPLETE" ? "warn" : "neutral"}
              />
            </div>
            <ScoreBar score={score?.net_score} />
            <p className="text-[11px] text-slate-500">{score?.disclaimer}</p>
            {score?.missing_inputs?.length > 0 && (
              <div className="text-[11px] text-amber-500 dark:text-amber-400 font-mono">
                Missing inputs: {score.missing_inputs.join(", ")}
              </div>
            )}
          </Card>

          <Card className="p-4 border-amber-500/30">
            <div className="text-[10px] font-mono font-bold uppercase text-amber-600 dark:text-amber-400">
              {data?.operators_vs_retailers_research?.label || "CUSTOM MARKET-PARTICIPATION PROXY — METHODOLOGY UNVERIFIED"}
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
              {data?.operators_vs_retailers_research?.reason}
            </p>
            <div className="mt-2">
              <StatusBadge label="EXCLUDED FROM LIVE SIGNALS" tone="warn" />
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
