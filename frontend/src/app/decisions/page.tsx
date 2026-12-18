"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, EmptyState, MetricCard, StatusBadge } from "@/components/ui";

const CLASSIFICATIONS = [
  "CONSIDER",
  "WATCH",
  "HOLD / REVIEW",
  "NO TRADE",
  "AVOID",
  "INSUFFICIENT DATA",
] as const;

function classTone(cls: string): "bull" | "bear" | "warn" | "info" | "neutral" {
  if (cls === "CONSIDER") return "bull";
  if (cls === "WATCH") return "info";
  if (cls === "HOLD / REVIEW") return "warn";
  if (cls === "AVOID") return "bear";
  return "neutral";
}

export default function StockDecisionIntelligencePage() {
  const { mode, version } = useDataMode();
  const [interval, setInterval] = useState("5m");
  const [filterCls, setFilterCls] = useState<string>("ALL");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ mode, interval, stage: "1" });
      if (filterCls !== "ALL") qs.set("classification", filterCls);
      const res = await apiFetch(`/api/v1/intelligence/decisions?${qs.toString()}`);
      setData(res);
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [mode, interval, filterCls]);

  useEffect(() => {
    load();
  }, [load, version]);

  const counts = data?.summary_counts || {};
  const decisions = data?.decisions || [];

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Stock Decision Intelligence Engine</h1>
            <DataSourceBadge classification={mode} />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Consistent 7-factor evaluation (Trend · Momentum · Volume · Regime · Relative Strength · Liquidity · Central Risk Veto) with explainable reasons and zero fabricated fundamentals.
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
            Refresh
          </button>
        </div>
      </div>

      {/* Regulatory & Non-Probability Disclosure */}
      <Card className="p-3.5 border-amber-500/35 bg-amber-500/5 text-xs flex items-start gap-2.5">
        <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <div className="font-mono font-bold text-amber-500 uppercase">
            Personal Research Engine · Not SEBI Investment Advice · Score ≠ Probability of Profit
          </div>
          <p className="text-slate-600 dark:text-slate-300 mt-0.5">
            {data?.disclaimer ||
              "Personal analytical evaluation only — not SEBI-registered investment advice, not a probability of profit, and live order placement is disabled (LIVE_ORDER_EXECUTION_ENABLED=false)."}
          </p>
        </div>
      </Card>

      {/* 6 Classification Filter Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {CLASSIFICATIONS.map((cls) => (
          <button
            key={cls}
            type="button"
            onClick={() => setFilterCls(filterCls === cls ? "ALL" : cls)}
            className={`text-left transition rounded-xl ${filterCls === cls ? "ring-2 ring-emerald-500" : ""}`}
          >
            <MetricCard
              label={cls}
              value={String(counts[cls] ?? 0)}
              sub={`Regime: ${data?.nifty_regime || "UNCERTAIN"}`}
              tone={classTone(cls)}
            />
          </button>
        ))}
      </div>

      {!decisions.length ? (
        <Card className="p-6">
          <EmptyState
            title="No Evaluated Stocks Match This Filter"
            description={`Active mode ${mode} currently shows ${counts["INSUFFICIENT DATA"] ?? 0} stocks with insufficient data. Switch to DEMO FEED to evaluate real delayed Yahoo Finance observations.`}
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          {decisions.map((d: any) => (
            <Card key={d.symbol} className="p-4 space-y-3.5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      href={`/stock/${encodeURIComponent(d.symbol)}`}
                      className="font-mono text-base font-bold text-emerald-500 hover:underline"
                    >
                      {d.symbol}
                    </Link>
                    <StatusBadge label={d.exchange} tone="neutral" />
                    <StatusBadge label={d.sector} tone="info" />
                    <StatusBadge label={d.classification} tone={classTone(d.classification)} />
                    {!d.live_actionable && <StatusBadge label="LIVE: WAIT / NO TRADE" tone="warn" />}
                  </div>
                  <div className="text-xs text-slate-400 mt-0.5">{d.company_name}</div>
                </div>
                <div className="text-right font-mono">
                  <div className="text-sm font-bold">{d.reference_price ? formatINR(d.reference_price) : "N/A"}</div>
                  <div className="text-[10px] text-slate-500">
                    Composite: <strong className="text-slate-300">{d.composite_score ?? "N/A"}</strong> · Quality:{" "}
                    <strong>{d.data_quality}</strong>
                  </div>
                </div>
              </div>

              {/* Provenance Strip */}
              <div className="flex flex-wrap gap-x-3 gap-y-1 text-[10px] font-mono text-slate-500 border-y border-slate-200 dark:border-slate-800 py-1.5">
                <span>Provider: {d.provider}</span>
                <span>TF: {d.analysis_timeframe}</span>
                <span>Obs: {formatIST(d.observation_timestamp)}</span>
                <span>Ret: {formatIST(d.retrieval_timestamp)}</span>
                <span>Risk Veto: {d.risk_veto_passed ? "PASSED" : "VETOED"}</span>
              </div>

              {/* 7 Transparent Factor Assessments */}
              {d.factor_assessments && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                  {Object.entries(d.factor_assessments).map(([key, f]: [string, any]) => (
                    <div
                      key={key}
                      className="rounded-lg border border-slate-200 dark:border-slate-800/90 bg-slate-50 dark:bg-[#0b0f17] px-2.5 py-1.5"
                    >
                      <div className="flex items-center justify-between font-mono text-[10px]">
                        <span className="uppercase font-bold text-slate-400">{key.replace(/_/g, " ")}</span>
                        <span
                          className={
                            f.score > 0
                              ? "text-emerald-400 font-bold"
                              : f.score < 0
                              ? "text-rose-400 font-bold"
                              : "text-slate-400"
                          }
                        >
                          {f.score > 0 ? `+${f.score}` : f.score} / ±{f.max}
                        </span>
                      </div>
                      <div className="text-slate-600 dark:text-slate-300 mt-0.5 leading-snug">{f.summary}</div>
                    </div>
                  ))}
                </div>
              )}

              {/* Entry / SL / Target Zones (only when supported) */}
              {d.entry_zone && (
                <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 px-3 py-2 font-mono text-[11px] flex flex-wrap gap-x-4 gap-y-1">
                  <span>
                    Entry Zone: <strong>{formatINR(d.entry_zone.min)} – {formatINR(d.entry_zone.max)}</strong>
                  </span>
                  <span>
                    Stop-Loss: <strong className="text-rose-400">{formatINR(d.stop_loss)}</strong>
                  </span>
                  <span>
                    Targets: <strong className="text-emerald-400">{formatINR(d.target_zones?.t1)} / {formatINR(d.target_zones?.t2)}</strong>
                  </span>
                  {d.risk_reward_net && <span>Net R:R: <strong>1:{d.risk_reward_net}</strong></span>}
                </div>
              )}

              {/* Supporting vs Contradicting Reasons */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-[11px]">
                <div>
                  <div className="font-mono text-[10px] font-bold uppercase text-emerald-400 mb-1">
                    Supporting Reasons
                  </div>
                  {(d.supporting_reasons || []).length ? (
                    <ul className="space-y-0.5 text-slate-300">
                      {d.supporting_reasons.map((r: string, i: number) => (
                        <li key={i}>• {r}</li>
                      ))}
                    </ul>
                  ) : (
                    <div className="text-slate-500">None</div>
                  )}
                </div>
                <div>
                  <div className="font-mono text-[10px] font-bold uppercase text-rose-400 mb-1">
                    Contradicting Reasons & Risks
                  </div>
                  {[...(d.contradicting_reasons || []), ...(d.main_risks || [])].length ? (
                    <ul className="space-y-0.5 text-slate-300">
                      {[...(d.contradicting_reasons || []), ...(d.main_risks || [])].slice(0, 5).map((r: string, i: number) => (
                        <li key={i}>• {r}</li>
                      ))}
                    </ul>
                  ) : (
                    <div className="text-slate-500">None</div>
                  )}
                </div>
              </div>

              <div className="text-[10px] text-slate-500 space-y-0.5 border-t border-slate-200 dark:border-slate-800 pt-2">
                <div>
                  <strong className="text-slate-400">Conditions to Change:</strong>{" "}
                  {(d.conditions_to_change || []).join(" · ")}
                </div>
                <div>
                  <strong className="text-slate-400">Fundamentals:</strong> {d.fundamentals_status}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
