"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, ShieldCheck } from "lucide-react";
import { apiFetch, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, EmptyState, MetricCard, StatusBadge } from "@/components/ui";

const TIERS = ["VERIFIED", "PARTIALLY_VERIFIED", "WARNING", "STALE", "INVALID", "UNAVAILABLE"] as const;

function tierTone(tier: string): "bull" | "bear" | "warn" | "info" | "neutral" {
  if (tier === "VERIFIED") return "bull";
  if (tier === "PARTIALLY_VERIFIED") return "info";
  if (tier === "WARNING" || tier === "STALE") return "warn";
  if (tier === "INVALID") return "bear";
  return "neutral";
}

export default function DataAccuracyCentrePage() {
  const { mode, version } = useDataMode();
  const [interval, setInterval] = useState("5m");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [filterTier, setFilterTier] = useState<string>("ALL");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch(`/api/v1/accuracy/report?mode=${mode}&interval=${interval}&stage=1`);
      setData(res);
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [mode, interval]);

  useEffect(() => {
    load();
  }, [load, version]);

  const counts = data?.summary_counts || {};
  const items = (data?.items || []).filter((it: any) =>
    filterTier === "ALL" ? true : it.quality_classification === filterTier
  );

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Data Accuracy & Validation Centre</h1>
            <DataSourceBadge classification={mode} />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Central pre-analysis gate verifying OHLC integrity, volume honesty, Asia/Kolkata session bounds, gaps, corporate actions, and multi-source agreement.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {["5m", "15m", "1d"].map((iv) => (
            <button
              key={iv}
              type="button"
              onClick={() => setInterval(iv)}
              className={`rounded-md border px-2.5 py-1 font-mono text-xs ${
                interval === iv
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-500 dark:text-emerald-300"
                  : "border-slate-300 dark:border-slate-700 text-slate-500"
              }`}
            >
              {iv}
            </button>
          ))}
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Re-Audit
          </button>
        </div>
      </div>

      {/* Single-Source Honesty Disclosure */}
      <Card className="p-3.5 border-sky-500/30 bg-sky-500/5 text-xs flex items-start gap-2.5">
        <ShieldCheck className="h-4 w-4 text-sky-400 shrink-0 mt-0.5" />
        <div className="space-y-0.5">
          <div className="font-mono font-bold text-sky-600 dark:text-sky-300 uppercase">
            Multi-Source Honesty & Zero-Averaging Policy
          </div>
          <p className="text-slate-600 dark:text-slate-300">
            {data?.single_source_disclosure ||
              "Observations backed by a single provider are explicitly marked SINGLE_SOURCE and are never claimed as independently price-verified across exchanges."}
          </p>
        </div>
      </Card>

      {/* 6 Quality Tier Summary Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {TIERS.map((tier) => (
          <button
            key={tier}
            type="button"
            onClick={() => setFilterTier(filterTier === tier ? "ALL" : tier)}
            className={`text-left transition rounded-xl ${
              filterTier === tier ? "ring-2 ring-emerald-500" : ""
            }`}
          >
            <MetricCard
              label={tier.replace(/_/g, " ")}
              value={String(counts[tier] ?? 0)}
              sub={`of ${data?.universe_checked ?? 0} checked`}
              tone={tierTone(tier)}
            />
          </button>
        ))}
      </div>

      {/* Detailed Instrument Audit Table */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">
            Validated Instruments ({items.length}) {filterTier !== "ALL" && `· Filter: ${filterTier}`}
          </h2>
          <div className="text-[11px] font-mono text-slate-500">
            Generated: {formatIST(data?.generated_at)}
          </div>
        </div>

        {!items.length ? (
          <EmptyState
            title="No Covered Instruments Match This Tier"
            description={`Active mode ${mode} currently has ${counts.UNAVAILABLE ?? 0} unavailable instruments in this universe. Switch to DEMO FEED or sync data to inspect live validation checks.`}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 dark:border-slate-800 font-mono text-[10px] uppercase text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Symbol</th>
                  <th className="py-2 pr-3">Quality Tier</th>
                  <th className="py-2 pr-3">Source Verification</th>
                  <th className="py-2 pr-3 text-right">Candles</th>
                  <th className="py-2 pr-3">OHLC / Vol / TS</th>
                  <th className="py-2 pr-3">Gaps / Zero-Vol</th>
                  <th className="py-2 pr-3">Observation TS (IST)</th>
                  <th className="py-2">Reasons & Warnings</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70">
                {items.map((it: any) => {
                  const chk = it.checks || {};
                  const cmp = chk.source_comparison || {};
                  return (
                    <tr key={`${it.exchange}-${it.symbol}`} className="hover:bg-slate-50 dark:hover:bg-slate-800/30">
                      <td className="py-2.5 pr-3">
                        <Link
                          href={`/stock/${encodeURIComponent(it.symbol)}`}
                          className="font-mono font-bold text-emerald-600 dark:text-emerald-400 hover:underline"
                        >
                          {it.symbol}
                        </Link>
                        <div className="text-[10px] text-slate-500 truncate max-w-[140px]">{it.company_name}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge
                          label={it.quality_classification.replace(/_/g, " ")}
                          tone={tierTone(it.quality_classification)}
                        />
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[11px]">
                        <StatusBadge
                          label={(cmp.status || it.source_verification_label || "SINGLE_SOURCE").replace(/_/g, " ")}
                          tone={cmp.discrepancy_flagged ? "warn" : cmp.status === "MULTI_SOURCE_MATCHED" ? "bull" : "neutral"}
                        />
                        {cmp.pct_diff !== null && cmp.pct_diff !== undefined && (
                          <div className="text-[10px] text-slate-400 mt-0.5">
                            Δ {cmp.pct_diff}% vs {cmp.peer_source}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono">{it.candles_checked ?? 0}</td>
                      <td className="py-2.5 pr-3 font-mono text-[10px]">
                        <span className={chk.ohlc_valid ? "text-emerald-400" : "text-rose-400"}>
                          OHLC:{chk.ohlc_valid ? "OK" : "FAIL"}
                        </span>{" "}
                        ·{" "}
                        <span className={chk.volume_valid ? "text-emerald-400" : "text-rose-400"}>
                          VOL:{chk.volume_valid ? "OK" : "FAIL"}
                        </span>{" "}
                        ·{" "}
                        <span className={chk.timestamps_valid ? "text-emerald-400" : "text-rose-400"}>
                          TS:{chk.timestamps_valid ? "OK" : "FAIL"}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-400">
                        Gaps: {chk.missing_intervals ?? 0} · 0-Vol: {chk.zero_volume_bars ?? 0}
                        {chk.corporate_action_warning && (
                          <div className="text-[10px] text-amber-400">Corp-Action Note</div>
                        )}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[10px] text-slate-400">
                        <div>Obs: {formatIST(it.observation_timestamp)}</div>
                        <div>Ret: {formatIST(it.retrieval_timestamp)}</div>
                      </td>
                      <td className="py-2.5 text-[11px] text-slate-500 dark:text-slate-400 max-w-xs">
                        {(it.reasons || []).map((r: string, i: number) => (
                          <div key={`r-${i}`} className="text-rose-400">• {r}</div>
                        ))}
                        {(it.warnings || []).map((w: string, i: number) => (
                          <div key={`w-${i}`} className="text-amber-400">• {w}</div>
                        ))}
                        {!it.reasons?.length && !it.warnings?.length && (
                          <span className="text-emerald-500">All automated checks passed</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
