"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

export default function DailyOpsAndReadinessPage() {
  const { mode, version } = useDataMode();
  const [checklist, setChecklist] = useState<any>(null);
  const [eligibility, setEligibility] = useState<any>(null);
  const [coverage, setCoverage] = useState<any>(null);
  const [covFilter, setCovFilter] = useState<string>("ALL");
  const [covSort, setCovSort] = useState<string>("priority");
  const [covQuery, setCovQuery] = useState<string>("");
  const [registry, setRegistry] = useState<any>(null);
  const [econLab, setEconLab] = useState<any>(null);
  const [mlReg, setMlReg] = useState<any>(null);
  const [eod, setEod] = useState<any>(null);
  const [notifPerm, setNotifPerm] = useState<string>("default");
  const [soundEnabled, setSoundEnabled] = useState<boolean>(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setErr(null);
    try {
      const covQs = new URLSearchParams({
        mode,
        category: covFilter,
        sort_by: covSort,
        q: covQuery,
        limit: "25",
        offset: "0",
      });
      const [ck, el, covRes, reg, ec, mr] = await Promise.all([
        apiFetch("/api/v1/ops/daily-checklist"),
        apiFetch(`/api/v1/ops/universe-eligibility?mode=${mode}`),
        apiFetch(`/api/v1/market/coverage?${covQs.toString()}`).catch(() => null),
        apiFetch("/api/v1/ops/strategy-registry"),
        apiFetch("/api/v1/economic-validation/dashboard").catch(() => null),
        apiFetch("/api/v1/ml/registry").catch(() => null),
      ]);
      setChecklist(ck);
      setEligibility(el);
      setCoverage(covRes);
      setRegistry(reg);
      setEconLab(ec);
      setMlReg(mr);
    } catch (e: any) {
      setErr(e.message);
    }
  }, [mode, covFilter, covSort, covQuery]);

  useEffect(() => {
    load();
    if (typeof window !== "undefined" && "Notification" in window) {
      setNotifPerm(Notification.permission);
    }
  }, [load, version]);

  const requestDesktopNotifications = async () => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    const perm = await Notification.requestPermission();
    setNotifPerm(perm);
    if (perm === "granted") {
      new Notification("ArthaDesk Alerts Active", {
        body: "Desktop notifications enabled for risk, stop, and feed-health alerts (informational warnings only).",
      });
    }
  };

  const playTestTone = () => {
    if (!soundEnabled || typeof window === "undefined") return;
    try {
      const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.16);
    } catch {
      // Ignore audio policy errors in headless environments
    }
  };

  const runEod = async () => {
    setBusy(true);
    setErr(null);
    try {
      const res = await apiFetch("/api/v1/ops/eod-reconciliation", { method: "POST" });
      setEod(res);
      playTestTone();
      await load();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const gov = checklist?.governance;
  const fwd = gov?.forward_validation_progress;

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Daily Operations, Live Readiness &amp; Governance Centre</h1>
          <p className="text-xs text-slate-500">
            Morning pre-market checklist, 3-tier readiness governance (Data / Model / Trading System), daily universe eligibility, 20-strategy registry, and EOD reconciliation.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={requestDesktopNotifications}
            className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 text-xs font-semibold text-sky-400 hover:bg-sky-500/20"
          >
            Desktop Alerts: {notifPerm.toUpperCase()}
          </button>
          <button
            type="button"
            onClick={() => {
              setSoundEnabled((s) => !s);
              if (!soundEnabled) playTestTone();
            }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-mono text-slate-300"
          >
            Sound: {soundEnabled ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={runEod}
            disabled={busy}
            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {busy ? "Reconciling..." : "Run EOD Reconciliation"}
          </button>
        </div>
      </div>

      <DomainBanner
        domain="ACTUAL_GROWW"
        message="READ-ONLY BROKER ENFORCEMENT: LIVE_ORDER_EXECUTION_ENABLED=false. ArthaDesk never places, modifies, or cancels Groww orders. Notifications are informational warnings only."
      />

      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      {/* Economic Validation Lab, Central Model Registry (24 Artifacts) & Live-Session Canary (v0.7.1) */}
      {econLab && (
        <Card className="p-4 space-y-3 border-sky-500/30 bg-sky-500/5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-100">
                Economic Validation Lab, Model Approval Registry &amp; Live NSE Session Canary
              </h2>
              <StatusBadge
                label={`PROGRAMME: ${econLab.forward_programme?.programme_status || "INSUFFICIENT EVIDENCE"}`}
                tone={econLab.forward_programme?.programme_status === "ECONOMICALLY VALIDATED" ? "bull" : "warn"}
              />
              <StatusBadge
                label={`CANARY: ${econLab.live_session_canary?.canary_status || "PENDING LIVE SESSION"}`}
                tone={econLab.live_session_canary?.canary_status === "LIVE_SESSION_VERIFIED" ? "bull" : "info"}
              />
            </div>
            <Link href="/ml-lab" className="font-mono text-[11px] text-sky-400 hover:underline">
              Inspect All {mlReg?.summary?.total_models ?? 24} Models →
            </Link>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 font-mono text-[11px]">
            <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
              <div className="text-[10px] text-slate-500 uppercase">Live Forward Sessions</div>
              <div className="font-bold text-slate-100 mt-0.5">
                {econLab.forward_programme?.completed_live_sessions ?? 0} / {econLab.forward_programme?.target_min_live_sessions ?? 30}
              </div>
              <div className="text-[10px] text-slate-500">Min 30 genuine NSE days</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
              <div className="text-[10px] text-slate-500 uppercase">Immutable Predictions</div>
              <div className="font-bold text-sky-400 mt-0.5">
                {econLab.forward_programme?.completed_groww_predictions ?? 0} / {econLab.forward_programme?.target_min_forward_trades ?? 100}
              </div>
              <div className="text-[10px] text-slate-500">
                Pending: {econLab.forward_programme?.pending_groww_predictions ?? 0}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
              <div className="text-[10px] text-slate-500 uppercase">Central ML Registry</div>
              <div className="font-bold text-slate-100 mt-0.5">
                {mlReg?.summary?.economically_approved_for_live ?? 0} / {mlReg?.summary?.total_models ?? 24} Approved
              </div>
              <div className="text-[10px] text-slate-500">
                Stat Valid: {mlReg?.summary?.statistically_validated ?? 0} · Rejected: {mlReg?.summary?.rejected_models ?? 0}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
              <div className="text-[10px] text-slate-500 uppercase">20-Strategy Governance</div>
              <div className="font-bold text-amber-300 mt-0.5">
                {econLab.strategy_governance_summary?.economically_validated ?? 0} Validated
              </div>
              <div className="text-[10px] text-slate-500">
                Forward: {econLab.strategy_governance_summary?.paper_forward_candidates ?? 0} · Rejected: {econLab.strategy_governance_summary?.rejected_or_disabled ?? 0}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
              <div className="text-[10px] text-slate-500 uppercase">Paper Net P&amp;L (CI)</div>
              <div className="font-bold text-slate-100 mt-0.5">
                {formatINR(econLab.forward_programme?.paper_economic_metrics?.net_pnl)}
              </div>
              <div className="text-[10px] text-slate-500">
                {econLab.forward_programme?.paper_completed_trades ?? 0} closed paper trades
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b0f17] p-2.5">
              <div className="text-[10px] text-slate-500 uppercase">Live NSE Canary</div>
              <div className="font-bold text-sky-300 mt-0.5">
                {econLab.live_session_canary?.total_genuine_events ?? 0} Events
              </div>
              <div className="text-[10px] text-slate-500 truncate">
                {econLab.live_session_canary?.canary_status || "PENDING LIVE SESSION"}
              </div>
            </div>
          </div>

          <p className="text-[11px] text-slate-400">
            {econLab.forward_programme?.next_approval_gate} · {econLab.live_session_canary?.honest_disclosure}
          </p>
        </Card>
      )}

      {/* 3-Tier Separate Readiness Governance (Phase 10) */}
      {gov && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <MetricCard
            label="1. Data Status"
            value={gov.data_status}
            sub={gov.data_reason}
            tone={gov.data_status === "LIVE GROWW CONNECTED" ? "bull" : gov.data_status === "INVALID" ? "bear" : "warn"}
          />
          <MetricCard
            label="2. Model Status"
            value={gov.model_status}
            sub={gov.model_reason}
            tone={gov.model_status === "ECONOMICALLY VALIDATED" ? "bull" : "warn"}
          />
          <MetricCard
            label="3. Trading-System Status"
            value={gov.trading_system_status}
            sub={gov.trading_system_reason}
            tone={gov.trading_system_status === "MANUAL DECISION SUPPORT READY" ? "bull" : gov.trading_system_status === "BLOCKED" ? "bear" : "info"}
          />
          <MetricCard
            label="Paper Forward Gate"
            value={`${fwd?.sessions_completed ?? 0}/30d · ${fwd?.trades_completed ?? 0}/100`}
            sub={`Logged: ${fwd?.total_predictions_logged ?? 0} · Max PSI: ${gov.max_feature_psi}`}
            tone="neutral"
          />
        </div>
      )}

      {/* 12-Step Morning Start-Up Checklist */}
      <Card className="overflow-x-auto">
        <div className="border-b border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-semibold">Morning Pre-Market Start-Up Checklist (08:45–09:00 IST)</span>
          <span className="text-[11px] font-mono text-slate-400">
            Checked: {checklist?.checked_at_ist ? formatIST(checklist.checked_at_ist) : "—"} ·{" "}
            <Link href="/groww-connection" className="text-sky-400 underline">Enter Fresh Groww Token →</Link>
          </span>
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">#</th>
              <th className="px-3 py-2">Readiness Check</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2">Detail</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {(checklist?.steps || []).map((st: any) => (
              <tr key={st.step}>
                <td className="px-3 py-2 font-mono text-slate-400">{st.step}</td>
                <td className="px-3 py-2 font-semibold">{st.name}</td>
                <td className="px-3 py-2">
                  <StatusBadge
                    label={st.banner || st.status}
                    tone={
                      st.status === "PASS"
                        ? "bull"
                        : st.status === "FAIL" || st.status === "ACTION_REQUIRED"
                        ? "bear"
                        : st.status === "BLOCKED_BY_PLAN" || st.status === "WARN"
                        ? "warn"
                        : "info"
                    }
                  />
                </td>
                <td className="px-3 py-2 text-slate-400">{st.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {/* EOD Reconciliation Result */}
      {eod && (
        <Card className="p-4 border-emerald-500/30 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-semibold text-emerald-400">End-of-Day Reconciliation Complete ({eod.session_date_ist})</span>
            <span className="text-[11px] font-mono text-slate-400">{formatIST(eod.reconciled_at_ist)}</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs font-mono">
            <div className="rounded-lg border border-slate-800 p-3">
              <div className="text-slate-500 uppercase text-[10px]">Actual Groww (Read-Only)</div>
              <div>Holdings: {eod.separated_ledgers?.actual_groww_sync?.holdings_count} · Positions: {eod.separated_ledgers?.actual_groww_sync?.positions_count}</div>
            </div>
            <div className="rounded-lg border border-slate-800 p-3">
              <div className="text-slate-500 uppercase text-[10px]">Manual Actual Trades</div>
              <div>Records: {eod.separated_ledgers?.manual_actual_trades?.records_count}</div>
            </div>
            <div className="rounded-lg border border-slate-800 p-3">
              <div className="text-slate-500 uppercase text-[10px]">Paper Forward Validation</div>
              <div>Logged: {eod.forward_validation_summary?.total_logged} · Completed: {eod.forward_validation_summary?.completed_count} · Net: {formatINR(eod.forward_validation_summary?.cumulative_net_pnl)}</div>
            </div>
          </div>
        </Card>
      )}

      {/* Canonical Full-NSE Coverage Hierarchy & Filterable Eligibility Table (v0.7.2 Sections 3, 4, 13) */}
      {coverage && (
        <Card className="p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold">Canonical NSE Coverage Hierarchy &amp; Eligibility Transparency ({coverage.data_mode})</div>
              <div className="text-[11px] text-slate-400">
                Single source of truth shared with Daily Plan &amp; Scanner · {coverage.exclusions_reconciliation?.disclosure}
              </div>
            </div>
            <span className="font-mono text-xs text-sky-400">
              LTP {coverage.coverage_hierarchy?.tier_3_ltp_covered?.toLocaleString("en-IN")}/{coverage.coverage_hierarchy?.tier_2_eligible_nse_cash_eq?.toLocaleString("en-IN")} ({coverage.coverage_hierarchy?.tier_3_ltp_coverage_pct}%) · Deep Quotes: {coverage.coverage_hierarchy?.tier_4_complete_quotes} · Research Elig: {coverage.coverage_hierarchy?.tier_8_research_eligible}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[11px] font-mono">
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Exchange Master / NSE EQ</div>
              <div className="font-bold text-slate-100">{coverage.coverage_hierarchy?.tier_1_entire_instrument_master?.toLocaleString("en-IN")} / {coverage.coverage_hierarchy?.tier_2_eligible_nse_cash_eq?.toLocaleString("en-IN")}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Quotes / Verified Vol</div>
              <div className="font-bold text-sky-400">{coverage.coverage_hierarchy?.tier_4_complete_quotes} / {coverage.coverage_hierarchy?.tier_5_verified_volume_live}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Candles (1m / 5m / 15m / 1d)</div>
              <div className="font-bold text-slate-100">
                {coverage.coverage_hierarchy?.tier_6_candles_by_interval?.["1m"]} / {coverage.coverage_hierarchy?.tier_6_candles_by_interval?.["5m"]} / {coverage.coverage_hierarchy?.tier_6_candles_by_interval?.["15m"]} / {coverage.coverage_hierarchy?.tier_6_candles_by_interval?.["1d"]}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">No-LTP vs Mapping Errors</div>
              <div className="font-bold text-amber-300">
                {coverage.exclusions_reconciliation?.provider_no_ltp_returned_count} No-LTP · {coverage.exclusions_reconciliation?.verified_mapping_failures_count} Mapping
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b0f17] p-2">
              <div className="text-[10px] text-slate-500">Model Scope / Live Appr</div>
              <div className="font-bold text-slate-100">
                {coverage.coverage_hierarchy?.tier_9_ml_scope_eligible}/{coverage.coverage_hierarchy?.tier_9_in_validated_model_scope} · 0 Live
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <input
              value={covQuery}
              onChange={(e) => setCovQuery(e.target.value)}
              placeholder="Filter symbol, company, sector..."
              className="flex-1 min-w-[180px] rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs"
            />
            <select value={covFilter} onChange={(e) => setCovFilter(e.target.value)} className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs">
              <option value="ALL">All Instruments ({coverage.matched_total})</option>
              <option value="ELIGIBLE">Research Eligible</option>
              <option value="INELIGIBLE">Ineligible / Incomplete</option>
              <option value="PARTIAL_ANALYSIS_AVAILABLE">Partial Data</option>
              <option value="LTP_ONLY">LTP Only</option>
              <option value="DATA_UNAVAILABLE">Data Unavailable</option>
              <option value="MAPPING_ISSUE">Mapping Failures</option>
              <option value="OUT_OF_MODEL_SCOPE">Out of Model Scope</option>
              <option value="IN_MODEL_SCOPE">In Validated Model Scope</option>
              <option value="STRATEGY_ELIGIBLE">Strategy Research Eligible</option>
            </select>
            <select value={covSort} onChange={(e) => setCovSort(e.target.value)} className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs">
              <option value="priority">Sort: Priority</option>
              <option value="turnover">Sort: Liquidity / Turnover</option>
              <option value="volume">Sort: Volume</option>
              <option value="quality_score">Sort: Quality Score</option>
              <option value="sector">Sort: Sector</option>
              <option value="freshness">Sort: Freshness</option>
            </select>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-[#0c1018] font-mono text-[10px] uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Symbol / Sector</th>
                  <th className="px-3 py-2">Category &amp; Freshness</th>
                  <th className="px-3 py-2">ML Scope</th>
                  <th className="px-3 py-2 text-right">Quality / 5m</th>
                  <th className="px-3 py-2 text-right">Turnover / Vol</th>
                  <th className="px-3 py-2">Exact Eligibility / Missing Data &amp; Persistence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {(coverage.items || []).map((row: any) => (
                  <tr key={`${row.exchange}-${row.trading_symbol}`}>
                    <td className="px-3 py-2">
                      <Link href={`/stock/${encodeURIComponent(row.trading_symbol)}`} className="font-mono font-bold text-sky-400 hover:underline">
                        {row.trading_symbol}
                      </Link>
                      <div className="text-[10px] text-slate-500">{row.sector} · {row.groww_symbol || "NO_MAPPING"}</div>
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge label={row.availability_category.replace(/_/g, " ")} tone={row.research_eligible ? "info" : row.availability_category === "MAPPING_ISSUE" ? "bear" : "neutral"} />
                        <StatusBadge label={row.data_freshness} tone={row.data_freshness === "FRESH_LIVE" ? "bull" : "neutral"} />
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px]">
                      <StatusBadge label={row.in_model_scope ? "IN 11-STOCK SCOPE" : "OUT OF MODEL SCOPE"} tone={row.in_model_scope ? "info" : "neutral"} />
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{row.quality_score}/100 ({row.historical_depth_bars_5m})</td>
                    <td className="px-3 py-2 text-right font-mono">
                      {row.turnover != null ? `₹${(row.turnover / 1e7).toFixed(2)}Cr` : "N/A"}
                      <div className="text-[10px] text-slate-500">{row.volume != null ? row.volume.toLocaleString("en-IN") : "Vol N/A"}</div>
                    </td>
                    <td className="px-3 py-2 text-[11px] text-slate-400">
                      {row.research_eligible
                        ? "Passed mapping, verified volume & >=26 completed 5m candle checks (Research Eligible; live signals blocked)."
                        : `${row.exclusion_reason || "Unavailable"} [${row.failure_persistence}]`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Stage-1 Analytical Scope Snapshot (56 Core Leaders — Kept Distinct from 4,165 NSE Universe) */}
      {eligibility && (
        <Card className="overflow-x-auto">
          <div className="border-b border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold">Stage-1 Core Leaders Analytical Scope ({eligibility.data_mode} · 56-Symbol Core Subset)</div>
              <div className="text-[11px] text-slate-400">{eligibility.disclosure}</div>
            </div>
            <span className="font-mono text-xs text-emerald-400">
              {eligibility.summary?.eligible_count}/{eligibility.summary?.universe_total} Eligible · Coverage {eligibility.summary?.coverage_pct}%
            </span>
          </div>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Symbol / Sector</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">ML Training Scope</th>
                <th className="px-3 py-2 text-right">Quality Score</th>
                <th className="px-3 py-2 text-right">Avg Daily Value</th>
                <th className="px-3 py-2">Inclusion / Exclusion Reasons</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(eligibility.instruments || []).slice(0, 20).map((row: any) => (
                <tr key={row.symbol}>
                  <td className="px-3 py-2">
                    <Link href={`/stock/${row.symbol}`} className="font-mono font-bold text-sky-400 hover:underline">{row.symbol}</Link>
                    <div className="text-[10px] text-slate-500">{row.sector} · {row.groww_symbol}</div>
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge label={row.status} tone={row.eligible ? "bull" : row.status === "UNAVAILABLE" ? "neutral" : "warn"} />
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px]">
                    <StatusBadge
                      label={row.model_validation_scope === "VALIDATED_11_SYMBOL_SCOPE" ? "IN 11-STOCK SCOPE" : "OUT OF SCOPE"}
                      tone={row.model_validation_scope === "VALIDATED_11_SYMBOL_SCOPE" ? "info" : "neutral"}
                    />
                  </td>
                  <td className="px-3 py-2 text-right font-mono">{row.candle_quality_score}/100 ({row.candle_quality_grade})</td>
                  <td className="px-3 py-2 text-right font-mono">
                    {row.avg_daily_traded_value_inr ? `₹${(row.avg_daily_traded_value_inr / 1e7).toFixed(1)} Cr` : "N/A"}
                  </td>
                  <td className="px-3 py-2 text-[11px] text-slate-400">
                    {row.eligible ? "Passed liquidity, mapping & candle quality gates" : (row.exclusion_reasons || []).join(", ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {/* 20-Strategy Registry Summary (Phase 5) */}
      {registry && (
        <Card className="p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-semibold">Audited Strategy Registry ({registry.total_strategies} Strategies: {registry.long_count} Long / {registry.short_count} Short)</span>
            <StatusBadge label="RESEARCH — NOT ECONOMICALLY APPROVED" tone="warn" />
          </div>
          <p className="text-[11px] text-slate-400">{registry.approval_disclosure}</p>
        </Card>
      )}
    </div>
  );
}
