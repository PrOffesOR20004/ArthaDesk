"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, formatINR, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";
import { Card, DataSourceBadge, DomainBanner, MetricCard, StatusBadge } from "@/components/ui";

export default function MLModelLaboratoryPage() {
  const { mode } = useDataMode();
  const [modelsData, setModelsData] = useState<any>(null);
  const [fwdData, setFwdData] = useState<any>(null);
  const [selectedTask, setSelectedTask] = useState<string>("ENTRY_LONG");
  const [selectedModel, setSelectedModel] = useState<any>(null);
  const [training, setTraining] = useState(false);
  const [logSym, setLogSym] = useState("RELIANCE");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    try {
      const [m, f] = await Promise.all([
        apiFetch("/api/v1/ml/models?active_only=true"),
        apiFetch("/api/v1/ml/forward/performance"),
      ]);
      setModelsData(m);
      setFwdData(f);
      const taskModels = (m.models || []).filter((x: any) => x.task_type === selectedTask);
      if (taskModels.length && !selectedModel) {
        setSelectedModel(taskModels[0]);
      }
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    load();
  }, [selectedTask]);

  const triggerTrain = async (taskType: string) => {
    setTraining(true);
    setErr(null);
    setMsg(null);
    try {
      await apiFetch("/api/v1/ml/train", {
        method: "POST",
        body: JSON.stringify({ task_type: taskType, interval: "5m", horizon_bars: 6 }),
      });
      setMsg(`Trained & calibrated all 4 model families (LR, XGBoost, LightGBM, RandomForest) for ${taskType}.`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setTraining(false);
    }
  };

  const logForwardNow = async () => {
    setErr(null);
    setMsg(null);
    try {
      const res = await apiFetch("/api/v1/ml/forward/log", {
        method: "POST",
        body: JSON.stringify({
          symbol: logSym.toUpperCase(),
          task_type: selectedTask === "EXIT_REVERSAL" ? "ENTRY_LONG" : selectedTask,
          mode,
          horizon_minutes: 30,
        }),
      });
      setMsg(
        `Logged immutable forward prediction #${res.prediction_id} for ${res.symbol} (${res.model_version}): p=${(
          res.calibrated_probability * 100
        ).toFixed(1)}% → ${res.proposed_action} @ ₹${res.entry_price}`
      );
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const allModels: any[] = modelsData?.models || [];
  const taskModels = allModels.filter((m) => m.task_type === selectedTask);
  const inspected = selectedModel && selectedModel.task_type === selectedTask ? selectedModel : taskModels[0];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">ML Model Laboratory — Calibration, Drift &amp; OOS Validation</h1>
          <p className="text-xs text-slate-500">
            Genuine Logistic Regression, XGBoost, LightGBM &amp; Random Forest models trained on purged chronological 60-day NSE 5m data with Platt/Isotonic calibration.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DataSourceBadge classification="HISTORICAL" />
          <button
            type="button"
            disabled={training}
            onClick={() => triggerTrain(selectedTask)}
            className="rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
          >
            {training ? "Training 4 Families..." : `Retrain ${selectedTask}`}
          </button>
        </div>
      </div>

      <DomainBanner
        domain="HISTORICAL_BACKTEST"
        message="Probabilities are calibrated strictly on out-of-training Validation data (Platt/Isotonic) and evaluated on untouched Out-Of-Sample sessions with purging & embargo. Models failing strict OOS gates display MODEL NOT VALIDATED."
      />

      {msg && <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs font-mono text-emerald-300">{msg}</div>}
      {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}

      {/* Task Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: "ENTRY_LONG", label: "Model 1A: Entry LONG (Target Before Stop)" },
          { id: "ENTRY_SHORT", label: "Model 1B: Entry SHORT (Target Before Stop)" },
          { id: "EXIT_REVERSAL", label: "Model 2: Position-Aware Exit & Reversal" },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => {
              setSelectedTask(t.id);
              setSelectedModel(null);
            }}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              selectedTask === t.id
                ? "bg-sky-600 text-white"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* 4-Model Comparative Table */}
      <Card className="overflow-x-auto">
        <div className="border-b border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-semibold">{selectedTask} — 4-Family Out-of-Sample Benchmark ({taskModels.length} Active Models)</span>
          {inspected?.dataset_summary && (
            <span className="text-[11px] font-mono text-slate-400">
              {inspected.dataset_summary.symbol_count} symbols · {inspected.dataset_summary.trading_days} days ({inspected.dataset_summary.date_range?.[0]}..{inspected.dataset_summary.date_range?.[1]}) · OOS={inspected.dataset_summary.oos_test_samples} samples
            </span>
          )}
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-50 dark:bg-[#0c1018] font-mono text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Model Family</th>
              <th className="px-4 py-2.5">Approval Status</th>
              <th className="px-4 py-2.5 text-right">ROC-AUC</th>
              <th className="px-4 py-2.5 text-right">PR-AUC</th>
              <th className="px-4 py-2.5 text-right">Acc / F1</th>
              <th className="px-4 py-2.5 text-right">Cal Brier (Naive)</th>
              <th className="px-4 py-2.5 text-right">OOS Trades / Net %</th>
              <th className="px-4 py-2.5">Drift PSI</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {taskModels.map((m) => {
              const om = m.oos_metrics || {};
              const ec = m.backtest_comparison?.ml_calibrated_oos || {};
              const dr = m.drift_report || {};
              const active = inspected?.model_version === m.model_version;
              return (
                <tr
                  key={m.model_version}
                  onClick={() => setSelectedModel(m)}
                  className={`cursor-pointer hover:bg-slate-800/40 ${active ? "bg-sky-500/10" : ""}`}
                >
                  <td className="px-4 py-2.5 font-mono font-bold">
                    {m.model_family}
                    <div className="text-[10px] font-normal text-slate-500">Cal: {m.calibration_method} · WF AUC {om.walk_forward_mean_auc ?? "—"}</div>
                  </td>
                  <td className="px-4 py-2.5 space-y-1">
                    <div className="flex flex-wrap gap-1">
                      <StatusBadge
                        label={m.statistical_status || m.approval_status}
                        tone={m.statistical_status === "STATISTICALLY VALIDATED" ? "info" : "bear"}
                      />
                      <StatusBadge
                        label={m.live_approval_allowed ? "ECONOMICALLY_APPROVED" : "ECONOMICALLY_UNAPPROVED"}
                        tone={m.live_approval_allowed ? "bull" : "warn"}
                      />
                    </div>
                    <div className="text-[10px] font-mono text-slate-500">
                      {m.permitted_provider === "groww_historical_candles" ? "Pure Groww" : "Yahoo Research"} · {m.drift_status === "DRIFT_BLOCKED" ? "DRIFT_BLOCKED" : m.drift_status || "—"}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono font-bold">{om.roc_auc ?? "—"}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{om.pr_auc ?? "—"}</td>
                  <td className="px-4 py-2.5 text-right font-mono">
                    <div>{om.accuracy ? `${(om.accuracy * 100).toFixed(1)}%` : "—"} / {om.f1 ?? "—"}</div>
                    {om.f1 !== undefined && Number(om.f1) === 0 && Number(om.accuracy || 0) >= 0.75 && (
                      <div className="text-[9px] text-amber-400">Majority-class only</div>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono">{om.calibrated_brier_score ?? "—"} ({om.naive_base_rate_brier ?? "—"})</td>
                  <td className="px-4 py-2.5 text-right font-mono">
                    {ec.oos_trade_count ?? 0} ·{" "}
                    <span className={(ec.cumulative_net_return_pct || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                      {ec.cumulative_net_return_pct !== undefined ? `${ec.cumulative_net_return_pct}%` : "—"}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px]">
                    <StatusBadge
                      label={`${m.drift_status || dr.status || "—"} (${dr.max_psi ?? "—"})`}
                      tone={m.drift_status === "STABLE" ? "bull" : m.drift_status === "DRIFT_BLOCKED" ? "bear" : "warn"}
                    />
                  </td>
                </tr>
              );
            })}
            {taskModels.length === 0 && (
              <tr>
                <td colSpan={8} className="px-4 py-6 text-center text-slate-500">No trained models yet for {selectedTask}. Click Retrain above.</td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>

      {/* Deep Inspection: Calibration Reliability, Benchmarks & Majority-Class / Drift Diagnostics */}
      {inspected && (
        <div className="space-y-4">
          {inspected.majority_class_warning && (
            <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-200">
              <strong>Statistical Interpretation Warning:</strong> {inspected.majority_class_warning}
            </div>
          )}
          {(inspected.blocking_reasons || []).length > 0 && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200 space-y-1">
              <div className="font-mono font-bold text-rose-300">
                LIVE APPROVAL BLOCKED ({(inspected.lifecycle_statuses || []).join(" · ")})
              </div>
              <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                {inspected.blocking_reasons.map((r: string, i: number) => <li key={i}>{r}</li>)}
              </ul>
            </div>
          )}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Card className="p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Calibration Reliability ({inspected.model_family} · {inspected.calibration_method})</h2>
              <span className="font-mono text-[10px] text-slate-500">{inspected.model_version}</span>
            </div>
            <div className="space-y-2">
              {(inspected.calibration_report?.oos_reliability_bins || []).map((b: any) => (
                <div key={b.bin} className="grid grid-cols-4 items-center gap-2 rounded border border-slate-800 px-2.5 py-1.5 font-mono text-[11px]">
                  <span className="text-slate-400">{b.bin}</span>
                  <span>n={b.count}</span>
                  <span>Pred: {b.mean_predicted_prob !== null ? `${(b.mean_predicted_prob * 100).toFixed(1)}%` : "—"}</span>
                  <span className="text-sky-400">Actual: {b.actual_positive_rate !== null ? `${(b.actual_positive_rate * 100).toFixed(1)}%` : "—"}</span>
                </div>
              ))}
            </div>
            <div className="text-[11px] text-slate-400">
              Validation Brier: Platt {inspected.calibration_report?.val_brier_platt} vs Isotonic {inspected.calibration_report?.val_brier_isotonic} · Brier Skill Score: {inspected.oos_metrics?.brier_skill_score}
            </div>
          </Card>

          <Card className="p-4 space-y-3 text-xs">
            <h2 className="text-sm font-semibold">OOS Economic Benchmark Comparison (After Charges &amp; Slippage)</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono">
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">NO-TRADE</div>
                <div className="font-bold">0.00%</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">BUY &amp; HOLD</div>
                <div className="font-bold">{inspected.backtest_comparison?.buy_and_hold_oos_pct ?? "—"}%</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">RULE-BASED</div>
                <div className="font-bold">{inspected.backtest_comparison?.rule_based_oos?.cumulative_net_return_pct ?? "—"}%</div>
              </div>
              <div className="rounded bg-slate-100 dark:bg-[#131a27] p-2">
                <div className="text-[10px] text-slate-500">ML CALIBRATED</div>
                <div className="font-bold text-sky-400">{inspected.backtest_comparison?.ml_calibrated_oos?.cumulative_net_return_pct ?? "—"}%</div>
              </div>
            </div>
            <div className="font-mono text-[11px] text-slate-400">
              OOS Trades: {inspected.backtest_comparison?.ml_calibrated_oos?.oos_trade_count ?? 0} ·
              Win Rate: {inspected.backtest_comparison?.ml_calibrated_oos?.win_rate_pct ?? "—"}% ·
              PF: {inspected.backtest_comparison?.ml_calibrated_oos?.profit_factor ?? "—"} ·
              Max DD: {inspected.backtest_comparison?.ml_calibrated_oos?.max_drawdown_pct ?? "—"}% ·
              Avg MFE/MAE: {inspected.backtest_comparison?.ml_calibrated_oos?.avg_mfe_pct ?? "—"}% / {inspected.backtest_comparison?.ml_calibrated_oos?.avg_mae_pct ?? "—"}%
            </div>
          </Card>
        </div>
        </div>
      )}

      {/* Live Paper-Trading Forward Prediction Tracker (Part 13) */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">Live Paper-Trading Forward Validation Log (Immutable Before Outcome)</h2>
            <p className="text-[11px] text-slate-500">Logs calibrated point-in-time predictions on live DEMO_FEED observations and evaluates subsequent bars without ever rewriting earlier predictions.</p>
          </div>
          <div className="flex items-center gap-2">
            <input
              value={logSym}
              onChange={(e) => setLogSym(e.target.value.toUpperCase())}
              className="w-28 rounded-lg border border-slate-700 bg-white dark:bg-[#0b0f17] px-2.5 py-1 text-xs font-mono"
              aria-label="Symbol to log forward prediction"
            />
            <button
              type="button"
              onClick={logForwardNow}
              className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              Log Live Prediction
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <MetricCard label="Total Logged" value={String(fwdData?.total_logged ?? 0)} />
          <MetricCard label="Pending / Completed" value={`${fwdData?.pending_count ?? 0} / ${fwdData?.completed_count ?? 0}`} tone="info" />
          <MetricCard label="Realised Forward Acc" value={fwdData?.realised_accuracy_pct !== null && fwdData?.realised_accuracy_pct !== undefined ? `${fwdData.realised_accuracy_pct}%` : "N/A"} tone="warn" />
          <MetricCard label="Cumulative Net P&L" value={formatINR(fwdData?.cumulative_net_pnl ?? 0)} tone={(fwdData?.cumulative_net_pnl || 0) >= 0 ? "bull" : "bear"} />
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 font-mono text-[11px] uppercase text-slate-500">
              <tr>
                <th className="py-2 pr-3">ID / Symbol</th>
                <th className="py-2 pr-3">Task / Model</th>
                <th className="py-2 pr-3 text-right">Cal Prob</th>
                <th className="py-2 pr-3">Proposed Action</th>
                <th className="py-2 pr-3 text-right">Entry / SL / Tgt</th>
                <th className="py-2 pr-3">Outcome</th>
                <th className="py-2 text-right">Realised Net P&amp;L</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(fwdData?.recent_predictions || []).map((p: any) => (
                <tr key={p.id}>
                  <td className="py-2 pr-3 font-mono font-bold">
                    #{p.id} {p.symbol}
                    <div className="text-[10px] font-normal text-slate-500">{formatIST(p.prediction_timestamp)}</div>
                  </td>
                  <td className="py-2 pr-3 font-mono text-[11px]">{p.task_type}<div className="text-[10px] text-slate-500">{p.model_version}</div></td>
                  <td className="py-2 pr-3 text-right font-mono font-bold">{(p.calibrated_probability * 100).toFixed(1)}%</td>
                  <td className="py-2 pr-3"><StatusBadge label={p.proposed_action} tone={p.proposed_action.includes("LONG") ? "bull" : p.proposed_action.includes("SHORT") ? "bear" : "neutral"} /></td>
                  <td className="py-2 pr-3 text-right font-mono text-[11px]">{formatINR(p.entry_price)} / {formatINR(p.stop_loss)} / {formatINR(p.target_price)}</td>
                  <td className="py-2 pr-3"><StatusBadge label={p.outcome_status} tone={p.outcome_status === "TARGET_HIT_FIRST" ? "bull" : p.outcome_status === "PENDING" ? "warn" : "bear"} /></td>
                  <td className="py-2 text-right font-mono">{p.realised_net_pnl !== null ? formatINR(p.realised_net_pnl) : "—"}</td>
                </tr>
              ))}
              {!(fwdData?.recent_predictions || []).length && (
                <tr>
                  <td colSpan={7} className="py-5 text-center text-slate-500">No forward predictions logged yet. Click &quot;Log Live Prediction&quot; above.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
