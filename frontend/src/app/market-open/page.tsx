"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CandlestickChart as CandleIcon, Clock, RefreshCw } from "lucide-react";
import { apiFetch, formatINR } from "@/lib/api";
import { useDataMode, useSymbolTick } from "@/lib/dataMode";
import { CandlestickChart } from "@/components/CandlestickChart";
import { Card, DataSourceBadge, StatusBadge } from "@/components/ui";

export default function MarketOpenCandleLabPage() {
  const { mode, version } = useDataMode();
  const [symbol, setSymbol] = useState("RELIANCE");
  const [timeframe, setTimeframe] = useState<"1m" | "5m">("5m");
  const [replayDate, setReplayDate] = useState<string>("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const liveTick = useSymbolTick(symbol);

  const loadLab = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ symbol, timeframe, mode });
      if (replayDate) qs.set("replay_date", replayDate);
      const res = await apiFetch(`/api/v1/intraday/market-open?${qs.toString()}`);
      setData(res);
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [symbol, timeframe, mode, replayDate]);

  useEffect(() => {
    loadLab();
  }, [loadLab, version]);

  const analysis = data?.analysis;
  const orb = analysis?.opening_range;
  const chartLevels = useMemo(
    () => ({
      orh: orb?.orh ?? null,
      orl: orb?.orl ?? null,
      midpoint: orb?.midpoint ?? null,
    }),
    [orb?.orh, orb?.orl, orb?.midpoint]
  );

  return (
    <div className="space-y-5 min-w-0 max-w-full">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <CandleIcon className="h-5 w-5 text-amber-400" />
              Market Open &amp; Candle Lab
            </h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
            <StatusBadge label={`SESSION: ${data?.market_phase?.display_label || "—"}`} tone="info" />
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            NSE opening timeline, 09:15–09:30 opening-range construction, 1m/5m candle state audit (Completed vs Forming vs Missing vs Reconstructed vs Delayed), and historical replay.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select stock for Candle Lab"
            value={symbol}
            onChange={(e) => {
              setReplayDate("");
              setSymbol(e.target.value);
            }}
            className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 font-mono text-xs text-slate-100"
          >
            {Array.from(
              new Set([
                symbol,
                "RELIANCE",
                "DRREDDY",
                "BELRISE",
                "SIEMENS",
                "TCS",
                "INFY",
                "HAL",
                ...(data?.available_symbols || []).map((s: any) => s.symbol),
              ])
            ).map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            aria-label="Historical replay session date"
            value={replayDate}
            onChange={(e) => setReplayDate(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 font-mono text-xs text-slate-100"
          >
            <option value="">Latest Session ({analysis?.session_date || "auto"})</option>
            {(data?.available_replay_dates || []).map((d: string) => (
              <option key={d} value={d}>
                Replay: {d}
              </option>
            ))}
          </select>

          {(["1m", "5m"] as const).map((tf) => (
            <button
              key={tf}
              type="button"
              onClick={() => setTimeframe(tf)}
              className={`rounded-lg px-3 py-1.5 font-mono text-xs border ${
                timeframe === tf ? "border-amber-500/50 bg-amber-500/15 text-amber-300 font-semibold" : "border-slate-700 text-slate-400"
              }`}
            >
              {tf}
            </button>
          ))}

          <button
            type="button"
            onClick={loadLab}
            className="rounded-lg border border-slate-700 p-1.5 text-slate-300 hover:bg-slate-800"
            aria-label="Reload candle lab"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Opening Session Timeline */}
      <Card className="p-4 space-y-2.5">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
          <Clock className="h-3.5 w-3.5 text-amber-400" />
          NSE Equity Market Opening Timeline (IST)
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
          {(data?.opening_timeline || []).map((t: any) => (
            <div key={t.window} className="rounded-lg border border-slate-800 bg-slate-900/50 p-2.5">
              <div className="font-mono font-bold text-amber-400">{t.window}</div>
              <div className="font-semibold text-slate-100 mt-0.5">{t.stage}</div>
              <div className="text-[11px] text-slate-400 mt-0.5">{t.note}</div>
            </div>
          ))}
        </div>
      </Card>

      {/* Main Chart + Indicators + Candle State Audit */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-100">
              {data?.company_name || symbol} ({symbol}) · {timeframe} Verified Candles ({analysis?.session_date || "N/A"})
            </h2>
            <p className="text-[11px] text-slate-400">
              Completed: {analysis?.completed_bars_count ?? 0} · Forming: {analysis?.forming_bars_count ?? 0} · Missing Gaps: {analysis?.missing_gaps?.length ?? 0}
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
            <StatusBadge label="COMPLETED" tone="bull" />
            <StatusBadge label="FORMING (PROVISIONAL)" tone="warn" />
            <StatusBadge label="MISSING (NEVER SYNTHESIZED)" tone="bear" />
            <StatusBadge label="DELAYED" tone="info" />
          </div>
        </div>

        {analysis?.available && (
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 font-mono text-[11px]">
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">ORH</span><strong className="text-emerald-400">{orb ? formatINR(orb.orh) : "—"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">ORL</span><strong className="text-rose-400">{orb ? formatINR(orb.orl) : "—"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">VWAP</span><strong className="text-amber-400">{analysis.vwap ? formatINR(analysis.vwap) : "—"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">EMA 9 / 21</span><strong>{analysis.ema9 ?? "—"} / {analysis.ema21 ?? "—"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">RSI (14)</span><strong>{analysis.rsi14 ?? "—"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">ATR (14)</span><strong>{analysis.atr14 ?? "—"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">REL VOL</span><strong>{analysis.relative_volume != null ? `${analysis.relative_volume}x` : "N/A"}</strong></div>
            <div className="rounded bg-slate-900/80 p-2"><span className="text-slate-500 block">LIQUIDITY</span><strong>{analysis.liquidity_status}</strong></div>
          </div>
        )}

        <CandlestickChart
          symbol={`${symbol} · ${timeframe} · ${analysis?.session_date || "No session"}`}
          candles={analysis?.candles_enriched || []}
          levels={chartLevels}
          livePrice={liveTick?.ltp ?? null}
          height={420}
        />

        {/* Breakout / Breakdown / Failed Breakout / Retest Event Markers */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-2">
          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Confirmed Structure Markers (Breakouts / Failed Breakouts / Retests)
            </h3>
            {(analysis?.markers || []).length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-800 p-3 text-xs text-slate-500">
                No post-09:30 ORH/ORL structural events detected in this session.
              </div>
            ) : (
              <div className="space-y-1.5 max-h-56 overflow-y-auto text-xs">
                {analysis.markers.map((m: any, i: number) => (
                  <div key={i} className="rounded border border-slate-800 px-2.5 py-1.5 flex items-center justify-between gap-2">
                    <span className="text-slate-200">{m.label}</span>
                    <StatusBadge
                      label={m.type}
                      tone={m.type.includes("BREAKOUT") && !m.type.includes("FAILED") ? "bull" : m.type.includes("FAILED") || m.type.includes("BREAKDOWN") ? "bear" : "info"}
                    />
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Detected Missing Candle Gaps &amp; Sector Breadth Context
            </h3>
            {(analysis?.missing_gaps || []).length > 0 ? (
              <div className="space-y-1 max-h-32 overflow-y-auto text-xs font-mono">
                {analysis.missing_gaps.map((g: any, i: number) => (
                  <div key={i} className="rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-rose-300">
                    MISSING GAP: {g.missing_minutes}m between {g.from_ist} and {g.to_ist}
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-2.5 text-xs text-emerald-300">
                Zero missing minute gaps detected in loaded session candles.
              </div>
            )}
            <div className="rounded-lg border border-slate-800 p-2.5 text-xs text-slate-300">
              Market Breadth: <strong className="text-emerald-400">{data?.breadth?.advancing ?? "N/A"} Adv</strong> /{" "}
              <strong className="text-rose-400">{data?.breadth?.declining ?? "N/A"} Dec</strong> · Sectors tracked: {data?.sectors?.length ?? 0}
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
}
