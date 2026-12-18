"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, EmptyState, StatusBadge } from "@/components/ui";

export default function SellOpportunitiesPage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch(`/api/v1/candidates?mode=${mode}`).then(setData).catch(() => {});
  }, [mode, version]);

  const exits: any[] = data?.exit_monitoring || [];
  const shorts: any[] = data?.short_candidates || [];

  return (
    <div className="space-y-6 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-rose-400">Sell / Exit Monitoring &amp; Short Opportunities</h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Powered by the single authoritative Central Risk Engine. Strictly separates exiting actual Groww holdings/positions from opening new intraday cash-market shorts (no naked overnight shorts).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge label={`${exits.length} Holdings / Positions Monitored`} tone="info" />
          <StatusBadge label={`${shorts.length} Short Candidates`} tone="bear" />
        </div>
      </div>

      {/* SECTION 1: ALWAYS SHOW ACTUAL HOLDINGS & POSITIONS EXIT MONITORING (Section 9.3) */}
      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          1. Actual Groww Holdings &amp; Open Positions — Exit &amp; Risk Monitoring
        </h2>
        {exits.length === 0 ? (
          <Card className="p-4 text-xs text-slate-400">No actual Groww holdings or open positions currently synced.</Card>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {exits.map((h) => (
              <Card key={`${h.type}-${h.symbol}`} className="p-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Link href={`/stock/${encodeURIComponent(h.symbol)}`} className="font-semibold text-sm text-sky-400 hover:underline">
                    {h.display_name || h.symbol}
                  </Link>
                  <StatusBadge label={h.classification || h.status} tone="warn" />
                </div>
                <div className="grid grid-cols-4 gap-2 text-xs font-mono">
                  <div>
                    <span className="text-slate-500 block text-[10px]">Qty</span>
                    {h.quantity}
                  </div>
                  <div>
                    <span className="text-slate-500 block text-[10px]">Avg Buy</span>
                    {formatINR(h.average_price)}
                  </div>
                  <div>
                    <span className="text-slate-500 block text-[10px]">LTP</span>
                    {h.reference_price != null ? formatINR(h.reference_price) : "N/A"}
                  </div>
                  <div>
                    <span className="text-slate-500 block text-[10px]">Return</span>
                    <span className={h.pnl_pct != null && h.pnl_pct >= 0 ? "text-emerald-400" : "text-rose-400"}>
                      {h.pnl_pct != null ? formatPct(h.pnl_pct) : "N/A"}
                    </span>
                  </div>
                </div>
                {h.risk_flags?.length > 0 && (
                  <div className="rounded bg-amber-500/10 border border-amber-500/30 px-2.5 py-1.5 text-[11px] text-amber-300">
                    {h.risk_flags.join(" · ")}
                  </div>
                )}
                {h.reasons?.length > 0 && (
                  <div className="text-[11px] text-slate-400">{h.reasons[0]}</div>
                )}
                <div className="text-[10px] font-mono text-slate-500">
                  Source: {h.price_source || "groww_readonly_sync"} · Updated: {formatIST(h.observation_timestamp)}
                </div>
              </Card>
            ))}
          </div>
        )}
      </section>

      {/* SECTION 2: NEW INTRADAY CASH-MARKET SHORT CANDIDATES */}
      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          2. New Intraday Short Candidates (MIS Only · Mandatory 15:15 IST Square-Off)
        </h2>
        {shorts.length === 0 ? (
          <EmptyState
            title="WAIT / NO TRADE — Zero New Short Candidates"
            description="No NSE cash equities currently satisfy bearish breakdown rules, volume confirmation, liquidity, and Central Risk Engine approval. Actual holdings exit monitoring remains active above."
          />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {shorts.map((c) => (
              <Card key={c.symbol} className="p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <Link href={`/stock/${encodeURIComponent(c.symbol)}`} className="font-mono text-sm font-bold text-rose-400 hover:underline">
                    {c.company_name} ({c.symbol})
                  </Link>
                  <StatusBadge label={c.status} tone={c.status === "RISK APPROVED" ? "bear" : "warn"} />
                </div>
                <div className="grid grid-cols-4 gap-2 text-xs font-mono">
                  <div>LTP: {formatINR(c.current_ltp)}</div>
                  <div className="text-rose-400">SL: {formatINR(c.stop_loss)}</div>
                  <div className="text-emerald-400">T1: {formatINR(c.target_1)}</div>
                  <div>Qty: {c.quantity_display}</div>
                </div>
                <div className="text-[11px] text-slate-400">
                  Strategy: {c.strategy} · ML: {c.model_status}
                </div>
                {c.rejection_reasons?.[0] && (
                  <div className="text-[11px] text-amber-400">{c.rejection_reasons[0]}</div>
                )}
              </Card>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
