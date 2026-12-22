"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Compass, Volume2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { loadVoiceSettings, voiceAlertManager } from "@/lib/voiceAlerts";
import { Card, StatusBadge } from "@/components/ui";

export function PlainEnglishDecisionBanner() {
  const [data, setData] = useState<any>(null);

  const load = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/decisions/summary");
      setData(res);
    } catch {
      // preserve prior state
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      load();
    }, 30000);
    return () => clearInterval(id);
  }, [load]);

  if (!data) return null;

  const regime = data.market_regime || {};
  const buy = data.buy_decision || {};
  const funnel = data.coverage_funnel || {};
  const regimeTone =
    regime.regime === "BULLISH"
      ? "bull"
      : regime.regime === "BEARISH" || regime.regime === "HIGHLY VOLATILE"
      ? "bear"
      : "warn";

  const speakSummary = () => {
    if (!data.spoken_market_summary) return;
    voiceAlertManager.enqueue(
      data.spoken_market_summary,
      "INFO",
      undefined,
      0,
      { ...loadVoiceSettings(), enabled: true, dnd: false, mode: "ALL_POSITION_ALERTS" }
    );
  };

  return (
    <Card className="p-3.5 border-sky-500/30 bg-gradient-to-r from-sky-500/[0.06] via-transparent to-emerald-500/[0.06] space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Compass className="h-4 w-4 text-sky-400" />
          <span className="text-xs font-bold tracking-tight text-slate-900 dark:text-slate-100">
            TODAY&apos;S PLAIN-ENGLISH DECISIONS (v0.8.0)
          </span>
          <StatusBadge label={`NEW BUYS: ${buy.primary_status || "WAIT"}`} tone="warn" />
          <StatusBadge label={`MARKET: ${regime.regime || "CHECKING"}`} tone={regimeTone} />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono text-slate-500">
          <span>
            Coverage: {(funnel.ltp_covered || 0).toLocaleString("en-IN")}/{(funnel.eligible_nse_eq || 0).toLocaleString("en-IN")} LTP ({funnel.ltp_coverage_pct || 0}%) · {funnel.candles_5m_covered || 0} 5m
          </span>
          <button
            type="button"
            onClick={speakSummary}
            className="inline-flex items-center gap-1 rounded border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-semibold text-sky-300 hover:bg-sky-500/20"
          >
            <Volume2 className="h-3 w-3" />
            Speak Summary
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
        <div className="rounded-lg border border-slate-200 dark:border-slate-800/80 bg-white/60 dark:bg-[#0b1019]/70 px-3 py-2">
          <div className="text-[10px] font-mono uppercase text-amber-400 font-semibold">New Opportunities — {buy.primary_status || "WAIT"}</div>
          <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5 leading-snug">{buy.plain_english}</p>
        </div>
        <div className="rounded-lg border border-slate-200 dark:border-slate-800/80 bg-white/60 dark:bg-[#0b1019]/70 px-3 py-2">
          <div className="text-[10px] font-mono uppercase text-sky-400 font-semibold">Broader NSE Regime — {regime.regime}</div>
          <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5 leading-snug">{regime.plain_english}</p>
        </div>
      </div>
    </Card>
  );
}
