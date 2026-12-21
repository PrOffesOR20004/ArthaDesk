"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldCheck } from "lucide-react";
import { apiFetch, formatIST } from "@/lib/api";
import { Card, StatusBadge } from "@/components/ui";

function statusTone(status: string): "bull" | "warn" | "bear" | "neutral" {
  if (status === "HEALTHY") return "bull";
  if (status === "DOWN") return "bear";
  if (status === "DEGRADED" || status === "STALE") return "warn";
  return "neutral";
}

function lightTone(light: string): "bull" | "warn" | "bear" | "neutral" {
  if (light === "GREEN") return "bull";
  if (light === "RED") return "bear";
  if (light === "AMBER") return "warn";
  return "neutral";
}

export default function SystemHealthPage() {
  const [data, setData] = useState<any>(null);
  const [readiness, setReadiness] = useState<any>(null);
  const [canary, setCanary] = useState<any>(null);
  const [runningCanary, setRunningCanary] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, rdy] = await Promise.all([
        apiFetch("/api/v1/system-health"),
        apiFetch("/api/v1/readiness/pre-open").catch(() => null),
      ]);
      setData(res);
      setReadiness(rdy);
    } catch (e: any) {
      setError(e?.message || "Backend unreachable");
    } finally {
      setLoading(false);
    }
  }, []);

  const runCanary = async () => {
    setRunningCanary(true);
    try {
      const res = await apiFetch("/api/v1/readiness/canary?probe_rest_live=true", { method: "POST" });
      setCanary(res);
      await loadHealth();
    } catch (e: any) {
      setError(e?.message || "Canary execution failed");
    } finally {
      setRunningCanary(false);
    }
  };

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  return (
    <div className="space-y-5 min-w-0 max-w-full">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <Activity className="h-5 w-5 text-sky-400" />
              System Health &amp; Operational Diagnostics
            </h1>
            {data?.overall_status && (
              <StatusBadge label={`OVERALL: ${data.overall_status}`} tone={statusTone(data.overall_status)} />
            )}
            <StatusBadge label="LIVE ORDERS: DISABLED" tone="info" />
          </div>
          <p className="text-xs text-slate-500 mt-0.5 font-mono">
            Trace ID: {data?.trace_id || "—"} · Evaluated: {formatIST(data?.generated_at_ist)} · Never marks stale data as HEALTHY
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={runningCanary}
            onClick={runCanary}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            {runningCanary ? "Running 8-Stock Canary..." : "Run Read-Only Live Canary"}
          </button>
          <button
            type="button"
            onClick={loadHealth}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Diagnostics
          </button>
        </div>
      </div>

      {/* 17-Point Pre-Open Session Readiness Checklist (v0.7.5.1) */}
      {readiness && (
        <Card className="p-4 space-y-3 border-sky-500/30">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">
                  17-Point Pre-Open Live Session Readiness ({readiness.next_trading_session_date})
                </h2>
                <StatusBadge label={`OVERALL: ${readiness.overall_readiness}`} tone={lightTone(readiness.overall_readiness)} />
                <StatusBadge label={`GROWW: ${readiness.groww_connection?.state || "DISCONNECTED"}`} tone={readiness.groww_connection?.token_valid ? "bull" : "bear"} />
              </div>
              <p className="text-[11px] font-mono text-slate-400 mt-0.5">
                GREEN: {readiness.counts?.GREEN ?? 0} · AMBER: {readiness.counts?.AMBER ?? 0} · RED: {readiness.counts?.RED ?? 0} · GREY: {readiness.counts?.GREY ?? 0} ·
                Coverage Funnel: Eligible {readiness.stage_coverage_funnel?.stage_a_total_eligible?.toLocaleString("en-IN")} → LTP {readiness.stage_coverage_funnel?.stage_b_ltp_covered?.toLocaleString("en-IN")} → Quotes {readiness.stage_coverage_funnel?.stage_c_full_quote_covered} → 5m Candles {readiness.stage_coverage_funnel?.stage_d_candle_5m_covered}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2 text-xs">
            {(readiness.checks || []).map((chk: any) => (
              <div key={chk.id} className="rounded-lg border border-slate-800 bg-slate-900/50 p-2.5 flex flex-col justify-between gap-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-200">{chk.id}. {chk.name}</span>
                  <StatusBadge label={chk.status} tone={lightTone(chk.status)} />
                </div>
                <p className="text-[11px] text-slate-400">{chk.detail}</p>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-5 gap-2 pt-1 text-[11px]">
            {(readiness.morning_startup_sequence || []).map((step: any) => (
              <div key={step.window} className="rounded-lg border border-slate-800/80 bg-slate-950/50 p-2.5 space-y-1">
                <div className="font-mono font-bold text-amber-400">{step.window}</div>
                <ul className="space-y-0.5 text-slate-400 list-disc pl-3.5">
                  {(step.tasks || []).map((t: string, idx: number) => (
                    <li key={idx}>{t}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Controlled 8-Symbol Read-Only Canary Output */}
      {canary && (
        <Card className="p-4 space-y-3 border-emerald-500/30">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-emerald-400">
              8-Symbol Read-Only Canary Result ({canary.canary_mode})
            </h2>
            <StatusBadge
              label={`OPEN-MARKET CANARY: ${canary.open_market_canary_status}`}
              tone={canary.open_market_canary_status === "VERIFIED_LIVE" ? "bull" : "warn"}
            />
          </div>
          <p className="text-xs text-slate-300">{canary.verdict}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead>
                <tr className="border-b border-slate-800 text-left text-[10px] text-slate-500">
                  <th className="py-1.5 pr-3">Symbol / Token</th>
                  <th className="py-1.5 pr-3 text-right">LTP</th>
                  <th className="py-1.5 pr-3 text-right">Volume</th>
                  <th className="py-1.5 pr-3 text-right">1m / 5m Bars</th>
                  <th className="py-1.5 pr-3 text-right">VWAP</th>
                  <th className="py-1.5">State Flags</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {(canary.instruments || []).map((ins: any) => (
                  <tr key={ins.symbol}>
                    <td className="py-1.5 pr-3 font-bold text-slate-100">{ins.symbol} <span className="text-slate-500">({ins.groww_exchange_token || "—"})</span></td>
                    <td className="py-1.5 pr-3 text-right">{ins.last_verified_ltp != null ? `₹${ins.last_verified_ltp}` : "—"}</td>
                    <td className="py-1.5 pr-3 text-right">{ins.verified_volume != null ? Number(ins.verified_volume).toLocaleString("en-IN") : "UNAVAIL"}</td>
                    <td className="py-1.5 pr-3 text-right">{ins.candles_1m_count} / {ins.candles_5m_count}</td>
                    <td className="py-1.5 pr-3 text-right">{ins.vwap_value != null ? `₹${ins.vwap_value}` : "—"}</td>
                    <td className="py-1.5 text-[10px] text-sky-300">{(ins.state_flags || []).join(" · ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
          FastAPI Backend DOWN / Unreachable: {error}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {(data?.services || []).map((svc: any) => (
          <Card key={svc.name} className="p-3.5 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-100">{svc.name}</span>
              <StatusBadge label={svc.status} tone={statusTone(svc.status)} />
            </div>
            <p className="text-[11px] text-slate-400">{svc.detail}</p>
            {svc.last_error && (
              <div className="rounded bg-amber-500/10 border border-amber-500/30 px-2 py-1 text-[11px] text-amber-300">
                {svc.last_error}
              </div>
            )}
            <div className="flex flex-wrap justify-between gap-1 font-mono text-[10px] text-slate-500 pt-1 border-t border-slate-800/80">
              <span>Last OK: {svc.last_success ? formatIST(svc.last_success) : "Never"}</span>
              <span>24h Errors: {svc.error_count_24h ?? 0}</span>
            </div>
          </Card>
        ))}
      </div>

      <Card className="p-4 space-y-2.5">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-1.5">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          Recent Service Error &amp; Degraded Event Logs (With Trace IDs)
        </h2>
        {(data?.recent_error_logs || []).length === 0 ? (
          <p className="text-xs text-slate-500">No recent service errors logged.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead>
                <tr className="border-b border-slate-800 text-left text-[11px] text-slate-500">
                  <th className="py-1.5 pr-3">Trace ID</th>
                  <th className="py-1.5 pr-3">Component</th>
                  <th className="py-1.5 pr-3">Status</th>
                  <th className="py-1.5 pr-3">Message</th>
                  <th className="py-1.5 text-right">Time (IST)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {data.recent_error_logs.map((log: any) => (
                  <tr key={log.id}>
                    <td className="py-1.5 pr-3 text-sky-400">{log.trace_id}</td>
                    <td className="py-1.5 pr-3">{log.provider}/{log.component}</td>
                    <td className="py-1.5 pr-3"><StatusBadge label={log.status} tone={statusTone(log.status)} /></td>
                    <td className="py-1.5 pr-3 text-slate-300 max-w-xl truncate">{log.message}</td>
                    <td className="py-1.5 text-right text-slate-500">{formatIST(log.recorded_at_ist)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
