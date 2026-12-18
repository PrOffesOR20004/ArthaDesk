"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  Check,
  CheckCircle2,
  ExternalLink,
  History,
  Maximize2,
  MessageSquarePlus,
  Mic,
  MicOff,
  Minimize2,
  PanelRightOpen,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  Wrench,
  X,
} from "lucide-react";
import { apiFetch, formatIST } from "@/lib/api";
import { useDataMode } from "@/lib/dataMode";

interface ToolTraceItem {
  tool: string;
  permission_class?: string;
  summary?: string;
  ok?: boolean;
  ms?: number;
}

interface NavAction {
  route: string;
  label?: string;
}

interface PendingConfirmation {
  tool: string;
  permission_class?: string;
  summary?: string;
  preview?: Record<string, any>;
  args?: Record<string, any>;
  confirmed?: boolean;
}

interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  provider?: string;
  model?: string;
  provider_banner?: string;
  fallback_used?: boolean;
  latency_ms?: number;
  tools?: ToolTraceItem[];
  citations?: { source?: string; detail?: string; timestamp?: string }[];
  navigation_actions?: NavAction[];
  pending_confirmations?: PendingConfirmation[];
  input_mode?: string;
  created_at?: string;
}

interface ProactiveInsightItem {
  id: number;
  severity: string;
  category: string;
  symbol?: string | null;
  title: string;
  summary: string;
  recommended_action?: string | null;
  action_route?: string | null;
  is_read: boolean;
  is_acknowledged: boolean;
  is_simulated?: boolean;
  created_at?: string | null;
}

type PanelSize = "closed" | "compact" | "expanded" | "fullscreen";
type ActiveTab = "chat" | "insights" | "history";

const SUGGESTED_PROMPTS = [
  "What is happening in the NSE market right now?",
  "Review my actual Groww holdings and protection status",
  "Check JPL stock status and open its page",
  "Why are ML models blocked from live trading?",
  "Open Market Replay",
  "Explain what VWAP and ATR mean in intraday trading",
];

function getSpeechRecognitionCtor(): any {
  if (typeof window === "undefined") return null;
  const w = window as any;
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

function severityClasses(sev: string): string {
  const s = (sev || "").toUpperCase();
  if (s === "CRITICAL") return "border-rose-500/45 bg-rose-500/12 text-rose-300";
  if (s === "HIGH") return "border-amber-500/45 bg-amber-500/12 text-amber-300";
  if (s === "MEDIUM") return "border-sky-500/40 bg-sky-500/10 text-sky-300";
  return "border-slate-600/40 bg-slate-800/60 text-slate-300";
}

function renderFormattedText(text: string) {
  const lines = (text || "").split("\n");
  return (
    <div className="space-y-1.5 text-[13px] leading-relaxed">
      {lines.map((line, i) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={i} className="h-1" />;
        const isBullet = trimmed.startsWith("- ") || trimmed.startsWith("• ");
        const clean = isBullet ? trimmed.slice(2) : trimmed;
        const parts = clean.split(/(\*\*[^*]+\*\*)/g);
        const content = parts.map((p, idx) =>
          p.startsWith("**") && p.endsWith("**") ? (
            <strong key={idx} className="font-semibold text-slate-900 dark:text-white">
              {p.slice(2, -2)}
            </strong>
          ) : (
            <React.Fragment key={idx}>{p}</React.Fragment>
          )
        );
        if (isBullet) {
          return (
            <div key={i} className="flex items-start gap-2 pl-1">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
              <span className="min-w-0 break-words">{content}</span>
            </div>
          );
        }
        return (
          <p key={i} className="break-words">
            {content}
          </p>
        );
      })}
    </div>
  );
}

export function ArthaDeskAI() {
  const pathname = usePathname() || "/dashboard";
  const router = useRouter();
  const { mode } = useDataMode();

  const [panelSize, setPanelSize] = useState<PanelSize>("closed");
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [conversations, setConversations] = useState<any[]>([]);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [aiStatus, setAiStatus] = useState<any>(null);
  const [insights, setInsights] = useState<ProactiveInsightItem[]>([]);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [scanningProactive, setScanningProactive] = useState(false);

  // Voice STT & TTS state
  const [sttSupported, setSttSupported] = useState(false);
  const [ttsSupported, setTtsSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceLang, setVoiceLang] = useState<"en-IN" | "en-US" | "hi-IN">("en-IN");
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const [muted, setMuted] = useState(false);
  const [speechRate, setSpeechRate] = useState<number>(1.0);
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const recognitionRef = useRef<any>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const lastInputModeRef = useRef<"text" | "voice">("text");

  const currentSymbol = useMemo(() => {
    const m = pathname.match(/^\/stock\/([A-Za-z0-9._-]+)/);
    return m ? decodeURIComponent(m[1]).toUpperCase() : null;
  }, [pathname]);

  const fetchStatusAndInsights = useCallback(async () => {
    try {
      const [st, ins] = await Promise.all([
        apiFetch("/api/v1/ai/status").catch(() => null),
        apiFetch("/api/v1/ai/proactive/insights?limit=30").catch(() => null),
      ]);
      if (st) setAiStatus(st);
      if (ins) {
        const rawList = ins.insights || ins.items || [];
        setInsights(
          rawList.map((x: any) => ({
            id: x.id,
            severity: x.priority || x.severity || "INFO",
            category: x.category || "SYSTEM",
            symbol: x.symbol || null,
            title: x.title || "Proactive Insight",
            summary: x.deterministic_summary || x.summary || "",
            recommended_action: x.ai_explanation || x.recommended_action || null,
            action_route: x.route_href || x.action_route || null,
            is_read: Boolean(x.acknowledged ?? x.is_read),
            is_acknowledged: Boolean(x.acknowledged ?? x.is_acknowledged),
            is_simulated: Boolean(x.is_simulated),
            created_at: x.created_at_ist || x.created_at || null,
          }))
        );
        setUnreadCount(Number(ins.unread_count || 0));
      }
    } catch {
      // ignore transient offline
    }
  }, []);

  const fetchConversations = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/ai/conversations?limit=25");
      setConversations(res?.conversations || res?.items || []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    setSttSupported(Boolean(getSpeechRecognitionCtor()));
    setTtsSupported(typeof window !== "undefined" && "speechSynthesis" in window);

    // Register Service Worker for Desktop/Push notifications (safe no-op if unavailable)
    if (typeof window !== "undefined" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
      const onSwMessage = (ev: MessageEvent) => {
        if (ev.data?.type === "ARTHADESK_NAVIGATE" && ev.data?.route) {
          router.push(String(ev.data.route));
        }
      };
      navigator.serviceWorker.addEventListener("message", onSwMessage);
      return () => navigator.serviceWorker.removeEventListener("message", onSwMessage);
    }
  }, [router]);

  useEffect(() => {
    fetchStatusAndInsights();
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      fetchStatusAndInsights();
    }, 30000);
    return () => clearInterval(id);
  }, [fetchStatusAndInsights]);

  useEffect(() => {
    if (panelSize !== "closed") {
      fetchConversations();
      fetchStatusAndInsights();
    }
  }, [panelSize, fetchConversations, fetchStatusAndInsights]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  // Listen for live proactive insights over existing shared WebSocket & global open requests
  useEffect(() => {
    const onProactive = (ev: Event) => {
      const detail = (ev as CustomEvent).detail as ProactiveInsightItem | undefined;
      if (!detail) return;
      setInsights((prev) => [detail, ...prev.filter((x) => x.id !== detail.id)].slice(0, 40));
      setUnreadCount((c) => c + 1);
      // Fire desktop notification for HIGH/CRITICAL if user granted permission
      if (
        typeof window !== "undefined" &&
        "Notification" in window &&
        Notification.permission === "granted" &&
        (detail.severity === "CRITICAL" || detail.severity === "HIGH")
      ) {
        try {
          const n = new Notification(`ArthaDesk AI · ${detail.severity}: ${detail.title}`, {
            body: detail.summary,
            tag: `arthadesk-insight-${detail.id}`,
          });
          n.onclick = () => {
            window.focus();
            if (detail.action_route) router.push(detail.action_route);
            n.close();
          };
        } catch {
          // fallback ignored
        }
      }
    };

    const onOpenAI = (ev: Event) => {
      const detail = (ev as CustomEvent).detail || {};
      setPanelSize((prev) => (prev === "closed" ? "compact" : prev));
      if (detail.tab === "insights") {
        setActiveTab("insights");
      } else {
        setActiveTab("chat");
      }
      if (detail.prompt) {
        setInput(String(detail.prompt));
      }
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPanelSize((prev) => (prev === "closed" ? "compact" : "closed"));
      }
    };

    window.addEventListener("arthadesk:proactive_insight", onProactive);
    window.addEventListener("arthadesk:open_ai", onOpenAI);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("arthadesk:proactive_insight", onProactive);
      window.removeEventListener("arthadesk:open_ai", onOpenAI);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [router]);

  const stopSpeaking = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingMsgId(null);
  }, []);

  const speakText = useCallback(
    (msgId: string, text: string) => {
      if (muted || !ttsSupported || typeof window === "undefined") return;
      window.speechSynthesis.cancel();
      const plain = text.replace(/\*\*/g, "").replace(/[#`_]/g, "").slice(0, 1200);
      const utter = new SpeechSynthesisUtterance(plain);
      utter.lang = voiceLang;
      utter.rate = speechRate;
      utter.onend = () => setSpeakingMsgId(null);
      utter.onerror = () => setSpeakingMsgId(null);
      setSpeakingMsgId(msgId);
      window.speechSynthesis.speak(utter);
    },
    [muted, ttsSupported, voiceLang, speechRate]
  );

  const toggleVoiceInput = () => {
    setVoiceNotice(null);
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceNotice("Browser Speech Recognition (STT) is not supported in this browser. Type your message below or use Chrome/Edge.");
      return;
    }
    try {
      const rec = new Ctor();
      rec.lang = voiceLang;
      rec.interimResults = true;
      rec.continuous = false;
      rec.onstart = () => {
        setListening(true);
        lastInputModeRef.current = "voice";
      };
      rec.onresult = (event: any) => {
        let transcript = "";
        for (let i = 0; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
        }
        setInput(transcript.trim());
      };
      rec.onerror = (event: any) => {
        setListening(false);
        const errCode = event?.error || "unknown";
        if (errCode === "not-allowed") {
          setVoiceNotice("Microphone permission was denied. Allow microphone access in browser settings or type your question.");
        } else {
          setVoiceNotice(`Voice capture stopped (${errCode}). You can edit or type your question below.`);
        }
      };
      rec.onend = () => {
        setListening(false);
      };
      recognitionRef.current = rec;
      rec.start();
    } catch {
      setListening(false);
      setVoiceNotice("Could not start microphone capture. Please type your question below.");
    }
  };

  const sendMessage = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text || sending) return;
    setErrorMsg(null);
    const inputMode = overrideText ? "text" : lastInputModeRef.current;
    lastInputModeRef.current = "text";

    const userItem: ChatMessageItem = {
      id: `u-${Date.now()}`,
      role: "user",
      content: text,
      input_mode: inputMode,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userItem]);
    if (!overrideText) setInput("");
    setSending(true);
    setActiveTab("chat");

    try {
      const res = await apiFetch("/api/v1/ai/chat", {
        method: "POST",
        body: JSON.stringify({
          message: text,
          conversation_id: conversationId,
          current_route: pathname,
          mode,
        }),
      });
      if (res?.conversation_id) setConversationId(res.conversation_id);
      const replyId = `a-${Date.now()}`;
      const rawNav = (res?.ui_actions || res?.navigation_actions || [])
        .filter((a: any) => a && (a.href || a.route))
        .map((a: any) => ({ route: a.href || a.route, label: a.label || a.href || a.route }));
      const rawPending: PendingConfirmation[] = res?.pending_confirmation
        ? [
            {
              tool: res.pending_confirmation.tool_name || res.pending_confirmation.tool,
              summary:
                res.pending_confirmation.preview?.summary ||
                res.pending_confirmation.summary ||
                "Confirm this read-only alert/plan change.",
              preview: res.pending_confirmation.preview,
              args: res.pending_confirmation.arguments || res.pending_confirmation.args || {},
            },
          ]
        : res?.pending_confirmations || [];
      const assistantItem: ChatMessageItem = {
        id: replyId,
        role: "assistant",
        content: res?.reply || "No response received.",
        provider: res?.provider_display || res?.provider_id || res?.provider,
        model: res?.model,
        provider_banner: res?.provider_display,
        fallback_used: res?.provider_id === "deterministic",
        latency_ms: res?.latency_ms,
        tools: res?.tool_calls || res?.tools || [],
        citations: res?.citations || [],
        navigation_actions: rawNav,
        pending_confirmations: rawPending,
        created_at: res?.generated_at || new Date().toISOString(),
      };
      setMessages((prev) => [...prev, assistantItem]);
      if ((autoSpeak || inputMode === "voice") && !muted) {
        speakText(replyId, assistantItem.content);
      }
      fetchConversations();
      fetchStatusAndInsights();
    } catch (e: any) {
      setErrorMsg(e?.message || "ArthaDesk AI request failed.");
    } finally {
      setSending(false);
    }
  };

  const confirmAction = async (msgId: string, idx: number, pc: PendingConfirmation) => {
    try {
      const res = await apiFetch("/api/v1/ai/confirm-action", {
        method: "POST",
        body: JSON.stringify({
          tool_name: pc.tool,
          arguments: pc.args || {},
          conversation_id: conversationId,
        }),
      });
      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== msgId) return m;
          const next = [...(m.pending_confirmations || [])];
          if (next[idx]) next[idx] = { ...next[idx], confirmed: true };
          return { ...m, pending_confirmations: next };
        })
      );
      setMessages((prev) => [
        ...prev,
        {
          id: `c-${Date.now()}`,
          role: "assistant",
          content: `Confirmed & executed **${pc.tool}**: ${res?.result?.summary || "Saved successfully."} (Read-only broker mode: no real Groww order was placed.)`,
          created_at: new Date().toISOString(),
        },
      ]);
      fetchStatusAndInsights();
    } catch (e: any) {
      setErrorMsg(e?.message || "Failed to confirm action.");
    }
  };

  const loadConversation = async (cid: number) => {
    try {
      const res = await apiFetch(`/api/v1/ai/conversations/${cid}/messages`);
      setConversationId(cid);
      setMessages(
        (res?.messages || []).map((m: any) => ({
          id: `db-${m.id}`,
          role: m.role === "user" ? "user" : "assistant",
          content: m.content,
          provider: m.provider,
          model: m.model,
          latency_ms: m.latency_ms,
          tools: m.tool_calls || [],
          citations: m.citations || [],
          navigation_actions: m.navigation_actions || [],
          created_at: m.created_at,
        }))
      );
      setActiveTab("chat");
    } catch (e: any) {
      setErrorMsg(e?.message || "Failed to load conversation.");
    }
  };

  const startNewChat = () => {
    stopSpeaking();
    setConversationId(null);
    setMessages([]);
    setErrorMsg(null);
    setActiveTab("chat");
  };

  const acknowledgeInsight = async (id: number) => {
    try {
      await apiFetch(`/api/v1/ai/proactive/insights/${id}/ack`, { method: "POST" });
      setInsights((prev) =>
        prev.map((x) => (x.id === id ? { ...x, is_read: true, is_acknowledged: true } : x))
      );
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch {
      // ignore
    }
  };

  const runProactiveNow = async () => {
    setScanningProactive(true);
    try {
      await apiFetch("/api/v1/ai/proactive/run-cycle", { method: "POST" });
      await fetchStatusAndInsights();
    } finally {
      setScanningProactive(false);
    }
  };

  const provObj = aiStatus?.provider;
  const provBannerObj = provObj?.banner;
  const providerBanner = provBannerObj
    ? `${provBannerObj.ai_provider} · ${provBannerObj.model} · ${provBannerObj.connection}`
    : "Checking AI provider...";
  const providerHealthy = Boolean(
    provObj && (provObj.connection_status === "CONNECTED" || provObj.connection_status === "LIVE")
  );

  const panelClass =
    panelSize === "fullscreen"
      ? "fixed inset-3 sm:inset-5 z-50"
      : panelSize === "expanded"
      ? "fixed right-3 bottom-3 top-14 z-50 w-[min(640px,calc(100vw-1.5rem))]"
      : "fixed right-3 bottom-3 sm:right-5 sm:bottom-5 z-50 w-[min(420px,calc(100vw-1.5rem))] h-[min(620px,calc(100vh-5rem))]";

  return (
    <>
      {/* Permanent Floating ArthaDesk AI Assistant Button */}
      {panelSize === "closed" && (
        <div className="fixed bottom-4 right-4 sm:bottom-6 sm:right-6 z-40 flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPanelSize("compact")}
            aria-label="Open ArthaDesk AI Assistant"
            data-testid="arthadesk-ai-launcher"
            className="group relative flex items-center gap-2.5 rounded-full border border-emerald-400/40 bg-gradient-to-br from-emerald-600 via-teal-600 to-sky-600 px-4 py-3 text-white shadow-xl shadow-emerald-950/50 transition-all duration-200 hover:scale-[1.03] hover:shadow-emerald-500/35 focus:outline-none focus:ring-2 focus:ring-emerald-400"
          >
            <span className="relative flex h-7 w-7 items-center justify-center rounded-full bg-white/15 backdrop-blur-sm">
              <Sparkles className="h-4 w-4 text-emerald-100 transition-transform group-hover:rotate-12" />
              <span className="absolute -inset-0.5 rounded-full border border-emerald-200/40 animate-ping opacity-25 pointer-events-none" />
            </span>
            <div className="text-left leading-tight hidden sm:block">
              <div className="text-xs font-bold tracking-tight">ArthaDesk AI</div>
              <div className="text-[10px] font-mono text-emerald-100/90 flex items-center gap-1">
                <span>{sttSupported ? "Voice + Chat" : "AI Assistant"}</span>
                {sttSupported && <Mic className="h-2.5 w-2.5 inline" />}
              </div>
            </div>
            {unreadCount > 0 && (
              <span
                data-testid="arthadesk-ai-unread-badge"
                className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[10px] font-bold text-white ring-2 ring-[#080b11]"
              >
                {unreadCount > 99 ? "99+" : unreadCount}
              </span>
            )}
          </button>
        </div>
      )}

      {/* Floating / Expanded / Fullscreen ArthaDesk AI Panel */}
      {panelSize !== "closed" && (
        <section
          role="dialog"
          aria-label="ArthaDesk AI Assistant"
          data-testid="arthadesk-ai-panel"
          className={`${panelClass} flex flex-col overflow-hidden rounded-2xl border border-slate-200 dark:border-slate-700/90 bg-white dark:bg-[#0b101b] text-slate-900 dark:text-slate-100 shadow-2xl shadow-black/60`}
        >
          {/* Header */}
          <div className="border-b border-slate-200 dark:border-slate-800 bg-gradient-to-r from-emerald-950/90 via-[#0d1525] to-sky-950/85 px-3.5 py-2.5 text-white">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-500 to-sky-500 shadow-inner">
                  <Sparkles className="h-4 w-4 text-white" />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="text-sm font-bold tracking-tight truncate">ArthaDesk AI</span>
                    <span className="rounded bg-sky-500/20 border border-sky-400/35 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-sky-200">
                      READ-ONLY
                    </span>
                  </div>
                  <div className="truncate font-mono text-[10px] text-slate-300" title={providerBanner}>
                    <span
                      className={`mr-1.5 inline-block h-1.5 w-1.5 rounded-full ${
                        providerHealthy ? "bg-emerald-400" : "bg-amber-400"
                      }`}
                    />
                    {providerBanner}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={startNewChat}
                  title="New conversation"
                  className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  <MessageSquarePlus className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setPanelSize(panelSize === "expanded" ? "compact" : "expanded")}
                  title={panelSize === "expanded" ? "Compact mode" : "Expand drawer"}
                  className="hidden sm:inline-flex rounded-lg p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  <PanelRightOpen className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setPanelSize(panelSize === "fullscreen" ? "compact" : "fullscreen")}
                  title={panelSize === "fullscreen" ? "Exit fullscreen" : "Fullscreen"}
                  className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  {panelSize === "fullscreen" ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    stopSpeaking();
                    setPanelSize("closed");
                  }}
                  aria-label="Minimize ArthaDesk AI"
                  className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* Sub-bar: Tabs + Page Context */}
            <div className="mt-2 flex flex-wrap items-center justify-between gap-1.5 text-[11px]">
              <div className="inline-flex rounded-lg bg-black/30 p-0.5">
                <button
                  type="button"
                  onClick={() => setActiveTab("chat")}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    activeTab === "chat" ? "bg-emerald-600 text-white" : "text-slate-300 hover:text-white"
                  }`}
                >
                  Chat
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("insights")}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                    activeTab === "insights" ? "bg-emerald-600 text-white" : "text-slate-300 hover:text-white"
                  }`}
                >
                  <Bell className="h-3 w-3" />
                  Insights
                  {unreadCount > 0 && (
                    <span className="rounded-full bg-rose-500 px-1.5 text-[9px] font-bold text-white">
                      {unreadCount}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setActiveTab("history");
                    fetchConversations();
                  }}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                    activeTab === "history" ? "bg-emerald-600 text-white" : "text-slate-300 hover:text-white"
                  }`}
                >
                  <History className="h-3 w-3" />
                  History
                </button>
              </div>

              <span className="font-mono text-[10px] text-slate-300 truncate max-w-[180px]" title={`Page: ${pathname}`}>
                Page: {currentSymbol ? `${currentSymbol} (${pathname})` : pathname}
              </span>
            </div>
          </div>

          {/* Body: CHAT TAB */}
          {activeTab === "chat" && (
            <>
              <div className="flex-1 overflow-y-auto px-3.5 py-3 space-y-3">
                {messages.length === 0 && (
                  <div className="space-y-3">
                    <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/8 p-3.5">
                      <div className="text-sm font-semibold text-slate-900 dark:text-white">
                        Hello. I&apos;m your ArthaDesk AI assistant.
                      </div>
                      <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                        Ask me anything about Indian equities, your real Groww holdings, stop-loss protection, ML/strategy governance, general finance concepts, or tell me to open any ArthaDesk screen.
                      </p>
                      <div className="mt-2 flex items-center gap-1.5 text-[10px] font-mono text-sky-600 dark:text-sky-300">
                        <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                        <span>Strict read-only Groww mode · Real order execution permanently disabled.</span>
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <div className="text-[10px] font-mono uppercase tracking-wider text-slate-500">
                        Quick Questions
                      </div>
                      <div className="grid grid-cols-1 gap-1.5">
                        {SUGGESTED_PROMPTS.map((p) => (
                          <button
                            key={p}
                            type="button"
                            onClick={() => sendMessage(p)}
                            className="flex items-center justify-between rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#111827] px-3 py-2 text-left text-xs text-slate-700 dark:text-slate-200 hover:border-emerald-500/50 hover:bg-emerald-500/10 transition"
                          >
                            <span className="pr-2">{p}</span>
                            <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}
                  >
                    <div
                      className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 ${
                        m.role === "user"
                          ? "bg-emerald-600 text-white"
                          : "border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#111827] text-slate-800 dark:text-slate-100"
                      }`}
                    >
                      {m.role === "user" ? (
                        <div className="text-[13px] whitespace-pre-wrap break-words">{m.content}</div>
                      ) : (
                        <div className="space-y-2.5">
                          {renderFormattedText(m.content)}

                          {/* Clickable Navigation Actions */}
                          {m.navigation_actions && m.navigation_actions.length > 0 && (
                            <div className="flex flex-wrap gap-1.5 pt-1">
                              {m.navigation_actions.map((nav, idx) => (
                                <button
                                  key={`${nav.route}-${idx}`}
                                  type="button"
                                  onClick={() => router.push(nav.route)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/25"
                                >
                                  <ExternalLink className="h-3 w-3" />
                                  Open {nav.label || nav.route}
                                </button>
                              ))}
                            </div>
                          )}

                          {/* Class C Confirmation Preview Cards */}
                          {m.pending_confirmations && m.pending_confirmations.length > 0 && (
                            <div className="space-y-2 pt-1">
                              {m.pending_confirmations.map((pc, idx) => (
                                <div
                                  key={`${pc.tool}-${idx}`}
                                  className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs space-y-1.5"
                                >
                                  <div className="flex items-center justify-between gap-2">
                                    <span className="font-mono text-[10px] font-bold uppercase text-amber-400">
                                      Confirmation Required · {pc.tool}
                                    </span>
                                    {pc.confirmed && (
                                      <span className="inline-flex items-center gap-1 text-[10px] font-mono text-emerald-400">
                                        <CheckCircle2 className="h-3 w-3" /> Saved
                                      </span>
                                    )}
                                  </div>
                                  <div className="text-slate-200">{pc.summary}</div>
                                  {!pc.confirmed && (
                                    <div className="flex items-center gap-2 pt-1">
                                      <button
                                        type="button"
                                        onClick={() => confirmAction(m.id, idx, pc)}
                                        className="rounded-lg bg-emerald-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                                      >
                                        Confirm &amp; Save
                                      </button>
                                    </div>
                                  )}
                                </div>
                              ))}
                            </div>
                          )}

                          {/* Tool Activity + Metadata + TTS Controls */}
                          <div className="flex flex-wrap items-center justify-between gap-1.5 border-t border-slate-200 dark:border-slate-800/80 pt-1.5 text-[10px] font-mono text-slate-500">
                            <div className="flex flex-wrap items-center gap-1">
                              {m.tools && m.tools.length > 0 && (
                                <span className="inline-flex items-center gap-1 rounded bg-slate-200/80 dark:bg-slate-800 px-1.5 py-0.5 text-slate-600 dark:text-slate-300">
                                  <Wrench className="h-2.5 w-2.5" />
                                  {m.tools.map((t) => t.tool).join(", ")}
                                </span>
                              )}
                              {m.provider && (
                                <span>
                                  {m.provider}
                                  {m.model ? `/${m.model}` : ""}
                                  {m.latency_ms ? ` · ${m.latency_ms}ms` : ""}
                                </span>
                              )}
                            </div>

                            {ttsSupported && (
                              <button
                                type="button"
                                onClick={() =>
                                  speakingMsgId === m.id ? stopSpeaking() : speakText(m.id, m.content)
                                }
                                title={speakingMsgId === m.id ? "Stop speaking" : "Read aloud"}
                                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                              >
                                {speakingMsgId === m.id ? (
                                  <>
                                    <Square className="h-2.5 w-2.5 text-rose-400" /> Stop
                                  </>
                                ) : (
                                  <>
                                    <Volume2 className="h-3 w-3" /> Speak
                                  </>
                                )}
                              </button>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                ))}

                {sending && (
                  <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-[#111827] px-3 py-2 text-xs text-slate-300 w-fit">
                    <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
                    <span>ArthaDesk AI is checking verified tools &amp; composing answer...</span>
                  </div>
                )}

                {errorMsg && (
                  <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-300">
                    {errorMsg}
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Voice & Input Composer */}
              <div className="border-t border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0e1422] p-2.5 space-y-2">
                {voiceNotice && (
                  <div className="flex items-center justify-between gap-2 rounded-lg border border-amber-500/35 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-300">
                    <span>{voiceNotice}</span>
                    <button type="button" onClick={() => setVoiceNotice(null)}>
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}

                {listening && (
                  <div className="flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-xs text-emerald-300">
                    <div className="flex items-center gap-2">
                      <span className="flex items-end gap-0.5 h-3.5">
                        <span className="w-1 h-2 bg-emerald-400 rounded-full animate-bounce" />
                        <span className="w-1 h-3.5 bg-emerald-300 rounded-full animate-bounce [animation-delay:120ms]" />
                        <span className="w-1 h-2.5 bg-teal-400 rounded-full animate-bounce [animation-delay:240ms]" />
                      </span>
                      <span className="font-mono text-[11px]">Listening ({voiceLang})... speak now</span>
                    </div>
                    <button
                      type="button"
                      onClick={toggleVoiceInput}
                      className="rounded bg-rose-600 px-2 py-0.5 text-[10px] font-semibold text-white"
                    >
                      Stop
                    </button>
                  </div>
                )}

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    sendMessage();
                  }}
                  className="flex items-center gap-1.5"
                >
                  <button
                    type="button"
                    onClick={toggleVoiceInput}
                    aria-label={listening ? "Stop voice input" : "Start voice input"}
                    title={sttSupported ? "Click to speak (explicit mic start)" : "Voice STT unavailable in this browser"}
                    className={`shrink-0 rounded-xl border p-2.5 transition ${
                      listening
                        ? "border-rose-500 bg-rose-600 text-white animate-pulse"
                        : sttSupported
                        ? "border-slate-300 dark:border-slate-700 bg-white dark:bg-[#131b2c] text-emerald-500 hover:border-emerald-500"
                        : "border-slate-300 dark:border-slate-800 bg-slate-100 dark:bg-slate-900 text-slate-500"
                    }`}
                  >
                    {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                  </button>

                  <input
                    type="text"
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    placeholder="Ask anything about NSE, portfolio, or ArthaDesk..."
                    aria-label="Ask ArthaDesk AI"
                    className="flex-1 min-w-0 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#131b2c] px-3 py-2 text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
                  />

                  <button
                    type="submit"
                    disabled={sending || !input.trim()}
                    aria-label="Send message"
                    className="shrink-0 rounded-xl bg-emerald-600 p-2.5 text-white hover:bg-emerald-500 disabled:opacity-45 transition"
                  >
                    <Send className="h-4 w-4" />
                  </button>
                </form>

                {/* Voice Controls Strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-500">
                  <div className="flex items-center gap-2">
                    <select
                      aria-label="Voice language"
                      value={voiceLang}
                      onChange={(e) => setVoiceLang(e.target.value as any)}
                      className="rounded border border-slate-300 dark:border-slate-800 bg-white dark:bg-[#111827] px-1.5 py-0.5 text-[10px]"
                    >
                      <option value="en-IN">en-IN</option>
                      <option value="en-US">en-US</option>
                      <option value="hi-IN">hi-IN</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => {
                        if (!muted) stopSpeaking();
                        setMuted((m) => !m);
                      }}
                      className="inline-flex items-center gap-1 hover:text-slate-200"
                      title={muted ? "Unmute voice output" : "Mute voice output"}
                    >
                      {muted ? <VolumeX className="h-3 w-3 text-rose-400" /> : <Volume2 className="h-3 w-3" />}
                      {muted ? "Muted" : "TTS Ready"}
                    </button>
                    <label className="inline-flex items-center gap-1 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoSpeak}
                        onChange={(e) => setAutoSpeak(e.target.checked)}
                        className="accent-emerald-500"
                      />
                      Auto-read
                    </label>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span>Speed:</span>
                    {[0.9, 1.0, 1.25].map((r) => (
                      <button
                        key={r}
                        type="button"
                        onClick={() => setSpeechRate(r)}
                        className={`rounded px-1 ${
                          speechRate === r ? "bg-emerald-600 text-white" : "hover:text-slate-200"
                        }`}
                      >
                        {r}x
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}

          {/* Body: PROACTIVE INSIGHTS TAB */}
          {activeTab === "insights" && (
            <div className="flex-1 overflow-y-auto p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold">Proactive Market &amp; Portfolio Insights</div>
                  <div className="text-[10px] text-slate-500">
                    Continuous monitor runs while ArthaDesk backend is active (pauses if local PC sleeps).
                  </div>
                </div>
                <button
                  type="button"
                  disabled={scanningProactive}
                  onClick={runProactiveNow}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-400 hover:bg-emerald-500/25 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3 w-3 ${scanningProactive ? "animate-spin" : ""}`} />
                  Scan Now
                </button>
              </div>

              {insights.length === 0 ? (
                <div className="rounded-xl border border-slate-800 p-6 text-center text-xs text-slate-400">
                  No proactive insights yet. Click &quot;Scan Now&quot; to inspect portfolio concentration, protection plans, ML drift, and Groww token health.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {insights.map((ins) => (
                    <div
                      key={ins.id}
                      className={`rounded-xl border p-3 space-y-2 ${severityClasses(ins.severity)}`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="space-y-0.5">
                          <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                            <span className="font-bold">{ins.severity}</span>
                            <span>· {ins.category}</span>
                            {ins.symbol && <span className="font-bold">· {ins.symbol}</span>}
                            {ins.is_simulated && (
                              <span className="rounded bg-violet-500/25 px-1.5 py-0.5 text-violet-200">
                                SIMULATED TEST
                              </span>
                            )}
                          </div>
                          <div className="text-xs font-semibold text-white">{ins.title}</div>
                        </div>
                        {!ins.is_acknowledged && (
                          <button
                            type="button"
                            onClick={() => acknowledgeInsight(ins.id)}
                            title="Acknowledge"
                            className="rounded-lg border border-white/15 p-1 text-slate-200 hover:bg-white/10"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>

                      <p className="text-xs text-slate-200/90 leading-relaxed">{ins.summary}</p>

                      {ins.recommended_action && (
                        <div className="flex items-center gap-1.5 text-[11px] text-slate-300">
                          <AlertTriangle className="h-3 w-3 shrink-0" />
                          <span>{ins.recommended_action}</span>
                        </div>
                      )}

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        <div className="flex flex-wrap gap-1.5">
                          {ins.action_route && (
                            <button
                              type="button"
                              onClick={() => router.push(ins.action_route!)}
                              className="inline-flex items-center gap-1 rounded-lg bg-white/10 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-white/20"
                            >
                              <ExternalLink className="h-3 w-3" />
                              Open {ins.action_route}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              sendMessage(
                                `Explain this proactive alert and what I should check next: ${ins.title} — ${ins.summary}`
                              )
                            }
                            className="inline-flex items-center gap-1 rounded-lg border border-white/20 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-white/10"
                          >
                            Explain Alert
                          </button>
                        </div>
                        <span className="font-mono text-[10px] opacity-75">
                          {ins.created_at ? formatIST(ins.created_at) : ""}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Body: HISTORY TAB */}
          {activeTab === "history" && (
            <div className="flex-1 overflow-y-auto p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">Saved Conversations</span>
                <button
                  type="button"
                  onClick={startNewChat}
                  className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                >
                  + New Chat
                </button>
              </div>
              {conversations.length === 0 ? (
                <div className="rounded-xl border border-slate-800 p-6 text-center text-xs text-slate-400">
                  No saved conversations yet. Start chatting to persist your research history.
                </div>
              ) : (
                conversations.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => loadConversation(c.id)}
                    className={`w-full rounded-xl border p-3 text-left transition ${
                      conversationId === c.id
                        ? "border-emerald-500/50 bg-emerald-500/10"
                        : "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#111827] hover:border-slate-600"
                    }`}
                  >
                    <div className="text-xs font-semibold truncate">{c.title}</div>
                    <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-500">
                      <span>{c.active_route || "/dashboard"}</span>
                      <span>{c.updated_at ? formatIST(c.updated_at) : ""}</span>
                    </div>
                  </button>
                ))
              )}
            </div>
          )}
        </section>
      )}
    </>
  );
}
