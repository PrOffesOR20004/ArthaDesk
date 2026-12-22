"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Bell, Brain, CheckCircle2, RefreshCw, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { apiFetch, formatIST } from "@/lib/api";
import { Card, StatusBadge } from "@/components/ui";

export default function SettingsPage() {
  const [settings, setSettings] = useState<any>(null);
  const [form, setForm] = useState<any>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [riskErr, setRiskErr] = useState<string | null>(null);

  // ArthaDesk AI Settings & Memory state
  const [aiStatus, setAiStatus] = useState<any>(null);
  const [aiForm, setAiForm] = useState<any>({
    active_provider: "ollama",
    anthropic_model: "claude-sonnet-4-20250514",
    anthropic_api_key: "",
    fcc_base_url: "",
    fcc_model: "claude-sonnet-4-20250514",
    fcc_api_key: "",
    ollama_base_url: "http://127.0.0.1:11434",
    ollama_model: "qwen2.5:3b",
    web_research_enabled: true,
    voice_enabled: true,
    memory_enabled: true,
    response_style: "concise",
    daily_token_budget: 250000,
    tavily_api_key: "",
  });
  const [aiMsg, setAiMsg] = useState<string | null>(null);
  const [aiErr, setAiErr] = useState<string | null>(null);
  const [savingAi, setSavingAi] = useState(false);
  const [fccCatalog, setFccCatalog] = useState<any>(null);
  const [refreshingModels, setRefreshingModels] = useState(false);

  const [memories, setMemories] = useState<any[]>([]);
  const [newMemKey, setNewMemKey] = useState("");
  const [newMemVal, setNewMemVal] = useState("");
  const [memMsg, setMemMsg] = useState<string | null>(null);

  // Notification permission state
  const [notifPerm, setNotifPerm] = useState<string>("unsupported");
  const [notifMsg, setNotifMsg] = useState<string | null>(null);

  const loadAi = useCallback(async (forceRefresh = false) => {
    try {
      const [st, mem, fccMod] = await Promise.all([
        apiFetch(`/api/v1/ai/status?force_refresh=${forceRefresh}`),
        apiFetch("/api/v1/ai/memory"),
        apiFetch(`/api/v1/ai/fcc/models?force_refresh=${forceRefresh}`).catch(() => null),
      ]);
      setAiStatus(st);
      if (fccMod) setFccCatalog(fccMod);
      const s = st?.provider?.settings;
      if (s) {
        setAiForm((prev: any) => ({
          ...prev,
          active_provider: s.preferred_provider || "fcc",
          anthropic_model: s.preferred_model || "claude-sonnet-4-20250514",
          fcc_base_url: s.fcc_base_url || "http://127.0.0.1:8082",
          fcc_model: s.fcc_model || "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
          ollama_base_url: s.ollama_base_url || "http://127.0.0.1:11434",
          ollama_model: s.ollama_model || "gemma3:1b",
          web_research_enabled: Boolean(s.web_search_enabled),
          voice_enabled: Boolean(s.voice_enabled),
          memory_enabled: Boolean(s.memory_enabled),
          response_style: s.response_style || "quick",
          daily_token_budget: s.daily_token_budget ?? 250000,
          anthropic_api_key: "",
          fcc_api_key: "",
          tavily_api_key: "",
        }));
      }
      setMemories(mem?.items || []);
    } catch {
      // ignore if AI endpoint unavailable
    }
  }, []);

  const refreshFccModels = async () => {
    setRefreshingModels(true);
    try {
      await loadAi(true);
    } finally {
      setRefreshingModels(false);
    }
  };

  useEffect(() => {
    apiFetch("/api/v1/settings").then((s) => {
      setSettings(s);
      setForm({
        theme: s.theme ?? "dark",
        total_trading_capital: s.total_trading_capital ?? "",
        available_capital: s.available_capital ?? "",
        max_risk_per_trade_amount: s.max_risk_per_trade_amount ?? "",
        max_risk_per_trade_pct: s.max_risk_per_trade_pct ?? "",
        max_daily_loss: s.max_daily_loss ?? "",
        max_trades_per_day: s.max_trades_per_day ?? "",
        max_simultaneous_positions: s.max_simultaneous_positions ?? "",
        max_capital_exposure_pct: s.max_capital_exposure_pct ?? "",
        max_sector_exposure_pct: s.max_sector_exposure_pct ?? "",
        min_net_rr_ratio: s.min_net_rr_ratio ?? 2.0,
        max_consecutive_losses: s.max_consecutive_losses ?? "",
        loss_cooldown_minutes: s.loss_cooldown_minutes ?? 30,
        min_liquidity_traded_value: s.min_liquidity_traded_value ?? "",
        max_spread_pct: s.max_spread_pct ?? 0.25,
        intraday_squareoff_time_ist: s.intraday_squareoff_time_ist ?? "15:15",
        preferred_sectors: (s.preferred_sectors || []).join(", "),
        excluded_stocks: (s.excluded_stocks || []).join(", "),
        trading_horizon: s.trading_horizon ?? "",
        max_portfolio_concentration_pct: s.max_portfolio_concentration_pct ?? "",
      });
    });
    loadAi();
    if (typeof window !== "undefined" && "Notification" in window) {
      setNotifPerm(Notification.permission);
    }
  }, [loadAi]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setRiskErr(null);
    const payload: any = {};
    const stringFields = new Set(["theme", "intraday_squareoff_time_ist", "trading_horizon"]);
    const listFields = new Set(["preferred_sectors", "excluded_stocks"]);

    for (const [k, v] of Object.entries(form)) {
      if (listFields.has(k)) {
        payload[k] = String(v || "")
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean);
        continue;
      }
      if (v === "" || v === null || v === undefined) continue;
      if (stringFields.has(k)) {
        payload[k] = String(v);
      } else {
        const num = Number(v);
        if (!Number.isFinite(num)) {
          setRiskErr(`Invalid numeric value for ${k}.`);
          return;
        }
        payload[k] = num;
      }
    }
    try {
      const updated = await apiFetch("/api/v1/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setSettings(updated);
      setMsg("Personal risk limits & preferences validated and saved to PostgreSQL.");
      setTimeout(() => setMsg(null), 5000);
    } catch (err: any) {
      setRiskErr(err?.message || "Settings validation failed.");
    }
  };

  const saveAiSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingAi(true);
    setAiMsg(null);
    setAiErr(null);
    try {
      const payload: Record<string, any> = {
        preferred_provider: aiForm.active_provider,
        preferred_model: aiForm.anthropic_model,
        fcc_base_url: aiForm.fcc_base_url || null,
        fcc_model: aiForm.fcc_model || null,
        ollama_base_url: aiForm.ollama_base_url,
        ollama_model: aiForm.ollama_model,
        web_search_enabled: Boolean(aiForm.web_research_enabled),
        voice_enabled: Boolean(aiForm.voice_enabled),
        memory_enabled: Boolean(aiForm.memory_enabled),
        response_style: aiForm.response_style,
        daily_token_budget: Number(aiForm.daily_token_budget || 200000),
      };
      if (aiForm.anthropic_api_key.trim()) payload.anthropic_api_key = aiForm.anthropic_api_key.trim();
      if (aiForm.fcc_api_key.trim()) payload.fcc_api_key = aiForm.fcc_api_key.trim();

      await apiFetch("/api/v1/ai/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      await loadAi();
      setAiForm((prev: any) => ({
        ...prev,
        anthropic_api_key: "",
        fcc_api_key: "",
        tavily_api_key: "",
      }));
      setAiMsg("ArthaDesk AI provider settings saved (any API keys stored Fernet-encrypted backend-only).");
      setTimeout(() => setAiMsg(null), 5000);
    } catch (err: any) {
      setAiErr(err?.message || "Failed to update AI settings.");
    } finally {
      setSavingAi(false);
    }
  };

  const addMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newMemKey.trim() || !newMemVal.trim()) return;
    setMemMsg(null);
    try {
      await apiFetch("/api/v1/ai/memory", {
        method: "POST",
        body: JSON.stringify({
          category: "preference",
          key: newMemKey.trim(),
          value: newMemVal.trim(),
        }),
      });
      setNewMemKey("");
      setNewMemVal("");
      setMemMsg("Preference saved to ArthaDesk AI memory.");
      await loadAi();
    } catch (err: any) {
      setMemMsg(err?.message || "Rejected by memory safety guard.");
    }
  };

  const removeMemory = async (id: number) => {
    await apiFetch(`/api/v1/ai/memory/${id}`, { method: "DELETE" });
    await loadAi();
  };

  const requestDesktopNotifications = async () => {
    setNotifMsg(null);
    if (typeof window === "undefined" || !("Notification" in window)) {
      setNotifMsg("This browser does not support Desktop Notifications.");
      return;
    }
    const res = await Notification.requestPermission();
    setNotifPerm(res);
    if (res === "granted") {
      try {
        new Notification("ArthaDesk AI Notifications Enabled", {
          body: "High & Critical portfolio protection alerts will appear here while ArthaDesk is open.",
        });
      } catch {
        // ignore
      }
      setNotifMsg("Browser Desktop Notifications granted and tested.");
    } else {
      setNotifMsg(`Notification permission is currently "${res}".`);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Personal Risk Controls, ArthaDesk AI &amp; Notifications</h1>
          <p className="text-xs text-slate-500">
            Configure capital risk limits, AI provider routing (Official Claude / FCC Proxy / Local Ollama / Deterministic), non-sensitive AI memory, and desktop alerts.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            label={settings?.capital_configured ? "CAPITAL CONFIGURED" : "CAPITAL UNCONFIGURED"}
            tone={settings?.capital_configured ? "bull" : "warn"}
          />
          <StatusBadge
            label={
              aiStatus?.provider?.connection_status === "CONNECTED"
                ? `AI: ${String(aiStatus.provider.active_provider_id || "").toUpperCase()} LIVE`
                : "AI: FALLBACK / CHECK"
            }
            tone={aiStatus?.provider?.connection_status === "CONNECTED" ? "bull" : "warn"}
          />
        </div>
      </div>

      {/* SECTION 1: ARTHADESK AI PROVIDER & ASSISTANT SETTINGS */}
      <Card className="p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-emerald-500" />
            <div>
              <h2 className="text-sm font-semibold">ArthaDesk AI Provider &amp; Safety Configuration</h2>
              <p className="text-[11px] text-slate-500">
                Active Status:{" "}
                <span className="font-mono text-slate-300">
                  {aiStatus?.provider?.banner
                    ? `${aiStatus.provider.banner.ai_provider} · ${aiStatus.provider.banner.model} · ${aiStatus.provider.banner.connection}`
                    : "Loading..."}
                </span>
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={refreshingModels}
              onClick={refreshFccModels}
              className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-mono text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${refreshingModels ? "animate-spin" : ""}`} />
              Refresh FCC Models ({fccCatalog?.total_discovered || 0})
            </button>
          </div>
        </div>

        {/* FCC Discovered Upstream Providers & Privacy Disclosure */}
        {fccCatalog?.ok && (
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/[0.06] p-3 text-xs space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-emerald-400">
                FCC Server Primary Gateway Active ({fccCatalog.total_discovered} models discovered via /v1/models)
              </span>
              <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                {Object.entries(fccCatalog.by_upstream || {}).map(([up, cnt]: [string, any]) => (
                  <span key={up} className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-emerald-200">
                    {up}: {cnt} models
                  </span>
                ))}
              </div>
            </div>
            <p className="text-[11px] text-slate-400">
              Official Anthropic API is optional and not required. FCC admin endpoints stay server-side only; minimum structured portfolio facts (never broker tokens or API keys) are sent to verified FCC upstreams.
            </p>
          </div>
        )}

        {/* Provider Health Cards */}
        {aiStatus?.provider?.providers && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            {Object.entries(aiStatus.provider.providers).map(([key, info]: [string, any]) => (
              <div
                key={key}
                className={`rounded-xl border p-2.5 ${
                  aiStatus.provider.active_provider_id === key
                    ? "border-emerald-500/50 bg-emerald-500/8"
                    : "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0d121c]"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-semibold text-[11px]">{info.display_name}</span>
                  <StatusBadge
                    label={info.connection_status}
                    tone={info.connection_status === "CONNECTED" ? "bull" : info.connection_status === "NOT_CONFIGURED" ? "neutral" : "warn"}
                  />
                </div>
                <div className="mt-1 font-mono text-[10px] text-slate-400 truncate">
                  Model: {info.active_model || "—"}
                </div>
                <div className="mt-0.5 text-[10px] text-slate-500 line-clamp-2">{info.detail}</div>
              </div>
            ))}
          </div>
        )}

        <form onSubmit={saveAiSettings} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Active Primary AI Provider</label>
            <select
              value={aiForm.active_provider}
              onChange={(e) => setAiForm({ ...aiForm, active_provider: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            >
              <option value="fcc">FCC Server Gateway (Primary: NVIDIA NIM → OpenRouter)</option>
              <option value="auto">Auto (FCC Server → Local Ollama → Deterministic)</option>
              <option value="ollama">Local Ollama LLM (Private, Localhost)</option>
              <option value="anthropic">Anthropic Official Claude API (Optional)</option>
              <option value="deterministic">Deterministic Grounded Fallback (Offline Safe)</option>
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
              Anthropic API Key ({aiStatus?.provider?.settings?.anthropic_key_configured ? "ENCRYPTED KEY SAVED" : "NOT SET"})
            </label>
            <input
              type="password"
              autoComplete="off"
              value={aiForm.anthropic_api_key}
              onChange={(e) => setAiForm({ ...aiForm, anthropic_api_key: e.target.value })}
              placeholder={aiStatus?.provider?.settings?.anthropic_key_configured ? "Leave blank to keep stored key" : "sk-ant-..."}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Anthropic Model</label>
            <input
              type="text"
              value={aiForm.anthropic_model}
              onChange={(e) => setAiForm({ ...aiForm, anthropic_model: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Ollama Base URL</label>
            <input
              type="text"
              value={aiForm.ollama_base_url}
              onChange={(e) => setAiForm({ ...aiForm, ollama_base_url: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Local Ollama Model</label>
            <input
              type="text"
              value={aiForm.ollama_model}
              onChange={(e) => setAiForm({ ...aiForm, ollama_model: e.target.value })}
              placeholder="qwen2.5:3b"
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">FCC Proxy Base URL (Optional)</label>
            <input
              type="text"
              value={aiForm.fcc_base_url}
              onChange={(e) => setAiForm({ ...aiForm, fcc_base_url: e.target.value })}
              placeholder="http://127.0.0.1:8082"
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
              FCC Proxy Token ({aiStatus?.provider?.settings?.fcc_key_configured ? "ENCRYPTED SAVED" : "OPTIONAL"})
            </label>
            <input
              type="password"
              autoComplete="off"
              value={aiForm.fcc_api_key}
              onChange={(e) => setAiForm({ ...aiForm, fcc_api_key: e.target.value })}
              placeholder="Optional proxy token"
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">FCC Primary Model Override</label>
            <input
              type="text"
              value={aiForm.fcc_model}
              onChange={(e) => setAiForm({ ...aiForm, fcc_model: e.target.value })}
              placeholder="nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b"
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Response Style</label>
            <select
              value={aiForm.response_style}
              onChange={(e) => setAiForm({ ...aiForm, response_style: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            >
              <option value="quick">Quick Answer (Default: 3–5 concise sentences)</option>
              <option value="detailed">Detailed Explanation</option>
              <option value="technical">Technical Analysis</option>
              <option value="quant">Quantitative Research</option>
              <option value="diagnostics">System Diagnostics</option>
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Daily Token Budget</label>
            <input
              type="number"
              min={5000}
              step={5000}
              value={aiForm.daily_token_budget}
              onChange={(e) => setAiForm({ ...aiForm, daily_token_budget: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            />
          </div>

          <div className="sm:col-span-2 lg:col-span-3 flex flex-wrap items-center gap-5 pt-1">
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={aiForm.web_research_enabled}
                onChange={(e) => setAiForm({ ...aiForm, web_research_enabled: e.target.checked })}
                className="accent-emerald-500"
              />
              <span>Enable Public Web Research (News / General Facts)</span>
            </label>
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={aiForm.voice_enabled}
                onChange={(e) => setAiForm({ ...aiForm, voice_enabled: e.target.checked })}
                className="accent-emerald-500"
              />
              <span>Enable Browser Voice Input / Speech Output</span>
            </label>
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={aiForm.memory_enabled}
                onChange={(e) => setAiForm({ ...aiForm, memory_enabled: e.target.checked })}
                className="accent-emerald-500"
              />
              <span>Enable Non-Sensitive Preference Memory</span>
            </label>
          </div>

          <div className="sm:col-span-2 lg:col-span-3 flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
            <div className="text-[11px]">
              {aiMsg && <span className="text-emerald-400">{aiMsg}</span>}
              {aiErr && <span className="text-rose-400">{aiErr}</span>}
              {!aiMsg && !aiErr && (
                <span className="text-slate-500">
                  <ShieldCheck className="inline h-3.5 w-3.5 mr-1 text-sky-400" />
                  Secrets are Fernet-encrypted backend-only and never returned to the browser.
                </span>
              )}
            </div>
            <button
              type="submit"
              disabled={savingAi}
              className="rounded-lg bg-emerald-600 px-5 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              {savingAi ? "Saving..." : "Save AI Configuration"}
            </button>
          </div>
        </form>
      </Card>

      {/* SECTION 2: AI MEMORY & NOTIFICATION PERMISSIONS */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Brain className="h-4 w-4 text-sky-400" />
              <h2 className="text-sm font-semibold">ArthaDesk AI Memory (User-Controlled)</h2>
            </div>
            <StatusBadge label={`${memories.length} ITEMS`} tone="info" />
          </div>
          <p className="text-[11px] text-slate-500">
            Stores only non-sensitive trading preferences (never credentials or API keys). You can inspect or delete any memory item below.
          </p>
          <form onSubmit={addMemory} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={newMemKey}
              onChange={(e) => setNewMemKey(e.target.value)}
              placeholder="Key (e.g. preferred_sectors)"
              className="flex-1 min-w-[140px] rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5 font-mono"
            />
            <input
              type="text"
              value={newMemVal}
              onChange={(e) => setNewMemVal(e.target.value)}
              placeholder="Value (e.g. Banking, Energy)"
              className="flex-1 min-w-[160px] rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1.5"
            />
            <button
              type="submit"
              className="rounded-lg bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500"
            >
              Add
            </button>
          </form>
          {memMsg && <div className="text-[11px] text-amber-400">{memMsg}</div>}
          <div className="space-y-1.5 max-h-48 overflow-y-auto">
            {memories.length === 0 ? (
              <div className="text-slate-500 py-2">No saved AI memory items yet.</div>
            ) : (
              memories.map((m) => (
                <div
                  key={m.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 px-2.5 py-1.5"
                >
                  <div className="min-w-0">
                    <span className="font-mono text-sky-400">{m.key}:</span>{" "}
                    <span className="text-slate-200">{m.value}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeMemory(m.id)}
                    aria-label={`Delete memory ${m.key}`}
                    className="rounded p-1 text-slate-400 hover:bg-rose-500/20 hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </Card>

        <Card className="p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-amber-400" />
              <h2 className="text-sm font-semibold">Proactive Monitoring &amp; Desktop Notifications</h2>
            </div>
            <StatusBadge
              label={`BROWSER: ${notifPerm.toUpperCase()}`}
              tone={notifPerm === "granted" ? "bull" : "warn"}
            />
          </div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            The backend Proactive Monitor runs continuously while ArthaDesk is running on this machine, checking portfolio concentration, holding stop-loss levels, ML drift locks, and Groww token expiry.
          </p>
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/8 p-2.5 text-[11px] text-amber-300">
            <strong>Availability Disclosure:</strong> On a local PC/laptop, background monitoring pauses if the machine sleeps or shuts down. True 24/7 delivery requires an always-on host/server or configured Telegram/Email channel.
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={requestDesktopNotifications}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 font-semibold text-white hover:bg-emerald-500"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Enable &amp; Test Desktop Notification
            </button>
            {aiStatus?.proactive_monitor?.last_cycle_ist && (
              <span className="font-mono text-[10px] text-slate-500">
                Last Scan: {formatIST(aiStatus.proactive_monitor.last_cycle_ist)}
              </span>
            )}
          </div>
          {notifMsg && <div className="text-emerald-400 text-[11px]">{notifMsg}</div>}
        </Card>
      </div>

      {/* SECTION 3: PERSONAL RISK CONTROLS (PRESERVED FROM v0.7.2) */}
      <Card className="p-4">
        <div className="mb-3">
          <h2 className="text-sm font-semibold">Personal Capital &amp; Risk Limits</h2>
          <p className="text-[11px] text-slate-500">
            Capital, preferences, and concentration limits remain unconfigured until you explicitly enter them. Risk limits are loss controls, not profit targets.
          </p>
        </div>
        <form onSubmit={save} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
          {[
            { k: "total_trading_capital", label: "Total Trading Capital (₹)" },
            { k: "available_capital", label: "Available Capital (₹)" },
            { k: "max_risk_per_trade_amount", label: "Max Loss Per Trade (₹)" },
            { k: "max_risk_per_trade_pct", label: "Max Risk Per Trade (%)" },
            { k: "max_daily_loss", label: "Max Daily Loss Limit (₹)" },
            { k: "max_trades_per_day", label: "Max Trades Per Day" },
            { k: "max_simultaneous_positions", label: "Max Simultaneous Positions" },
            { k: "max_capital_exposure_pct", label: "Max Capital Exposure (%)" },
            { k: "max_sector_exposure_pct", label: "Max Sector Exposure (%)" },
            { k: "min_net_rr_ratio", label: "Minimum Net Risk:Reward (default 2.0)" },
            { k: "max_consecutive_losses", label: "Max Consecutive Losses Before Cooldown" },
            { k: "loss_cooldown_minutes", label: "Cooldown After Losses (minutes)" },
            { k: "min_liquidity_traded_value", label: "Minimum Liquidity Traded Value (₹)" },
            { k: "max_spread_pct", label: "Maximum Bid-Ask Spread (%)" },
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
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">Theme</label>
            <select
              value={form.theme ?? "dark"}
              onChange={(e) => setForm({ ...form, theme: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-3 py-2 font-mono"
            >
              <option value="dark">dark</option>
              <option value="light">light</option>
            </select>
          </div>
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

          <div className="sm:col-span-2 lg:col-span-3 flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
            <div>
              {msg && <span className="text-emerald-400">{msg}</span>}
              {riskErr && <span className="text-rose-400">{riskErr}</span>}
            </div>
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
          <div>Delivery STT: 0.1% (Buy &amp; Sell)</div>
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
