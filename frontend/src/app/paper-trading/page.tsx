"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge, stateTone } from "@/components/ui";

export default function PaperTradingPage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [evalPrices, setEvalPrices] = useState<Record<number, string>>({});
  const [order, setOrder] = useState({
    trading_symbol: "RELIANCE",
    product: "INTRADAY",
    side: "BUY",
    order_type: "MARKET",
    quantity: "10",
    observed_price: "1240",
    limit_price: "",
    stop_loss: "1225",
    target_price: "1270",
    strategy_code: "orb_breakout_v1",
  });
  const [resetCap, setResetCap] = useState("100000");

  const load = async () => {
    try {
      const res = await apiFetch(`/api/v1/paper/dashboard?mode=${mode}`);
      setData(res);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    load();
  }, [mode, version]);

  const fillLatestModePrice = async () => {
    setErr(null);
    try {
      const res = await apiFetch(`/api/v1/market/stock/${encodeURIComponent(order.trading_symbol)}?mode=${mode}`);
      if (res?.quote?.available && res.quote.ltp) {
        const ltp = Number(res.quote.ltp);
        setOrder((prev) => ({
          ...prev,
          observed_price: String(ltp),
          stop_loss: String(Number((ltp * 0.99).toFixed(2))),
          target_price: String(Number((ltp * 1.02).toFixed(2))),
        }));
        setMsg(`Loaded ${order.trading_symbol} LTP ₹${ltp} from ${res.quote.provider_name} (${res.quote.data_classification}).`);
      } else {
        setErr(`No ${mode} quote available for ${order.trading_symbol}. Enter a manual test price or sync DEMO FEED.`);
      }
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const manualClosePosition = async (pos: any) => {
    setErr(null);
    setMsg(null);
    const exitSide = pos.side === "LONG" ? "SELL" : "BUY";
    const px = Number(pos.last_observed_price || pos.average_entry_price);
    try {
      const res = await apiFetch("/api/v1/paper/orders", {
        method: "POST",
        body: JSON.stringify({
          trading_symbol: pos.trading_symbol,
          exchange: pos.exchange,
          product: pos.product,
          side: exitSide,
          order_type: "MARKET",
          quantity: pos.quantity,
          observed_price: px,
          price_mode: mode,
        }),
      });
      setMsg(`${res.order_action || pos.close_action} Paper Order #${res.order_id} (${res.status}) closed ${pos.quantity} ${pos.trading_symbol} @ ~₹${px}.`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const evaluateTrailingStop = async (pos: any) => {
    setErr(null);
    setMsg(null);
    try {
      const res = await apiFetch(`/api/v1/paper/positions/${pos.id}/evaluate-trailing-exit`, {
        method: "POST",
        body: JSON.stringify({ mode, auto_execute_exit: false }),
      });
      const td = res.trailing_decision;
      setMsg(
        `Trailing Exit (${pos.trading_symbol} ${pos.side}): ${td.action} · Stop ₹${td.new_stop_loss} (${td.stop_ratcheted ? "RATCHETED" : "HELD"}) · MAE ${td.mae_pct}% / MFE ${td.mfe_pct}% — ${td.reason}`
      );
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const squareOffIntraday = async () => {
    if (!window.confirm("Enforce mandatory pre-15:20 IST square-off on all open INTRADAY paper positions (zero overnight naked shorts)?")) {
      return;
    }
    setErr(null);
    setMsg(null);
    try {
      const res = await apiFetch("/api/v1/paper/square-off-intraday", {
        method: "POST",
        body: JSON.stringify({ mode, only_shorts: false }),
      });
      setMsg(`Intraday square-off closed ${res.squared_off_count} position(s). ${res.squareoff_note}`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const evaluatePendingFill = async (orderId: number) => {
    setErr(null);
    const px = Number(evalPrices[orderId] || 0);
    if (!px || px <= 0) {
      setErr("Enter a positive test price to evaluate conservative strict-cross fill.");
      return;
    }
    try {
      const res = await apiFetch(`/api/v1/paper/orders/${orderId}/evaluate-fill`, {
        method: "POST",
        body: JSON.stringify({ observed_price: px, observed_volume: 10000 }),
      });
      setMsg(`Order #${orderId} eval @ ₹${px}: ${res.status} (filled ${res.filled_quantity}).`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const submitOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      const res = await apiFetch("/api/v1/paper/orders", {
        method: "POST",
        body: JSON.stringify({
          ...order,
          quantity: Number(order.quantity),
          observed_price: order.observed_price ? Number(order.observed_price) : null,
          limit_price: order.limit_price ? Number(order.limit_price) : null,
          stop_loss: order.stop_loss ? Number(order.stop_loss) : null,
          target_price: order.target_price ? Number(order.target_price) : null,
          price_mode: mode,
        }),
      });
      setMsg(`Paper Order #${res.order_id}: ${res.status} (${res.price_source || "SIMULATED"})${res.rejection_reason ? ` — ${res.rejection_reason}` : ""}`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const cancelOrder = async (id: number) => {
    await apiFetch(`/api/v1/paper/orders/${id}/cancel`, { method: "POST" });
    await load();
  };

  const resetAccount = async () => {
    if (!window.confirm(`Reset PAPER account to ₹${resetCap}? This wipes paper positions, orders, and trades only (never touches actual Groww data).`)) {
      return;
    }
    await apiFetch("/api/v1/paper/account/reset", {
      method: "POST",
      body: JSON.stringify({ starting_capital: Number(resetCap), confirm_reset: true }),
    });
    setMsg("Paper account reset complete.");
    await load();
  };

  const acc = data?.account;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Independent Paper-Trading Simulator</h1>
          <p className="text-xs text-slate-500">
            Conservative fill modeling (limit requires strict cross, realistic Groww + NSE statutory charges, slippage, long & intraday short).
          </p>
        </div>
        <div className="flex items-end gap-2">
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-0.5">Reset Capital (₹)</label>
            <input
              type="number"
              value={resetCap}
              onChange={(e) => setResetCap(e.target.value)}
              className="w-28 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 text-xs font-mono"
              aria-label="Reset paper capital"
            />
          </div>
          <button
            type="button"
            onClick={resetAccount}
            className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-semibold text-rose-500 dark:text-rose-400 hover:bg-rose-500/20"
          >
            Reset Paper Account
          </button>
        </div>
      </div>

      <DomainBanner
        domain="PAPER_SIMULATED"
        message={data?.disclaimer || "Virtual capital only. Completely isolated from Groww brokerage account."}
      />

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <MetricCard label="Virtual Starting Capital" value={formatINR(acc?.starting_capital)} />
        <MetricCard label="Available Cash" value={formatINR(acc?.available_cash)} tone="info" />
        <MetricCard label="Realised Net P&L" value={formatINR(acc?.realised_pnl)} tone={Number(acc?.realised_pnl || 0) >= 0 ? "bull" : "bear"} />
        <MetricCard label="Unrealised P&L" value={formatINR(acc?.unrealised_pnl)} tone={Number(acc?.unrealised_pnl || 0) >= 0 ? "bull" : "bear"} />
        <MetricCard label="Simulated Charges Paid" value={formatINR(acc?.total_charges_paid)} tone="warn" />
      </div>

      {msg && <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs font-mono text-amber-300">{msg}</div>}
      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Order Ticket */}
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold">Simulated Order Ticket (PAPER)</h2>
            <button
              type="button"
              onClick={fillLatestModePrice}
              className="rounded border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-mono text-sky-600 dark:text-sky-300 hover:bg-sky-500/20"
            >
              Use {mode.replace("_", " ")} LTP
            </button>
          </div>
          <form onSubmit={submitOrder} className="grid grid-cols-2 gap-2.5 text-xs">
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">NSE Symbol</label>
              <input value={order.trading_symbol} onChange={(e) => setOrder({ ...order, trading_symbol: e.target.value.toUpperCase() })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Side</label>
              <select value={order.side} onChange={(e) => setOrder({ ...order, side: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                <option value="BUY">BUY</option>
                <option value="SELL">SELL</option>
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Order Type</label>
              <select value={order.order_type} onChange={(e) => setOrder({ ...order, order_type: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                <option value="MARKET">MARKET</option>
                <option value="LIMIT">LIMIT (Strict Cross)</option>
                <option value="STOP">STOP</option>
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Product</label>
              <select value={order.product} onChange={(e) => setOrder({ ...order, product: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                <option value="INTRADAY">INTRADAY</option>
                <option value="DELIVERY">DELIVERY (Long only)</option>
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Quantity</label>
              <input type="number" value={order.quantity} onChange={(e) => setOrder({ ...order, quantity: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Observed LTP (₹)</label>
              <input type="number" step="0.05" value={order.observed_price} onChange={(e) => setOrder({ ...order, observed_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            {order.order_type === "LIMIT" && (
              <div className="col-span-2">
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Limit Price (₹)</label>
                <input type="number" step="0.05" value={order.limit_price} onChange={(e) => setOrder({ ...order, limit_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              </div>
            )}
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Stop-Loss (₹)</label>
              <input type="number" step="0.05" value={order.stop_loss} onChange={(e) => setOrder({ ...order, stop_loss: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <div>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Target Price (₹)</label>
              <input type="number" step="0.05" value={order.target_price} onChange={(e) => setOrder({ ...order, target_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
            </div>
            <button type="submit" className="col-span-2 rounded-lg bg-amber-600 py-2 font-semibold text-white hover:bg-amber-500">
              Submit PAPER Order (Simulated)
            </button>
          </form>
        </Card>

        {/* Open Paper Positions */}
        <Card className="p-4 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold">Open Paper Positions ({data?.positions?.length ?? 0})</h2>
              <p className="text-[10px] text-slate-500">SEBI rule: Naked overnight shorts prohibited. Intraday shorts must cover before 15:20 IST.</p>
            </div>
            <div className="flex items-center gap-2">
              {(data?.positions?.length || 0) > 0 && (
                <button
                  type="button"
                  onClick={squareOffIntraday}
                  className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[10px] font-semibold text-amber-400 hover:bg-amber-500/20"
                >
                  Square Off Intraday (Pre-15:20 IST)
                </button>
              )}
              <span className="sm:hidden text-[10px] font-mono text-slate-500">Swipe table →</span>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 font-mono text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Symbol</th>
                  <th className="py-2 pr-3">Side</th>
                  <th className="py-2 pr-3 text-right">Qty</th>
                  <th className="py-2 pr-3 text-right">Avg Entry</th>
                  <th className="py-2 pr-3 text-right">SL / Target</th>
                  <th className="py-2 pr-3 text-right">Unrealised</th>
                  <th className="py-2 pr-3">Exit Status</th>
                  <th className="py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {(data?.positions || []).map((p: any) => (
                  <tr key={p.id}>
                    <td className="py-2.5 pr-3 font-mono font-bold">
                      {p.trading_symbol}
                      <div className="text-[9px] font-normal text-slate-500">{p.price_source}</div>
                    </td>
                    <td className="py-2.5 pr-3"><StatusBadge label={p.side} tone={p.side === "LONG" ? "bull" : "bear"} /></td>
                    <td className="py-2.5 pr-3 text-right font-mono">{p.quantity}</td>
                    <td className="py-2.5 pr-3 text-right font-mono">{formatINR(p.average_entry_price)}</td>
                    <td className="py-2.5 pr-3 text-right font-mono text-[11px]">{formatINR(p.stop_loss)} / {formatINR(p.target_price)}</td>
                    <td className="py-2.5 pr-3 text-right font-mono">{formatINR(p.unrealised_pnl)}</td>
                    <td className="py-2.5 pr-3"><StatusBadge label={p.exit_intelligence.status} tone={stateTone(p.exit_intelligence.status)} /></td>
                    <td className="py-2.5">
                      <div className="flex flex-wrap gap-1">
                        <button
                          type="button"
                          onClick={() => evaluateTrailingStop(p)}
                          className="rounded border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-semibold text-sky-400 hover:bg-sky-500/20"
                        >
                          Trail SL
                        </button>
                        <button
                          type="button"
                          onClick={() => manualClosePosition(p)}
                          className="rounded border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-[10px] font-semibold text-rose-500 dark:text-rose-300 hover:bg-rose-500/20"
                        >
                          {p.side === "LONG" ? "Sell Exit" : "Buy to Cover"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {!data?.positions?.length && (
                  <tr>
                    <td colSpan={8} className="py-6 text-center text-slate-500">No open paper positions.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      {/* Orders & Trade Audit Trail */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4">
          <h2 className="text-sm font-semibold mb-2">Paper Order Book</h2>
          <div className="space-y-2 text-xs max-h-64 overflow-y-auto">
            {(data?.orders || []).map((o: any) => (
              <div key={o.id} className="flex items-center justify-between rounded-lg border border-slate-800 px-3 py-2">
                <div>
                  <span className="font-mono font-bold">#{o.id} {o.trading_symbol}</span>{" "}
                  <span className="font-mono text-[10px] text-amber-400">[{o.order_action || o.side}]</span>{" "}
                  <span>{o.filled_quantity}/{o.quantity} {o.order_type}</span>
                  {o.rejection_reason && <div className="text-[10px] text-rose-400">{o.rejection_reason}</div>}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusBadge label={o.status} tone={stateTone(o.status)} />
                  {(o.status === "PENDING" || o.status === "PARTIAL") && (
                    <>
                      <input
                        type="number"
                        step="0.05"
                        value={evalPrices[o.id] || ""}
                        onChange={(e) => setEvalPrices({ ...evalPrices, [o.id]: e.target.value })}
                        placeholder="Tick ₹"
                        className="w-16 rounded border border-slate-700 bg-white dark:bg-[#0b0f17] px-1.5 py-0.5 font-mono text-[10px]"
                      />
                      <button
                        type="button"
                        onClick={() => evaluatePendingFill(o.id)}
                        className="rounded border border-sky-500/40 px-1.5 py-0.5 text-[10px] text-sky-400 hover:bg-sky-500/10"
                      >
                        Eval
                      </button>
                      <button type="button" onClick={() => cancelOrder(o.id)} className="text-[11px] text-rose-400 hover:underline">
                        Cancel
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-4">
          <h2 className="text-sm font-semibold mb-2">Paper Trade Execution Audit Trail</h2>
          <div className="space-y-2 text-xs max-h-64 overflow-y-auto">
            {(data?.trades || []).map((t: any) => (
              <div key={t.id} className="flex items-center justify-between rounded-lg border border-slate-800 px-3 py-2 font-mono">
                <div>
                  <div className="font-bold">{t.trading_symbol} {t.side} {t.quantity} @ {formatINR(t.execution_price)}</div>
                  <div className="text-[10px] text-slate-500">{formatIST(t.executed_at)} · Charges: {formatINR(t.charges)}</div>
                </div>
                <div className={Number(t.net_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                  Net {formatINR(t.net_pnl)}
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
