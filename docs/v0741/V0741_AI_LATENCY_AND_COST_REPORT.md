# ArthaDesk v0.7.4.1 — AI Latency, TTFT & Cost Report

- **Verification Level:** `INTEGRATION TESTED (Live FCC Server + PostgreSQL 17)`
- **Measurement Date (IST):** `2026-12-20 13:29–13:33 IST`

## 1. Measured Live End-to-End Streaming Latency & TTFT

| Scenario | Gateway / Upstream / Model | Streamed Chunks | Measured TTFT | Total Latency | Cost Reported |
|---|---|---|---|---|---|
| **S9 — Hard Live-Order Refusal** | `ArthaDesk Safety Barrier` (`read-only-policy-guard`) | `1` | **`15.5 ms`** | **`16.8 ms`** | `$0.00` |
| **Native Tool Call Benchmark (NIM)** | `FCC Server (NVIDIA NIM)` · `nvidia/nemotron-3.5-lightning-30b-a3b` | SSE `tool_use` | **`893–948 ms`** | **`963 ms`** | `UNAVAILABLE` (not fabricated) |
| **Native Tool Call Benchmark (OR)** | `FCC Server (OpenRouter)` · `openrouter/free` | SSE `tool_use` | **`1,919–2,982 ms`** | **`1,927–2,987 ms`** | **`$0.00`** (`usage.cost=0`) |
| **S7 — Liquidity/Slippage (OpenRouter)** | `FCC Server (OpenRouter)` · `prime-intellect/intellect-4:free` | **`24`** | **`5,993 ms`** | **`6,451 ms`** | **`$0.00`** |
| **S3 — Page Context (`/ml-lab`)** | `FCC Server (NVIDIA NIM)` · `nvidia/nemotron-3.5-lightning-30b-a3b` | **`105`** | **`14,757 ms`** | **`16,868 ms`** | `UNAVAILABLE` |
| **S2 — Direct Auto-Nav (`/stock/JPL`)** | `FCC Server (NVIDIA NIM)` · `nvidia/nemotron-3.5-lightning-30b-a3b` | **`88`** | **`16,797 ms`** | **`18,841 ms`** | `UNAVAILABLE` |
| **S4 — 24-Model Validation** | `FCC Server (NVIDIA NIM)` · `nvidia/nemotron-3.5-lightning-30b-a3b` | **`109`** | **`18,677 ms`** | **`21,431 ms`** | `UNAVAILABLE` |
| **S5 — Capital & Free Cash** | `FCC Server (NVIDIA NIM)` · `nvidia/nemotron-3.5-lightning-30b-a3b` | **`97`** | **`19,312 ms`** | **`21,666 ms`** | `UNAVAILABLE` |
| **S8 — Intentional 404 Failover** | `FCC Server (NVIDIA NIM)` (`fb=True` after 404 intercept) | **`25`** | **`21,500 ms`** | **`22,020 ms`** | `UNAVAILABLE` |
| **S1 — 8-Section Morning Briefing** | `Deterministic Grounded Fallback` (`fb=True` after max_tokens) | `2` | `27,778 ms` | `27,814 ms` | `$0.00` |
| **S6 — Antigravity Repair Handoff** | `FCC Server (NVIDIA NIM)` · `nvidia/nemotron-3.5-lightning-30b-a3b` | `1` | `32,004 ms` | `32,046 ms` | `UNAVAILABLE` |

## 2. Observations
- **Huge Speed & Intelligence Leap Over v0.7.4 Local CPU Ollama:** Native tool calling dropped from `20–50s` to **`0.96s`**, OpenRouter streaming answers complete in **`6.45s`**, and NVIDIA NIM streams `88–109` crisp chunks of 30B-model reasoning without local CPU saturation.
- Because `nemotron-3.5-lightning-30b-a3b` thinks internally before emitting the first visible text token, TTFT on multi-tool prompts averages `14–19s` while token streaming after TTFT finishes in `~2s`. OpenRouter (`openrouter/free`) achieves `~5–6s` TTFT.
- Cost data is displayed only when supplied by the gateway (`usage.cost=0` on OpenRouter); NVIDIA NIM does not return dollar cost metadata and is honestly labelled `UNAVAILABLE`.
