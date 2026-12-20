# ArthaDesk v0.7.4.1 — AI Intelligence Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED · BROWSER TESTED`
- **Prompt Version:** `arthadesk-ai-v0.7.4.1-prompt-2` (`backend/app/ai/system_prompt.py`)

## 1. Key Intelligence Improvements Over v0.7.4
1. **30B Cloud Reasoning via FCC vs 1B Local CPU Ollama:** Upgraded primary inference from local `gemma3:1b` (`20–50s` CPU with entity/URL hallucinations) to `FCC Server (NVIDIA NIM) / nvidia/nemotron-3.5-lightning-30b-a3b` with `OpenRouter` (`openrouter/free`, `6.45s`) failover.
2. **Concise Answer Policy (Default `Quick` Mode):** Responses lead with the key outcome in 3–5 crisp bullets/sentences without raw tool dumps, paired with a one-click **`Explain in detail`** button and 5 selectable styles (`Quick`, `Detailed`, `Technical`, `Quant`, `Diagnostics`).
3. **True Multi-Intent Understanding:** Fixed v0.7.4 single-intent clipping so combined queries (`"Find current Reliance news and compare it with JPL"`, `"Check which models need validation and open ML Lab"`) execute every required tool in a single bounded turn (`max_iterations <= 4`).
4. **Dynamic Governance Grounding:** Output validator reads live approval counts from PostgreSQL (`_get_live_approval_counts()`) rather than hardcoded constants, strictly preserving `0/24` approved models and `0/20` approved strategies.
5. **Four-Category Honesty Separation:** System prompt and tools explicitly separate Observed Facts, Deterministic Calculations, Model Outputs, and AI Interpretation.
