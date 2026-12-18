"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

const LAB_SYMBOLS = [
  "SIEMENS", "RELIANCE", "TCS", "HDFCBANK", "INFY", "SBIN",
  "ICICIBANK", "BHARTIARTL", "LT", "AXISBANK", "ITC",
];

const STRATEGIES = [
  "orb_breakout_v1", "orb_retest_v1", "vwap_pullback_v1", "ema_trend_v1", "volume_breakout_v1",
  "pdh_breakout_long_v1", "gap_and_go_long_v1", "support_bounce_long_v1", "momentum_continuation_long_v1", "opening_gap_reversal_long_v1",
  "orb_breakdown_short_v1", "bearish_orb_retest_short_v1", "vwap_rejection_short_v1", "ema_bearish_trend_short_v1",
  "pdl_breakdown_short_v1", "support_breakdown_short_v1", "lh_ll_continuation_short_v1", "momentum_breakdown_short_v1",
  "gap_down_continuation_short_v1", "failed_bullish_breakout_short_v1",
];

export default function StrategyAndSiemensLabPage() {
  const [form, setForm] = useState({
    symbol: "SIEMENS",
    session_date: "",
    interval: "5m",
    side: "LONG",
    quantity: "5",
    entry_bar_offset: "2",
    strategy_code: "orb_breakout_v1",
    scenario: "partial_50pct_and_trailing_stop",
  });
  const [replay, setReplay] = useState<any>(null);
  const [audit, setAudit] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const runStudy = async (overrideForm?: typeof form) => {
    const f = overrideForm || form;
    setLoading(true);
    setErr(null);
    try {
      const qs = new URLSearchParams({
        symbol: f.symbol,
        interval: f.interval,
        side: f.side,
        quantity: f.quantity,
        entry_bar_offset: f.entry_bar_offset,
        strategy_code: f.strategy_code,
        scenario: f.scenario,
      });
      if (f.session_date) qs.set("session_date", f.session_date);
      const [rep, aud] = await Promise.all([
        apiFetch(`/api/v1/lab/siemens-case-study?${qs.toString()}`),
        apiFetch("/api/v1/lab/provider-audit"),
      ]);
      setReplay(rep);
      setAudit(aud);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runStudy();
  }, []);

  const exportJson = () => {
    if (!replay) return;
    const blob = new Blob([JSON.stringify({ replay, provider_audit: audit }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `arthadesk_lab_${replay.symbol}_${replay.session_date || "replay"}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const s = replay?.summary;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Data Validation, Strategy Workbench &amp; SIEMENS.NS Case Study</h1>
          <p className="text-xs text-slate-500">
            Strictly point-in-time historical candle-by-candle replay (zero look-ahead) combining Entry ML, Exit/Reversal ML, Monotonic Trailing Stops, and Provider Data Quality Audits across 11 NSE equities.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <DataSourceBadge classification="HISTORICAL" />
          <button
            type="button"
            onClick={exportJson}
            disabled={!replay}
            className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 text-xs font-semibold text-sky-400 hover:bg-sky-500/20 disabled:opacity-50"
          >
            Export Validated Dataset JSON
          </button>
        </div>
      </div>

      <DomainBanner
        domain="HISTORICAL_REPLAY"
        message={
          replay?.honesty_disclosure ||
          "Comparable historical point-in-time replay on genuine stored Yahoo Finance NSE candles. User-reported trade outcomes are never presented as verified exchange tick data."
        }
      />

      {/* Workbench Selector */}
      <Card className="p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            runStudy();
          }}
          className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5 text-xs"
        >
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">NSE Symbol</label>
            <select value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono">
              {LAB_SYMBOLS.map((sym) => (
                <option key={sym} value={sym}>{sym}.NS</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Session Date (Auto if blank)</label>
            <input type="date" value={form.session_date} onChange={(e) => setForm({ ...form, session_date: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Interval</label>
            <select value={form.interval} onChange={(e) => setForm({ ...form, interval: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono">
              <option value="5m">5m (60d)</option>
              <option value="15m">15m (60d)</option>
              <option value="1m">1m (5d)</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Side / Qty</label>
            <div className="flex gap-1.5">
              <select value={form.side} onChange={(e) => setForm({ ...form, side: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-1.5 py-1.5">
                <option value="LONG">LONG</option>
                <option value="SHORT">SHORT</option>
              </select>
              <input type="number" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="w-16 rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono" />
            </div>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Entry Bar #</label>
            <input type="number" min={1} max={50} value={form.entry_bar_offset} onChange={(e) => setForm({ ...form, entry_bar_offset: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Strategy</label>
            <select value={form.strategy_code} onChange={(e) => setForm({ ...form, strategy_code: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono">
              {STRATEGIES.map((st) => (
                <option key={st} value={st}>{st}</option>
              ))}
            </select>
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={loading} className="w-full rounded-lg bg-emerald-600 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50">
              {loading ? "Replaying..." : "Run Replay"}
            </button>
          </div>
        </form>
      </Card>

      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      {/* Case Study Summary Metrics */}
      {replay?.available && s && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
            <MetricCard
              label={`${replay.symbol} Session`}
              value={replay.session_date}
              sub={`Entry ₹${replay.entry_details?.entry_price} · ${s.total_bars_replayed} bars`}
              tone="info"
            />
            <MetricCard
              label="Max Unrealised Profit (MFE)"
              value={formatINR(s.max_unrealised_profit_inr)}
              sub={`+${s.mfe_pct}% · MAE -${s.mae_pct}%`}
              tone="bull"
            />
            <MetricCard
              label="First Exit Warning (IST)"
              value={s.time_of_first_exit_warning_ist || "NONE"}
              sub={s.first_exit_warning ? `${s.first_exit_warning.action} @ ₹${s.first_exit_warning.hypothetical_exit_price}` : "Held to close"}
              tone="warn"
            />
            <MetricCard
              label="Net P&L If Exited Early"
              value={formatINR(s.net_pnl_if_exited_at_first_warning_inr)}
              sub={`Profit Retained: ${s.profit_retained_pct !== null ? `${s.profit_retained_pct}%` : "N/A"}`}
              tone={Number(s.net_pnl_if_exited_at_first_warning_inr) >= 0 ? "bull" : "bear"}
            />
            <MetricCard
              label="Net P&L Original Hold"
              value={formatINR(s.net_pnl_of_original_hold_inr)}
              sub={`Protection Benefit: ${formatINR(s.net_benefit_of_protection_inr)}`}
              tone={Number(s.net_pnl_of_original_hold_inr) >= 0 ? "bull" : "bear"}
            />
            <MetricCard
              label="False / Missed Warnings"
              value={`${s.false_exit_warnings_count} / ${s.missed_reversal_warnings_count}`}
              sub="Post-hoc audit count"
              tone="neutral"
            />
          </div>

          {/* 4 Independent Scenarios Comparison (Phase 6 Reconciliation C) */}
          {replay?.scenarios && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
              {Object.values(replay.scenarios).map((sc: any) => {
                const active = replay.selected_scenario === sc.scenario_key;
                const netNum = Number(sc.realised_net_pnl_inr);
                return (
                  <button
                    key={sc.scenario_key}
                    type="button"
                    onClick={() => {
                      const next = { ...form, scenario: sc.scenario_key };
                      setForm(next);
                      runStudy(next);
                    }}
                    className={`text-left rounded-xl border p-3.5 transition ${
                      active
                        ? "border-sky-500 bg-sky-500/10"
                        : "border-slate-800 bg-slate-900/50 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="text-[11px] font-semibold text-slate-200">{sc.scenario_label}</span>
                      <StatusBadge label={sc.final_status} tone={sc.final_status === "CLOSED" ? "info" : "warn"} />
                    </div>
                    <div className={`font-mono text-lg font-bold ${netNum >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {formatINR(sc.realised_net_pnl_inr)}
                    </div>
                    <div className="mt-1 text-[10px] font-mono text-slate-400 space-y-0.5">
                      <div>Closed: {sc.closed_at_ist || "—"} IST · Fills: {sc.fills_count}</div>
                      <div>Charges: {formatINR(sc.total_charges_inr)} · Slip: {formatINR(sc.total_slippage_inr)}</div>
                      <div>Retained: {sc.profit_retained_pct !== null ? `${sc.profit_retained_pct}%` : "N/A"}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {/* Point-in-Time Candle-by-Candle Replay Table */}
          <Card className="overflow-x-auto">
            <div className="border-b border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-semibold">
                Candle-by-Candle Point-in-Time Replay ({replay.symbol}.NS · {replay.session_date} · {replay.interval} · {replay.selected_scenario})
              </span>
              <span className="text-[11px] font-mono text-slate-400">
                Slippage: {replay.slippage_definition} · Intervals: 1m={replay.provider_interval_coverage?.["1m"]} · 5m={replay.provider_interval_coverage?.["5m"]} · 15m={replay.provider_interval_coverage?.["15m"]} · 1d={replay.provider_interval_coverage?.["1d"]}
              </span>
            </div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Time (IST)</th>
                  <th className="px-3 py-2 text-right">Close / VWAP</th>
                  <th className="px-3 py-2 text-right">Rem Qty</th>
                  <th className="px-3 py-2 text-right">Trail SL</th>
                  <th className="px-3 py-2 text-right">Entry / Exit ML</th>
                  <th className="px-3 py-2 text-right">Net P&amp;L</th>
                  <th className="px-3 py-2">Position Action</th>
                  <th className="px-3 py-2">Point-in-Time Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {(replay.timeline || []).slice(0, 45).map((row: any) => (
                  <tr key={row.timestamp_ist} className={row.position_status === "CLOSED" ? "opacity-60" : row.recommended_action !== "HOLD" ? "bg-amber-500/5" : ""}>
                    <td className="px-3 py-2 font-mono font-bold">{row.hhmm_ist}</td>
                    <td className="px-3 py-2 text-right font-mono">{formatINR(row.close)} / {row.vwap ? formatINR(row.vwap) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono">{row.remaining_quantity ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-amber-400">{formatINR(row.trailing_stop)}</td>
                    <td className="px-3 py-2 text-right font-mono">
                      {row.entry_ml_prob !== null ? `${(row.entry_ml_prob * 100).toFixed(1)}%` : "—"} / {row.exit_ml_prob !== null ? `${(row.exit_ml_prob * 100).toFixed(1)}%` : "—"}
                    </td>
                    <td className={`px-3 py-2 text-right font-mono font-semibold ${Number(row.net_unrealised_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {formatINR(row.position_status === "CLOSED" ? row.realised_net_pnl : row.net_unrealised_pnl)}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge
                        label={row.recommended_action}
                        tone={
                          row.recommended_action === "CLOSED"
                            ? "neutral"
                            : row.recommended_action === "EXIT FULL POSITION" || row.recommended_action === "BUY TO COVER"
                            ? "bear"
                            : row.recommended_action.startsWith("BOOK")
                            ? "warn"
                            : row.recommended_action === "HOLD"
                            ? "bull"
                            : "info"
                        }
                      />
                    </td>
                    <td className="px-3 py-2 text-[11px] text-slate-400 max-w-sm truncate">{row.reasons?.[0]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}

      {/* Multi-Symbol Lab Dataset Verification Coverage */}
      {audit && (
        <Card className="p-4 space-y-3">
          <h2 className="text-sm font-semibold">Verified PostgreSQL Lab Dataset Coverage (11 NSE Equities + NIFTY 50)</h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs font-mono">
            {(audit.coverage || []).map((c: any) => (
              <div key={c.symbol} className="rounded border border-slate-800 p-2.5 bg-slate-50 dark:bg-[#0d121c]">
                <div className="font-bold text-sky-400">{c.symbol}</div>
                <div className="text-[10px] text-slate-500 mt-1">
                  5m: {c.intervals?.["5m"] ?? 0} · 15m: {c.intervals?.["15m"] ?? 0}
                </div>
                <div className="text-[10px] text-slate-500">
                  1m: {c.intervals?.["1m"] ?? 0} · 1d: {c.intervals?.["1d"] ?? 0}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
