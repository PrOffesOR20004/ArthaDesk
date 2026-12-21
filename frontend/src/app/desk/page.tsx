"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

export default function IntradayTradingDeskPage() {
  const { mode, version } = useDataMode();
  const [ranking, setRanking] = useState<any>(null);
  const [paperDash, setPaperDash] = useState<any>(null);
  const [trailMsg, setTrailMsg] = useState<string | null>(null);
  const [form, setForm] = useState({
    symbol: "RELIANCE",
    direction: "BUY",
    strategy_code: "orb_breakout_v1",
    product: "INTRADAY",
    entry_price: "1300",
    stop_loss: "1290",
    stop_method: "Opening Range Midpoint",
    target_1: "1315",
    target_2: "1330",
    override_capital: "100000",
    override_max_risk_amount: "1000",
  });
  const [plan, setPlan] = useState<any>(null);
  const [paperMsg, setPaperMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const tradePlanFormRef = useRef<HTMLDivElement | null>(null);

  const loadCommandCentre = async () => {
    try {
      const [rk, pd] = await Promise.all([
        apiFetch(`/api/v1/strategies/ranking?mode=${mode}&interval=5m`),
        apiFetch(`/api/v1/paper/dashboard?mode=${mode}`),
      ]);
      setRanking(rk);
      setPaperDash(pd);
    } catch {
      // Handled gracefully
    }
  };

  useEffect(() => {
    loadCommandCentre();
  }, [mode, version]);

  const loadCandidateIntoForm = (cand: any, dir: "BUY" | "SELL") => {
    const px = Number(cand.reference_price || 0);
    if (!px) return;
    const hit = dir === "BUY" ? cand.long_strategy_hits?.[0] : cand.short_strategy_hits?.[0];
    const sl = hit?.stop_loss || cand.stop_loss || Number((px * (dir === "BUY" ? 0.992 : 1.008)).toFixed(2));
    const t2 = hit?.target_2 || cand.target_zones?.[1] || Number((px * (dir === "BUY" ? 1.016 : 0.984)).toFixed(2));
    const t1 = cand.target_zones?.[0] || Number(((px + Number(t2)) / 2).toFixed(2));
    setForm((prev) => ({
      ...prev,
      symbol: cand.symbol,
      direction: dir,
      strategy_code: hit?.strategy || (dir === "BUY" ? "orb_breakout_v1" : "orb_breakdown_short_v1"),
      entry_price: String(px),
      stop_loss: String(sl),
      target_1: String(t1),
      target_2: String(t2),
    }));
    tradePlanFormRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const evaluate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setPaperMsg(null);
    try {
      const res = await apiFetch("/api/v1/strategies/trade-plan/evaluate", {
        method: "POST",
        body: JSON.stringify({
          symbol: form.symbol,
          direction: form.direction,
          strategy_code: form.strategy_code,
          product: form.product,
          entry_price: Number(form.entry_price),
          stop_loss: Number(form.stop_loss),
          stop_method: form.stop_method,
          target_1: Number(form.target_1),
          target_2: Number(form.target_2),
          override_capital: form.override_capital ? Number(form.override_capital) : null,
          override_max_risk_amount: form.override_max_risk_amount ? Number(form.override_max_risk_amount) : null,
        }),
      });
      setPlan(res);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const sendToPaper = async () => {
    if (!plan || !plan.approved || plan.suggested_quantity < 1) return;
    const res = await apiFetch("/api/v1/paper/orders", {
      method: "POST",
      body: JSON.stringify({
        trading_symbol: plan.symbol,
        side: plan.direction,
        order_type: "MARKET",
        product: plan.product,
        quantity: plan.suggested_quantity,
        observed_price: Number(plan.entry_price),
        stop_loss: Number(plan.stop_loss),
        target_price: Number(plan.target_2 || plan.target_1),
        strategy_code: plan.strategy_code,
        price_mode: mode,
      }),
    });
    setPaperMsg(`PAPER ${res.order_action || plan.direction} #${res.order_id} (${res.status}) — Virtual simulation only.`);
    await loadCommandCentre();
  };

  const runTrailingCheck = async (positionId: number) => {
    setTrailMsg(null);
    try {
      const res = await apiFetch(`/api/v1/paper/positions/${positionId}/evaluate-trailing-exit`, {
        method: "POST",
        body: JSON.stringify({ mode, auto_execute_exit: false }),
      });
      const td = res.trailing_decision;
      setTrailMsg(
        `${res.symbol} (${res.side}): ${td.action} · Trail SL ₹${td.new_stop_loss} (${td.stop_ratcheted ? "RATCHETED" : "HELD"}) · MAE ${td.mae_pct}% / MFE ${td.mfe_pct}% — ${td.reason}`
      );
      await loadCommandCentre();
    } catch (e: any) {
      setTrailMsg(`Trailing check error: ${e.message}`);
    }
  };

  const squareOffAllIntraday = async () => {
    if (!window.confirm("Square off all open INTRADAY paper positions ahead of the 15:20 IST cutoff?")) return;
    const res = await apiFetch("/api/v1/paper/square-off-intraday", {
      method: "POST",
      body: JSON.stringify({ mode, only_shorts: false }),
    });
    setTrailMsg(`Intraday square-off completed: ${res.squared_off_count} position(s) closed.`);
    await loadCommandCentre();
  };

  const cov = ranking?.coverage;
  const rks = ranking?.rankings;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Intraday Intelligence Command Centre &amp; Risk Veto</h1>
          <p className="text-xs text-slate-500">
            6-Bucket Whole-Market Ranking with calibrated ML probabilities, coverage transparency, monotonic trailing stop supervision, and non-overridable Central Risk Veto.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DataSourceBadge classification={ranking?.data_mode_info?.badge || "DEMO"} />
          <StatusBadge label={`REGIME: ${ranking?.current_regime || "UNCERTAIN"}`} tone="info" />
          <Link href="/pre-market" className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-500 hover:bg-amber-500/20">
            Pre-Market →
          </Link>
          <Link href="/position-protection" className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-[11px] font-semibold text-sky-400 hover:bg-sky-500/20">
            Position Protection →
          </Link>
        </div>
      </div>

      <DomainBanner
        domain="PAPER_SIMULATED"
        message="Live order placement on Groww is strictly disabled (LIVE_ORDER_EXECUTION_ENABLED=false). DEMO_FEED predictions are strictly non-actionable for live orders; approved plans simulate in Paper Trading only."
      />

      {cov?.coverage_warning && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-300">
          <strong>Coverage Disclosure:</strong> {cov.coverage_warning}
        </div>
      )}

      {/* 6-Bucket Whole-Market Summary */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <MetricCard
          label="Universe Scanned"
          value={cov ? `${cov.stocks_scanned}/${cov.universe_total}` : "—"}
          sub={cov ? `${cov.data_coverage_pct}% valid · ${cov.missing_instruments_count} missing` : "Loading"}
          tone="info"
        />
        <MetricCard label="Best BUY Candidates" value={String(rks?.best_buy_candidates?.length ?? 0)} sub="BUY_OPEN_LONG" tone="bull" />
        <MetricCard label="Best SHORT Candidates" value={String(rks?.best_short_candidates?.length ?? 0)} sub="SEBI intraday eligible" tone="bear" />
        <MetricCard label="Watchlist / No-Trade" value={`${rks?.watchlist?.length ?? 0} / ${rks?.no_trade_candidates?.length ?? 0}`} sub="Awaiting confirmation" tone="neutral" />
        <MetricCard label="Avoid / Holdings Review" value={`${rks?.avoid_today?.length ?? 0} / ${rks?.existing_holdings_action_required?.length ?? 0}`} sub="Missing never in Avoid" tone="warn" />
        <MetricCard
          label="Open Paper Positions"
          value={String(paperDash?.positions?.length ?? 0)}
          sub={`Unrealised: ${formatINR(paperDash?.account?.unrealised_pnl)}`}
          tone={Number(paperDash?.account?.unrealised_pnl || 0) >= 0 ? "bull" : "bear"}
        />
      </div>

      {/* Best BUY & Best SHORT Candidates Side-by-Side with ML Entry Probability */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-emerald-500">1. BEST BUY CANDIDATES (BUY_OPEN_LONG)</h2>
            <span className="text-[10px] font-mono text-slate-500">Updated: {ranking?.last_update_time ? formatIST(ranking.last_update_time) : "—"}</span>
          </div>
          <div className="space-y-2 text-xs max-h-64 overflow-y-auto">
            {(rks?.best_buy_candidates || []).slice(0, 6).map((c: any) => (
              <div key={c.symbol} className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 flex items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Link href={`/stock/${c.symbol}`} className="font-mono font-bold text-sky-500 hover:underline">{c.symbol}</Link>
                    <span className="font-mono">{formatINR(c.reference_price)}</span>
                    <StatusBadge label={`Score ${c.composite_score}`} tone="bull" />
                    {c.ml_long_probability !== null && c.ml_long_probability !== undefined && (
                      <StatusBadge label={`ML ${(c.ml_long_probability * 100).toFixed(1)}%`} tone="info" />
                    )}
                    <StatusBadge label={c.ml_approval_status || "MODEL NOT VALIDATED"} tone={c.ml_approval_status === "OUT-OF-SAMPLE VALIDATED" ? "bull" : "warn"} />
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {c.long_strategy_hits?.length
                      ? `Strategies: ${c.long_strategy_hits.map((h: any) => `${h.strategy} (${h.state})`).join(", ")}`
                      : c.supporting_reasons?.[0] || "Constructive multi-factor alignment"}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => loadCandidateIntoForm(c, "BUY")}
                  className="shrink-0 rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-1 text-[10px] font-semibold text-emerald-400 hover:bg-emerald-500/20"
                >
                  Load Plan
                </button>
              </div>
            ))}
            {!(rks?.best_buy_candidates || []).length && (
              <p className="text-slate-500 py-4 text-center">No qualified BUY candidates right now (strict quality &amp; regime gates active).</p>
            )}
          </div>
        </Card>

        <Card className="p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-rose-500">2. BEST SHORT CANDIDATES (OPEN_SHORT — Intraday Only)</h2>
            <span className="text-[10px] font-mono text-slate-500">No overnight naked shorts</span>
          </div>
          <div className="space-y-2 text-xs max-h-64 overflow-y-auto">
            {(rks?.best_short_candidates || []).slice(0, 6).map((c: any) => (
              <div key={c.symbol} className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 flex items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Link href={`/stock/${c.symbol}`} className="font-mono font-bold text-sky-500 hover:underline">{c.symbol}</Link>
                    <span className="font-mono">{formatINR(c.reference_price)}</span>
                    <StatusBadge label={`Score ${c.composite_score}`} tone="bear" />
                    {c.ml_short_probability !== null && c.ml_short_probability !== undefined && (
                      <StatusBadge label={`ML ${(c.ml_short_probability * 100).toFixed(1)}%`} tone="info" />
                    )}
                    <StatusBadge label={c.ml_approval_status || "MODEL NOT VALIDATED"} tone={c.ml_approval_status === "OUT-OF-SAMPLE VALIDATED" ? "bull" : "warn"} />
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {c.short_strategy_hits?.length
                      ? `Strategies: ${c.short_strategy_hits.map((h: any) => `${h.strategy} (${h.state})`).join(", ")}`
                      : c.contradicting_reasons?.[0] || "Bearish structure & SEBI intraday short eligible"}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => loadCandidateIntoForm(c, "SELL")}
                  className="shrink-0 rounded border border-rose-500/40 bg-rose-500/10 px-2 py-1 text-[10px] font-semibold text-rose-400 hover:bg-rose-500/20"
                >
                  Load Short
                </button>
              </div>
            ))}
            {!(rks?.best_short_candidates || []).length && (
              <p className="text-slate-500 py-4 text-center">No qualified intraday short candidates right now.</p>
            )}
          </div>
        </Card>
      </div>

      {/* Live Open Paper Positions & Monotonic Trailing Stop Supervision */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">Open Paper Positions — Monotonic Trailing Exit &amp; 15:10 IST Cutoff</h2>
            <p className="text-[11px] text-slate-500">
              Stops only tighten in favour of the trade (never widened). Intraday shorts must be covered before Groww&apos;s 15:20 IST square-off.
            </p>
          </div>
          {(paperDash?.positions?.length || 0) > 0 && (
            <button
              type="button"
              onClick={squareOffAllIntraday}
              className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-semibold text-amber-400 hover:bg-amber-500/20"
            >
              Square Off All Intraday (Pre-15:20 IST)
            </button>
          )}
        </div>
        {trailMsg && (
          <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 px-3 py-2 text-xs font-mono text-sky-300">
            {trailMsg}
          </div>
        )}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 font-mono text-[11px] uppercase text-slate-500">
              <tr>
                <th className="py-2 pr-3">Symbol</th>
                <th className="py-2 pr-3">Side / Exit Action</th>
                <th className="py-2 pr-3 text-right">Qty</th>
                <th className="py-2 pr-3 text-right">Entry / LTP</th>
                <th className="py-2 pr-3 text-right">Protective SL / Target</th>
                <th className="py-2 pr-3 text-right">Unrealised</th>
                <th className="py-2">Trailing Check</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(paperDash?.positions || []).map((p: any) => (
                <tr key={p.id}>
                  <td className="py-2 pr-3 font-mono font-bold">{p.trading_symbol}</td>
                  <td className="py-2 pr-3">
                    <StatusBadge label={p.side} tone={p.side === "LONG" ? "bull" : "bear"} />{" "}
                    <span className="font-mono text-[10px] text-slate-400">{p.close_action}</span>
                  </td>
                  <td className="py-2 pr-3 text-right font-mono">{p.quantity}</td>
                  <td className="py-2 pr-3 text-right font-mono">{formatINR(p.average_entry_price)} / {formatINR(p.last_observed_price)}</td>
                  <td className="py-2 pr-3 text-right font-mono">{formatINR(p.stop_loss)} / {formatINR(p.target_price)}</td>
                  <td className={`py-2 pr-3 text-right font-mono font-semibold ${Number(p.unrealised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {formatINR(p.unrealised_pnl)}
                  </td>
                  <td className="py-2">
                    <button
                      type="button"
                      onClick={() => runTrailingCheck(p.id)}
                      className="rounded border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-semibold text-sky-400 hover:bg-sky-500/20"
                    >
                      Evaluate Trail Stop
                    </button>
                  </td>
                </tr>
              ))}
              {!(paperDash?.positions || []).length && (
                <tr>
                  <td colSpan={7} className="py-4 text-center text-slate-500">No open paper positions. Load a candidate above or evaluate a Trade Plan below.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Central Risk Veto & Position Size Calculator */}
      <div ref={tradePlanFormRef} id="trade-plan-form" className="grid grid-cols-1 lg:grid-cols-2 gap-5 scroll-mt-20">
        <Card className="p-4">
          <h2 className="text-sm font-semibold mb-3">Trade Plan &amp; Position Size Inputs</h2>
          <form onSubmit={evaluate} className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">NSE Symbol</label>
              <input value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value.toUpperCase() })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Direction</label>
              <select value={form.direction} onChange={(e) => setForm({ ...form, direction: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                <option value="BUY">BUY (BUY_OPEN_LONG)</option>
                <option value="SELL">SELL (OPEN_SHORT / SELL_EXISTING_HOLDING)</option>
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Entry Price (₹)</label>
              <input type="number" step="0.05" value={form.entry_price} onChange={(e) => setForm({ ...form, entry_price: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Stop-Loss (₹)</label>
              <input type="number" step="0.05" value={form.stop_loss} onChange={(e) => setForm({ ...form, stop_loss: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Target 1 (₹)</label>
              <input type="number" step="0.05" value={form.target_1} onChange={(e) => setForm({ ...form, target_1: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Target 2 (₹)</label>
              <input type="number" step="0.05" value={form.target_2} onChange={(e) => setForm({ ...form, target_2: e.target.value })} className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Capital Override (₹, optional)</label>
              <input type="number" value={form.override_capital} onChange={(e) => setForm({ ...form, override_capital: e.target.value })} placeholder="Uses Settings if blank" className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Max Risk / Trade (₹)</label>
              <input type="number" value={form.override_max_risk_amount} onChange={(e) => setForm({ ...form, override_max_risk_amount: e.target.value })} placeholder="Uses Settings if blank" className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div className="col-span-2 pt-2 flex items-center gap-2">
              <button type="submit" className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500">
                Evaluate Risk Veto &amp; Position Size
              </button>
              {err && <span className="text-rose-400">{err}</span>}
            </div>
          </form>
        </Card>

        <Card className="p-4 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Central Risk Veto Decision</h2>
            {plan && <StatusBadge label={plan.approved ? "RISK APPROVED" : "VETOED BY RISK ENGINE"} tone={plan.approved ? "bull" : "bear"} />}
          </div>
          {!plan ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              Submit entry, stop, and target parameters to compute exact quantity, realistic Groww/NSE statutory charges, and net Risk:Reward.
            </p>
          ) : (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs font-mono">
                <div className="rounded-lg bg-slate-100 dark:bg-[#131a27] p-2.5">
                  <div className="text-[10px] text-slate-500">SUGGESTED QTY</div>
                  <div className="text-base font-bold mt-0.5">{plan.suggested_quantity} shares</div>
                </div>
                <div className="rounded-lg bg-slate-100 dark:bg-[#131a27] p-2.5">
                  <div className="text-[10px] text-slate-500">GROSS / NET R:R</div>
                  <div className="text-base font-bold mt-0.5">
                    1:{plan.gross_rr ?? "—"} / <span className={(plan.net_rr || 0) >= 2 ? "text-emerald-400" : "text-rose-400"}>1:{plan.net_rr ?? "—"}</span>
                  </div>
                </div>
                <div className="rounded-lg bg-slate-100 dark:bg-[#131a27] p-2.5">
                  <div className="text-[10px] text-slate-500">MAX PLANNED LOSS</div>
                  <div className="text-base font-bold text-rose-400 mt-0.5">{formatINR(plan.max_planned_loss)}</div>
                </div>
                <div className="rounded-lg bg-slate-100 dark:bg-[#131a27] p-2.5">
                  <div className="text-[10px] text-slate-500">CAPITAL ALLOCATION</div>
                  <div className="font-semibold mt-0.5">{formatINR(plan.capital_allocation)}</div>
                </div>
                <div className="rounded-lg bg-slate-100 dark:bg-[#131a27] p-2.5">
                  <div className="text-[10px] text-slate-500">EST. GROWW + STATUTORY</div>
                  <div className="font-semibold mt-0.5">{formatINR(plan.estimated_charges)}</div>
                </div>
                <div className="rounded-lg bg-slate-100 dark:bg-[#131a27] p-2.5">
                  <div className="text-[10px] text-slate-500">EST. SLIPPAGE</div>
                  <div className="font-semibold mt-0.5">{formatINR(plan.estimated_slippage)}</div>
                </div>
              </div>
              <div className="space-y-1.5 text-xs">
                <div className="font-mono text-[10px] uppercase text-slate-500">Gate-by-Gate Audit</div>
                {plan.checks.map((c: any) => (
                  <div key={c.check} className="flex items-start justify-between gap-2 rounded border border-slate-800/70 px-2.5 py-1.5">
                    <span className="font-mono text-[11px]">{c.check}</span>
                    <span className={c.passed ? "text-emerald-400 text-right" : "text-rose-400 text-right"}>{c.detail}</span>
                  </div>
                ))}
              </div>
              {plan.approved && (
                <div className="pt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800">
                  <button type="button" onClick={sendToPaper} className="rounded-lg bg-amber-600 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-500">
                    Simulate in Paper Account (Virtual)
                  </button>
                  {paperMsg && <span className="text-xs font-mono text-amber-400">{paperMsg}</span>}
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
