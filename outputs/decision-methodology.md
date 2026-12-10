# ASTRA decision methodology (model version `astra-decision-v1`)

## Current production behavior

The central decision API combines the selected instrument, candle validation, Upstox fundamentals coverage, and existing rule evidence. It returns a typed response containing the verdict, evidence, missing checks, source references, data-quality state, timeframe, and model version.

The current verdict is deliberately `INSUFFICIENT DATA` whenever any required evidence or a validated scoring input is missing. The response includes a plain-language `suggested_action`; while blocked, it does not return an overall trade plan. ASTRA separately returns a `technical_scenario` for research display when market candles pass quality checks. This scenario is segregated from the gated signal and risk path. It does not change the verdict, populate the top-level `entry_zone`, `targets`, or `stop_loss`, or enable order placement.

The technical scenario uses the latest completed candle as its reference, ATR(14) for mechanical target bands (±1.5 ATR and ±3 ATR), and a 1.5 ATR adverse move as the scenario invalidation level. These are conditional chart levels, not analyst price targets, guaranteed highs/lows, or a prediction horizon. The breakout panel uses the prior 20 completed candles (excluding the current candle): a close outside that range is marked triggered; a level within 0.5 ATR is marked near; otherwise it is not triggered. Relative volume of at least 1.5x is shown as the confirmation rule. ASTRA does not show a breakout percentage because the event model has not passed walk-forward calibration. Rule matches and ATR distances are not probabilities of profit.

ASTRA automatically requests market-wide FII and DII cash-flow history and, where Upstox returns it, the selected stock's current-month option chain. These values are shown as evidence only; market-wide flows are not stock-specific, and option open interest is not a standalone signal. Stock-specific delivery evidence; market breadth and sector/macro alignment; audit, governance, promoter pledge, and business-quality checks; and a combined model validated out of sample remain unavailable. ASTRA therefore returns no overall decision score, final Buy/Sell verdict, or forecast probabilities while those gates are open. A technical rule score is evidence of a rule match, not the central decision score.

## Candidate scoring framework and current status

The versioned candidate configuration is in `backend/app/market/decision.py` as `DECISION_MODEL_CONFIG`. Its weights sum to 100%:

| Dimension | Candidate weight |
| --- | ---: |
| Technical strength | 25% |
| Fundamental quality | 30% |
| Market alignment | 15% |
| Institutional activity | 10% |
| Risk quality | 20% |

Candidate score bands are `STRONG BUY` at 80–100, `BUY` at 65–79, `WAIT` at 45–64, and `AVOID` below 45. `SELL / EXIT` is position-aware and is not a low score or a short-opening signal. A score alone cannot make a directional verdict: all five dimensions, fresh usable data, a complete fundamental review, no critical risk override, and successful out-of-sample validation are required. Critical overrides include missing or stale market data, incomplete fundamentals, critical audit/governance risk, risk-limit breaches, and an unvalidated model.

`score_enabled` remains `false` because the candidate component inputs and verdict thresholds have not passed point-in-time, walk-forward validation. ASTRA therefore does not assign neutral defaults, replace missing data with zero, or infer a score from UI presentation bands. The API emits five typed components—technical strength, fundamental quality, market alignment, institutional activity, and risk quality—with `score: null` until each input has validated evidence and the combined configuration is enabled after calibration. This prevents the UI from displaying a manufactured 0–100 score.

## Requirements before enabling a score or directional verdict

1. Define point-in-time inputs and freshness rules for each dimension.
2. Group correlated technical inputs before weighting so the same trend signal is not counted repeatedly.
3. Store a versioned configuration containing weights, thresholds, risk overrides, and missing-data behavior.
4. Validate thresholds and directional outcomes on point-in-time, walk-forward, out-of-sample data, including transaction costs and survivorship controls.
5. Report sample size, calibration/error measures, benchmark comparisons, and drift checks. Do not call a decision score a probability of profit.
6. Keep overall entry, target, stop, and size fields empty unless the decision passes the market-quality, fundamental, suitability, session, and risk gates. Any separately displayed technical scenario must remain visibly labeled research-only and must not enter the risk/order path.

## Response and audit fields

`POST /api/v1/decision/analyze` returns symbol, company, exchange, timeframe, verdict, nullable score, five score components, simple explanation, suggested action, positive and negative evidence, missing evidence, optional action levels, optional forecast probabilities, data-quality details, source links/timestamps, analysis timestamp, model version, and validation status. The model includes no order-placement capability; live execution remains disabled.

## Supabase persistence

The current application reuses the existing RLS-protected `user_preferences` table for private watchlists, search history, and a bounded local decision-history cache. `users` and `audit_logs` are present. Dedicated relational tables for saved analyses, prediction outcomes, paper orders/positions, and risk settings have not yet been implemented. No schema migration is required for the current preference-backed search and decision history.

## Known data limits

Upstox's structured fundamentals endpoints supply company financial statements, ratios, shareholding, corporate actions, company profiles, and competitor profiles. Its market-information endpoints also supply broad FII/DII activity and option-chain open interest. They do not include every official filing, auditor opinion, related-party forensic check, promoter pledge, customer concentration, delivery history, or management-quality assessment required by ASTRA's review checklist. The system must keep the decision blocked until those sources are connected and reviewed under their licensing terms.
