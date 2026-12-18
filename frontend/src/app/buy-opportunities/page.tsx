"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, EmptyState, StatusBadge } from "@/components/ui";

export default function BuyOpportunitiesPage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch(`/api/v1/candidates?mode=${mode}`).then(setData).catch(() => {});
  }, [mode, version]);

  const buys: any[] = data?.buy_candidates || [];
  const watches: any[] = (data?.watch_candidates || []).filter((w: any) => w.direction === "LONG");

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-emerald-400">Buy Opportunities</h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Powered by the single authoritative Central Candidate &amp; Risk Engine. Separates rule-confirmed setups from economically validated ML approval (manual Groww execution only).
          </p>
        </div>
        <StatusBadge label={`${buys.length} Long Candidates · ${watches.length} Watch`} tone="bull" />
      </div>

      {buys.length === 0 ? (
        <EmptyState
          title="WAIT / NO TRADE — Zero Qualifying Long Candidates"
          description="No NSE stocks currently pass completed-candle confirmation, volume checks, risk veto, and model governance gates. ArthaDesk never manufactures BUY signals."
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {buys.map((c) => (
            <Card key={c.symbol} className="p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link href={`/stock/${encodeURIComponent(c.symbol)}`} className="font-mono text-sm font-bold text-emerald-400 hover:underline">
                  {c.company_name} ({c.symbol})
                </Link>
                <StatusBadge label={c.status} tone={c.status === "RISK APPROVED" ? "bull" : "warn"} />
              </div>
              <div className="grid grid-cols-4 gap-2 text-xs font-mono">
                <div>LTP: {formatINR(c.current_ltp)}</div>
                <div className="text-rose-400">SL: {formatINR(c.stop_loss)}</div>
                <div className="text-emerald-400">T1: {formatINR(c.target_1)}</div>
                <div>Qty: {c.quantity_display}</div>
              </div>
              <div className="text-[11px] text-slate-400">
                Strategy: {c.strategy} · Net R:R: {c.net_rr_after_fees ?? "—"} · ML: {c.model_status}
              </div>
              {c.rejection_reasons?.[0] && (
                <div className="text-[11px] text-amber-400">{c.rejection_reasons[0]}</div>
              )}
              <div className="text-[10px] font-mono text-slate-500">
                Provider: {c.provider} · Updated: {formatIST(c.provider_timestamp)}
              </div>
            </Card>
          ))}
        </div>
      )}

      {watches.length > 0 && (
        <section className="space-y-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Long Watchlist (Developing Setups)</h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {watches.slice(0, 6).map((w) => (
              <Card key={w.symbol} className="p-3 space-y-1 text-xs">
                <div className="flex items-center justify-between">
                  <Link href={`/stock/${encodeURIComponent(w.symbol)}`} className="font-mono font-bold text-sky-400 hover:underline">
                    {w.symbol}
                  </Link>
                  <span className="font-mono">{formatINR(w.current_ltp)}</span>
                </div>
                <div className="text-[11px] text-slate-400 truncate">{w.supporting_reasons?.[0] || "Monitoring trend & volume"}</div>
              </Card>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
