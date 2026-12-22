"use client";

/**
 * ArthaDesk Real Browser Voice Alert Engine (v0.7.5.2 P0)
 *
 * Uses the browser Web Speech Synthesis API + optional Web Audio API chime.
 * - Requires explicit user gesture to enable speech alerts.
 * - Priority queue: URGENT alerts interrupt and preempt lower-priority speech.
 * - Deduplicates repeated unchanged HOLD announcements.
 * - Honest limitation disclosure: browser TTS stops when browser/tab is closed or suspended.
 */

export type AlertSeverity = "INFO" | "WATCH" | "WARNING" | "URGENT";

export interface VoiceAlertSettings {
  enabled: boolean;
  voiceURI: string;
  rate: number; // 0.7 - 1.4
  volume: number; // 0.0 - 1.0
  mode: "URGENT_ONLY" | "ALL_POSITION_ALERTS";
  dnd: boolean;
  repeatUrgent: boolean;
  soundChime: boolean;
}

export const DEFAULT_VOICE_SETTINGS: VoiceAlertSettings = {
  enabled: false,
  voiceURI: "",
  rate: 1.0,
  volume: 1.0,
  mode: "ALL_POSITION_ALERTS",
  dnd: false,
  repeatUrgent: false,
  soundChime: true,
};

const STORAGE_KEY = "arthadesk_voice_settings_v1";

export function loadVoiceSettings(): VoiceAlertSettings {
  if (typeof window === "undefined") return DEFAULT_VOICE_SETTINGS;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_VOICE_SETTINGS;
    const parsed = JSON.parse(raw);
    return { ...DEFAULT_VOICE_SETTINGS, ...parsed };
  } catch {
    return DEFAULT_VOICE_SETTINGS;
  }
}

export function saveVoiceSettings(s: VoiceAlertSettings): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
  } catch {
    // ignore storage errors
  }
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
}

export function isSpeechRecognitionSupported(): boolean {
  if (typeof window === "undefined") return false;
  const w = window as any;
  return Boolean(w.SpeechRecognition || w.webkitSpeechRecognition);
}

export function getAvailableVoices(): SpeechSynthesisVoice[] {
  if (!isSpeechSynthesisSupported()) return [];
  return window.speechSynthesis.getVoices() || [];
}

function severityRank(sev: AlertSeverity | string): number {
  const s = String(sev).toUpperCase();
  if (s === "URGENT" || s === "CRITICAL") return 4;
  if (s === "WARNING" || s === "HIGH") return 3;
  if (s === "WATCH" || s === "MEDIUM") return 2;
  return 1;
}

export function playAlertChime(severity: AlertSeverity | string): void {
  if (typeof window === "undefined") return;
  try {
    const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const rank = severityRank(severity);
    osc.type = rank >= 4 ? "sawtooth" : "sine";
    osc.frequency.value = rank >= 4 ? 880 : rank >= 3 ? 660 : 520;
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + (rank >= 4 ? 0.35 : 0.2));
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + (rank >= 4 ? 0.38 : 0.22));
    setTimeout(() => ctx.close().catch(() => undefined), 500);
  } catch {
    // ignore autoplay blocks
  }
}

interface QueuedSpeech {
  id: string;
  text: string;
  severity: AlertSeverity;
  rank: number;
  ts: number;
}

class VoiceAlertManager {
  private queue: QueuedSpeech[] = [];
  private speaking: QueuedSpeech | null = null;
  private lastSpokenByKey: Map<string, number> = new Map();
  public spokenHistory: Array<{ text: string; severity: string; at: string }> = [];

  public enqueue(
    text: string,
    severity: AlertSeverity,
    dedupKey?: string,
    cooldownMs: number = 120_000,
    settingsOverride?: VoiceAlertSettings
  ): { queued: boolean; interrupted: boolean; reason: string } {
    const s = settingsOverride || loadVoiceSettings();
    if (!isSpeechSynthesisSupported()) {
      return { queued: false, interrupted: false, reason: "SpeechSynthesis not supported by this browser" };
    }
    if (!s.enabled) {
      return { queued: false, interrupted: false, reason: "Voice alerts disabled by user" };
    }
    if (s.dnd) {
      return { queued: false, interrupted: false, reason: "Do Not Disturb active" };
    }
    const rank = severityRank(severity);
    if (s.mode === "URGENT_ONLY" && rank < 4) {
      return { queued: false, interrupted: false, reason: "Filtered by Urgent Alerts Only mode" };
    }
    if (dedupKey) {
      const prev = this.lastSpokenByKey.get(dedupKey);
      if (prev && Date.now() - prev < cooldownMs) {
        return { queued: false, interrupted: false, reason: "Deduplicated within cooldown" };
      }
      this.lastSpokenByKey.set(dedupKey, Date.now());
    }

    const item: QueuedSpeech = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      text,
      severity,
      rank,
      ts: Date.now(),
    };

    let interrupted = false;
    // URGENT alerts immediately preempt lower-priority currently speaking or queued announcements
    if (rank >= 4 && this.speaking && this.speaking.rank < 4) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore
      }
      this.speaking = null;
      interrupted = true;
    }

    this.queue.push(item);
    this.queue.sort((a, b) => b.rank - a.rank || a.ts - b.ts);
    this.drain(s);
    return { queued: true, interrupted, reason: interrupted ? "PREEMPTED_LOW_PRIORITY" : "QUEUED" };
  }

  public testVoice(settingsOverride?: VoiceAlertSettings): boolean {
    const s = settingsOverride || loadVoiceSettings();
    if (!isSpeechSynthesisSupported()) return false;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
    const msg =
      "ArthaDesk voice alerts are active. When one of your actual Groww positions shows risk, I will announce the verified price, estimated net P and L, and what to review on Groww.";
    this.speakNow(
      { id: "test", text: msg, severity: "INFO", rank: 4, ts: Date.now() },
      { ...s, enabled: true, dnd: false, volume: Math.max(0.2, s.volume) }
    );
    return true;
  }

  public stopAll(): void {
    this.queue = [];
    this.speaking = null;
    if (isSpeechSynthesisSupported()) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore
      }
    }
  }

  private drain(s: VoiceAlertSettings): void {
    if (this.speaking || this.queue.length === 0) return;
    const next = this.queue.shift()!;
    this.speakNow(next, s);
  }

  private speakNow(item: QueuedSpeech, s: VoiceAlertSettings): void {
    this.speaking = item;
    if (s.soundChime && item.rank >= 3) {
      playAlertChime(item.severity);
    }
    const utter = new SpeechSynthesisUtterance(item.text);
    utter.rate = Math.max(0.7, Math.min(1.4, Number(s.rate) || 1.0));
    utter.volume = Math.max(0, Math.min(1, Number(s.volume) || 1.0));
    utter.lang = "en-IN";
    if (s.voiceURI) {
      const match = getAvailableVoices().find((v) => v.voiceURI === s.voiceURI);
      if (match) utter.voice = match;
    }

    const done = () => {
      this.speaking = null;
      this.spokenHistory.unshift({ text: item.text, severity: item.severity, at: new Date().toISOString() });
      if (this.spokenHistory.length > 25) this.spokenHistory.pop();
      this.drain(loadVoiceSettings());
    };
    utter.onend = done;
    utter.onerror = done;

    try {
      window.speechSynthesis.speak(utter);
    } catch {
      done();
    }
  }
}

export const voiceAlertManager = new VoiceAlertManager();

export function showBrowserDesktopNotification(title: string, body: string, tag?: string): boolean {
  if (typeof window === "undefined" || typeof Notification === "undefined") return false;
  if (Notification.permission !== "granted") return false;
  try {
    new Notification(title, { body, tag: tag || `arthadesk-${Date.now()}` });
    return true;
  } catch {
    return false;
  }
}

export function startVoiceQuestion(
  onResult: (transcript: string) => void,
  onError: (err: string) => void
): (() => void) | null {
  if (!isSpeechRecognitionSupported()) {
    onError("Speech recognition is not supported in this browser. Use the text box instead.");
    return null;
  }
  const w = window as any;
  const Rec = w.SpeechRecognition || w.webkitSpeechRecognition;
  const rec = new Rec();
  rec.lang = "en-IN";
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  rec.onresult = (e: any) => {
    const txt = e?.results?.[0]?.[0]?.transcript || "";
    if (txt) onResult(txt);
  };
  rec.onerror = (e: any) => onError(e?.error || "Microphone recognition error");
  try {
    rec.start();
    return () => {
      try {
        rec.stop();
      } catch {
        // ignore
      }
    };
  } catch (e: any) {
    onError(e?.message || "Unable to start microphone");
    return null;
  }
}
