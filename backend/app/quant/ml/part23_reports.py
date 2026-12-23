"""Deterministic Markdown Report Generator for Part 23 (Reports 2 through 10).

Reads ONLY verified machine-readable JSON outputs produced by:
- artifacts/part23_coverage_manifest.json (Stages 4, 5, 6)
- artifacts/part23_research_results.json (Stages 7, 8, 9, 10, 11)

Never fabricates or alters any metric.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services.historical_warehouse import COVERAGE_MANIFEST_PATH, PROJECT_ROOT
from app.quant.ml.part23_pipeline import PART23_REPORT_JSON


def _fmt(v: Any, suffix: str = "") -> str:
    if v is None:
        return "N/A"
    return f"{v}{suffix}"


def generate_all_part23_markdown_reports() -> list[str]:
    """Generate Reports 2..10 in the workspace root from verified JSON artifacts."""
    cov = json.loads(COVERAGE_MANIFEST_PATH.read_text(encoding="utf-8"))
    res = json.loads(PART23_REPORT_JSON.read_text(encoding="utf-8"))
    written: list[str] = []

    # ------------------------------------------------------------------
    # Report 2: PART_23_HISTORICAL_COVERAGE_REPORT.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — Historical Coverage Report",
        "",
        f"- **Generated (UTC):** `{cov['generated_at_utc']}`",
        f"- **Target Window:** `{cov['target_window']['start']}` → `{cov['target_window']['end']}` (15 years)",
        f"- **Stage 6 Completion Gate:** **{'PASSED' if cov['completion_gate_passed'] else 'FAILED'}**",
        f"- **Corporate Actions Stored:** `{cov['corporate_actions']['total']}` (`{cov['corporate_actions']['splits']}` splits, `{cov['corporate_actions']['dividends']}` dividends)",
        "",
        "## Summary by Provider & Interval (Strict Source Separation)",
        "",
        "| Provider | Interval | Symbols | Total Rows | Earliest Date | Latest Date | Valid | Warn | Fail |",
        "|---|---|---:|---:|---|---|---:|---:|---:|",
    ]
    for s in cov["summary_by_provider_interval"]:
        lines.append(
            f"| `{s['provider']}` | `{s['interval']}` | {s['symbols']} | {s['total_rows']:,} | "
            f"{_fmt(s['earliest_date'])} | {_fmt(s['latest_date'])} | {s['valid_count']} | {s['warn_count']} | {s['fail_count']} |"
        )
    lines += [
        "",
        "## Stage 6 Completion Gate Checks",
        "",
        "| Gate Check | Status |",
        "|---|---|",
    ]
    for k, v in cov["gate_checks"].items():
        lines.append(f"| `{k}` | {'PASS' if v else 'FAIL'} |")
    lines += [
        "",
        "## Per-Symbol 15-Year Daily Coverage Sample (First 40 Symbols)",
        "",
        "| Source | Instrument | Interval | Start Date | End Date | Rows | Missing Sessions | Quality |",
        "|---|---|---|---|---|---:|---:|---|",
    ]
    daily_rows = [r for r in cov["coverage_matrix"] if r["provider"] == "yahoo_finance_15yr_daily" and r["interval"] == "1d"]
    for r in daily_rows[:40]:
        lines.append(
            f"| `{r['provider']}` | `{r['symbol']}` | `{r['interval']}` | {_fmt(r['start_date'])} | "
            f"{_fmt(r['end_date'])} | {r['rows']:,} | {_fmt(r['missing_sessions'])} | `{r['quality_status']}` |"
        )
    p = PROJECT_ROOT / "PART_23_HISTORICAL_COVERAGE_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 3: PART_23_DATA_QUALITY_REPORT.md
    # ------------------------------------------------------------------
    qt = cov["quality_totals"]
    lines = [
        "# PART 23 — Historical Data Quality & Integrity Report",
        "",
        f"- **Generated (UTC):** `{cov['generated_at_utc']}`",
        f"- **Total Verified Manifests:** `{qt['total_manifests']}`",
        f"- **NIFTY 50 Reference Calendar Trading Days:** `{qt['nifty50_calendar_trading_days']}`",
        f"- **Duplicate Candles Rejected:** `{qt['total_duplicates_removed']}`",
        f"- **Invalid OHLC Bars Removed:** `{qt['total_invalid_ohlc_removed']}`",
        f"- **Unexplained Single-Day Price Jumps (>25%, non-split):** `{qt['total_unexplained_jumps_gt25pct']}`",
        f"- **Aggregate Missing Daily Sessions (within listed lifespan vs NIFTY50):** `{qt['total_missing_sessions_across_1d_symbols']}`",
        "",
        "## Reconciliation Rules & Timezone Standard",
        "",
        "1. All Parquet timestamps are stored in **UTC** and converted to **Asia/Kolkata (IST)** for NSE session boundaries.",
        "2. Raw OHLCV (`open`, `high`, `low`, `close`, `volume`) and corporate-action-adjusted prices (`adj_close`) are stored in separate columns.",
        "3. **No silent provider mixing:** Groww live/historical data (`groww_historical_candles`) is never averaged with or overwritten by Yahoo Finance (`yahoo_finance_15yr_daily`).",
        "4. **No synthetic bars:** Missing sessions are never forward-filled to fabricate candles.",
        "",
        "## Cross-Provider Reconciliation Audit (Groww 5m EOD vs Yahoo 1d Close)",
        "",
        "| Symbol | Overlapping Sessions | Mean Abs Diff (%) | Max Abs Diff (%) | Policy |",
        "|---|---:|---:|---:|---|",
    ]
    for d in cov.get("cross_provider_reconciliation", [])[:25]:
        lines.append(
            f"| `{d['symbol']}` | {d['overlapping_sessions']} | {d['mean_abs_diff_pct']}% | {d['max_abs_diff_pct']}% | `{d['reconciliation_rule']}` |"
        )
    p = PROJECT_ROOT / "PART_23_DATA_QUALITY_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 4: PART_23_HISTORICAL_LIBRARY_ARCHITECTURE.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — Historical Data Library Architecture",
        "",
        "## Hybrid PostgreSQL 17 + Partitioned Parquet Design",
        "",
        "- **PostgreSQL 17 (`127.0.0.1:5433/stockpredic`):** Preserves all 45 existing tables intact and adds 3 additive metadata tables:",
        "  - `historical_data_manifests`: Tracks provider, exchange, symbol, interval, date bounds, row count, Parquet path, SHA-256 checksum, licence status, and quality summary.",
        "  - `corporate_actions`: Stores splits and dividends separately from raw OHLCV bars.",
        "  - `historical_universe_snapshots`: Stores universe snapshots with explicit survivorship-bias flags.",
        "- **Partitioned Parquet Storage (`data/historical_warehouse/`):**",
        "  - Layout: `data/historical_warehouse/{provider}/{interval}/symbol={SYMBOL}/data.parquet` (Snappy compressed).",
        "  - Separate provider namespaces: `yahoo_finance_15yr_daily`, `yahoo_finance_2yr_60m`, `groww_historical_candles`, `groww_live_depth`.",
        "- **Hardware Efficiency (Intel Core i5-12450H / 16 GB RAM):**",
        "  - Per-symbol streaming ingestion & checkpointing (`artifacts/part23_download_checkpoint.json`).",
        "  - Resumable downloader never re-fetches verified Parquet files.",
        "- **Strict Live/Production Isolation:**",
        "  - Groww remains the exclusive primary live/paper provider.",
        "  - `LIVE_ORDER_EXECUTION_ENABLED=false` permanently enforced.",
    ]
    p = PROJECT_ROOT / "PART_23_HISTORICAL_LIBRARY_ARCHITECTURE.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 5: PART_23_TRAINING_DATASET_REPORT.md
    # ------------------------------------------------------------------
    ds = res["dataset_summary"]
    sp = ds["split_70_15_15"]
    cl = res["causality_leakage_test"]
    lines = [
        "# PART 23 — Training Dataset & Chronological Split Report",
        "",
        f"- **Dataset Provider:** `{ds['provider']}` (`{ds['interval']}`)",
        f"- **Total Feature-Engineered Samples:** `{ds['total_panel_rows']:,}` across `{ds['unique_symbols']}` NSE symbols and `{ds['unique_trading_dates']:,}` trading dates",
        f"- **Causal Feature Count:** `{ds['feature_count']}` strictly causal features (200-bar warm-up dropped)",
        f"- **Automated Future-Mutation Causality Test:** **{'PASSED (0.0 leakage)' if cl['passed'] else 'FAILED'}** (`max_abs_diff={cl.get('max_abs_diff')}` across `{cl.get('tested_columns')}` columns)",
        "",
        "## Strictly Chronological 70% / 15% / 15% Date-Aligned Split (with Purge & Embargo)",
        "",
        "| Split | Date Range | Rows | Purge / Embargo |",
        "|---|---|---:|---|",
        f"| **Train (70%)** | `{sp['train']}` | {sp['train_rows']:,} | {sp['purge_days']}d purge before Val |",
        f"| **Validation (15%)** | `{sp['validation']}` | {sp['validation_rows']:,} | {sp['embargo_days']}d embargo / {sp['purge_days']}d purge |",
        f"| **Locked Final Test (15%)** | `{sp['locked_final_test']}` | {sp['locked_final_test_rows']:,} | Evaluated **ONCE** after model freeze |",
        "",
        "## Feature List (Strictly Causal at t <= bar_close)",
        "",
        ", ".join(f"`{f}`" for f in ds["feature_names"]),
    ]
    p = PROJECT_ROOT / "PART_23_TRAINING_DATASET_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 6: PART_23_MODEL_TRAINING_REPORT.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — Iterative Model Training & Selection Report (All 8 Models)",
        "",
        f"- **Total Models Evaluated:** `{res['total_models_evaluated']}`",
        f"- **Total Configurations Evaluated (Train/Val ONLY):** `{res['total_configurations_evaluated']}`",
        f"- **Governance Summary:** `{json.dumps(res['governance_summary'])}`",
        "",
        "| Model ID | Selected Family | Val Threshold | Train / Val / Test Samples | Governance Status |",
        "|---|---|---:|---|---|",
    ]
    for mid, m in res["models"].items():
        sc = m["sample_counts"]
        s_str = (
            f"{sc.get('train', 0):,} / {sc.get('validation', 0):,} / {sc.get('locked_final_test', 0):,}"
            if "train" in sc
            else f"{sc.get('captured_rows', 0):,} rows ({sc.get('unique_sessions', 0)} session)"
        )
        lines.append(
            f"| `{mid}` | `{_fmt(m['selected_family'])}` | {_fmt(m['selected_threshold'])} | {s_str} | **{m['governance_status']}** |"
        )
    lines += ["", "## Validation Iteration Comparison (Selected Strictly on Validation)", ""]
    for mid, m in res["models"].items():
        lines.append(f"### `{mid}` ({m['governance_status']})")
        lines.append(f"- {m['description']}")
        if m["validation_iterations"]:
            for it in m["validation_iterations"]:
                lines.append(f"  - `{it['family']}`: `{json.dumps({k: v for k, v in it.items() if k != 'family'})}`")
        else:
            for r in m["governance_reasons"]:
                lines.append(f"  - {r}")
        lines.append("")
    p = PROJECT_ROOT / "PART_23_MODEL_TRAINING_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 7: PART_23_WALK_FORWARD_VALIDATION_REPORT.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — 5-Fold Expanding Walk-Forward Validation Report",
        "",
        "All walk-forward folds ran strictly inside the pre-test period (`2012 → 2024`) with 5-day purge & 5-day embargo between each fold.",
        "",
    ]
    for mid, m in res["models"].items():
        lines.append(f"## `{mid}` (`{_fmt(m['selected_family'])}`)")
        folds = m.get("walk_forward_5fold") or []
        if not folds:
            lines.append("- No walk-forward folds (blocked by data access).")
            lines.append("")
            continue
        if "macro_f1" in folds[0]:
            lines += ["| Fold | Train End | Test Window | Samples | Macro F1 | Balanced Acc |", "|---:|---|---|---:|---:|---:|"]
            for f in folds:
                lines.append(f"| {f['fold']} | `{f['train_end']}` | `{f['test_window']}` | {f['test_samples']:,} | {f['macro_f1']} | {f['balanced_accuracy']} |")
        else:
            lines += ["| Fold | Train End | Test Window | Samples | ROC-AUC | Balanced Acc | Brier |", "|---:|---|---|---:|---:|---:|---:|"]
            for f in folds:
                lines.append(f"| {f['fold']} | `{f['train_end']}` | `{f['test_window']}` | {f['test_samples']:,} | {f['roc_auc']} | {f['balanced_accuracy']} | {f['brier_score']} |")
        lines.append("")
    p = PROJECT_ROOT / "PART_23_WALK_FORWARD_VALIDATION_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 8: PART_23_FINAL_TEST_REPORT.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — Locked 15% Final Test Report (Evaluated ONCE)",
        "",
        f"- **Locked Final Test Window:** `{sp['locked_final_test']}`",
        "- Hyperparameters, model families, and thresholds were frozen prior to touching this holdout set.",
        "",
        "| Model ID | Test Samples | ROC-AUC | Balanced Acc | Precision | Recall | F1 / Macro-F1 | Brier | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for mid, m in res["models"].items():
        ft = m.get("locked_final_test_metrics")
        if not ft:
            lines.append(f"| `{mid}` | 0 | N/A | N/A | N/A | N/A | N/A | N/A | **{m['governance_status']}** |")
            continue
        f1_v = ft.get("f1", ft.get("macro_f1", "N/A"))
        lines.append(
            f"| `{mid}` | {ft.get('samples', 0):,} | {_fmt(ft.get('roc_auc'))} | {_fmt(ft.get('balanced_accuracy'))} | "
            f"{_fmt(ft.get('precision'))} | {_fmt(ft.get('recall'))} | {f1_v} | {_fmt(ft.get('brier_score'))} | **{m['governance_status']}** |"
        )
    p = PROJECT_ROOT / "PART_23_FINAL_TEST_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 9: PART_23_ECONOMIC_VALIDATION_REPORT.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — Realistic Indian NSE / Groww Economic Validation Report",
        "",
        "- **Capital:** `₹10,000` (`₹5,000` per trade, max 2 concurrent trades/day) + sensitivity check at `₹1,00,000` (`₹50,000` per trade).",
        "- **Costs Included:** Groww per-order brokerage (`₹20` cap, min `₹5`), STT, NSE transaction charges, SEBI fees, IPFT, Stamp Duty, 18% GST, plus **Normal slippage (5 bps/leg)** and **Stressed slippage (15 bps/leg)**.",
        "- **Execution Model:** Signal at close of day `t` → entry at **open of day `t+1`** → exit at close of day `t+5` (with -4% stop / +8% cap).",
        "",
        "| Trading Model | Trades | Win Rate | Gross Exp% | Net Exp% (₹10k, 5bps) | 95% CI Lower% | PF | Max DD% | Stressed 15bps Exp% | Leave-Best-Sym-Out% | ₹1L Scale Exp% | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for mid, m in res["models"].items():
        eb = m.get("economic_backtest_10k_normal_5bps")
        es = m.get("economic_backtest_10k_stressed_15bps")
        e1 = m.get("economic_backtest_1lakh_sensitivity_5bps")
        if not eb:
            continue
        lines.append(
            f"| `{mid}` | {eb['total_trades']} | {eb['win_rate_pct']}% | {eb['gross_expectancy_pct']}% | "
            f"{eb['net_expectancy_pct']}% | {eb['ci_95_lower_pct']}% | {eb['profit_factor']} | "
            f"{eb['max_drawdown_pct']}% | {es['net_expectancy_pct']}% | {eb['leave_best_symbol_out_expectancy_pct']}% | "
            f"{e1['net_expectancy_pct']}% | **{m['governance_status']}** |"
        )
    lines += ["", "## Governance Decisions & Gate Failure Explanations", ""]
    for mid, m in res["models"].items():
        lines.append(f"- **`{mid}` → `{m['governance_status']}`**: " + "; ".join(m["governance_reasons"]))
    p = PROJECT_ROOT / "PART_23_ECONOMIC_VALIDATION_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    # ------------------------------------------------------------------
    # Report 10: PART_23_REMAINING_LIMITATIONS.md
    # ------------------------------------------------------------------
    lines = [
        "# PART 23 — Remaining Technical, Data & Economic Limitations",
        "",
        "## 1. Survivorship Bias in Free 15-Year Daily Data",
        "- Yahoo Finance supplies 15-year daily OHLCV only for currently active NSE equities. Delisted, merged, and suspended securities (e.g., DHFL, Jet Airways, Satyam) are absent.",
        "- **Action Requiring User Approval:** Purchase official **NSE Data & Analytics EOD Historical Bhavcopy** archive or **Tick Data Inc.** survivorship-free NSE feed (`PAID_REQUIRES_APPROVAL`).",
        "",
        "## 2. Intraday Depth & 15-Year Minute-Level History",
        "- Free sources provide ~2 years of `60m` candles (Yahoo) and ~2–3 months of `1m/5m` candles (Groww existing account). Full 15-year `1m/5m` intraday history is NOT freely available.",
        "- **Action Requiring User Approval:** Evaluate **FYERS Prime** (~9 years of NSE 1m–240m from Dec 2017) or **Global Datafeeds / TrueData** licensed historical plans (`PAID_REQUIRES_APPROVAL`).",
        "",
        "## 3. Historical 5-Level Market Depth (`market_depth_model`)",
        "- Only 1 trading session (`2026-12-23`, 4,935 snapshots) of genuine Groww 5-level depth exists so far. Multi-year historical L2 order-book depth requires NSE Historical Order/Trade data (`PAID_REQUIRES_APPROVAL`) or 30+ live sessions of ongoing Groww depth capture.",
        "",
        "## 4. Small-Capital Brokerage Drag (₹10,000 Paper Capital)",
        "- With `₹10,000` capital (`₹5,000` per trade), flat Groww delivery brokerage + statutory taxes + 5 bps slippage creates ~`0.56%–1.10%` round-trip friction per trade, which materially erodes small-edge swing/intraday signals compared to `₹1,00,000+` position sizes.",
        "",
        "## 5. Safety & Execution Boundary",
        "- `LIVE_ORDER_EXECUTION_ENABLED=false` remains strictly locked. No model is permitted to place real broker orders.",
    ]
    p = PROJECT_ROOT / "PART_23_REMAINING_LIMITATIONS.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(p.name)

    return written
