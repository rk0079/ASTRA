# ASTRA

ASTRA is an Indian-equity research workspace with a React/Vite dashboard and a Python/FastAPI market-data and quantitative engine. It includes synthetic demo data, an optional personal Upstox adapter, data-quality checks, technical indicators, rule-based strategies, risk gates, a scanner, charts, and user watchlists.

## Decision-first experience

The home page centers on Upstox stock search, investment timeframe, a typed ASTRA assessment, market overview, watchlist, recent searches, and an expandable evidence view. Advanced research workspaces remain available from the collapsed sidebar group. `POST /api/v1/decision/analyze` returns the central decision contract documented in [decision methodology](outputs/decision-methodology.md).

The combined 0–100 score, buy/sell verdict, targets, and forecast probabilities remain unavailable until required inputs and out-of-sample validation exist. ASTRA retrieves Upstox financial fundamentals plus market-wide FII/DII cash flows and, when available, the selected stock's monthly option-chain open interest. The current feed still does not provide every audit, governance, pledge, business-quality, delivery, sector/macro, or stock-specific institutional-flow item in ASTRA's checklist. The interface shows the evidence it did retrieve and returns `INSUFFICIENT DATA` rather than fabricating a recommendation.

## Data and execution state

- Without Upstox configuration, the provider is **SIMULATED**. It generates synthetic candles for fictional `DEMO-*` instruments. Its values are not exchange prices.
- When Upstox is configured, ASTRA loads candle history through its API and receives live updates through the Upstox V3 WebSocket feed. The backend checks the Supabase access token and allowlists one Supabase user ID before returning market data.
- Upstox API data is restricted to the account owner's private use. Do not expose it to other ASTRA users or redistribute it. Live order execution remains disabled. No NSE/BSE website scraping is used.
- Use an Upstox **Analytics Token** for `UPSTOX_ACCESS_TOKEN`. It is read-only, supports the market-data and WebSocket APIs used here, is valid for one year, and does not need a static server IP. Generate it in the Analytics tab of your Upstox Developer app and store it only in the Render API service environment. A regular OAuth access token expires at 3:30 AM the following day.
- Imported instruments are user-declared. ASTRA checks row format and duplicate symbols; it does not verify exchange membership, provider entitlements, or the declared source.
- Strategy scores describe rule evidence. They are not probabilities of profit and do not include performance claims.
- A provider-neutral AI analysis contract is available at `/api/v1/analysis/status` and `/api/v1/analysis/explain`. No model provider is configured; synthetic or quality-failed data is refused and no generated analysis is returned.
- Risk checks fail closed when session/calendar validation is unknown. Live order execution is disabled. The portfolio page does not fabricate fills, P&L, or a trade ledger.
- The watchlist is stored in `user_preferences` under the existing authenticated RLS policies when signed in. When unauthenticated, it uses browser-local storage. Strategy display toggles are device-local.
- No database migration or production database change is part of this build. Existing Supabase migrations, tables, functions, grants, and RLS policies are unchanged.

## Start locally on Windows PowerShell

From the ASTRA project folder:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -e "./backend[dev]"
uvicorn app.main:app --app-dir backend --reload --port 8000
```

In a second terminal:

```powershell
npm install
npm run dev
```

Open the Vite URL (usually `http://localhost:5173`). The home page is the stock decision workspace. Advanced pages remain available from the sidebar, including market intelligence, scanner, signals, fundamentals, technical analysis, quantitative research, risk, paper trading, and monitoring. Several listed research modules remain roadmap-only; see the phase audit before treating them as implemented engines.

The dashboard API defaults to `http://127.0.0.1:8000`. Set `VITE_API_BASE_URL` in the frontend environment only if the API uses a different address. Supabase browser settings use the publishable URL/key values; never put the service-role key or market/broker secrets in the frontend.

## Host through GitHub without local PowerShell servers

`render.yaml` defines a Render Blueprint with a static React site and a FastAPI web service. The frontend uses the Supabase URL and publishable key. The backend also needs `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `UPSTOX_ACCESS_TOKEN`, and `UPSTOX_ALLOWED_USER_ID`. The last two must be set as backend environment variables in Render; never put the Upstox token in the frontend or GitHub. Find the Supabase user ID on ASTRA's Settings page after signing in. The Blueprint wires the frontend API URL and backend CORS origin and rewrites client-side routes to `index.html`.

Create a personal Upstox Developer app and generate an Analytics Token from its Analytics tab. Add it to the Render API service's `UPSTOX_ACCESS_TOKEN` variable. This read-only token lasts one year and covers the history and live WebSocket APIs used by ASTRA. After setting the variables, deploy the API and static-site changes from the Render Blueprint.

Render's free web services can sleep after inactivity, so the first API request after idle can take longer. Free instances are intended for testing and previews, not production. For a continuously available service, select a paid plan in Render.

### Instrument CSV format

For Upstox, use the dashboard's instrument search to add NSE/BSE equities or indices to the signed-in watchlist. CSV import remains available for user-declared instrument lists. Imported symbols get synthetic demo candles only while the mock provider is active.

## Checks

Activate the Python virtual environment and install the backend development extra before running:

```powershell
python -m unittest discover -s backend/tests -v
python -m compileall backend/app backend/tests
npm run build
```

There is no frontend unit-test runner configured yet; `npm run build` checks TypeScript and creates the production bundle.

## Project notes

- [Phase 2 architecture assessment](outputs/ASTRA-phase-2-audit.md)
- [Phase 1 architecture report](outputs/ASTRA-architecture-and-phase-1.md)
- [Decision methodology and current validation limits](outputs/decision-methodology.md)
- API docs are served by FastAPI at `http://127.0.0.1:8000/docs` while the backend is running.

