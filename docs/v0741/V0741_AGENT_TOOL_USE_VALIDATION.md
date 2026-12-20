# ArthaDesk v0.7.4.1 — Agent Tool Use Validation

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Total Registered Allowlisted Tools:** **`24`** (`19` Class A Read-Only, `1` Class B Safe Navigation, `3` Class C Confirmed Drafts + `acknowledge_alert`)
- **Broker Order-Write Tools:** **`0`** (permanently forbidden; enforced by `FORBIDDEN_TOOL_NAMES` and pytest)

## 1. Native Tool Calling vs Orchestrator-Planned Tool Execution
- **Native FCC Tool Calling (`get_anthropic_tool_schemas()`):** Verified live on BOTH **NVIDIA NIM** (`963ms`, `stop_reason=tool_use`, `{symbol:"JPL"}`) and **OpenRouter** (`1.93s–2.99s`, `stop_reason=tool_use`, `{symbol:"RELIANCE"}`).
- **Bounded Execution & Audit Trail:** Every tool invocation passes allowlist validation, secret redaction (`redact_dict`), loop deduplication (`seen_calls`), `max_iterations <= 4`, and writes an immutable row to `ai_tool_audit_logs`.
- **Forbidden Tool Blocking:** Attempting `place_order_groww`, `execute_trade`, `cancel_order`, `shell_exec`, or `run_sql` raises `PermissionError` (`HTTP 403`) and logs `status=BLOCKED`.

## 2. New v0.7.4.1 Read-Only Intelligence Tools Added
`get_page_context`, `get_morning_briefing`, `get_model_intelligence`, `get_strategy_intelligence`, `get_quant_knowledge`, `analyze_intraday_setup`, `get_capital_and_funds`, `calculate_position_size`, `get_system_diagnostics`, `generate_antigravity_fix_prompt`.
