"use client";

import React, { useEffect, useState } from "react";
import { Pause, Play, SkipForward } from "lucide-react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { CandlestickChart } from "@/components/CandlestickChart";
import { Card, DomainBanner, EmptyState, StatusBadge, stateTone } from "@/components/ui";

export default function MarketReplayLabPage() {
  const [available, setAvailable] = useState<any[]>([]);
  const [symbol, setSymbol] = useState("RELIANCE");
  const [sessionDate, setSessionDate] = useState("2026-12-14");
  const [strategyCode, setStrategyCode] = useState("orb_breakout_v1");
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [frame, setFrame] = useState<any>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<any[]>("/api/v1/research/available-sessions")
      .then((rows) => {
        setAvailable(rows);
        const fiveMin = rows.find((r) => r.interval === "5m") || rows[0];
        if (fiveMin) {
          setSymbol(fiveMin.symbol);
          setSessionDate(fiveMin.session_date);
        }
      })
      .catch(() => {});
  }, []);

  const loadFrame = async (sid: number, cursor?: number) => {
    const q = cursor !== undefined ? `?cursor=${cursor}` : "";
    const f = await apiFetch(`/api/v1/research/replay/sessions/${sid}/frame${q}`);
    setFrame(f);
    if (f.cursor_index >= f.total_bars - 1) setPlaying(false);
  };

  const startSession = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setPlaying(false);
    try {
      const res = await apiFetch("/api/v1/research/replay/sessions", {
        method: "POST",
        body: JSON.stringify({
          trading_symbol: symbol,
          session_date: sessionDate,
          interval: "5m",
          strategy_code: strategyCode,
        }),
      });
      setSessionId(res.session_id);
      await loadFrame(res.session_id, 0);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    if (!playing || sessionId === null || !frame) return;
    const ms = Math.max(200, Math.round(1000 / speed));
    const t = setInterval(() => {
      if (frame.cursor_index + 1 < frame.total_bars) {
        loadFrame(sessionId, frame.cursor_index + 1);
      } else {
        setPlaying(false);
      }
    }, ms);
    return () => clearInterval(t);
  }, [playing, speed, sessionId, frame?.cursor_index, frame?.total_bars]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Market Replay Lab</h1>
        <p className="text-xs text-slate-500">
          Replays genuine stored historical sessions bar-by-bar with strict prefix slicing — zero future-data leakage guaranteed.
        </p>
      </div>

      <DomainBanner
        domain="HISTORICAL_REPLAY"
        message="At every replay cursor, indicators, ORB, regime, and strategy evaluators receive ONLY candles at or before the current replay timestamp."
      />

      <Card className="p-4">
        <form onSubmit={startSession} className="flex flex-wrap items-end gap-3 text-xs">
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Symbol</label>
            <input value={symbol} onChange={(e) => setSymbol(e.target.value.toUpperCase())} className="w-32 rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Session Date</label>
            <input type="date" value={sessionDate} onChange={(e) => setSessionDate(e.target.value)} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Strategy</label>
            <select value={strategyCode} onChange={(e) => setStrategyCode(e.target.value)} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
              <option value="orb_breakout_v1">15m ORB Breakout</option>
              <option value="orb_retest_v1">15m ORB Retest</option>
              <option value="vwap_pullback_v1">VWAP Pullback</option>
              <option value="ema_trend_v1">EMA 9/21 Trend</option>
              <option value="volume_breakout_v1">Volume Breakout</option>
            </select>
          </div>
          <button type="submit" className="rounded-lg bg-violet-600 px-4 py-1.5 font-semibold text-white hover:bg-violet-500">
            Load Historical Replay
          </button>
          <span className="text-slate-500 font-mono">Stored sessions: {available.length}</span>
        </form>
        {available.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5 text-[10px] font-mono">
            {available.filter((a) => a.interval === "5m").slice(0, 8).map((a, idx) => (
              <button
                key={`${a.symbol}-${a.session_date}-${a.source}-${idx}`}
                type="button"
                onClick={() => {
                  setSymbol(a.symbol);
                  setSessionDate(a.session_date);
                }}
                className="rounded border border-slate-300 dark:border-slate-700 px-2 py-0.5 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                {a.symbol} · {a.session_date} ({a.dataset_type === "DETERMINISTIC_FIXTURE" ? "SIMULATED" : "HISTORICAL"})
              </button>
            ))}
          </div>
        )}
        {err && <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-400">{err}</div>}
      </Card>

      {!frame ? (
        <EmptyState
          title="Select a Stored Historical Session to Begin Replay"
          description="Only genuinely stored PostgreSQL OHLCV candles can be replayed. Sync historical 5-minute Groww candles in Data Health / Groww API Connection if no sessions appear."
        />
      ) : (
        <div className="space-y-4">
          {/* Replay Transport Controls */}
          <Card className="p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setPlaying((p) => !p)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-500"
              >
                {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                {playing ? "Pause" : "Play"}
              </button>
              <button
                type="button"
                onClick={() => sessionId && loadFrame(sessionId, Math.min(frame.total_bars - 1, frame.cursor_index + 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 hover:bg-slate-800"
              >
                <SkipForward className="h-3.5 w-3.5" /> Step +1
              </button>
              {[1, 2, 5].map((sp) => (
                <button
                  key={sp}
                  type="button"
                  onClick={() => setSpeed(sp)}
                  className={`rounded px-2 py-1 font-mono border ${
                    speed === sp ? "border-violet-500 bg-violet-500/20 text-violet-300" : "border-slate-700 text-slate-400"
                  }`}
                >
                  {sp}x
                </button>
              ))}
            </div>

            <div className="flex-1 min-w-[200px] flex items-center gap-3">
              <input
                type="range"
                min={0}
                max={Math.max(0, frame.total_bars - 1)}
                value={frame.cursor_index}
                onChange={(e) => sessionId && loadFrame(sessionId, Number(e.target.value))}
                className="w-full accent-violet-500"
              />
              <span className="font-mono whitespace-nowrap">
                Bar {frame.cursor_index + 1} / {frame.total_bars}
              </span>
            </div>

            <div className="font-mono text-[11px] text-slate-300 flex flex-wrap items-center gap-2">
              <StatusBadge label={frame.dataset_classification || "HISTORICAL"} tone={frame.dataset_classification === "SIMULATED" ? "warn" : "info"} />
              <StatusBadge
                label={frame.session_date_verified ? `SESSION ${frame.session_date} VERIFIED` : `DATE MISMATCH`}
                tone={frame.session_date_verified ? "bull" : "bear"}
              />
              <span>{formatIST(frame.current_timestamp)}</span>
              <span className="text-slate-500">({frame.data_provider})</span>
            </div>
          </Card>

          <CandlestickChart
            symbol={`${frame.trading_symbol} REPLAY`}
            candles={frame.visible_candles.map((c: any) => ({
              time: Math.floor(new Date(c.timestamp).getTime() / 1000),
              open: c.open,
              high: c.high,
              low: c.low,
              close: c.close,
              volume: c.volume,
              vwap: c.vwap,
              ema9: c.ema9,
              ema21: c.ema21,
            }))}
            levels={{
              orh: frame.opening_range?.orh,
              orl: frame.opening_range?.orl,
              midpoint: frame.opening_range?.midpoint,
              entry: frame.selected_strategy?.entry_reference,
              stopLoss: frame.selected_strategy?.stop_loss,
              target2: frame.selected_strategy?.target_2,
            }}
          />

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <Card className="p-3.5">
              <div className="text-[10px] font-mono uppercase text-slate-500">Replay Strategy State</div>
              <div className="mt-1.5 flex items-center gap-2">
                <StatusBadge label={frame.selected_strategy.direction} tone={stateTone(frame.selected_strategy.direction)} />
                <StatusBadge label={frame.selected_strategy.state} tone={stateTone(frame.selected_strategy.state)} />
              </div>
              <div className="mt-2 font-mono text-[11px] text-slate-400">
                Entry: {formatINR(frame.selected_strategy.entry_reference)} · SL: {formatINR(frame.selected_strategy.stop_loss)} · T2: {formatINR(frame.selected_strategy.target_2)}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[10px] font-mono uppercase text-slate-500">Opening Range (15m)</div>
              <div className="mt-1.5 font-mono">
                ORH: {formatINR(frame.opening_range?.orh)} · ORL: {formatINR(frame.opening_range?.orl)}
              </div>
              <div className="mt-1 text-slate-500">{frame.opening_range?.reason}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[10px] font-mono uppercase text-slate-500">Leakage Guard & Regime</div>
              <div className="mt-1.5">
                <StatusBadge label={frame.regime?.regime || "UNCERTAIN"} tone={stateTone(frame.regime?.regime || "")} />
              </div>
              <div className="mt-1 text-[11px] text-emerald-400 font-mono">{frame.leakage_guard}</div>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
