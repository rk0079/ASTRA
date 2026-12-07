# ASTRA architecture and Phase 1 foundation

**Prepared:** 6 December 2026  
**Scope:** Design baseline requested in the ASTRA prompt, followed by the Phase 1 foundation.  
**Implementation status:** Architecture documented; Phase 1 app/API/database scaffold implemented and checks pass. Market data, predictions, recommendations, and execution remain unavailable until licensed sources and validation gates exist.

## 1. Executive decisions and delivery boundary

ASTRA is split into independently deployable web, API, ingestion, analytics, and execution components. The API is the only interface to user and financial data. Quantitative calculations remain deterministic and versioned; GPT can explain retrieved evidence but cannot create prices or override risk controls. Forecasts and recommendations are withheld unless data quality, out-of-sample validation, and risk gates pass.

Phase 1 establishes the app shell, Supabase authentication and row-level database policies, API health and market-data availability contracts, navigation, environment configuration, and documentation. It does not claim any of the 21 engines are implemented. Later-phase features appear as clearly labeled planned modules.

### Initial implementation status

| Capability | Status |
|---|---|
| Architecture, schemas, engine contracts, methodology, roadmap, acceptance plan | Documented in this file |
| React/Vite shell, accessible navigation, dashboard unavailable states | Phase 1 foundation |
| FastAPI service and health/status contracts | Phase 1 foundation |
| Supabase Auth integration points, base migration, RLS | Client configured with project URL and publishable key; database migration still requires server-side access |
| Exchange market-data adapters | Not implemented; requires approved provider and license |
| Forecasts, signals, trading, portfolio data | Not implemented; unavailable by design |

## 2. System architecture diagram

§§§mermaid
flowchart LR
  subgraph Clients
    Browser[React + TypeScript web app]
    Mobile[Responsive browser layout]
  end
  subgraph Edge["Frontend and identity"]
    Vercel[Vercel static frontend]
    Auth[Supabase Auth]
  end
  subgraph API["Python services"]
    Gateway[FastAPI REST + WebSocket gateway]
    Research[Research and engine services]
    Risk[Deterministic risk service]
    Broker[Broker adapters; execution disabled by default]
  end
  subgraph Workers["Private worker plane"]
    Ingest[Licensed data ingestion workers]
    Analytics[Quant / ML / backtest workers]
    Events[Scheduled jobs and notification workers]
    Queue[Redis job queue and cache]
  end
  subgraph Storage["Supabase / PostgreSQL"]
    DB[(PostgreSQL + RLS)]
    Objects[Supabase Storage]
    Vectors[Document and embedding index]
  end
  Sources[Licensed exchange, broker, filings, macro and news providers]
  GPT[OpenAI Responses API]
  Browser --> Vercel
  Mobile --> Vercel
  Vercel --> Auth
  Vercel --> Gateway
  Gateway --> Auth
  Gateway --> Research
  Gateway --> Risk
  Research --> DB
  Research --> Vectors
  Research --> GPT
  Gateway --> Queue
  Queue --> Analytics
  Queue --> Ingest
  Queue --> Events
  Ingest --> Sources
  Ingest --> DB
  Analytics --> DB
  Events --> DB
  Broker --> Risk
  Broker --> Sources
  DB --> Objects
§§§

**Trust boundaries:** Browsers never receive exchange, OpenAI, database service-role, or broker secrets. Supabase client access is constrained by RLS. Workers use least-privilege server credentials. The broker adapter can submit orders only after independent risk checks and explicit account-level enablement. In Phase 1 every external quote is unavailable.

## 3. Database ER diagrams and persistence rules

### 3.1 Identity, reference data, and provenance

§§§mermaid
erDiagram
  AUTH_USERS ||--|| USERS : profiles
  USERS ||--o{ USER_PREFERENCES : owns
  USERS ||--o{ AUDIT_LOGS : performs
  EXCHANGES ||--o{ INSTRUMENTS : lists
  SECTORS ||--o{ INSTRUMENTS : classifies
  INSTRUMENTS ||--o{ HISTORICAL_OHLCV : has
  INSTRUMENTS ||--o{ MARKET_PRICES : quotes
  DATA_SOURCE_REGISTRY ||--o{ INGESTION_RUNS : governs
  INGESTION_RUNS ||--o{ DATA_QUALITY_EVENTS : produces
  INSTRUMENTS {
    uuid id PK
    text symbol
    text exchange_id FK
    text sector_id FK
    text isin
    boolean active
  }
  HISTORICAL_OHLCV {
    uuid instrument_id FK
    timestamptz bar_time
    text interval
    numeric open
    numeric high
    numeric low
    numeric close
    numeric volume
    text source_id FK
  }
  USERS {
    uuid id PK
    text email
    timestamptz created_at
  }
§§§

### 3.2 Research, models, forecasts, and signals

§§§mermaid
erDiagram
  INSTRUMENTS ||--o{ FINANCIAL_STATEMENTS : reports
  INSTRUMENTS ||--o{ NEWS_ARTICLES : relates
  INSTRUMENTS ||--o{ CORPORATE_ANNOUNCEMENTS : announces
  INSTRUMENTS ||--o{ MARKET_INDICATORS : measures
  MODEL_VERSIONS ||--o{ MODEL_CALIBRATION : calibrated_by
  INSTRUMENTS ||--o{ PREDICTION_FORECASTS : forecast_for
  MODEL_VERSIONS ||--o{ PREDICTION_FORECASTS : generated
  PREDICTION_FORECASTS ||--o| PREDICTION_OUTCOMES : resolves_to
  INSTRUMENTS ||--o{ SIGNALS : receives
  SIGNALS ||--o{ SIGNAL_EVIDENCE : supported_by
  FORECASTING_MODELS ||--o{ MODEL_VERSIONS : versions
  INSTRUMENTS ||--o{ DERIVATIVES_DATA : underlies
  PREDICTION_FORECASTS {
    uuid id PK
    uuid instrument_id FK
    timestamptz forecast_at
    text horizon
    numeric reference_price
    jsonb probabilities
    jsonb targets
    text model_version_id FK
    text validation_state
  }
  SIGNALS {
    uuid id PK
    uuid instrument_id FK
    timestamptz created_at
    text decision
    text validation_state
    jsonb risk_plan
  }
§§§

### 3.3 Strategies, paper/live execution, portfolios, and audit

§§§mermaid
erDiagram
  USERS ||--o{ TRADING_STRATEGIES : authors
  TRADING_STRATEGIES ||--o{ BACKTEST_RUNS : tests
  BACKTEST_RUNS ||--o{ BACKTEST_TRADES : contains
  USERS ||--o{ PORTFOLIOS : owns
  PORTFOLIOS ||--o{ PORTFOLIO_HOLDINGS : contains
  USERS ||--o{ PAPER_ORDERS : places
  PAPER_ORDERS ||--o{ PAPER_POSITIONS : affects
  USERS ||--o{ BROKER_CONNECTIONS : configures
  BROKER_CONNECTIONS ||--o{ BROKER_ORDERS : submits
  BROKER_ORDERS ||--o{ EXECUTED_TRADES : reconciles
  USERS ||--o{ RISK_LIMITS : sets
  USERS ||--o{ TRADING_JOURNAL : records
  EXECUTED_TRADES ||--o{ PERFORMANCE_ATTRIBUTION : explains
  USERS ||--o{ AUDIT_LOGS : leaves
  PORTFOLIOS {
    uuid id PK
    uuid user_id FK
    text name
    text base_currency
  }
  BROKER_ORDERS {
    uuid id PK
    uuid broker_connection_id FK
    text idempotency_key
    text status
    jsonb request
  }
§§§

### 3.4 Table groups and lifecycle

| Group | Tables |
|---|---|
| Identity and access | users, user_preferences, broker_connections |
| Instrument/reference | exchanges, sectors, instruments |
| Raw and normalized market data | market_prices, historical_ohlcv, market_indicators, derivatives_data, institutional_activity, market_regimes |
| Fundamentals and events | fundamental_data, financial_statements, corporate_announcements, news_articles |
| Provenance and operations | data_source_registry, ingestion_runs, data_quality_events, audit_logs |
| Research and AI | research_reports, ai_analysis, scanner_results |
| Forecasting | forecasting_models, model_versions, model_calibration, prediction_forecasts, prediction_outcomes, prediction_accuracy |
| Decisions and evidence | signals, signal_evidence |
| Strategy testing | trading_strategies, strategy_parameters, backtest_runs, backtest_trades |
| Paper trading | paper_orders, paper_positions |
| Portfolio and controls | portfolios, portfolio_holdings, risk_limits, trading_journal |
| Broker and performance | broker_orders, executed_trades, performance_attribution |
| Governance | regulatory_rules |

All stored values include source, source timestamp, retrieval timestamp, and version where applicable. Prices and forecasts are append-only; corrections are new records linked to the original, not silent overwrites. Times are stored in UTC; exchange session calendars define trading dates. Market bars use range partitions by exchange time (monthly to start), unique constraints on instrument/interval/bar time/source, and indexes for instrument-time, exchange-time, and user-owned rows. RLS is enabled for all user-owned rows. Broker secrets are stored in a server-side secret vault, never in database-readable client columns.

## 4. Frontend page architecture

The React application has a persistent terminal shell: collapsible navigation, global instrument search, exchange-session and provider status, user menu, command palette, and main content route. Shared components include data-state panels, freshness badges, source citations, probability displays, risk banners, empty states, responsive tables, chart containers, and keyboard-accessible filters. No component renders synthetic market values.

| Navigation route | Page composition | Phase |
|---|---|---:|
| Dashboard | Index status, breadth, sectors, movers, opportunities, events, positions, regime, summary | 1 shell; data later |
| Market Intelligence | Indices, breadth, volatility, market regime | 2 |
| Stock Scanner | Universe filters, ranked result table, saved scans | 8 |
| Signal Centre | Decision queue, evidence panel, invalidation and risk | 8 |
| Stock Research | Symbol overview and research workspace | 2–7 |
| Technical Analysis | Chart, indicator and multi-timeframe panels | 3 |
| Fundamental Analysis | Statements, ratios, quality and valuation | 4 |
| Price Forecasts | Horizon selector, ranges, targets, calibration | 7 |
| Probability Analysis | Outcome classes, probabilities and reliability | 7 |
| Institutional Activity | Disclosed flows, delivery and depth | 13 |
| Derivatives | Option chain, Greeks, volatility surface | 13 |
| News & Events | Sourced event timeline and sentiment | 6 |
| Macro & Sector | Macro series, sector performance and rotation | 13 |
| AI Research Assistant | Cited retrieval and evidence-grounded answers | 6 |
| Quantitative Lab | Features, experiments and model evaluation | 5 |
| Strategy Laboratory | Strategy builder and version controls | 9 |
| Backtesting | Run setup, cost model, walk-forward results | 9 |
| Paper Trading | Virtual orders, fills, positions and P&L | 10 |
| Portfolio | Allocation, exposure, correlation and attribution | 11 |
| Risk Management | Limits, drawdown, liquidity, kill switch | 11 |
| Trading Journal | Trade notes, rationale and outcomes | 10 |
| Prediction Accuracy | Brier/log loss, reliability, cohort breakdown | 10 |
| Knowledge Base | Concept coverage and methodology | 1 shell; content later |
| Compliance | Rule versions, notices, audit and execution gates | 1 shell; rules later |
| System Monitoring | API, providers, workers, lag and errors | 1 shell; monitoring later |
| Settings | Identity, preferences, data and broker configuration | 1 shell |

Each route has loading/error/unavailable states. Responsive mode moves secondary panels below primary content and keeps signal direction, timestamp, price provenance, and risk warnings visible.

### Stock research workspace tabs

Overview; Live Chart; Technical Analysis; Price Action; Volume Analysis; Fundamental Analysis; Financial Statements; Valuation; Peer Comparison; Institutional Activity; News & Announcements; Derivatives; Quantitative Analysis; Price Forecast; Probability Analysis; ASTRA Research Report; Prediction History; Historical Signals. Every tab inherits the instrument exchange, source timestamps, corporate-action policy, and unavailable-state rules.

### Knowledge repository domains

The coverage dashboard tracks each concept as implemented, partially implemented, research only, not implemented, or needs validation. The initial knowledge taxonomy contains:

1. Financial market fundamentals.
2. Fundamental analysis.
3. Technical analysis.
4. Quantitative finance and statistics.
5. Macroeconomics and global markets.
6. Institutional trading and market microstructure.
7. Derivatives and options.
8. Value investing and wealth creation.
9. Risk management and capital preservation.
10. Trading psychology and behavioural finance.
11. Algorithmic trading and Python.
12. Artificial intelligence and machine learning in finance.
13. Portfolio management and capital allocation.
14. Corporate finance, accounting and forensic research.
15. Indian market regulation, taxation and compliance.

## 5. Backend service architecture

FastAPI is the versioned request boundary. Domain modules exchange typed contracts and never call external providers directly from route handlers.

- **API v1:** health, system, market, instruments, research, signals, forecasts.
- **Core:** settings, structured logging, clock, errors, authentication, feature flags.
- **Domain:** schemas, enums, provenance, shared engine result contract.
- **Providers:** market, fundamentals, filings, macro, news, and brokers.
- **Engines:** 21 isolated engine packages.
- **Services:** orchestration, entitlements, freshness, and audit.
- **Workers:** ingestion, schedules, backtests, reports, and notifications.
- **Persistence:** repositories, migrations, time-series access.

| Component | Responsibility | Deployment |
|---|---|---|
| API gateway | Authenticated REST, WebSocket fan-out, request validation, rate limits | Long-running Python service |
| Provider adapters | Licensed feeds/broker/filing APIs; normalization and retries | Private worker and API processes |
| Data quality | Freshness, schema, duplicates, OHLC invariants, reconciliation | Ingestion pipeline |
| Research engines | Pure or repository-backed calculations with typed inputs | Python service/library |
| Quant workers | Forecast fitting, path simulations, backtests and reports | Isolated queue workers; never Vercel |
| Risk service | Deterministic pre-trade limits, independent of AI | Synchronous API boundary |
| Broker adapters | OAuth/token refresh and idempotent order lifecycle | Private service, disabled by default |
| PostgreSQL/Supabase | Transactional records, RLS, append-only history | Managed Supabase |
| Redis queue/cache | Work scheduling, rate control, short-lived cache | Private network |
| AI synthesis | Responses API with retrieved evidence, source IDs and structured schema | Server-side only |
| Observability | Structured logs, traces, metrics, feed/worker health | Central monitoring |

Use OpenAPI for REST. WebSockets deliver updates tagged with source timestamp and status. Heavy work returns a job ID and is polled or streamed; requests never wait on a full-universe scan or backtest.

## 6. Canonical engine contract

Every engine accepts a versioned input with entity IDs, as-of time, required data window, source IDs, freshness policy, and caller/user context. Every output follows:

§§§json
{
  "engine_id": "engine_04_technical",
  "status": "ok | unavailable | rejected | error",
  "as_of": "UTC timestamp",
  "source_ids": ["provider-record-or-document-id"],
  "method_version": "semver-or-immutable-id",
  "payload": {},
  "warnings": [],
  "validation": {"state": "unvalidated | research | validated | suspended", "cohort_id": null}
}
§§§

Missing, stale, conflicted, or unlicensed data yields unavailable/rejected plus reason codes. Downstream engines must propagate warnings and may not upgrade an unvalidated result to validated.

## 7. All 21 intelligence engine specifications

| # / engine | Inputs and source requirements | Method and outputs | Validation and stop conditions |
|---|---|---|---|
| 01 Data Intelligence | Licensed NSE/BSE or vendor feeds, broker feeds, filings, macro, news, corporate actions | Adapter registry; normalize symbols, units, calendars; historical recovery and streaming events | Contract tests, checksums, source/time stamps; fail closed on license, schema, or feed errors |
| 02 Data Quality & Provenance | Raw provider records, calendars, adjustment factors, source registry | Missing/duplicate/stale checks, OHLC invariants, corporate-action reconciliation, quality/freshness scores | Quarantine bad rows; prohibit signal pipeline if critical field is stale or unresolved |
| 03 Market Intelligence | Index/constituent bars, breadth, sector series, VIX, global series, calendar | Regime labels with explicit rules, breadth/volatility summaries, sector-relative strength | No global/regime claim without timestamped series and threshold version |
| 04 Technical Analysis | Adjusted and raw OHLCV, timeframe/calendar | EMA/SMA, RSI, MACD, stochastic, ROC, ATR, bands, ADX/DI, VWAP, OBV, MFI, Ichimoku, profile and relative strength | Formula reference tests, warm-up windows, split/dividend adjustment comparison |
| 05 Price Action | OHLCV sequences and market/session context | Candlestick patterns, swings, opening range, levels, breakouts/retests, gaps and liquidity-sweep candidates | Pattern rules deterministic and documented; never a standalone trade trigger |
| 06 Volume & Liquidity | Trades/quotes/depth where licensed, volume, float/delivery where available | Relative and time-of-day volume, spread/depth, impact and slippage estimates, profile zones | Mark inferred vs observed; disable depth/impact claims without suitable feed |
| 07 Fundamental Analysis | Filed P&L, balance sheet, cash flow, shareholding and peer data | Normalized statements/ratios, peer comparisons, DCF scenarios, moat and capital allocation evidence | Filing/date/unit lineage, accounting consistency checks, analyst review for report release |
| 08 Financial Forensics | Audited filings, notes, auditor reports, related-party and cash-flow series | Anomaly flags for accruals, receivables, pledging, dilution, debt, auditor qualifications | Flag evidence only; no fraud conclusion; show source passages and alternatives |
| 09 News & Event Intelligence | Licensed news, exchange filings, corporate announcements | Entity resolution, event taxonomy, recency/relevance/credibility, sentiment class | Cite source/time; sentiment is not a return probability; dedupe syndicated items |
| 10 Macro & Sector | RBI/MoSPI/official data, yield/FX/commodity series, sector and index series | Frequency-aware macro transforms, release calendar, exposure mapping, relative strength | Vintage-aware series to avoid look-ahead; show publication vs observation dates |
| 11 Institutional Order Flow | Public FII/DII, deals, delivery, order book and derivatives data | Disclosed flows, order-book imbalance and VWAP execution measures | Never infer hidden orders or private intent; provenance and feed entitlement required |
| 12 Derivatives Intelligence | Licensed futures/options chain with timestamps, rates/dividends and volatility inputs | IV/Greeks, PCR, skew/term structure, futures basis and payoff scenarios | Independent numerical reference tests; options execution disabled pending separate approval |
| 13 Quantitative Research | Point-in-time factors, price/return series and benchmark | Distributions, regression, tests, Monte Carlo, Bayesian methods, alpha/beta, Sharpe/Sortino/Calmar, optimizer | Correct annualization, point-in-time features, multiple-testing and stability review |
| 14 AI & Machine Learning | Versioned point-in-time feature sets, labels, filings/news corpus | Baselines then tree/linear/neural/NLP models; clustering/anomaly; GPT synthesizes retrieved facts | Purged walk-forward validation, drift/calibration checks, data lineage; model cannot set risk |
| 15 Probability & Price Forecast | Point-in-time features, trading costs, volatility, labeled horizons and paths | Three-class calibrated probabilities, predictive range, separate target/stop first-passage model | Minimum sample, out-of-sample calibration and interval gates; otherwise exact unavailable state |
| 16 Signal Generation & Decision | Engine evidence, validation state, live quote, liquidity and risk limits | Configurable weighted score; BUY/SELL/SHORT/HOLD/WATCHLIST/NO TRADE with evidence and invalidation | Reject stale/illiquid/missed/unvalidated/poor-risk entries; SELL != SHORT |
| 17 Strategy Research & Optimisation | Point-in-time history, strategy DSL, cost and slippage assumptions | Momentum, mean-reversion, trend, breakout, pairs/factor/event/volatility; walk-forward and sensitivity | Prevent leakage/survivorship; hold-out untouched; report all trials and parameter instability |
| 18 Risk Management | Proposed order, holdings, limits, market liquidity and volatility | Deterministic sizing, exposure, gap/tail, drawdown, risk-of-ruin, kill switch | Hard veto in backend; missing data or breached limits blocks order, never overridable by GPT |
| 19 Portfolio & Execution | Holdings, cash, risk model, broker API and exchange rules | Allocation, correlation, rebalancing; paper fills; broker adapter order lifecycle and reconciliation | Paper/live separation, idempotency, least privilege; live disabled until formal release gates |
| 20 Performance Attribution | Immutable signals, forecasts, fills, benchmark and costs | Strategy/security/sector/horizon/regime attribution, expectancy, drawdown, costs and drift | Include failed calls, open outcomes and uncertainty; no deletion/relabeling after observation |
| 21 Compliance, Audit & Monitoring | Official rule documents, broker/exchange circulars, order/audit/feed logs | Dated rule registry, entitlement checks, audit trail, API/feed health, emergency shutdown | Re-verify source before release; any compliance, feed, broker or risk failure blocks automation |

## 8. API and data-source requirements

### 8.1 Source requirements

| Data | Preferred source | Integration | Must retain |
|---|---|---|---|
| NSE/BSE real-time, delayed, EOD and historical quotes | Exchange data product or authorized vendor, contract matching website/app and non-display use | Provider adapter; websocket/multicast/SFTP/API as contract specifies | License/product, venue, timestamp, delay, redistribution scope |
| Trading account data and orders | User-authorized broker API (Kite, Upstox, Angel One, Dhan after current API review) | Server-side OAuth/token adapter, UAT then production | Consent, token scope, API version, idempotency and exchange order IDs |
| Issuer disclosures and filings | Exchange corporate announcement feeds; company investor-relations filings | Document fetch/index pipeline | Filing URL, exchange/company timestamp, retrieval hash |
| Fundamentals and corporate reference | Licensed vendor or official issuer/exchange filings | Point-in-time normalization; manual unit verification for initial vendors | Report period, publication date, currency/units, restatement chain |
| Macro and rates | RBI, MoSPI, Ministry of Finance, official central bank data | Release-calendar-aware series adapter | Observation date, release date, revision/vintage |
| News | Licensed provider with display/storage/NLP rights | API adapter only where terms permit | Publisher, canonical URL, publication and retrieval timestamps, license |
| AI synthesis | OpenAI API Responses endpoint and supported model configured by environment | Server-side API with structured output/function calling | model ID, prompt/schema version, evidence IDs, request timestamp/cost metadata |

No browser scraping of exchange pages, restricted endpoints, or unofficial unauthenticated feeds is part of production ingestion. Provider capability and rights are configured per environment; absent entitlements produce unavailable states.

### 8.2 Initial REST contract

| Endpoint | Purpose | Phase 1 behavior |
|---|---|---|
| GET /api/v1/health | Liveness/version | Returns service health |
| GET /api/v1/system/status | Provider, database, worker readiness | Explicit configured/unavailable states |
| GET /api/v1/market/overview | Index cards and market session metadata | Null values with provider-not-configured reasons |
| GET /api/v1/instruments/search?q= | Licensed instrument lookup | Empty/unavailable until instrument master is loaded |
| GET /api/v1/forecasts/{symbol} | Validated forecast by horizon | Unavailable until model validation gate |
| POST /api/v1/research/jobs | Asynchronous research/backtest | Planned; returns job ID when implemented |
| WS /api/v1/stream | Status and authorized market updates | Not connected until licensed feed exists |

API errors use stable code, human message, retryable, as-of, and source IDs. No response invents prices, probabilities, or targets.

### 8.3 OpenAI integration boundary

Current OpenAI platform materials list GPT-6-family API models and the Responses API supports structured output and tool workflows. ASTRA keeps OPENAI_MODEL configurable and blank by default; deployment must verify exact account/model access and make an authenticated capability check. GPT receives bounded retrieved facts and evidence IDs. It may summarize or request deterministic tools, never submit orders or calculate authoritative market values from prose.

## 9. Financial calculation methodology

All calculations use decimal-safe prices/currency, adjusted and unadjusted series for distinct purposes, explicit timezone/session calendars, and versioned formulas.

| Calculation family | Baseline method |
|---|---|
| Returns | Simple return P(t)/P(t-1) - 1; log return ln(P(t)/P(t-1)); corporate actions and missing sessions handled explicitly |
| Moving averages / indicators | Published formulas; outputs include source bars, lookback, warm-up, adjustment policy and library/version |
| Volatility | Realized standard deviation of returns with horizon-consistent annualization; robust alternatives retained for fat tails |
| VWAP | Sum(price × volume)/sum(volume) over the defined session/window; bar approximation is explicitly flagged |
| Fundamentals | Normalize units/currency and consolidated vs standalone basis; TTM assembled from reported periods with restatements preserved |
| DCF | Explicit forecast period, unlevered cash flow, WACC, terminal growth, net debt/share count and scenario sensitivity; no unexplained single intrinsic value |
| Sharpe / Sortino | Excess periodic return over stated risk-free series divided by standard deviation / downside deviation; annualization tied to observation frequency |
| Drawdown | Peak-to-trough decline on marked equity curve, including open positions, fees, slippage and financing |
| Position size | Risk budget divided by entry-stop distance plus expected cost per share; capped by liquidity, concentration, exposure and lot size |
| Reward/risk | Net expected reward divided by planned loss after costs; assumptions and scenario dependence are reported |
| Slippage / impact | Estimate from spread, volatility, participation and depth; distinguish observed vs modeled; refuse when required inputs are absent |
| Probability scores | Calibrated model outputs; raw classifier confidence and GPT sentiment are not probabilities of profit |

Signal weights in the prompt (market 10, technical 15, price action 10, liquidity 10, timeframe 10, fundamental 10, macro/sector 5, quantitative 10, forecast quality 10, risk/reward 10) are stored as an initial hypothesis. They are not production weights until walk-forward robustness and sensitivity checks support them. Hard risk vetoes run outside the weighted score.

## 10. Probability forecasting methodology

1. **Define labels before fitting.** For horizon h, compute forward net return after estimated round-trip costs. Let neutral threshold b(h) be the larger of cost break-even plus a predeclared edge buffer and a volatility-scaled band k × sigma(h). Label bullish when return > b(h), bearish when return < -b(h), otherwise sideways. Freeze k, costs, and horizon rules per model version; do not retune on test data.
2. **Use point-in-time features.** Join only information known at forecast timestamp, including filing/publication date rather than accounting period end, revised macro vintages as known then, and survivorship-aware instrument membership.
3. **Train simple baselines first.** Regularized multinomial logistic regression and unconditional/regime priors establish baselines. Tree/boosting/GARCH/sequence models are challengers, not presumed better. Ensemble only on validation data.
4. **Validate chronologically.** Expanding or rolling walk-forward folds, purging overlapping target windows and embargoing boundary observations. Keep a final untouched period; include costs and corporate actions. Report by horizon, sector, volatility regime and liquidity cohort.
5. **Calibrate and gate.** Fit calibration (e.g. isotonic or temperature scaling) on a held-out chronological calibration slice. Report Brier score, log loss, reliability bins with counts and uncertainty intervals. Compare to baseline and check calibration drift. If sample size or calibration gate fails, return “PROBABILITY UNAVAILABLE — INSUFFICIENT VALIDATION.”
6. **Expected range and targets.** Derive quantiles from out-of-sample conditional return distributions or validated residual/path simulations; transform returns to price range using a documented reference quote. A target level must be a scenario/technical level with timestamped evidence; no hardcoded targets.
7. **Target-versus-stop first passage is separate.** For each target/stop combination, estimate first touch from historically observed paths or calibrated conditional path simulation. Preserve intrabar order ambiguity; when both barriers fall within one bar and tick data cannot resolve order, classify as ambiguous and include conservative bounds. Do not infer target probability from bullish class probability.
8. **Expected time and confidence intervals.** Estimate conditional time-to-touch from successful paths with censoring for unhit barriers. Display sample counts and bootstrap/block-bootstrap intervals; suppress estimates when support is inadequate.
9. **Persist every forecast immutably.** Save symbol/exchange, UTC time, reference price and source, horizon, probabilities, thresholds, target and stop levels, model/data versions, validation cohort, and warnings; resolve outcomes separately. Never revise the original prediction after seeing outcomes.
10. **No execution from forecast alone.** Signal engine evaluates data quality, liquidity, entry freshness, reward/risk, market context, and deterministic portfolio limits. AI cannot modify this decision.

The requested horizons (5m, 15m, 1h, 1/5/10/20 trading days, 3 months) are enabled individually only when frequency, history, source rights, sample size, and validation are available.

## 11. Regulatory, licensing, and operational dependencies

This is an engineering checklist, not a legal determination. Product behavior, distribution model, fees, personalization, and order routing require review by qualified Indian securities counsel and the relevant broker/exchanges before public recommendations or execution.

- **Research and investment advice:** SEBI maintains separate Research Analyst and Investment Adviser regimes. A public or paid signal/research product and a personalized portfolio-advice flow can raise different registration, disclosure, suitability, recordkeeping, advertisement, and conduct obligations. Decide ASTRA's business model and customer journey before enabling BUY/SELL recommendations.
- **Retail algorithmic trading:** SEBI's February 2025 retail-algo circular and later timeline/implementation circulars, exchange standards, API broker controls, order tagging, static-IP rules where applicable, empanelment/registration, rate limits, and broker-hosting restrictions must be converted into dated rules and checked with each broker. NSE states the retail framework commenced 1 April 2026; later exchange notices reinforce restrictions for static-IP use. Do not treat one broker's API approval as universal.
- **Exchange market-data rights:** NSE/BSE data products may have distinct terms for internal use, non-display analytics, website/app display, derived data, historical storage, and redistribution. Obtain written entitlements for every venue, display, user, product, and use before ingestion.
- **Broker permissions:** OAuth, API account eligibility, product segments, order types, market protection, static IP, algorithm tagging, broker RMS, and API version are broker-specific. Use UAT, reconciliation, duplicate protection, and broker approval.
- **Issuer / news / document rights:** Store and summarize only material covered by the source license; preserve attribution and retention limits.
- **Tax and exchange charges:** Brokerage, STT, exchange charges, GST, stamp duty, and tax treatment vary by segment, product, date, and user circumstances. Use a dated, versioned calculator confirmed against current official circulars and broker contract notes; do not present it as individual tax advice.
- **Market conduct and surveillance:** Insider trading, manipulation, short-sale/SLB, ASM/GSM, circuit limits, position limits, and event restrictions must be sourced and effective-dated. They can block a scan or order.
- **Privacy and security:** Confirm current Indian personal-data law, consent, retention, breach response, hosting, and cross-border processing obligations for identity, portfolios, and broker tokens. Threat-model account linking and imported documents.
- **Release gate:** Compliance owner signs off source rights, RA/IA classification, broker/exchange order path, audit retention, security, and failure handling. Until then live execution is feature-flagged off.

## 12. Development roadmap

| Phase | Deliverable and exit condition |
|---:|---|
| 1 Foundation | React shell, API skeleton, Supabase auth/RLS migration, config and architecture; starts locally and clearly shows unavailable market data |
| 2 Data infrastructure | Instrument master, licensed historical/current feeds, provenance/quality, recovery, session calendar |
| 3 Technical intelligence | Verified indicators, charting, price action, volume, multi-timeframe outputs |
| 4 Fundamental research | Point-in-time statements/ratios, valuation, peer analysis, evidence-backed reports |
| 5 Quantitative research | Reproducible features, baseline statistics, strategy lab, cost-aware backtests |
| 6 AI & ML | Evidence retrieval, cited Responses assistant, news/doc NLP and time-series validated experiments |
| 7 Probability & forecasting | Calibrated probabilities, price ranges, first-passage targets, immutable outcomes |
| 8 Signal centre | Licensed full-universe scanner, evidence scoring, rejection reasons and risk gates |
| 9 Strategy lab | Versioned strategy DSL, walk-forward, sensitivity, out-of-sample and Monte Carlo |
| 10 Paper trading | Virtual orders/fills, broker cost model, prediction accuracy dashboard |
| 11 Portfolio & risk | Holdings, exposure, sizing, limits, kill switch, portfolio impact |
| 12 Broker integration | Per-broker UAT, approved API path, order lifecycle, reconciliations and compliance approval; live disabled until sign-off |
| 13 Advanced research | Derivatives, institutional disclosures, macro/sector, attribution and advanced ML |
| 14 Final quality | Security/performance/recovery testing, runbooks, deployment and monitoring |

## 13. Complete feature checklist

- [x] Architecture diagram and trust boundaries
- [x] Database ER diagrams, table groups, provenance and RLS plan
- [x] Frontend navigation/page architecture
- [x] Backend service architecture
- [x] Input/output and validation specification for all 21 engines
- [x] API, data-source and licensing requirements
- [x] Financial calculations and forecasting methodology
- [x] Regulatory dependencies and release gates
- [x] Fourteen-phase roadmap
- [x] Acceptance criteria and release checks
- [x] Phase 1 code scaffold and available local checks
- [ ] Supabase project credentials/configuration — external dependency
- [ ] Licensed NSE/BSE/vendor data entitlement — external dependency
- [ ] Production regulatory/legal review — external dependency
- [ ] Actual forecast engines and models — later phases
- [ ] Live broker execution — later phase, disabled until approval gates pass

### Engine implementation status

- [ ] 01 Data Intelligence — Phase 2
- [ ] 02 Data Quality & Provenance — Phase 2
- [ ] 03 Market Intelligence — Phase 2
- [ ] 04 Technical Analysis — Phase 3
- [ ] 05 Price Action — Phase 3
- [ ] 06 Volume & Liquidity — Phase 3
- [ ] 07 Fundamental Analysis — Phase 4
- [ ] 08 Financial Forensics — Phase 4
- [ ] 09 News & Event Intelligence — Phase 6
- [ ] 10 Macro & Sector — Phase 13
- [ ] 11 Institutional Order Flow — Phase 13
- [ ] 12 Derivatives Intelligence — Phase 13
- [ ] 13 Quantitative Research — Phase 5
- [ ] 14 AI & Machine Learning — Phase 6
- [ ] 15 Probability & Price Forecast — Phase 7
- [ ] 16 Signal Generation & Decision — Phase 8
- [ ] 17 Strategy Research & Optimisation — Phase 9
- [ ] 18 Risk Management — Phase 11
- [ ] 19 Portfolio & Execution — Phases 10–12
- [ ] 20 Performance Attribution — Phases 11 and 13
- [ ] 21 Compliance, Audit & Monitoring — foundation started; full engine later

## 14. Testing and acceptance criteria

### Phase 1 acceptance

- Frontend loads with all 26 routes represented and mobile navigation usable.
- Missing Supabase configuration produces a clear configuration state; no fake sign-in success.
- API health responds; system status identifies unconfigured provider/database states.
- Market overview returns null/unavailable quotes and stable reason codes, never sample prices.
- SQL migration creates base user/preferences/audit/provenance tables; RLS prevents cross-user reads/writes; service-only audit writes are enforced.
- Environment template contains names only, empty secrets, and OPENAI_MODEL; no credential is committed.
- API and frontend type/build checks pass when dependencies are installed.

### Phase-level financial and product acceptance

- Every formula has deterministic reference examples and edge-case tests.
- Provider adapter preserves event/publication/retrieval times, source/license ID, and raw payload hash.
- Stale/duplicate/corrupt data is rejected with an auditable reason; freshness cannot be silently bypassed.
- Backtest/forecast features are point-in-time, corporate-action aware, and transaction-cost/slippage aware.
- Forecast release requires untouched out-of-sample evidence, calibration report, sample count, and drift gate.
- Target/stop hit probabilities are separate from directional probability; ambiguous OHLC barrier order is handled conservatively.
- Signals show current quote source/time, evidence, model status, horizon, costs, invalidation, and deterministic risk response.
- SELL is position reduction/exit; SHORT opens a bearish position only where permitted.
- Paper and live ledgers are separate; every forecast, decision, order, fill, cancellation and override is append-only and traceable.
- Any feed, broker, risk, compliance or database failure blocks new automated orders and triggers visible status.

### Required test suites by phase

Data normalization/provenance; OHLC constraints; calendar/corporate actions; financial ratios and DCF; indicator reference values; probabilistic calibration and first passage; position sizing and risk vetoes; backtest bias/cost handling; order idempotency/reconciliation; RLS/authentication; broker outages and recovery; security/rate limiting; WebSocket disconnect/replay; model drift and alert delivery. Add each suite with its implementation phase.

## 15. External dependencies and implementation checklist

| Dependency | Needed for | Current state |
|---|---|---|
| Supabase project URL, publishable key, server key, DB deployment | Auth, database migration application, storage | Project URL, reference and publishable key configured locally; server-side database credentials are still needed |
| Licensed exchange/vendor market data contract | Quotes, history, scanning, charts and forecasts | Not supplied; no feed will be simulated |
| OpenAI API key and project model access | Research assistant | Not configured; model stays environment-selected |
| Broker API application and UAT account | Portfolio sync and paper/live adapters | Not supplied |
| Qualified legal/compliance review | Public research/advice classification and trading release | Required before recommendation or execution release |
| Deployment accounts and secrets vault | Hosted app/workers and monitoring | Not configured |

### Implementation checklist

- [x] Translate prompt into engine, page, database, data, methodology, roadmap, and acceptance contracts
- [x] Create Phase 1 React/Vite shell and responsive routes
- [x] Create FastAPI health/status and explicit market-data unavailable contract
- [x] Add Supabase migration with profile, preferences, provenance and audit baseline
- [x] Add environment templates and local run instructions
- [x] Install project dependencies and run available checks
- [x] Update this report with check results and remaining external dependencies

### Phase 1 verification results

- Frontend: `npm install` completed with zero reported vulnerabilities; `npm run build` passed TypeScript checks and Vite production build. Output is split into application, React, and Supabase chunks under `work/dist`.
- Backend: 7 Python unit/route-handler contract tests pass; `compileall` passes. Tests verify health/status contracts and null market values. Direct HTTP listener/browser verification was unavailable because localhost requests from this environment are blocked/timed out.
- Supabase: project URL and publishable key are configured locally. The migration is not applied because server-side database credentials were not supplied; browser sign-in was not verified from this isolated environment.
- Browser preview: Vite started successfully, but the desktop browser could not connect to the isolated local server. The preview tab was closed; the build artifact remains available under ignored `work/dist`.

## 16. Official source references checked on 6 December 2026

- [OpenAI API platform: Responses API and model catalogue](https://platform.openai.com/overview); [API pricing page model IDs](https://platform.openai.com/pricing/) — GPT-6-family IDs are listed publicly, but account access must still be checked at runtime.
- [NSE real-time data products](https://www.nseindia.com/static/market-data/real-time-data-subscription) — feed levels and subscription pathways.
- [NSE Data Sharing & Usage Policy](https://www.nseindia.com/static/market-data/nse-data-policy) — agreements, permitted use, redistribution and restrictions.
- [BSE Information Products](https://www.bseindia.com/downloads1/Information_Products_Pricing_Sheet.pdf) — exchange data products, feed categories and licensing.
- [SEBI retail algorithmic-trading circular, 4 February 2025](https://www.sebi.gov.in/legal/circulars/feb-2025/safer-participation-of-retail-investors-in-algorithmic-trading_91614.html); [SEBI timeline extension, 30 September 2025](https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html); [NSE retail algo implementation notice](https://nsearchives.nseindia.com/content/circulars/INSP77559.pdf) — framework and later exchange controls must be read together.
- [SEBI Research Analysts Regulations, last amended 10 October 2026](https://www.sebi.gov.in/legal/regulations/oct-2026/securities-and-exchange-board-of-india-research-analysts-regulations-2014-last-amended-on-october-10-2026-_105294.html).
- [SEBI Investment Advisers Regulations, last amended 25 November 2025](https://www.sebi.gov.in/legal/regulations/nov-2025/securities-and-exchange-board-of-india-investment-advisers-regulations-2013-and-securities-last-amended-on-november-25-2025-_98246.html).

