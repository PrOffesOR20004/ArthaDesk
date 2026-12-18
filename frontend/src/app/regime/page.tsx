"use client";

import React, { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge, stateTone } from "@/components/ui";

export default function RegimeIntelligencePage() {
  const { mode, version } = useDataMode();
  const [defs, setDefs] = useState<any>(null);
  const [overview, setOverview] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/v1/strategies/definitions").then(setDefs).catch(() => {});
    apiFetch(`/api/v1/market/overview?mode=${mode}`).then(setOverview).catch(() => {});
  }, [mode, version]);

  const regimeMap = defs?.regime_strategy_map || {};
  const weights = defs?.experimental_scoring_weights || {};

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Market Regime & Adaptive Strategy Intelligence</h1>
        <p className="text-xs text-slate-500">
          Transparent 5-state deterministic regime engine, adaptive strategy prioritisation hypothesis, and experimental directional scoring weights (-100 to +100).
        </p>
      </div>

      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-[11px] font-mono uppercase text-slate-500">Current NIFTY 50 Detected Regime</div>
            <div className="mt-1 flex items-center gap-2">
              <StatusBadge
                label={overview?.regime?.regime || "UNCERTAIN"}
                tone={stateTone(overview?.regime?.regime || "UNCERTAIN")}
              />
              <span className="text-xs text-slate-400">{overview?.regime?.confidence_note}</span>
            </div>
          </div>
          <StatusBadge label="DETERMINISTIC RULES · NO OPAQUE ML" tone="info" />
        </div>
        <p className="mt-3 text-xs text-slate-300 bg-slate-100 dark:bg-[#131a27] rounded-lg p-3">
          {overview?.regime?.action_guidance || "Conflicting or insufficient inputs produce UNCERTAIN rather than forced certainty."}
        </p>
      </Card>

      {/* Adaptive Prioritisation Matrix */}
      <Card className="overflow-x-auto">
        <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold">Adaptive Strategy Prioritisation Matrix (Initial Hypothesis)</h2>
          <StatusBadge label="VALIDATE VIA OOS BACKTEST" tone="warn" />
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Regime</th>
              <th className="px-4 py-2.5">Prioritised Strategies</th>
              <th className="px-4 py-2.5">Guidance</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-800/70">
            {Object.entries(regimeMap).map(([reg, cfg]: [string, any]) => (
              <tr key={reg}>
                <td className="px-4 py-3"><StatusBadge label={reg} tone={stateTone(reg)} /></td>
                <td className="px-4 py-3 font-mono text-[11px]">
                  {cfg.prioritised?.length ? cfg.prioritised.join(", ") : "WAIT / NO TRADE"}
                </td>
                <td className="px-4 py-3 text-slate-400">{cfg.action_guidance}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {/* Experimental Scoring Weights */}
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-sm font-semibold">Combined Directional Scoring Weights (-100 to +100)</h2>
            <p className="text-xs text-slate-500">
              Experimental starting weights (Spec §27). Missing inputs produce INCOMPLETE — weights are never silently redistributed. Not a probability of profit.
            </p>
          </div>
          <StatusBadge label="EXPERIMENTAL · UNCALIBRATED" tone="warn" />
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
          {Object.entries(weights).map(([k, v]: [string, any]) => (
            <div key={k} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-center">
              <div className="text-[10px] font-mono uppercase text-slate-500">{k.replace(/_/g, " ")}</div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-400">{v}</div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
