"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, StatusBadge, stateTone } from "@/components/ui";

export default function AlertsAndWatchlistsPage() {
  const { version } = useDataMode();
  const [watchlists, setWatchlists] = useState<any[]>([]);
  const [alerts, setAlerts] = useState<any>({ rules: [], history: [] });
  const [newWl, setNewWl] = useState("");
  const [addSym, setAddSym] = useState<Record<number, string>>({});
  const [ruleForm, setRuleForm] = useState({
    trading_symbol: "RELIANCE",
    event_type: "ORH_BREAKOUT",
    threshold_value: "",
    priority: "HIGH",
  });

  const load = async () => {
    const [w, a] = await Promise.all([
      apiFetch<any[]>("/api/v1/workspace/watchlists"),
      apiFetch("/api/v1/workspace/alerts"),
    ]);
    setWatchlists(w);
    setAlerts(a);
  };

  useEffect(() => {
    load();
  }, [version]);

  const createWl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newWl.trim()) return;
    await apiFetch("/api/v1/workspace/watchlists", {
      method: "POST",
      body: JSON.stringify({ name: newWl.trim() }),
    });
    setNewWl("");
    await load();
  };

  const addStock = async (wlId: number) => {
    const sym = (addSym[wlId] || "").trim().toUpperCase();
    if (!sym) return;
    await apiFetch(`/api/v1/workspace/watchlists/${wlId}/stocks`, {
      method: "POST",
      body: JSON.stringify({ trading_symbol: sym }),
    });
    setAddSym({ ...addSym, [wlId]: "" });
    await load();
  };

  const removeStock = async (wlId: number, sym: string) => {
    await apiFetch(`/api/v1/workspace/watchlists/${wlId}/stocks/${sym}`, { method: "DELETE" });
    await load();
  };

  const createRule = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/api/v1/workspace/alerts/rules", {
      method: "POST",
      body: JSON.stringify({
        trading_symbol: ruleForm.trading_symbol || null,
        event_type: ruleForm.event_type,
        threshold_value: ruleForm.threshold_value ? Number(ruleForm.threshold_value) : null,
        priority: ruleForm.priority,
      }),
    });
    await load();
  };

  const ackAlert = async (id: number) => {
    await apiFetch(`/api/v1/workspace/alerts/${id}/acknowledge`, { method: "POST" });
    await load();
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Watchlists & Deduplicated Alerts Centre</h1>
        <p className="text-xs text-slate-500">
          PostgreSQL-persisted watchlists and anti-spam deduplicated alerts prioritising portfolio risk & provider health over noisy setups.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Watchlists */}
        <Card className="p-4 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Watchlists ({watchlists.length})</h2>
            <form onSubmit={createWl} className="flex gap-1.5">
              <input value={newWl} onChange={(e) => setNewWl(e.target.value)} placeholder="New watchlist..." className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1 text-xs" />
              <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1 text-xs font-semibold text-white">Create</button>
            </form>
          </div>
          <div className="space-y-3 max-h-[520px] overflow-y-auto">
            {watchlists.map((wl) => (
              <div key={wl.id} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-xs space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{wl.name}</span>
                  <StatusBadge label={wl.category} tone="info" />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {wl.stocks.map((s: any) => (
                    <span key={s.id} className="inline-flex items-center gap-1 rounded bg-slate-100 dark:bg-slate-800 px-2 py-0.5 font-mono text-[11px]">
                      <Link href={`/stock/${s.trading_symbol}`} className="hover:text-emerald-400">{s.trading_symbol}</Link>
                      <button type="button" onClick={() => removeStock(wl.id, s.trading_symbol)} className="text-slate-500 hover:text-rose-400 ml-0.5">×</button>
                    </span>
                  ))}
                  {wl.stocks.length === 0 && <span className="text-slate-500">Empty list</span>}
                </div>
                <div className="flex gap-1.5 pt-1">
                  <input
                    value={addSym[wl.id] || ""}
                    onChange={(e) => setAddSym({ ...addSym, [wl.id]: e.target.value.toUpperCase() })}
                    placeholder="Add NSE symbol..."
                    className="w-36 rounded border border-slate-700 bg-white dark:bg-[#0b0f17] px-2 py-1 text-[11px] font-mono"
                  />
                  <button type="button" onClick={() => addStock(wl.id)} className="rounded border border-slate-700 px-2.5 py-1 text-[11px] hover:bg-slate-800">
                    + Add
                  </button>
                </div>
              </div>
            ))}
          </div>
        </Card>

        {/* Alerts Centre */}
        <div className="space-y-4">
          <Card className="p-4">
            <h2 className="text-sm font-semibold mb-3">Create Alert Rule</h2>
            <form onSubmit={createRule} className="grid grid-cols-2 gap-2.5 text-xs">
              <input value={ruleForm.trading_symbol} onChange={(e) => setRuleForm({ ...ruleForm, trading_symbol: e.target.value.toUpperCase() })} placeholder="Symbol (blank=system)" className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              <select value={ruleForm.event_type} onChange={(e) => setRuleForm({ ...ruleForm, event_type: e.target.value })} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                <option value="ORH_BREAKOUT">ORH Breakout</option>
                <option value="ORL_BREAKDOWN">ORL Breakdown</option>
                <option value="RETEST_CONFIRMATION">Retest Confirmation</option>
                <option value="RVOL_EXPANSION">Relative Volume Expansion</option>
                <option value="VWAP_CROSSOVER">VWAP Crossover</option>
                <option value="STOP_LOSS_OBSERVED">Stop-Loss Observed</option>
                <option value="TARGET_OBSERVED">Target Observed</option>
                <option value="STALE_DATA">Stale Data / Token Expiry</option>
              </select>
              <input type="number" step="0.05" value={ruleForm.threshold_value} onChange={(e) => setRuleForm({ ...ruleForm, threshold_value: e.target.value })} placeholder="Price / Threshold (opt)" className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
              <select value={ruleForm.priority} onChange={(e) => setRuleForm({ ...ruleForm, priority: e.target.value })} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
                <option value="CRITICAL">CRITICAL</option>
                <option value="HIGH">HIGH</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="LOW">LOW</option>
              </select>
              <button type="submit" className="col-span-2 rounded-lg bg-sky-600 py-1.5 font-semibold text-white hover:bg-sky-500">
                Save Alert Rule
              </button>
            </form>
          </Card>

          <Card className="p-4">
            <h2 className="text-sm font-semibold mb-3">Alert History ({alerts.history?.length ?? 0})</h2>
            <div className="space-y-2 text-xs max-h-80 overflow-y-auto">
              {(alerts.history || []).map((h: any) => (
                <div key={h.id} className="rounded-lg border border-slate-800 p-2.5 flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge label={h.priority} tone={h.priority === "CRITICAL" ? "bear" : stateTone(h.event_type)} />
                      <span className="font-mono font-bold">{h.trading_symbol || "SYSTEM"}</span>
                      <span className="text-slate-400">{h.event_type}</span>
                    </div>
                    <p className="mt-1 text-slate-300">{h.message}</p>
                    <div className="mt-1 font-mono text-[10px] text-slate-500">
                      Source: {h.source} · Freshness: {h.data_freshness} · {formatIST(h.triggered_at)}
                    </div>
                  </div>
                  {!h.acknowledged && (
                    <button type="button" onClick={() => ackAlert(h.id)} className="shrink-0 rounded border border-slate-700 px-2 py-1 text-[10px] hover:bg-slate-800">
                      Acknowledge
                    </button>
                  )}
                </div>
              ))}
              {!alerts.history?.length && <p className="text-slate-500 text-center py-6">No alerts triggered yet.</p>}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
