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

export default function SystemHealthPage() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/system-health");
      setData(res);
    } catch (e: any) {
      setError(e?.message || "Backend unreachable");
    } finally {
      setLoading(false);
    }
  }, []);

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

        <button
          type="button"
          onClick={loadHealth}
          className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh Diagnostics
        </button>
      </div>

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
