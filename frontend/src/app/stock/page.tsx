"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Briefcase, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { apiFetch, formatINR, formatIST, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge } from "@/components/ui";

const FILTER_OPTIONS = [
  { id: "ALL", label: "All NSE Universe" },
  { id: "HOLDINGS", label: "My Groww Holdings & Positions" },
  { id: "FULL_ANALYSIS_AVAILABLE", label: "Full Analysis Available" },
  { id: "PARTIAL_ANALYSIS_AVAILABLE", label: "Partial Data" },
  { id: "LTP_ONLY", label: "LTP Only" },
  { id: "DATA_UNAVAILABLE", label: "Data Unavailable" },
  { id: "MAPPING_ISSUE", label: "Mapping Issue" },
];

export default function IndividualStockDirectoryPage() {
  const { mode, version } = useDataMode();
  const [portfolio, setPortfolio] = useState<any>(null);
  const [cov, setCov] = useState<any>(null);
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("ALL");
  const [page, setPage] = useState(0);
  const pageSize = 30;
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        mode,
        q,
        category: cat,
        sort_by: "priority",
        limit: String(pageSize),
        offset: String(page * pageSize),
      });
      const [pRes, cRes] = await Promise.all([
        apiFetch<any>("/api/v1/portfolio").catch(() => null),
        apiFetch<any>(`/api/v1/market/coverage?${qs.toString()}`),
      ]);
      setPortfolio(pRes);
      setCov(cRes);
    } catch {
      // handled
    } finally {
      setLoading(false);
    }
  }, [mode, q, cat, page]);

  useEffect(() => {
    const t = setTimeout(load, 150);
    return () => clearTimeout(t);
  }, [load, version]);

  const holdings: any[] = portfolio?.holdings || [];
  const openPositions: any[] = portfolio?.open_positions || [];
  const items: any[] = cov?.items || [];
  const total: number = cov?.matched_total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Individual Stock Analysis — Searchable Directory</h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Open any verified NSE cash equity, actual Groww holding, or open position by canonical instrument identity. Distinct ISINs (e.g. JPL vs JIOFIN vs RELIANCE) are never conflated.
          </p>
        </div>
        <div className="font-mono text-xs text-slate-400">
          Eligible NSE EQ: <strong className="text-slate-100">{cov?.coverage_hierarchy?.tier_2_eligible_nse_cash_eq?.toLocaleString("en-IN") ?? "—"}</strong>
          {" · "}Full Analysis: <strong className="text-sky-400">{cov?.availability_categories?.FULL_ANALYSIS_AVAILABLE ?? "—"}</strong>
        </div>
      </div>

      {/* Section 1: My Actual Groww Holdings & Open Positions */}
      <Card className="p-4 space-y-3 border-sky-500/30 bg-sky-500/5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Briefcase className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-semibold">My Actual Groww Holdings &amp; Open Positions ({holdings.length + openPositions.length})</h2>
          </div>
          <Link href="/portfolio" className="text-xs font-mono text-sky-400 hover:underline">
            Full Portfolio Ledger →
          </Link>
        </div>
        {holdings.length === 0 && openPositions.length === 0 ? (
          <div className="text-xs text-slate-400">No Groww holdings or open positions currently synced.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            {holdings.map((h) => (
              <Link
                key={`hold-${h.trading_symbol}`}
                href={`/stock/${encodeURIComponent(h.trading_symbol)}`}
                className="block rounded-lg border border-slate-800 bg-[#0b0f17] p-3 hover:border-sky-500/60 transition"
              >
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="font-mono font-bold text-sm text-sky-400">{h.trading_symbol}</div>
                    <div className="text-[11px] text-slate-300 truncate">{h.company_name}</div>
                  </div>
                  <StatusBadge label={h.concentration_breached ? `WEIGHT ${h.market_value_weight_pct}% (HIGH)` : `HELD · ${h.quantity}`} tone={h.concentration_breached ? "warn" : "info"} />
                </div>
                <div className="mt-2 grid grid-cols-3 gap-2 font-mono text-[11px]">
                  <div>
                    <span className="block text-[10px] text-slate-500">Qty / Avg</span>
                    {h.quantity} @ {formatINR(Number(h.average_price))}
                  </div>
                  <div>
                    <span className="block text-[10px] text-slate-500">LTP</span>
                    {h.current_price ? formatINR(Number(h.current_price)) : "N/A"}
                  </div>
                  <div>
                    <span className="block text-[10px] text-slate-500">Unrealised</span>
                    <span className={Number(h.unrealised_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                      {h.unrealised_pnl != null ? `${formatINR(Number(h.unrealised_pnl))} (${formatPct(h.pnl_pct)})` : "N/A"}
                    </span>
                  </div>
                </div>
                <div className="mt-1.5 text-[10px] font-mono text-slate-500">
                  ISIN: {h.isin || "—"} · Src: {h.price_source || "groww_readonly_sync"}
                </div>
              </Link>
            ))}
            {openPositions.map((p) => (
              <Link
                key={`pos-${p.trading_symbol}`}
                href={`/stock/${encodeURIComponent(p.trading_symbol)}`}
                className="block rounded-lg border border-amber-500/30 bg-[#0b0f17] p-3 hover:border-amber-400 transition"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-amber-300">{p.trading_symbol}</span>
                  <StatusBadge label={`OPEN POSITION · QTY ${p.quantity}`} tone="warn" />
                </div>
              </Link>
            ))}
          </div>
        )}
      </Card>

      {/* Section 2: Searchable Full NSE Universe Directory */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(0);
              }}
              placeholder="Search by symbol (e.g. JPL, RELIANCE, TCS), company name, sector, or ISIN..."
              className="w-full rounded-lg border border-slate-700 bg-[#0b0f17] pl-8 pr-3 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
            />
          </div>
          <select
            value={cat}
            onChange={(e) => {
              setCat(e.target.value);
              setPage(0);
            }}
            className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs"
          >
            {FILTER_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
          <span className="font-mono text-[11px] text-slate-400">
            Matched: {total.toLocaleString("en-IN")}
          </span>
        </div>

        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-[#0c1018] font-mono text-[10px] uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Symbol / Company</th>
                <th className="px-3 py-2">ISIN / Token</th>
                <th className="px-3 py-2">Data Category</th>
                <th className="px-3 py-2 text-right">LTP / Chg</th>
                <th className="px-3 py-2 text-right">5m Bars</th>
                <th className="px-3 py-2">Freshness &amp; Timestamp</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-slate-500">Loading directory...</td>
                </tr>
              ) : (
                items.map((it) => (
                  <tr key={`${it.exchange}-${it.trading_symbol}`} className="hover:bg-slate-800/35">
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-1.5">
                        <Link href={`/stock/${encodeURIComponent(it.trading_symbol)}`} className="font-mono font-bold text-sky-400 hover:underline">
                          {it.trading_symbol}
                        </Link>
                        {it.is_holding && <StatusBadge label="HELD" tone="info" />}
                      </div>
                      <div className="text-[10px] text-slate-400 truncate max-w-[240px]">
                        {it.company_name} · {it.sector}
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px] text-slate-400">
                      <div>{it.isin || "—"}</div>
                      <div className="text-slate-500">Tok: {it.instrument_token || "MISSING"}</div>
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge
                        label={it.availability_category.replace(/_/g, " ")}
                        tone={
                          it.availability_category === "FULL_ANALYSIS_AVAILABLE"
                            ? "info"
                            : it.availability_category === "MAPPING_ISSUE"
                            ? "bear"
                            : "neutral"
                        }
                      />
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      <div>{it.ltp != null ? formatINR(it.ltp) : "N/A"}</div>
                      <div className={`text-[10px] ${it.change_pct == null ? "text-slate-500" : it.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                        {it.change_pct != null ? formatPct(it.change_pct) : "—"}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{it.historical_depth_bars_5m}</td>
                    <td className="px-3 py-2 font-mono text-[10px] text-slate-400">
                      <div>{it.data_freshness}</div>
                      <div className="text-slate-500">{it.ltp_timestamp ? formatIST(it.ltp_timestamp) : it.exclusion_reason || "—"}</div>
                    </td>
                    <td className="px-3 py-2 text-right">
                      <Link
                        href={`/stock/${encodeURIComponent(it.trading_symbol)}`}
                        className="rounded border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 font-mono text-[11px] text-sky-300 hover:bg-sky-500/20"
                      >
                        Analyze →
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between text-xs font-mono">
          <span className="text-slate-400">Page {page + 1} / {totalPages}</span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Prev
            </button>
            <button
              type="button"
              disabled={page + 1 >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
            >
              Next <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </Card>
    </div>
  );
}
