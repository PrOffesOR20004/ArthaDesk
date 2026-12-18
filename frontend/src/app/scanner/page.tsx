"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, Search } from "lucide-react";
import { apiFetch, formatINR, formatIST, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge } from "@/components/ui";

export default function FullMarketScannerPage() {
  const { mode, version } = useDataMode();
  const [universe, setUniverse] = useState<any>(null);
  const [candidates, setCandidates] = useState<any>(null);
  const [q, setQ] = useState("");
  const [onlyLive, setOnlyLive] = useState(false);
  const [batchOffset, setBatchOffset] = useState(0);
  const [scanningBatch, setScanningBatch] = useState(false);
  const [runningFullPass, setRunningFullPass] = useState(false);
  const [runningQuotes, setRunningQuotes] = useState(false);
  const [scanMsg, setScanMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [uRes, cRes] = await Promise.all([
        apiFetch(
          `/api/v1/scanner/universe?q=${encodeURIComponent(q)}&only_with_live_data=${onlyLive}&limit=50&mode=${mode}`
        ),
        apiFetch(`/api/v1/candidates?mode=${mode}`),
      ]);
      setUniverse(uRes);
      setCandidates(cRes);
    } catch {
      // handled gracefully
    }
  }, [q, onlyLive, mode]);

  useEffect(() => {
    const t = setTimeout(load, 150);
    return () => clearTimeout(t);
  }, [load, version]);

  const runRollingBatch = async () => {
    setScanningBatch(true);
    setScanMsg(null);
    try {
      const res = await apiFetch(`/api/v1/scanner/scan-batch?batch_offset=${batchOffset}&batch_size=150`, {
        method: "POST",
      });
      if (res?.ok) {
        setBatchOffset(res.next_batch_offset || 0);
        setScanMsg(
          `Scanned ${res.ltp_received}/${res.requested_symbols} eligible NSE EQ symbols via ${res.api_batches_used} Groww LTP batch calls (next offset: ${res.next_batch_offset}).`
        );
        await load();
      } else {
        setScanMsg(res?.error || "Rolling scan failed.");
      }
    } catch (e: any) {
      setScanMsg(e.message || "Rolling scan error");
    } finally {
      setScanningBatch(false);
    }
  };

  const runFullPass = async () => {
    setRunningFullPass(true);
    setScanMsg(null);
    try {
      const res = await apiFetch("/api/v1/scanner/scheduler/run-full-pass", { method: "POST" });
      if (res?.ok) {
        setScanMsg(
          `Full NSE EQ pass completed in ${res.duration_sec}s: ${res.symbols_succeeded}/${res.total_eligible_nse_eq} (${res.coverage_pct}%) LTP covered across ${res.batches_executed} batches (${res.symbols_missing_from_provider} missing from provider).`
        );
        await load();
      } else {
        setScanMsg(res?.error || "Full universe pass failed.");
      }
    } catch (e: any) {
      setScanMsg(e.message || "Full universe pass error");
    } finally {
      setRunningFullPass(false);
    }
  };

  const runDeepQuotes = async () => {
    setRunningQuotes(true);
    setScanMsg(null);
    try {
      const res = await apiFetch("/api/v1/scanner/scheduler/run-deep-quotes?max_symbols=55", { method: "POST" });
      if (res?.ok) {
        setScanMsg(
          `Stage-2 Deep Quotes completed in ${res.duration_sec}s: ${res.succeeded}/${res.requested} full quotes (${res.verified_volume_count} with verified exchange volume).`
        );
        await load();
      } else {
        setScanMsg(res?.error || "Deep quote pass failed.");
      }
    } catch (e: any) {
      setScanMsg(e.message || "Deep quote pass error");
    } finally {
      setRunningQuotes(false);
    }
  };

  const toggleScheduler = async () => {
    const nextEnabled = !(universe?.scheduler?.enabled ?? true);
    try {
      await apiFetch(`/api/v1/scanner/scheduler/config?enabled=${nextEnabled}`, { method: "POST" });
      await load();
    } catch {
      // handled gracefully
    }
  };

  const cov = universe?.coverage;
  const sched = universe?.scheduler;

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Full NSE Cash-Equity Market Scanner</h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Dynamic discovery across the entire eligible NSE CASH EQ universe (excluding ETFs, bonds, derivatives, indices &amp; halted instruments) — never capped to 55 stocks.
          </p>
        </div>
        {mode === "GROWW_LIVE" && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={toggleScheduler}
              className={`rounded-lg px-2.5 py-1.5 font-mono text-xs border ${
                sched?.enabled
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400"
                  : "border-slate-700 bg-slate-900 text-slate-400"
              }`}
            >
              Auto-Scan: {sched?.enabled ? "ON" : "OFF"}
            </button>
            <button
              type="button"
              disabled={runningFullPass || scanningBatch || runningQuotes}
              onClick={runFullPass}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${runningFullPass ? "animate-spin" : ""}`} />
              {runningFullPass ? "Scanning All 4,165..." : "Run Full NSE LTP Pass"}
            </button>
            <button
              type="button"
              disabled={runningQuotes || runningFullPass || scanningBatch}
              onClick={runDeepQuotes}
              className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-500/25 disabled:opacity-50"
            >
              {runningQuotes ? "Fetching Quotes..." : "Refresh 55 Deep Quotes"}
            </button>
            <button
              type="button"
              disabled={scanningBatch || runningFullPass || runningQuotes}
              onClick={runRollingBatch}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              {scanningBatch ? "Scanning 150..." : "Next 150 Batch"}
            </button>
          </div>
        )}
      </div>

      {scanMsg && (
        <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 px-3 py-2 text-xs text-sky-300 font-mono">
          {scanMsg}
        </div>
      )}

      {/* Automated Rolling Scheduler Telemetry & Progress Bar */}
      {sched && cov && (
        <Card className="p-3.5 space-y-2 text-xs font-mono">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-slate-200">Automated Rolling Universe Scheduler</span>
              <StatusBadge
                label={(cov.coverage_tier_status || "PARTIAL_COVERAGE").replace(/_/g, " ")}
                tone={cov.ltp_coverage_pct >= 95 ? "bull" : "warn"}
              />
              {sched.in_flight && <StatusBadge label="SCANNING" tone="info" />}
            </div>
            <div className="text-[11px] text-slate-400">
              Full Cycles: <strong className="text-slate-200">{sched.total_full_cycles ?? 0}</strong> · Last Full Pass:{" "}
              <strong className="text-slate-200">
                {sched.last_full_cycle_duration_sec != null ? `${sched.last_full_cycle_duration_sec}s` : "Not yet run"}
              </strong>{" "}
              ({formatIST(sched.last_full_cycle_completed_at_ist)})
            </div>
          </div>
          <div className="h-2 w-full rounded-full bg-slate-800 overflow-hidden">
            <div
              className="h-full bg-emerald-500 transition-all duration-300"
              style={{ width: `${Math.min(100, cov.ltp_coverage_pct || 0)}%` }}
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500">
            <span>
              Tier 1 (Holdings/Positions/Watchlists) -&gt; Tier 2 (Liquid Leaders) -&gt; Tier 3 (All Remaining NSE EQ · 50/batch)
            </span>
            <span>
              Historical Vol: {cov.historical_volume_covered ?? 0} · 15m Candles: {cov.completed_15m_covered ?? 0} · Mapping/Provider Missing:{" "}
              {cov.mapping_failures_count ?? 0}
            </span>
          </div>
        </Card>
      )}

      {/* Transparent 14-Metric Universe Coverage Bar */}
      {cov && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs font-mono">
          <Card className="p-3">
            <div className="text-[10px] text-slate-500 uppercase">Eligible NSE EQ</div>
            <div className="text-base font-bold mt-0.5">{cov.total_eligible_nse_eq.toLocaleString("en-IN")}</div>
            <div className="text-[10px] text-slate-500">of {cov.total_instrument_master_rows.toLocaleString("en-IN")} CSV</div>
          </Card>
          <Card className="p-3">
            <div className="text-[10px] text-slate-500 uppercase">Live LTP Covered</div>
            <div className="text-base font-bold mt-0.5 text-emerald-400">{cov.ltp_covered.toLocaleString("en-IN")}</div>
            <div className="text-[10px] text-slate-500">{cov.ltp_coverage_pct}% of NSE EQ</div>
          </Card>
          <Card className="p-3">
            <div className="text-[10px] text-slate-500 uppercase">Quote + Volume</div>
            <div className="text-base font-bold mt-0.5">{cov.quote_covered} / {cov.valid_volume_covered}</div>
            <div className="text-[10px] text-slate-500">quotes / verified vol</div>
          </Card>
          <Card className="p-3">
            <div className="text-[10px] text-slate-500 uppercase">Completed 5m / 1m</div>
            <div className="text-base font-bold mt-0.5">{cov.completed_5m_covered} / {cov.completed_1m_covered}</div>
            <div className="text-[10px] text-slate-500">strategy-ready symbols</div>
          </Card>
          <Card className="p-3">
            <div className="text-[10px] text-slate-500 uppercase">Central Engine</div>
            <div className="text-base font-bold mt-0.5">
              {candidates?.counts?.buy_candidates ?? 0}B / {candidates?.counts?.short_candidates ?? 0}S
            </div>
            <div className="text-[10px] text-slate-500">
              {candidates?.counts?.watch_candidates ?? 0} Watch · {candidates?.counts?.rejected_by_risk ?? 0} Vetoed
            </div>
          </Card>
          <Card className="p-3">
            <div className="text-[10px] text-slate-500 uppercase">Excluded Rows</div>
            <div className="text-base font-bold mt-0.5 text-slate-300">{cov.excluded_total.toLocaleString("en-IN")}</div>
            <div className="text-[10px] text-slate-500 truncate">Non-NSE / ETF / IDX / Non-EQ</div>
          </Card>
        </div>
      )}

      {/* Search & Filter Controls */}
      <Card className="p-3 flex flex-wrap items-center justify-between gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search all 4,165+ eligible NSE stocks by symbol, company name, ISIN, or sector..."
            className="w-full rounded-lg border border-slate-300 dark:border-slate-800 bg-white dark:bg-[#0d121d] pl-8 pr-3 py-1.5 text-xs"
          />
        </div>
        <label className="inline-flex items-center gap-2 text-xs text-slate-400 cursor-pointer">
          <input
            type="checkbox"
            checked={onlyLive}
            onChange={(e) => setOnlyLive(e.target.checked)}
            className="rounded border-slate-700"
          />
          Only symbols with Groww observations
        </label>
        <span className="text-xs font-mono text-slate-500">
          Showing {(universe?.items || []).length} of {(universe?.total_matched || 0).toLocaleString("en-IN")}
        </span>
      </Card>

      {/* Full Eligible Universe Table */}
      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Security</th>
              <th className="px-4 py-2.5">Sector</th>
              <th className="px-4 py-2.5 text-right">LTP</th>
              <th className="px-4 py-2.5 text-right">Chg %</th>
              <th className="px-4 py-2.5 text-right">Volume</th>
              <th className="px-4 py-2.5 text-right">5m Bars</th>
              <th className="px-4 py-2.5">Freshness</th>
              <th className="px-4 py-2.5">Timestamp (IST)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70">
            {(universe?.items || []).map((row: any) => (
              <tr key={row.symbol} className="hover:bg-slate-100/60 dark:hover:bg-slate-800/40">
                <td className="px-4 py-2.5">
                  <Link href={`/stock/${encodeURIComponent(row.symbol)}`} className="font-mono font-bold text-sky-400 hover:underline">
                    {row.symbol}
                  </Link>
                  {row.is_held_in_groww && (
                    <span className="ml-1.5 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-mono text-emerald-400">
                      HELD
                    </span>
                  )}
                  <div className="text-[11px] text-slate-500 truncate max-w-[220px]">{row.company_name}</div>
                </td>
                <td className="px-4 py-2.5 text-slate-400">{row.sector}</td>
                <td className="px-4 py-2.5 text-right font-mono font-semibold">
                  {row.ltp != null ? formatINR(row.ltp) : "—"}
                </td>
                <td
                  className={`px-4 py-2.5 text-right font-mono ${
                    row.change_pct == null ? "text-slate-500" : row.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {row.change_pct != null ? formatPct(row.change_pct) : "—"}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-slate-400">
                  {row.volume != null ? Number(row.volume).toLocaleString("en-IN") : "N/A"}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-slate-400">{row.completed_5m_bars}</td>
                <td className="px-4 py-2.5">
                  <StatusBadge
                    label={(row.freshness_status || "UNAVAILABLE").replace(/_/g, " ")}
                    tone={row.freshness_status === "FRESH_LIVE" ? "bull" : row.freshness_status === "LAST_SESSION_CLOSE" ? "info" : "neutral"}
                  />
                </td>
                <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                  {row.provider_timestamp ? formatIST(row.provider_timestamp) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
