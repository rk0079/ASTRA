# ASTRA Phase 2 Architecture Assessment

## Existing architecture

This section records the repository state before Phase 2 implementation.

- **Frontend:** React 19, TypeScript, Vite, and React Router. `src/App.tsx` owns the shell and all 26 routes; the dashboard and Settings are implemented, while most Phase 2 routes are roadmap placeholders. Styling is a dark responsive terminal in `styles.css` and `mobile.css`.
- **Identity and preferences:** `src/lib/supabase.ts` creates a browser Supabase client from the public URL and publishable key. Settings supports email/password sign-in and sign-out. No screen currently reads or writes `user_preferences`.
- **API:** FastAPI exposes health, system-status, and market-overview endpoints. Market overview deliberately returns null index prices until a licensed adapter is implemented. Backend settings can read a service-role key, but none is configured, so the backend must not write to Supabase with elevated credentials.
- **Database:** Local migrations define `users`, `user_preferences`, `data_source_registry`, and `audit_logs`, with user-scoped RLS. The separate updated-at migration adds triggers to the three mutable tables. No instruments, candles, signals, strategy, or paper-trading tables exist.
- **Dependencies and checks:** Python uses FastAPI, Pydantic, dotenv, and optional pytest/httpx. The frontend has a production build script but no frontend test runner. Seven backend unit/contract tests exist. No licensed market-data provider or provider credential is configured.

## Gaps for this phase

At audit time there was no provider interface, instrument importer, candle normalization/quality checks, indicator or strategy engine, deterministic risk gate, chart, or scanner. Existing navigation was ready to host these features, but market data and account preferences were not connected to the screens.

## Implementation boundary

Implement the provider and quantitative layers as pure Python modules behind FastAPI. Ship a deterministic mock adapter whose quotes, candles, signals, and charts are visibly marked **SIMULATED**; keep NIFTY/SENSEX real-price cards unavailable until licensed data is configured. Let users import instrument masters with source/date provenance. Persist small user-owned watchlist and configuration values through the existing `user_preferences` RLS policies when signed in, with a local-only fallback. Keep candles and calculations server-side. Preserve live execution as disabled and let deterministic risk checks veto all paper-trade eligibility when session or data validation is unknown. No production migration is needed for this initial stage.

## Phase 2 delivery state

- Implemented the provider boundary and simulated adapter, OHLCV validation/freshness checks, all requested indicators, six strategy rules, deterministic risk sizing/vetoes, a scanner API, and candle/chart endpoints.
- Replaced the dashboard landing view and Phase 2 route placeholders with scanner, chart, signal, strategy, watchlist-import, risk, monitoring, and paper-portfolio workspaces.
- Connected the watchlist to the existing authenticated `user_preferences` policy with a browser-local fallback. Strategy display toggles remain device-local.
- Added a provider-neutral AI analysis contract that refuses simulated or invalid input. No model provider is configured.
- Confirmed the live ASTRA project remains healthy and has the existing `user_preferences` table with RLS enabled, authenticated CRUD grants, and own-user policies. No database objects or migrations were changed.
- Added 31 backend tests. The frontend has no unit-test runner; TypeScript production build and Python compilation pass.
