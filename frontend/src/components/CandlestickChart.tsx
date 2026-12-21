"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type Time,
} from "lightweight-charts";

export interface ChartCandle {
  time?: number | string;
  timestamp?: string;
  interval_start?: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number | null;
  vwap?: number | null;
  ema9?: number | null;
  ema21?: number | null;
  ema50?: number | null;
}

function parseToEpochSec(raw: unknown): number {
  if (typeof raw === "number" && Number.isFinite(raw)) {
    return raw > 1e12 ? Math.floor(raw / 1000) : Math.floor(raw);
  }
  if (typeof raw === "string" && raw.trim()) {
    const asNum = Number(raw);
    if (Number.isFinite(asNum) && asNum > 0) {
      return asNum > 1e12 ? Math.floor(asNum / 1000) : Math.floor(asNum);
    }
    const parsed = Date.parse(raw);
    if (Number.isFinite(parsed) && parsed > 0) {
      return Math.floor(parsed / 1000);
    }
  }
  return Number.NaN;
}

function computeClientEma(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null);
  if (values.length < period) return out;
  const k = 2 / (period + 1);
  let ema = 0;
  for (let i = 0; i < period; i++) ema += values[i];
  ema /= period;
  out[period - 1] = ema;
  for (let i = period; i < values.length; i++) {
    ema = values[i] * k + ema * (1 - k);
    out[i] = ema;
  }
  return out;
}

export interface ChartLevels {
  orh?: number | null;
  orl?: number | null;
  midpoint?: number | null;
  pdh?: number | null;
  pdl?: number | null;
  entry?: number | null;
  stopLoss?: number | null;
  target1?: number | null;
  target2?: number | null;
}

function formatEpochIST(epochSec: number, withDate = false): string {
  const d = new Date(epochSec * 1000);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(
    "en-IN",
    withDate
      ? { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }
      : { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false }
  );
}

export function CandlestickChart({
  candles,
  levels,
  height = 440,
  symbol,
  livePrice,
}: {
  candles: ChartCandle[];
  levels?: ChartLevels;
  height?: number;
  symbol?: string;
  livePrice?: number | null;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<any>(null);
  const lastBarRef = useRef<ChartCandle | null>(null);

  const [showVwap, setShowVwap] = useState(true);
  const [showEmas, setShowEmas] = useState(true);
  const [showEma50, setShowEma50] = useState(false);
  const [showOr, setShowOr] = useState(true);
  const [showPdhPdl, setShowPdhPdl] = useState(true);
  const [crosshairBar, setCrosshairBar] = useState<ChartCandle | null>(null);

  const levelsKey = [
    levels?.orh ?? "",
    levels?.orl ?? "",
    levels?.midpoint ?? "",
    levels?.pdh ?? "",
    levels?.pdl ?? "",
    levels?.entry ?? "",
    levels?.stopLoss ?? "",
    levels?.target1 ?? "",
    levels?.target2 ?? "",
  ].join("|");
  const levelsRef = useRef<ChartLevels | undefined>(levels);
  levelsRef.current = levels;

  useEffect(() => {
    const el = containerRef.current;
    if (!el || candles.length === 0) return;

    const byTime = new Map<number, ChartCandle & { time: number }>();
    for (const c of candles) {
      const t = parseToEpochSec(c?.time ?? c?.timestamp ?? c?.interval_start);
      const o = Number(c?.open);
      const h = Number(c?.high);
      const l = Number(c?.low);
      const cl = Number(c?.close);
      if (Number.isFinite(t) && t > 0 && Number.isFinite(o) && Number.isFinite(h) && Number.isFinite(l) && Number.isFinite(cl) && h >= l && o > 0) {
        byTime.set(t, {
          ...c,
          time: t,
          open: o,
          high: h,
          low: l,
          close: cl,
        });
      }
    }
    const sorted = Array.from(byTime.values()).sort((a, b) => a.time - b.time);
    if (sorted.length === 0) return;

    // Populate EMA 9/21/50 and session VWAP on sorted bars if not already supplied by backend
    const hasBackendOverlays = sorted.some((c) => c.ema9 != null || c.vwap != null);
    if (!hasBackendOverlays) {
      const closes = sorted.map((c) => c.close);
      const e9 = computeClientEma(closes, 9);
      const e21 = computeClientEma(closes, 21);
      const e50 = computeClientEma(closes, 50);
      let curDay = "";
      let cumPV = 0;
      let cumV = 0;
      for (let i = 0; i < sorted.length; i++) {
        sorted[i].ema9 = e9[i];
        sorted[i].ema21 = e21[i];
        sorted[i].ema50 = e50[i];
        const dayKey = new Date(sorted[i].time * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
        if (dayKey !== curDay) {
          curDay = dayKey;
          cumPV = 0;
          cumV = 0;
        }
        const vol = Number(sorted[i].volume ?? 0);
        if (Number.isFinite(vol) && vol > 0) {
          const tp = (sorted[i].high + sorted[i].low + sorted[i].close) / 3;
          cumPV += tp * vol;
          cumV += vol;
          sorted[i].vwap = cumV > 0 ? cumPV / cumV : null;
        }
      }
    }

    lastBarRef.current = sorted[sorted.length - 1];
    const latestBar = sorted[sorted.length - 1];
    setCrosshairBar((prev) =>
      prev && prev.time === latestBar.time && prev.close === latestBar.close && prev.volume === latestBar.volume
        ? prev
        : latestBar
    );

    const isDark = document.documentElement.classList.contains("dark");
    const initWidth = Math.max(300, el.clientWidth || 640);
    const chart = createChart(el, {
      width: initWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#0b0f17" : "#ffffff" },
        textColor: isDark ? "#94a3b8" : "#334155",
        fontFamily: "var(--font-mono), monospace",
        fontSize: 11,
      },
      localization: {
        timeFormatter: (t: Time) => (typeof t === "number" ? `${formatEpochIST(t, true)} IST` : String(t)),
      },
      grid: {
        vertLines: { color: isDark ? "rgba(30,41,59,0.5)" : "rgba(226,232,240,0.8)" },
        horzLines: { color: isDark ? "rgba(30,41,59,0.5)" : "rgba(226,232,240,0.8)" },
      },
      rightPriceScale: { borderColor: isDark ? "#1e293b" : "#e2e8f0" },
      timeScale: {
        borderColor: isDark ? "#1e293b" : "#e2e8f0",
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (t: Time) => (typeof t === "number" ? formatEpochIST(t, false) : String(t)),
      },
      crosshair: { mode: 0 },
    });
    chartRef.current = chart;

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#10b981",
      downColor: "#ef4444",
      borderUpColor: "#10b981",
      borderDownColor: "#ef4444",
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
    });
    candleSeriesRef.current = candleSeries;

    candleSeries.setData(
      sorted.map((c) => ({
        time: c.time as Time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      }))
    );

    const volData = sorted
      .filter((c) => c.volume !== null && c.volume !== undefined && Number.isFinite(Number(c.volume)))
      .map((c) => ({
        time: c.time as Time,
        value: Number(c.volume),
        color: c.close >= c.open ? "rgba(16,185,129,0.32)" : "rgba(239,68,68,0.32)",
      }));
    if (volData.length > 0) {
      const volSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: "volume" },
        priceScaleId: "",
      });
      volSeries.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
      volSeries.setData(volData);
    }

    if (showVwap) {
      const vwapPts = sorted
        .filter((c) => c.vwap !== null && c.vwap !== undefined && Number.isFinite(Number(c.vwap)))
        .map((c) => ({ time: c.time as Time, value: Number(c.vwap) }));
      if (vwapPts.length > 0) {
        const s = chart.addSeries(LineSeries, { color: "#f59e0b", lineWidth: 2, title: "VWAP" });
        s.setData(vwapPts);
      }
    }

    if (showEmas) {
      const e9 = sorted
        .filter((c) => c.ema9 !== null && c.ema9 !== undefined && Number.isFinite(Number(c.ema9)))
        .map((c) => ({ time: c.time as Time, value: Number(c.ema9) }));
      if (e9.length > 0) {
        const s = chart.addSeries(LineSeries, { color: "#38bdf8", lineWidth: 1, title: "EMA 9" });
        s.setData(e9);
      }
      const e21 = sorted
        .filter((c) => c.ema21 !== null && c.ema21 !== undefined && Number.isFinite(Number(c.ema21)))
        .map((c) => ({ time: c.time as Time, value: Number(c.ema21) }));
      if (e21.length > 0) {
        const s = chart.addSeries(LineSeries, { color: "#a78bfa", lineWidth: 1, title: "EMA 21" });
        s.setData(e21);
      }
    }

    if (showEma50) {
      const e50 = sorted
        .filter((c) => c.ema50 !== null && c.ema50 !== undefined && Number.isFinite(Number(c.ema50)))
        .map((c) => ({ time: c.time as Time, value: Number(c.ema50) }));
      if (e50.length > 0) {
        const s = chart.addSeries(LineSeries, { color: "#ec4899", lineWidth: 1, title: "EMA 50" });
        s.setData(e50);
      }
    }

    const currentLevels = levelsRef.current;
    if (showOr && currentLevels) {
      if (currentLevels.orh) candleSeries.createPriceLine({ price: currentLevels.orh, color: "#10b981", lineWidth: 1, lineStyle: 2, title: "ORH" });
      if (currentLevels.orl) candleSeries.createPriceLine({ price: currentLevels.orl, color: "#ef4444", lineWidth: 1, lineStyle: 2, title: "ORL" });
      if (currentLevels.midpoint) candleSeries.createPriceLine({ price: currentLevels.midpoint, color: "#64748b", lineWidth: 1, lineStyle: 3, title: "OR MID" });
      if (currentLevels.entry) candleSeries.createPriceLine({ price: currentLevels.entry, color: "#38bdf8", lineWidth: 2, lineStyle: 0, title: "ENTRY" });
      if (currentLevels.stopLoss) candleSeries.createPriceLine({ price: currentLevels.stopLoss, color: "#f43f5e", lineWidth: 2, lineStyle: 0, title: "STOP" });
      if (currentLevels.target1) candleSeries.createPriceLine({ price: currentLevels.target1, color: "#22c55e", lineWidth: 1, lineStyle: 2, title: "T1" });
      if (currentLevels.target2) candleSeries.createPriceLine({ price: currentLevels.target2, color: "#16a34a", lineWidth: 1, lineStyle: 2, title: "T2" });
    }

    if (showPdhPdl && currentLevels) {
      if (currentLevels.pdh) candleSeries.createPriceLine({ price: currentLevels.pdh, color: "#eab308", lineWidth: 1, lineStyle: 3, title: "PDH" });
      if (currentLevels.pdl) candleSeries.createPriceLine({ price: currentLevels.pdl, color: "#f97316", lineWidth: 1, lineStyle: 3, title: "PDL" });
    }

    chart.subscribeCrosshairMove((param) => {
      if (param?.time && typeof param.time === "number") {
        const match = byTime.get(Math.floor(param.time));
        if (match) setCrosshairBar(match);
      } else if (lastBarRef.current) {
        setCrosshairBar(lastBarRef.current);
      }
    });

    chart.timeScale().fitContent();

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.floor(entry.contentRect.width);
        if (w > 100 && chartRef.current) {
          chartRef.current.applyOptions({ width: w });
        }
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      candleSeriesRef.current = null;
      chartRef.current = null;
      chart.remove();
    };
  }, [candles, levelsKey, height, showVwap, showEmas, showEma50, showOr, showPdhPdl]);

  // Incremental live price update on forming bar without tearing down the chart
  useEffect(() => {
    if (!livePrice || !Number.isFinite(livePrice) || !candleSeriesRef.current || !lastBarRef.current) return;
    const prev = lastBarRef.current;
    const updated: ChartCandle = {
      ...prev,
      high: Math.max(prev.high, livePrice),
      low: Math.min(prev.low, livePrice),
      close: livePrice,
    };
    lastBarRef.current = updated;
    try {
      candleSeriesRef.current.update({
        time: updated.time as Time,
        open: updated.open,
        high: updated.high,
        low: updated.low,
        close: updated.close,
      });
    } catch {
      // Ignore out-of-order update safely
    }
  }, [livePrice]);

  if (candles.length === 0) {
    return (
      <div
        className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700/80 bg-[#0b0f17] text-center p-8"
        style={{ height }}
      >
        <p className="text-sm font-medium text-slate-300">No verified Groww candles available for this symbol/timeframe</p>
        <p className="mt-1 text-xs text-slate-500 max-w-md">
          ArthaDesk never synthesizes missing candles. Switch timeframe or sync Groww historical candles for this instrument.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0b0f17] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 px-3 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono">
          <span className="font-semibold text-slate-900 dark:text-slate-100">{symbol || "Chart"}</span>
          {crosshairBar && (
            <span className="text-[11px] text-slate-500 dark:text-slate-400">
              {formatEpochIST(Number(crosshairBar.time), true)} IST · O{" "}
              <strong className="text-slate-200">{crosshairBar.open.toFixed(2)}</strong> H{" "}
              <strong className="text-emerald-400">{crosshairBar.high.toFixed(2)}</strong> L{" "}
              <strong className="text-rose-400">{crosshairBar.low.toFixed(2)}</strong> C{" "}
              <strong className="text-slate-100">{crosshairBar.close.toFixed(2)}</strong>
              {crosshairBar.volume != null ? ` · Vol ${Number(crosshairBar.volume).toLocaleString("en-IN")}` : ""}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowVwap((v) => !v)}
            className={`rounded px-2 py-0.5 font-mono text-[10px] border ${
              showVwap ? "border-amber-500/40 bg-amber-500/15 text-amber-400" : "border-slate-700 text-slate-500"
            }`}
          >
            VWAP
          </button>
          <button
            type="button"
            onClick={() => setShowEmas((v) => !v)}
            className={`rounded px-2 py-0.5 font-mono text-[10px] border ${
              showEmas ? "border-sky-500/40 bg-sky-500/15 text-sky-400" : "border-slate-700 text-slate-500"
            }`}
          >
            EMA 9/21
          </button>
          <button
            type="button"
            onClick={() => setShowEma50((v) => !v)}
            className={`rounded px-2 py-0.5 font-mono text-[10px] border ${
              showEma50 ? "border-pink-500/40 bg-pink-500/15 text-pink-400" : "border-slate-700 text-slate-500"
            }`}
          >
            EMA 50
          </button>
          <button
            type="button"
            onClick={() => setShowOr((v) => !v)}
            className={`rounded px-2 py-0.5 font-mono text-[10px] border ${
              showOr ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400" : "border-slate-700 text-slate-500"
            }`}
          >
            OR / Levels
          </button>
          <button
            type="button"
            onClick={() => setShowPdhPdl((v) => !v)}
            className={`rounded px-2 py-0.5 font-mono text-[10px] border ${
              showPdhPdl ? "border-yellow-500/40 bg-yellow-500/15 text-yellow-400" : "border-slate-700 text-slate-500"
            }`}
          >
            PDH/PDL
          </button>
          <button
            type="button"
            onClick={() => chartRef.current?.timeScale().fitContent()}
            className="rounded px-2 py-0.5 font-mono text-[10px] border border-slate-700 text-slate-300 hover:bg-slate-800"
          >
            Fit
          </button>
        </div>
      </div>
      <div ref={containerRef} className="w-full" style={{ height }} />
    </div>
  );
}
