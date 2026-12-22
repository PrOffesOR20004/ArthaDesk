"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, FileSpreadsheet, RefreshCw, ShieldCheck } from "lucide-react";
import { apiFetch, formatINR, formatIST, formatPct } from "@/lib/api";
import { Card, DataSourceBadge, DomainBanner, EmptyState, MetricCard, StatusBadge, stateTone } from "@/components/ui";
import { LivePositionsPanel } from "@/components/LivePositionsPanel";

const SAMPLE_TRADEBOOK_CSV = `date,symbol,exchange,action,quantity,price,charges,trade_id,notes
2025-10-15,RELIANCE,NSE,BUY,10,1320.00,18.50,GRW-1001,Initial delivery lot
2025-11-20,RELIANCE,NSE,SELL,1,1395.00,15.20,GRW-1002,Partial booking`;

function reviewTone(cls: string): "bull" | "bear" | "warn" | "info" | "neutral" {
  if (cls === "HOLD / THESIS INTACT") return "bull";
  if (cls.startsWith("REVIEW")) return "warn";
  if (cls.startsWith("REDUCE")) return "warn";
  if (cls.startsWith("EXIT")) return "bear";
  return "neutral";
}

export default function GrowwPortfolioPage() {
  const [data, setData] = useState<any>(null);
  const [review, setReview] = useState<any>(null);
  const [showIndicative, setShowIndicative] = useState(false);
  const [activeTab, setActiveTab] = useState<"holdings" | "review" | "tradebook" | "manual">("holdings");
  const [syncMsg, setSyncMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [csvText, setCsvText] = useState("");
  const [csvResult, setCsvResult] = useState<any>(null);
  const [importingCsv, setImportingCsv] = useState(false);

  const [manual, setManual] = useState({
    trading_symbol: "RELIANCE",
    position_type: "DELIVERY",
    direction: "BUY",
    quantity: "10",
    entry_price: "1300",
    stop_loss: "1260",
    target_price: "1380",
    thesis: "",
  });

  const load = useCallback(async () => {
    try {
      const [p, r] = await Promise.all([
        apiFetch("/api/v1/portfolio"),
        apiFetch("/api/v1/portfolio/review"),
      ]);
      setData(p);
      setReview(r);
    } catch (e: any) {
      setErr(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const syncNow = async () => {
    setErr(null);
    setSyncMsg(null);
    try {
      const res = await apiFetch("/api/v1/portfolio/sync", { method: "POST" });
      setSyncMsg(`Synced ${res.holdings_synced} holdings & ${res.positions_synced} positions from Groww.`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const addManual = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await apiFetch("/api/v1/portfolio/manual-trades", {
        method: "POST",
        body: JSON.stringify({
          ...manual,
          quantity: Number(manual.quantity),
          entry_price: Number(manual.entry_price),
          stop_loss: manual.stop_loss ? Number(manual.stop_loss) : null,
          target_price: manual.target_price ? Number(manual.target_price) : null,
        }),
      });
      setManual({ ...manual, thesis: "" });
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const submitCsvImport = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setCsvResult(null);
    setImportingCsv(true);
    try {
      const res = await apiFetch("/api/v1/portfolio/import-tradebook-csv", {
        method: "POST",
        body: JSON.stringify({ csv_text: csvText }),
      });
      setCsvResult(res);
      await load();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setImportingCsv(false);
    }
  };

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setCsvText(String(reader.result || ""));
    reader.readAsText(file);
  };

  const sum = data?.summary || {};
  const indSum = data?.indicative_summary || {};
  const conc = data?.analytics?.concentration_risk || {};
  const sectors = data?.analytics?.sector_allocation || [];
  const fifo = data?.tradebook_fifo || {};
  const openPositions = data?.open_positions || [];
  const closedPositions = data?.closed_positions || [];
  const ledgers = data?.five_ledgers || {};
  const breachedHoldings = conc.breached_holdings || [];

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">My Groww Portfolio P&L & Holding Review</h1>
            <DataSourceBadge classification="LIVE" />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Actual Groww read-only records strictly isolated from Paper Trading & Demo data. Last Sync:{" "}
            <span className="font-mono">{formatIST(data?.last_portfolio_sync_at)}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs cursor-pointer">
            <input
              type="checkbox"
              checked={showIndicative}
              onChange={(e) => setShowIndicative(e.target.checked)}
              className="accent-sky-500"
            />
            <span>Show Optional Indicative (Delayed) P&L</span>
          </label>
          <button
            type="button"
            onClick={syncNow}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-500"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Sync Groww Portfolio (Read-Only)
          </button>
        </div>
      </div>

      <DomainBanner
        domain="ACTUAL_GROWW"
        message="Read-only broker sync (LIVE_ORDER_EXECUTION_ENABLED=false). Actual Groww holdings are NEVER overwritten by Yahoo Finance demo prices; optional delayed indicative P&L is displayed separately."
      />

      {syncMsg && <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-400">{syncMsg}</div>}
      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      {/* Prominent MY LIVE POSITIONS Panel (P0 — Actual Groww Intraday + Voice Alerts) */}
      <LivePositionsPanel />

      {/* Section 1: Verified Actual Groww Summary & 5-Ledger Strip */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono uppercase text-slate-500">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
            <span>Actual Groww Broker Valuation (Official Read-Only 5-Ledger Accounting)</span>
          </div>
          <span className="text-[10px] text-slate-400">
            Open Intraday: <strong className="text-slate-200">{sum.open_positions_count ?? openPositions.length}</strong> · Closed Today:{" "}
            <strong className="text-slate-200">{sum.closed_positions_today_count ?? closedPositions.length}</strong>
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <MetricCard
            label="Groww Holdings"
            value={String(sum.holdings_count ?? 0)}
            sub={`Open Pos: ${sum.open_positions_count ?? openPositions.length} · Closed Today: ${sum.closed_positions_today_count ?? closedPositions.length}`}
            tone="info"
          />
          <MetricCard
            label="Total Invested"
            value={formatINR(sum.total_invested)}
            sub={sum.portfolio_exposure_pct != null ? `Exposure: ${sum.portfolio_exposure_pct}%` : "Capital unconfigured"}
          />
          <MetricCard
            label="Verified Current Value"
            value={sum.total_current_value ? formatINR(sum.total_current_value) : "N/A"}
            sub={data?.live_quotes_entitled || sum.total_current_value ? "Groww Live / Verified" : "Live Quotes Unavailable"}
            tone="info"
          />
          <MetricCard
            label="Verified Unrealised P&L"
            value={sum.total_unrealised_pnl != null ? formatINR(sum.total_unrealised_pnl) : "N/A"}
            sub={sum.overall_return_pct != null ? formatPct(sum.overall_return_pct) : "Requires Live Quotes"}
            tone={sum.total_unrealised_pnl != null ? (Number(sum.total_unrealised_pnl) >= 0 ? "bull" : "bear") : "neutral"}
          />
          <MetricCard
            label="Today Realised (Gross)"
            value={sum.today_realised_pnl_gross != null ? formatINR(sum.today_realised_pnl_gross) : sum.broker_realised_pnl != null ? formatINR(sum.broker_realised_pnl) : "N/A"}
            sub="Gross before charges/STT"
            tone={
              (sum.today_realised_pnl_gross ?? sum.broker_realised_pnl) != null
                ? Number(sum.today_realised_pnl_gross ?? sum.broker_realised_pnl) >= 0
                  ? "bull"
                  : "bear"
                : "neutral"
            }
          />
          <MetricCard
            label="Concentration Risk"
            value={
              breachedHoldings.length > 0
                ? `${breachedHoldings.length} Breach${breachedHoldings.length > 1 ? "es" : ""}`
                : conc.max_single_holding_symbol
                ? `${conc.max_single_holding_symbol} ${conc.max_single_holding_weight_pct}%`
                : "N/A"
            }
            sub={`Limit: ${conc.threshold_pct ?? 25}% (${conc.level || "LOW"})`}
            tone={conc.breached ? "bear" : conc.level === "MODERATE" ? "warn" : "bull"}
          />
        </div>

        {/* All Concentration Breaches Banner (Flags EVERY breaching holding) */}
        {breachedHoldings.length > 0 && (
          <Card className="p-3.5 border-rose-500/40 bg-rose-500/10 text-xs space-y-1.5">
            <div className="flex items-center gap-2 font-mono font-bold uppercase text-rose-400">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>Single-Stock Concentration Limit Breached ({breachedHoldings.length} Holdings &gt; {conc.threshold_pct ?? 25}%)</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {breachedHoldings.map((b: any) => (
                <Link
                  key={b.symbol}
                  href={`/stock/${encodeURIComponent(b.symbol)}`}
                  className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/30 bg-rose-950/50 px-2.5 py-1 font-mono text-[11px] text-rose-200 hover:bg-rose-900/50"
                >
                  <span className="font-bold">{b.display_name || b.symbol}</span>
                  <span>· Invested {b.invested_weight_pct}%</span>
                  {b.market_value_weight_pct != null && <span>· Mkt {b.market_value_weight_pct}%</span>}
                  <span className="text-rose-400">(+{b.excess_pct}% over limit)</span>
                </Link>
              ))}
            </div>
          </Card>
        )}

        {/* 5-Ledger Accounting Architecture Strip */}
        {Object.keys(ledgers).length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-[11px]">
            {[
              { key: "ledger_1_actual_demat_holdings", title: "1. Demat Holdings", badge: "ACTUAL" },
              { key: "ledger_2_actual_open_intraday_positions", title: "2. Open Intraday", badge: "LIVE POS" },
              { key: "ledger_3_closed_groww_today_positions", title: "3. Closed Today", badge: "GROSS" },
              { key: "ledger_4_manual_and_csv_actual_trades", title: "4. Tradebook FIFO", badge: "IMPORTED" },
              { key: "ledger_5_paper_simulator_separate", title: "5. Paper Simulator", badge: "ISOLATED" },
            ].map(({ key, title, badge }) => {
              const l = ledgers[key];
              if (!l) return null;
              return (
                <div key={key} className="rounded-lg border border-slate-800 bg-[#0b101b] p-2.5 space-y-1">
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono font-bold text-slate-200">{title}</span>
                    <StatusBadge label={badge} tone={badge === "ISOLATED" ? "warn" : "info"} />
                  </div>
                  <div className="font-mono text-slate-400">
                    {l.count != null
                      ? `${l.count} item(s)`
                      : l.paper_open_positions != null
                      ? `${l.paper_open_positions} open · ${l.paper_completed_trades} closed`
                      : `${l.manual_count ?? 0} manual · ${l.csv_fifo_transactions ?? 0} FIFO`}
                    {l.gross_realised_pnl != null && (
                      <span className={Number(l.gross_realised_pnl) >= 0 ? " text-emerald-400" : " text-rose-400"}>
                        {" "}· {formatINR(l.gross_realised_pnl)}
                      </span>
                    )}
                    {l.invested != null && <span> · {formatINR(l.invested)}</span>}
                    {l.paper_virtual_cash != null && <span> · Cash {formatINR(l.paper_virtual_cash)}</span>}
                  </div>
                  {l.basis && <div className="text-[10px] text-slate-500 leading-snug">{l.basis.replace(/_/g, " ")}</div>}
                  {l.strictly_separate_from_actual && (
                    <div className="text-[10px] text-amber-400/80 leading-snug">Strictly isolated from Groww</div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Section 2: Clearly Separated Optional DELAYED / INDICATIVE Valuation */}
      {showIndicative && (
        <Card className="p-4 border-sky-500/35 bg-sky-500/5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <DataSourceBadge classification="DELAYED" />
              <DataSourceBadge classification="DEMO" />
              <h2 className="text-xs font-mono font-bold uppercase text-sky-400">
                Optional Indicative P&L (Yahoo Finance ~15m Delayed — Not Actual Broker Value)
              </h2>
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              Coverage: {indSum.covered_holdings ?? 0}/{indSum.total_holdings ?? 0} holdings
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <MetricCard
              label="Indicative Value"
              value={indSum.current_value ? formatINR(indSum.current_value) : "N/A"}
              sub={`Covered Cost: ${indSum.covered_invested ? formatINR(indSum.covered_invested) : "N/A"}`}
              tone="info"
            />
            <MetricCard
              label="Indicative Unrealised P&L"
              value={indSum.unrealised_pnl ? formatINR(indSum.unrealised_pnl) : "N/A"}
              sub={indSum.return_pct != null ? formatPct(indSum.return_pct) : "N/A"}
              tone={indSum.unrealised_pnl ? (Number(indSum.unrealised_pnl) >= 0 ? "bull" : "bear") : "neutral"}
            />
            <MetricCard
              label="Profitable / Losing"
              value={
                indSum.profitable_holdings != null
                  ? `${indSum.profitable_holdings} / ${indSum.losing_holdings}`
                  : "N/A"
              }
              sub="Indicative covered"
              tone="neutral"
            />
            <MetricCard
              label="Best Performer"
              value={indSum.best_performer ? indSum.best_performer.symbol : "N/A"}
              sub={indSum.best_performer ? formatPct(indSum.best_performer.pnl_pct) : "N/A"}
              tone="bull"
            />
            <MetricCard
              label="Worst Performer"
              value={indSum.worst_performer ? indSum.worst_performer.symbol : "N/A"}
              sub={indSum.worst_performer ? formatPct(indSum.worst_performer.pnl_pct) : "N/A"}
              tone="bear"
            />
            <MetricCard
              label="Broker Realised (Pos)"
              value={sum.broker_realised_pnl ? formatINR(sum.broker_realised_pnl) : "N/A"}
              sub="Intraday positions"
              tone="neutral"
            />
          </div>
          <p className="text-[11px] text-slate-400">{indSum.disclaimer}</p>
        </Card>
      )}

      {/* Sector Allocation & Reconciliation Warnings */}
      {sectors.length > 0 && (
        <Card className="p-4 space-y-2.5">
          <h2 className="text-xs font-mono font-bold uppercase text-slate-400">Sector Allocation (By Invested Cost)</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {sectors.map((s: any) => (
              <div key={s.sector} className="rounded-lg border border-slate-800 p-2.5 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{s.sector}</span>
                  <span className="font-mono text-emerald-400">{s.weight_pct}%</span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                  <div className="h-full bg-sky-500 rounded-full" style={{ width: `${Math.min(100, s.weight_pct)}%` }} />
                </div>
                <div className="flex justify-between text-[10px] font-mono text-slate-500">
                  <span>{formatINR(s.invested_value)}</span>
                  <span>{s.holdings_count} holding(s)</span>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        {[
          { id: "holdings" as const, label: `Actual Holdings (${data?.holdings?.length ?? 0})` },
          { id: "review" as const, label: `Holding Review Dashboard (${review?.holdings_count ?? 0})` },
          { id: "tradebook" as const, label: `CSV Tradebook & FIFO Realised P&L (${fifo.transactions_count ?? 0})` },
          { id: "manual" as const, label: `Manual Records (${data?.manual_records?.length ?? 0})` },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setActiveTab(t.id)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              activeTab === t.id
                ? "bg-emerald-600 text-white"
                : "bg-slate-200/70 dark:bg-slate-800/70 text-slate-700 dark:text-slate-300 hover:bg-slate-300 dark:hover:bg-slate-700"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: Holdings Table + Open vs Closed Today Positions */}
      {activeTab === "holdings" && (
        <div className="space-y-4">
          <Card className="p-4">
            <h2 className="text-sm font-semibold mb-3">Actual Groww Demat Holdings (Ledger 1)</h2>
            {!data?.holdings?.length ? (
              <EmptyState
                title="No Groww Holdings Synced Yet"
                description="Connect your authorised Groww Trading API token and click Sync Groww Portfolio to monitor actual holdings."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 font-mono text-[10px] uppercase text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">Company / Symbol / ISIN</th>
                      <th className="py-2 pr-3 text-right">Qty</th>
                      <th className="py-2 pr-3 text-right">Avg Buy</th>
                      <th className="py-2 pr-3 text-right">Invested (Cost / Mkt Wt%)</th>
                      <th className="py-2 pr-3 text-right">Verified Groww LTP / P&L</th>
                      {showIndicative && <th className="py-2 pr-3 text-right text-sky-400">Indicative (Delayed) LTP / P&L</th>}
                      <th className="py-2">Risk / Exit Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {data.holdings.map((h: any) => (
                      <tr key={h.id}>
                        <td className="py-2.5 pr-3">
                          <Link href={`/stock/${encodeURIComponent(h.trading_symbol)}`} className="font-mono font-bold text-emerald-400 hover:underline">
                            {h.display_name || h.trading_symbol}
                          </Link>
                          <div className="text-[10px] text-slate-500">
                            {h.exchange} · {h.sector} {h.isin ? `· ${h.isin}` : ""}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono">{h.quantity}</td>
                        <td className="py-2.5 pr-3 text-right font-mono">{formatINR(h.average_price)}</td>
                        <td className="py-2.5 pr-3 text-right font-mono">
                          <div>{formatINR(h.invested_value)}</div>
                          <div className="text-[10px] text-slate-500">
                            Cost {h.invested_weight_pct ?? h.weight_pct}%
                            {h.market_value_weight_pct != null ? ` · Mkt ${h.market_value_weight_pct}%` : ""}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono">
                          <div>{h.current_price ? formatINR(h.current_price) : "N/A"}</div>
                          <div className={`text-[10px] ${h.unrealised_pnl != null ? (Number(h.unrealised_pnl) >= 0 ? "text-emerald-400" : "text-rose-400") : "text-slate-500"}`}>
                            {h.unrealised_pnl != null ? `${formatINR(h.unrealised_pnl)} (${formatPct(h.pnl_pct)})` : "Quote unavailable"}
                          </div>
                        </td>
                        {showIndicative && (
                          <td className="py-2.5 pr-3 text-right font-mono">
                            {h.indicative?.available ? (
                              <>
                                <div className="text-sky-300">{formatINR(h.indicative.price)}</div>
                                <div className={`text-[10px] ${Number(h.indicative.unrealised_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                                  {formatINR(h.indicative.unrealised_pnl)} ({formatPct(h.indicative.pnl_pct)})
                                </div>
                                <div className="text-[9px] text-slate-500">{formatIST(h.indicative.observation_timestamp)}</div>
                              </>
                            ) : (
                              <span className="text-slate-500">N/A (Not synced in Demo)</span>
                            )}
                          </td>
                        )}
                        <td className="py-2.5 space-y-1">
                          <div>
                            <StatusBadge label={`Conc: ${h.concentration_risk}`} tone={h.concentration_risk === "HIGH" ? "bear" : h.concentration_risk === "MODERATE" ? "warn" : "bull"} />
                          </div>
                          <div>
                            <StatusBadge label={h.exit_intelligence.status} tone={stateTone(h.exit_intelligence.status)} />
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Ledgers 2 & 3: Today's Intraday Positions — Strictly Separating Open (qty != 0) vs Closed (qty == 0) */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold">Open Intraday Positions (Ledger 2)</h3>
                <StatusBadge label={`${openPositions.length} OPEN`} tone={openPositions.length > 0 ? "info" : "neutral"} />
              </div>
              {openPositions.length === 0 ? (
                <div className="text-xs text-slate-500 py-3">
                  No open intraday positions (quantity ≠ 0) reported by Groww right now.
                </div>
              ) : (
                <div className="space-y-2 text-xs">
                  {openPositions.map((p: any) => (
                    <div key={p.id} className="flex items-center justify-between rounded-lg border border-slate-800 p-2.5 font-mono">
                      <div>
                        <Link href={`/stock/${encodeURIComponent(p.trading_symbol)}`} className="font-bold text-emerald-400 hover:underline">
                          {p.display_name || p.trading_symbol}
                        </Link>
                        <div className="text-[10px] text-slate-500">{p.product} · Qty {p.quantity} · Avg {formatINR(p.average_price)}</div>
                      </div>
                      <div className="text-right">
                        <div className={Number(p.unrealised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                          {p.unrealised_pnl != null ? formatINR(p.unrealised_pnl) : "N/A"}
                        </div>
                        <div className="text-[10px] text-slate-500">Unrealised</div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold">Closed Intraday Positions Today (Ledger 3)</h3>
                <StatusBadge label={`${closedPositions.length} CLOSED`} tone="neutral" />
              </div>
              {closedPositions.length === 0 ? (
                <div className="text-xs text-slate-500 py-3">
                  No closed intraday positions recorded today.
                </div>
              ) : (
                <div className="space-y-2 text-xs">
                  {closedPositions.map((p: any) => (
                    <div key={p.id} className="flex items-center justify-between rounded-lg border border-slate-800 p-2.5 font-mono">
                      <div>
                        <Link href={`/stock/${encodeURIComponent(p.trading_symbol)}`} className="font-bold text-sky-400 hover:underline">
                          {p.display_name || p.trading_symbol}
                        </Link>
                        <div className="text-[10px] text-slate-500">
                          {p.product} · Net Qty: {p.quantity} (CLOSED) · {p.pnl_note || "Gross before brokerage & statutory taxes"}
                        </div>
                      </div>
                      <div className="text-right">
                        <div className={Number(p.realised_pnl || 0) >= 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                          {p.realised_pnl != null ? formatINR(p.realised_pnl) : "N/A"}
                        </div>
                        <div className="text-[10px] text-slate-500">Gross Realised</div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      )}

      {/* TAB 2: Holding Review Dashboard (Part 9) */}
      {activeTab === "review" && (
        <div className="space-y-4">
          <Card className="p-3.5 border-amber-500/35 bg-amber-500/5 text-xs flex items-start gap-2.5">
            <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <div className="font-mono font-bold text-amber-400 uppercase">
                Hold / Review / Reduce / Exit Intelligence Safeguard
              </div>
              <p className="text-slate-300 mt-0.5">{review?.safety_note}</p>
            </div>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {(review?.reviews || []).map((r: any) => (
              <Card key={r.holding_id} className="p-4 space-y-3 text-xs">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Link href={`/stock/${encodeURIComponent(r.symbol)}`} className="font-mono text-base font-bold text-emerald-400 hover:underline">
                        {r.symbol}
                      </Link>
                      <StatusBadge label={r.classification} tone={reviewTone(r.classification)} />
                      {r.delayed_exit_blocked && <StatusBadge label="DELAYED EXIT BLOCKED" tone="warn" />}
                    </div>
                    <div className="text-[11px] text-slate-400 mt-0.5">
                      {r.exchange} · {r.sector} · Qty {r.quantity} · Weight {r.portfolio_weight_pct}%
                    </div>
                  </div>
                  <div className="text-right font-mono">
                    <div>Ref: {r.reference_price ? formatINR(r.reference_price) : "N/A"}</div>
                    <div className="text-[10px] text-slate-500">{r.price_classification} · {r.data_quality}</div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-3 font-mono text-[10px] text-slate-400 border-y border-slate-800 py-1.5">
                  <span>Avg Buy: {formatINR(r.average_price)}</span>
                  <span>EMA21: {r.indicators?.ema21 ?? "N/A"}</span>
                  <span>EMA50: {r.indicators?.ema50 ?? "N/A"}</span>
                  <span>RSI14: {r.indicators?.rsi14 ?? "N/A"}</span>
                  <span>Obs: {formatIST(r.observation_timestamp)}</span>
                </div>

                <div className="space-y-1">
                  {(r.reasons || []).map((txt: string, i: number) => (
                    <div key={i} className="text-slate-300">• {txt}</div>
                  ))}
                  {(r.risk_flags || []).map((txt: string, i: number) => (
                    <div key={`rf-${i}`} className="text-amber-400">⚠ {txt}</div>
                  ))}
                </div>
                <div className="text-[10px] text-slate-500">Events: {r.material_events_status}</div>
              </Card>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: CSV Tradebook Import & FIFO Realised P&L (Part 10) */}
      {activeTab === "tradebook" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Card className="p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold flex items-center gap-2">
                <FileSpreadsheet className="h-4 w-4 text-sky-400" /> Import Broker Tradebook CSV (FIFO Accounting)
              </h2>
              <button
                type="button"
                onClick={() => setCsvText(SAMPLE_TRADEBOOK_CSV)}
                className="text-[11px] font-mono text-sky-400 hover:underline"
              >
                Load Sample Format
              </button>
            </div>
            <p className="text-slate-400">
              {fifo.note} Supports <code className="font-mono">BUY</code>, <code className="font-mono">SELL</code>,{" "}
              <code className="font-mono">BONUS</code>, and <code className="font-mono">SPLIT</code> rows with automatic duplicate detection.
            </p>
            <input type="file" accept=".csv,text/csv" onChange={handleFileUpload} className="block w-full text-xs text-slate-400" />
            <form onSubmit={submitCsvImport} className="space-y-2.5">
              <textarea
                rows={6}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                placeholder="date,symbol,exchange,action,quantity,price,charges,trade_id,notes"
                className="w-full rounded-lg border border-slate-700 bg-[#0b0f17] p-2.5 font-mono text-[11px]"
              />
              <button
                type="submit"
                disabled={importingCsv || !csvText.trim()}
                className="rounded-lg bg-sky-600 px-4 py-2 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                {importingCsv ? "Validating & Importing..." : "Validate & Import CSV Tradebook"}
              </button>
            </form>
            {csvResult && (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-emerald-300 space-y-1">
                <div>
                  Imported: <strong>{csvResult.imported_count}</strong> · Duplicates Skipped:{" "}
                  <strong>{csvResult.duplicates_skipped}</strong> · Validation Errors:{" "}
                  <strong>{csvResult.validation_errors_count}</strong>
                </div>
                {(csvResult.validation_errors || []).map((ve: any, idx: number) => (
                  <div key={idx} className="text-rose-300 text-[11px]">
                    Row {ve.row}: {ve.error}
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">FIFO Realised P&L & Groww Reconciliation</h2>
              <StatusBadge label={fifo.accounting_method || "FIFO"} tone="info" />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <MetricCard label="Realised P&L (FIFO)" value={fifo.total_realised_pnl ? formatINR(fifo.total_realised_pnl) : "N/A"} tone="bull" />
              <MetricCard label="Imported Charges" value={formatINR(fifo.total_charges)} tone="neutral" />
            </div>
            {fifo.incomplete_history && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-2.5 text-amber-300">
                Incomplete buy history detected for: {(fifo.incomplete_symbols || []).join(", ")}.
              </div>
            )}
            {(fifo.reconciliation || []).length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[11px] font-mono">
                  <thead className="border-b border-slate-800 text-slate-500">
                    <tr>
                      <th className="py-1.5 pr-2">Symbol</th>
                      <th className="py-1.5 pr-2 text-right">FIFO Qty</th>
                      <th className="py-1.5 pr-2 text-right">Groww Qty</th>
                      <th className="py-1.5 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {fifo.reconciliation.map((rec: any) => (
                      <tr key={rec.symbol}>
                        <td className="py-1.5 pr-2 font-bold">{rec.symbol}</td>
                        <td className="py-1.5 pr-2 text-right">{rec.fifo_remaining_qty}</td>
                        <td className="py-1.5 pr-2 text-right">{rec.groww_holding_qty}</td>
                        <td className="py-1.5 text-right">
                          <StatusBadge label={rec.status} tone={rec.status === "MATCHED" ? "bull" : "warn"} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* TAB 4: Manual Actual Records */}
      {activeTab === "manual" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Card className="p-4">
            <h2 className="text-sm font-semibold mb-1">Record Manual Actual Trade (Clearly Tagged Unverified)</h2>
            <p className="text-xs text-slate-500 mb-3">
              Used when a field is unsupported by broker API or to reconcile manual Groww executions.
            </p>
            <form onSubmit={addManual} className="grid grid-cols-2 gap-2.5 text-xs">
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">NSE Symbol</label>
                <input value={manual.trading_symbol} onChange={(e) => setManual({ ...manual, trading_symbol: e.target.value.toUpperCase() })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Position Type</label>
                <select value={manual.position_type} onChange={(e) => setManual({ ...manual, position_type: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                  <option value="DELIVERY">DELIVERY</option>
                  <option value="INTRADAY">INTRADAY</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Quantity</label>
                <input type="number" value={manual.quantity} onChange={(e) => setManual({ ...manual, quantity: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Entry Price (₹)</label>
                <input type="number" step="0.05" value={manual.entry_price} onChange={(e) => setManual({ ...manual, entry_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Stop-Loss (₹)</label>
                <input type="number" step="0.05" value={manual.stop_loss} onChange={(e) => setManual({ ...manual, stop_loss: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Target Price (₹)</label>
                <input type="number" step="0.05" value={manual.target_price} onChange={(e) => setManual({ ...manual, target_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              </div>
              <div className="col-span-2">
                <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Original Setup / Thesis</label>
                <input value={manual.thesis} onChange={(e) => setManual({ ...manual, thesis: e.target.value })} placeholder="Original setup / thesis note..." className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5" />
              </div>
              <button type="submit" className="col-span-2 rounded-lg bg-emerald-600 py-2 font-semibold text-white hover:bg-emerald-500">
                Save Manual Actual Record
              </button>
            </form>
          </Card>

          <Card className="p-4">
            <h2 className="text-sm font-semibold mb-3">Manual Actual Records ({data?.manual_records?.length ?? 0})</h2>
            <div className="space-y-2 text-xs max-h-64 overflow-y-auto">
              {(data?.manual_records || []).map((m: any) => (
                <div key={m.id} className="flex items-center justify-between rounded-lg border border-slate-800 px-3 py-2">
                  <div>
                    <span className="font-mono font-bold">{m.trading_symbol}</span>{" "}
                    <span className="text-slate-400">({m.direction} {m.quantity} @ {formatINR(m.entry_price)})</span>
                    <div className="text-[10px] text-slate-500">{m.thesis || m.position_type}</div>
                  </div>
                  <StatusBadge label={m.reconciliation_status} tone={m.reconciliation_status === "DISCREPANCY" ? "warn" : "neutral"} />
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
