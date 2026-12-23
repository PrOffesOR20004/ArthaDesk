"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  FlaskConical,
  History,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Square,
} from "lucide-react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { Card, StatusBadge } from "@/components/ui";

const SPEEDS = ["1x", "2x", "5x", "10x", "max"] as const;

export default function TestingAndReplayLabPage() {
  const [tab, setTab] = useState<"live" | "replay" | "results">("replay");
  const [status, setStatus] = useState<any>(null);
  const [replaySessions, setReplaySessions] = useState<any>(null);
  const [liveMetrics, setLiveMetrics] = useState<any>(null);
  const [selectedSessionId, setSelectedSessionId] = useState<number | null>(null);
  const [results, setResults] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  // Live Paper controls
  const [liveSymbols, setLiveSymbols] = useState("RELIANCE, TCS, HDFCBANK, SBIN, INFY");
  const [liveCapital, setLiveCapital] = useState("10000");

  // Historical Replay controls
  const [replayDate, setReplayDate] = useState("");
  const [replaySymbols, setReplaySymbols] = useState("RELIANCE, TCS, SIEMENS");
  const [replaySpeed, setReplaySpeed] = useState<(typeof SPEEDS)[number]>("5x");
  const [replayCapital, setReplayCapital] = useState("10000");

  const loadAll = useCallback(async () => {
    try {
      const [st, rs, lm] = await Promise.all([
        apiFetch("/api/v1/testing/status"),
        apiFetch("/api/v1/testing/replay/sessions"),
        apiFetch("/api/v1/testing/live/metrics"),
      ]);
      setStatus(st);
      setReplaySessions(rs);
      setLiveMetrics(lm);
      if (!replayDate && rs?.available_stored_dates?.length > 0) {
        setReplayDate(rs.available_stored_dates[0].trading_date);
      }
      if (!selectedSessionId && st?.recent_sessions?.length > 0) {
        setSelectedSessionId(st.recent_sessions[0].session_id);
      }
    } catch (err: any) {
      setBannerMsg(err?.message || "Failed to load testing environment status.");
    }
  }, [replayDate, selectedSessionId]);

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 4000);
    return () => clearInterval(t);
  }, [loadAll]);

  useEffect(() => {
    if (!selectedSessionId) return;
    apiFetch(`/api/v1/testing/results/${selectedSessionId}`)
      .then((d) => setResults(d))
      .catch(() => setResults(null));
  }, [selectedSessionId, status?.historical_replay?.events_processed]);

  const handleStartLive = async () => {
    setBusy(true);
    setBannerMsg(null);
    try {
      const res = await apiFetch("/api/v1/testing/live/start", {
        method: "POST",
        body: JSON.stringify({
          symbols: liveSymbols.split(",").map((s) => s.trim()).filter(Boolean),
          initial_capital: Number(liveCapital) || 10000,
        }),
      });
      if (!res.ok) setBannerMsg(res.error || "Unable to start TrueData live paper session.");
      else setBannerMsg(`Started isolated TrueData Live Paper session (${res.run_id}).`);
      await loadAll();
    } catch (e: any) {
      setBannerMsg(e?.message || "Start live testing failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleStopLive = async () => {
    setBusy(true);
    try {
      await apiFetch("/api/v1/testing/live/stop", { method: "POST" });
      setBannerMsg("Stopped TrueData Live Paper session.");
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const handleStartReplay = async () => {
    setBusy(true);
    setBannerMsg(null);
    try {
      const res = await apiFetch("/api/v1/testing/replay/start", {
        method: "POST",
        body: JSON.stringify({
          trading_date: replayDate,
          symbols: replaySymbols.split(",").map((s) => s.trim()).filter(Boolean),
          speed: replaySpeed,
          initial_capital: Number(replayCapital) || 10000,
        }),
      });
      if (!res.ok) setBannerMsg(res.error || "Replay could not be started.");
      else {
        setSelectedSessionId(res.session_id);
        setBannerMsg(`Started zero-lookahead replay (${res.run_id}) for ${replayDate}.`);
      }
      await loadAll();
    } catch (e: any) {
      setBannerMsg(e?.message || "Replay start error.");
    } finally {
      setBusy(false);
    }
  };

  const handleReplayAction = async (action: "pause" | "resume" | "stop") => {
    setBusy(true);
    try {
      const res = await apiFetch(`/api/v1/testing/replay/${action}`, { method: "POST" });
      if (!res.ok) setBannerMsg(res.error || `Replay ${action} failed.`);
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const td = status?.truedata_adapter;
  const liveState = status?.live_paper_testing;
  const replayState = status?.historical_replay;

  return (
    <div className="space-y-5 max-w-full">
      {/* Unmistakable Environment & Mode Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">
              Testing &amp; Historical Replay Lab
            </h1>
            <StatusBadge label="GROWW LIVE (PRODUCTION PRIMARY)" tone="bull" />
            <StatusBadge label="YAHOO BACKUP (PRODUCTION ONLY)" tone="neutral" />
            <StatusBadge
              label={`TRUEDATA: ${td?.connection_status || "DISCONNECTED"}`}
              tone={td?.connection_status === "CONNECTED" ? "bull" : "warn"}
            />
            <StatusBadge label="PAPER ONLY · LIVE ORDERS DISABLED" tone="bear" />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Strictly isolated from Production Groww portfolio, live Groww scanning, and production paper accounts.
            TrueData never participates in production failover.
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {/* Mode Routing Summary */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card className="p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase text-emerald-600 dark:text-emerald-400">
              Mode A · Production Live
            </span>
            <StatusBadge label="GROWW LIVE" tone="bull" />
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Primary: <strong>Groww API</strong> · Backup: <strong>Yahoo Finance (Delayed)</strong> · TrueData disabled.
          </p>
        </Card>
        <Card className="p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase text-sky-600 dark:text-sky-400">
              Mode B · Live Paper Testing
            </span>
            <StatusBadge
              label={`TRUEDATA LIVE PAPER · ${liveState?.status || "DISCONNECTED"}`}
              tone={liveState?.status === "RUNNING" ? "bull" : "warn"}
            />
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Primary: <strong>TrueData Live</strong> · Backup: <strong>None</strong> (pauses on disconnect/stale).
          </p>
        </Card>
        <Card className="p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase text-amber-600 dark:text-amber-400">
              Mode C · Historical Replay
            </span>
            <StatusBadge
              label={`TRUEDATA HISTORICAL REPLAY · ${replayState?.status || "IDLE"}`}
              tone={replayState?.status === "RUNNING" ? "bull" : replayState?.status === "PAUSED" ? "warn" : "neutral"}
            />
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Chronological zero-lookahead simulated clock · Isolated P&amp;L · Unique Run ID per replay.
          </p>
        </Card>
      </div>

      {bannerMsg && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-700 dark:text-amber-300 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{bannerMsg}</span>
        </div>
      )}

      {/* Section Tabs */}
      <div className="flex gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        {[
          { id: "replay", label: "Historical Market Replay", icon: <History className="h-3.5 w-3.5" /> },
          { id: "live", label: "TrueData Live Paper Testing", icon: <Activity className="h-3.5 w-3.5" /> },
          { id: "results", label: "Testing Results & Analytics", icon: <FlaskConical className="h-3.5 w-3.5" /> },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as any)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === t.id
                ? "bg-emerald-600 text-white"
                : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            {t.icon} {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: HISTORICAL MARKET REPLAY */}
      {tab === "replay" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-bold">Replay Session Controls (Zero Look-Ahead)</h2>
            <div className="space-y-2 text-xs">
              <label className="block">
                <span className="text-slate-500">Trading Date (YYYY-MM-DD)</span>
                <input
                  type="text"
                  value={replayDate}
                  onChange={(e) => setReplayDate(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                />
              </label>
              <label className="block">
                <span className="text-slate-500">NSE Symbols (comma-separated)</span>
                <input
                  type="text"
                  value={replaySymbols}
                  onChange={(e) => setReplaySymbols(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                />
              </label>
              <div className="grid grid-cols-2 gap-2">
                <label className="block">
                  <span className="text-slate-500">Replay Speed</span>
                  <select
                    value={replaySpeed}
                    onChange={(e) => setReplaySpeed(e.target.value as any)}
                    className="mt-1 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 font-mono"
                  >
                    {SPEEDS.map((s) => (
                      <option key={s} value={s}>{s}</option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="text-slate-500">Paper Capital (₹)</span>
                  <input
                    type="number"
                    value={replayCapital}
                    onChange={(e) => setReplayCapital(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                  />
                </label>
              </div>
            </div>
            <div className="flex flex-wrap gap-2 pt-2">
              <button
                type="button"
                disabled={busy || replayState?.status === "RUNNING"}
                onClick={handleStartReplay}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" /> Start Replay
              </button>
              <button
                type="button"
                disabled={busy || replayState?.status !== "RUNNING"}
                onClick={() => handleReplayAction("pause")}
                className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
              >
                <Pause className="h-3.5 w-3.5" /> Pause
              </button>
              <button
                type="button"
                disabled={busy || replayState?.status !== "PAUSED"}
                onClick={() => handleReplayAction("resume")}
                className="inline-flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" /> Resume
              </button>
              <button
                type="button"
                disabled={busy || !["RUNNING", "PAUSED"].includes(replayState?.status || "")}
                onClick={() => handleReplayAction("stop")}
                className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
              >
                <Square className="h-3.5 w-3.5" /> Stop
              </button>
            </div>
          </Card>

          <Card className="p-4 lg:col-span-2 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold">Active Replay Telemetry</h2>
              <span className="font-mono text-xs text-slate-500">
                Run ID: {replayState?.run_id || "—"}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Status</div>
                <div className="font-mono font-bold">{replayState?.status || "IDLE"}</div>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Simulated IST Clock</div>
                <div className="font-mono font-bold">
                  {replayState?.simulated_time_ist ? formatIST(replayState.simulated_time_ist) : "—"}
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Events Processed</div>
                <div className="font-mono font-bold">
                  {replayState?.events_processed ?? 0} / {replayState?.total_events ?? 0}
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Progress</div>
                <div className="font-mono font-bold">{replayState?.progress_pct ?? 0}%</div>
              </div>
            </div>
            <div className="w-full bg-slate-200 dark:bg-slate-800 rounded-full h-2 overflow-hidden">
              <div
                className="bg-emerald-500 h-2 transition-all"
                style={{ width: `${Math.min(100, replayState?.progress_pct || 0)}%` }}
              />
            </div>
            <div className="text-xs text-slate-500">
              Available archived dates:{" "}
              {(replaySessions?.available_stored_dates || [])
                .slice(0, 6)
                .map((d: any) => d.trading_date)
                .join(", ") || "None"}
            </div>
          </Card>
        </div>
      )}

      {/* TAB 2: TRUEDATA LIVE PAPER TESTING */}
      {tab === "live" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-bold">TrueData Live Paper Controls</h2>
            <p className="text-xs text-slate-500">
              {td?.message || "Configure TRUEDATA_ENABLED=true, TRUEDATA_LIVE_PAPER_ENABLED=true, and credentials in .env."}
            </p>
            <div className="space-y-2 text-xs">
              <label className="block">
                <span className="text-slate-500">Subscribed NSE Symbols</span>
                <input
                  type="text"
                  value={liveSymbols}
                  onChange={(e) => setLiveSymbols(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                />
              </label>
              <label className="block">
                <span className="text-slate-500">Paper Capital (₹)</span>
                <input
                  type="number"
                  value={liveCapital}
                  onChange={(e) => setLiveCapital(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                />
              </label>
            </div>
            <div className="flex gap-2 pt-2">
              <button
                type="button"
                disabled={busy || liveState?.status === "RUNNING"}
                onClick={handleStartLive}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" /> Start Live Paper
              </button>
              <button
                type="button"
                disabled={busy || liveState?.status !== "RUNNING"}
                onClick={handleStopLive}
                className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
              >
                <Square className="h-3.5 w-3.5" /> Stop
              </button>
            </div>
          </Card>

          <Card className="p-4 lg:col-span-2 space-y-3">
            <h2 className="text-sm font-bold">Live Paper Telemetry (Isolated from Production)</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">TrueData Status</div>
                <div className="font-mono font-bold">{td?.connection_status || "DISCONNECTED"}</div>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Data Freshness</div>
                <div className="font-mono font-bold">{td?.data_freshness || "DISCONNECTED"}</div>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Subscribed / Updates</div>
                <div className="font-mono font-bold">
                  {td?.subscribed_count ?? 0} / {td?.received_updates ?? 0}
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                <div className="text-[10px] text-slate-500 uppercase">Paper Capital</div>
                <div className="font-mono font-bold">{formatINR(liveState?.current_capital ?? 10000)}</div>
              </div>
            </div>
            {liveMetrics?.trading_performance && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Net P&amp;L</div>
                  <div className="font-mono font-bold">{formatINR(liveMetrics.trading_performance.net_profit)}</div>
                </div>
                <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Charges</div>
                  <div className="font-mono font-bold">{formatINR(liveMetrics.trading_performance.total_charges)}</div>
                </div>
                <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Max Drawdown</div>
                  <div className="font-mono font-bold">{formatINR(liveMetrics.trading_performance.max_drawdown)}</div>
                </div>
                <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Open Positions</div>
                  <div className="font-mono font-bold">{liveMetrics.trading_performance.open_positions}</div>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* TAB 3: TESTING RESULTS & ANALYTICS */}
      {tab === "results" && (
        <div className="space-y-4">
          <Card className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold">Session Performance &amp; Signal Quality</h2>
              <select
                value={selectedSessionId || ""}
                onChange={(e) => setSelectedSessionId(Number(e.target.value) || null)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1 text-xs font-mono"
              >
                <option value="">Select a testing/replay session...</option>
                {(status?.recent_sessions || []).map((s: any) => (
                  <option key={s.session_id} value={s.session_id}>
                    #{s.session_id} · {s.data_mode} · {s.trading_date || "Live"} · {s.status}
                  </option>
                ))}
              </select>
            </div>

            {results?.trading_performance ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <StatusBadge label={results.data_mode} tone="warn" />
                  <StatusBadge label={results.is_provisional ? "PROVISIONAL INTRADAY" : "COMPLETED SESSION"} tone="neutral" />
                  <span className="text-slate-500">{results.evaluation_disclaimer}</span>
                </div>

                {/* Top KPI Strip */}
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs">
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                    <div className="text-[10px] text-slate-500 uppercase">Total Trades</div>
                    <div className="font-mono font-bold">{results.trading_performance.total_trades}</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                    <div className="text-[10px] text-slate-500 uppercase">Win Rate</div>
                    <div className="font-mono font-bold">{results.trading_performance.win_rate_pct}%</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                    <div className="text-[10px] text-slate-500 uppercase">Net P&amp;L</div>
                    <div className={`font-mono font-bold ${(results.trading_performance.net_profit || 0) >= 0 ? "text-emerald-500" : "text-rose-500"}`}>
                      {formatINR(results.trading_performance.net_profit)}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                    <div className="text-[10px] text-slate-500 uppercase">Charges</div>
                    <div className="font-mono font-bold">{formatINR(results.trading_performance.total_charges)}</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                    <div className="text-[10px] text-slate-500 uppercase">Max Drawdown</div>
                    <div className="font-mono font-bold text-amber-500">{formatINR(results.trading_performance.max_drawdown)}</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-900/60 p-2.5">
                    <div className="text-[10px] text-slate-500 uppercase">Signals / Exec</div>
                    <div className="font-mono font-bold">
                      {results.signal_quality?.total_detected_opportunities ?? 0} / {results.signal_quality?.executed_paper_trades ?? 0}
                    </div>
                  </div>
                </div>

                {/* Equity Curve Chart (SVG) */}
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3.5 bg-slate-50/50 dark:bg-slate-950/40">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                      Simulated Equity Curve (₹)
                    </span>
                    <span className="text-[11px] font-mono text-slate-500">
                      Start: {formatINR(results.trading_performance.initial_capital)} → Current:{" "}
                      {formatINR(results.trading_performance.current_capital)}
                    </span>
                  </div>
                  {(() => {
                    const pts: any[] = results.equity_curve || [];
                    if (pts.length < 2) {
                      return (
                        <div className="h-36 flex items-center justify-center text-xs text-slate-500">
                          No closed trades in this session yet — equity remains flat at{" "}
                          {formatINR(results.trading_performance.initial_capital)}. Check Detected Signals below to see why setups were filtered or skipped.
                        </div>
                      );
                    }
                    const W = 720;
                    const H = 170;
                    const padX = 48;
                    const padY = 18;
                    const vals = pts.map((p) => Number(p.equity));
                    const minV = Math.min(...vals, Number(results.trading_performance.initial_capital));
                    const maxV = Math.max(...vals, Number(results.trading_performance.initial_capital));
                    const span = Math.max(1, maxV - minV);
                    const xOf = (i: number) => padX + (i / (pts.length - 1)) * (W - padX * 2);
                    const yOf = (v: number) => H - padY - ((v - minV) / span) * (H - padY * 2);
                    const poly = pts.map((p, i) => `${xOf(i).toFixed(1)},${yOf(Number(p.equity)).toFixed(1)}`).join(" ");
                    const baseY = yOf(Number(results.trading_performance.initial_capital));
                    const isUp = vals[vals.length - 1] >= Number(results.trading_performance.initial_capital);
                    const stroke = isUp ? "#10b981" : "#f43f5e";
                    const fill = isUp ? "rgba(16,185,129,0.14)" : "rgba(244,63,94,0.14)";
                    const area = `${xOf(0).toFixed(1)},${H - padY} ${poly} ${xOf(pts.length - 1).toFixed(1)},${H - padY}`;
                    return (
                      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-44 overflow-visible">
                        <line x1={padX} x2={W - padX} y1={baseY} y2={baseY} stroke="#64748b" strokeDasharray="4 4" strokeWidth="1" opacity="0.6" />
                        <polygon points={area} fill={fill} />
                        <polyline fill="none" stroke={stroke} strokeWidth="2.5" points={poly} />
                        {pts.map((p, i) => (
                          <g key={i}>
                            <circle cx={xOf(i)} cy={yOf(Number(p.equity))} r="3.5" fill={stroke}>
                              <title>{`${p.label} (${p.symbol || "Start"}): ₹${p.equity} (Trade P&L: ₹${p.trade_pnl})`}</title>
                            </circle>
                          </g>
                        ))}
                        <text x={4} y={padY + 4} fill="#94a3b8" fontSize="10" fontFamily="monospace">₹{maxV.toFixed(0)}</text>
                        <text x={4} y={H - padY} fill="#94a3b8" fontSize="10" fontFamily="monospace">₹{minV.toFixed(0)}</text>
                      </svg>
                    );
                  })()}
                </div>

                {/* Strategy & Symbol Breakdown Bar Charts */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {[
                    { title: "Net P&L by Strategy", data: results.strategy_performance?.by_strategy || {} },
                    { title: "Net P&L by Stock", data: results.strategy_performance?.by_symbol || {} },
                  ].map((grp) => {
                    const entries = Object.entries(grp.data) as [string, any][];
                    const maxAbs = Math.max(1, ...entries.map(([, v]) => Math.abs(Number(v.net_pnl || 0))));
                    return (
                      <div key={grp.title} className="rounded-xl border border-slate-200 dark:border-slate-800 p-3 space-y-2">
                        <div className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                          {grp.title}
                        </div>
                        {entries.length === 0 ? (
                          <div className="text-xs text-slate-500">No closed trades yet.</div>
                        ) : (
                          entries.map(([k, v]) => {
                            const pnl = Number(v.net_pnl || 0);
                            const widthPct = Math.max(6, Math.round((Math.abs(pnl) / maxAbs) * 100));
                            return (
                              <div key={k} className="space-y-0.5 text-xs">
                                <div className="flex justify-between font-mono">
                                  <span className="truncate">{k} ({v.trades}t · {v.win_rate_pct}% WR)</span>
                                  <span className={pnl >= 0 ? "text-emerald-500" : "text-rose-500"}>
                                    {formatINR(pnl)}
                                  </span>
                                </div>
                                <div className="w-full h-1.5 rounded bg-slate-200 dark:bg-slate-800 overflow-hidden">
                                  <div
                                    className={`h-1.5 ${pnl >= 0 ? "bg-emerald-500" : "bg-rose-500"}`}
                                    style={{ width: `${widthPct}%` }}
                                  />
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* Executed Trades Table */}
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 overflow-x-auto">
                  <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-800 text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                    Simulated Trades ({(results.trades || []).length})
                  </div>
                  {(results.trades || []).length === 0 ? (
                    <div className="p-3 text-xs text-slate-500">No simulated trades executed in this session.</div>
                  ) : (
                    <table className="w-full text-xs text-left font-mono">
                      <thead className="bg-slate-50 dark:bg-slate-900/70 text-[10px] uppercase text-slate-500">
                        <tr>
                          <th className="px-3 py-2">Symbol</th>
                          <th className="px-3 py-2">Strategy</th>
                          <th className="px-3 py-2">Side</th>
                          <th className="px-3 py-2">Qty</th>
                          <th className="px-3 py-2">Entry</th>
                          <th className="px-3 py-2">Exit</th>
                          <th className="px-3 py-2">Reason</th>
                          <th className="px-3 py-2">Charges</th>
                          <th className="px-3 py-2">Net P&amp;L</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                        {(results.trades || []).map((t: any) => (
                          <tr key={t.id}>
                            <td className="px-3 py-1.5 font-bold">{t.symbol}</td>
                            <td className="px-3 py-1.5">{t.strategy_code}</td>
                            <td className="px-3 py-1.5">{t.side}</td>
                            <td className="px-3 py-1.5">{t.quantity}</td>
                            <td className="px-3 py-1.5">{formatINR(t.entry_price)}</td>
                            <td className="px-3 py-1.5">{t.exit_price != null ? formatINR(t.exit_price) : "OPEN"}</td>
                            <td className="px-3 py-1.5">{t.exit_reason || "—"}</td>
                            <td className="px-3 py-1.5">{formatINR(t.total_charges)}</td>
                            <td className={`px-3 py-1.5 font-bold ${(t.net_pnl || 0) >= 0 ? "text-emerald-500" : "text-rose-500"}`}>
                              {t.net_pnl != null ? formatINR(t.net_pnl) : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>

                {/* Detected Signals Audit Table */}
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 overflow-x-auto">
                  <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-800 text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                    Detected Signals &amp; Risk Gate Audit ({(results.signals || []).length})
                  </div>
                  {(results.signals || []).length === 0 ? (
                    <div className="p-3 text-xs text-slate-500">
                      No strategy trigger conditions fired on this session&apos;s candles (all 12 active strategies evaluated bar-by-bar with zero look-ahead).
                    </div>
                  ) : (
                    <table className="w-full text-xs text-left font-mono">
                      <thead className="bg-slate-50 dark:bg-slate-900/70 text-[10px] uppercase text-slate-500">
                        <tr>
                          <th className="px-3 py-2">Time (IST)</th>
                          <th className="px-3 py-2">Symbol</th>
                          <th className="px-3 py-2">Strategy</th>
                          <th className="px-3 py-2">Dir</th>
                          <th className="px-3 py-2">Regime</th>
                          <th className="px-3 py-2">Risk Gate</th>
                          <th className="px-3 py-2">Reason</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                        {(results.signals || []).slice(0, 30).map((s: any) => (
                          <tr key={s.id}>
                            <td className="px-3 py-1.5">{s.signal_timestamp_ist ? formatIST(s.signal_timestamp_ist) : "—"}</td>
                            <td className="px-3 py-1.5 font-bold">{s.symbol}</td>
                            <td className="px-3 py-1.5">{s.strategy_code}</td>
                            <td className="px-3 py-1.5">{s.direction}</td>
                            <td className="px-3 py-1.5">{s.market_regime}</td>
                            <td className={`px-3 py-1.5 font-bold ${s.risk_approved ? "text-emerald-500" : "text-amber-500"}`}>
                              {s.risk_approved ? (s.executed ? "EXECUTED" : "APPROVED") : "REJECTED"}
                            </td>
                            <td className="px-3 py-1.5 text-slate-400">{s.rejection_reason || "OK"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </div>
            ) : (
              <div className="text-xs text-slate-500 flex items-center gap-2">
                <ShieldCheck className="h-4 w-4" /> Run a Historical Replay or Live Paper session to inspect isolated results.
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
