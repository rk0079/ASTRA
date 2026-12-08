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
  provider_state: Availability;
  provider_reason: string | null;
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
  fundamental_status?: "pending" | "complete";
  fundamental_bias?: "pending" | "positive" | "neutral" | "negative";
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
    source: "official_filings";
    complete: boolean;
    required_checks: { id: string; label: string }[];
    items: { symbol: string; exchange: string; state: "pending" | "complete"; bias: "pending" | "positive" | "neutral" | "negative"; positive_count: number; negative_count: number; neutral_count: number; verified_at: string | null }[];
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
export const validateInstruments = (instruments: Instrument[]) => request<{
  valid: boolean;
  validated_count: number;
  errors: { row: number; symbol: string; error: string }[];
  instruments: Instrument[];
  provenance_note: string;
}>("/api/v1/market/instruments/validate", { method: "POST", body: JSON.stringify({ instruments }) });


