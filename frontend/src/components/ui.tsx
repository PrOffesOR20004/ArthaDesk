"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, Info, ShieldAlert, XCircle } from "lucide-react";

export function StatusBadge({
  label,
  tone = "neutral",
}: {
  label: string;
  tone?: "bull" | "bear" | "warn" | "info" | "neutral" | "violet";
}) {
  const styles: Record<string, string> = {
    bull: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30 dark:text-emerald-300",
    bear: "bg-rose-500/15 text-rose-500 border-rose-500/30 dark:text-rose-300",
    warn: "bg-amber-500/15 text-amber-600 border-amber-500/30 dark:text-amber-300",
    info: "bg-sky-500/15 text-sky-600 border-sky-500/30 dark:text-sky-300",
    violet: "bg-violet-500/15 text-violet-600 border-violet-500/30 dark:text-violet-300",
    neutral: "bg-slate-500/15 text-slate-600 border-slate-500/30 dark:text-slate-300",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase ${styles[tone]}`}
    >
      {label}
    </span>
  );
}

export function DataSourceBadge({
  classification,
}: {
  classification: string | null | undefined;
}) {
  const c = (classification || "UNAVAILABLE").toUpperCase();
  if (c === "LIVE") return <StatusBadge label="LIVE" tone="bull" />;
  if (c === "DELAYED") return <StatusBadge label="DELAYED" tone="warn" />;
  if (c === "UNKNOWN") return <StatusBadge label="TIMELINESS: UNKNOWN" tone="neutral" />;
  if (c === "DEMO" || c === "DEMO_FEED" || c === "DEMO DATA") return <StatusBadge label="DEMO" tone="info" />;
  if (c === "HISTORICAL") return <StatusBadge label="HISTORICAL" tone="violet" />;
  if (c === "SIMULATED" || c === "SIMULATION") return <StatusBadge label="SIMULATED" tone="warn" />;
  return <StatusBadge label="UNAVAILABLE" tone="neutral" />;
}

export function stateTone(state: string): "bull" | "bear" | "warn" | "info" | "neutral" {
  const s = (state || "").toUpperCase();
  if (s.includes("CONFIRMED") || s.includes("BULL") || s.includes("BUY") || s.includes("TARGET") || s === "HOLD" || s === "CONNECTED" || s === "VALID" || s === "LIVE") return "bull";
  if (s.includes("BEAR") || s.includes("SELL") || s.includes("INVALID") || s.includes("STOP-LOSS") || s.includes("ERROR") || s.includes("REJECT")) return "bear";
  if (s.includes("PENDING") || s.includes("DEVELOPING") || s.includes("MONITOR") || s.includes("WARN") || s.includes("PARTIAL") || s.includes("VOLATIL") || s.includes("DELAYED") || s.includes("SIMULAT")) return "warn";
  if (s.includes("WATCH") || s.includes("SIDEWAYS") || s.includes("DEMO")) return "info";
  return "neutral";
}

export function DomainBanner({
  domain,
  message,
}: {
  domain:
    | "ACTUAL_GROWW"
    | "MANUAL_ACTUAL"
    | "PAPER_SIMULATED"
    | "HISTORICAL_BACKTEST"
    | "HISTORICAL_REPLAY"
    | "DISCONNECTED"
    | "SHORT_TERM_DELIVERY"
    | "DEMO_FEED"
    | "SIMULATION";
  message: string;
}) {
  const cfg = {
    ACTUAL_GROWW: {
      cls: "bg-sky-500/10 border-sky-500/35 text-sky-800 dark:text-sky-300",
      tag: "ACTUAL GROWW · READ-ONLY",
      icon: <Info className="h-4 w-4 shrink-0" />,
    },
    MANUAL_ACTUAL: {
      cls: "bg-teal-500/10 border-teal-500/35 text-teal-800 dark:text-teal-300",
      tag: "MANUAL ACTUAL · USER-LOGGED LEDGER",
      icon: <Info className="h-4 w-4 shrink-0" />,
    },
    PAPER_SIMULATED: {
      cls: "bg-amber-500/10 border-amber-500/35 text-amber-900 dark:text-amber-300",
      tag: "PAPER / SIMULATED · VIRTUAL FUNDS",
      icon: <AlertTriangle className="h-4 w-4 shrink-0" />,
    },
    HISTORICAL_BACKTEST: {
      cls: "bg-violet-500/10 border-violet-500/35 text-violet-900 dark:text-violet-300",
      tag: "HISTORICAL BACKTEST · PAST DATA",
      icon: <Info className="h-4 w-4 shrink-0" />,
    },
    HISTORICAL_REPLAY: {
      cls: "bg-violet-500/10 border-violet-500/35 text-violet-900 dark:text-violet-300",
      tag: "MARKET REPLAY · ZERO LOOK-AHEAD",
      icon: <CheckCircle2 className="h-4 w-4 shrink-0" />,
    },
    SHORT_TERM_DELIVERY: {
      cls: "bg-emerald-500/10 border-emerald-500/35 text-emerald-900 dark:text-emerald-300",
      tag: "SHORT-TERM 1–2 DAY · DELIVERY LONG ONLY",
      icon: <Info className="h-4 w-4 shrink-0" />,
    },
    DEMO_FEED: {
      cls: "bg-sky-500/10 border-sky-500/40 text-sky-900 dark:text-sky-300",
      tag: "DEMO FEED · HTTP-POLLED · NOT LIVE ACTIONABLE",
      icon: <Info className="h-4 w-4 shrink-0" />,
    },
    SIMULATION: {
      cls: "bg-amber-500/10 border-amber-500/40 text-amber-900 dark:text-amber-300",
      tag: "SIMULATED · DETERMINISTIC FIXTURES",
      icon: <AlertTriangle className="h-4 w-4 shrink-0" />,
    },
    DISCONNECTED: {
      cls: "bg-slate-200/70 dark:bg-slate-500/10 border-slate-300 dark:border-slate-500/30 text-slate-800 dark:text-slate-300",
      tag: "GROWW MARKET DATA UNAVAILABLE · NO FABRICATED DATA",
      icon: <ShieldAlert className="h-4 w-4 shrink-0" />,
    },
  }[domain];

  return (
    <div className={`flex flex-wrap items-center gap-2.5 rounded-lg border px-3.5 py-2 text-xs ${cfg.cls}`}>
      {cfg.icon}
      <span className="font-mono font-bold tracking-wider">{cfg.tag}</span>
      <span className="opacity-90">{message}</span>
    </div>
  );
}

export function Card({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-xl border border-slate-200 dark:border-slate-800/90 bg-white dark:bg-[#0f141e] shadow-sm ${className}`}
    >
      {children}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  sub,
  tone = "neutral",
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "bull" | "bear" | "warn" | "info" | "neutral";
}) {
  const valColor = {
    bull: "text-emerald-500 dark:text-emerald-400",
    bear: "text-rose-500 dark:text-rose-400",
    warn: "text-amber-500 dark:text-amber-400",
    info: "text-sky-500 dark:text-sky-400",
    neutral: "text-slate-900 dark:text-slate-100",
  }[tone];

  return (
    <Card className="p-3.5 sm:p-4 min-w-0 overflow-hidden">
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400 break-words">
        {label}
      </div>
      <div className={`mt-1.5 font-mono text-base sm:text-xl font-bold tabular-nums break-words leading-tight ${valColor}`}>
        {value}
      </div>
      {sub && (
        <div className="mt-1 text-xs leading-snug text-slate-500 dark:text-slate-400 break-words">
          {sub}
        </div>
      )}
    </Card>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 dark:border-slate-800 bg-slate-50/50 dark:bg-[#0c1018] px-6 py-10 text-center">
      <XCircle className="h-8 w-8 text-slate-400 dark:text-slate-600 mb-3" />
      <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">{title}</h3>
      <p className="mt-1.5 max-w-lg text-xs leading-relaxed text-slate-500 dark:text-slate-400">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ScoreBar({ score }: { score: number | null | undefined }) {
  if (score === null || score === undefined) {
    return <span className="font-mono text-xs text-slate-500">INCOMPLETE</span>;
  }
  const clamped = Math.max(-100, Math.min(100, score));
  const isPos = clamped >= 0;
  const pct = Math.abs(clamped) / 2;
  return (
    <div className="w-full">
      <div className="flex items-center justify-between text-xs font-mono mb-1">
        <span className="text-rose-400">-100</span>
        <span className={isPos ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
          {clamped > 0 ? `+${clamped.toFixed(1)}` : clamped.toFixed(1)}
        </span>
        <span className="text-emerald-400">+100</span>
      </div>
      <div className="relative h-2 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
        <div className="absolute left-1/2 top-0 h-full w-px bg-slate-500" />
        <div
          className={`absolute top-0 h-full ${isPos ? "bg-emerald-500 left-1/2" : "bg-rose-500 right-1/2"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
