# Final Quantitative Research Verdict — ArthaDesk v0.7.6

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


## Honest Answers to All 15 Final Acceptance Questions

1. **Were all 24 existing models individually evaluated?** **Yes** — see `ALL_24_INDIVIDUAL_MODEL_CARDS.md`.
2. **Which models have useful predictive value?** Several `ENTRY_LONG` / `ENTRY_SHORT` models show offline `ROC-AUC 0.60–0.65`, **but** fail drift or cost-adjusted expectancy gates.
3. **Which models are statistically valid but economically useless?** All `18` statistically validated models currently fail to produce positive net-of-cost expectancy with acceptable confidence bounds.
4. **Which models fail due to drift?** **`12 / 12` Groww-trained models** (`PSI 0.3696–0.3776`, blocked by the intact `>= 0.25` gate).
5. **Which models require retraining?** All `12` Groww models require retraining on expanded multi-quarter, multi-regime NSE datasets with net-of-cost 3-class triple-barrier labels.
6. **What new models were developed?** None promoted yet — deliberately avoided overfitting another model on the narrow 1–2 month intraday dataset.
7. **What happened to all 20 existing strategies?** All `20` were evaluated with corrected `5 / 10 / 15 / 20 bps` slippage stress tests (`ALL_20_STRATEGY_EVALUATION.md`): **`0 / 20` net-positive**.
8. **What new strategies were researched?** `5` new causal hypotheses + `2` baselines across `53` Groww NSE `5m` equities (`3,378` CSV-exported trades).
9. **Which strategies genuinely make money after all costs?** At `0 bps` slippage (statutory charges only), **`new_orb15_vol_retest_long`** made **`+₹3,352.89`** (`52.9%` gross win rate). At realistic `5 bps/side` slippage, **0 strategies** made money.
10. **Does the edge survive independent stocks, days, sectors and regimes?** **No** — not yet at `5 bps/side`.
11. **Does it survive more conservative slippage and execution assumptions?** **No** (`-₹2,581.67` at `5 bps`, `-₹8,516.14` at `10 bps`).
12. **What is the confidence interval around net expectancy?** Best candidate `new_orb15_vol_retest_long`: **`[-₹102.88, +₹61.40]`** per trade at `5 bps`.
13. **How many genuine forward paper trades have been completed?** **`4`** immutable forward predictions logged (`INSUFFICIENT EVIDENCE`).
14. **Which models and strategies are approved research-grade candidates?** **`0 / 24` ML models, `0 / 20` existing strategies, `0 / 7` new strategies, `0 / 20` micro-scalping runs.**
15. **What remains unproven?** Multi-year point-in-time NSE intraday history, limit-order passive-fill execution reducing slippage below `2 bps/side`, and `30+` sessions of live forward paper validation.
