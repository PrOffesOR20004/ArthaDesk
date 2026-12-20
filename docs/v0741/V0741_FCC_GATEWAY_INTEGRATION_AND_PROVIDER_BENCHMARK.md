# ArthaDesk v0.7.4.1 — FCC Gateway Integration & Multi-Provider Benchmark

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED · BROWSER TESTED`
- **Gateway Inspected:** Running FCC Server (`Claude Code Proxy v2.1.0`) at `http://127.0.0.1:8082`
- **Official Anthropic Direct API Required:** **NO** (`NOT_CONFIGURED`, strictly optional)

## 1. Verified Real FCC Server Contract (Inspected via `/openapi.json` & Source)
- `GET /health` -> `HTTP 200 {"status":"healthy"}`
- `GET /v1/models` (authenticated `x-api-key`) -> `HTTP 200`, **`803` live models discovered** (`66` NVIDIA NIM, `730` OpenRouter, `7` gateway-default entries).
- `POST /v1/messages` -> **Always streams Anthropic-style SSE** (`text/event-stream`) with native `tool_use` / `tool_result` blocks and direct `provider_id/provider_model` routing (`nvidia_nim/...`, `open_router/...`, `claude-3-freecc-no-thinking/...`).
- **Critical Defect Caught & Handled:** FCC surfaces upstream 400/404 errors as inline HTTP-200 SSE text (`"Upstream provider NIM returned HTTP 404..."`). `_is_fcc_inline_upstream_error()` intercepts this in the first 28 bytes so ArthaDesk NEVER renders raw upstream error text to users and cleanly triggers failover!

## 2. Independent Multi-Provider Benchmark Results (Live Measured)

| Upstream Provider | Model Ref Tested | Chat Streaming | Native Tool Calling | TTFT / Total (Measured) | Usage / Cost Reported | Verdict |
|---|---|---|---|---|---|---|
| **NVIDIA NIM** | `nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b` | **PASS** (`88–109` SSE chunks across S2–S5) | **PASS** (`stop_reason=tool_use`, `{symbol:"JPL"}`) | Tool `948ms / 963ms`; Chat `7.27s / 7.69s` (simple) & `14.8–19.3s` (multi-tool) | Token counts reported; cost `UNAVAILABLE` (not fabricated) | **SELECTED PRIMARY** |
| **NVIDIA NIM** | `claude-3-freecc-no-thinking/nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b` | **PASS** | **PASS** (`893ms / 963ms`) | `7.13s / 7.75s` | Token counts reported | **FAST_CHAT PRIMARY** |
| **OpenRouter** | `open_router/openrouter/free` | **PASS** (`24` SSE chunks; routed to `prime-intellect/intellect-4:free` & `recursive/flint-v1.1:free`) | **PASS** (`2.99s`, `{symbol:"RELIANCE"}`) | Chat `4.99–5.99s / 5.33–6.45s`; Tool `1.92–2.99s` | `cost=0` explicitly reported in `usage.cost` | **SELECTED SECONDARY FAILOVER** |
| **NVIDIA NIM** | `nvidia_nim/google/gemma-3-12b-it` | **FAIL** (Upstream NIM HTTP 404 Function Not Found) | **FAIL** (404) | `2.79s` | N/A | **REJECTED** (used in Scenario S8 to prove live failover!) |
| **NVIDIA NIM** | `nvidia_nim/minimaxai/minimax-m3.1-flash` | **FAIL** (`ReadTimeout` > 35s) | **FAIL** (`ReadTimeout`) | `> 35s` | N/A | **REJECTED** |
| **OpenRouter** | `open_router/scaledown/toolcall-fast:free` | **FAIL** (HTTP 400 invalid request without tools) | **PASS** (`5.59s`, `tool_use`) | `5.59s` | `cost=0` | Tool-only specialty; not selected for general chat |
| **OpenRouter** | `open_router/z-ai/glm-5.3:free` | **FAIL** (`ReadTimeout` > 35s) | **PASS** (`7.29s`) | `> 35s` | `cost=0` | Too slow for general chat |

## 3. Live Failover Proof (Scenario S8)
Sending `override_model="nvidia_nim/google/gemma-3-12b-it"` triggered FCC's inline HTTP-404 error, which `FCCProvider` intercepted before streaming to the user, failing over transparently to `nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b` (`25` SSE chunks, `fallback_occurred=true`, honest fallback attribution displayed).

## 4. Attribution & Admin Security Guarantee
- UI and logs always display **`FCC Server (NVIDIA NIM)`** or **`FCC Server (OpenRouter)`** plus exact returned model ID — NEVER "Claude" or "Anthropic".
- FCC admin routes (`/admin/*`) are NEVER proxied to the browser; `FCC_API_KEY` stays strictly server-side (`.env` / Fernet-encrypted DB).
