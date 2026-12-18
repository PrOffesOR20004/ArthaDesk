"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge, stateTone } from "@/components/ui";

export default function SectorAnalyserPage() {
  const { mode, version } = useDataMode();
  const [data, setData] = useState<any>(null);
  const [filter, setFilter] = useState<string>("ALL");
  const [selectedSector, setSelectedSector] = useState<any>(null);

  useEffect(() => {
    apiFetch(`/api/v1/market/sectors?mode=${mode}`)
      .then((res) => {
        setData(res);
        if (res.sectors?.length) setSelectedSector(res.sectors[0]);
      })
      .catch(() => {});
  }, [mode, version]);

  const sectors = (data?.sectors || []).filter((s: any) =>
    filter === "ALL" ? true : s.momentum_state === filter
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Sector Analyser & Rotation</h1>
            <DataSourceBadge classification={data?.data_mode_info?.badge || mode} />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Independent sector-rotation analysis ({data?.data_mode_info?.provider_name || "—"}). Constituent mapping date:{" "}
            <span className="font-mono text-slate-700 dark:text-slate-300">{data?.constituent_source_date || "—"}</span>
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {["ALL", "STRONGEST", "IMPROVING", "WEAKENING", "WEAKEST", "UNAVAILABLE"].map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-mono border transition ${
                filter === f
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400"
                  : "border-slate-200 dark:border-slate-800 text-slate-500 hover:text-slate-200"
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-3">
          {sectors.map((sec: any) => {
            const active = selectedSector?.sector === sec.sector;
            return (
              <button
                key={sec.sector}
                type="button"
                onClick={() => setSelectedSector(sec)}
                className={`text-left rounded-xl border p-4 transition ${
                  active
                    ? "border-emerald-500/50 bg-emerald-500/5 dark:bg-[#131b29]"
                    : "border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f141e] hover:border-slate-600"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold">{sec.sector}</span>
                  <StatusBadge label={sec.momentum_state} tone={stateTone(sec.momentum_state)} />
                </div>
                <div className="mt-3 flex items-baseline justify-between font-mono">
                  <span
                    className={`text-lg font-bold ${
                      sec.avg_change_pct === null
                        ? "text-slate-500"
                        : sec.avg_change_pct >= 0
                        ? "text-emerald-400"
                        : "text-rose-400"
                    }`}
                  >
                    {sec.avg_change_pct !== null ? formatPct(sec.avg_change_pct) : "No Live Quotes"}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    RS vs NIFTY: {sec.relative_strength_vs_nifty !== null ? formatPct(sec.relative_strength_vs_nifty) : "—"}
                  </span>
                </div>
                <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500 font-mono">
                  <span>
                    Covered: {sec.constituents_covered}/{sec.constituents_total}
                  </span>
                  <span>
                    {sec.constituents_covered > 0 ? (
                      <>
                        <span className="text-emerald-400">{sec.advancing}↑</span> /{" "}
                        <span className="text-rose-400">{sec.declining}↓</span>
                      </>
                    ) : (
                      <span>N/A</span>
                    )}
                  </span>
                </div>
              </button>
            );
          })}
        </div>

        {/* Constituent Drill-Down Panel */}
        <Card className="p-4 h-fit sticky top-16">
          <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
            <div>
              <h2 className="text-sm font-semibold">{selectedSector?.sector || "Select a Sector"}</h2>
              <p className="text-[11px] text-slate-500">
                Click any constituent for independent stock & ORB validation
              </p>
            </div>
            {selectedSector && (
              <StatusBadge
                label={`${selectedSector.constituents_total} Stocks`}
                tone="info"
              />
            )}
          </div>
          <div className="mt-3 divide-y divide-slate-200 dark:divide-slate-800/70">
            {(selectedSector?.constituents || []).map((c: any) => (
              <Link
                key={c.symbol}
                href={`/stock/${c.symbol}`}
                className="flex items-center justify-between py-2.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800/40 px-2 rounded transition"
              >
                <div>
                  <div className="font-mono font-bold">{c.symbol}</div>
                  <div className="text-[11px] text-slate-500 truncate max-w-[180px]">{c.company_name}</div>
                </div>
                <div className="text-right font-mono tabular-nums">
                  <div>{c.ltp !== null ? formatINR(c.ltp) : "—"}</div>
                  <div className={c.change_pct === null ? "text-slate-500 text-[10px]" : c.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"}>
                    {c.change_pct !== null ? formatPct(c.change_pct) : "Awaiting quote"}
                  </div>
                  {c.timestamp && (
                    <div className="text-[9px] text-slate-500">{formatIST(c.timestamp)}</div>
                  )}
                </div>
              </Link>
            ))}
          </div>
          <p className="mt-3 text-[11px] text-slate-500 border-t border-slate-800/70 pt-2">
            {data?.workflow_note}
          </p>
        </Card>
      </div>
    </div>
  );
}
