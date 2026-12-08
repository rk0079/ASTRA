import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Building2, ExternalLink, RefreshCw, ShieldCheck } from "lucide-react";
import { getFundamentals, type FundamentalReport, type Instrument } from "../../api";
import { supabase } from "../../lib/supabase";

const WATCHLIST_KEY = "astra.watchlist.v1";

export function FundamentalsWorkspace() {
  const [watchlist, setWatchlist] = useState<Instrument[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState("");
  const [report, setReport] = useState<FundamentalReport | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadWatchlist = useCallback(async () => {
    let found: Instrument[] = [];
    if (supabase) {
      const { data: sessionData } = await supabase.auth.getSession();
      const userId = sessionData.session?.user.id;
      if (userId) {
        const { data } = await supabase
          .from("user_preferences")
          .select("value")
          .eq("preference_key", "watchlist.v1")
          .maybeSingle();
        if (Array.isArray(data?.value)) found = data.value.filter(isInstrument);
      }
    }
    if (!found.length) found = readLocalWatchlist();
    setWatchlist(found.filter((item) => !item.symbol.startsWith("DEMO-")));
    setSelectedSymbol((current) => current && found.some((item) => item.symbol === current) ? current : found[0]?.symbol ?? "");
    setLoadingList(false);
  }, []);

  useEffect(() => {
    void loadWatchlist();
    const subscription = supabase?.auth.onAuthStateChange(() => window.setTimeout(() => void loadWatchlist(), 0));
    return () => subscription?.data.subscription.unsubscribe();
  }, [loadWatchlist]);

  const selected = useMemo(() => watchlist.find((item) => item.symbol === selectedSymbol) ?? null, [watchlist, selectedSymbol]);

  const loadReport = useCallback(async (refresh = false) => {
    if (!selected) {
      setReport(null);
      setError("");
      return;
    }
    setBusy(true);
    setError("");
    setReport(null);
    try {
      const result = await getFundamentals(selected, refresh);
      setReport(result);
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Automatic fundamental retrieval failed.";
      setError(message.includes("401") || message.toLowerCase().includes("sign in")
        ? "Sign in to your personal ASTRA account in Settings to retrieve your private Upstox fundamentals."
        : message);
    } finally {
      setBusy(false);
    }
  }, [selected]);

  useEffect(() => {
    if (selected) void loadReport();
    else setReport(null);
  }, [selected?.symbol, selected?.isin, loadReport]);

  return <div className="page-content fundamentals-auto-page">
    <section className="page-heading workspace-title">
      <div><div className="eyebrow">AUTOMATIC COMPANY REVIEW <span className="phase-label">UPSTOX FUNDAMENTALS</span></div><h1>Fundamental analysis</h1><p>ASTRA retrieves available financial statements, ratios, ownership data, corporate actions, and peer profiles for your watchlist.</p></div>
      <div className="workspace-actions">
        <label className="fundamental-company-select"><span>Watchlist company</span><select value={selectedSymbol} onChange={(event) => setSelectedSymbol(event.target.value)} disabled={!watchlist.length}>
          {!watchlist.length && <option value="">No watchlist companies</option>}
          {watchlist.map((item) => <option key={`${item.exchange}-${item.symbol}`} value={item.symbol}>{item.symbol} · {item.exchange}</option>)}
        </select></label>
        <button className="button button-quiet" onClick={() => void loadReport(true)} disabled={!selected || busy}><RefreshCw size={14} className={busy ? "spin-icon" : ""} />{busy ? "Reviewing…" : "Refresh analysis"}</button>
      </div>
    </section>

    {error && <div className="workspace-alert fundamental-gate-alert" role="alert"><AlertTriangle size={15} /><span>{error}</span></div>}
    {!error && !report && <div className="panel fundamental-auto-empty">
      <Building2 size={20} />
      <strong>{loadingList || busy ? "Retrieving company fundamentals…" : !watchlist.length ? "Add an NSE/BSE company to your watchlist" : selected && !selected.isin ? "Company ISIN is missing" : "Select a company to analyze"}</strong>
      <span>{!watchlist.length ? "Search Upstox from the dashboard and add an equity to your watchlist. ASTRA will retrieve its fundamentals automatically." : selected && !selected.isin ? "Remove this entry and add the instrument from Upstox search so ASTRA has its company ISIN." : "The automatic review will start as soon as a company is selected."}</span>
    </div>}

    {report && <>
      <section className="panel fundamental-auto-summary">
        <div className="panel-heading"><div><span className="eyebrow">{report.sector ?? "COMPANY FUNDAMENTALS"}</span><h2>{report.instrument.name || report.instrument.symbol} <small>{report.instrument.symbol} · {report.instrument.exchange}</small></h2></div><span className={`foundation-tag ${report.summary.state === "complete" ? "configured" : ""}`}>{report.summary.coverage_percent}% COVERED</span></div>
        {report.company_profile && <p className="fundamental-company-profile">{report.company_profile}</p>}
        <div className="fundamental-auto-gate"><ShieldCheck size={18} /><div><strong>{report.summary.state === "complete" ? "All required checks have evidence" : "Final Buy/Sell signal withheld"}</strong><p>{report.summary.message}</p></div></div>
        <div className="fundamental-provenance">{report.provider} · {report.reporting_basis} · Retrieved {report.retrieved_at ? new Date(report.retrieved_at).toLocaleString() : "time unavailable"}</div>
        <p className="fundamental-provider-notice">{report.provider_notice}</p>
      </section>

      <section className="fundamental-section-grid">{report.sections.map((section) => <article className="panel fundamental-auto-section" key={section.id}>
        <div className="panel-heading"><div><span className="eyebrow">{section.id.replaceAll("_", " ").toUpperCase()}</span><h2>{section.label}</h2></div><span className={`foundation-tag ${section.state === "complete" ? "configured" : ""}`}>{section.state === "complete" ? "CHECKED" : "EVIDENCE GAP"}</span></div>
        {section.findings.length > 0 && <ul className="fundamental-finding-list">{section.findings.map((finding) => <li key={finding}>{finding}</li>)}</ul>}
        {section.gaps.length > 0 && <ul className="fundamental-gap-list">{section.gaps.map((gap) => <li key={gap}>{gap}</li>)}</ul>}
        {section.state === "complete" && !section.findings.length && <p className="fundamental-muted">Available source data was retrieved for this check.</p>}
      </article>)}</section>

      <section className="panel fundamental-metrics-panel">
        <div className="panel-heading"><div><span className="eyebrow">SOURCE VALUES · PERIODS PRESERVED</span><h2>Financial facts and ratios</h2></div><span className="foundation-tag">{report.metrics.length} VALUES</span></div>
        {report.metrics.length ? <div className="table-wrap"><table className="market-table fundamental-metrics-table"><thead><tr><th>Measure</th><th>Company value</th><th>Sector reference</th><th>Period / units</th></tr></thead><tbody>{report.metrics.map((metric, index) => <tr key={`${metric.label}-${metric.period}-${index}`}><td>{metric.label}</td><td>{displayValue(metric.value, metric.unit)}</td><td>{metric.sector_value == null ? "—" : displayValue(metric.sector_value, metric.unit)}</td><td>{[metric.period, metric.unit === "INR crore" ? "INR crore" : null].filter(Boolean).join(" · ") || "—"}</td></tr>)}</tbody></table></div> : <p className="fundamental-muted">No structured numeric data was returned for this company.</p>}
      </section>

      <section className="fundamental-section-grid">
        <article className="panel fundamental-auto-section"><div className="panel-heading"><div><span className="eyebrow">CORPORATE ACTIONS</span><h2>Events returned by Upstox</h2></div><span className="foundation-tag">{report.corporate_actions.length}</span></div>
          {report.corporate_actions.length ? <div className="fundamental-compact-list">{report.corporate_actions.map((action, index) => <div key={`${action.name}-${action.date}-${index}`}><strong>{action.name}</strong><span>{action.date ?? "Date not supplied"}{action.amount != null ? ` · ${action.amount}` : ""}{action.ratio ? ` · ${action.ratio}` : ""}</span></div>)}</div> : <p className="fundamental-muted">No actions returned; this does not establish that no material exchange disclosures exist.</p>}
        </article>
        <article className="panel fundamental-auto-section"><div className="panel-heading"><div><span className="eyebrow">PEER PROFILES</span><h2>Company peers</h2></div><span className="foundation-tag">{report.competitors.length}</span></div>
          {report.competitors.length ? <div className="fundamental-compact-list">{report.competitors.map((peer, index) => <div key={`${peer.instrument_key}-${index}`}><strong>{peer.instrument_key ?? "Competitor"}</strong><span>{peer.sector ?? "Sector not supplied"} · {peer.company_profile ?? "No business description"}</span></div>)}</div> : <p className="fundamental-muted">Peer profiles were not returned. Peer valuation comparisons remain incomplete.</p>}
        </article>
      </section>

      <section className="panel fundamental-sources-panel"><div className="panel-heading"><div><span className="eyebrow">API PROVENANCE</span><h2>Sources and retrieval status</h2></div></div>
        <p className="fundamental-muted">Upstox fundamentals API documentation used by these automatic requests:</p>
        <div className="fundamental-source-links">{Object.entries(report.sources).map(([name, url]) => <a key={name} href={url} target="_blank" rel="noreferrer">{sourceLabel(name)} <ExternalLink size={12} /></a>)}</div>
        <div className="fundamental-endpoint-status">{Object.entries(report.endpoint_status).map(([name, endpoint]) => <div key={name}><span>{sourceLabel(name)}</span><strong className={endpoint.state === "available" ? "source-available" : "source-missing"}>{endpoint.state}</strong>{endpoint.reason && <small>{endpoint.reason}</small>}</div>)}</div>
      </section>
      <footer className="workspace-footer">ASTRA uses only retrieved values and transparent calculations. It does not infer audit opinions, promoter pledging, management quality, fraud, or official filing evidence from missing data. No order is placed.</footer>
    </>}
  </div>;
}

function readLocalWatchlist(): Instrument[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(WATCHLIST_KEY) ?? "[]");
    return Array.isArray(value) ? value.filter(isInstrument) : [];
  } catch { return []; }
}

function isInstrument(value: unknown): value is Instrument {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<Instrument>;
  return typeof item.symbol === "string" && typeof item.name === "string" && typeof item.exchange === "string";
}

function displayValue(value: number | string | null, unit?: string) {
  if (value == null) return "—";
  if (typeof value === "number") return `${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(value)}${unit && unit !== "INR crore" ? ` ${unit}` : ""}`;
  return `${value}${unit && unit !== "INR crore" ? ` ${unit}` : ""}`;
}

function sourceLabel(name: string) {
  return name.replace(/^income_statement_/, "income statement ").replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}
