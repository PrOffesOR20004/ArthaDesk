"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

export default function PreMarketIntelligencePage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [activeBucket, setActiveBucket] = useState<"potential_long" | "potential_short" | "avoid_wait">("potential_long");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setErr(null);
    apiFetch(`/api/v1/strategies/premarket?mode=${mode}`)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((e: any) => {
        if (active) setErr(e.message || "Failed to load pre-market intelligence.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [mode, version]);

  const breadth = data?.previous_breadth;
  const phase = data?.market_phase;
  const subphase = phase?.pre_open_subphase_info;
  const wl = data?.watchlists || { potential_long: [], potential_short: [], avoid_wait: [] };
  const activeList: any[] = wl[activeBucket] || [];
  const prevIndicesEntries = Object.entries(data?.previous_indices || {}) as [string, any][];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Pre-Market Intelligence &amp; 09:00–09:15 Call Auction</h1>
          <p className="text-xs text-slate-500">
            Authoritative NSE call-auction sub-phases, previous-session structure (PDH/PDL/S&amp;R), sector leaders &amp; laggards, and pre-open candidate screening.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DataSourceBadge classification={data?.data_mode_info?.badge || "DEMO"} />
          {phase?.display_label && (
            <StatusBadge
              label={`SESSION: ${phase.display_label}`}
              tone={phase.phase === "LIVE_SESSION" ? "bull" : phase.phase === "PRE_OPEN" ? "warn" : "neutral"}
            />
          )}
          <span className="text-[11px] font-mono text-slate-500">
            Generated: {data?.generated_at ? formatIST(data.generated_at) : "—"}
          </span>
        </div>
      </div>

      <DomainBanner
        domain={mode === "GROWW_LIVE" ? "ACTUAL_GROWW" : "DEMO_FEED"}
        message={
          data?.candle_integrity_rule ||
          "No ordinary 1m/5m/15m OHLCV candles are created from pre-open indicative prices. Continuous candles begin strictly at 09:15:00 IST. A gap-up is NOT an automatic BUY and a gap-down is NOT an automatic SHORT."
        }
      />

      {/* Explicit Separation: Previous-Session Close Reference vs Current Pre-Open Call Auction */}
      <Card className="p-3.5 border-amber-500/35 bg-amber-500/[0.06] text-xs space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-semibold text-amber-500">
            Data Separation Disclosure: Previous-Session Reference vs Current Pre-Open Auction
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge label="PREV SESSION REF: AVAILABLE" tone="info" />
            <StatusBadge
              label={subphase ? "LIVE AUCTION IEP: CHECK PROVIDER" : "LIVE AUCTION IEP / IEQ: UNAVAILABLE"}
              tone="warn"
            />
          </div>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-300">
          Prices and PDH/PDL shown below are <strong>previous-session close references</strong> — they are NOT labelled as live pre-open auction ticks. Indicative Equilibrium Price (IEP), Indicative Equilibrium Quantity (IEQ), and pre-open buy/sell order-book imbalance are explicitly marked <code>UNAVAILABLE</code> unless supplied by an active 09:00–09:15 IST exchange auction feed.
        </p>
      </Card>

      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">NSE Equity Pre-Open Call Auction Schedule (Asia/Kolkata)</h2>
          {subphase ? (
            <StatusBadge label={`ACTIVE AUCTION: ${subphase.label}`} tone="warn" />
          ) : (
            <span className="text-[11px] font-mono text-slate-500">Outside 09:00–09:15 IST pre-open window</span>
          )}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
          {(data?.pre_open_auction_schedule || []).map((slot: any) => (
            <div
              key={slot.window_ist}
              className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0d121c] p-3"
            >
              <div className="font-mono text-[11px] font-bold text-amber-500">{slot.window_ist} IST</div>
              <div className="mt-1 font-medium text-slate-900 dark:text-slate-100">{slot.phase}</div>
            </div>
          ))}
        </div>
      </Card>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {prevIndicesEntries.map(([sym, idx]) => (
          <MetricCard
            key={sym}
            label={`${sym} (Prev / Ref)`}
            value={idx?.value ? formatINR(idx.value) : "N/A"}
            sub={
              idx?.change_pct !== null && idx?.change_pct !== undefined
                ? `${Number(idx.change_pct) >= 0 ? "+" : ""}${Number(idx.change_pct).toFixed(2)}% · ${idx.data_classification || idx.source || "—"}`
                : idx?.status || "Unavailable"
            }
            tone={idx?.value ? (Number(idx.change_pct || 0) >= 0 ? "bull" : "bear") : "neutral"}
          />
        ))}
        <MetricCard
          label="Previous-Session Breadth"
          value={breadth && breadth.covered_count > 0 ? `${breadth.advancing ?? "N/A"} Adv / ${breadth.declining ?? "N/A"} Dec` : "N/A"}
          sub={breadth ? `Coverage: ${breadth.covered_count}/${breadth.universe_total} (${breadth.coverage_pct}%) · A/D: ${breadth.ad_ratio ?? "N/A"}` : "Loading..."}
          tone="info"
        />
        <MetricCard
          label="Candidate Watchlists"
          value={`${wl.potential_long.length}L · ${wl.potential_short.length}S · ${wl.avoid_wait.length}W`}
          sub="Long / Short / Avoid-Wait"
          tone="warn"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4 space-y-2.5">
          <h2 className="text-sm font-semibold text-emerald-500">Previous-Session Sector Leaders</h2>
          <div className="space-y-2 text-xs">
            {(data?.sector_leaders || []).map((s: any) => (
              <div key={s.sector} className="flex items-center justify-between rounded border border-slate-200 dark:border-slate-800 px-3 py-2">
                <div>
                  <div className="font-semibold">{s.sector}</div>
                  <div className="text-[10px] font-mono text-slate-500">{s.covered_stocks ?? 0} stocks covered</div>
                </div>
                <span className={`font-mono font-bold ${Number(s.avg_change_pct) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {Number(s.avg_change_pct) >= 0 ? "+" : ""}{Number(s.avg_change_pct).toFixed(2)}%
                </span>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-4 space-y-2.5">
          <h2 className="text-sm font-semibold text-rose-500">Previous-Session Sector Laggards</h2>
          <div className="space-y-2 text-xs">
            {(data?.sector_laggards || []).map((s: any) => (
              <div key={s.sector} className="flex items-center justify-between rounded border border-slate-200 dark:border-slate-800 px-3 py-2">
                <div>
                  <div className="font-semibold">{s.sector}</div>
                  <div className="text-[10px] font-mono text-slate-500">{s.covered_stocks ?? 0} stocks covered</div>
                </div>
                <span className={`font-mono font-bold ${Number(s.avg_change_pct) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {Number(s.avg_change_pct) >= 0 ? "+" : ""}{Number(s.avg_change_pct).toFixed(2)}%
                </span>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-4 space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">External Context Disclosure</h2>
            <DataSourceBadge classification="UNAVAILABLE" />
          </div>
          <div className="space-y-1.5 text-[11px]">
            {Object.entries(data?.external_context_honesty || {}).map(([key, val]) => (
              <div key={key} className="rounded border border-slate-200 dark:border-slate-800/80 px-2.5 py-1.5">
                <div className="font-mono uppercase text-[10px] text-slate-500">{key.replace(/_/g, " ")}</div>
                <div className="text-slate-600 dark:text-slate-300 mt-0.5">{String(val)}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-3">
          <div>
            <h2 className="text-sm font-semibold">Pre-Open Candidate Watchlists (Traceable Source, Levels &amp; Missing Data)</h2>
            <p className="text-[11px] text-slate-500">Requires post-09:15 regular-session completed-candle confirmation before any trade plan is approved.</p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <button type="button" onClick={() => setActiveBucket("potential_long")} className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${activeBucket === "potential_long" ? "bg-emerald-600 text-white" : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300"}`}>
              Potential LONG ({wl.potential_long.length})
            </button>
            <button type="button" onClick={() => setActiveBucket("potential_short")} className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${activeBucket === "potential_short" ? "bg-rose-600 text-white" : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300"}`}>
              Potential SHORT ({wl.potential_short.length})
            </button>
            <button type="button" onClick={() => setActiveBucket("avoid_wait")} className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${activeBucket === "avoid_wait" ? "bg-amber-600 text-white" : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300"}`}>
              AVOID / WAIT ({wl.avoid_wait.length})
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 dark:border-slate-800 font-mono text-[11px] uppercase text-slate-500">
              <tr>
                <th className="py-2 pr-3">Symbol</th>
                <th className="py-2 pr-3">Sector</th>
                <th className="py-2 pr-3 text-right">Prev Close</th>
                <th className="py-2 pr-3 text-right">IEP / Gap</th>
                <th className="py-2 pr-3 text-right">PDH / PDL</th>
                <th className="py-2 pr-3">Quality &amp; Source</th>
                <th className="py-2">Reasoning &amp; Missing Fields</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800/70">
              {activeList.map((c: any) => (
                <tr key={c.symbol} className="align-top">
                  <td className="py-2.5 pr-3 font-mono font-bold">
                    <Link href={`/stock/${c.symbol}`} className="text-sky-500 hover:underline">{c.symbol}</Link>
                    <div className="mt-1">
                      <StatusBadge label={c.bucket} tone={c.bucket === "POTENTIAL LONG" ? "bull" : c.bucket === "POTENTIAL SHORT" ? "bear" : "warn"} />
                    </div>
                  </td>
                  <td className="py-2.5 pr-3 text-slate-500">{c.sector}</td>
                  <td className="py-2.5 pr-3 text-right font-mono">{c.prev_adjusted_close ? formatINR(c.prev_adjusted_close) : "N/A"}</td>
                  <td className="py-2.5 pr-3 text-right font-mono">{c.iep ? `${formatINR(c.iep)} (${c.overnight_gap_pct >= 0 ? "+" : ""}${c.overnight_gap_pct}%)` : "IEP UNAVAILABLE"}</td>
                  <td className="py-2.5 pr-3 text-right font-mono text-[11px]">
                    <div>PDH: {c.pdh ? formatINR(c.pdh) : "N/A"}</div>
                    <div>PDL: {c.pdl ? formatINR(c.pdl) : "N/A"}</div>
                  </td>
                  <td className="py-2.5 pr-3 font-mono text-[10px]">
                    <StatusBadge
                      label={c.iep ? "PRE_OPEN_IEP_AVAILABLE" : "PREV_SESSION_CLOSE_ONLY"}
                      tone={c.iep ? "bull" : "warn"}
                    />
                    <div className="mt-1 text-slate-500">{c.source}</div>
                    <div className="text-slate-500">{c.timestamp ? formatIST(c.timestamp) : "—"}</div>
                  </td>
                  <td className="py-2.5 space-y-1 max-w-md">
                    {(c.reasons || []).map((r: string, i: number) => (
                      <div key={i} className="text-slate-700 dark:text-slate-200">{r}</div>
                    ))}
                    {(c.missing_information || []).length > 0 && (
                      <div className="text-[10px] font-mono text-amber-500">Missing: {(c.missing_information || []).join(", ")}</div>
                    )}
                  </td>
                </tr>
              ))}
              {!loading && activeList.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-slate-500">No symbols currently in {activeBucket.replace("_", " ").toUpperCase()}.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
