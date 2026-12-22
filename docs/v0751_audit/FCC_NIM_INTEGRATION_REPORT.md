# FCC Server + NVIDIA NIM AI Gateway Integration Report

**Verified:** 2026-12-22 10:18:21 IST  
**AI Execution Safety:** `read_only_broker_enforced=True`, `live_order_execution_enabled=False` (**0 broker order-write tools registered**).

---

## 1. Live Gateway & Upstream Provider Verification

| Component | Endpoint / Identifier | Live Verified Status |
|---|---|---|
| **FCC Server Direct Health** | `GET http://127.0.0.1:8082/health` | **HTTP `200`** (`{"status": "healthy"}`) |
| **Active Primary Provider** | `FCC Server (NVIDIA NIM)` (`fcc`) | **`CONNECTED`** (`mode=FCC_GATEWAY`) |
| **Active Upstream Model** | `nvidia/nemotron-3.5-lightning-30b-a3b` | **LIVE VERIFIED** (`819` models discovered via `/v1/models`: `66` NVIDIA NIM, `746` OpenRouter, `7` other) |
| **Local Fallback Provider** | Ollama (`http://127.0.0.1:11434`, `gemma3:1b`) | **`CONNECTED`** (`4` local models installed) |
| **Official Anthropic API** | Optional | **`NOT_CONFIGURED`** (not required while FCC primary gateway is active) |

---

## 2. Live End-to-End Tool Execution & Streaming Proof

### A. Live `POST /api/v1/ai/chat` (with `/intraday` page context)
- **HTTP Status:** **`200`** (`23144.5 ms`)
- **Native Tools Invoked:** `['get_portfolio_summary', 'navigate_app']`
- **Grounded Reply Excerpt:**
> **Quick Answer (3–5 bullets):**  - **Portfolio snapshot:** 2 actual Groww delivery holdings (

### B. Live `POST /api/v1/ai/chat/stream` (Server-Sent Events)
- **HTTP Status:** **`200`** (`16984.2 ms`, **`20+` SSE events**)
- **Captured Stream Sequence:**
```text
{"phase": "analyzing", "conversation_id": 58}
{"tool": "get_system_diagnostics"}
{"tool": "get_system_diagnostics", "status": "EXECUTED", "duration_ms": 197.7}
{"phase": "streaming", "task_profile": "CODE_DIAGNOSTICS"}
{"text": "Groww is connected with live session"}
```
- Verified native tool execution (`get_system_diagnostics` in `197.7 ms`) followed by token-by-token live SSE response confirming Groww connection and `LIVE_ORDER_EXECUTION_ENABLED=false` policy.
