"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { Card, StatusBadge } from "@/components/ui";

export default function TradeJournalPage() {
  const [entries, setEntries] = useState<any[]>([]);
  const [domainFilter, setDomainFilter] = useState("");
  const [form, setForm] = useState({
    domain: "MANUAL_ACTUAL",
    trading_symbol: "RELIANCE",
    direction: "BUY",
    quantity: "10",
    entry_price: "1300",
    exit_price: "1325",
    charges: "48",
    strategy_code: "orb_breakout_v1",
    market_regime: "TRENDING_BULLISH",
    rule_followed: true,
    entry_rationale: "",
    notes: "",
  });

  const load = async () => {
    const q = domainFilter ? `?domain=${domainFilter}` : "";
    const rows = await apiFetch<any[]>(`/api/v1/workspace/journal${q}`);
    setEntries(rows);
  };

  useEffect(() => {
    load();
  }, [domainFilter]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/api/v1/workspace/journal", {
      method: "POST",
      body: JSON.stringify({
        ...form,
        quantity: Number(form.quantity),
        entry_price: Number(form.entry_price),
        exit_price: form.exit_price ? Number(form.exit_price) : null,
        charges: Number(form.charges || 0),
      }),
    });
    setForm({ ...form, entry_rationale: "", notes: "" });
    await load();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Trade Journal</h1>
          <p className="text-xs text-slate-500">
            Preserves exact provenance per trade — never labels a paper or manual trade as an actual Groww broker fill.
          </p>
        </div>
        <select value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)} className="rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-1.5 text-xs">
          <option value="">All Domains</option>
          <option value="ACTUAL_GROWW">ACTUAL_GROWW</option>
          <option value="MANUAL_ACTUAL">MANUAL_ACTUAL (Unverified)</option>
          <option value="PAPER_SIMULATED">PAPER_SIMULATED</option>
        </select>
      </div>

      <Card className="p-4">
        <h2 className="text-sm font-semibold mb-3">Log Journal Entry</h2>
        <form onSubmit={submit} className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Domain</label>
            <select value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
              <option value="MANUAL_ACTUAL">MANUAL_ACTUAL</option>
              <option value="ACTUAL_GROWW">ACTUAL_GROWW</option>
              <option value="PAPER_SIMULATED">PAPER_SIMULATED</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">NSE Symbol</label>
            <input value={form.trading_symbol} onChange={(e) => setForm({ ...form, trading_symbol: e.target.value.toUpperCase() })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Direction</label>
            <select value={form.direction} onChange={(e) => setForm({ ...form, direction: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5">
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Quantity</label>
            <input type="number" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Entry Price (₹)</label>
            <input type="number" step="0.05" value={form.entry_price} onChange={(e) => setForm({ ...form, entry_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Exit Price (₹)</label>
            <input type="number" step="0.05" value={form.exit_price} onChange={(e) => setForm({ ...form, exit_price: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Charges (₹)</label>
            <input type="number" step="0.01" value={form.charges} onChange={(e) => setForm({ ...form, charges: e.target.value })} className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono" />
          </div>
          <label className="flex items-end gap-2 px-2 pb-2">
            <input type="checkbox" checked={form.rule_followed} onChange={(e) => setForm({ ...form, rule_followed: e.target.checked })} />
            <span>Followed Rules</span>
          </label>
          <div className="col-span-2 sm:col-span-3">
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Rationale & Lessons</label>
            <input value={form.entry_rationale} onChange={(e) => setForm({ ...form, entry_rationale: e.target.value })} placeholder="Entry/exit rationale & lessons..." className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5" />
          </div>
          <div className="flex items-end">
            <button type="submit" className="w-full rounded-lg bg-emerald-600 py-2 font-semibold text-white hover:bg-emerald-500">Save Entry</button>
          </div>
        </form>
      </Card>

      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Domain</th>
              <th className="px-4 py-2.5">Symbol</th>
              <th className="px-4 py-2.5">Side / Qty</th>
              <th className="px-4 py-2.5 text-right">Entry → Exit</th>
              <th className="px-4 py-2.5 text-right">Net P&L</th>
              <th className="px-4 py-2.5">Rule Adherence</th>
              <th className="px-4 py-2.5">Logged At</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {entries.map((j) => (
              <tr key={j.id}>
                <td className="px-4 py-2.5">
                  <StatusBadge label={j.domain} tone={j.domain === "ACTUAL_GROWW" ? "info" : j.domain === "PAPER_SIMULATED" ? "warn" : "neutral"} />
                </td>
                <td className="px-4 py-2.5 font-mono font-bold">{j.trading_symbol}</td>
                <td className="px-4 py-2.5 font-mono">{j.direction} × {j.quantity}</td>
                <td className="px-4 py-2.5 text-right font-mono">{formatINR(j.entry_price)} → {formatINR(j.exit_price)}</td>
                <td className={`px-4 py-2.5 text-right font-mono font-bold ${Number(j.net_pnl || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {formatINR(j.net_pnl)}
                </td>
                <td className="px-4 py-2.5">
                  <StatusBadge label={j.rule_followed ? "DISCIPLINED" : "RULE BREACH"} tone={j.rule_followed ? "bull" : "bear"} />
                </td>
                <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">{formatIST(j.entered_at)}</td>
              </tr>
            ))}
            {entries.length === 0 && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-500">No journal records logged yet.</td></tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
