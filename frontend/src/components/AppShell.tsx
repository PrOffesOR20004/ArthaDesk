"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Brain,
  Briefcase,
  CalendarClock,
  CandlestickChart as CandleIcon,
  CheckCircle2,
  Compass,
  Crosshair,
  Database,
  Filter,
  FlaskConical,
  Gauge,
  History,
  Layers,
  LayoutDashboard,
  LineChart,
  Menu,
  Moon,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  TrendingDown,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react";
import { apiFetch, formatIST } from "@/lib/api";
import { DataMode, DataModeProvider, useDataMode } from "@/lib/dataMode";
import { DataSourceBadge } from "@/components/ui";
import { ArthaDeskAI } from "@/components/ArthaDeskAI";

interface NavItem {
  href: string;
  label: string;
  icon: React.ReactNode;
}

const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "HOME",
    items: [
      { href: "/dashboard", label: "My Dashboard", icon: <LayoutDashboard className="h-4 w-4" /> },
    ],
  },
  {
    title: "MARKETS",
    items: [
      { href: "/market-overview", label: "Market Overview", icon: <BarChart3 className="h-4 w-4" /> },
      { href: "/scanner", label: "Full Market Scanner", icon: <Layers className="h-4 w-4" /> },
      { href: "/sectors", label: "Sector Rotation", icon: <Compass className="h-4 w-4" /> },
      { href: "/pre-market", label: "Pre-Market / Session", icon: <Sun className="h-4 w-4" /> },
      { href: "/screener", label: "Stock Screener", icon: <Filter className="h-4 w-4" /> },
    ],
  },
  {
    title: "TRADING",
    items: [
      { href: "/intraday", label: "Intraday Command Centre", icon: <Crosshair className="h-4 w-4" /> },
      { href: "/market-open", label: "Market Open & Candle Lab", icon: <CandleIcon className="h-4 w-4" /> },
      { href: "/desk", label: "Intraday Risk Desk", icon: <TrendingUp className="h-4 w-4" /> },
      { href: "/buy-opportunities", label: "Buy Opportunities", icon: <TrendingUp className="h-4 w-4" /> },
      { href: "/sell-opportunities", label: "Sell / Exit & Short", icon: <TrendingDown className="h-4 w-4" /> },
      { href: "/position-protection", label: "My Actual Positions", icon: <ShieldCheck className="h-4 w-4" /> },
      { href: "/portfolio", label: "Portfolio", icon: <Briefcase className="h-4 w-4" /> },
      { href: "/paper-trading", label: "Paper Trading", icon: <Wallet className="h-4 w-4" /> },
      { href: "/journal", label: "Trade Journal", icon: <BookOpen className="h-4 w-4" /> },
      { href: "/alerts", label: "Alerts & Watchlists", icon: <Bell className="h-4 w-4" /> },
    ],
  },
  {
    title: "RESEARCH",
    items: [
      { href: "/stock", label: "Individual Stock Analysis", icon: <LineChart className="h-4 w-4" /> },
      { href: "/strategy-lab", label: "Strategy Lab", icon: <FlaskConical className="h-4 w-4" /> },
      { href: "/ml-lab", label: "ML Model Laboratory", icon: <Brain className="h-4 w-4" /> },
      { href: "/backtesting", label: "Backtesting", icon: <FlaskConical className="h-4 w-4" /> },
      { href: "/replay", label: "Market Replay", icon: <History className="h-4 w-4" /> },
      { href: "/testing-lab", label: "Testing & Replay Lab", icon: <FlaskConical className="h-4 w-4" /> },
      { href: "/orb", label: "ORB Strategy (15m)", icon: <CandleIcon className="h-4 w-4" /> },
      { href: "/regime", label: "Regime & Decisions", icon: <Activity className="h-4 w-4" /> },
      { href: "/daily-plan", label: "Daily Plan", icon: <CalendarClock className="h-4 w-4" /> },
    ],
  },
  {
    title: "SYSTEM",
    items: [
      { href: "/system-health", label: "System Health", icon: <Activity className="h-4 w-4" /> },
      { href: "/groww-connection", label: "Groww Connection", icon: <Database className="h-4 w-4" /> },
      { href: "/data-accuracy", label: "Data Health", icon: <CheckCircle2 className="h-4 w-4" /> },
      { href: "/daily-ops", label: "Daily Ops", icon: <Gauge className="h-4 w-4" /> },
      { href: "/settings", label: "Settings", icon: <Settings className="h-4 w-4" /> },
    ],
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <DataModeProvider>
      <AppShellInner>{children}</AppShellInner>
    </DataModeProvider>
  );
}

const MODE_OPTIONS: { id: DataMode; label: string }[] = [
  { id: "GROWW_LIVE", label: "GROWW LIVE" },
  { id: "DEMO_FEED", label: "DEMO FEED" },
  { id: "HISTORICAL", label: "HISTORICAL" },
  { id: "SIMULATION", label: "SIMULATION" },
];

const ISTClock = React.memo(function ISTClock() {
  const [istClock, setIstClock] = useState<string>("");

  useEffect(() => {
    const formatNow = () =>
      new Date().toLocaleTimeString("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }) + " IST";

    const updateClock = () => {
      const next = formatNow();
      setIstClock((prev) => (prev === next ? prev : next));
    };

    updateClock();
    const timer = setInterval(updateClock, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <span
      data-testid="ist-clock"
      className="hidden xl:inline-flex items-center rounded-md border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-[#111724] px-2.5 py-1 font-mono text-[11px] tabular-nums text-slate-600 dark:text-slate-300"
    >
      {istClock || "—"}
    </span>
  );
});

function AppShellInner({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { mode, modeInfo, pollerStatus, setMode, syncing, syncDemoWatchlist } = useDataMode();
  const [dark, setDark] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<any>(null);
  const [growwStatus, setGrowwStatus] = useState<string>("DISCONNECTED");
  const [unreadAlerts, setUnreadAlerts] = useState<number>(0);

  // Global symbol search
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<any[]>([]);
  const [searchFocused, setSearchFocused] = useState(false);

  useEffect(() => {
    let active = true;
    const poll = async () => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      try {
        const [h, g, a] = await Promise.all([
          apiFetch("/api/v1/health"),
          apiFetch("/api/v1/groww/status"),
          apiFetch("/api/v1/workspace/alerts"),
        ]);
        if (!active) return;
        setHealth(h);
        setGrowwStatus(g.status || "DISCONNECTED");
        setUnreadAlerts(a.unacknowledged_count || 0);
      } catch {
        // Backend offline handled gracefully
      }
    };
    poll();
    const id = setInterval(poll, 30000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    if (!query.trim()) {
      setResults([]);
      return;
    }
    const t = setTimeout(async () => {
      try {
        const res = await apiFetch<any>(`/api/v1/scanner/universe?q=${encodeURIComponent(query)}&limit=8`);
        setResults(res?.items || []);
      } catch {
        setResults([]);
      }
    }, 180);
    return () => clearTimeout(t);
  }, [query]);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
  };

  // Use single authoritative Asia/Kolkata exchange-session status from pollerStatus or health
  const authMarketPhase = pollerStatus?.market_phase || health?.market_phase;
  const phase = authMarketPhase?.phase || "CHECKING";
  const phaseDisplay = authMarketPhase?.display_label || phase.replace(/_/g, " ");
  const phaseColor =
    phase === "LIVE_SESSION" || phase === "SPECIAL_SESSION"
      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/35"
      : phase === "OPENING_RANGE_OBSERVATION" || phase === "PRE_OPEN"
      ? "bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/35"
      : "bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/35";

  const growwColor =
    growwStatus === "CONNECTED"
      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/35"
      : growwStatus === "ERROR" || growwStatus === "EXPIRED"
      ? "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/35"
      : "bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/35";

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800/80 px-4 py-3.5">
        <Link href="/" className="flex items-center gap-2.5" onClick={() => setMobileOpen(false)}>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-emerald-500 to-sky-600 text-white font-mono font-bold text-sm shadow-md shadow-emerald-500/20">
            AD
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-slate-900 dark:text-slate-100 leading-none">
              ArthaDesk
            </div>
            <div className="mt-0.5 text-[10px] font-mono uppercase tracking-widest text-slate-500">
              NSE · Quant Personal
            </div>
          </div>
        </Link>
        <button
          type="button"
          className="lg:hidden rounded p-1 text-slate-400 hover:text-slate-200"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2.5 py-2 space-y-3">
        {NAV_GROUPS.map((group) => (
          <div key={group.title}>
            <div className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
              {group.title}
            </div>
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const isActive =
                  item.href === "/dashboard"
                    ? pathname === "/" || pathname === "/dashboard"
                    : pathname === item.href ||
                      (item.href === "/stock" && pathname.startsWith("/stock"));
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors ${
                        isActive
                          ? "bg-emerald-500/12 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300 border border-emerald-500/25"
                          : "text-slate-700 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/60 hover:text-slate-900 dark:hover:text-slate-100 border border-transparent"
                      }`}
                    >
                      {item.icon}
                      <span className="truncate">{item.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-slate-200 dark:border-slate-800/80 p-3">
        <div className="flex items-center gap-2 rounded-lg border border-sky-500/25 bg-sky-500/10 px-2.5 py-2 text-[10px] text-sky-600 dark:text-sky-300">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          <div>
            <div className="font-mono font-bold">READ-ONLY BROKER CONNECTION</div>
            <div className="opacity-80">REAL ORDER EXECUTION DISABLED</div>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen w-full max-w-full overflow-x-hidden bg-slate-50 dark:bg-[#080b11] text-slate-900 dark:text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-60 shrink-0 border-r border-slate-200 dark:border-slate-800/90 bg-white dark:bg-[#0c1018] sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 w-64 bg-white dark:bg-[#0c1018] h-full shadow-2xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Market-Status Strip */}
        <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800/90 bg-white/90 dark:bg-[#0c1018]/90 backdrop-blur px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              className="lg:hidden rounded-lg border border-slate-300 dark:border-slate-700 p-1.5"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>

            {/* Global Symbol Search */}
            <div className="relative w-52 sm:w-72">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onFocus={() => setSearchFocused(true)}
                onBlur={() => setTimeout(() => setSearchFocused(false), 200)}
                placeholder="Search NSE symbol..."
                aria-label="Search NSE symbol"
                className="w-full rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-[#111724] pl-8 pr-3 py-1.5 text-xs placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
              />
              {searchFocused && results.length > 0 && (
                <div className="absolute left-0 right-0 top-full mt-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#10151f] shadow-xl overflow-hidden z-50">
                  {results.map((r) => (
                    <button
                      key={`${r.exchange}-${r.symbol}`}
                      type="button"
                      onMouseDown={() => {
                        setQuery("");
                        router.push(`/stock/${encodeURIComponent(r.symbol)}`);
                      }}
                      className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-slate-100 dark:hover:bg-slate-800/80"
                    >
                      <div>
                        <span className="font-mono font-bold text-slate-900 dark:text-slate-100">
                          {r.symbol}
                        </span>
                        <span className="ml-2 text-slate-500 truncate">{r.company_name}</span>
                      </div>
                      <span className="font-mono text-[10px] text-slate-400">{r.sector || r.exchange}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap max-w-full">
            {/* Global 4-Mode Data Provider Selector */}
            <div
              className="inline-flex flex-wrap items-center rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-[#111724] p-0.5 max-w-full"
              role="group"
              aria-label="Active data mode selector"
            >
              {MODE_OPTIONS.map((opt) => {
                const active = mode === opt.id;
                const activeCls =
                  opt.id === "GROWW_LIVE"
                    ? "bg-emerald-600 text-white"
                    : opt.id === "DEMO_FEED"
                    ? "bg-sky-600 text-white"
                    : opt.id === "HISTORICAL"
                    ? "bg-violet-600 text-white"
                    : "bg-amber-600 text-white";
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setMode(opt.id)}
                    className={`rounded-md px-1.5 sm:px-2 py-1 font-mono text-[9px] sm:text-[10px] font-semibold transition ${
                      active
                        ? activeCls
                        : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <ISTClock />

            <span className={`inline-flex items-center rounded-md border px-2 py-1 font-mono text-[10px] font-semibold uppercase ${phaseColor}`}>
              NSE: {phaseDisplay}
            </span>

            <Link
              href="/groww-connection"
              className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 font-mono text-[10px] font-semibold uppercase transition hover:opacity-85 ${growwColor}`}
            >
              <span className="h-1.5 w-1.5 rounded-full bg-current" />
              GROWW: {growwStatus}
            </Link>

            <Link
              href="/alerts"
              className="relative rounded-lg border border-slate-300 dark:border-slate-800 p-1.5 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
              aria-label="Alerts Centre"
            >
              <Bell className="h-4 w-4" />
              {unreadAlerts > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-rose-500 text-[9px] font-bold text-white">
                  {unreadAlerts}
                </span>
              )}
            </Link>

            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-lg border border-slate-300 dark:border-slate-800 p-1.5 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
              aria-label="Toggle color theme"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        {/* Active Data Mode Transparency Strip */}
        <div className="border-b border-slate-200 dark:border-slate-800/80 bg-slate-100/80 dark:bg-[#0a0e16] px-4 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <DataSourceBadge classification={modeInfo?.badge || mode} />
            <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">
              {modeInfo?.provider_name || "Groww Official Trading API"}
            </span>
            <span className="text-slate-500 dark:text-slate-400 hidden md:inline truncate max-w-2xl">
              {mode === "DEMO_FEED"
                ? "HTTP-polled DEMO feed (Yahoo SLN2310: BSE .BO 15m delayed; NSE .NS listed real-time, not tick-by-tick · live orders blocked)"
                : mode === "SIMULATION"
                ? "Deterministic synthetic test fixtures · Not real market data"
                : mode === "HISTORICAL"
                ? "Archived PostgreSQL historical candles · Replay & backtesting only"
                : growwStatus === "CONNECTED"
                ? "Exclusive Groww Live Source (Zero Yahoo Fallback · Read-Only · LIVE_ORDER_EXECUTION_ENABLED=false)"
                : "Official Groww Trading API (Authenticate on Groww Connection · Read-Only Broker)"}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-slate-500">
            {mode === "DEMO_FEED" && pollerStatus && (
              <>
                <span className="rounded border border-slate-300 dark:border-slate-700 px-1.5 py-0.5 text-slate-700 dark:text-slate-300">
                  Feed: {(pollerStatus.observation_status || pollerStatus.feed_status).replace(/_/g, " ")}
                </span>
                <span className="hidden sm:inline">
                  Auto: {pollerStatus.enabled ? `ON (${pollerStatus.interval_seconds}s)` : "OFF"}
                </span>
                {typeof pollerStatus.next_refresh_countdown_sec === "number" && (
                  <span className="hidden md:inline">Next: {pollerStatus.next_refresh_countdown_sec}s</span>
                )}
                <Link href="/groww-connection" className="text-sky-500 hover:underline">
                  Feed Monitor
                </Link>
              </>
            )}
            {modeInfo?.last_updated_at && <span>Updated: {formatIST(modeInfo.last_updated_at)}</span>}
            {mode === "DEMO_FEED" && (
              <button
                type="button"
                disabled={syncing}
                onClick={() => syncDemoWatchlist({ useStage1: false, intervals: ["5m", "1d"] })}
                className="rounded border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 font-semibold text-sky-700 dark:text-sky-300 hover:bg-sky-500/25 disabled:opacity-50"
              >
                {syncing ? "Syncing Demo..." : "Sync Demo Feed"}
              </button>
            )}
          </div>
        </div>

        <main className="flex-1 p-4 sm:p-6 max-w-[1600px] w-full mx-auto min-w-0 overflow-x-hidden">{children}</main>
      </div>

      {/* Permanent Floating ArthaDesk AI Assistant across all pages */}
      <ArthaDeskAI />
    </div>
  );
}
