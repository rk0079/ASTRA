import { useCallback, useEffect, useMemo, useState, type ChangeEvent, type ReactNode } from "react";
import { Activity, AlertTriangle, BarChart3, Check, Database, Download, RefreshCw, Search, ShieldCheck, UploadCloud } from "lucide-react";
import {
  getCandles,
  getDataStatus,
  getInstruments,
  getMarketOverview,
  getStrategies,
  openMarketStream,
  searchUpstoxInstruments,
  scanMarket,
  validateInstruments,
  type CandleResponse,
  type DataStatus,
  type Instrument,
  type MarketOverview,
  type ScanRow,
  type Signal,
  type ScannerResponse,
  type StrategyDefinition,
} from "../../api";
import { supabase } from "../../lib/supabase";

const STORAGE_KEY = "astra.watchlist.v1";
const STRATEGY_KEY = "astra.strategies.v1";
const UPSTOX_ENABLED = (import.meta.env.VITE_MARKET_DATA_PROVIDER ?? "").toLowerCase() === "upstox";
const DEMO_DEFAULTS: Instrument[] = [
  { symbol: "DEMO-ALPHA", name: "Simulated Alpha", exchange: "SIM", source: "synthetic-demo-universe" },
  { symbol: "DEMO-BETA", name: "Simulated Beta", exchange: "SIM", source: "synthetic-demo-universe" },
  { symbol: "DEMO-GAMMA", name: "Simulated Gamma", exchange: "SIM", source: "synthetic-demo-universe" },
];
const INTERVALS = ["1d", "1h", "15m", "5m"];
const PHASE2_SECTIONS = new Set(["/", "/market", "/scanner", "/signals", "/technical", "/quant", "/strategies", "/paper-trading", "/portfolio", "/risk", "/monitoring"]);

export function isPhase2Section(path: string) {
  return PHASE2_SECTIONS.has(path);
}

export function MarketWorkspace({ section }: { section: string }) {
  const [watchlist, setWatchlist] = useState<Instrument[]>(() => personalWatchlist(readLocalWatchlist()));
  const [strategies, setStrategies] = useState<StrategyDefinition[]>([]);
  const [enabledStrategies, setEnabledStrategies] = useState<string[]>(readEnabledStrategies);
  const [scan, setScan] = useState<ScannerResponse | null>(null);
  const [candles, setCandles] = useState<CandleResponse | null>(null);
  const [dataStatus, setDataStatus] = useState<DataStatus | null>(null);
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [selectedSymbol, setSelectedSymbol] = useState(UPSTOX_ENABLED ? "" : "DEMO-ALPHA");
  const [interval, setInterval] = useState("1d");
  const [search, setSearch] = useState("");
  const [exchangeFilter, setExchangeFilter] = useState("ALL");
  const [ownerId, setOwnerId] = useState<string | null>(null);
  const [preferencesReady, setPreferencesReady] = useState(!supabase);
  const [scanBusy, setScanBusy] = useState(false);
  const [chartBusy, setChartBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saveNote, setSaveNote] = useState("");
  const [importRows, setImportRows] = useState<Instrument[]>([]);
  const [importSource, setImportSource] = useState("");
  const [importDate, setImportDate] = useState("");
  const [importMessage, setImportMessage] = useState("");
  const [providerQuery, setProviderQuery] = useState("");
  const [providerExchange, setProviderExchange] = useState("NSE");
  const [providerResults, setProviderResults] = useState<Instrument[]>([]);
  const [providerSearchMessage, setProviderSearchMessage] = useState("");
  const [providerSearchBusy, setProviderSearchBusy] = useState(false);
  const [liveQuote, setLiveQuote] = useState<{ price: number; timestamp: string } | null>(null);
  const [streamState, setStreamState] = useState<"idle" | "connecting" | "connected" | "waiting" | "error">("idle");
  const [capital, setCapital] = useState("0");
  const [exposure, setExposure] = useState("0");
  const [openPositions, setOpenPositions] = useState("0");
  const [dailyLoss, setDailyLoss] = useState("0");
  const [riskPercent, setRiskPercent] = useState("0.5");
  const [maxPositions, setMaxPositions] = useState("5");
  const [dailyLossLimit, setDailyLossLimit] = useState("2");
  const [exposureLimit, setExposureLimit] = useState("80");
  const [minimumRewardRisk, setMinimumRewardRisk] = useState("1.5");

  useEffect(() => {
    let alive = true;
    const loadWorkspaceData = () => {
      getStrategies().then((result) => {
        if (!alive) return;
        setStrategies(result.strategies);
        setEnabledStrategies((current) => current.length ? current : result.strategies.map((item) => item.key));
      }).catch((reason: unknown) => alive && setError(errorText(reason)));
      getDataStatus().then((result) => alive && setDataStatus(result)).catch(() => undefined);
      getMarketOverview().then((result) => alive && setOverview(result)).catch(() => undefined);
      getInstruments().then((result) => {
        if (!alive) return;
        if (!result.simulated) setWatchlist((current) => personalWatchlist(current));
        else if (!readLocalWatchlist().length) setWatchlist(result.instruments);
      }).catch(() => undefined);
    };
    loadWorkspaceData();
    // Supabase auth callbacks run inside its auth lock. Defer API calls so their
    // getSession() checks cannot wait on the callback that invoked them.
    const subscription = supabase?.auth.onAuthStateChange(() => {
      window.setTimeout(loadWorkspaceData, 0);
    });
    return () => { alive = false; subscription?.data.subscription.unsubscribe(); };
  }, []);

  useEffect(() => {
    const client = supabase;
    if (!client) return;
    let alive = true;
    const loadPreference = async (userId: string | null) => {
      setOwnerId(userId);
      if (!userId) {
        setWatchlist(personalWatchlist(readLocalWatchlist()));
        setPreferencesReady(true);
        return;
      }
      setPreferencesReady(false);
      setWatchlist(UPSTOX_ENABLED ? [] : DEMO_DEFAULTS);
      const { data, error: preferenceError } = await client
        .from("user_preferences")
        .select("value")
        .eq("preference_key", "watchlist.v1")
        .maybeSingle();
      if (!alive) return;
      if (preferenceError) {
        setSaveNote("Could not load the account watchlist; using this device's local list.");
        setWatchlist(personalWatchlist(readLocalWatchlist()));
      } else if (Array.isArray(data?.value)) {
        setWatchlist(data.value.filter(isInstrument));
      } else {
        setWatchlist(UPSTOX_ENABLED ? [] : DEMO_DEFAULTS);
      }
      setPreferencesReady(true);
    };
    client.auth.getSession().then(({ data }) => loadPreference(data.session?.user.id ?? null));
    const { data } = client.auth.onAuthStateChange((_event, session) => {
      window.setTimeout(() => { void loadPreference(session?.user.id ?? null); }, 0);
    });
    return () => { alive = false; data.subscription.unsubscribe(); };
  }, []);

  useEffect(() => {
    if (!preferencesReady) return;
    const client = supabase;
    if (!ownerId || !client) {
      writeLocalWatchlist(watchlist);
      return;
    }
    let alive = true;
    void client.from("user_preferences").upsert(
      { user_id: ownerId, preference_key: "watchlist.v1", value: watchlist },
      { onConflict: "user_id,preference_key" },
    ).then(({ error: preferenceError }) => {
      if (!alive || !preferenceError) return;
      writeLocalWatchlist(watchlist);
      setSaveNote("Account preference save failed; this list is saved on this device only.");
    });
    return () => { alive = false; };
  }, [watchlist, ownerId, preferencesReady]);

  useEffect(() => {
    try { localStorage.setItem(STRATEGY_KEY, JSON.stringify(enabledStrategies)); } catch { /* local preference is optional */ }
  }, [enabledStrategies]);

  const runScan = useCallback(async () => {
    if (!watchlist.length) {
      setScan(null);
      setError(UPSTOX_ENABLED ? "Search Upstox and add an instrument to your watchlist first." : "Your watchlist is empty.");
      return;
    }
    setScanBusy(true);
    setError("");
    try {
      const result = await scanMarket({
        instruments: watchlist,
        interval,
        capital: numberValue(capital),
        current_exposure: numberValue(exposure),
        open_positions: Math.max(0, Math.floor(numberValue(openPositions))),
        daily_loss: numberValue(dailyLoss),
        risk_per_trade_fraction: numberValue(riskPercent) / 100,
        max_open_positions: Math.max(1, Math.floor(numberValue(maxPositions))),
        max_daily_loss_fraction: numberValue(dailyLossLimit) / 100,
        max_portfolio_exposure_fraction: numberValue(exposureLimit) / 100,
        minimum_risk_reward: numberValue(minimumRewardRisk),
      });
      setScan(result);
      if (!result.rows.some((row) => row.instrument.symbol === selectedSymbol) && result.rows[0]) setSelectedSymbol(result.rows[0].instrument.symbol);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setScanBusy(false);
    }
  }, [watchlist, interval, capital, exposure, openPositions, dailyLoss, riskPercent, maxPositions, dailyLossLimit, exposureLimit, minimumRewardRisk, selectedSymbol]);

  useEffect(() => {
    if (preferencesReady) void runScan();
    }, [preferencesReady, interval, watchlist]);

  const selectedInstrument = useMemo(
    () => watchlist.find((instrument) => instrument.symbol === selectedSymbol) ?? scan?.rows.find((row) => row.instrument.symbol === selectedSymbol)?.instrument ?? watchlist[0] ?? null,
    [watchlist, selectedSymbol, scan],
  );

  useEffect(() => {
    let alive = true;
    let socket: WebSocket | null = null;
    setLiveQuote(null);
    if (!preferencesReady) {
      setChartBusy(false);
      return () => { alive = false; };
    }
    if (!selectedInstrument) {
      setCandles(null);
      setStreamState("idle");
      setChartBusy(false);
      return () => { alive = false; };
    }
    setChartBusy(true);
    getCandles(selectedInstrument.symbol, interval, selectedInstrument)
      .then(async (result) => {
        if (!alive) return;
        setCandles(result);
        if (result.provider === "upstox" && selectedInstrument.provider_symbol) {
          setStreamState("connecting");
          socket = await openMarketStream(selectedInstrument.provider_symbol);
          if (!alive) {
            socket.close();
            return;
          }
          socket.onopen = () => alive && setStreamState("connected");
          socket.onmessage = (event) => {
            try {
              const update = JSON.parse(String(event.data)) as { type?: string; price?: number; timestamp?: string; state?: string; message?: string };
              if (update.type === "tick" && typeof update.price === "number") {
                const timestamp = update.timestamp ?? new Date().toISOString();
                setLiveQuote({ price: update.price, timestamp });
                setCandles((current) => current ? mergeLivePrice(current, update.price!, timestamp, interval) : current);
              } else if (update.type === "status") {
                setStreamState("waiting");
              } else if (update.type === "error") {
                setStreamState("error");
                setError(update.message ?? "Upstox live feed disconnected.");
              }
            } catch {
              setStreamState("error");
            }
          };
          socket.onerror = () => alive && setStreamState("error");
          socket.onclose = () => alive && setStreamState((current) => current === "error" ? current : "idle");
        } else {
          setStreamState("idle");
        }
      })
      .catch((reason: unknown) => {
        if (!alive) return;
        setStreamState("error");
        setError(errorText(reason));
      })
      .finally(() => alive && setChartBusy(false));
    return () => { alive = false; socket?.close(); };
  }, [selectedInstrument?.symbol, selectedInstrument?.provider_symbol, interval, preferencesReady, ownerId]);

  const filteredRows = useMemo(() => (scan?.rows ?? []).filter((row) => {
    const query = search.trim().toLowerCase();
    const matchesSearch = !query || row.instrument.symbol.toLowerCase().includes(query) || row.instrument.name.toLowerCase().includes(query);
    return matchesSearch && (exchangeFilter === "ALL" || row.instrument.exchange === exchangeFilter);
  }), [scan, search, exchangeFilter]);
  const signals = useMemo(() => (scan?.rows ?? []).flatMap((row) => row.signals.filter((signal) => enabledStrategies.includes(signal.strategy_key))), [scan, enabledStrategies]);
  const actionable = signals.filter((signal) => signal.direction === "BULLISH" || signal.direction === "BEARISH");
  const pendingTechnicalSetups = signals.filter((signal) => signal.direction === "NO_TRADE" && signal.fundamental_status !== "complete" && (signal.technical_direction === "BULLISH" || signal.technical_direction === "BEARISH"));
  const nonAlignedSetups = signals.filter((signal) => signal.direction === "NO_TRADE" && signal.fundamental_status === "complete" && (signal.technical_direction === "BULLISH" || signal.technical_direction === "BEARISH"));
  const eligibleCount = (scan?.rows ?? []).flatMap((row) => row.risk_checks).filter((check) => check.eligible).length;
  const title = section === "/" ? "Signal dashboard" : sectionTitle(section);
  const marketIsSimulated = scan?.simulated ?? candles?.simulated ?? dataStatus?.simulated ?? !UPSTOX_ENABLED;
  const providerBadge = candles?.provider === "upstox"
    ? streamState === "connected" ? "UPSTOX LIVE · PERSONAL USE" : "UPSTOX · PERSONAL USE"
    : UPSTOX_ENABLED ? "UPSTOX SETUP · PERSONAL USE" : "SIMULATED — NOT EXCHANGE PRICES";

  async function selectCsv(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setImportMessage("");
    try {
      const rows = parseCsv(await file.text());
      setImportRows(rows);
      setImportMessage(`${rows.length} instrument rows loaded. Enter the source and as-of date, then validate.`);
    } catch (reason) {
      setImportRows([]);
      setImportMessage(errorText(reason));
    }
  }

  async function validateImport() {
    if (!importSource.trim() || !importDate) {
      setImportMessage("Add the instrument list source and its as-of date first.");
      return;
    }
    setBusy(true);
    try {
      const submitted = importRows.map((instrument) => ({ ...instrument, source: importSource.trim(), source_as_of: importDate }));
      const result = await validateInstruments(submitted);
      if (!result.valid) {
        setImportMessage(`Validated ${result.validated_count}; resolve ${result.errors.length} row issue(s). ${result.errors.slice(0, 3).map((issue) => `Row ${issue.row}: ${issue.error}`).join(" ")}`);
      } else {
        const merged = [...watchlist.filter((item) => !result.instruments.some((added) => added.symbol === item.symbol)), ...result.instruments];
        setWatchlist(merged);
        setImportRows([]);
        setImportMessage(`${result.validated_count} rows added. ${result.provenance_note}`);
      }
    } catch (reason) {
      setImportMessage(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  async function findProviderInstruments() {
    if (providerQuery.trim().length < 2) {
      setProviderSearchMessage("Enter at least two characters to search Upstox.");
      return;
    }
    setProviderSearchBusy(true);
    setProviderSearchMessage("");
    try {
      const result = await searchUpstoxInstruments(providerQuery.trim(), providerExchange);
      setProviderResults(result.instruments);
      setProviderSearchMessage(result.instruments.length ? `${result.instruments.length} matching NSE/BSE instruments.` : "No matching equities or indices found.");
    } catch (reason) {
      setProviderResults([]);
      setProviderSearchMessage(errorText(reason));
    } finally {
      setProviderSearchBusy(false);
    }
  }

  function addProviderInstrument(instrument: Instrument) {
    setWatchlist((current) => current.some((item) => item.provider_symbol === instrument.provider_symbol)
      ? current
      : [...current, instrument]);
    setSelectedSymbol(instrument.symbol);
    setProviderResults([]);
    setProviderSearchMessage(`${instrument.symbol} added to your personal watchlist.`);
  }

  const removeInstrument = (symbol: string) => setWatchlist((current) => current.filter((item) => item.symbol !== symbol));

  return <div className="page-content market-workspace">
    <section className="page-heading workspace-title">
      <div><div className="eyebrow">ASTRA V1 <span className="phase-label">SIGNALS ONLY · NO ORDERS</span></div><h1>{title}</h1><p>Market candles produce rule-based research signals. Live order placement is disabled.</p></div>
      <div className="workspace-actions"><span className={marketIsSimulated ? "simulation-badge" : "market-live-badge"}><span />{providerBadge}</span><button className="button button-quiet" onClick={() => void runScan()} disabled={scanBusy}><RefreshCw size={14} className={scanBusy ? "spin-icon" : ""} />{scanBusy ? "Scanning…" : "Run signal scan"}</button></div>
    </section>

    {error && <div className="workspace-alert" role="status"><AlertTriangle size={15} />{error}</div>}
    {(scan?.fundamental_review.state ?? "pending") !== "complete" && <div className="workspace-alert fundamental-gate-alert" role="status"><AlertTriangle size={15} /><span><strong>AUTOMATIC FUNDAMENTAL CHECK INCOMPLETE.</strong> {scan?.fundamental_review.message ?? "ASTRA retrieves available Upstox fundamentals automatically. Final Buy/Sell signals stay blocked when required evidence is unavailable."} Technical setups are research evidence only.</span></div>}
    <section className="workspace-stats">
      <Metric label="Watchlist" value={String(watchlist.length)} detail="user declared" icon={<Search size={16} />} />
      <Metric label={marketIsSimulated ? "Simulated instruments" : "Watchlist instruments"} value={String(scan?.rows.length ?? 0)} detail={`${scan?.interval ?? interval} candles`} icon={<BarChart3 size={16} />} />
      <Metric label="Final Buy/Sell signals" value={String(actionable.length)} detail={`${pendingTechnicalSetups.length} pending · ${nonAlignedSetups.length} not aligned`} icon={<Activity size={16} />} />
      <Metric label="Risk checks passed" value={String(eligibleCount)} detail="informational only · no orders" icon={<ShieldCheck size={16} />} />
    </section>

    {(section === "/" || section === "/market") && <IndexStatus overview={overview} />}

    {section === "/strategies" && <StrategyPanel strategies={strategies} enabled={enabledStrategies} onToggle={(key) => setEnabledStrategies((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key])} />}

    {section === "/risk" && <RiskPanel values={{ capital, setCapital, exposure, setExposure, openPositions, setOpenPositions, dailyLoss, setDailyLoss, riskPercent, setRiskPercent, maxPositions, setMaxPositions, dailyLossLimit, setDailyLossLimit, exposureLimit, setExposureLimit, minimumRewardRisk, setMinimumRewardRisk }} session={scan?.session} eligibleCount={eligibleCount} />}

    {(section === "/portfolio" || section === "/paper-trading") && <PaperPortfolio capital={capital} setCapital={setCapital} eligibleCount={eligibleCount} />}

    {section === "/monitoring" && <MonitoringPanel status={dataStatus} scan={scan} />}

    <div className="market-layout">
      <section className="panel scanner-panel">
        <div className="panel-heading scanner-heading"><div><span className="eyebrow">{section === "/signals" ? "RULE OUTPUT" : "CONFIGURABLE UNIVERSE"}</span><h2>{section === "/signals" ? "Signal centre" : "Market scanner"}</h2></div><span className="simulated-tag">{marketIsSimulated ? "SIMULATED" : "UPSTOX"}</span></div>
        <div className="scanner-toolbar">
          <label className="search-field"><Search size={14} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search symbol or company" /></label>
          <select value={exchangeFilter} onChange={(event) => setExchangeFilter(event.target.value)} aria-label="Filter by exchange">
            <option value="ALL">All exchanges</option>
            {[...new Set(watchlist.map((item) => item.exchange))].map((exchange) => <option key={exchange}>{exchange}</option>)}
          </select>
          <select value={interval} onChange={(event) => setInterval(event.target.value)} aria-label="Candle interval">
            {INTERVALS.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </div>
        {UPSTOX_ENABLED && <div className="upstox-search-area">
          <div className="scanner-toolbar upstox-search-toolbar">
            <label className="search-field"><Search size={14} /><input value={providerQuery} onChange={(event) => setProviderQuery(event.target.value)} onKeyDown={(event) => event.key === "Enter" && void findProviderInstruments()} placeholder="Find an Upstox stock or index" /></label>
            <select value={providerExchange} onChange={(event) => setProviderExchange(event.target.value)} aria-label="Upstox exchange"><option value="NSE">NSE</option><option value="BSE">BSE</option></select>
            <button className="button button-quiet" onClick={() => void findProviderInstruments()} disabled={providerSearchBusy}><Search size={13} />{providerSearchBusy ? "Searching…" : "Search Upstox"}</button>
          </div>
          {providerResults.length > 0 && <div className="upstox-search-results">{providerResults.map((instrument) => <button key={instrument.provider_symbol} onClick={() => addProviderInstrument(instrument)}><strong>{instrument.symbol}</strong><span>{instrument.name}</span><small>{instrument.exchange} · Add</small></button>)}</div>}
          {providerSearchMessage && <p className="import-result" role="status">{providerSearchMessage}</p>}
        </div>}
        <div className="table-wrap"><table className="market-table">
          <thead><tr><th>Instrument</th><th>{marketIsSimulated ? "Sim close" : "Close"}</th><th>Vs prev bar</th><th>Volume</th><th>RSI 14</th><th>EMA alignment</th><th>Signal</th></tr></thead>
          <tbody>{filteredRows.map((row) => <ScannerTableRow key={row.instrument.symbol} row={row} selected={selectedSymbol === row.instrument.symbol} enabledStrategies={enabledStrategies} onSelect={() => setSelectedSymbol(row.instrument.symbol)} />)}</tbody>
        </table>{!filteredRows.length && <div className="table-empty">{scanBusy ? "Loading market candles…" : UPSTOX_ENABLED && !watchlist.length ? "Search Upstox above and add an instrument to start." : "No instruments match this filter. Add a symbol or clear search."}</div>}</div>
        <div className="table-footer"><span>{scan?.market_data_label ?? (UPSTOX_ENABLED ? "Private Upstox market data · signed-in owner only" : "SIMULATED — no exchange feed connected")}</span><span>{scan?.scanned_at ? `Updated ${formatTime(scan.scanned_at)}` : "Awaiting scan"}</span></div>
      </section>

      <section className="panel chart-panel">
        <div className="panel-heading chart-heading"><div><span className="eyebrow">CANDLE ANALYSIS <span className="simulated-tag inline-tag">{candles?.provider === "upstox" ? streamState === "connected" ? "LIVE" : "UPSTOX" : "SIM"}</span></span><h2>{selectedInstrument?.symbol ?? "Select an instrument"} <span>{selectedInstrument?.name ?? ""}</span></h2></div><select value={interval} onChange={(event) => setInterval(event.target.value)} aria-label="Chart interval">{INTERVALS.map((value) => <option key={value}>{value}</option>)}</select></div>
        {liveQuote && <div className="live-quote"><strong>{formatNumber(liveQuote.price)}</strong><span>LIVE PRICE · {formatTime(liveQuote.timestamp)}</span><small>{streamState === "connected" ? "Upstox stream connected" : streamState}</small></div>}
        {chartBusy && <div className="chart-loading">Loading candles and indicators…</div>}
        {candles?.candles.length ? <PriceChart response={candles} /> : <div className="chart-empty">{UPSTOX_ENABLED && !selectedInstrument ? "Search Upstox above and add an instrument to open its chart." : "No candles available for this selection."}</div>}
        {candles && <div className="chart-provenance">{candles.market_data_label} · {candles.quality.usable ? "quality checks passed" : `quality warning: ${candles.quality.reasons.join(", ") || "data unavailable"}`} · {candles.last_candle_at ? `last candle ${formatTime(candles.last_candle_at)}` : "no timestamp"}</div>}
      </section>
    </div>

    {(section === "/" || section === "/signals" || section === "/strategies") && <section className="panel signal-panel">
      <div className="panel-heading"><div><span className="eyebrow">COMPLETED-CANDLE RESEARCH · SIGNALS ONLY</span><h2>Research signals</h2></div><span className="foundation-tag">{signals.length} outputs</span></div>
      <div className="signal-grid">{signals.slice(0, 12).map((signal) => <article className="signal-card" key={signal.id}>
        <div className="signal-card-top"><strong>{signal.instrument}</strong><span className={`signal-direction ${signal.direction.toLowerCase()}`}>{signalOutcomeLabel(signal)}</span></div>
        <span className="signal-strategy">{signal.strategy_name}</span>
        <p>{signal.explanation}</p>
        <div className="signal-meta"><span>Rule score {signal.evidence_score}/100</span><span>{signal.risk_reward_ratio ? `${signal.risk_reward_ratio.toFixed(1)}R` : "No plan"}</span></div>
        <div className="signal-warning">Evidence score, not a probability of profit. No order is placed. {signal.simulated ? "Synthetic input data." : "Upstox personal-use data."}</div>
      </article>)}{!signals.length && <div className="table-empty">No strategy output yet. Start the API and run a scan.</div>}</div>
    </section>}

    <section className="workspace-bottom-grid">
      <WatchlistPanel watchlist={watchlist} saveNote={saveNote} onRemove={removeInstrument} onCsv={selectCsv} source={importSource} setSource={setImportSource} asOf={importDate} setAsOf={setImportDate} message={importMessage} hasImport={importRows.length > 0} busy={busy} onValidate={() => void validateImport()} />
      {section !== "/monitoring" && <QualityPanel row={scan?.rows.find((item) => item.instrument.symbol === selectedSymbol)} session={scan?.session} />}
      {section === "/monitoring" && <MonitoringPanel status={dataStatus} scan={scan} />}
    </section>

    <footer className="workspace-footer">{UPSTOX_ENABLED ? "ASTRA generates personal research signals from Upstox market data. Signals are informational only; no orders are submitted. Upstox data is restricted to your private use." : "Synthetic prices and rule scores are for interface development only. Signals are informational only; no orders are submitted."}</footer>
  </div>;
}

function Metric({ label, value, detail, icon }: { label: string; value: string; detail: string; icon: ReactNode }) {
  return <article className="metric-card"><div className="metric-icon">{icon}</div><div><span>{label}</span><strong>{value}</strong><small>{detail}</small></div></article>;
}

function IndexStatus({ overview }: { overview: MarketOverview | null }) {
  const indices = overview?.indices ?? [
    { name: "NIFTY 50", symbol: "NIFTY50", price: null, change_percent: null, state: "unavailable" as const, reason: null, source: null, as_of: null },
    { name: "SENSEX", symbol: "SENSEX", price: null, change_percent: null, state: "unavailable" as const, reason: null, source: null, as_of: null },
    { name: "BANK NIFTY", symbol: "BANKNIFTY", price: null, change_percent: null, state: "unavailable" as const, reason: null, source: null, as_of: null },
    { name: "INDIA VIX", symbol: "INDIAVIX", price: null, change_percent: null, state: "unavailable" as const, reason: null, source: null, as_of: null },
  ];
  return <section className="index-status-grid">{indices.map((index) => <article className="index-status-card" key={index.symbol}><span>{index.name}</span><strong>—</strong><small>Quote panel is not connected</small><em>ADD VIA UPSTOX SEARCH</em></article>)}</section>;
}

function ScannerTableRow({ row, selected, enabledStrategies, onSelect }: { row: ScanRow; selected: boolean; enabledStrategies: string[]; onSelect: () => void }) {
  const visibleSignals = row.signals.filter((signal) => enabledStrategies.includes(signal.strategy_key));
  const topSignal = visibleSignals.find((signal) => signal.direction === "BULLISH" || signal.direction === "BEARISH");
  const gatedSetup = visibleSignals.find((signal) => signal.direction === "NO_TRADE" && (signal.technical_direction === "BULLISH" || signal.technical_direction === "BEARISH"));
  const change = row.change_percent;
  return <tr className={selected ? "selected" : ""} onClick={onSelect} tabIndex={0} onKeyDown={(event) => { if (event.key === "Enter") onSelect(); }}>
    <td><strong>{row.instrument.symbol}</strong><small>{row.instrument.exchange} · {row.instrument.name}</small></td>
    <td className="numeric">{row.price == null ? "—" : formatNumber(row.price)}</td>
    <td className={`numeric ${change != null && change >= 0 ? "positive" : "negative"}`}>{change == null ? "—" : `${change >= 0 ? "+" : ""}${change.toFixed(2)}%`}</td>
    <td className="numeric">{row.volume == null ? "—" : formatCompact(row.volume)}</td>
    <td className="numeric">{row.rsi14 == null ? <span className="muted-text">warming</span> : row.rsi14.toFixed(1)}</td>
    <td><span className={`alignment-chip ${row.ema_alignment}`}>{row.ema_alignment.replace("_", " ")}</span></td>
    <td>{topSignal ? <span className={`signal-chip ${topSignal.direction.toLowerCase()}`}>{topSignal.direction}</span> : gatedSetup ? <span className="muted-text">{signalOutcomeLabel(gatedSetup)}</span> : <span className="muted-text">HOLD / NO TRADE</span>}</td>
  </tr>;
}

function signalOutcomeLabel(signal: Signal) {
  if (signal.fundamental_status === "pending" && (signal.technical_direction === "BULLISH" || signal.technical_direction === "BEARISH")) return "FUNDAMENTALS PENDING";
  if ((signal.fundamental_status === "partial" || signal.fundamental_status === "unavailable") && (signal.technical_direction === "BULLISH" || signal.technical_direction === "BEARISH")) return "FUNDAMENTALS INCOMPLETE";
  if (signal.direction === "NO_TRADE" && signal.fundamental_status === "complete" && signal.fundamental_bias === "neutral") return "FUNDAMENTALS NEUTRAL";
  if (signal.direction === "NO_TRADE" && signal.fundamental_status === "complete" && (signal.technical_direction === "BULLISH" || signal.technical_direction === "BEARISH")) return "FUNDAMENTALS CONFLICT";
  return signal.direction.replace("_", " ");
}

function PriceChart({ response }: { response: CandleResponse }) {
  const bars = response.candles.slice(-100);
  const width = 880;
  const height = 248;
  const padding = 12;
  const min = Math.min(...bars.map((item) => item.low));
  const max = Math.max(...bars.map((item) => item.high));
  const range = max - min || 1;
  const xAt = (index: number) => padding + index * (width - padding * 2) / Math.max(1, bars.length - 1);
  const yAt = (value: number) => padding + (max - value) * (height - padding * 2) / range;
  const indicators = response.indicators as Record<string, unknown>;
  const lineValues = (key: string) => Array.isArray(indicators[key]) ? indicators[key] as (number | null)[] : [];
  const fullStart = Math.max(0, response.candles.length - bars.length);
  const linePoints = (key: string) => lineValues(key).slice(fullStart).map((value, index) => value == null ? null : `${xAt(index)},${yAt(value)}`).filter((point): point is string => point !== null).join(" ");
  const ema9 = linePoints("ema9");
  const ema21 = linePoints("ema21");
  const ema50 = linePoints("ema50");
  const ema200 = linePoints("ema200");
  const vwap = linePoints("vwap");
  const maxVolume = Math.max(1, ...bars.map((item) => item.volume));
  const rsi = lineValues("rsi14").slice(fullStart);
  const rsiPoints = rsi.map((value, index) => value == null ? null : `${xAt(index)},${65 - value * 0.55}`).filter((point): point is string => point !== null).join(" ");
  const macdObject = indicators.macd as { line?: (number | null)[]; signal?: (number | null)[] } | undefined;
  const macdLine = (macdObject?.line ?? []).slice(fullStart);
  const macdSignal = (macdObject?.signal ?? []).slice(fullStart);
  const macdAll = [...macdLine, ...macdSignal].filter((item): item is number => item != null);
  const macdMax = Math.max(1, ...macdAll.map(Math.abs));
  const macdPoints = (series: (number | null)[]) => series.map((value, index) => value == null ? null : `${xAt(index)},${35 - value / macdMax * 28}`).filter((point): point is string => point !== null).join(" ");
  const step = (width - padding * 2) / Math.max(1, bars.length - 1);
  const bodyWidth = Math.max(2, Math.min(7, step * 0.58));
  return <div className="chart-stack">
    <div className="chart-legend"><span><i className="legend-candle" />Candles</span><span className="ema9-key">EMA 9</span><span className="ema21-key">EMA 21</span><span className="ema50-key">EMA 50</span><span className="ema200-key">EMA 200</span>{response.interval !== "1d" && <span className="vwap-key">VWAP</span>}</div>
    <svg className="price-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${response.instrument.symbol} ${response.simulated ? "simulated" : "Upstox live"} candlestick chart`}>
      {[0, 1, 2, 3].map((line) => <line key={line} x1="0" x2={width} y1={20 + line * 68} y2={20 + line * 68} className="chart-grid-line" />)}
      {bars.map((bar, index) => {
        const x = xAt(index);
        const up = bar.close >= bar.open;
        const bodyTop = Math.min(yAt(bar.open), yAt(bar.close));
        const bodyHeight = Math.max(1.5, Math.abs(yAt(bar.open) - yAt(bar.close)));
        return <g key={`${bar.timestamp}-${index}`} className={up ? "candle-up" : "candle-down"}><line x1={x} x2={x} y1={yAt(bar.high)} y2={yAt(bar.low)} /><rect x={x - bodyWidth / 2} y={bodyTop} width={bodyWidth} height={bodyHeight} rx="0.8" /></g>;
      })}
      {ema9 && <polyline points={ema9} className="chart-line ema9-line" />}
      {ema21 && <polyline points={ema21} className="chart-line ema21-line" />}
      {ema50 && <polyline points={ema50} className="chart-line ema50-line" />}
      {ema200 && <polyline points={ema200} className="chart-line ema200-line" />}
      {response.interval !== "1d" && vwap && <polyline points={vwap} className="chart-line vwap-line" />}
    </svg>
    <div className="subchart-label">VOLUME · {response.simulated ? "synthetic units" : "provider-reported"}</div>
    <svg className="volume-svg" viewBox={`0 0 ${width} 58`} aria-label={`${response.simulated ? "Simulated" : "Upstox"} volume bars`}>{bars.map((bar, index) => <rect key={`${bar.timestamp}-v`} x={xAt(index) - bodyWidth / 2} y={54 - bar.volume / maxVolume * 48} width={bodyWidth} height={Math.max(1, bar.volume / maxVolume * 48)} className={bar.close >= bar.open ? "volume-up" : "volume-down"} />)}</svg>
    <div className="subchart-label">RSI 14</div>
    <svg className="subchart-svg" viewBox={`0 0 ${width} 72`} aria-label={`${response.simulated ? "Simulated" : "Upstox"} RSI 14 line`}><line x1="0" x2={width} y1="26.5" y2="26.5" className="rsi-guide" /><line x1="0" x2={width} y1="48.5" y2="48.5" className="rsi-guide" />{rsiPoints && <polyline points={rsiPoints} className="chart-line rsi-line" />}</svg>
    <div className="subchart-label">MACD · line and signal</div>
    <svg className="subchart-svg macd-svg" viewBox={`0 0 ${width} 72`} aria-label={`${response.simulated ? "Simulated" : "Upstox"} MACD line and signal`}><line x1="0" x2={width} y1="35" y2="35" className="rsi-guide" />{macdLine.length > 0 && <polyline points={macdPoints(macdLine)} className="chart-line macd-line" />}{macdSignal.length > 0 && <polyline points={macdPoints(macdSignal)} className="chart-line macd-signal-line" />}</svg>
  </div>;
}

function StrategyPanel({ strategies, enabled, onToggle }: { strategies: StrategyDefinition[]; enabled: string[]; onToggle: (key: string) => void }) {
  return <section className="panel strategy-panel"><div className="panel-heading"><div><span className="eyebrow">STRATEGY CONFIGURATION</span><h2>Deterministic V1 rules</h2></div><span className="foundation-tag">NO PERFORMANCE CLAIMS</span></div>
    <div className="strategy-grid">{strategies.map((strategy) => <label className="strategy-toggle" key={strategy.key}><input type="checkbox" checked={enabled.includes(strategy.key)} onChange={() => onToggle(strategy.key)} /><span className="strategy-check"><Check size={12} /></span><span><strong>{strategy.name}</strong><small>Intervals: {strategy.intervals.join(", ")}</small></span></label>)}</div>
    <p className="strategy-note">Rules use completed candles. Score measures rule evidence only and is not a calibrated probability or performance metric.</p>
  </section>;
}

type RiskValues = {
  capital: string; setCapital: (value: string) => void; exposure: string; setExposure: (value: string) => void;
  openPositions: string; setOpenPositions: (value: string) => void; dailyLoss: string; setDailyLoss: (value: string) => void;
  riskPercent: string; setRiskPercent: (value: string) => void; maxPositions: string; setMaxPositions: (value: string) => void;
  dailyLossLimit: string; setDailyLossLimit: (value: string) => void; exposureLimit: string; setExposureLimit: (value: string) => void;
  minimumRewardRisk: string; setMinimumRewardRisk: (value: string) => void;
};

function RiskPanel({ values, session, eligibleCount }: { values: RiskValues; session?: ScannerResponse["session"]; eligibleCount: number }) {
  const riskAmount = numberValue(values.capital) * numberValue(values.riskPercent) / 100;
  return <section className="panel risk-panel"><div className="panel-heading"><div><span className="eyebrow">DETERMINISTIC RISK GATE</span><h2>Paper eligibility and limits</h2></div><span className="blocked-tag">LIVE OFF</span></div>
    <div className="risk-fields">
      <RiskInput label="Available capital" value={values.capital} onChange={values.setCapital} suffix="units" />
      <RiskInput label="Current exposure" value={values.exposure} onChange={values.setExposure} suffix="units" />
      <RiskInput label="Open positions" value={values.openPositions} onChange={values.setOpenPositions} suffix="count" />
      <RiskInput label="Today’s realized loss" value={values.dailyLoss} onChange={values.setDailyLoss} suffix="units" />
      <RiskInput label="Risk per trade" value={values.riskPercent} onChange={values.setRiskPercent} suffix="%" />
      <RiskInput label="Max open positions" value={values.maxPositions} onChange={values.setMaxPositions} suffix="count" />
      <RiskInput label="Daily loss limit" value={values.dailyLossLimit} onChange={values.setDailyLossLimit} suffix="%" />
      <RiskInput label="Portfolio exposure cap" value={values.exposureLimit} onChange={values.setExposureLimit} suffix="%" />
      <RiskInput label="Minimum reward / risk" value={values.minimumRewardRisk} onChange={values.setMinimumRewardRisk} suffix="R" />
    </div>
    <div className="risk-summary"><span>Risk budget at current capital<strong>{formatNumber(riskAmount)} units per trade</strong></span><span>Current session<strong>{session?.state ?? "not checked"}</strong></span><span>Paper eligible signals<strong>{eligibleCount}</strong></span></div>
    <div className="risk-warning"><ShieldCheck size={15} /><span>{session?.reason ? `Fail-closed: ${session.reason}.` : "Session validation is required."} Risk checks never enable live orders.</span></div>
  </section>;
}

function RiskInput({ label, value, onChange, suffix }: { label: string; value: string; onChange: (value: string) => void; suffix: string }) {
  return <label className="risk-input"><span>{label}</span><div><input type="number" min="0" step="any" value={value} onChange={(event) => onChange(event.target.value)} /><small>{suffix}</small></div></label>;
}

function PaperPortfolio({ capital, setCapital, eligibleCount }: { capital: string; setCapital: (value: string) => void; eligibleCount: number }) {
  return <section className="panel portfolio-panel"><div className="panel-heading"><div><span className="eyebrow">PAPER WORKSPACE</span><h2>Virtual portfolio</h2></div><span className="blocked-tag">NO ORDERS</span></div>
    <div className="portfolio-capital"><label>Available virtual capital <span><input type="number" min="0" value={capital} onChange={(event) => setCapital(event.target.value)} /> units</span></label><p>This value is an input for position sizing only. ASTRA has not created a portfolio ledger or booked any simulated fills.</p></div>
    <div className="portfolio-empty"><Database size={20} /><strong>No paper positions recorded</strong><span>There is no broker or order simulator connected. {eligibleCount ? "Eligible signals are informational only." : "Current risk checks block paper eligibility."}</span></div>
    <p className="portfolio-disclaimer">Unrealized P&amp;L, realized P&amp;L, and strategy performance are not calculated because there is no fill ledger.</p>
  </section>;
}

function MonitoringPanel({ status, scan }: { status: DataStatus | null; scan: ScannerResponse | null }) {
  return <section className="panel monitoring-panel"><div className="panel-heading"><div><span className="eyebrow">CONNECTION & QUALITY</span><h2>System monitoring</h2></div><span className="simulated-tag">{status?.provider === "upstox" ? "UPSTOX V3" : "SIM ADAPTER"}</span></div>
    <div className="monitoring-rows">
      <MonitorRow label="Market provider" value={status?.provider ?? "checking"} detail={status?.message ?? "Provider status unavailable"} />
      <MonitorRow label="Real market feed" value={status?.real_market_feed ?? "not configured"} detail={status?.provider === "upstox" ? "Owner-only Upstox V3 stream" : "NIFTY / SENSEX remain unavailable"} />
      <MonitorRow label="Latest scan" value={scan?.scanned_at ? formatTime(scan.scanned_at) : "not run"} detail={`${scan?.rows.length ?? 0} instruments · ${scan?.interval ?? "—"}`} />
      <MonitorRow label="Provider retries / failures" value={`${status?.retry_count ?? 0} / ${status?.failure_count ?? 0}`} detail={`Requests ${status?.request_count ?? 0}`} />
      <MonitorRow label="Trading execution" value="disabled" detail="No broker integration or order endpoint" />
    </div>
  </section>;
}

function MonitorRow({ label, value, detail }: { label: string; value: string; detail: string }) {
  return <div className="monitor-row"><span>{label}<small>{detail}</small></span><strong>{value}</strong></div>;
}

function WatchlistPanel({ watchlist, saveNote, onRemove, onCsv, source, setSource, asOf, setAsOf, message, hasImport, busy, onValidate }: {
  watchlist: Instrument[]; saveNote: string; onRemove: (symbol: string) => void; onCsv: (event: ChangeEvent<HTMLInputElement>) => void;
  source: string; setSource: (value: string) => void; asOf: string; setAsOf: (value: string) => void; message: string; hasImport: boolean; busy: boolean; onValidate: () => void;
}) {
  return <section className="panel watchlist-panel"><div className="panel-heading"><div><span className="eyebrow">USER-DECLARED SYMBOLS</span><h2>Watchlist & import</h2></div><span className="foundation-tag">{watchlist.length} symbols</span></div>
    <div className="watchlist-list">{watchlist.slice(0, 6).map((instrument) => <div key={instrument.symbol} className="watchlist-item"><span><strong>{instrument.symbol}</strong><small>{instrument.exchange} · {instrument.source ?? "user-entered"}</small></span><button onClick={() => onRemove(instrument.symbol)} aria-label={`Remove ${instrument.symbol}`} title="Remove">×</button></div>)}{watchlist.length > 6 && <small className="muted-text">{watchlist.length - 6} more symbols in the scanner</small>}</div>
    <label className="csv-drop"><UploadCloud size={17} /><span><strong>Import instrument CSV</strong><small>Headers: symbol,name,exchange,provider_symbol,instrument_token</small></span><input type="file" accept=".csv,text/csv" onChange={(event) => void onCsv(event)} /></label>
    <div className="import-fields"><label>Source declaration<input value={source} onChange={(event) => setSource(event.target.value)} placeholder="Exchange master / vendor" /></label><label>As-of date<input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} /></label></div>
    <button className="button button-quiet import-button" disabled={!hasImport || busy} onClick={onValidate}><Download size={14} />{busy ? "Validating…" : "Validate and add"}</button>
    <p className="import-note">ASTRA checks CSV row format and duplicates only. It cannot verify exchange membership, provider access, or your declared source.</p>
    {message && <p className="import-result" role="status">{message}</p>}{saveNote && <p className="import-result">{saveNote}</p>}
  </section>;
}

function QualityPanel({ row, session }: { row?: ScanRow; session?: ScannerResponse["session"] }) {
  const quality = row?.quality;
  return <section className="panel quality-panel"><div className="panel-heading"><div><span className="eyebrow">DATA & TRADE GATES</span><h2>Validation status</h2></div><ShieldCheck size={17} className="panel-icon" /></div>
    <div className="status-row"><span>Data quality</span><strong>{quality ? quality.usable ? "usable" : "blocked" : "not checked"}</strong></div>
    <div className="status-row"><span>Stale candle</span><strong>{quality ? quality.stale ? "yes" : "no" : "—"}</strong></div>
    <div className="status-row"><span>Missing / duplicate / invalid</span><strong>{quality ? `${quality.missing_count} / ${quality.duplicate_count} / ${quality.invalid_count}` : "—"}</strong></div>
    <div className="status-row"><span>Exchange session</span><strong>{session?.state ?? "unknown"}</strong></div>
    <div className="status-row"><span>Last signal veto</span><strong className="veto-value">{row?.risk_checks.flatMap((check) => check.vetoes)[0] ?? "no actionable signal"}</strong></div>
    <div className="quality-note"><AlertTriangle size={13} />Unverified holiday calendar blocks eligibility when session state cannot be established.</div>
  </section>;
}

function readLocalWatchlist(): Instrument[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    return personalWatchlist(Array.isArray(parsed) ? parsed.filter(isInstrument) : DEMO_DEFAULTS);
  } catch { return personalWatchlist(DEMO_DEFAULTS); }
}

function personalWatchlist(instruments: Instrument[]): Instrument[] {
  return UPSTOX_ENABLED ? instruments.filter((instrument) => !instrument.symbol.startsWith("DEMO-")) : instruments;
}

function mergeLivePrice(response: CandleResponse, price: number, timestamp: string, interval: string): CandleResponse {
  const liveTime = Date.parse(timestamp);
  if (!Number.isFinite(liveTime)) return response;
  const candles = [...response.candles];
  const current = candles[candles.length - 1];
  if (current && marketBucket(current.timestamp, interval) === marketBucket(timestamp, interval)) {
    const updated = {
      ...current,
      high: Math.max(current.high, price),
      low: Math.min(current.low, price),
      close: price,
      complete: false,
    };
    candles[candles.length - 1] = updated;
    return { ...response, candles, latest: updated, last_candle_at: updated.timestamp };
  }
  const liveCandle = {
    timestamp: new Date(liveTime).toISOString(),
    open: price,
    high: price,
    low: price,
    close: price,
    volume: 0,
    complete: false,
  };
  const nextCandles = [...candles, liveCandle].slice(-260);
  return { ...response, candles: nextCandles, latest: liveCandle, last_candle_at: liveCandle.timestamp };
}

function marketBucket(timestamp: string, interval: string): string {
  const milliseconds = Date.parse(timestamp);
  if (!Number.isFinite(milliseconds)) return "";
  const indiaTime = new Date(milliseconds + 330 * 60_000);
  const day = `${indiaTime.getUTCFullYear()}-${indiaTime.getUTCMonth()}-${indiaTime.getUTCDate()}`;
  if (interval === "1d") return day;
  const minute = indiaTime.getUTCHours() * 60 + indiaTime.getUTCMinutes() - 555;
  const size = interval === "1h" ? 60 : interval === "15m" ? 15 : 5;
  return `${day}:${Math.floor(minute / size)}`;
}

function writeLocalWatchlist(value: Instrument[]) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(value)); } catch { /* local fallback may be unavailable */ }
}

function readEnabledStrategies(): string[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STRATEGY_KEY) ?? "null");
    return Array.isArray(parsed) ? parsed.filter((value): value is string => typeof value === "string") : [];
  } catch { return []; }
}

function isInstrument(value: unknown): value is Instrument {
  if (!value || typeof value !== "object") return false;
  const instrument = value as Partial<Instrument>;
  return typeof instrument.symbol === "string" && typeof instrument.name === "string" && typeof instrument.exchange === "string";
}

function parseCsv(csv: string): Instrument[] {
  const records: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let index = 0; index < csv.length; index += 1) {
    const char = csv[index];
    if (quoted && char === '"' && csv[index + 1] === '"') { field += '"'; index += 1; }
    else if (char === '"') quoted = !quoted;
    else if (!quoted && char === ",") { row.push(field.trim()); field = ""; }
    else if (!quoted && (char === "\n" || char === "\r")) {
      if (field || row.length) records.push([...row, field.trim()]);
      row = []; field = "";
      if (char === "\r" && csv[index + 1] === "\n") index += 1;
    } else field += char;
  }
  if (quoted) throw new Error("CSV contains an unclosed quoted field.");
  if (field || row.length) records.push([...row, field.trim()]);
  if (records.length < 2) throw new Error("CSV needs a header row and at least one instrument row.");
  const headers = records[0].map((value) => value.toLowerCase());
  const symbolColumn = headers.indexOf("symbol");
  if (symbolColumn < 0) throw new Error("CSV must include a symbol column.");
  const column = (name: string) => headers.indexOf(name);
  return records.slice(1).filter((values) => values.some(Boolean)).map((values) => ({
    symbol: values[symbolColumn] ?? "",
    name: valueAt(values, column("name")) || valueAt(values, column("company_name")) || values[symbolColumn] || "",
    exchange: valueAt(values, column("exchange")) || "USER",
    provider_symbol: valueAt(values, column("provider_symbol")) || undefined,
    instrument_token: valueAt(values, column("instrument_token")) || undefined,
  }));
}

function valueAt(values: string[], index: number) { return index >= 0 ? values[index] : ""; }
function numberValue(value: string) { const number = Number(value); return Number.isFinite(number) && number >= 0 ? number : 0; }
function formatNumber(value: number) { return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(value); }
function formatCompact(value: number) { return new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(value); }
function formatTime(value: string) { const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleString("en-IN", { dateStyle: "short", timeStyle: "short" }); }
function errorText(value: unknown) { return value instanceof Error ? value.message : "Request failed. Check whether the ASTRA API is running."; }
function sectionTitle(path: string) {
  return ({ "/market": "Market intelligence", "/scanner": "Stock scanner", "/signals": "Signal centre", "/technical": "Technical analysis", "/quant": "Quantitative lab", "/strategies": "Strategy laboratory", "/paper-trading": "Paper trading", "/portfolio": "Portfolio", "/risk": "Risk management", "/monitoring": "System monitoring" } as Record<string, string>)[path] ?? "Market research";
}
