import { supabase } from "./lib/supabase";

export type Availability = "available" | "unavailable" | "degraded";

export interface MarketIndex {
  name: string;
  symbol: string;
  price: number | null;
  change_percent: number | null;
  state: Availability;
  reason: string | null;
  source: string | null;
  as_of: string | null;
}

export interface MarketOverview {
  as_of: string;
  as_of_basis?: string;
  provider_state: Availability;
  provider_reason: string | null;
  market_session?: { state: string; reason: string | null };
  breadth?: { state: Availability; reason: string | null };
  indices: MarketIndex[];
}

export interface SystemStatus {
  api: Availability;
  database: Availability;
  market_data: Availability;
  openai: Availability;
  live_execution: "disabled";
  reasons: string[];
  demo_data?: "simulated" | "unavailable";
}

export interface Instrument {
  symbol: string;
  name: string;
  exchange: string;
  provider_symbol?: string;
  instrument_token?: string | null;
  isin?: string | null;
  source?: string;
  source_as_of?: string | null;
}

export interface Signal {
  id: string;
  instrument: string;
  exchange: string;
  strategy_key: string;
  strategy_name: string;
  direction: "BULLISH" | "BEARISH" | "HOLD" | "NO_TRADE";
  technical_direction?: "BULLISH" | "BEARISH" | "HOLD" | "NO_TRADE";
  fundamental_status?: "pending" | "partial" | "complete" | "unavailable";
  fundamental_bias?: "pending" | "incomplete" | "positive" | "neutral" | "negative";
  fundamental_coverage?: number;
  entry_reference: number | null;
  stop_reference: number | null;
  target_reference: number | null;
  risk_reward_ratio: number | null;
  indicator_values: Record<string, number | null>;
  signal_timestamp: string | null;
  data_timestamp: string | null;
  evidence_score: number;
  score_label: string;
  explanation: string;
  simulated: boolean;
  source: string;
}

export interface RiskCheck {
  signal_id: string;
  eligible: boolean;
  execution_mode: "paper" | "disabled";
  live_execution: "disabled";
  quantity: number;
  estimated_exposure: number;
  data_age_seconds: number | null;
  vetoes: string[];
}

export interface ScanRow {
  instrument: Instrument;
  price: number | null;
  change_percent: number | null;
  volume: number | null;
  rsi14: number | null;
  ema_alignment: string;
  data_timestamp: string | null;
  quality: { usable: boolean; stale: boolean; reasons: string[]; missing_count: number; duplicate_count: number; invalid_count: number };
  simulated: boolean;
  provider: string;
  signals: Signal[];
  risk_checks: RiskCheck[];
  fundamental_summary: FundamentalSummary;
}

export interface FundamentalSummary {
  state: "pending" | "partial" | "complete" | "unavailable";
  completed_checks: number;
  total_checks: number;
  coverage_percent: number;
  bias: "pending" | "incomplete" | "positive" | "neutral" | "negative";
  signal_gate: string;
  missing_checks: string[];
  message: string;
}

export interface FundamentalMetric {
  label: string;
  value: number | string | null;
  unit?: string;
  period?: string | null;
  sector_value?: number | string | null;
  source_endpoint?: string;
}

export interface FundamentalSection {
  id: string;
  label: string;
  state: "partial" | "complete" | "unavailable";
  assessment: string;
  gaps: string[];
  evidence_source: string;
  findings: string[];
}

export interface FundamentalReport {
  instrument: Instrument;
  provider: string;
  retrieved_at: string | null;
  reporting_basis: string;
  provider_notice: string;
  company_profile: string | null;
  sector: string | null;
  summary: FundamentalSummary;
  sections: FundamentalSection[];
  metrics: FundamentalMetric[];
  findings: string[];
  corporate_actions: { name: string; date: string | null; amount: number | string | null; ratio: string | null; details: { name?: string; value?: string }[] }[];
  competitors: { instrument_key?: string; company_profile?: string; sector?: string }[];
  endpoint_status: Record<string, { state: string; reason: string | null; source_url: string | null }>;
  sources: Record<string, string>;
}

export type InvestmentTimeframe = "intraday" | "swing" | "short_term" | "long_term";
export type DecisionVerdict = "STRONG BUY" | "BUY" | "WAIT" | "AVOID" | "SELL / EXIT" | "INSUFFICIENT DATA";

export interface DecisionScoreComponent {
  score: number | null;
  state: "available" | "partial" | "unavailable";
  explanation: string;
  evidence: string[];
  missing_data: string[];
}

export interface StockDecision {
  instrument_id: string;
  symbol: string;
  company_name: string;
  exchange: string;
  timeframe: InvestmentTimeframe;
  verdict: DecisionVerdict;
  latest_price: number | null;
  daily_change_percent: number | null;
  market_data_as_of: string | null;
  decision_score: number | null;
  score_components: Record<string, DecisionScoreComponent>;
  explanation: string;
  suggested_action: string;
  positive_factors: string[];
  negative_factors: string[];
  missing_evidence: string[];
  next_candle_outlook: {
    method_version: "completed-candle-rules-v1";
    state: "available" | "unavailable";
    horizon: "next 15-minute candle" | "next daily candle";
    bias: "UP BIAS" | "DOWN BIAS" | "NEUTRAL" | "UNAVAILABLE";
    bullish_rules: number;
    bearish_rules: number;
    evidence_count: number;
    as_of: string | null;
    last_close: number | null;
    range_reference_low: number | null;
    range_reference_high: number | null;
    range_method: string;
    evidence: string[];
    explanation: string;
    limitation: string;
  };
  technical_scenario?: {
    state: "available" | "watching" | "unavailable";
    direction: "BULLISH" | "BEARISH" | "MIXED" | "NONE";
    evidence_count: number;
    entry_reference: number | null;
    stop_reference: number | null;
    target_1: number | null;
    target_2: number | null;
    risk_reward_to_target_2: number | null;
    atr14: number | null;
    method_version: "atr-range-v1";
    upside_breakout: { state: "confirmed" | "near" | "not_triggered" | "unavailable"; level: number | null; condition: string; relative_volume: number | null; volume_confirmed: boolean | null; probability_percent: number | null; probability_note: string };
    downside_breakout: { state: "confirmed" | "near" | "not_triggered" | "unavailable"; level: number | null; condition: string; relative_volume: number | null; volume_confirmed: boolean | null; probability_percent: number | null; probability_note: string };
    explanation: string;
    limitation: string;
  };
  entry_zone: { low: number; high: number } | null;
  targets: { target_1?: number; target_2?: number; target_3?: number } | null;
  stop_loss: number | null;
  risk_reward: number | null;
  suggested_holding_period: string | null;
  invalidation_conditions: string[];
  forecast_probabilities: Record<string, number> | null;
  data_quality: { state: "available" | "partial" | "unavailable"; provider: string; simulated: boolean; usable: boolean; stale: boolean; as_of: string | null; reasons: string[] };
  data_sources: { name: string; as_of: string | null; reference: string | null }[];
  analysis_timestamp: string;
  model_version: string;
  validation_status: "blocked" | "research_only" | "eligible";
}

export interface ScannerResponse {
  interval: string;
  provider: string;
  provider_state: string;
  simulated: boolean;
  market_data_label: string;
  session: { state: string; reason: string | null };
  fundamental_review: {
    state: "pending" | "partial" | "complete";
    source: "upstox_fundamentals_api";
    complete: boolean;
    required_checks: { id: string; label: string }[];
    items: { symbol: string; exchange: string; isin: string | null; state: "pending" | "partial" | "complete" | "unavailable"; bias: "pending" | "incomplete" | "positive" | "neutral" | "negative"; completed_checks: number; total_checks: number; coverage_percent: number; retrieved_at: string | null; signal_gate: string; message: string }[];
    message: string;
  };
  scanned_at: string;
  rows: ScanRow[];
}

export interface Candle {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  complete: boolean;
}

export interface CandleResponse {
  instrument: Instrument;
  interval: string;
  provider: string;
  provider_state: string;
  simulated: boolean;
  market_data_label: string;
  retrieved_at: string;
  last_candle_at: string | null;
  quality: ScanRow["quality"];
  candles: Candle[];
  indicators: Record<string, unknown>;
  latest: Candle | null;
}

export interface StrategyDefinition {
  key: string;
  name: string;
  intervals: string[];
}

export interface DataStatus {
  provider: string;
  state: string;
  simulated: boolean;
  message: string;
  checked_at: string;
  request_count: number;
  retry_count: number;
  failure_count: number;
  last_successful_update: string | null;
  real_market_feed: string;
  index_quotes: string;
  session: { state: string; reason: string | null };
  live_execution: "disabled";
}

export interface AnalysisRequest {
  instrument: string;
  data_source: string;
  data_timestamp: string;
  simulated: boolean;
  quality_usable: boolean;
  evidence: string[];
}

export interface AnalysisResponse {
  available: boolean;
  provider?: string;
  instrument?: string;
  data_source?: string;
  data_timestamp?: string;
  analysis: string | null;
  evidence?: string[];
  reason: string;
  live_execution?: "disabled";
}

const apiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body) headers.set("Content-Type", "application/json");
  if (supabase) {
    const { data } = await supabase.auth.getSession();
    if (data.session?.access_token) headers.set("Authorization", `Bearer ${data.session.access_token}`);
  }
  const response = await fetch(apiBase + path, {
    ...init,
    headers,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null;
    const detail = typeof body?.detail === "string" ? body.detail : `API returned ${response.status}`;
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const getMarketOverview = () => request<MarketOverview>("/api/v1/market/overview");
export const getSystemStatus = () => request<SystemStatus>("/api/v1/system/status");
export const getInstruments = () => request<{ instruments: Instrument[]; simulated: boolean; message: string }>("/api/v1/market/instruments");
export const getStrategies = () => request<{ strategies: StrategyDefinition[]; live_execution: "disabled" }>("/api/v1/market/strategies");
export const getDataStatus = () => request<DataStatus>("/api/v1/market/data-status");
export const getAnalysisStatus = () => request<{ provider: string; state: string; reason: string; uses_timestamped_evidence: boolean }>("/api/v1/analysis/status");
export const explainResearchContext = (payload: AnalysisRequest) => request<AnalysisResponse>("/api/v1/analysis/explain", { method: "POST", body: JSON.stringify(payload) });
export const getCandles = (symbol: string, interval: string, instrument?: Instrument) => {
  const query = new URLSearchParams({ interval, limit: "260" });
  if (instrument?.name) query.set("name", instrument.name);
  if (instrument?.exchange) query.set("exchange", instrument.exchange);
  if (instrument?.provider_symbol) query.set("provider_symbol", instrument.provider_symbol);
  if (instrument?.instrument_token) query.set("instrument_token", instrument.instrument_token);
  return request<CandleResponse>(`/api/v1/market/candles/${encodeURIComponent(symbol)}?${query}`);
};
export const searchUpstoxInstruments = (query: string, exchange: string) => {
  const params = new URLSearchParams({ query, exchange });
  return request<{ provider: "upstox"; instruments: Instrument[] }>(`/api/v1/market/search?${params}`);
};
export const getFundamentals = (instrument: Instrument, refresh = false) => {
  const isin = instrument.isin ?? instrument.provider_symbol?.split("|")[1];
  if (!isin || !/^[A-Z]{2}[A-Z0-9]{10}$/i.test(isin)) throw new Error("This instrument does not have a company ISIN for fundamental analysis.");
  const params = new URLSearchParams({
    symbol: instrument.symbol,
    name: instrument.name,
    exchange: instrument.exchange,
  });
  if (refresh) params.set("refresh", "true");
  return request<FundamentalReport>(`/api/v1/market/fundamentals/${encodeURIComponent(isin)}?${params}`);
};
export async function openMarketStream(instrumentKey: string): Promise<WebSocket> {
  if (!supabase) throw new Error("Sign in to your ASTRA account to open the personal market feed");
  const { data } = await supabase.auth.getSession();
  const accessToken = data.session?.access_token;
  if (!accessToken) throw new Error("Sign in to your ASTRA account to open the personal market feed");
  const streamBase = apiBase.replace(/^http:/, "ws:").replace(/^https:/, "wss:");
  const socket = new WebSocket(`${streamBase}/api/v1/market/stream?instrument_key=${encodeURIComponent(instrumentKey)}`);
  socket.addEventListener("open", () => socket.send(JSON.stringify({ access_token: accessToken })), { once: true });
  return socket;
}
export const scanMarket = (payload: {
  instruments: Instrument[];
  interval: string;
  capital: number;
  current_exposure: number;
  open_positions: number;
  daily_loss: number;
  risk_per_trade_fraction: number;
  max_open_positions: number;
  max_daily_loss_fraction: number;
  max_portfolio_exposure_fraction: number;
  minimum_risk_reward: number;
}) => request<ScannerResponse>("/api/v1/market/scanner", { method: "POST", body: JSON.stringify(payload) });
export const analyzeStockDecision = (instrument: Instrument, timeframe: InvestmentTimeframe) => request<StockDecision>(
  "/api/v1/decision/analyze",
  { method: "POST", body: JSON.stringify({ instrument, timeframe }) },
);
export const validateInstruments = (instruments: Instrument[]) => request<{
  valid: boolean;
  validated_count: number;
  errors: { row: number; symbol: string; error: string }[];
  instruments: Instrument[];
  provenance_note: string;
}>("/api/v1/market/instruments/validate", { method: "POST", body: JSON.stringify({ instruments }) });

