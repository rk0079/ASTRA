# ASTRA

ASTRA is an Indian-equity research workspace with a React/Vite dashboard and a Python/FastAPI market-data and quantitative engine. The current build includes a provider contract and deterministic synthetic adapter, data-quality checks, technical indicators, six rule-based strategies, position sizing and risk gates, a scanner, chart panels, and user watchlists.

## Data and execution state

- The default provider is **SIMULATED**. It generates synthetic candles for fictional `DEMO-*` instruments. Its values are not exchange prices.
- NIFTY 50, SENSEX, BANK NIFTY, and INDIA VIX remain unavailable until a licensed source is configured and reviewed. No NSE/BSE website scraping is used.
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

Open the Vite URL (usually `http://localhost:5173`). Phase 2 workspaces are available from the sidebar: Dashboard, Market Intelligence, Stock Scanner, Signal Centre, Technical Analysis, Quantitative Lab, Strategy Laboratory, Paper Trading, Portfolio, Risk Management, and System Monitoring.

The dashboard API defaults to `http://127.0.0.1:8000`. Set `VITE_API_BASE_URL` in the frontend environment only if the API uses a different address. Supabase browser settings use the publishable URL/key values; never put the service-role key or market/broker secrets in the frontend.

## Host through GitHub without local PowerShell servers

`render.yaml` defines a Render Blueprint with a static React site and a FastAPI web service. Connect the repository to Render and create the Blueprint; enter the Supabase URL and publishable key when Render requests them. The Blueprint wires the frontend API URL and backend CORS origin, and rewrites client-side routes to `index.html`.

Render's free web services can sleep after inactivity, so the first API request after idle can take longer. Free instances are intended for testing and previews, not production. For a continuously available service, select a paid plan in Render.

### Instrument CSV format

Provide a CSV header with `symbol` and optional `name`, `exchange`, `provider_symbol`, and `instrument_token` columns. The dashboard also asks for a source declaration and an as-of date. These values are provenance supplied by the user and are not verified by ASTRA. Imported symbols get synthetic demo candles while the mock provider is active.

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
- API docs are served by FastAPI at `http://127.0.0.1:8000/docs` while the backend is running.
