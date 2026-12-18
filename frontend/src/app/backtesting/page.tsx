"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { Card, DomainBanner, StatusBadge } from "@/components/ui";

const LONG_STRATEGIES = [
  { code: "orb_breakout_v1", label: "orb_breakout_v1 — 15m ORB Breakout (Long)" },
  { code: "orb_retest_v1", label: "orb_retest_v1 — ORB Retest (Long)" },
  { code: "vwap_pullback_v1", label: "vwap_pullback_v1 — VWAP Pullback (Long)" },
  { code: "ema_trend_v1", label: "ema_trend_v1 — EMA 9/21 Trend (Long)" },
  { code: "volume_breakout_v1", label: "volume_breakout_v1 — Volume Breakout (Long)" },
  { code: "pdh_breakout_long_v1", label: "pdh_breakout_long_v1 — Previous-Day High Breakout" },
  { code: "gap_and_go_long_v1", label: "gap_and_go_long_v1 — Gap and Go (Long)" },
  { code: "support_bounce_long_v1", label: "support_bounce_long_v1 — Support Bounce (Long)" },
  { code: "momentum_continuation_long_v1", label: "momentum_continuation_long_v1 — Momentum Continuation" },
  { code: "opening_gap_reversal_long_v1", label: "opening_gap_reversal_long_v1 — Opening Gap Reversal" },
];

const SHORT_STRATEGIES = [
  { code: "orb_breakdown_short_v1", label: "orb_breakdown_short_v1 — 15m ORB Breakdown (Short)" },
  { code: "bearish_orb_retest_short_v1", label: "bearish_orb_retest_short_v1 — Bearish ORB Retest (Short)" },
  { code: "vwap_rejection_short_v1", label: "vwap_rejection_short_v1 — VWAP Rejection (Short)" },
  { code: "ema_bearish_trend_short_v1", label: "ema_bearish_trend_short_v1 — EMA 9/21 Bearish Trend" },
  { code: "pdl_breakdown_short_v1", label: "pdl_breakdown_short_v1 — Previous-Day Low Breakdown" },
  { code: "support_breakdown_short_v1", label: "support_breakdown_short_v1 — Support Breakdown (Short)" },
  { code: "lh_ll_continuation_short_v1", label: "lh_ll_continuation_short_v1 — Lower-High / Lower-Low" },
  { code: "momentum_breakdown_short_v1", label: "momentum_breakdown_short_v1 — Momentum Breakdown" },
  { code: "gap_down_continuation_short_v1", label: "gap_down_continuation_short_v1 — Gap-Down Continuation" },
  { code: "failed_bullish_breakout_short_v1", label: "failed_bullish_breakout_short_v1 — Failed Bullish Breakout" },
];

export default function BacktestingLabPage() {
  const [history, setHistory] = useState<any[]>([]);
  const [running, setRunning] = useState(false);
  const [latest, setLatest] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "ORB 15m 60-Day Quantitative Validation",
    strategy_code: "orb_breakout_v1",
    symbols: "SIEMENS,RELIANCE,TCS,HDFCBANK,INFY,SBIN,ICICIBANK,BHARTIARTL,LT,AXISBANK,ITC",
    start_date: "2026-09-25",
    end_date: "2026-12-18",
    interval: "5m",
    starting_capital: "100000",
    risk_per_trade_pct: "1.0",
    slippage_bps: "5.0",
    use_trailing_exit: true,
  });

  const load = async () => {
    try {
      const rows = await apiFetch<any[]>("/api/v1/research/backtests");
      setHistory(rows);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const runBt = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setRunning(true);
    try {
      const res = await apiFetch("/api/v1/research/backtests/run", {
        method: "POST",
        body: JSON.stringify({
          name: form.name,
          strategy_code: form.strategy_code,
          symbols: form.symbols.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean),
          start_date: form.start_date,
          end_date: form.end_date,
          interval: form.interval,
          starting_capital: Number(form.starting_capital),
          risk_per_trade_pct: Number(form.risk_per_trade_pct),
          slippage_bps: Number(form.slippage_bps),
          use_trailing_exit: form.use_trailing_exit,
        }),
      });
      setLatest(res);
      await load();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Backtesting &amp; Quantitative Validation Lab (20 Strategies)</h1>
        <p className="text-xs text-slate-500">
          Leakage-safe historical testing across 10 Long &amp; 10 Independent Short strategies with Indian statutory charges, monotonic trailing stops, MAE/MFE exit efficiency, benchmarks, and chronological Train / Validation / Out-Of-Sample splits.
        </p>
      </div>

      <DomainBanner
        domain="HISTORICAL_BACKTEST"
        message="Uses ONLY stored genuine historical candles (pre-open <09:15 bars strictly excluded). Never shuffles time-series candles or fabricates missing history."
      />

      <Card className="p-4">
        <h2 className="text-sm font-semibold mb-3">Configure Immutable Backtest Run</h2>
        <form onSubmit={runBt} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Experiment Name</label>
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Strategy Module (20 Available)</label>
            <select value={form.strategy_code} onChange={(e) => setForm({ ...form, strategy_code: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
              <optgroup label="10 Long Strategies (BUY_OPEN_LONG)">
                {LONG_STRATEGIES.map((s) => (
                  <option key={s.code} value={s.code}>{s.label}</option>
                ))}
              </optgroup>
              <optgroup label="10 Dedicated Short Strategies (OPEN_SHORT)">
                {SHORT_STRATEGIES.map((s) => (
                  <option key={s.code} value={s.code}>{s.label}</option>
                ))}
              </optgroup>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Start Date</label>
            <input type="date" value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">End Date</label>
            <input type="date" value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Symbols (comma-separated NSE)</label>
            <input value={form.symbols} onChange={(e) => setForm({ ...form, symbols: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Capital (₹) / Risk %</label>
            <div className="flex gap-2">
              <input type="number" value={form.starting_capital} onChange={(e) => setForm({ ...form, starting_capital: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono" />
              <input type="number" step="0.1" value={form.risk_per_trade_pct} onChange={(e) => setForm({ ...form, risk_per_trade_pct: e.target.value })} className="w-20 rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1.5 font-mono" />
            </div>
          </div>
          <div className="flex flex-col justify-end gap-2">
            <label className="flex items-center gap-2 text-[11px] font-mono cursor-pointer">
              <input type="checkbox" checked={form.use_trailing_exit} onChange={(e) => setForm({ ...form, use_trailing_exit: e.target.checked })} className="rounded border-slate-600" />
              Enable Monotonic Trailing Exit
            </label>
            <button type="submit" disabled={running} className="w-full rounded-lg bg-violet-600 py-2 font-semibold text-white hover:bg-violet-500 disabled:opacity-50">
              {running ? "Running Backtest..." : "Run Historical Backtest"}
            </button>
          </div>
        </form>
        {err && <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-400">{err}</div>}
      </Card>

      {latest && (
        <Card className="p-4 border-violet-500/40 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold">Latest Run: {latest.name} (#{latest.result_id})</h2>
              <p className="text-slate-400 mt-0.5">{latest.notes}</p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <StatusBadge label={`APPROVAL: ${latest.approval_status || "RESEARCH ONLY"}`} tone={latest.approval_status === "OUT-OF-SAMPLE TESTED" ? "bull" : "warn"} />
              <StatusBadge label={`Provider: ${latest.data_provider}`} tone="violet" />
              <StatusBadge label={latest.use_trailing_exit ? "TRAILING EXIT ON" : "FIXED SL/T2"} tone="info" />
            </div>
          </div>

          {latest.sample_size_warning && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-amber-300">
              <strong>Sample-Size Uncertainty:</strong> {latest.sample_size_warning}
            </div>
          )}

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 font-mono">
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">TRADES</div>
              <div className="font-bold">{latest.total_trades}</div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">WIN / FPR</div>
              <div className="font-bold">{latest.win_rate ?? "—"}% / {latest.false_positive_rate_pct ?? "—"}%</div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">GROSS / CHG</div>
              <div>{formatINR(latest.gross_pnl)} / <span className="text-amber-400">{formatINR(latest.total_charges)}</span></div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">NET P&amp;L</div>
              <div className={`font-bold ${Number(latest.net_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>{formatINR(latest.net_pnl)}</div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">EXP / PF</div>
              <div>{formatINR(latest.expectancy)} / {latest.profit_factor ?? "—"}</div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">MAX DD / R</div>
              <div className="text-rose-400">{formatINR(latest.max_drawdown)} · {latest.avg_r_multiple ?? "—"}R</div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">MAE / MFE</div>
              <div>{latest.avg_mae_pct ?? "—"}% / {latest.avg_mfe_pct ?? "—"}%</div>
            </div>
            <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
              <div className="text-[10px] text-slate-500">EXIT EFF</div>
              <div className="font-bold text-sky-400">{latest.avg_exit_efficiency_pct !== null && latest.avg_exit_efficiency_pct !== undefined ? `${latest.avg_exit_efficiency_pct}%` : "—"}</div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <div className="rounded-lg border border-slate-800 p-3 space-y-2">
              <div className="font-mono text-[10px] uppercase text-slate-500">Chronological Walk-Forward Splits (60% Train / 20% Validation / 20% Untouched OOS)</div>
              <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                {(["train", "validation", "out_of_sample"] as const).map((k) => {
                  const sp = latest.walk_forward_splits?.[k];
                  return (
                    <div key={k} className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="uppercase text-[10px] text-slate-400">{k.replace(/_/g, " ")}</div>
                      <div className="mt-1">Trades: {sp?.total_trades ?? 0}</div>
                      <div>Win: {sp?.win_rate ?? "—"}%</div>
                      <div className={Number(sp?.net_pnl || 0) >= 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                        Net: {formatINR(sp?.net_pnl ?? 0)}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 p-3 space-y-2">
              <div className="font-mono text-[10px] uppercase text-slate-500">Benchmark Comparisons</div>
              <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                  <div className="text-[10px] text-slate-400">BUY &amp; HOLD</div>
                  <div className="mt-1 font-bold">{latest.benchmarks?.buy_and_hold_equal_weight_return_pct ?? "—"}%</div>
                </div>
                <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                  <div className="text-[10px] text-slate-400">NIFTY 50</div>
                  <div className="mt-1 font-bold">{latest.benchmarks?.nifty_50_return_pct ?? "—"}%</div>
                </div>
                <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                  <div className="text-[10px] text-slate-400">NO-TRADE</div>
                  <div className="mt-1 font-bold">₹0.00 (0.0%)</div>
                </div>
              </div>
            </div>
          </div>
        </Card>
      )}

      <Card className="overflow-x-auto">
        <div className="border-b border-slate-800 px-4 py-3 text-sm font-semibold">Immutable Backtest Archive ({history.length})</div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Run</th>
              <th className="px-4 py-2.5">Strategy</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5 text-right">Trades</th>
              <th className="px-4 py-2.5 text-right">Win %</th>
              <th className="px-4 py-2.5 text-right">MAE / MFE</th>
              <th className="px-4 py-2.5 text-right">Gross P&amp;L</th>
              <th className="px-4 py-2.5 text-right">Net P&amp;L</th>
              <th className="px-4 py-2.5">Run At</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {history.map((h) => (
              <tr key={h.result_id}>
                <td className="px-4 py-2.5 font-medium">{h.name}</td>
                <td className="px-4 py-2.5 font-mono text-[11px]">{h.strategy_code}</td>
                <td className="px-4 py-2.5">
                  <StatusBadge label={h.approval_status || "BACKTESTED"} tone={h.approval_status === "OUT-OF-SAMPLE TESTED" ? "bull" : "warn"} />
                </td>
                <td className="px-4 py-2.5 text-right font-mono">{h.total_trades}</td>
                <td className="px-4 py-2.5 text-right font-mono">{h.win_rate !== null ? `${h.win_rate}%` : "—"}</td>
                <td className="px-4 py-2.5 text-right font-mono text-[11px]">
                  {h.avg_mae_pct !== null && h.avg_mae_pct !== undefined ? `${h.avg_mae_pct}% / ${h.avg_mfe_pct}%` : "—"}
                </td>
                <td className="px-4 py-2.5 text-right font-mono">{formatINR(h.gross_pnl)}</td>
                <td className={`px-4 py-2.5 text-right font-mono font-bold ${Number(h.net_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>{formatINR(h.net_pnl)}</td>
                <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">{formatIST(h.run_at)}</td>
              </tr>
            ))}
            {history.length === 0 && (
              <tr>
                <td colSpan={9} className="px-4 py-8 text-center text-slate-500">No immutable backtests recorded yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
