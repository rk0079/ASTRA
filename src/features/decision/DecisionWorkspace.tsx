import { useEffect, useMemo, useState } from "react";
import { Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, BookmarkPlus, ChevronRight, Clock3, RefreshCw, Search, ShieldCheck, Star } from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { analyzeStockDecision, getMarketOverview, searchUpstoxInstruments, type Instrument, type InvestmentTimeframe, type MarketOverview, type StockDecision } from "../../api";
import { supabase } from "../../lib/supabase";
import "./decision.css";

const WATCHLIST_KEY = "astra.watchlist.v1";
const RECENT_KEY = "astra.recent-searches.v1";
const DECISIONS_KEY = "astra.latest-decisions.v1";
const TIMEFRAMES: { value: InvestmentTimeframe; label: string; detail: string }[] = [
  { value: "intraday", label: "Intraday", detail: "Same-day setups" },
  { value: "swing", label: "Swing", detail: "Days to weeks" },
  { value: "short_term", label: "Short term", detail: "Weeks to months" },
  { value: "long_term", label: "Long term", detail: "Months to years" },
];
const DIMENSION_LABELS: Record<string, { title: string; simple: string }> = {
  technical_strength: { title: "Price trend", simple: "Trend and price behaviour" },
  fundamental_quality: { title: "Company health", simple: "Financial quality and growth" },
  market_alignment: { title: "Market conditions", simple: "Market, sector and economy" },
  institutional_activity: { title: "Large investors", simple: "Institutional and derivatives data" },
  risk_quality: { title: "Risk", simple: "Data quality and downside checks" },
};

export function DecisionWorkspace() {
  const navigate = useNavigate();
  const { exchange: routeExchange, symbol: routeSymbol } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const isDecisionPage = Boolean(routeExchange && routeSymbol);
  const [storedWatchlist, setWatchlist] = useState<Instrument[]>(readWatchlist);
  const [recent, setRecent] = useState<Instrument[]>(readRecent);
  const [savedDecisions, setSavedDecisions] = useState<Record<string, StockDecision>>(readDecisionCache);
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [query, setQuery] = useState("");
  const [exchange, setExchange] = useState("NSE");
  const [results, setResults] = useState<Instrument[]>([]);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [routeError, setRouteError] = useState("");
  const [routeLoading, setRouteLoading] = useState(false);
  const [selected, setSelected] = useState<Instrument | null>(null);
  const [timeframe, setTimeframe] = useState<InvestmentTimeframe>(() => parseTimeframe(searchParams.get("timeframe")) ?? "swing");
  const [decision, setDecision] = useState<StockDecision | null>(null);
  const [analysisBusy, setAnalysisBusy] = useState(false);
  const [analysisError, setAnalysisError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  const watchlist = useMemo(() => storedWatchlist.filter((item) => !item.symbol.startsWith("DEMO-")), [storedWatchlist]);

  useEffect(() => {
    const requestedTimeframe = parseTimeframe(searchParams.get("timeframe"));
    if (requestedTimeframe && requestedTimeframe !== timeframe) setTimeframe(requestedTimeframe);
  }, [searchParams, timeframe]);

  useEffect(() => {
    if (!routeExchange || !routeSymbol) {
      setRouteError("");
      setRouteLoading(false);
      setSelected(null);
      return;
    }
    const matchesRoute = (item: Instrument) => item.exchange.toUpperCase() === routeExchange.toUpperCase() && item.symbol.toUpperCase() === routeSymbol.toUpperCase();
    const cached = [...readRecent(), ...readWatchlist()].find(matchesRoute);
    if (cached) {
      setSelected(cached);
      setRouteError("");
      setRouteLoading(false);
      return;
    }
    let alive = true;
    setSelected(null);
    setRouteLoading(true);
    setRouteError("");
    searchUpstoxInstruments(routeSymbol, routeExchange).then((response) => {
      if (!alive) return;
      const instrument = response.instruments.find(matchesRoute);
      if (instrument) setSelected(instrument);
      else setRouteError(`ASTRA could not find ${routeExchange}:${routeSymbol} in the current instrument list.`);
    }).catch((reason: unknown) => {
      if (alive) setRouteError(reason instanceof Error ? reason.message : "ASTRA could not load this stock review.");
    }).finally(() => alive && setRouteLoading(false));
    return () => { alive = false; };
  }, [routeExchange, routeSymbol]);

  useEffect(() => {
    let alive = true;
    getMarketOverview().then((value) => alive && setOverview(value)).catch(() => undefined);
    const loadPreferences = async () => {
      if (!supabase) return;
      const { data: sessionData } = await supabase.auth.getSession();
      if (!sessionData.session?.user.id) return;
      const { data } = await supabase.from("user_preferences").select("preference_key,value").in("preference_key", ["watchlist.v1", "search_history.v1", "decision_history.v1"]);
      if (!alive || !data) return;
      const prefs = new Map(data.map((item) => [item.preference_key, item.value]));
      const cloudWatchlist = prefs.get("watchlist.v1");
      const cloudRecent = prefs.get("search_history.v1");
      const cloudDecisions = prefs.get("decision_history.v1");
      if (Array.isArray(cloudWatchlist)) setWatchlist(cloudWatchlist.filter(isInstrument));
      if (Array.isArray(cloudRecent)) {
        const next = cloudRecent.filter(isInstrument).slice(0, 6);
        setRecent(next);
        writeJson(RECENT_KEY, next);
      }
      if (cloudDecisions && typeof cloudDecisions === "object" && !Array.isArray(cloudDecisions)) {
        const next = cloudDecisions as Record<string, StockDecision>;
        setSavedDecisions(next);
        writeJson(DECISIONS_KEY, next);
      }
    };
    void loadPreferences();
    const subscription = supabase?.auth.onAuthStateChange(() => window.setTimeout(() => void loadPreferences(), 0));
    return () => { alive = false; subscription?.data.subscription.unsubscribe(); };
  }, []);

  useEffect(() => {
    const cleaned = query.trim();
    if (cleaned.length < 2) {
      setResults([]);
      setSearchError("");
      setSearchBusy(false);
      return;
    }
    let alive = true;
    setSearchBusy(true);
    setSearchError("");
    const timer = window.setTimeout(() => {
      searchUpstoxInstruments(cleaned, exchange).then((response) => {
        if (alive) setResults(response.instruments.slice(0, 8));
      }).catch((reason: unknown) => {
        if (alive) {
          setResults([]);
          setSearchError(reason instanceof Error ? reason.message : "Stock search is unavailable right now.");
        }
      }).finally(() => alive && setSearchBusy(false));
    }, 300);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [query, exchange]);

  useEffect(() => {
    if (!selected) {
      setDecision(null);
      return;
    }
    let alive = true;
    setDecision(null);
    setAnalysisError("");
    setAnalysisBusy(true);
    analyzeStockDecision(selected, timeframe).then((value) => {
      if (!alive) return;
      setDecision(value);
      setSavedDecisions((current) => {
        const next = { ...current, [value.instrument_id]: value };
        writeJson(DECISIONS_KEY, next);
        void savePreference("decision_history.v1", Object.fromEntries(Object.entries(next).slice(-20)));
        return next;
      });
    }).catch((reason: unknown) => {
      if (alive) setAnalysisError(reason instanceof Error ? reason.message : "ASTRA could not complete this review.");
    }).finally(() => alive && setAnalysisBusy(false));
    return () => { alive = false; };
  }, [selected, timeframe, refreshKey]);

  function chooseInstrument(instrument: Instrument) {
    setSelected(instrument);
    setRouteError("");
    setQuery("");
    setResults([]);
    setSearchError("");
    const next = [instrument, ...recent.filter((item) => instrumentId(item) !== instrumentId(instrument))].slice(0, 6);
    setRecent(next);
    writeJson(RECENT_KEY, next);
    void savePreference("search_history.v1", next);
    const params = new URLSearchParams(searchParams);
    params.set("timeframe", timeframe);
    navigate(`/stock/${encodeURIComponent(instrument.exchange)}/${encodeURIComponent(instrument.symbol)}?${params.toString()}`);
  }

  function chooseTimeframe(value: InvestmentTimeframe) {
    setTimeframe(value);
    if (isDecisionPage) {
      const params = new URLSearchParams(searchParams);
      params.set("timeframe", value);
      setSearchParams(params, { replace: true });
    }
  }

  async function addToWatchlist(instrument: Instrument) {
    const next = [instrument, ...watchlist.filter((item) => instrumentId(item) !== instrumentId(instrument))].slice(0, 50);
    setWatchlist(next);
    writeJson(WATCHLIST_KEY, next);
    if (supabase) {
      const { data } = await supabase.auth.getSession();
      const userId = data.session?.user.id;
      if (userId) {
        const { error } = await supabase.from("user_preferences").upsert(
          { user_id: userId, preference_key: "watchlist.v1", value: next },
          { onConflict: "user_id,preference_key" },
        );
        if (error) setAnalysisError("Added on this device. ASTRA could not save the watchlist to your account.");
      }
    }
  }

  const activeTimeframe = TIMEFRAMES.find((item) => item.value === timeframe)!;
  const isSaved = Boolean(selected && watchlist.some((item) => instrumentId(item) === instrumentId(selected)));

  return <div className="decision-home">
    <section className={"decision-welcome" + (isDecisionPage ? " compact" : "")}>
      <div className="decision-welcome-copy"><span className="eyebrow">ASTRA · STOCK DECISIONS</span><h1>{isDecisionPage ? "Your stock decision" : "Make your next stock decision with clarity."}</h1><p>{isDecisionPage ? "A plain-language summary of the verified evidence, risks and open checks." : "Search a company. ASTRA checks the available evidence and explains what it can—and cannot—conclude."}</p></div>
      <div className="decision-trust-note"><ShieldCheck size={17} /><span>Research only<br /><strong>No orders are placed</strong></span></div>
    </section>

    <section className="decision-search-panel" aria-label="Search stocks">
      <label className="decision-search-label" htmlFor="astra-stock-search">What stock are you researching?</label>
      <div className="decision-search-row">
        <div className="decision-search-box"><Search size={19} /><input id="astra-stock-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Company name or NSE/BSE symbol" autoComplete="off" /><select aria-label="Exchange" value={exchange} onChange={(event) => setExchange(event.target.value)}><option value="NSE">NSE</option><option value="BSE">BSE</option></select></div>
        <span className="decision-search-state">{searchBusy ? "Searching…" : "Upstox personal feed"}</span>
      </div>
      {searchError && <p className="decision-inline-error" role="alert"><AlertTriangle size={14} />{searchError}{/401|sign in/i.test(searchError) && <> <Link to="/settings">Sign in</Link></>}</p>}
      {results.length > 0 && <div className="decision-suggestions" role="listbox" aria-label="Stock suggestions">{results.map((item) => <button key={instrumentId(item)} role="option" aria-selected="false" onClick={() => chooseInstrument(item)}><span><strong>{item.symbol}</strong><small>{item.name}</small></span><em>{item.exchange} · {item.isin ? "Equity" : "Instrument"}</em><ChevronRight size={15} /></button>)}</div>}
      {query.trim().length >= 2 && !searchBusy && !searchError && results.length === 0 && <p className="decision-search-empty">No matching instruments. Try a company name or exchange symbol.</p>}
      <div className="decision-timeframes" role="group" aria-label="Investment timeframe">{TIMEFRAMES.map((item) => <button key={item.value} type="button" className={timeframe === item.value ? "selected" : ""} aria-pressed={timeframe === item.value} onClick={() => chooseTimeframe(item.value)}><strong>{item.label}</strong><small>{item.detail}</small></button>)}</div>
    </section>

    {selected ? <>
      <section className="decision-context-bar"><div><button className="decision-back-button" onClick={() => navigate("/")}>← All stocks</button><span className="decision-separator">·</span><span className="decision-context-symbol">{selected.symbol}</span><span>{selected.name}</span><span className="decision-exchange-pill">{selected.exchange}</span><span className="decision-separator">·</span><span>{activeTimeframe.label}</span></div><div className="decision-context-actions"><button className="decision-action-button" onClick={() => void addToWatchlist(selected)} disabled={isSaved}>{isSaved ? <Star size={15} fill="currentColor" /> : <BookmarkPlus size={15} />}{isSaved ? "In watchlist" : "Add to watchlist"}</button><button className="decision-action-button" onClick={() => setRefreshKey((value) => value + 1)} disabled={analysisBusy}><RefreshCw size={14} className={analysisBusy ? "spin-icon" : ""} />Recheck</button></div></section>
      {analysisError && <div className="decision-inline-error decision-request-error" role="alert"><AlertTriangle size={14} />{analysisError}</div>}
      <section className="decision-result-grid">
        <article className="decision-verdict-card">
          <div className="decision-card-overline"><span>ASTRA ASSESSMENT</span><span className="decision-verdict-state">{analysisBusy ? "REVIEWING EVIDENCE" : analysisError && !decision ? "DATA REQUEST FAILED" : decision?.validation_status === "blocked" ? "DATA QUALITY GATE" : decision?.validation_status === "research_only" ? "RULE-BASED · RESEARCH ONLY" : "READY"}</span></div>
          {analysisBusy ? <div className="decision-loading"><span className="decision-loading-dot" />Checking timestamped market and company evidence…</div> : decision ? <>
            <div className="decision-verdict-layout"><div><h2 className={`decision-verdict-text ${decision.verdict === "BUY" ? "buy" : decision.verdict === "SELL / EXIT" ? "sell" : decision.verdict === "WAIT" ? "wait" : "insufficient"}`}>{decision.verdict}</h2><p className="decision-explanation">{decision.explanation}</p></div><div className="decision-score-meter" aria-label={decision.decision_score === null ? "Decision score unavailable" : `Decision score ${decision.decision_score} out of 100`}><span>{decision.decision_score ?? "—"}</span><small>{decision.decision_score === null ? "NOT SCORED" : "DECISION SCORE"}<i className="decision-score-track"><i style={{ width: decision.decision_score === null ? "0%" : `${decision.decision_score}%` }} /></i></small></div></div>
            <div className="decision-price-row"><div><small>{decision.data_quality.simulated ? "Simulated price" : "Latest traded price"}</small><strong>{decision.latest_price === null ? "Unavailable" : formatINR(decision.latest_price)}</strong></div><div className={changeClass(decision.daily_change_percent)}><small>Latest daily move</small><strong>{formatPercent(decision.daily_change_percent)}</strong></div><div><small>Market data time</small><strong>{formatTime(decision.market_data_as_of)}</strong></div><div><small>Data source</small><strong>{decision.data_quality.simulated ? "Simulated" : decision.data_quality.provider}</strong></div></div>
            <div className="decision-gate-note"><AlertTriangle size={15} /><span><strong>Suggested next step:</strong> {decision.suggested_action}</span></div>
            <div className="decision-quick-evidence"><div><strong>Supporting evidence</strong>{decision.positive_factors.slice(0, 2).length ? <ul>{decision.positive_factors.slice(0, 2).map((factor, index) => <li key={index}>{factor}</li>)}</ul> : <p>No bullish technical rules are active.</p>}</div><div><strong>Main risks</strong>{decision.negative_factors.slice(0, 1).length ? <ul>{decision.negative_factors.slice(0, 1).map((factor, index) => <li key={index}>{factor}</li>)}</ul> : <p>{decision.missing_evidence[0] ?? "No risk checks are currently recorded."}</p>}</div></div>
            {decision.invalidation_conditions[0] && <p className="decision-change-condition"><strong>Reassess when:</strong> {decision.invalidation_conditions[0]}</p>}
          </> : <div className="decision-loading">{analysisError ? "ASTRA could not complete this review. Follow the provider message above, then select Recheck." : selected ? "Loading the evidence review…" : "Choose a stock to start a review."}</div>}
        </article>
        <article className="decision-score-card"><div className="decision-card-heading"><div><span className="eyebrow">WHAT ASTRA CHECKS</span><h2>Decision factors</h2></div><Activity size={17} /></div><div className="decision-dimensions">{decision ? Object.entries(decision.score_components).map(([key, component]) => {
          const labels = DIMENSION_LABELS[key] ?? { title: key, simple: key };
          return <div className="decision-dimension" key={key}><div className="decision-dimension-mark" aria-hidden="true" /><div className="decision-dimension-copy"><strong>{labels.title}</strong><small>{labels.simple}</small><p>{component.explanation}</p>{component.evidence.length > 0 && <details className="decision-dimension-detail"><summary>Evidence ({component.evidence.length})</summary><ul>{component.evidence.map((item, index) => <li key={index}>{item}</li>)}</ul></details>}{component.missing_data.length > 0 && <details className="decision-dimension-detail missing"><summary>Still missing ({component.missing_data.length})</summary><ul>{component.missing_data.map((item, index) => <li key={index}>{item}</li>)}</ul></details>}</div><span className={`decision-dimension-status ${component.state}`}>{component.score !== null ? `${component.score}/100` : component.state === "available" ? "Evidence available" : component.state === "partial" ? "Partial evidence" : "Unavailable"}</span></div>;
        }) : <div className="decision-dimensions-empty">{analysisError ? "Dimension scores are unavailable because the market-data request failed." : selected ? "Loading analysis dimensions…" : "Analysis dimensions will appear here after a stock is selected."}</div>}</div><p className="decision-score-footnote">A score is not a probability of profit. ASTRA leaves it blank until the combined scoring model is validated.</p></article>
      </section>

      {decision?.technical_scenario && <section className="decision-scenario-card">
        <div className="decision-scenario-heading"><div><span className="eyebrow">TECHNICAL SCENARIOS · RESEARCH ONLY</span><h2>Targets and breakout levels</h2></div><span className={`decision-scenario-direction ${decision.technical_scenario.direction.toLowerCase()}`}>{decision.technical_scenario.direction === "NONE" ? "NO DIRECTIONAL SETUP" : decision.technical_scenario.direction}</span></div>
        <p className="decision-scenario-summary">{decision.technical_scenario.explanation}</p>
        {(decision.technical_scenario.entry_reference !== null || decision.technical_scenario.target_1 !== null || decision.technical_scenario.stop_reference !== null) ? <div className="decision-scenario-prices">
          <div><small>Scenario reference</small><strong>{formatScenarioPrice(decision.technical_scenario.entry_reference)}</strong></div>
          <div><small>First ATR target</small><strong>{formatScenarioPrice(decision.technical_scenario.target_1)}</strong></div>
          <div><small>Extended ATR target</small><strong>{formatScenarioPrice(decision.technical_scenario.target_2)}</strong></div>
          <div><small>Scenario invalidation</small><strong>{formatScenarioPrice(decision.technical_scenario.stop_reference)}</strong></div>
        </div> : <p className="decision-scenario-no-target">No directional technical rule is active, so ASTRA has not set an entry or target.</p>}
        <div className="decision-breakout-grid">
          {([["UPSIDE BREAKOUT", decision.technical_scenario.upside_breakout], ["DOWNSIDE BREAK", decision.technical_scenario.downside_breakout]] as const).map(([label, item]) => <article className="decision-breakout-tile" key={label}>
            <div><strong>{label}</strong><span className={`decision-breakout-state ${item.state}`}>{breakoutStateLabel(item.state)}</span></div>
            <small>Trigger level</small><strong className="decision-breakout-level">{formatScenarioPrice(item.level)}</strong>
            <p>{item.condition}</p>
            <span className="decision-breakout-probability">Volume confirmation: {item.volume_confirmed === null ? "unavailable" : item.volume_confirmed ? "met" : "not met"}</span>
            <span className="decision-breakout-probability">Breakout chance: {item.probability_percent === null ? "not validated" : `${item.probability_percent.toFixed(1)}%`}</span>
            <small>{item.probability_note}</small>
          </article>)}
        </div>
        <p className="decision-scenario-limit">{decision.technical_scenario.limitation} {decision.technical_scenario.risk_reward_to_target_2 !== null && `Target 2 scenario is ${decision.technical_scenario.risk_reward_to_target_2.toFixed(1)}R from the reference.`}</p>
      </section>}

      {decision?.next_candle_outlook && <section className="decision-candle-outlook">
        <div className="decision-candle-outlook-heading">
          <div><span className="eyebrow">COMPLETED-CANDLE RESEARCH · NO PROBABILITY</span><h2>Next candle outlook</h2><p>{decision.next_candle_outlook.horizon} · data through {formatTime(decision.next_candle_outlook.as_of)}</p></div>
          <span className={`decision-candle-bias ${decision.next_candle_outlook.bias === "UP BIAS" ? "up" : decision.next_candle_outlook.bias === "DOWN BIAS" ? "down" : decision.next_candle_outlook.bias === "NEUTRAL" ? "neutral" : "unavailable"}`}>{decision.next_candle_outlook.bias}</span>
        </div>
        <p className="decision-candle-outlook-explanation">{decision.next_candle_outlook.explanation}</p>
        <div className="decision-candle-outlook-grid">
          <div><small>Rule votes · up / down</small><strong>{decision.next_candle_outlook.bullish_rules} / {decision.next_candle_outlook.bearish_rules}</strong></div>
          <div><small>Last completed close</small><strong>{formatScenarioPrice(decision.next_candle_outlook.last_close)}</strong></div>
          <div><small>ATR reference band</small><strong>{decision.next_candle_outlook.range_reference_low === null || decision.next_candle_outlook.range_reference_high === null ? "Unavailable" : `${formatScenarioPrice(decision.next_candle_outlook.range_reference_low)} – ${formatScenarioPrice(decision.next_candle_outlook.range_reference_high)}`}</strong></div>
        </div>
        {decision.next_candle_outlook.evidence.length > 0 && <details className="decision-candle-evidence"><summary>Active candle rules ({decision.next_candle_outlook.evidence_count})</summary><ul>{decision.next_candle_outlook.evidence.map((item, index) => <li key={index}>{item}</li>)}</ul></details>}
        <p className="decision-candle-outlook-limit">{decision.next_candle_outlook.range_method} {decision.next_candle_outlook.limitation}</p>
      </section>}

      {decision && <section className="decision-explain-grid">
        <article className="decision-explain-card"><span className="eyebrow">WHY ASTRA SAYS THIS</span><h2>What the evidence shows</h2><div className="decision-factor-columns"><div><h3><ArrowUpRight size={15} />Positive evidence</h3>{decision.positive_factors.length ? <ul>{decision.positive_factors.map((factor, index) => <li key={index}>{factor}</li>)}</ul> : <p>No verified positive factor is available yet.</p>}</div><div><h3><ArrowDownRight size={15} />Risks and negatives</h3>{decision.negative_factors.length ? <ul>{decision.negative_factors.map((factor, index) => <li key={index}>{factor}</li>)}</ul> : <p>No verified negative factor is available yet.</p>}</div></div></article>
        <article className="decision-explain-card decision-action-plan"><span className="eyebrow">DECISION QUALITY</span><h2>{decision.missing_evidence.length ? `${decision.missing_evidence.length} checks still open` : "Evidence review"}</h2><p>Entry, target and stop references appear only when valid candles and ATR support a technical scenario. They are not guaranteed price targets. No order is submitted.</p><div className="decision-quality-line"><Clock3 size={14} />{decision.data_quality.state === "available" ? "Market series passed basic freshness and quality checks." : "Market data is incomplete, simulated, stale or failed a quality check."}</div></article>
      </section>}

      {decision && <details className="decision-evidence-details"><summary><span>See missing checks and source details</span><ChevronRight size={16} /></summary><div className="decision-evidence-content"><div><h3>Required evidence still missing</h3>{decision.missing_evidence.length ? <ul>{decision.missing_evidence.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>No missing evidence is currently recorded.</p>}</div><div><h3>Data sources</h3>{decision.data_sources.map((source, index) => <div className="decision-source-row" key={`${source.name}-${index}`}><strong>{source.name}</strong><span>{formatTime(source.as_of)}</span>{source.reference && <a href={source.reference} target="_blank" rel="noreferrer">Source docs</a>}</div>)}<p className="decision-quality-caption">Data quality: {decision.data_quality.state}. {decision.data_quality.reasons.join(" ") || "No quality warnings."}</p><p className="decision-quality-caption">Model {decision.model_version} · {formatTime(decision.analysis_timestamp)} · {decision.validation_status}</p></div><div><h3>What could change the assessment</h3><ul>{decision.invalidation_conditions.map((item, index) => <li key={index}>{item}</li>)}</ul></div></div></details>}
    </> : isDecisionPage ? <section className="decision-route-state" role={routeError ? "alert" : "status"}>{routeLoading ? <><span className="decision-loading-dot" />Loading this stock's decision…</> : <><AlertTriangle size={16} />{routeError || "Stock review unavailable."}<button className="decision-action-button" onClick={() => navigate("/")}>Back to search</button></>}</section> : <>
      <section className="decision-market-overview"><div className="decision-section-heading"><div><span className="eyebrow">MARKET OVERVIEW</span><h2>Today at a glance</h2></div><span>{overview?.provider_state === "available" ? "Upstox connected" : overview?.provider_state === "degraded" ? "Some quotes unavailable" : "Quotes unavailable"}</span></div><div className="decision-index-grid">{(overview?.indices ?? [{ name: "NIFTY 50", price: null, change_percent: null, state: "unavailable" as const }, { name: "SENSEX", price: null, change_percent: null, state: "unavailable" as const }, { name: "BANK NIFTY", price: null, change_percent: null, state: "unavailable" as const }, { name: "INDIA VIX", price: null, change_percent: null, state: "unavailable" as const }]).map((index) => <article key={index.name}><small>{index.name}</small><strong>{index.price === null ? "—" : formatINR(index.price)}</strong><span className={changeClass(index.change_percent)}>{formatPercent(index.change_percent)}</span><em>{index.state === "available" ? "LAST TRADED" : "QUOTE UNAVAILABLE"}</em></article>)}</div><div className="decision-market-meta"><span>Market session: <strong>{overview?.market_session?.state ?? "unknown"}</strong></span><span>Quote retrieval: <strong>{formatTime(overview?.as_of ?? null)}</strong></span><span>Breadth: <strong>unavailable</strong></span></div><p className="decision-market-note">These are last traded values, not a live streaming quote; Upstox's LTP response does not include the exchange trade timestamp. Market breadth is not connected, and the exchange holiday calendar is unverified.</p></section>
      <section className="decision-lists-grid"><article className="decision-list-card"><div className="decision-section-heading"><div><span className="eyebrow">YOUR STOCKS</span><h2>Watchlist</h2></div><Star size={16} /></div>{watchlist.length ? <div className="decision-stock-list">{watchlist.slice(0, 8).map((item) => <button key={instrumentId(item)} onClick={() => chooseInstrument(item)}><span><strong>{item.symbol}</strong><small>{item.name}</small></span><span className="decision-watch-verdict">{savedDecisions[instrumentId(item)]?.verdict ?? "Review stock"}</span><ChevronRight size={14} /></button>)}</div> : <div className="decision-list-empty">Search a stock above and add it to your watchlist. ASTRA will keep the latest verdict here.</div>}</article><article className="decision-list-card"><div className="decision-section-heading"><div><span className="eyebrow">ON THIS DEVICE</span><h2>Recently analysed</h2></div><Clock3 size={16} /></div>{recent.length ? <div className="decision-stock-list">{recent.map((item) => <button key={instrumentId(item)} onClick={() => chooseInstrument(item)}><span><strong>{item.symbol}</strong><small>{item.name}</small></span><span className="decision-watch-verdict">{savedDecisions[instrumentId(item)]?.verdict ?? "Review again"}</span><ChevronRight size={14} /></button>)}</div> : <div className="decision-list-empty">Your recent stock reviews will appear here.</div>}</article></section>
    </>}

    <section className="decision-advanced-links"><details><summary><span>Advanced research</span><ChevronRight size={16} /></summary><div>{[
      ["/technical", "Technical analysis"], ["/fundamentals", "Fundamental analysis"], ["/research", "Financial forensics"], ["/news", "News and events"], ["/institutional", "Institutional activity"], ["/derivatives", "Derivatives intelligence"], ["/macro", "Macro and sector"], ["/quant", "Quantitative research"], ["/forecasts", "Price forecasts"], ["/probabilities", "Probability analysis"], ["/risk", "Risk analysis"], ["/accuracy", "Prediction accuracy"],
    ].map(([href, label]) => <Link key={href} to={href}><span>{label}</span><ChevronRight size={13} /></Link>)}</div></details></section>
    <footer className="decision-disclaimer">ASTRA provides research information, not personal financial advice. Market signals are informational only; live order execution is disabled.</footer>
  </div>;
}

async function savePreference(key: string, value: unknown) {
  if (!supabase) return;
  const { data } = await supabase.auth.getSession();
  const userId = data.session?.user.id;
  if (!userId) return;
  await supabase.from("user_preferences").upsert(
    { user_id: userId, preference_key: key, value },
    { onConflict: "user_id,preference_key" },
  );
}

function instrumentId(value: Instrument) { return value.isin ?? value.provider_symbol ?? `${value.exchange}:${value.symbol}`; }
function isInstrument(value: unknown): value is Instrument { return !!value && typeof value === "object" && typeof (value as Instrument).symbol === "string" && typeof (value as Instrument).name === "string"; }
function parseTimeframe(value: string | null): InvestmentTimeframe | null { return TIMEFRAMES.some((item) => item.value === value) ? value as InvestmentTimeframe : null; }
function readJson<T>(key: string, fallback: T): T { try { const value: unknown = JSON.parse(localStorage.getItem(key) ?? "null"); return value === null ? fallback : value as T; } catch { return fallback; } }
function readWatchlist() { const value = readJson<unknown>(WATCHLIST_KEY, []); return Array.isArray(value) ? value.filter(isInstrument) : []; }
function readRecent() { const value = readJson<unknown>(RECENT_KEY, []); return Array.isArray(value) ? value.filter(isInstrument) : []; }
function readDecisionCache() { return readJson<Record<string, StockDecision>>(DECISIONS_KEY, {}); }
function writeJson(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* local history is optional */ } }
function formatINR(value: number) { return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(value); }
function formatScenarioPrice(value: number | null) { return value === null ? "—" : formatINR(value); }
function breakoutStateLabel(value: string) { return value === "confirmed" ? "TRIGGERED" : value === "near" ? "NEAR LEVEL" : value === "not_triggered" ? "NOT TRIGGERED" : "UNAVAILABLE"; }
function formatPercent(value: number | null) { return value === null ? "Unavailable" : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`; }
function changeClass(value: number | null) { return value === null ? "" : value > 0 ? "decision-positive" : value < 0 ? "decision-negative" : ""; }
function formatTime(value: string | null) { if (!value) return "Unavailable"; const date = new Date(value); return Number.isNaN(date.getTime()) ? "Unavailable" : date.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }); }
