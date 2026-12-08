import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Bot,
  Briefcase,
  Building2,
  CalendarDays,
  CandlestickChart,
  ClipboardList,
  Gauge,
  LayoutDashboard,
  LineChart,
  ListFilter,
  Menu,
  Newspaper,
  PieChart,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Target,
  TrendingDown,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react";
import { getSystemStatus, type SystemStatus } from "./api";
import { supabase, supabaseConfigured } from "./lib/supabase";
import { isPhase2Section, MarketWorkspace } from "./features/market/MarketWorkspace";
import { FundamentalsWorkspace } from "./features/fundamentals/FundamentalsWorkspace";
import { DecisionWorkspace } from "./features/decision/DecisionWorkspace";

const navItems = [
  { label: "Dashboard", path: "/", phase: 1, icon: LayoutDashboard },
  { label: "Market Intelligence", path: "/market", phase: 2, icon: Activity },
  { label: "Stock Scanner", path: "/scanner", phase: 8, icon: ListFilter },
  { label: "Signal Centre", path: "/signals", phase: 8, icon: Target },
  { label: "Stock Research", path: "/research", phase: 2, icon: Search },
  { label: "Technical Analysis", path: "/technical", phase: 3, icon: CandlestickChart },
  { label: "Fundamental Analysis", path: "/fundamentals", phase: 4, icon: Building2 },
  { label: "Price Forecasts", path: "/forecasts", phase: 7, icon: TrendingUp },
  { label: "Probability Analysis", path: "/probabilities", phase: 7, icon: Gauge },
  { label: "Institutional Activity", path: "/institutional", phase: 13, icon: BarChart3 },
  { label: "Derivatives", path: "/derivatives", phase: 13, icon: LineChart },
  { label: "News & Events", path: "/news", phase: 6, icon: Newspaper },
  { label: "Macro & Sector", path: "/macro", phase: 13, icon: PieChart },
  { label: "AI Research Assistant", path: "/assistant", phase: 6, icon: Bot },
  { label: "Quantitative Lab", path: "/quant", phase: 5, icon: SlidersHorizontal },
  { label: "Strategy Laboratory", path: "/strategies", phase: 9, icon: Briefcase },
  { label: "Backtesting", path: "/backtesting", phase: 9, icon: BarChart3 },
  { label: "Paper Trading", path: "/paper-trading", phase: 10, icon: ClipboardList },
  { label: "Portfolio", path: "/portfolio", phase: 11, icon: Wallet },
  { label: "Risk Management", path: "/risk", phase: 11, icon: ShieldCheck },
  { label: "Trading Journal", path: "/journal", phase: 10, icon: BookOpen },
  { label: "Prediction Accuracy", path: "/accuracy", phase: 10, icon: TrendingDown },
  { label: "Knowledge Base", path: "/knowledge", phase: 1, icon: BookOpen },
  { label: "Compliance", path: "/compliance", phase: 1, icon: ShieldCheck },
  { label: "System Monitoring", path: "/monitoring", phase: 1, icon: Activity },
  { label: "Settings", path: "/settings", phase: 1, icon: Settings },
];

const moduleCopy: Record<string, string> = {
  "/market": "Index levels, breadth and regime classification will appear after a licensed market-data source is configured.",
  "/scanner": "Universe scans require an instrument master and licensed market data. No sample results are displayed.",
  "/signals": "Signals remain unavailable until data, validation and deterministic risk gates are implemented.",
  "/research": "Company research requires dated exchange filings and licensed financial data.",
  "/technical": "Indicator and chart panels are planned for Phase 3.",
  "/forecasts": "Price forecasts are suppressed until each horizon passes out-of-sample validation.",
  "/probabilities": "Calibrated probability analysis is planned for Phase 7. No probabilities are fabricated.",
  "/institutional": "Only sourced public disclosures and licensed market-depth data will be shown here.",
  "/derivatives": "Options data and execution are disabled until licensed feeds and separate validation are in place.",
  "/news": "A timestamped, licensed news and corporate-announcement feed is required.",
  "/macro": "Macro and sector series will include source dates and revision vintages when available.",
  "/assistant": "The research assistant will use retrieved evidence and source citations; it is not connected yet.",
  "/quant": "Point-in-time experiments and validation reports are planned for Phase 5.",
  "/strategies": "Versioned strategy research is planned for Phase 9.",
  "/backtesting": "Backtests will include transaction costs, slippage and out-of-sample results.",
  "/paper-trading": "Paper orders and positions will use a separate virtual ledger.",
  "/portfolio": "Portfolio data is private and will be shown only after authenticated account setup.",
  "/risk": "Risk controls will be deterministic backend checks and cannot be overridden by AI.",
  "/journal": "Trade notes and outcomes will be user-owned records.",
  "/accuracy": "Forecast outcomes will be immutable and include failed predictions.",
  "/knowledge": "Knowledge coverage will distinguish implemented, research-only and unvalidated concepts.",
  "/compliance": "Rules need dated official sources and qualified review before recommendations or execution.",
  "/monitoring": "Provider, worker and database health will be connected as those services are added.",
};

function App() {
  const location = useLocation();
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [apiError, setApiError] = useState(false);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [userId, setUserId] = useState<string | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const title = useMemo(() => location.pathname.startsWith("/stock/") ? "Stock decision" : navItems.find((item) => item.path === location.pathname)?.label ?? "Dashboard", [location.pathname]);

  useEffect(() => {
    let active = true;
    getSystemStatus()
      .then((systemResult) => {
        if (!active) return;
        setSystem(systemResult);
      })
      .catch(() => {
        if (active) setApiError(true);
      });
    if (supabase) {
      supabase.auth.getSession().then(({ data }) => {
        if (active) {
          setUserEmail(data.session?.user.email ?? null);
          setUserId(data.session?.user.id ?? null);
        }
      });
      const { data } = supabase.auth.onAuthStateChange((_event, session) => {
        setUserEmail(session?.user.email ?? null);
        setUserId(session?.user.id ?? null);
      });
      return () => {
        active = false;
        data.subscription.unsubscribe();
      };
    }
    return () => { active = false; };
  }, []);

  async function signOut() {
    if (supabase) await supabase.auth.signOut();
  }

  return (
    <div className="app-shell">
      <aside className={"sidebar" + (mobileNavOpen ? " mobile-open" : "")}>
        <Link className="brand" to="/" aria-label="ASTRA dashboard">
          <span className="brand-mark"><Activity size={19} strokeWidth={2.4} /></span>
          <span><strong>ASTRA</strong><small>MARKET INTELLIGENCE</small></span>
        </Link>
        <div className="workspace-label">RESEARCH TERMINAL <span className="status-dot" /></div>
        <nav className="nav-list" aria-label="Main navigation">
          {navItems.filter((item) => ["/", "/market", "/scanner", "/signals", "/research", "/settings"].includes(item.path)).map(({ label, path, phase, icon: Icon }) => (
            <NavLink key={path} to={path} end={path === "/"} onClick={() => setMobileNavOpen(false)} className={({ isActive }) => "nav-item" + (isActive ? " active" : "")}>
              <Icon size={16} strokeWidth={1.8} /><span>{label}</span>
              {phase > 1 && <span className="phase-tag">P{phase}</span>}
            </NavLink>
          ))}
          <details className="nav-research-group">
            <summary><SlidersHorizontal size={16} strokeWidth={1.8} /><span>Advanced research</span></summary>
            {navItems.filter((item) => !["/", "/market", "/scanner", "/signals", "/research", "/settings"].includes(item.path)).map(({ label, path, phase, icon: Icon }) => (
              <NavLink key={path} to={path} onClick={() => setMobileNavOpen(false)} className={({ isActive }) => "nav-item" + (isActive ? " active" : "")}>
                <Icon size={16} strokeWidth={1.8} /><span>{label}</span>
                {phase > 1 && <span className="phase-tag">P{phase}</span>}
              </NavLink>
            ))}
          </details>
        </nav>
        <div className="sidebar-footer">
          <div className="footer-status"><span className="pulse-dot" /> PAPER / LIVE EXECUTION OFF</div>
          <p>Research first. Execution stays disabled until validated and authorized.</p>
        </div>
      </aside>

      {mobileNavOpen && <button className="mobile-nav-scrim" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
      <main className="main-shell">
        <header className="topbar">
          <button className="mobile-nav-toggle" aria-label={mobileNavOpen ? "Close navigation" : "Open navigation"} aria-expanded={mobileNavOpen} onClick={() => setMobileNavOpen(!mobileNavOpen)}>{mobileNavOpen ? <X size={18} /> : <Menu size={18} />}</button>
          <div className="mobile-brand"><span className="brand-mark"><Activity size={18} /></span><strong>ASTRA</strong></div>
          <div className="breadcrumbs"><span>ASTRA</span><span className="crumb-sep">/</span><strong>{title}</strong></div>
          <div className="topbar-actions">
            <div className="market-status"><span className="status-dot muted" />{system?.market_data === "available" ? "Data provider configured" : "Market data unavailable"}</div>
            <button className="icon-button" aria-label="Notifications"><Bell size={17} /></button>
            <Link className="user-chip" to="/settings" title={userEmail ?? "Account settings"}>{userEmail ? userEmail.slice(0, 1).toUpperCase() : "A"}</Link>
          </div>
        </header>

        {apiError && <div className="api-banner" role="status">API is not responding. Dashboard values remain unavailable until the backend starts.</div>}

        <Routes>
          <Route path="/" element={<DecisionWorkspace />} />
          <Route path="/stock/:exchange/:symbol" element={<DecisionWorkspace />} />
          <Route path="/fundamentals" element={<FundamentalsWorkspace />} />
          <Route path="/settings" element={<SettingsPage userEmail={userEmail} userId={userId} onSignOut={signOut} />} />
          {navItems.filter((item) => item.path !== "/" && item.path !== "/settings" && item.path !== "/fundamentals").map((item) => (
            <Route key={item.path} path={item.path} element={isPhase2Section(item.path) ? <MarketWorkspace section={item.path} /> : <ModulePage title={item.label} phase={item.phase} description={moduleCopy[item.path]} />} />
          ))}
          <Route path="*" element={<MarketWorkspace section="/" />} />
        </Routes>
      </main>
    </div>
  );
}

function StatusRow({ label, value, detail }: { label: string; value: string; detail?: string }) {
  const ready = value === "available";
  return <div className="status-row"><span className="status-row-label"><span className={"status-indicator " + (ready ? "ready" : "")} />{label}</span><span className="status-row-value">{detail ?? value}</span></div>;
}

function ModulePage({ title, phase, description }: { title: string; phase: number; description?: string }) {
  return <div className="page-content module-page">
    <section className="page-heading"><div><div className="eyebrow">DEVELOPMENT ROADMAP <span className="phase-label">PHASE {phase}</span></div><h1>{title}</h1><p>{description}</p></div></section>
    <section className="panel module-state">
      <div className="empty-icon"><CalendarDays size={19} /></div>
      <span className="foundation-tag">PLANNED</span>
      <h2>This workspace is not implemented yet</h2>
      <p>ASTRA marks each capability as unavailable until its data sources, methodology, and validation requirements are in place.</p>
      <Link to="/" className="button button-primary">Return to dashboard</Link>
    </section>
  </div>;
}

function SettingsPage({ userEmail, userId, onSignOut }: { userEmail: string | null; userId: string | null; onSignOut: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) {
      setMessage("Add the Supabase publishable key to the Vite environment, then restart the frontend.");
      return;
    }
    setBusy(true);
    setMessage("");
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    setMessage(error ? error.message : "Signed in.");
    setBusy(false);
  }

  return <div className="page-content settings-page">
    <section className="page-heading"><div><div className="eyebrow">ACCOUNT & CONFIGURATION</div><h1>Settings</h1><p>Manage identity and environment readiness.</p></div></section>
    <section className="panel settings-card">
      <div className="panel-heading"><div><span className="eyebrow">SUPABASE AUTH</span><h2>{userEmail ? "Account connected" : "Sign in"}</h2></div><span className={"foundation-tag " + (supabaseConfigured ? "configured" : "")}>{supabaseConfigured ? "CONFIGURED" : "SETUP REQUIRED"}</span></div>
      {userEmail ? <div className="signed-in"><p>Signed in as <strong>{userEmail}</strong></p><p className="form-hint">Your Supabase user ID for the personal Upstox access allowlist:</p><code className="user-id-value">{userId ?? "Loading…"}</code><button className="button button-quiet" onClick={onSignOut}>Sign out</button></div> : <form className="auth-form" onSubmit={signIn}>
        <label>Email<input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        <button className="button button-primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <p className="form-hint">Authentication remains unavailable until Supabase project values are configured.</p>
      </form>}
      {message && <p role="status" className="form-message">{message}</p>}
    </section>
    <section className="panel settings-card"><div className="panel-heading"><div><span className="eyebrow">INTEGRATIONS</span><h2>Provider status</h2></div><Settings size={18} className="panel-icon" /></div>
      <StatusRow label="Market data" value="unavailable" detail={import.meta.env.VITE_MARKET_DATA_PROVIDER?.toLowerCase() === "upstox" ? "Upstox personal-use feed; owner sign-in required" : "Licensed provider not configured"} />
      <StatusRow label="OpenAI research" value="unavailable" detail="Server key and model access required" />
      <StatusRow label="Broker execution" value="disabled" detail="Disabled by default" />
    </section>
  </div>;
}

export default App;
