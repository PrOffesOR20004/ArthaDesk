"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, EmptyState, StatusBadge, stateTone } from "@/components/ui";

export default function ShortTermOpportunitiesPage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch(`/api/v1/strategies/short-term?mode=${mode}`).then(setData).catch(() => {});
  }, [mode, version]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Short-Term Opportunities (Same Day to 2 Trading Days)</h1>
        <p className="text-xs text-slate-500">
          Dedicated delivery-only swing/momentum module strictly separated from intraday ORB signals and P&L.
        </p>
      </div>

      <DomainBanner
        domain="SHORT_TERM_DELIVERY"
        message="Overnight shorting is prohibited in this release (Spec §32). Includes overnight global gap risk, earnings check, and delivery STT/DP cost awareness."
      />

      {!data?.opportunities?.length ? (
        <EmptyState
          title="No Daily Historical Candles Synced Yet"
          description="Sync daily (1d) Groww historical candles for NIFTY 50 equities to scan 1-to-2-day delivery setups with transparent stop, target, and overnight risk disclosure."
          action={
            <Link href="/groww-connection" className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white">
              Sync Daily Groww Candles
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.opportunities.map((op: any) => (
            <Card key={op.instrument} className="p-4 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <Link href={`/stock/${op.instrument}`} className="font-mono text-base font-bold text-emerald-400 hover:underline">
                  {op.instrument}
                </Link>
                <div className="flex flex-wrap items-center gap-1.5">
                  <DataSourceBadge classification={op.data_classification || mode} />
                  <StatusBadge label={op.evaluated_rule_state || op.state} tone={stateTone(op.state)} />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2 font-mono">
                <div>Entry: {formatINR(op.entry_reference)}</div>
                <div className="text-rose-400">Stop: {formatINR(op.stop_loss)}</div>
                <div className="text-emerald-400">Target: {formatINR(op.target_2)}</div>
              </div>
              <ul className="text-[11px] text-slate-400 space-y-1">
                {(op.metadata?.overnight_risks || []).map((r: string, i: number) => (
                  <li key={i}>• {r}</li>
                ))}
              </ul>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
