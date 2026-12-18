"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Search } from "lucide-react";
import { apiFetch, formatINR, formatIST, formatNum, formatPct } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, StatusBadge, stateTone } from "@/components/ui";

const CATEGORY_TABS = [
  { id: "ALL", label: "All Universe" },
  { id: "FULL_ANALYSIS_AVAILABLE", label: "Full Analysis" },
  { id: "PARTIAL_ANALYSIS_AVAILABLE", label: "Partial Analysis" },
  { id: "LTP_ONLY", label: "LTP Only" },
  { id: "DATA_UNAVAILABLE", label: "Unavailable" },
  { id: "MAPPING_ISSUE", label: "Mapping Issue" },
  { id: "HOLDINGS", label: "My Holdings" },
  { id: "IN_MODEL_SCOPE", label: "In Model Scope" },
  { id: "OUT_OF_MODEL_SCOPE", label: "Out of Model Scope" },
];

const SORT_OPTIONS = [
  { id: "priority", label: "Priority (Holdings & Full Data)" },
  { id: "quality_score", label: "Data Quality Score" },
  { id: "turnover", label: "Turnover (₹)" },
  { id: "volume", label: "Verified Volume" },
  { id: "change_pct", label: "% Change" },
  { id: "sector", label: "Sector" },
  { id: "freshness", label: "Freshness" },
  { id: "symbol", label: "Symbol (A-Z)" },
];

function categoryTone(cat: string): "bull" | "warn" | "info" | "bear" | "neutral" {
  if (cat === "FULL_ANALYSIS_AVAILABLE") return "info";
  if (cat === "PARTIAL_ANALYSIS_AVAILABLE") return "warn";
  if (cat === "MAPPING_ISSUE") return "bear";
  return "neutral";
}

function freshnessTone(f: string): "bull" | "warn" | "info" | "bear" | "neutral" {
  if (f === "FRESH_LIVE") return "bull";
  if (f === "LAST_SESSION_CLOSE") return "info";
  if (f === "DELAYED" || f === "PARTIAL") return "warn";
  if (f === "STALE") return "bear";
  return "neutral";
}

export default function DailyTradingPlanPage() {
  const { mode, version } = useDataMode();
  const [plan, setPlan] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("ALL");
  const [sortBy, setSortBy] = useState("priority");
  const [sortDesc, setSortDesc] = useState(true);
  const [page, setPage] = useState(0);
  const pageSize = 25;
  const [expandedSym, setExpandedSym] = useState<string | null>(null);
  const [lessons, setLessons] = useState("");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const qs = new URLSearchParams({
        mode,
        q,
        category,
        sort_by: sortBy,
        sort_desc: String(sortDesc),
        limit: String(pageSize),
        offset: String(page * pageSize),
      });
      const res = await apiFetch<any>(`/api/v1/market/daily-plan?${qs.toString()}`);
      setPlan(res);
      setLessons((prev) => prev || res.workflow_stages?.end_of_day_report?.lessons_recorded || "");
    } catch (e: any) {
      setErr(e.message || "Failed to load Daily Trading Plan.");
    } finally {
      setLoading(false);
    }
  }, [mode, q, category, sortBy, sortDesc, page]);

  useEffect(() => {
    const t = setTimeout(() => {
      load();
    }, 150);
    return () => clearTimeout(t);
  }, [load, version]);

  const saveEod = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!plan?.session_date) return;
    await apiFetch("/api/v1/market/daily-plan/eod", {
      method: "POST",
      body: JSON.stringify({ session_date: plan.session_date, lessons_recorded: lessons }),
    });
    setSavedMsg(`End-of-day report archived for ${plan.session_date}.`);
    setTimeout(() => setSavedMsg(null), 4000);
    load();
  };

  const ctx = plan?.session_context;
  const cov = plan?.coverage_hierarchy;
  const cats = plan?.availability_categories;
  const briefing = plan?.universe_briefing;
  const items: any[] = briefing?.items || [];
  const totalMatched: number = briefing?.matched_total ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));
  const curated = plan?.curated_watchlist;
  const stages = plan?.workflow_stages;

  return (
    <div className="space-y-5 min-w-0">
      {/* Header & Authoritative Session Banner */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">Daily Trading Plan — Full NSE Market Briefing</h1>
            <DataSourceBadge classification={mode === "GROWW_LIVE" ? "LIVE" : mode} />
            <StatusBadge
              label={ctx?.market_state_label || plan?.market_phase?.display_label || "LOADING"}
              tone={ctx?.is_market_open ? "bull" : "info"}
            />
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Session Date: <span className="font-mono text-slate-200">{ctx?.display_session_date || plan?.session_date || "—"}</span>
            {" · "}Completed Session: <span className="font-mono text-slate-300">{ctx?.completed_session_date || "—"}</span>
            {" · "}Next Valid NSE Session: <span className="font-mono text-sky-400">{ctx?.next_valid_trading_date || "—"} 09:15 IST</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/scanner"
            className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-semibold hover:bg-slate-800"
          >
            Full Market Scanner
          </Link>
          <Link
            href="/stock"
            className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-500/20"
          >
            Stock Directory
          </Link>
        </div>
      </div>

      {ctx?.price_freshness_disclosure && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          <strong>Session &amp; Freshness Notice:</strong> {ctx.price_freshness_disclosure}{" "}
          <span className="font-mono text-amber-300">
            All strategy &amp; ML outputs remain RESEARCH ONLY / SIGNAL BLOCKED (0/20 strategies &amp; 0/24 models economically approved).
          </span>
        </div>
      )}

      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      {/* 8-Category Canonical Availability Strip */}
      {cats && cov && (
        <Card className="p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Canonical NSE Cash-Equity Coverage ({cov.tier_2_eligible_nse_cash_eq?.toLocaleString("en-IN")} Eligible NSE EQ + {plan?.exclusions_reconciliation?.verified_mapping_failures_count ?? 0} Mapping Issue)
            </h2>
            <span className="font-mono text-[11px] text-slate-400">
              LTP: {cov.tier_3_ltp_covered?.toLocaleString("en-IN")}/{cov.tier_2_eligible_nse_cash_eq?.toLocaleString("en-IN")} ({cov.tier_3_ltp_coverage_pct}%) · Full Quotes: {cov.tier_4_complete_quotes} · 5m Candles: {cov.tier_6_candles_by_interval?.["5m"] ?? 0}
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-xs font-mono">
            {[
              { id: "FULL_ANALYSIS_AVAILABLE", label: "Full Analysis", val: cats.FULL_ANALYSIS_AVAILABLE, cls: "border-sky-500/40 bg-sky-500/10 text-sky-300" },
              { id: "PARTIAL_ANALYSIS_AVAILABLE", label: "Partial Data", val: cats.PARTIAL_ANALYSIS_AVAILABLE, cls: "border-amber-500/30 bg-amber-500/10 text-amber-300" },
              { id: "LTP_ONLY", label: "LTP Only", val: cats.LTP_ONLY, cls: "border-slate-700 bg-slate-900/60 text-slate-200" },
              { id: "DATA_UNAVAILABLE", label: "Unavailable", val: cats.DATA_UNAVAILABLE, cls: "border-slate-800 bg-slate-900/40 text-slate-400" },
              { id: "MAPPING_ISSUE", label: "Mapping Issue", val: cats.MAPPING_ISSUE, cls: "border-rose-500/30 bg-rose-500/10 text-rose-300" },
              { id: "OUT_OF_MODEL_SCOPE", label: "Out Model Scope", val: cats.OUT_OF_MODEL_SCOPE, cls: "border-slate-800 bg-slate-900/40 text-slate-400" },
              { id: "RESEARCH_ELIGIBLE", label: "Research Elig.", val: cats.RESEARCH_ELIGIBLE, cls: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300" },
              { id: "ALL", label: "Signal Blocked", val: cats.SIGNAL_BLOCKED, cls: "border-amber-500/30 bg-amber-500/5 text-amber-200" },
            ].map((b) => (
              <button
                key={b.label}
                type="button"
                onClick={() => {
                  setCategory(b.id);
                  setPage(0);
                }}
                className={`rounded-lg border p-2 text-left transition hover:brightness-110 ${b.cls} ${
                  category === b.id ? "ring-1 ring-sky-400" : ""
                }`}
              >
                <div className="text-[10px] uppercase opacity-80 truncate">{b.label}</div>
                <div className="text-sm font-bold mt-0.5">{Number(b.val ?? 0).toLocaleString("en-IN")}</div>
              </button>
            ))}
          </div>
          <p className="text-[11px] text-slate-400">
            {plan?.exclusions_reconciliation?.disclosure} Unavailable instruments are never ranked as weak stocks.
          </p>
        </Card>
      )}

      {/* SECTION A: Market Overview & Macro Context */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">A. Market Overview, Breadth &amp; Macro Context</h2>
          <span className="font-mono text-[10px] text-slate-400">
            Every feed discloses Value, Source, Timestamp, and Freshness — unconfigured feeds are never invented
          </span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
          {(plan?.market_overview_items || []).map((item: any) => (
            <div
              key={item.key}
              className={`rounded-lg border p-3 space-y-1 ${
                item.availability_status === "AVAILABLE"
                  ? "border-slate-800 bg-[#0b0f17]"
                  : "border-slate-800/70 bg-slate-900/30 opacity-85"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-200">{item.label}</span>
                <StatusBadge
                  label={item.freshness || item.availability_status}
                  tone={freshnessTone(item.freshness || "")}
                />
              </div>
              <div
                className={`font-mono text-[11px] ${
                  item.availability_status === "AVAILABLE" ? "text-slate-100 font-semibold" : "text-slate-500"
                }`}
              >
                {item.summary}
              </div>
              <div className="flex flex-wrap justify-between gap-1 text-[10px] font-mono text-slate-500">
                <span>Src: {item.source}</span>
                <span>TS: {item.timestamp ? formatIST(item.timestamp) : "—"}</span>
              </div>
            </div>
          ))}
        </div>

        {/* Sector Performance Strip */}
        {(plan?.sector_performance || []).length > 0 && (
          <div className="pt-2 border-t border-slate-800/80">
            <div className="text-[11px] font-mono uppercase text-slate-400 mb-2">Sector Performance (Verified Constituents Only)</div>
            <div className="flex flex-wrap gap-2 text-[11px] font-mono">
              {plan.sector_performance.map((s: any) => (
                <div key={s.sector} className="rounded border border-slate-800 bg-[#0b0f17] px-2.5 py-1.5">
                  <span className="text-slate-200 font-semibold">{s.sector}</span>{" "}
                  <span className={s.avg_change_pct == null ? "text-slate-500" : s.avg_change_pct >= 0 ? "text-emerald-400" : "text-rose-400"}>
                    {s.avg_change_pct != null ? formatPct(s.avg_change_pct) : "N/A"}
                  </span>{" "}
                  <span className="text-slate-500">
                    ({s.constituents_covered}/{s.constituents_total} · {s.momentum_state})
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>

      {/* SECTION B & C: Complete Stock-Universe Briefing + Expandable Per-Stock Research Summaries */}
      <Card className="p-4 space-y-3 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">B &amp; C. Complete Stock-Universe Briefing &amp; Research Summaries</h2>
            <p className="text-xs text-slate-400">
              Showing {items.length} of {totalMatched.toLocaleString("en-IN")} matched instruments. Click any Full Analysis row to inspect its structured research summary (trend, structure, levels, scenarios, missing evidence).
            </p>
          </div>
          <div className="font-mono text-[11px] text-slate-400">
            Page {page + 1} / {totalPages}
          </div>
        </div>

        {/* Search, Category & Sort Controls */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(0);
              }}
              placeholder="Search symbol, company name, sector, or ISIN..."
              className="w-full rounded-lg border border-slate-700 bg-[#0b0f17] pl-8 pr-3 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
            />
          </div>
          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(0);
            }}
            className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs"
          >
            {CATEGORY_TABS.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>
          <select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value);
              setPage(0);
            }}
            className="rounded-lg border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs"
          >
            {SORT_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                Sort: {o.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setSortDesc((d) => !d)}
            className="rounded-lg border border-slate-700 px-2.5 py-1.5 font-mono text-xs hover:bg-slate-800"
          >
            {sortDesc ? "DESC ↓" : "ASC ↑"}
          </button>
        </div>

        {/* Paginated Full-Universe Table */}
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-[#0c1018] font-mono text-[10px] uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Instrument</th>
                <th className="px-3 py-2">Availability</th>
                <th className="px-3 py-2 text-right">LTP / Chg</th>
                <th className="px-3 py-2 text-right">Vol / Turnover</th>
                <th className="px-3 py-2 text-right">VWAP / EMA 9·21</th>
                <th className="px-3 py-2 text-right">RSI / ATR / RVOL</th>
                <th className="px-3 py-2 text-right">PDH / PDL</th>
                <th className="px-3 py-2">Freshness &amp; Eligibility</th>
                <th className="px-3 py-2 text-right">Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-slate-500">
                    Loading canonical NSE market briefing...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-slate-500">
                    No instruments match the current filter.
                  </td>
                </tr>
              ) : (
                items.map((st) => {
                  const isOpen = expandedSym === st.trading_symbol;
                  const rs = st.research_summary;
                  return (
                    <React.Fragment key={`${st.exchange}-${st.trading_symbol}`}>
                      <tr className="hover:bg-slate-800/35">
                        <td className="px-3 py-2">
                          <div className="flex items-center gap-1.5">
                            <Link
                              href={`/stock/${encodeURIComponent(st.trading_symbol)}`}
                              className="font-mono font-bold text-sky-400 hover:underline"
                            >
                              {st.trading_symbol}
                            </Link>
                            {st.is_holding && <StatusBadge label="HELD" tone="info" />}
                            {st.in_model_scope && <StatusBadge label="ML-11" tone="neutral" />}
                          </div>
                          <div className="text-[10px] text-slate-400 truncate max-w-[180px]" title={st.company_name}>
                            {st.company_name} · {st.sector}
                          </div>
                        </td>
                        <td className="px-3 py-2">
                          <StatusBadge label={st.availability_category.replace(/_/g, " ")} tone={categoryTone(st.availability_category)} />
                          <div className="font-mono text-[10px] text-slate-500 mt-0.5">
                            Q:{st.quality_score}/100 · 5m:{st.historical_depth_bars_5m}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          <div className="font-semibold text-slate-100">{st.ltp != null ? formatINR(st.ltp) : "N/A"}</div>
                          <div
                            className={`text-[10px] ${
                              st.change_pct == null ? "text-slate-500" : st.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            {st.change_pct != null ? `${st.change_abs >= 0 ? "+" : ""}${formatNum(st.change_abs, 2)} (${formatPct(st.change_pct)})` : "Prev: " + (st.prev_close != null ? formatINR(st.prev_close) : "N/A")}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-[11px]">
                          <div>{st.volume != null ? st.volume.toLocaleString("en-IN") : "N/A"}</div>
                          <div className="text-[10px] text-slate-500">
                            {st.turnover != null ? `₹${(st.turnover / 1e7).toFixed(2)}Cr` : "ADTV: " + (st.avg_daily_traded_value != null ? `₹${(st.avg_daily_traded_value / 1e7).toFixed(1)}Cr` : "N/A")}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-[11px]">
                          <div>{st.vwap != null ? formatINR(st.vwap) : "—"}</div>
                          <div className="text-[10px] text-slate-500">
                            {st.ema9 != null ? `${formatNum(st.ema9, 1)} / ${formatNum(st.ema21, 1)}` : "Need ≥26 bars"}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-[11px]">
                          <div>{st.rsi14 != null ? `RSI ${formatNum(st.rsi14, 1)}` : "—"}</div>
                          <div className="text-[10px] text-slate-500">
                            ATR {st.atr14 != null ? formatNum(st.atr14, 1) : "—"} · RV {st.rvol != null ? `${st.rvol}x` : "—"}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-[11px]">
                          <div>{st.pdh != null ? formatINR(st.pdh) : "—"}</div>
                          <div className="text-[10px] text-slate-500">{st.pdl != null ? formatINR(st.pdl) : "—"}</div>
                        </td>
                        <td className="px-3 py-2">
                          <div className="flex flex-wrap gap-1">
                            <StatusBadge label={st.data_freshness} tone={freshnessTone(st.data_freshness)} />
                            <StatusBadge label={st.research_label || "INSUFFICIENT DATA"} tone="warn" />
                          </div>
                          <div className="text-[10px] font-mono text-slate-500 mt-0.5 truncate max-w-[180px]" title={st.exclusion_reason || ""}>
                            {st.ltp_timestamp ? formatIST(st.ltp_timestamp) : st.exclusion_reason || "No source TS"}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => setExpandedSym(isOpen ? null : st.trading_symbol)}
                            className="inline-flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] font-mono hover:bg-slate-800"
                          >
                            {isOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                            {rs ? "Brief" : "Why"}
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="bg-[#0b101b]">
                          <td colSpan={9} className="px-4 py-3 text-xs">
                            {rs ? (
                              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                                <div className="space-y-1.5">
                                  <div className="font-mono text-[10px] uppercase text-sky-400">Structure, Trend &amp; Levels</div>
                                  <div><strong>Structure:</strong> {rs.market_structure}</div>
                                  <div><strong>Trend / Momentum:</strong> {rs.trend_classification} · {rs.momentum_classification}</div>
                                  <div><strong>Volatility / RVOL:</strong> {rs.volatility_classification} · {rs.relative_volume_status}</div>
                                  <div><strong>VWAP:</strong> {rs.vwap_position}</div>
                                  <div><strong>PDH/PDL:</strong> {rs.pdh_pdl_context}</div>
                                  <div><strong>Support / Resistance:</strong> {rs.support_level ? formatINR(rs.support_level) : "N/A"} / {rs.resistance_level ? formatINR(rs.resistance_level) : "N/A"}</div>
                                  <div><strong>EMA 50 / 200 / MACD:</strong> {st.ema50 ?? "—"} / {st.ema200 ?? "—"} / {st.macd ?? "—"}</div>
                                </div>
                                <div className="space-y-1.5">
                                  <div className="font-mono text-[10px] uppercase text-emerald-400">Bullish &amp; Bearish Scenarios (Research Only)</div>
                                  <div><strong>Sector Context:</strong> {rs.sector_context}</div>
                                  <div><strong>Bullish Scenario:</strong> {rs.bullish_scenario}</div>
                                  <div><strong>Bearish Scenario:</strong> {rs.bearish_scenario}</div>
                                  <div><strong>Key Confirmation / Invalidation:</strong> {formatINR(rs.confirmation_level)} / {formatINR(rs.invalidation_level)}</div>
                                  <div className="pt-1">
                                    <Link
                                      href={`/stock/${encodeURIComponent(st.trading_symbol)}`}
                                      className="inline-block rounded bg-sky-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-sky-500"
                                    >
                                      Open Full Chart &amp; Analysis for {st.trading_symbol} →
                                    </Link>
                                  </div>
                                </div>
                                <div className="space-y-1.5">
                                  <div className="font-mono text-[10px] uppercase text-amber-400">Gate Status, Risks &amp; Missing Evidence</div>
                                  <div className="text-amber-300 font-semibold">{rs.signal_gate_status}</div>
                                  <div>
                                    <strong>Reasons to Avoid:</strong>
                                    <ul className="list-disc pl-4 text-slate-400 mt-0.5 space-y-0.5">
                                      {(rs.reasons_to_avoid || []).map((x: string, i: number) => <li key={i}>{x}</li>)}
                                    </ul>
                                  </div>
                                  <div>
                                    <strong>Missing Evidence:</strong>
                                    <ul className="list-disc pl-4 text-slate-400 mt-0.5 space-y-0.5">
                                      {(rs.missing_evidence || []).map((x: string, i: number) => <li key={i}>{x}</li>)}
                                    </ul>
                                  </div>
                                </div>
                              </div>
                            ) : (
                              <div className="flex flex-wrap items-center justify-between gap-2 text-slate-300">
                                <div>
                                  <strong className="text-amber-300">{st.availability_category.replace(/_/g, " ")} — Not Ranked as Weak Stock:</strong>{" "}
                                  {st.exclusion_reason || "Deep intraday candle history not yet ingested for this symbol."} (Source: {st.source} · Persistence: {st.failure_persistence})
                                </div>
                                <Link
                                  href={`/stock/${encodeURIComponent(st.trading_symbol)}`}
                                  className="rounded border border-slate-700 px-2.5 py-1 font-mono text-[11px] text-sky-400 hover:bg-slate-800"
                                >
                                  Inspect Instrument →
                                </Link>
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs font-mono">
          <span className="text-slate-400">
            Showing {totalMatched === 0 ? 0 : page * pageSize + 1}–{Math.min(totalMatched, (page + 1) * pageSize)} of {totalMatched.toLocaleString("en-IN")}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40 hover:bg-slate-800"
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Prev
            </button>
            <button
              type="button"
              disabled={page + 1 >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40 hover:bg-slate-800"
            >
              Next <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </Card>

      {/* SECTION D: Preserved Curated Watchlist (Explicit Rationale & Approval Status) */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">D. Curated Watchlist (Filtered Subset of Research-Eligible Stocks)</h2>
            <p className="text-xs text-slate-400">{curated?.disclosure}</p>
          </div>
          <StatusBadge label="WATCH — CONFIRMATION REQUIRED · NOT LIVE ENTRIES" tone="warn" />
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
          <div className="rounded-lg border border-sky-500/25 bg-sky-500/5 p-3 space-y-2">
            <div className="font-semibold text-sky-300">Potential Bullish Watch ({curated?.bullish_watch?.length ?? 0})</div>
            {(curated?.bullish_watch || []).length === 0 ? (
              <div className="text-slate-500">No verified research-eligible bullish watch stocks.</div>
            ) : (
              <div className="space-y-2">
                {curated.bullish_watch.map((w: any) => (
                  <div key={w.symbol} className="rounded border border-slate-800 bg-[#0b0f17] p-2.5 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-1">
                      <Link href={`/stock/${encodeURIComponent(w.symbol)}`} className="font-mono font-bold text-sky-400 hover:underline">
                        {w.symbol} · {w.company_name}
                      </Link>
                      <span className="font-mono text-emerald-400">{formatINR(w.ltp)} ({formatPct(w.change_pct)})</span>
                    </div>
                    <div className="text-[11px] text-slate-300">{w.why_selected}</div>
                    <div className="text-[10px] font-mono text-slate-500">
                      Invalidation: {w.invalidation_condition} · Model Scope: {w.in_validated_model_universe ? "IN 11-SYMBOL SCOPE" : "OUT OF MODEL SCOPE"} · Approved: NO (RESEARCH ONLY)
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="rounded-lg border border-rose-500/25 bg-rose-500/5 p-3 space-y-2">
            <div className="font-semibold text-rose-300">Potential Bearish Watch ({curated?.bearish_watch?.length ?? 0})</div>
            {(curated?.bearish_watch || []).length === 0 ? (
              <div className="text-slate-500">No verified research-eligible bearish watch stocks.</div>
            ) : (
              <div className="space-y-2">
                {curated.bearish_watch.map((w: any) => (
                  <div key={w.symbol} className="rounded border border-slate-800 bg-[#0b0f17] p-2.5 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-1">
                      <Link href={`/stock/${encodeURIComponent(w.symbol)}`} className="font-mono font-bold text-rose-400 hover:underline">
                        {w.symbol} · {w.company_name}
                      </Link>
                      <span className="font-mono text-rose-400">{formatINR(w.ltp)} ({formatPct(w.change_pct)})</span>
                    </div>
                    <div className="text-[11px] text-slate-300">{w.why_selected}</div>
                    <div className="text-[10px] font-mono text-slate-500">
                      Invalidation: {w.invalidation_condition} · Model Scope: {w.in_validated_model_universe ? "IN 11-SYMBOL SCOPE" : "OUT OF MODEL SCOPE"} · Approved: NO (RESEARCH ONLY)
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </Card>

      {/* SECTION E: Opening Observation, Post-OR Monitor & EOD Archive */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Opening Observation (09:15–09:30 IST) &amp; Post-OR Monitor</h2>
            <StatusBadge label={stages?.post_opening_range_scan?.regime?.regime || "UNCERTAIN"} tone={stateTone(stages?.post_opening_range_scan?.regime?.regime || "")} />
          </div>
          <p className="text-xs leading-relaxed text-slate-400">{stages?.opening_observation?.rule}</p>
          <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3 text-xs space-y-1.5">
            <div className="font-mono text-[11px] text-slate-400">Next Session Checklist ({ctx?.next_valid_trading_date || "Next Trading Day"}):</div>
            <div>• Verify Groww daily approval &amp; token freshness (expires 06:00 AM IST daily)</div>
            <div>• Capture completed 15m ORH, ORL, and midpoint after 09:30 IST</div>
            <div>• Wait for completed 5-minute confirmation candle with verified volume</div>
            <div>• Remember: All 20 strategies &amp; 24 ML models remain RESEARCH ONLY (manual decisions only)</div>
          </div>
          <div className="flex flex-wrap gap-2 pt-1">
            <Link href="/orb" className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500">
              Open 15m ORB Workbench
            </Link>
            <Link href="/portfolio" className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-semibold hover:bg-slate-800">
              Monitor Portfolio &amp; Exits
            </Link>
          </div>
        </Card>

        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">End-of-Day Review &amp; Session Archive ({plan?.session_date || "—"})</h2>
            <StatusBadge label={stages?.end_of_day_report?.stored ? "ARCHIVED" : "DRAFT"} tone={stages?.end_of_day_report?.stored ? "info" : "neutral"} />
          </div>
          <form onSubmit={saveEod} className="space-y-3">
            <textarea
              rows={4}
              value={lessons}
              onChange={(e) => setLessons(e.target.value)}
              placeholder="Record rule adherence, skipped setups, execution discipline, and genuine session observations..."
              className="w-full rounded-lg border border-slate-700 bg-[#0b0f17] p-2.5 text-xs focus:border-sky-500 focus:outline-none"
            />
            <div className="flex items-center justify-between">
              <span className="text-xs text-emerald-400">{savedMsg || ""}</span>
              <button
                type="submit"
                className="rounded-lg bg-sky-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-sky-500"
              >
                Save EOD Report
              </button>
            </div>
          </form>
          {(stages?.end_of_day_report?.archived_reports || []).length > 0 && (
            <div className="pt-2 border-t border-slate-800 space-y-1 text-[11px]">
              <div className="font-mono text-[10px] uppercase text-slate-500">Recent Archived EOD Reports</div>
              {stages.end_of_day_report.archived_reports.slice(0, 4).map((r: any) => (
                <div key={r.session_date} className="flex items-center justify-between gap-2 text-slate-400">
                  <span className="font-mono text-slate-200">{r.session_date}</span>
                  <span className="truncate flex-1">{r.lessons_preview || "(No notes)"}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
