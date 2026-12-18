"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ShieldAlert, ShieldCheck, Sparkles } from "lucide-react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

const actionTone = (act: string): "bull" | "bear" | "warn" | "info" | "neutral" => {
  if (act === "EXIT FULL POSITION" || act === "BUY TO COVER" || act === "STOP_CROSSED") return "bear";
  if (act === "BOOK 50%" || act === "BOOK 25%" || act === "STOP_APPROACHING" || act === "UNPROTECTED") return "warn";
  if (act === "TRAIL STOP" || act === "MOVE STOP TO BREAKEVEN" || act === "TARGET_REACHED") return "info";
  if (act === "HOLD" || act === "PROTECTED") return "bull";
  return "neutral";
};

export default function PositionProtectionCentrePage() {
  const { mode, version } = useDataMode();
  const [unified, setUnified] = useState<any>(null);
  const [paperData, setPaperData] = useState<any>(null);
  const [planDrafts, setPlanDrafts] = useState<Record<string, { stop_loss: string; target_price: string; notes: string }>>({});
  const [savingSym, setSavingSym] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [uRes, pRes] = await Promise.all([
        apiFetch("/api/v1/ai/position-protection/unified"),
        apiFetch(`/api/v1/ml/position-protection?mode=${mode}`).catch(() => ({ positions: [] })),
      ]);
      setUnified(uRes);
      setPaperData(pRes);
      const nextDrafts: Record<string, { stop_loss: string; target_price: string; notes: string }> = {};
      for (const h of uRes?.actual_groww_holdings || []) {
        nextDrafts[h.symbol] = {
          stop_loss: h.configured_stop_loss != null ? String(h.configured_stop_loss) : "",
          target_price: h.configured_target != null ? String(h.configured_target) : "",
          notes: h.original_thesis || "",
        };
      }
      setPlanDrafts(nextDrafts);
    } catch (e: any) {
      setErr(e.message || "Failed to load position protection data.");
    }
  }, [mode]);

  useEffect(() => {
    load();
  }, [load, version]);

  const saveHoldingPlan = async (symbol: string) => {
    const draft = planDrafts[symbol];
    if (!draft) return;
    setSavingSym(symbol);
    setMsg(null);
    setErr(null);
    try {
      const sl = draft.stop_loss.trim() === "" ? null : Number(draft.stop_loss);
      const tgt = draft.target_price.trim() === "" ? null : Number(draft.target_price);
      await apiFetch("/api/v1/ai/position-protection/holding", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          stop_loss: sl,
          target_price: tgt,
          thesis: draft.notes || "Saved via Positions & Protection Centre (Read-Only Alert Plan)",
        }),
      });
      setMsg(`Saved read-only Stop-Loss / Target alert plan for ${symbol}. Proactive Monitor will watch this level (no automatic Groww order will be placed).`);
      await load();
    } catch (e: any) {
      setErr(e.message || `Failed to save protection plan for ${symbol}`);
    } finally {
      setSavingSym(null);
    }
  };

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

  const askAI = (prompt: string) => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("arthadesk:open_ai", { detail: { prompt } }));
    }
  };

  const actualHoldings: any[] = Array.isArray(unified?.actual_groww_holdings) ? unified.actual_groww_holdings : [];
  const manualPositions: any[] = Array.isArray(unified?.manual_open_positions) ? unified.manual_open_positions : [];
  const paperPositions: any[] = paperData?.positions || [];
  const unprotectedCount = actualHoldings.filter(
    (h) => h.monitoring_status === "PROTECTION_NOT_CONFIGURED" || h.configured_stop_loss == null
  ).length;
  const totalPaperNet = paperPositions.reduce((acc, p) => acc + Number(p.net_unrealised_pnl || 0), 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Positions &amp; Protection Centre (3 Strictly Separated Domains)</h1>
          <p className="text-xs text-slate-500">
            Supervises Actual Groww Holdings, Manual Actual Positions, and Paper Simulated Positions separately — read-only alerts and planning only, zero automatic broker execution.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : "DEMO"} />
          <button
            type="button"
            onClick={() => askAI("Review my Position Protection across Actual Groww Holdings, Manual Positions, and Paper Positions. Suggest stop-loss/target levels to investigate.")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-400 hover:bg-emerald-500/20"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask AI to Review Protection
          </button>
          <Link href="/paper-trading" className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-semibold text-amber-400 hover:bg-amber-500/20">
            Open Paper Ticket →
          </Link>
        </div>
      </div>

      {/* Top 3-Domain Summary KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCard
          label="Actual Groww Holdings"
          value={String(actualHoldings.length)}
          sub={unprotectedCount > 0 ? `${unprotectedCount} missing stop-loss plan` : "All holdings have alert plans"}
          tone={unprotectedCount > 0 ? "warn" : "bull"}
        />
        <MetricCard
          label="Manual Actual Positions"
          value={String(manualPositions.length)}
          sub="User-logged real positions"
          tone="info"
        />
        <MetricCard
          label="Open Paper Positions"
          value={String(paperPositions.length)}
          sub={`Paper Net P&L: ${formatINR(totalPaperNet)}`}
          tone={totalPaperNet >= 0 ? "bull" : "bear"}
        />
        <MetricCard
          label="Broker Safety Barrier"
          value="READ-ONLY"
          sub="LIVE_ORDER_EXECUTION_ENABLED=false"
          tone="info"
        />
      </div>

      {msg && <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3 text-xs font-mono text-emerald-300">{msg}</div>}
      {err && <div className="rounded-lg border border-rose-500/35 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      {/* =====================================================================
          DOMAIN 1: ACTUAL GROWW DELIVERY HOLDINGS (REAL PORTFOLIO)
         ===================================================================== */}
      <section className="space-y-3">
        <DomainBanner
          domain="ACTUAL_GROWW"
          message="Domain 1 — Actual Groww Delivery Holdings synced read-only from Groww. Setting a Stop-Loss or Target here activates ArthaDesk Proactive Monitoring alerts ONLY; it never places a broker order."
        />

        {actualHoldings.length === 0 ? (
          <Card className="p-6 text-center text-xs text-slate-500">
            No Actual Groww Holdings found. Sync your holdings on the Groww Connection or Portfolio page.
          </Card>
        ) : (
          <div className="space-y-3">
            {actualHoldings.map((h) => {
              const draft = planDrafts[h.symbol] || { stop_loss: "", target_price: "", notes: "" };
              const invVal = Number(h.average_entry || 0) * Number(h.quantity || 0);
              const currVal = h.latest_price != null ? Number(h.latest_price) * Number(h.quantity || 0) : null;
              const statusLabel = h.monitoring_status || (h.configured_stop_loss != null ? "MONITORING_ACTIVE" : "PROTECTION_NOT_CONFIGURED");
              return (
                <Card key={`holding-${h.symbol}`} className="p-4 space-y-3 border-emerald-500/25">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link href={`/stock/${h.symbol}`} className="font-mono text-base font-bold text-emerald-400 hover:underline">
                        {h.symbol}
                      </Link>
                      <span className="text-xs text-slate-500">{h.company_name}</span>
                      <StatusBadge label={`ACTUAL GROWW · ${h.quantity} qty`} tone="bull" />
                      <StatusBadge
                        label={statusLabel}
                        tone={statusLabel === "MONITORING_ACTIVE" ? "bull" : statusLabel === "STOP_CROSSED" ? "bear" : "warn"}
                      />
                      {h.concentration_weight_mv_pct != null && (
                        <StatusBadge
                          label={`WT: ${h.concentration_weight_mv_pct}%`}
                          tone={h.concentration_breached ? "bear" : "info"}
                        />
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        askAI(`Review my actual Groww holding ${h.symbol} (${h.quantity} shares, avg ₹${h.average_entry}, LTP ₹${h.latest_price ?? "N/A"}). What stop-loss/risk factors should I check?`)
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-sky-500/35 bg-sky-500/10 px-2.5 py-1 text-xs font-medium text-sky-400 hover:bg-sky-500/20"
                    >
                      <Sparkles className="h-3 w-3" /> Ask AI About {h.symbol}
                    </button>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs font-mono">
                    <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="text-[10px] text-slate-500">AVG COST / LTP</div>
                      <div>{formatINR(h.average_entry)} / {h.latest_price != null ? formatINR(h.latest_price) : "N/A"}</div>
                    </div>
                    <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="text-[10px] text-slate-500">INVESTED VALUE</div>
                      <div>{formatINR(invVal)}</div>
                    </div>
                    <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="text-[10px] text-slate-500">CURRENT VALUE</div>
                      <div>{currVal != null ? formatINR(currVal) : "N/A"}</div>
                    </div>
                    <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="text-[10px] text-slate-500">UNREALISED P&amp;L</div>
                      <div className={Number(h.current_pnl || 0) >= 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                        {h.current_pnl != null ? `${formatINR(h.current_pnl)} (${h.pnl_pct ?? "—"}%)` : "N/A"}
                      </div>
                    </div>
                    <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="text-[10px] text-slate-500">ALERT STOP-LOSS</div>
                      <div className={h.configured_stop_loss != null ? "text-amber-400 font-bold" : "text-rose-400"}>
                        {h.configured_stop_loss != null ? formatINR(h.configured_stop_loss) : "UNSET"}
                      </div>
                    </div>
                    <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                      <div className="text-[10px] text-slate-500">ALERT TARGET</div>
                      <div className="text-sky-400 font-bold">
                        {h.configured_target != null ? formatINR(h.configured_target) : "UNSET"}
                      </div>
                    </div>
                  </div>

                  {/* Inline Stop-Loss / Target Alert Plan Editor */}
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 pt-1 text-xs items-end">
                    <div>
                      <label className="block font-mono text-[10px] uppercase text-slate-500 mb-1">Alert Stop-Loss (₹)</label>
                      <input
                        type="number"
                        step="0.05"
                        value={draft.stop_loss}
                        onChange={(e) =>
                          setPlanDrafts((prev) => ({
                            ...prev,
                            [h.symbol]: { ...draft, stop_loss: e.target.value },
                          }))
                        }
                        placeholder="e.g. 64.00"
                        className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block font-mono text-[10px] uppercase text-slate-500 mb-1">Alert Target (₹)</label>
                      <input
                        type="number"
                        step="0.05"
                        value={draft.target_price}
                        onChange={(e) =>
                          setPlanDrafts((prev) => ({
                            ...prev,
                            [h.symbol]: { ...draft, target_price: e.target.value },
                          }))
                        }
                        placeholder="e.g. 82.00"
                        className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block font-mono text-[10px] uppercase text-slate-500 mb-1">Protection Note</label>
                      <input
                        type="text"
                        value={draft.notes}
                        onChange={(e) =>
                          setPlanDrafts((prev) => ({
                            ...prev,
                            [h.symbol]: { ...draft, notes: e.target.value },
                          }))
                        }
                        placeholder="e.g. Review exit manually on Groww"
                        className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={savingSym === h.symbol}
                      onClick={() => saveHoldingPlan(h.symbol)}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                    >
                      {h.stop_loss != null ? <ShieldCheck className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
                      {savingSym === h.symbol ? "Saving..." : "Save Alert Plan"}
                    </button>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </section>

      {/* =====================================================================
          DOMAIN 2: MANUAL ACTUAL POSITIONS
         ===================================================================== */}
      <section className="space-y-3">
        <DomainBanner
          domain="MANUAL_ACTUAL"
          message="Domain 2 — Manual Actual Positions logged by you in the Portfolio Ledger (kept strictly separate from synced Groww Holdings and Paper Simulator)."
        />
        {manualPositions.length === 0 ? (
          <Card className="p-5 text-xs text-slate-500 flex flex-wrap items-center justify-between gap-2">
            <span>No open manual actual positions recorded.</span>
            <Link href="/portfolio" className="font-semibold text-sky-400 hover:underline">
              Manage Manual Trades in Portfolio →
            </Link>
          </Card>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {manualPositions.map((m) => (
              <Card key={`manual-${m.id}`} className="p-3.5 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-sm">{m.symbol}</span>
                  <StatusBadge label={`${m.side} · ${m.quantity} qty`} tone={m.side === "LONG" ? "bull" : "bear"} />
                </div>
                <div className="font-mono text-slate-400">
                  Entry: {formatINR(m.entry_price)} · SL: {m.stop_loss ? formatINR(m.stop_loss) : "UNSET"} · Target: {m.target_price ? formatINR(m.target_price) : "UNSET"}
                </div>
              </Card>
            ))}
          </div>
        )}
      </section>

      {/* =====================================================================
          DOMAIN 3: PAPER SIMULATED POSITIONS
         ===================================================================== */}
      <section className="space-y-3">
        <DomainBanner
          domain="PAPER_SIMULATED"
          message="Domain 3 — Paper Simulator Open Positions. Protective stops NEVER widen (LONG stops only move up; SHORT stops only move down). Completely isolated from real Groww capital."
        />

        <div className="space-y-4">
          {paperPositions.map((p) => (
            <Card key={p.position_id} className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Link href={`/stock/${p.symbol}`} className="font-mono text-base font-bold text-sky-400 hover:underline">
                    {p.symbol}
                  </Link>
                  <StatusBadge label={`PAPER · ${p.side} · ${p.quantity} qty (${p.product})`} tone={p.side === "LONG" ? "bull" : "bear"} />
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
                    {p.side === "LONG" ? "Exit Paper Position" : "Buy to Cover (Paper)"}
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
                <div className="text-[10px] font-mono text-slate-500">
                  Source: {p.price_source} · Obs: {p.observation_timestamp ? formatIST(p.observation_timestamp) : "—"}
                </div>
              </div>
            </Card>
          ))}

          {paperPositions.length === 0 && (
            <Card className="p-6 text-center space-y-2">
              <div className="text-sm font-semibold">No Open Paper Positions Right Now</div>
              <p className="text-xs text-slate-500">
                Your {actualHoldings.length} Actual Groww Holding(s) are tracked separately in Domain 1 above. Open a simulated trade in Paper Trading to test monotonic trailing stops and MFE/MAE analytics here.
              </p>
            </Card>
          )}
        </div>
      </section>
    </div>
  );
}
