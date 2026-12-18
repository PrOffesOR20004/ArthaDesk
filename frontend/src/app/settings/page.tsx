"use client";

import React, { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { Card, StatusBadge } from "@/components/ui";

export default function SettingsPage() {
  const [settings, setSettings] = useState<any>(null);
  const [form, setForm] = useState<any>({});
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    apiFetch("/api/v1/settings").then((s) => {
      setSettings(s);
      setForm({
        total_trading_capital: s.total_trading_capital ?? "",
        available_capital: s.available_capital ?? "",
        max_risk_per_trade_amount: s.max_risk_per_trade_amount ?? "",
        max_daily_loss: s.max_daily_loss ?? "",
        max_trades_per_day: s.max_trades_per_day ?? "",
        max_simultaneous_positions: s.max_simultaneous_positions ?? "",
        min_net_rr_ratio: s.min_net_rr_ratio ?? 2.0,
        max_consecutive_losses: s.max_consecutive_losses ?? "",
        loss_cooldown_minutes: s.loss_cooldown_minutes ?? 30,
        min_liquidity_traded_value: s.min_liquidity_traded_value ?? "",
        intraday_squareoff_time_ist: s.intraday_squareoff_time_ist ?? "15:15",
        preferred_sectors: (s.preferred_sectors || []).join(", "),
        excluded_stocks: (s.excluded_stocks || []).join(", "),
        trading_horizon: s.trading_horizon ?? "",
        max_portfolio_concentration_pct: s.max_portfolio_concentration_pct ?? "",
      });
    });
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload: any = {};
    const stringFields = new Set(["intraday_squareoff_time_ist", "trading_horizon"]);
    const listFields = new Set(["preferred_sectors", "excluded_stocks"]);

    for (const [k, v] of Object.entries(form)) {
      if (listFields.has(k)) {
        payload[k] = String(v || "")
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean);
        continue;
      }
      if (v === "" || v === null) continue;
      payload[k] = stringFields.has(k) ? String(v) : Number(v);
    }
    const updated = await apiFetch("/api/v1/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    setSettings(updated);
    setMsg("Personal risk limits & preferences saved to PostgreSQL.");
    setTimeout(() => setMsg(null), 4000);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Personal Risk Controls & Settings</h1>
          <p className="text-xs text-slate-500">
            Capital, preferences, and concentration limits remain unconfigured until you explicitly enter them (Part 13). Risk limits are loss controls, not profit targets.
          </p>
        </div>
        <StatusBadge
          label={settings?.capital_configured ? "CAPITAL CONFIGURED" : "CAPITAL UNCONFIGURED"}
          tone={settings?.capital_configured ? "bull" : "warn"}
        />
      </div>

      <Card className="p-4">
        <form onSubmit={save} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
          {[
            { k: "total_trading_capital", label: "Total Trading Capital (₹)" },
            { k: "available_capital", label: "Available Capital (₹)" },
            { k: "max_risk_per_trade_amount", label: "Max Loss Per Trade (₹)" },
            { k: "max_daily_loss", label: "Max Daily Loss Limit (₹)" },
            { k: "max_trades_per_day", label: "Max Trades Per Day" },
            { k: "max_simultaneous_positions", label: "Max Simultaneous Positions" },
            { k: "min_net_rr_ratio", label: "Minimum Net Risk:Reward (default 2.0)" },
            { k: "max_consecutive_losses", label: "Max Consecutive Losses Before Cooldown" },
            { k: "loss_cooldown_minutes", label: "Cooldown After Losses (minutes)" },
            { k: "min_liquidity_traded_value", label: "Minimum Liquidity Traded Value (₹)" },
            { k: "max_portfolio_concentration_pct", label: "Max Single-Holding Concentration (%)" },
          ].map((f) => (
            <div key={f.k}>
              <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">{f.label}</label>
              <input
                type="number"
                step="any"
                value={form[f.k] ?? ""}
                onChange={(e) => setForm({ ...form, [f.k]: e.target.value })}
                placeholder="Unconfigured"
                className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
              />
            </div>
          ))}
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Intraday Square-Off Time (IST)</label>
            <input
              type="text"
              value={form.intraday_squareoff_time_ist ?? "15:15"}
              onChange={(e) => setForm({ ...form, intraday_squareoff_time_ist: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Trading Horizon</label>
            <select
              value={form.trading_horizon ?? ""}
              onChange={(e) => setForm({ ...form, trading_horizon: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            >
              <option value="">Unconfigured</option>
              <option value="INTRADAY">INTRADAY</option>
              <option value="SWING_1_2D">SWING (1–2 Days)</option>
              <option value="POSITIONAL">POSITIONAL</option>
              <option value="DELIVERY">LONG-TERM DELIVERY</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Preferred Sectors (comma-separated)</label>
            <input
              type="text"
              value={form.preferred_sectors ?? ""}
              onChange={(e) => setForm({ ...form, preferred_sectors: e.target.value })}
              placeholder="e.g. Banking, IT, Energy"
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Excluded Stocks (comma-separated NSE symbols)</label>
            <input
              type="text"
              value={form.excluded_stocks ?? ""}
              onChange={(e) => setForm({ ...form, excluded_stocks: e.target.value.toUpperCase() })}
              placeholder="e.g. IDEA, YESBANK"
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div className="sm:col-span-2 lg:col-span-3 flex items-center justify-between pt-2 border-t border-slate-800">
            <span className="text-emerald-400">{msg || ""}</span>
            <button type="submit" className="rounded-lg bg-emerald-600 px-5 py-2 font-semibold text-white hover:bg-emerald-500">
              Save Personal Risk Configuration
            </button>
          </div>
        </form>
      </Card>

      <Card className="p-4 text-xs space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Verified Groww NSE Statutory Cost Schedule</h2>
          <StatusBadge label={`Effective: ${settings?.cost_config?.effective_date || "2026-01-01"}`} tone="info" />
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono text-[11px] text-slate-400">
          <div>Brokerage: 0.1% (min ₹5, max ₹20)</div>
          <div>Intraday STT: 0.025% (Sell)</div>
          <div>Delivery STT: 0.1% (Buy & Sell)</div>
          <div>NSE Txn: 0.00297% · SEBI: 0.0001%</div>
          <div>Intraday Stamp: 0.003% (Buy)</div>
          <div>Delivery Stamp: 0.015% (Buy)</div>
          <div>GST: 18% on Brok+Txn+SEBI</div>
          <div>Delivery DP: ₹23.50 + GST (Sell)</div>
        </div>
      </Card>
    </div>
  );
}
