"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge, stateTone } from "@/components/ui";

const SECTORS = ["", "Banking", "Financial Services", "IT", "Automobile", "Pharma", "FMCG", "Metals", "Energy", "Realty", "Infrastructure"];

export default function StockScreenerPage() {
  const { mode, version } = useDataMode();
  const [stage, setStage] = useState(1);
  const [sector, setSector] = useState("");
  const [search, setSearch] = useState("");
  const [minChg, setMinChg] = useState("");
  const [data, setData] = useState<any>(null);

  const load = async () => {
    const params = new URLSearchParams({ stage: String(stage), mode });
    if (sector) params.set("sector", sector);
    if (search.trim()) params.set("search", search.trim());
    if (minChg.trim()) params.set("min_change_pct", minChg.trim());
    try {
      const res = await apiFetch(`/api/v1/market/screener?${params.toString()}`);
      setData(res);
    } catch {
      // handled gracefully
    }
  };

  useEffect(() => {
    load();
  }, [stage, sector, mode, version]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Stock Screener</h1>
          <p className="text-xs text-slate-500">
            Progressive NSE cash universe coverage — exact counts & coverage disclosed, never misrepresented.
          </p>
        </div>
        <div className="flex items-center gap-2 font-mono text-xs text-slate-500 dark:text-slate-400">
          <DataSourceBadge classification={data?.data_mode_info?.badge || mode} />
          <span>
            {data?.universe_label || "—"} · Covered ({mode.replace("_", " ")}): {data?.live_data_covered ?? 0}/{data?.universe_total ?? 0}
          </span>
        </div>
      </div>

      <Card className="p-3.5 flex flex-wrap items-end gap-3">
        <div>
          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Universe Stage</label>
          <select value={stage} onChange={(e) => setStage(Number(e.target.value))} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-1.5 text-xs">
            <option value={1}>Stage 1 — NIFTY 50</option>
            <option value={2}>Stage 2 — NIFTY 100</option>
            <option value={3}>Stage 3 — NIFTY 200</option>
            <option value={4}>Stage 4 — NIFTY 500</option>
            <option value={5}>Stage 5 — All Groww NSE Cash</option>
          </select>
        </div>
        <div>
          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Sector</label>
          <select value={sector} onChange={(e) => setSector(e.target.value)} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-1.5 text-xs">
            {SECTORS.map((s) => (
              <option key={s} value={s}>{s || "All Sectors"}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Min % Change</label>
          <input type="number" step="0.1" value={minChg} onChange={(e) => setMinChg(e.target.value)} placeholder="e.g. 1.0" className="w-28 rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 text-xs font-mono" />
        </div>
        <div className="flex-1 min-w-[180px]">
          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Symbol / Company</label>
          <input type="text" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter symbol..." className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 text-xs" />
        </div>
        <button type="button" onClick={load} className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500">
          Apply Filters
        </button>
      </Card>

      <div className="sm:hidden text-right text-[10px] font-mono text-slate-500">Swipe table horizontally for LTP & quality columns →</div>
      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Symbol</th>
              <th className="px-4 py-2.5">Company</th>
              <th className="px-4 py-2.5">Sector</th>
              <th className="px-4 py-2.5 text-right">LTP</th>
              <th className="px-4 py-2.5 text-right">Change %</th>
              <th className="px-4 py-2.5 text-right">Volume</th>
              <th className="px-4 py-2.5">Data Quality / Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-800/70">
            {(data?.items || []).map((row: any) => (
              <tr key={row.symbol} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                <td className="px-4 py-2.5 font-mono font-bold">
                  <Link href={`/stock/${row.symbol}`} className="text-sky-400 hover:underline">
                    {row.symbol}
                  </Link>
                </td>
                <td className="px-4 py-2.5 text-slate-400">{row.company_name}</td>
                <td className="px-4 py-2.5">{row.sector}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">{row.ltp !== null ? formatINR(row.ltp) : "—"}</td>
                <td className={`px-4 py-2.5 text-right font-mono tabular-nums ${(row.change_pct || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {row.change_pct !== null ? formatPct(row.change_pct) : "—"}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">{row.volume !== null ? row.volume.toLocaleString("en-IN") : "—"}</td>
                <td className="px-4 py-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <DataSourceBadge classification={row.data_classification || "UNAVAILABLE"} />
                    <StatusBadge label={row.quality_status} tone={stateTone(row.quality_status)} />
                  </div>
                  {row.timestamp && (
                    <div className="mt-0.5 font-mono text-[10px] text-slate-500">{formatIST(row.timestamp)}</div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
