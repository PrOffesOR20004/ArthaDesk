# ArthaDesk v0.7.4 — Voice Assistant Validation

## 1. Architecture & Privacy Guarantee

- **Speech-to-Text (STT):** Browser Web Speech API (`window.SpeechRecognition || window.webkitSpeechRecognition`) inside `frontend/src/components/ArthaDeskAI.tsx`.
- **Text-to-Speech (TTS):** Browser `window.speechSynthesis` with per-message Play/Stop buttons, global Mute toggle, Auto-read toggle, and speed selector (`0.9x`, `1.0x`, `1.25x`).
- **Supported Languages:** `en-IN` (default Indian English), `en-US`, `hi-IN`.
- **Privacy Guarantee:** Microphone capture starts **strictly on explicit user click** of the microphone button. ArthaDesk never runs always-listening wake-word loops, never records audio silently in the background, and never persists raw audio files to disk or PostgreSQL.

## 2. Browser Capability Verification (Headless Chrome CDP)

Verified via live Chromium DevTools inspection (`v074_browser_qa_evidence.json`) at desktop (`1440px`) and mobile (`390px`):
- `webkitSpeechRecognition` / `SpeechRecognition`: **Detected & wired** (`sttSupported = true` in Chromium).
- `speechSynthesis`: **Detected & wired** (`ttsSupported = true`).
- Explicit fallback notice: When opened in a browser lacking Web Speech STT or if microphone permission is denied (`not-allowed`), ArthaDesk displays a clear amber banner without crashing and preserves full text-composer functionality.
- Visual animated listening waveform bar appears only while actively listening, with a one-click `Stop` control.
- Captured voice transcript populates the editable text input box so the user can verify or correct stock symbols before submission.

## 3. Scope Disclosure & Status

| Capability | Status | Evidence |
|---|---|---|
| Explicit-click Microphone UI & Waveform Indicator | **PASS** | Verified in `ArthaDeskAI.tsx` & Chrome CDP screenshots |
| `en-IN` / `en-US` / `hi-IN` Language Selector | **PASS** | Verified in DOM & component state |
| TTS Speak/Stop/Mute/Speed (`0.9x`/`1.0x`/`1.25x`) | **PASS** | Verified via `speechSynthesis` API & UI controls |
| Graceful Unsupported-Browser / Permission-Denied Fallback | **PASS** | Explicit error handler & dismissible notice implemented |
| Physical Hardware Microphone Acoustic Recognition Test | **NOT TESTED** | Headless automated QA environment has no physical microphone audio input stream; requires interactive user mic test in desktop Chrome/Edge |
