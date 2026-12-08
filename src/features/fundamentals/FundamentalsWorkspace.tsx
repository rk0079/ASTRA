import { useCallback, useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from "react";
import { AlertTriangle, Check, ClipboardCheck, ExternalLink, FileSearch, FileText, UploadCloud } from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import pdfWorker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { supabase } from "../../lib/supabase";

pdfjs.GlobalWorkerOptions.workerSrc = pdfWorker;

const BUCKET = "fundamental-filings";
const MAX_FILE_BYTES = 20 * 1024 * 1024;

const CHECKS = [
  { id: "filing_recency", label: "Filing quality, reporting basis, recency, and restatements", description: "Confirm period, consolidated or standalone basis, currency and units, audit status, restatements, and filing date.", terms: ["consolidated", "standalone", "reporting period", "restated", "audited", "quarter ended", "year ended"] },
  { id: "income_trend", label: "Income statement growth, margins, and per-share earnings", description: "Compare revenue, operating profit, net profit, margins, and earnings per share across periods.", terms: ["revenue from operations", "total income", "profit after tax", "profit before tax", "earnings per share", "ebitda", "operating margin"] },
  { id: "balance_sheet", label: "Balance sheet leverage, liquidity, and solvency", description: "Review borrowings, cash, current assets and liabilities, net worth, and near-term obligations.", terms: ["total assets", "borrowings", "current liabilities", "current assets", "net worth", "cash and cash equivalents", "total debt"] },
  { id: "cash_flow_quality", label: "Cash flow, working capital, and earnings quality", description: "Compare operating cash flow with reported profit and inspect receivables, inventory, and working capital.", terms: ["cash flow from operating", "operating activities", "working capital", "trade receivables", "inventory", "cash generated from operations"] },
  { id: "profitability", label: "Profitability, returns, and capital allocation", description: "Assess return on capital, return on equity, margins, reinvestment, dividends, and capital expenditure.", terms: ["return on capital employed", "return on equity", "roce", "roe", "capital expenditure", "dividend", "operating margin"] },
  { id: "valuation_peers", label: "Valuation scenarios and comparable companies", description: "Record the valuation method, key assumptions, downside case, and comparable-company basis.", terms: ["price earnings", "price-to-earnings", "book value", "market capitalization", "competitor", "peer", "valuation"] },
  { id: "shareholding_dilution", label: "Shareholding changes, pledges, and dilution", description: "Review promoter and public ownership, pledged holdings, new issuance, and diluted share count.", terms: ["shareholding pattern", "promoter holding", "pledged", "pledge", "public shareholding", "diluted", "equity share capital"] },
  { id: "corporate_actions", label: "Corporate actions and material exchange disclosures", description: "Check for dividends, splits, mergers, acquisitions, related-party items, and material disclosures.", terms: ["corporate action", "dividend", "bonus", "stock split", "merger", "acquisition", "material disclosure", "related party"] },
  { id: "auditor_governance", label: "Auditor, governance, and accounting-quality flags", description: "Look for qualifications, going-concern language, internal-control issues, related parties, and governance concerns.", terms: ["qualified opinion", "auditor", "going concern", "internal control", "fraud", "contingent liability", "related party", "resignation"] },
] as const;

type CheckId = typeof CHECKS[number]["id"];
type Assessment = "positive" | "neutral" | "negative" | "";
type FilingExcerpt = { page: number; excerpt: string };
type PdfExtractionResult = { status: "extracted" | "needs_ocr" | "failed"; pages: number; characters: number; excerpts: Partial<Record<CheckId, FilingExcerpt[]>>; error: string | null };
type Filing = {
  id: string;
  symbol: string;
  exchange: string;
  company_name: string | null;
  report_period_end: string;
  filing_type: string;
  source_url: string;
  official_source_confirmed: boolean;
  storage_path: string;
  file_name: string;
  extraction_status: "extracted" | "needs_ocr" | "failed";
  extracted_pages: number;
  extracted_characters: number;
  extraction_error: string | null;
  evidence_excerpts: Partial<Record<CheckId, FilingExcerpt[]>>;
  created_at: string;
};
type CheckDraft = { assessment: Assessment; verified: boolean; evidence_excerpt: string; page_number: string; filing_id: string };
type Review = { id: string; symbol: string; exchange: string; checks: Partial<Record<CheckId, { assessment: Assessment; verified: boolean; evidence_excerpt: string; page_number: number; filing_ids: string[] }>>; review_state: "pending" | "complete"; verified_at: string | null };

const newDraft = (): Record<CheckId, CheckDraft> => Object.fromEntries(CHECKS.map(({ id }) => [id, { assessment: "", verified: false, evidence_excerpt: "", page_number: "", filing_id: "" }])) as Record<CheckId, CheckDraft>;

export function FundamentalsWorkspace() {
  const [userId, setUserId] = useState<string | null>(null);
  const [filings, setFilings] = useState<Filing[]>([]);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [symbol, setSymbol] = useState("");
  const [exchange, setExchange] = useState("NSE");
  const [companyName, setCompanyName] = useState("");
  const [periodEnd, setPeriodEnd] = useState("");
  const [filingType, setFilingType] = useState("annual_report");
  const [sourceUrl, setSourceUrl] = useState("");
  const [officialConfirmed, setOfficialConfirmed] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [selectedSymbol, setSelectedSymbol] = useState("");
  const [draft, setDraft] = useState<Record<CheckId, CheckDraft>>(newDraft);

  const loadRecords = useCallback(async () => {
    if (!supabase) {
      setLoading(false);
      return;
    }
    const { data: sessionData } = await supabase.auth.getSession();
    const currentUserId = sessionData.session?.user.id ?? null;
    setUserId(currentUserId);
    if (!currentUserId) {
      setFilings([]);
      setReviews([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    const [filingResult, reviewResult] = await Promise.all([
      supabase.from("fundamental_filings").select("*").order("report_period_end", { ascending: false }).limit(100),
      supabase.from("fundamental_reviews").select("*").order("updated_at", { ascending: false }).limit(100),
    ]);
    if (filingResult.error || reviewResult.error) {
      setError(filingResult.error?.message ?? reviewResult.error?.message ?? "Could not load filing records.");
    } else {
      setFilings((filingResult.data ?? []) as Filing[]);
      setReviews((reviewResult.data ?? []) as Review[]);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadRecords();
    const subscription = supabase?.auth.onAuthStateChange(() => window.setTimeout(() => void loadRecords(), 0));
    return () => subscription?.data.subscription.unsubscribe();
  }, [loadRecords]);

  const eligibleFilings = useMemo(
    () => filings.filter((filing) => filing.symbol === selectedSymbol.split("|")[1] && filing.exchange === selectedSymbol.split("|")[0] && filing.extraction_status === "extracted" && filing.official_source_confirmed),
    [filings, selectedSymbol],
  );
  const selectedReview = useMemo(
    () => reviews.find((review) => `${review.exchange}|${review.symbol}` === selectedSymbol),
    [reviews, selectedSymbol],
  );

  useEffect(() => {
    const saved = selectedReview?.checks;
    const restored = newDraft();
    for (const { id } of CHECKS) {
      const item = saved?.[id];
      if (!item) continue;
      restored[id] = {
        assessment: item.assessment ?? "",
        verified: item.verified === true,
        evidence_excerpt: item.evidence_excerpt ?? "",
        page_number: item.page_number ? String(item.page_number) : "",
        filing_id: item.filing_ids?.[0] ?? "",
      };
    }
    setDraft(restored);
  }, [selectedReview]);

  const symbolOptions = useMemo(() => {
    const options = new Map<string, { key: string; label: string }>();
    for (const filing of filings) {
      const key = `${filing.exchange}|${filing.symbol}`;
      options.set(key, { key, label: `${filing.symbol} · ${filing.exchange}` });
    }
    return [...options.values()];
  }, [filings]);

  function updateCheck(id: CheckId, patch: Partial<CheckDraft>) {
    setDraft((current) => ({ ...current, [id]: { ...current[id], ...patch, verified: patch.verified ?? false } }));
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    setSelectedFile(event.target.files?.[0] ?? null);
    setError("");
  }

  async function uploadFiling(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setError("");
    if (!supabase || !userId) {
      setError("Sign in to ASTRA before uploading a filing.");
      return;
    }
    if (!selectedFile) {
      setError("Choose a PDF first.");
      return;
    }
    if (!sourceUrl.trim().startsWith("https://")) {
      setError("Enter the HTTPS URL of the official issuer or exchange filing.");
      return;
    }
    if ((selectedFile.type && selectedFile.type !== "application/pdf") || !selectedFile.name.toLowerCase().endsWith(".pdf") || selectedFile.size > MAX_FILE_BYTES) {
      setError("Upload a PDF smaller than 20 MB.");
      return;
    }
    let parsed: PdfExtractionResult;
    setBusy(true);
    try {
      parsed = await extractPdf(selectedFile);
    } catch (reason) {
      parsed = { status: "failed", pages: 0, characters: 0, excerpts: {}, error: reason instanceof Error ? reason.message : "Could not extract text from this PDF." };
    }
    const safeName = selectedFile.name.replace(/[^a-zA-Z0-9._-]+/g, "_").slice(-120) || "filing.pdf";
    const storagePath = `${userId}/${crypto.randomUUID()}-${safeName}`;
    const storageResult = await supabase.storage.from(BUCKET).upload(storagePath, selectedFile, { contentType: "application/pdf", upsert: false });
    if (storageResult.error) {
      setError(storageResult.error.message);
      setBusy(false);
      return;
    }
    const insertResult = await supabase.from("fundamental_filings").insert({
      user_id: userId,
      symbol: symbol.trim().toUpperCase(),
      exchange,
      company_name: companyName.trim() || null,
      report_period_end: periodEnd,
      filing_type: filingType,
      source_url: sourceUrl.trim(),
      official_source_confirmed: officialConfirmed,
      storage_path: storagePath,
      file_name: selectedFile.name,
      mime_type: "application/pdf",
      file_size_bytes: selectedFile.size,
      extraction_status: parsed.status,
      extracted_pages: parsed.pages,
      extracted_characters: parsed.characters,
      extraction_error: parsed.error,
      evidence_excerpts: parsed.excerpts,
    }).select("*").single();
    if (insertResult.error) {
      await supabase.storage.from(BUCKET).remove([storagePath]);
      setError(insertResult.error.message);
      setBusy(false);
      return;
    }
    setFilings((current) => [insertResult.data as Filing, ...current]);
    setSelectedSymbol(`${exchange}|${symbol.trim().toUpperCase()}`);
    setMessage(parsed.status === "extracted"
      ? `Text extracted from ${parsed.pages} pages. Review the source excerpts below before saving any assessment.`
      : parsed.status === "needs_ocr"
        ? "The PDF has no selectable text. It is saved privately but needs OCR or a text-based copy before it can support a review."
        : `The PDF was saved privately, but extraction failed: ${parsed.error ?? "unknown PDF error"}`);
    setSelectedFile(null);
    setSourceUrl("");
    setOfficialConfirmed(false);
    setBusy(false);
  }

  async function saveReview() {
    setMessage("");
    setError("");
    if (!supabase || !userId || !selectedSymbol) {
      setError("Choose a listed company with an uploaded filing first.");
      return;
    }
    const [reviewExchange, reviewSymbol] = selectedSymbol.split("|");
    const checks = Object.fromEntries(CHECKS.map(({ id }) => {
      const item = draft[id];
      return [id, {
        assessment: item.assessment || "unrated",
        verified: item.verified,
        evidence_excerpt: item.evidence_excerpt.trim(),
        page_number: Number(item.page_number) || 0,
        filing_ids: item.filing_id ? [item.filing_id] : [],
      }];
    }));
    setBusy(true);
    const { data, error: saveError } = await supabase.from("fundamental_reviews").upsert({
      user_id: userId,
      symbol: reviewSymbol,
      exchange: reviewExchange,
      checks,
    }, { onConflict: "user_id,symbol,exchange" }).select("*").single();
    if (saveError) {
      setError(saveError.message);
    } else {
      setReviews((current) => [data as Review, ...current.filter((item) => item.symbol !== reviewSymbol || item.exchange !== reviewExchange)]);
      setMessage(data.review_state === "complete"
        ? "All nine checks are saved and verified. The signal engine will apply this review on the next scan."
        : "Draft saved. Every check still needs a rating, evidence page, source filing, and your verification before Buy/Sell can be considered.");
    }
    setBusy(false);
  }

  async function openFiling(filing: Filing) {
    if (!supabase) return;
    const { data, error: signedUrlError } = await supabase.storage.from(BUCKET).createSignedUrl(filing.storage_path, 60);
    if (signedUrlError) {
      setError(signedUrlError.message);
      return;
    }
    window.open(data.signedUrl, "_blank", "noopener,noreferrer");
  }

  return <div className="page-content fundamentals-page">
    <section className="page-heading"><div><div className="eyebrow">OFFICIAL FILINGS · MANUAL VERIFICATION <span className="phase-label">SIGNALS GATED</span></div><h1>Fundamental review</h1><p>Upload official company filings. ASTRA extracts page-linked text; you assess and verify every required category before signals can use it.</p></div></section>

    {!supabase && <section className="workspace-alert fundamental-gate-alert"><AlertTriangle size={16} /><span>Supabase is not configured. Sign-in and private filing storage are unavailable.</span></section>}
    {supabase && !userId && !loading && <section className="panel fundamental-empty"><FileSearch size={22} /><h2>Sign in to your ASTRA account</h2><p>Official filings and review records are private to your account. Open Settings to sign in.</p></section>}

    {userId && <>
      <section className="panel fundamentals-upload-panel">
        <div className="panel-heading"><div><span className="eyebrow">PRIVATE STORAGE · PDF TEXT EXTRACTION</span><h2>Upload an official filing</h2></div><span className="foundation-tag configured">20 MB MAX</span></div>
        <form className="fundamental-upload-form" onSubmit={(event) => void uploadFiling(event)}>
          <label>Stock symbol<input required maxLength={32} value={symbol} onChange={(event) => setSymbol(event.target.value.toUpperCase())} placeholder="e.g. TATASTEEL" pattern="[A-Z0-9][A-Z0-9.&_-]{0,31}" /></label>
          <label>Exchange<select value={exchange} onChange={(event) => setExchange(event.target.value)}><option value="NSE">NSE</option><option value="BSE">BSE</option></select></label>
          <label>Company name<input value={companyName} onChange={(event) => setCompanyName(event.target.value)} maxLength={160} placeholder="Optional" /></label>
          <label>Period end<input type="date" required value={periodEnd} onChange={(event) => setPeriodEnd(event.target.value)} /></label>
          <label>Filing type<select value={filingType} onChange={(event) => setFilingType(event.target.value)}><option value="annual_report">Annual report</option><option value="quarterly_results">Quarterly results</option><option value="shareholding_pattern">Shareholding pattern</option><option value="corporate_announcement">Corporate announcement</option><option value="other_official_filing">Other official filing</option></select></label>
          <label className="fundamental-source-field">Official source URL<input type="url" required value={sourceUrl} onChange={(event) => setSourceUrl(event.target.value)} placeholder="https://issuer-or-exchange.example/filing.pdf" /></label>
          <label className="fundamental-file-field">PDF filing<input type="file" accept="application/pdf,.pdf" required onChange={handleFileChange} /><small>Searchable PDF only · scanned image PDFs need OCR</small></label>
          <label className="fundamental-confirm-field"><input type="checkbox" required checked={officialConfirmed} onChange={(event) => setOfficialConfirmed(event.target.checked)} /><span>I confirm this is an official issuer or exchange filing and the source link is correct.</span></label>
          <button className="button button-primary" type="submit" disabled={busy}>{busy ? "Extracting and saving…" : <><UploadCloud size={14} />Extract and upload privately</>}</button>
        </form>
      </section>

      {(message || error) && <div className={`workspace-alert ${error ? "fundamental-error" : "fundamental-success"}`} role="status">{error ? <AlertTriangle size={15} /> : <Check size={15} />}<span>{error || message}</span></div>}

      <section className="panel fundamental-filings-panel">
        <div className="panel-heading"><div><span className="eyebrow">YOUR ACCOUNT ONLY</span><h2>Uploaded filings</h2></div><span className="foundation-tag">{loading ? "LOADING" : `${filings.length} FILES`}</span></div>
        {filings.length ? <div className="fundamental-filings-list">{filings.map((filing) => <article className="fundamental-filing-row" key={filing.id}>
          <FileText size={17} />
          <div className="fundamental-filing-main"><strong>{filing.symbol} · {filing.file_name}</strong><span>{filing.exchange} · period ending {filing.report_period_end} · {filing.extracted_pages} pages · {filing.extracted_characters.toLocaleString()} characters</span><a href={filing.source_url} target="_blank" rel="noreferrer">Official source <ExternalLink size={11} /></a></div>
          <span className={`foundation-tag ${filing.extraction_status === "extracted" ? "configured" : ""}`}>{filing.extraction_status.replace("_", " ").toUpperCase()}</span>
          <button className="button button-quiet" type="button" onClick={() => void openFiling(filing)}>Open PDF</button>
        </article>)}</div> : <p className="fundamental-muted">No filings uploaded yet. Add official reports above to create page-linked evidence.</p>}
      </section>

      <section className="panel fundamental-review-panel">
        <div className="panel-heading"><div><span className="eyebrow">ALL NINE CATEGORIES REQUIRED</span><h2>Verify the fundamentals</h2></div><span className={`foundation-tag ${selectedReview?.review_state === "complete" ? "configured" : ""}`}>{selectedReview?.review_state === "complete" ? "VERIFIED" : "PENDING"}</span></div>
        <div className="fundamental-review-toolbar">
          <label>Company under review<select value={selectedSymbol} onChange={(event) => setSelectedSymbol(event.target.value)}><option value="">Select a company</option>{symbolOptions.map((item) => <option value={item.key} key={item.key}>{item.label}</option>)}</select></label>
          {selectedReview?.verified_at && <small>Verified {new Date(selectedReview.verified_at).toLocaleString()}</small>}
        </div>
        {!selectedSymbol ? <p className="fundamental-muted">Upload at least one filing to start a company review.</p> : !eligibleFilings.length ? <p className="fundamental-warning"><AlertTriangle size={14} />This company has no text-extracted filing confirmed as official. Upload and verify one before rating the checks.</p> : <>
          <div className="fundamental-checks">{CHECKS.map((check) => {
            const item = draft[check.id];
            const excerpts = eligibleFilings.flatMap((filing) => (filing.evidence_excerpts[check.id] ?? []).map((excerpt) => ({ filing, ...excerpt })));
            return <article className="fundamental-check-card" key={check.id}>
              <div className="fundamental-check-title"><div><span className="eyebrow">{check.id.replaceAll("_", " ").toUpperCase()}</span><h3>{check.label}</h3><p>{check.description}</p></div><span className={`foundation-tag ${item.verified ? "configured" : ""}`}>{item.verified ? "VERIFIED" : "REVIEW NEEDED"}</span></div>
              {excerpts.length > 0 && <div className="fundamental-excerpts"><small>EXTRACTED EVIDENCE · CLICK TO USE</small>{excerpts.slice(0, 6).map(({ filing, page, excerpt }, index) => <button type="button" key={`${filing.id}-${page}-${index}`} onClick={() => updateCheck(check.id, { filing_id: filing.id, page_number: String(page), evidence_excerpt: excerpt })}><strong>{filing.file_name} · p. {page}</strong><span>{excerpt}</span></button>)}</div>}
              <div className="fundamental-check-fields">
                <label>Assessment<select value={item.assessment} onChange={(event) => updateCheck(check.id, { assessment: event.target.value as Assessment })}><option value="">Choose assessment</option><option value="positive">Favorable</option><option value="neutral">Mixed / neutral</option><option value="negative">Adverse / risk</option></select></label>
                <label>Source filing<select value={item.filing_id} onChange={(event) => updateCheck(check.id, { filing_id: event.target.value })}><option value="">Choose filing</option>{eligibleFilings.map((filing) => <option key={filing.id} value={filing.id}>{filing.file_name} · {filing.report_period_end}</option>)}</select></label>
                <label>Page number<input type="number" min="1" max="10000" value={item.page_number} onChange={(event) => updateCheck(check.id, { page_number: event.target.value })} /></label>
                <label className="fundamental-evidence-field">Evidence and your reasoning<textarea value={item.evidence_excerpt} onChange={(event) => updateCheck(check.id, { evidence_excerpt: event.target.value })} rows={3} placeholder="Review the cited page, note the relevant fact and its implication…" /></label>
                <label className="fundamental-verify-field"><input type="checkbox" checked={item.verified} disabled={!item.assessment || !item.filing_id || Number(item.page_number) < 1 || item.evidence_excerpt.trim().length < 10} onChange={(event) => updateCheck(check.id, { verified: event.target.checked })} /><span>I checked this source page and agree with the assessment.</span></label>
              </div>
            </article>;
          })}</div>
          <div className="fundamental-save-row"><p>ASTRA can issue a directional signal only when all nine checks are verified and the computed fundamental bias agrees with the technical setup.</p><button className="button button-primary" type="button" onClick={() => void saveReview()} disabled={busy}><ClipboardCheck size={14} />{busy ? "Saving…" : "Save verified review"}</button></div>
        </>}
      </section>
      <footer className="page-footer">Text is extracted locally in your browser and only short page-linked excerpts are saved for review. PDFs stay in private Supabase storage; scanned PDFs require OCR before ASTRA can use them.</footer>
    </>}
  </div>;
}

async function extractPdf(file: File): Promise<PdfExtractionResult> {
  const data = new Uint8Array(await file.arrayBuffer());
  const pdf = await pdfjs.getDocument({ data, useSystemFonts: true }).promise;
  if (pdf.numPages > 800) throw new Error("This report exceeds the 800-page extraction limit.");
  const pages: { page: number; text: string }[] = [];
  let characters = 0;
  for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
    const page = await pdf.getPage(pageNumber);
    const content = await page.getTextContent();
    const text = content.items.map((item) => "str" in item ? item.str : "").filter(Boolean).join(" ").replace(/\s+/g, " ").trim();
    characters += text.length;
    if (text) pages.push({ page: pageNumber, text });
  }
  if (characters < 250) {
    await pdf.destroy();
    return { status: "needs_ocr", pages: pdf.numPages, characters, excerpts: {}, error: "No selectable PDF text was found; this may be a scanned document." };
  }
  const excerpts: Partial<Record<CheckId, FilingExcerpt[]>> = {};
  for (const check of CHECKS) {
    const matches: FilingExcerpt[] = [];
    for (const page of pages) {
      const lower = page.text.toLowerCase();
      for (const term of check.terms) {
        const index = lower.indexOf(term);
        if (index < 0) continue;
        const start = Math.max(0, index - 105);
        const end = Math.min(page.text.length, index + term.length + 190);
        const excerpt = `${start > 0 ? "…" : ""}${page.text.slice(start, end).trim()}${end < page.text.length ? "…" : ""}`;
        if (!matches.some((item) => item.page === page.page && item.excerpt === excerpt)) matches.push({ page: page.page, excerpt });
        if (matches.length >= 3) break;
      }
      if (matches.length >= 3) break;
    }
    if (matches.length) excerpts[check.id] = matches;
  }
  await pdf.destroy();
  return { status: "extracted", pages: pdf.numPages, characters, excerpts, error: null };
}

