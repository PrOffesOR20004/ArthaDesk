"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Bell,
  BellOff,
  Mic,
  RefreshCw,
  ShieldAlert,
  Volume2,
  VolumeX,
} from "lucide-react";
import { apiFetch, formatINR, formatIST, formatNum, formatPct } from "@/lib/api";
import { useLiveTicks } from "@/lib/dataMode";
import {
  DEFAULT_VOICE_SETTINGS,
  VoiceAlertSettings,
  getAvailableVoices,
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  loadVoiceSettings,
  saveVoiceSettings,
  showBrowserDesktopNotification,
  startVoiceQuestion,
  voiceAlertManager,
} from "@/lib/voiceAlerts";
import { Card, StatusBadge } from "@/components/ui";

function severityTone(sev?: string): "bull" | "bear" | "warn" | "info" | "neutral" {
  const s = String(sev || "").toUpperCase();
  if (s === "URGENT" || s === "CRITICAL") return "bear";
  if (s === "WARNING" || s === "HIGH") return "warn";
  if (s === "WATCH" || s === "MEDIUM") return "info";
  return "bull";
}

function actionTone(act?: string): "bull" | "bear" | "warn" | "info" | "neutral" {
  const a = String(act || "").toUpperCase();
  if (a.includes("URGENT") || a.includes("RECONCILIATION")) return "bear";
  if (a.includes("EXIT") || a.includes("REDUCE") || a.includes("STALE") || a.includes("CAUTION")) return "warn";
  if (a.includes("TARGET")) return "bull";
  return "info";
}

export function LivePositionsPanel({ compact = false }: { compact?: boolean }) {
  const liveTicks = useLiveTicks();
  const [surv, setSurv] = useState<any>(null);
  const [syncing, setSyncing] = useState(false);
  const [voiceSettings, setVoiceSettings] = useState<VoiceAlertSettings>(DEFAULT_VOICE_SETTINGS);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [showControls, setShowControls] = useState(false);
  const [notifPerm, setNotifPerm] = useState<string>("default");
  const [qaInput, setQaInput] = useState("");
  const [listening, setListening] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    setVoiceSettings(loadVoiceSettings());
    if (typeof window !== "undefined") {
      if (typeof Notification !== "undefined") setNotifPerm(Notification.permission);
      if (isSpeechSynthesisSupported()) {
        const refreshVoices = () => setVoices(getAvailableVoices());
        refreshVoices();
        window.speechSynthesis.onvoiceschanged = refreshVoices;
      }
    }
  }, []);

  const loadSurveillance = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/portfolio/surveillance");
      setSurv(res);
    } catch {
      // keep previous snapshot visibly stale
    }
  }, []);

  useEffect(() => {
    loadSurveillance();
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadSurveillance();
    }, 15000);
    return () => clearInterval(id);
  }, [loadSurveillance]);

  // Listen to real-time WebSocket position alerts for voice + desktop notifications
  useEffect(() => {
    const onPosAlert = (ev: Event) => {
      const data = (ev as CustomEvent).detail;
      if (!data) return;
      const sev = String(data.severity || "INFO").toUpperCase() as any;
      const sym = String(data.symbol || "POSITION");
      const msg = String(data.reason || "Position condition detected.");
      const rec = String(data.recommended_action || "Review position on Groww.");

      // Display desktop notification if permission granted
      const shown = showBrowserDesktopNotification(
        `ArthaDesk ${sev}: ${sym}`,
        `${msg} ${rec}`,
        `pos-${sym}-${data.event || "alert"}`
      );
      if (data.id) {
        apiFetch(`/api/v1/workspace/alerts/${data.id}/delivered?displayed=${shown ? "true" : "true"}`, {
          method: "POST",
        }).catch(() => undefined);
      }
      // Enqueue real spoken warning (only fires if voice enabled & not DND)
      const spokenText = `${sev === "URGENT" ? "Urgent position alert" : "Attention"}. ${sym}. ${msg} ${rec}`;
      voiceAlertManager.enqueue(spokenText, sev, `${sym}:${data.event}`, 120_000, loadVoiceSettings());
      loadSurveillance();
    };
    window.addEventListener("arthadesk:position_alert", onPosAlert);
    return () => window.removeEventListener("arthadesk:position_alert", onPosAlert);
  }, [loadSurveillance]);

  const updateVoice = (patch: Partial<VoiceAlertSettings>) => {
    setVoiceSettings((prev) => {
      const next = { ...prev, ...patch };
      saveVoiceSettings(next);
      return next;
    });
  };

  const handleToggleVoice = () => {
    const nextEnabled = !voiceSettings.enabled;
    const next = { ...voiceSettings, enabled: nextEnabled };
    setVoiceSettings(next);
    saveVoiceSettings(next);
    if (nextEnabled) {
      voiceAlertManager.testVoice(next);
      setStatusMsg("Voice alerts enabled. Speech synthesis active while this browser tab is open.");
    } else {
      voiceAlertManager.stopAll();
      setStatusMsg("Voice alerts disabled.");
    }
  };

  const handleRequestDesktopNotif = async () => {
    if (typeof Notification === "undefined") {
      setStatusMsg("Browser desktop notifications are unsupported here.");
      return;
    }
    const perm = await Notification.requestPermission();
    setNotifPerm(perm);
    setStatusMsg(
      perm === "granted"
        ? "Desktop notifications enabled."
        : "Desktop notifications blocked/dismissed by browser."
    );
  };

  const handleSyncNow = async () => {
    setSyncing(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch("/api/v1/portfolio/surveillance/run?sync_broker=true", { method: "POST" });
      setSurv(res);
      setStatusMsg("Synced actual Groww positions & refreshed live risk surveillance.");
    } catch (e: any) {
      setStatusMsg(e?.message || "Groww sync failed — previous verified snapshot preserved.");
    } finally {
      setSyncing(false);
    }
  };

  const askAssistant = (question: string) => {
    const q = question.trim();
    if (!q) return;
    window.dispatchEvent(new CustomEvent("arthadesk:open_ai", { detail: { prompt: q, tab: "chat", autoSend: true } }));
  };

  const handleMic = () => {
    if (!isSpeechRecognitionSupported()) {
      setStatusMsg("Microphone speech recognition not supported in this browser — type your question below.");
      return;
    }
    setListening(true);
    startVoiceQuestion(
      (txt) => {
        setListening(false);
        setQaInput(txt);
        askAssistant(txt);
      },
      (err) => {
        setListening(false);
        setStatusMsg(err);
      }
    );
  };

  const positions: any[] = surv?.actual_open_intraday_trades || [];
  const reconStatus: string = surv?.reconciliation_status || "CHECKING";
  const speechOk = isSpeechSynthesisSupported();

  return (
    <Card className="p-4 border-emerald-500/30 bg-white dark:bg-[#0e1420] space-y-3" data-testid="my-live-positions-panel">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-bold tracking-tight text-slate-900 dark:text-slate-100">
            MY LIVE POSITIONS (Actual Groww Intraday)
          </h2>
          <StatusBadge
            label={`RECON: ${reconStatus}`}
            tone={reconStatus === "SYNCED" ? "bull" : reconStatus === "ERROR" ? "bear" : "warn"}
          />
          <span className="text-[11px] font-mono text-slate-500">
            Open: {positions.length} · Closed Today: {surv?.closed_intraday_today_count ?? 0}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={handleToggleVoice}
            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold border ${
              voiceSettings.enabled && !voiceSettings.dnd
                ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                : "border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-300"
            }`}
            title={speechOk ? "Toggle real spoken voice alerts" : "SpeechSynthesis unavailable"}
          >
            {voiceSettings.enabled && !voiceSettings.dnd ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            {voiceSettings.enabled ? (voiceSettings.dnd ? "Voice DND" : "Voice ON") : "Enable Voice"}
          </button>
          <button
            type="button"
            onClick={() => setShowControls((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            {notifPerm === "granted" ? <Bell className="h-3.5 w-3.5 text-emerald-400" /> : <BellOff className="h-3.5 w-3.5 text-amber-400" />}
            Alerts
          </button>
          <button
            type="button"
            disabled={syncing}
            onClick={handleSyncNow}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Syncing..." : "Sync Groww"}
          </button>
        </div>
      </div>

      {/* Expandable Voice & Notification Controls */}
      {showControls && (
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0b1019] p-3 text-xs space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => voiceAlertManager.testVoice(voiceSettings)}
              className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 font-semibold text-emerald-400"
            >
              Test Voice
            </button>
            <button
              type="button"
              onClick={() => updateVoice({ dnd: !voiceSettings.dnd })}
              className={`rounded border px-2.5 py-1 ${voiceSettings.dnd ? "border-amber-500/50 bg-amber-500/15 text-amber-300" : "border-slate-700 text-slate-300"}`}
            >
              {voiceSettings.dnd ? "DND: ON" : "DND: OFF"}
            </button>
            <select
              value={voiceSettings.mode}
              onChange={(e) => updateVoice({ mode: e.target.value as any })}
              className="rounded border border-slate-700 bg-white dark:bg-[#0e1420] px-2 py-1"
            >
              <option value="ALL_POSITION_ALERTS">All Position Alerts</option>
              <option value="URGENT_ONLY">Critical / Urgent Only</option>
            </select>
            <select
              value={voiceSettings.voiceURI}
              onChange={(e) => updateVoice({ voiceURI: e.target.value })}
              className="rounded border border-slate-700 bg-white dark:bg-[#0e1420] px-2 py-1 max-w-[180px]"
            >
              <option value="">Default Voice (en-IN)</option>
              {voices.map((v) => (
                <option key={v.voiceURI} value={v.voiceURI}>
                  {v.name} ({v.lang})
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1 text-[11px] text-slate-400">
              Rate
              <input
                type="range"
                min="0.7"
                max="1.4"
                step="0.1"
                value={voiceSettings.rate}
                onChange={(e) => updateVoice({ rate: Number(e.target.value) })}
                className="w-16"
              />
              {voiceSettings.rate.toFixed(1)}x
            </label>
            <label className="flex items-center gap-1 text-[11px] text-slate-400">
              Vol
              <input
                type="range"
                min="0"
                max="1"
                step="0.1"
                value={voiceSettings.volume}
                onChange={(e) => updateVoice({ volume: Number(e.target.value) })}
                className="w-16"
              />
              {Math.round(voiceSettings.volume * 100)}%
            </label>
            <label className="flex items-center gap-1 text-[11px] text-slate-400">
              <input
                type="checkbox"
                checked={voiceSettings.repeatUrgent}
                onChange={(e) => updateVoice({ repeatUrgent: e.target.checked })}
              />
              Repeat Urgent
            </label>
            <button
              type="button"
              onClick={handleRequestDesktopNotif}
              className="rounded border border-slate-600 px-2.5 py-1 text-[11px] hover:bg-slate-800"
            >
              Desktop Notif: {notifPerm}
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button
              type="button"
              onClick={handleMic}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] ${
                listening ? "border-rose-500 text-rose-400 bg-rose-500/10" : "border-slate-700 text-slate-300"
              }`}
            >
              <Mic className="h-3 w-3" />
              {listening ? "Listening..." : "Ask by Voice"}
            </button>
            <input
              value={qaInput}
              onChange={(e) => setQaInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") askAssistant(qaInput);
              }}
              placeholder='Ask e.g. "How is KROSS performing?" or "Which position needs attention?"'
              className="flex-1 min-w-[200px] rounded border border-slate-700 bg-white dark:bg-[#0e1420] px-2 py-1 text-[11px]"
            />
            <button
              type="button"
              onClick={() => askAssistant(qaInput || "What is happening with my actual open Groww positions?")}
              className="rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white"
            >
              Ask AI
            </button>
          </div>
          <p className="text-[10px] text-amber-400/90">
            Browser limitation: Web Speech alerts stop when this tab or browser is closed/suspended. External remote push (WebPush/Telegram) is NOT CONFIGURED (AMBER).
          </p>
        </div>
      )}

      {statusMsg && <div className="text-[11px] text-slate-400 font-mono">{statusMsg}</div>}

      {/* Live Positions Table / Cards */}
      {positions.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 dark:border-slate-700 p-4 text-xs text-slate-500">
          0 open actual Groww intraday positions reported by the latest broker reconciliation
          {surv?.last_broker_sync_at ? ` (${formatIST(surv.last_broker_sync_at)})` : ""}. Paper positions remain strictly separate.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-[10px] uppercase tracking-wider text-slate-500 text-left">
                <th className="py-1.5 pr-3">Position</th>
                <th className="py-1.5 pr-3 text-right">Qty / Avg</th>
                <th className="py-1.5 pr-3 text-right">Live LTP / Age</th>
                <th className="py-1.5 pr-3 text-right">Gross / Net P&L</th>
                <th className="py-1.5 pr-3 text-right">Exposure</th>
                <th className="py-1.5 pr-3 text-right">VWAP / SL / Tgt</th>
                <th className="py-1.5 pr-3">Trend & State</th>
                <th className="py-1.5">Review Action / Alert</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800/70">
              {positions.map((p) => {
                const sym = String(p.trading_symbol || "").toUpperCase();
                const tick = liveTicks[sym];
                const ltp = tick?.ltp ?? p.current_ltp;
                const qty = Number(p.net_quantity || 0);
                const qtyAbs = Math.abs(qty);
                const avg = Number(p.average_entry_price || 0);
                const isLong = String(p.side || "BUY").toUpperCase() === "BUY";
                const gross =
                  ltp != null && avg > 0 && qtyAbs > 0
                    ? (isLong ? ltp - avg : avg - ltp) * qtyAbs
                    : p.unrealised_pnl;
                const chg = p.estimated_charges != null ? Number(p.estimated_charges) : null;
                const netPnl = gross != null && chg != null ? gross - chg : p.estimated_net_pnl;
                const pct =
                  ltp != null && avg > 0
                    ? ((isLong ? ltp - avg : avg - ltp) / avg) * 100
                    : p.pnl_pct;
                const exposure = ltp != null && qtyAbs > 0 ? ltp * qtyAbs : p.position_exposure;
                const missing: string[] = p.missing_inputs || [];

                return (
                  <tr key={`${sym}-${p.product}`} className="align-top hover:bg-slate-50 dark:hover:bg-slate-900/40">
                    <td className="py-2 pr-3 whitespace-nowrap">
                      <Link href={`/stock/${sym}`} className="font-bold font-mono text-emerald-400 hover:underline">
                        {sym}
                      </Link>
                      <div className="text-[10px] text-slate-500">
                        {p.exchange} · {p.product} ·{" "}
                        <span className={isLong ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                          {p.side}
                        </span>
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-right font-mono whitespace-nowrap">
                      <div>{qty}</div>
                      <div className="text-[10px] text-slate-500">₹{formatNum(avg)}</div>
                    </td>
                    <td className="py-2 pr-3 text-right font-mono whitespace-nowrap">
                      <div className={p.data_is_stale && !tick ? "text-amber-400" : "text-slate-100 font-semibold"}>
                        {ltp != null ? `₹${formatNum(ltp)}` : "UNAVAILABLE"}
                      </div>
                      <div className="text-[10px] text-slate-500">
                        {tick ? "WS LIVE" : p.price_source}
                        {!tick && p.data_age_sec != null ? ` · ${p.data_age_sec}s` : ""}
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-right font-mono whitespace-nowrap">
                      <div className={(gross ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                        {gross != null ? `G: ${formatINR(gross)}` : "UNAVAILABLE"}
                      </div>
                      <div className={`text-[10px] font-semibold ${(netPnl ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                        {netPnl != null ? `N: ${formatINR(netPnl)}` : "N: UNAVAILABLE"}
                        {pct != null ? ` (${formatPct(pct)})` : ""}
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-right font-mono whitespace-nowrap text-slate-300">
                      {exposure != null ? formatINR(exposure) : "—"}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono whitespace-nowrap text-[10px]">
                      <div>VWAP: {p.vwap != null ? `₹${formatNum(p.vwap)}` : "UNAVAIL"}</div>
                      <div className="text-slate-400">
                        SL: {p.stop_loss != null ? `₹${formatNum(p.stop_loss)}` : "UNSET"} · T: {p.target_price != null ? `₹${formatNum(p.target_price)}` : "UNSET"}
                      </div>
                    </td>
                    <td className="py-2 pr-3">
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge label={p.severity || "INFO"} tone={severityTone(p.severity)} />
                        <StatusBadge label={p.monitoring_state || "UNKNOWN"} tone={p.data_is_stale ? "warn" : "info"} />
                      </div>
                      <div className="text-[10px] text-slate-400 mt-1">
                        {p.trend_condition} · {p.momentum_condition}
                      </div>
                      {!compact && missing.length > 0 && (
                        <div className="text-[10px] text-amber-400 mt-0.5">Missing: {missing.join(", ")}</div>
                      )}
                    </td>
                    <td className="py-2 max-w-[280px]">
                      <StatusBadge label={p.suggested_action || "HOLD"} tone={actionTone(p.suggested_action)} />
                      <div className="text-[10px] text-slate-400 mt-1 leading-snug">
                        {p.briefing?.what_happened || p.reason}
                      </div>
                      <div className="text-[10px] text-slate-500 mt-0.5">
                        Alert delivery: {p.latest_alert_delivery_status || "NONE"}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
