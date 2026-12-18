"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, EmptyState, StatusBadge, stateTone } from "@/components/ui";

export default function OrbStrategyPage() {
  const { mode, version } = useDataMode();
  const [variant, setVariant] = useState<"orb_breakout_v1" | "orb_retest_v1">("orb_breakout_v1");
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch(`/api/v1/strategies/scan?strategy_filter=${variant}&mode=${mode}`)
      .then(setData)
      .catch(() => {});
  }, [variant, mode, version]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">15-Minute Opening Range Breakout (ORB)</h1>
          <p className="text-xs text-slate-500">
            Core strategy: Completed 15-minute Opening Range (09:15–09:30 IST), completed 5-minute confirmation close, verified time-of-day Relative Volume, and separate Retest variant.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setVariant("orb_breakout_v1")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold border ${
              variant === "orb_breakout_v1"
                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400"
                : "border-slate-700 text-slate-400"
            }`}
          >
            Direct Breakout (orb_breakout_v1)
          </button>
          <button
            type="button"
            onClick={() => setVariant("orb_retest_v1")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold border ${
              variant === "orb_retest_v1"
                ? "border-sky-500/40 bg-sky-500/15 text-sky-400"
                : "border-slate-700 text-slate-400"
            }`}
          >
            Breakout + Retest (orb_retest_v1)
          </button>
        </div>
      </div>

      {/* Signal Safety Banner */}
      {data?.signal_safety_notice && (
        <DomainBanner domain={mode === "SIMULATION" ? "SIMULATION" : "DEMO_FEED"} message={data.signal_safety_notice} />
      )}

      {/* Deterministic Rules Strip */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
        <Card className="p-3.5">
          <div className="font-mono text-[10px] uppercase text-emerald-400">Rule 1 · Opening Range</div>
          <div className="mt-1 font-medium">Completed 09:15–09:30 IST</div>
          <p className="mt-1 text-slate-500">Requires all 3 completed 5m bars. Never evaluates an incomplete OR candle.</p>
        </Card>
        <Card className="p-3.5">
          <div className="font-mono text-[10px] uppercase text-sky-400">Rule 2 · 5m Confirmation</div>
          <div className="mt-1 font-medium">Completed 5m Close Beyond ORH/ORL</div>
          <p className="mt-1 text-slate-500">Intrabar wicks are rejected as INVALIDATED. Extension capped at 1.2%.</p>
        </Card>
        <Card className="p-3.5">
          <div className="font-mono text-[10px] uppercase text-amber-400">Rule 3 · Volume Validation</div>
          <div className="mt-1 font-medium">Time-of-Day Relative Volume</div>
          <p className="mt-1 text-slate-500">Observed vol / historical baseline. Missing volume fails closed (never inferred from LTP ticks).</p>
        </Card>
        <Card className="p-3.5">
          <div className="font-mono text-[10px] uppercase text-rose-400">Rule 4 · Risk Veto</div>
          <div className="mt-1 font-medium">Net R:R ≥ 1:2 After Indian Costs</div>
          <p className="mt-1 text-slate-500">Stop at OR Midpoint / Opposite OR / Retest Swing. Central Risk Veto holds final authority.</p>
        </Card>
      </div>

      {!data?.candidates?.length ? (
        <EmptyState
          title="No Stored 5-Minute Candles for ORB Evaluation Yet"
          description={data?.empty_state_reason || "Sync genuine 5-minute Groww historical candles to inspect ORH, ORL, midpoint, breakout confirmations, and retest zones."}
          action={
            <div className="flex gap-2">
              <Link href="/groww-connection" className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white">
                Sync Groww 5m Candles
              </Link>
              <Link href="/replay" className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-semibold">
                Open Market Replay Lab
              </Link>
            </div>
          }
        />
      ) : (
        <div className="space-y-3">
          {data.candidates.map((c: any) => {
            const strat = c.primary_strategy;
            const orBox = strat.metadata?.opening_range;
            return (
              <Card key={c.symbol} className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-3">
                    <Link href={`/stock/${c.symbol}`} className="font-mono text-base font-bold text-sky-400 hover:underline">
                      {c.symbol}
                    </Link>
                    <DataSourceBadge classification={c.data_classification || mode} />
                    <StatusBadge label={strat.direction} tone={stateTone(strat.direction)} />
                    <StatusBadge label={strat.evaluated_rule_state || strat.state} tone={stateTone(strat.state)} />
                    {!strat.live_actionable && <StatusBadge label="LIVE: WAIT / NO TRADE" tone="warn" />}
                  </div>
                  {strat.status_banner && (
                    <span className="font-mono text-[11px] text-amber-400">{strat.status_banner}</span>
                  )}
                </div>
                <div className="mt-3 grid grid-cols-2 sm:grid-cols-6 gap-2 text-xs font-mono">
                  <div>ORH: {formatINR(orBox?.orh)}</div>
                  <div>ORL: {formatINR(orBox?.orl)}</div>
                  <div>MID: {formatINR(orBox?.midpoint)}</div>
                  <div>Entry: {formatINR(strat.entry_reference)}</div>
                  <div className="text-rose-400">Stop: {formatINR(strat.stop_loss)}</div>
                  <div className="text-emerald-400">T2: {formatINR(strat.target_2)}</div>
                </div>
                <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
                  {strat.confirmations_passed.map((p: string, i: number) => (
                    <span key={i} className="rounded bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 text-emerald-300">
                      ✓ {p}
                    </span>
                  ))}
                  {strat.confirmations_failed.map((f: string, i: number) => (
                    <span key={i} className="rounded bg-rose-500/10 border border-rose-500/20 px-2 py-0.5 text-rose-300">
                      ✕ {f}
                    </span>
                  ))}
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
