"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

const actionTone = (act: string): "bull" | "bear" | "warn" | "info" | "neutral" => {
  if (act === "EXIT FULL POSITION" || act === "BUY TO COVER") return "bear";
  if (act === "BOOK 50%" || act === "BOOK 25%") return "warn";
  if (act === "TRAIL STOP" || act === "MOVE STOP TO BREAKEVEN") return "info";
  if (act === "HOLD") return "bull";
  return "neutral";
};

export default function PositionProtectionCentrePage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    try {
      const res = await apiFetch(`/api/v1/ml/position-protection?mode=${mode}`);
      setData(res);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    load();
  }, [mode, version]);

  const applyTrailingStop = async (posId: number) => {
    setMsg(null);
    setErr(null);
    try {
      const res = await apiFetch(`/api/v1/paper/positions/${posId}/evaluate-trailing-exit`, {
        method: "POST",
        body: JSON.stringify({ mode, auto_execute_exit: false }),
      });
      setMsg(
        `Applied Monotonic Trail on ${res.symbol}: SL ₹${res.trailing_decision.new_stop_loss} (${
          res.trailing_decision.stop_ratcheted ? "RATCHETED" : "HELD"
        }) — ${res.trailing_decision.reason}`
      );
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const closePositionManual = async (p: any) => {
    if (!window.confirm(`Confirm simulated ${p.close_action_code} of ${p.quantity} ${p.symbol} @ ~₹${p.current_reference_price}?`)) return;
    setMsg(null);
    setErr(null);
    try {
      const res = await apiFetch("/api/v1/paper/orders", {
        method: "POST",
        body: JSON.stringify({
          trading_symbol: p.symbol,
          product: p.product,
          side: p.side === "LONG" ? "SELL" : "BUY",
          order_type: "MARKET",
          quantity: p.quantity,
          observed_price: Number(p.current_reference_price),
          price_mode: mode,
        }),
      });
      setMsg(`Paper ${res.order_action} #${res.order_id} (${res.status}) executed in simulator.`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const positions: any[] = data?.positions || [];
  const totalNet = positions.reduce((acc, p) => acc + Number(p.net_unrealised_pnl || 0), 0);
  const totalCharges = positions.reduce((acc, p) => acc + Number(p.estimated_charges || 0), 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Position Protection &amp; Profit-Retention Centre</h1>
          <p className="text-xs text-slate-500">
            Real-time open paper position supervisor combining Decimal net P&amp;L, MFE/MAE profit retention, strictly monotonic trailing stops, and Model 2 calibrated reversal risk.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : "DEMO"} />
          <Link href="/paper-trading" className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-semibold text-amber-400 hover:bg-amber-500/20">
            Open Paper Ticket →
          </Link>
        </div>
      </div>

      <DomainBanner
        domain="PAPER_SIMULATED"
        message="Protective stops NEVER widen (LONG stops only move up; SHORT stops only move down). Manual confirmation is required for every paper exit; live Groww execution is permanently disabled."
      />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <MetricCard label="Open Paper Positions" value={String(positions.length)} tone="info" />
        <MetricCard label="Total Net Unrealised P&L" value={formatINR(totalNet)} tone={totalNet >= 0 ? "bull" : "bear"} />
        <MetricCard label="Est. Roundtrip Charges" value={formatINR(totalCharges)} tone="warn" />
        <MetricCard label="Last Evaluated" value={data?.evaluated_at_ist ? formatIST(data.evaluated_at_ist) : "—"} />
      </div>

      {msg && <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-xs font-mono text-sky-300">{msg}</div>}
      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      <div className="space-y-4">
        {positions.map((p) => (
          <Card key={p.position_id} className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div className="flex flex-wrap items-center gap-2">
                <Link href={`/stock/${p.symbol}`} className="font-mono text-base font-bold text-sky-400 hover:underline">
                  {p.symbol}
                </Link>
                <StatusBadge label={`${p.side} · ${p.quantity} qty (${p.product})`} tone={p.side === "LONG" ? "bull" : "bear"} />
                <StatusBadge label={`ACTION: ${p.recommended_action}`} tone={actionTone(p.recommended_action)} />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => applyTrailingStop(p.position_id)}
                  className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-xs font-semibold text-sky-400 hover:bg-sky-500/20"
                >
                  Apply Monotonic Trail
                </button>
                <button
                  type="button"
                  onClick={() => closePositionManual(p)}
                  className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 text-xs font-semibold text-rose-400 hover:bg-rose-500/20"
                >
                  {p.side === "LONG" ? "Exit Full Position" : "Buy to Cover"}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-xs font-mono">
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">ENTRY / LTP</div>
                <div>{formatINR(p.average_entry_price)} / {formatINR(p.current_reference_price)}</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">GROSS / NET P&amp;L</div>
                <div className={Number(p.net_unrealised_pnl) >= 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                  {formatINR(p.gross_unrealised_pnl)} / {formatINR(p.net_unrealised_pnl)}
                </div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">EST. CHARGES</div>
                <div className="text-amber-400">{formatINR(p.estimated_charges)}</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">MFE / MAE</div>
                <div>+{p.mfe_pct}% / -{p.mae_pct}%</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">PROFIT RETAINED</div>
                <div className="font-bold text-sky-400">{p.profit_retained_pct !== null ? `${p.profit_retained_pct}%` : "N/A"}</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">CURRENT / TRAIL SL</div>
                <div>{formatINR(p.current_stop_loss)} → <span className="text-amber-400">{formatINR(p.trailing_stop)}</span></div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">REM RISK / REWARD</div>
                <div>{formatINR(p.remaining_risk)} / {p.remaining_reward ? formatINR(p.remaining_reward) : "—"}</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">ML EXIT RISK</div>
                <div className={p.exit_probability && p.exit_probability >= 0.58 ? "text-rose-400 font-bold" : "text-emerald-400 font-bold"}>
                  {p.exit_probability !== null ? `${(p.exit_probability * 100).toFixed(1)}%` : "N/A"}
                </div>
              </div>
            </div>

            <div className="space-y-1 text-xs text-slate-300">
              {(p.reasons || []).map((r: string, idx: number) => (
                <div key={idx}>• {r}</div>
              ))}
              {p.ml_exit_prediction?.uncertainty_warning && (
                <div className="text-[11px] font-mono text-amber-400">ML Note: {p.ml_exit_prediction.uncertainty_warning}</div>
              )}
              <div className="text-[10px] font-mono text-slate-500">
                Source: {p.price_source} · Obs: {p.observation_timestamp ? formatIST(p.observation_timestamp) : "—"} · {p.disclaimer}
              </div>
            </div>
          </Card>
        ))}

        {positions.length === 0 && (
          <Card className="p-8 text-center space-y-2">
            <div className="text-sm font-semibold">No Open Paper Positions Right Now</div>
            <p className="text-xs text-slate-500">
              Open a simulated LONG or INTRADAY SHORT position in Paper Trading or the Intraday Trading Desk to monitor live MFE/MAE, profit retention, monotonic trailing stops, and ML exit risk here.
            </p>
          </Card>
        )}
      </div>
    </div>
  );
}
