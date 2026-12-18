"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, formatINR } from "@/lib/api";
import { Card, MetricCard, StatusBadge } from "@/components/ui";

export default function PerformanceAnalyticsPage() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/v1/workspace/analytics").then(setData);
  }, []);

  const sections = [
    { key: "actual_groww", title: "Actual Groww Realised Performance", badge: "ACTUAL GROWW", tone: "info" as const },
    { key: "manual_actual_unverified", title: "Manual Trade Records (Not Broker-Verified)", badge: "MANUAL UNVERIFIED", tone: "neutral" as const },
    { key: "paper_simulated", title: "Paper-Trading Simulator Performance", badge: "PAPER / SIMULATED", tone: "warn" as const },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Performance Analytics</h1>
        <p className="text-xs text-slate-500">
          {data?.strict_separation_notice || "Actual Groww, Manual Unverified, Paper Simulated, and Backtest datasets are strictly separated."}
        </p>
      </div>

      {sections.map((sec) => {
        const s = data?.[sec.key];
        return (
          <Card key={sec.key} className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">{sec.title}</h2>
              <StatusBadge label={sec.badge} tone={sec.tone} />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
              <MetricCard label="Closed Trades" value={String(s?.total_trades ?? 0)} sub={`W: ${s?.winners ?? 0} / L: ${s?.losers ?? 0}`} />
              <MetricCard label="Win Rate" value={s?.win_rate !== null && s?.win_rate !== undefined ? `${s.win_rate}%` : "—"} />
              <MetricCard label="Net P&L" value={formatINR(s?.net_pnl)} tone={(s?.net_pnl || 0) >= 0 ? "bull" : "bear"} sub={`Gross: ${formatINR(s?.gross_pnl)}`} />
              <MetricCard label="Profit Factor" value={s?.profit_factor !== null && s?.profit_factor !== undefined ? String(s.profit_factor) : "—"} sub={`Expectancy: ${formatINR(s?.expectancy)}`} />
              <MetricCard label="Charges Paid" value={formatINR(s?.total_charges)} tone="warn" sub={s?.rule_adherence_pct !== null && s?.rule_adherence_pct !== undefined ? `Rule adherence: ${s.rule_adherence_pct}%` : undefined} />
            </div>
          </Card>
        );
      })}
    </div>
  );
}
