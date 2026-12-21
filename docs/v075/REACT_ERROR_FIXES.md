# ArthaDesk v0.7.5 — React Crash Fixes (`Maximum update depth exceeded`)

- **Status:** **Implemented · Tested (Vitest 3/3) · Verified live (Browser CDP 5/5 routes, 0 console/page errors)**

## Fixes Implemented
1. **`frontend/src/lib/dataMode.tsx`:**
   - Introduced `LiveTickStore` (external mutable store using React 19 `useSyncExternalStore`) with `200ms` coalesced batching and strict per-symbol equality checking (`ltp`, `provider_timestamp`, `exchange`, `stale`).
   - Added `useLiveTicks()` and per-symbol `useSymbolTick(symbol)` so high-frequency `GROWW_WS_TICK` bursts NEVER mutate `DataModeProvider` root React state or re-render `AppShell`, navigation, or unrelated pages.
   - Wrapped `DataModeContext.Provider value` in `useMemo(...)`.
   - Stabilized WebSocket lifecycle (`useEffect(..., [tickStore])`) using refs (`refreshModeRef`, `refreshPollerStatusRef`, `activeSocketRef`), preventing duplicate sockets, enforcing bounded exponential backoff (`2s -> 4s -> 8s -> 16s -> 30s`), ignoring malformed/NaN frames, and nulling handlers + closing sockets cleanly on unmount.
2. **`frontend/src/components/AppShell.tsx`:**
   - Extracted `<ISTClock />` into a `React.memo` leaf component with its own isolated `useState` + `setInterval(..., 1000)` + `clearInterval` cleanup. Clock ticks now update ONLY the clock `<span>` — zero re-renders of `AppShellInner` or `{children}`.
3. **`frontend/src/components/CandlestickChart.tsx` & `PersonalDashboard.tsx` & `stock/[symbol]/page.tsx`:**
   - Replaced object-reference `levels` dependency in `CandlestickChart` with primitive serialized `levelsKey` + `levelsRef`, and guarded `setCrosshairBar` against identical bar updates.
   - Migrated `PersonalDashboard` to `useLiveTicks()` + memoized `chartLevels`, and `stock/[symbol]/page.tsx` to `useSymbolTick(symbol)`.
4. **`frontend/src/app/desk/page.tsx`:**
   - Added `tradePlanFormRef` so clicking `Load Plan` smoothly scrolls the trade form into view and populates inputs.

## Automated Regression Verification (`frontend/src/__tests__/react_stability.test.tsx`)
- `LiveTickStore` ignores invalid/identical ticks and coalesces 100 rapid ticks into 1 flush: **PASS**
- `DataModeProvider + AppShell` survive 200 rapid WS ticks + malformed JSON + 60s fake-timer clock advance + WS disconnect/reconnect backoff with 0 duplicate sockets, 0 child render storms, and 0 `Maximum update depth` errors: **PASS**
- `Desk Load Plan` populates form fields (`BELRISE`, `185.5`) and invokes `scrollIntoView`: **PASS**
