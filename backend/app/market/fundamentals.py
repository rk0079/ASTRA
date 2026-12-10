"""Automatic fundamental extraction and fail-closed directional signal gating."""

from __future__ import annotations

import re
from typing import Any, Iterable


FUNDAMENTAL_CHECKS = (
    {"id": "income_trend", "label": "Revenue, operating profit, net profit, margins, and growth"},
    {"id": "balance_sheet", "label": "Assets, liabilities, debt, working capital, and liquidity"},
    {"id": "cash_flow_quality", "label": "Operating cash flow, free cash flow, and cash conversion"},
    {"id": "profitability", "label": "ROE, ROCE, ROA, and return trends"},
    {"id": "valuation_peers", "label": "Valuation ratios, sector comparisons, peers, and intrinsic value"},
    {"id": "shareholding_dilution", "label": "Promoter and institutional ownership, pledging, and dilution"},
    {"id": "corporate_actions", "label": "Dividends, splits, rights, and material disclosures"},
    {"id": "business_management", "label": "Business moat, customer concentration, management, and capital allocation"},
    {"id": "auditor_governance", "label": "Audit opinions, related parties, governance, and accounting forensics"},
)


def analyze_fundamentals(
    instrument: dict[str, Any],
    provider_payload: dict[str, Any],
) -> dict[str, Any]:
    """Turn Upstox's structured company data into sourced facts and explicit evidence gaps."""
    endpoints = provider_payload.get("endpoints") if isinstance(provider_payload.get("endpoints"), dict) else {}
    data = {
        name: item.get("data")
        for name, item in endpoints.items()
        if isinstance(item, dict) and item.get("state") == "available"
    }
    metrics: list[dict[str, Any]] = []
    trends: list[dict[str, Any]] = []
    findings: list[str] = []

    yearly_income = data.get("income_statement_yearly") if isinstance(data.get("income_statement_yearly"), dict) else {}
    quarterly_income = data.get("income_statement_quarterly") if isinstance(data.get("income_statement_quarterly"), dict) else {}
    income_categories = _categories(yearly_income.get("income_statement"))
    latest_net_profit = _latest(income_categories.get("net_profit", []))
    for category, label in (
        ("revenue", "Revenue"),
        ("operating_profit", "Operating profit"),
        ("net_profit", "Net profit"),
    ):
        history = income_categories.get(category, [])
        current = _latest(history)
        previous = history[1] if len(history) > 1 else None
        if current:
            metrics.append(_metric(label, current.get("value"), "INR crore", current.get("period"), "income_statement_yearly"))
            if previous and _number(previous.get("value")) not in (None, 0):
                growth = (_number(current.get("value")) - _number(previous.get("value"))) / abs(_number(previous.get("value"))) * 100
                trends.append({"label": f"{label} year-over-year", "value": round(growth, 2), "unit": "%", "period": current.get("period")})
                metrics.append(_metric(f"{label} year-over-year", round(growth, 2), "%", current.get("period"), "income_statement_yearly"))

    annual_details = _line_items(yearly_income.get("full_statement"))
    eps_row = _find_line(annual_details, ("earnings per share", "eps"))
    eps_latest = _latest(eps_row.get("history", [])) if eps_row else None
    if eps_latest:
        metrics.append(_metric("Earnings per share", eps_latest.get("value"), "INR/share", eps_latest.get("period"), "income_statement_yearly"))
    for category, label in (("revenue", "Revenue"), ("net_profit", "Net profit")):
        history = income_categories.get(category, [])
        if len(history) >= 4:
            newest = _number(history[0].get("value"))
            oldest = _number(history[3].get("value"))
            if newest is not None and oldest is not None and newest >= 0 and oldest > 0:
                cagr = ((newest / oldest) ** (1 / 3) - 1) * 100
                metrics.append(_metric(f"{label} 3-year CAGR", round(cagr, 2), "%", f"{history[3].get('period')} to {history[0].get('period')}", "income_statement_yearly"))
    revenue = _find_line(annual_details, ("revenue", "sales")) or _latest(income_categories.get("revenue", []))
    operating_profit = _find_line(annual_details, ("operating profit", "ebitda", "ebit")) or _latest(income_categories.get("operating_profit", []))
    net_profit = _latest(income_categories.get("net_profit", []))
    if revenue and operating_profit and _number(revenue.get("value")) not in (None, 0):
        op_margin = _number(operating_profit.get("value")) / _number(revenue.get("value")) * 100
        metrics.append(_metric("Operating profit / revenue", round(op_margin, 2), "%", revenue.get("period"), "income_statement_yearly"))
    if revenue and net_profit and _number(revenue.get("value")) not in (None, 0):
        net_margin = _number(net_profit.get("value")) / _number(revenue.get("value")) * 100
        metrics.append(_metric("Net profit margin", round(net_margin, 2), "%", revenue.get("period"), "income_statement_yearly"))

    quarter_categories = _categories(quarterly_income.get("income_statement"))
    for category, label in (("revenue", "Quarterly revenue"), ("operating_profit", "Quarterly operating profit"), ("net_profit", "Quarterly net profit")):
        current = _latest(quarter_categories.get(category, []))
        if current:
            metrics.append(_metric(label, current.get("value"), "INR crore", current.get("period"), "income_statement_quarterly"))

    balance = data.get("balance_sheet") if isinstance(data.get("balance_sheet"), dict) else {}
    balance_history = _list(balance.get("history"))
    balance_details = _line_items(balance.get("full_statement"))
    latest_balance = balance_history[0] if balance_history else {}
    if latest_balance:
        for field, label in (("total_asset", "Total assets"), ("total_liability", "Total liabilities")):
            if latest_balance.get(field) is not None:
                metrics.append(_metric(label, latest_balance[field], "INR crore", latest_balance.get("period"), "balance_sheet"))
    balance_line_metrics = (
        (("current assets",), "Current assets"),
        (("current liabilities",), "Current liabilities"),
        (("borrowings", "total debt", "long term debt", "short term debt"), "Borrowings / debt"),
        (("inventory",), "Inventory"),
        (("trade receivable", "receivable"), "Receivables"),
        (("cash and cash equivalents", "cash equivalents", "cash & cash equivalents"), "Cash and cash equivalents"),
    )
    found_balance: dict[str, dict[str, Any]] = {}
    for patterns, label in balance_line_metrics:
        row = _find_line(balance_details, patterns)
        current = _latest(row.get("history", [])) if row else None
        if current:
            found_balance[label] = current
            metrics.append(_metric(label, current.get("value"), "INR crore", current.get("period"), "balance_sheet"))
    current_assets = _number(found_balance.get("Current assets", {}).get("value"))
    current_liabilities = _number(found_balance.get("Current liabilities", {}).get("value"))
    if current_assets is not None and current_liabilities and current_liabilities > 0:
        metrics.append(_metric("Current ratio", round(current_assets / current_liabilities, 2), "x", found_balance["Current liabilities"].get("period"), "balance_sheet"))

    cash_flow = data.get("cash_flow") if isinstance(data.get("cash_flow"), dict) else {}
    cash_categories = _categories(cash_flow.get("cash_flow"))
    cash_latest: dict[str, dict[str, Any]] = {}
    for category, label in (("operating", "Operating cash flow"), ("investing", "Investing cash flow"), ("financing", "Financing cash flow")):
        current = _latest(cash_categories.get(category, []))
        if current:
            cash_latest[category] = current
            metrics.append(_metric(label, current.get("value"), "INR crore", current.get("period"), "cash_flow"))
    cfo = _number(cash_latest.get("operating", {}).get("value"))
    pat = _number(latest_net_profit.get("value")) if latest_net_profit else None
    cfo_pat = None
    if cfo is not None and pat not in (None, 0):
        cfo_pat = cfo / abs(pat)
        metrics.append(_metric("Operating cash flow / net profit", round(cfo_pat, 2), "x", cash_latest["operating"].get("period"), "cash_flow"))
        if cfo < 0 < pat:
            findings.append("Operating cash flow is negative while reported net profit is positive; investigate earnings conversion.")
        elif cfo_pat < 0.8:
            findings.append("Operating cash flow is below 0.8x net profit for the latest comparable annual period; check working-capital movements and earnings quality.")
    capex_row = _find_line(_line_items(cash_flow.get("full_statement")), ("capital expenditure", "purchase of property", "purchase of fixed assets", "purchase of ppe"))
    capex = _number(_latest(capex_row.get("history", [])).get("value")) if capex_row and _latest(capex_row.get("history", [])) else None
    if cfo is not None and capex is not None:
        # Provider statements commonly report capex as a negative investing cash flow.
        fcf = cfo + capex if capex < 0 else cfo - capex
        metrics.append(_metric("Free cash flow (derived: CFO less capex)", round(fcf, 2), "INR crore", cash_latest.get("operating", {}).get("period"), "cash_flow"))

    ratios_data = data.get("key_ratios")
    ratios = _ratio_map(ratios_data)
    for name, row in ratios.items():
        metrics.append({
            "label": name,
            "value": row.get("company_value"),
            "unit": "",
            "period": "latest provider value",
            "sector_value": row.get("sector_value"),
            "source_endpoint": "key_ratios",
        })
        company_value = _number(row.get("company_value"))
        sector_value = _number(row.get("sector_value"))
        if company_value is not None and sector_value is not None:
            relation = "above" if company_value > sector_value else "below" if company_value < sector_value else "at"
            findings.append(f"{name} is {relation} Upstox's sector benchmark ({row.get('company_value')} vs {row.get('sector_value')}).")

    holdings = _list(data.get("share_holdings"))
    holding_latest: dict[str, dict[str, Any]] = {}
    for item in holdings:
        if not isinstance(item, dict):
            continue
        history = _list(item.get("history"))
        current = history[0] if history else None
        if not current:
            continue
        category = str(item.get("category", "")).replace("_", " ").title()
        holding_latest[category] = current
        metrics.append(_metric(f"{category} ownership", current.get("value"), "%", current.get("period"), "share_holdings"))
        previous = history[1] if len(history) > 1 else None
        if previous and _number(previous.get("value")) is not None and _number(current.get("value")) is not None:
            change_pp = _number(current.get("value")) - _number(previous.get("value"))
            metrics.append(_metric(f"{category} ownership change", round(change_pp, 3), "percentage points", current.get("period"), "share_holdings"))
            if category == "Promoters" and change_pp < -1:
                findings.append(f"Promoter ownership fell by {abs(change_pp):.2f} percentage points over the latest reported quarter; investigate the reason.")

    profile_data = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    company_profile = profile_data.get("company_profile") if isinstance(profile_data.get("company_profile"), str) else None
    sector = profile_data.get("sector") if isinstance(profile_data.get("sector"), str) else None
    ratios_names = {name.lower() for name in ratios}
    income_complete = all(len(income_categories.get(name, [])) >= 4 for name in ("revenue", "operating_profit", "net_profit")) and eps_latest is not None
    income_gaps = []
    if not income_complete:
        income_gaps.append("four annual periods and EPS are required for growth/CAGR review")
    balance_gaps = []
    if not balance_history:
        balance_gaps.append("balance sheet history unavailable")
    if "Borrowings / debt" not in found_balance:
        balance_gaps.append("debt breakdown unavailable")
    if "Current assets" not in found_balance or "Current liabilities" not in found_balance:
        balance_gaps.append("current-asset/current-liability breakdown unavailable")
    if "Inventory" not in found_balance or "Receivables" not in found_balance:
        balance_gaps.append("inventory or receivables trend unavailable")
    cash_gaps = []
    if not cash_latest.get("operating"):
        cash_gaps.append("operating cash flow unavailable")
    if not cash_latest.get("investing"):
        cash_gaps.append("investing cash flow unavailable")
    if cfo_pat is None:
        cash_gaps.append("comparable-period CFO/PAT unavailable")
    if capex is None:
        cash_gaps.append("capital expenditure/free-cash-flow detail unavailable")
    profitability_gaps = [name.upper() for name in ("roe", "roce", "roa") if name not in ratios_names]
    profitability_gaps.append("historical return trend and ROIC/incremental-ROIC data unavailable")
    valuation_gaps = [name for name in ("p/e", "p/b", "ev/ebitda") if name not in ratios_names]
    if not data.get("competitors"):
        valuation_gaps.append("peer profiles unavailable")
    valuation_gaps.extend(["peer valuation multiples unavailable", "PEG, EV/Sales, DCF, EVA, and margin-of-safety inputs unavailable"])
    holding_gaps = []
    if not holding_latest:
        holding_gaps.append("quarterly shareholding data unavailable")
    holding_gaps.extend(["promoter pledging data unavailable", "equity dilution/share-count history unavailable"])
    action_data = _list(data.get("corporate_actions"))
    action_gaps = ["material exchange announcements and related-party disclosures are not included in this endpoint"]
    if not action_data:
        action_gaps.append("corporate action history unavailable")
    business_gaps = [
        "profile and sector are available, but no sourced measure for competitive moat, pricing power, market share, customer concentration, management quality, or capital allocation",
    ]
    governance_gaps = [
        "auditor opinions, qualifications, restatements, contingent liabilities, related-party transactions, governance, and forensic filing details are not supplied by these endpoints",
    ]

    sections = [
        _section("income_trend", "Income statement and growth", income_complete, income_gaps, "income_statement_yearly", trends),
        _section("balance_sheet", "Balance sheet and working capital", not balance_gaps, balance_gaps, "balance_sheet", []),
        _section("cash_flow_quality", "Cash flow and earnings quality", not cash_gaps, cash_gaps, "cash_flow", findings),
        _section("profitability", "Profitability and returns", not profitability_gaps, profitability_gaps, "key_ratios", []),
        _section("valuation_peers", "Valuation and comparable companies", not valuation_gaps, valuation_gaps, "key_ratios", []),
        _section("shareholding_dilution", "Shareholding, pledging, and dilution", not holding_gaps, holding_gaps, "share_holdings", []),
        _section("corporate_actions", "Corporate actions and disclosures", not action_gaps, action_gaps, "corporate_actions", []),
        _section("business_management", "Business quality and management", False, business_gaps, "profile", []),
        _section("auditor_governance", "Auditor, governance, and forensic checks", False, governance_gaps, "not_provided", []),
    ]
    complete_count = sum(1 for item in sections if item["state"] == "complete")
    missing_sections = [item["label"] for item in sections if item["state"] != "complete"]
    actions = [
        {
            "name": str(item.get("name", "Corporate action")),
            "date": item.get("expiry_date"),
            "amount": item.get("amount"),
            "ratio": item.get("ratio"),
            "details": [detail for detail in _list(item.get("event_details")) if isinstance(detail, dict)],
        }
        for item in action_data[:12]
        if isinstance(item, dict)
    ]
    competitors = [
        {key: item.get(key) for key in ("instrument_key", "company_profile", "sector")}
        for item in _list(data.get("competitors"))[:8]
        if isinstance(item, dict)
    ]
    source_urls = provider_payload.get("source_urls") if isinstance(provider_payload.get("source_urls"), dict) else {}
    endpoint_status = {
        name: {"state": entry.get("state"), "reason": entry.get("reason"), "source_url": source_urls.get("income_statement" if name.startswith("income_statement_") else name)}
        for name, entry in endpoints.items()
        if isinstance(entry, dict)
    }
    return {
        "instrument": {
            "symbol": str(instrument.get("symbol", "")).upper(),
            "name": str(instrument.get("name", "")),
            "exchange": str(instrument.get("exchange", "")).upper(),
            "isin": provider_payload.get("isin"),
        },
        "provider": "Upstox Fundamentals API",
        "retrieved_at": provider_payload.get("retrieved_at"),
        "reporting_basis": "Consolidated where available; INR crore for financial statements",
        "provider_notice": "This is Upstox structured company data, not the underlying exchange filing. A retrieved-at time is not the filing date.",
        "company_profile": company_profile,
        "sector": sector,
        "summary": {
            "state": "complete" if complete_count == len(sections) else "partial",
            "completed_checks": complete_count,
            "total_checks": len(sections),
            "coverage_percent": round(complete_count / len(sections) * 100),
            "bias": "incomplete" if complete_count != len(sections) else "neutral",
            "signal_gate": "pass" if complete_count == len(sections) else "blocked_incomplete_fundamentals",
            "missing_checks": missing_sections,
            "message": (
                "All required fundamental checks have evidence."
                if complete_count == len(sections)
                else f"{complete_count} of {len(sections)} fundamental sections are complete. Final Buy/Sell is withheld because the available feed does not verify: {', '.join(missing_sections)}."
            ),
        },
        "sections": sections,
        "metrics": metrics,
        "findings": list(dict.fromkeys(findings)),
        "corporate_actions": actions,
        "competitors": competitors,
        "endpoint_status": endpoint_status,
        "sources": source_urls,
    }


def fundamental_coverage_status(
    reports: dict[tuple[str, str], dict[str, Any]] | None = None,
    instruments: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    report_map = reports or {}
    items = []
    for instrument in instruments:
        symbol = str(instrument.get("symbol", "")).upper()
        exchange = str(instrument.get("exchange", "")).upper()
        report = report_map.get((symbol, exchange), {})
        summary = report.get("summary", {}) if isinstance(report, dict) else {}
        items.append({
            "symbol": symbol,
            "exchange": exchange,
            "isin": instrument.get("isin"),
            "state": summary.get("state", "unavailable" if not instrument.get("isin") else "pending"),
            "bias": summary.get("bias", "incomplete"),
            "completed_checks": summary.get("completed_checks", 0),
            "total_checks": summary.get("total_checks", len(FUNDAMENTAL_CHECKS)),
            "coverage_percent": summary.get("coverage_percent", 0),
            "retrieved_at": report.get("retrieved_at") if isinstance(report, dict) else None,
            "signal_gate": summary.get("signal_gate", "blocked_incomplete_fundamentals"),
            "message": summary.get("message", "Automatic fundamental retrieval has not completed."),
        })
    complete_count = sum(1 for item in items if item["state"] == "complete")
    all_checks_complete = bool(items) and complete_count == len(items)
    state = "complete" if all_checks_complete else "partial" if any(item["state"] == "partial" for item in items) else "pending"
    return {
        "state": state,
        "source": "upstox_fundamentals_api",
        "complete": all_checks_complete,
        "required_checks": list(FUNDAMENTAL_CHECKS),
        "items": items,
        "message": (
            "All required fundamental checks have sourced evidence."
            if all_checks_complete
            else "ASTRA automatically checked available Upstox fundamentals. Final Buy/Sell stays blocked where required filing, audit, ownership, business-quality, or governance evidence is not available."
        ),
    }


def withhold_directional_signals(
    signals: list[dict[str, Any]],
    analysis: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    summary = (analysis or {}).get("summary", {})
    fundamental_state = str(summary.get("state", "pending"))
    fundamental_bias = str(summary.get("bias", "incomplete"))
    missing = summary.get("missing_checks", [])
    gated: list[dict[str, Any]] = []
    for signal in signals:
        item = dict(signal)
        technical_direction = str(item.get("direction", "NO_TRADE"))
        item["technical_direction"] = technical_direction
        item["fundamental_status"] = fundamental_state
        item["fundamental_bias"] = fundamental_bias
        item["fundamental_coverage"] = summary.get("coverage_percent", 0)

        aligned = (
            fundamental_state == "complete"
            and ((technical_direction == "BULLISH" and fundamental_bias == "positive")
                 or (technical_direction == "BEARISH" and fundamental_bias == "negative"))
        )
        # Preserve a clearly segregated technical scenario for research display.
        # The gated signal itself remains NO_TRADE and its action fields stay empty,
        # so this can never pass through to the paper/live risk path as an order.
        if technical_direction in {"BULLISH", "BEARISH"}:
            item["technical_scenario"] = {
                "direction": technical_direction,
                "entry_reference": item.get("entry_reference"),
                "stop_reference": item.get("stop_reference"),
                "target_reference": item.get("target_reference"),
                "risk_reward_ratio": item.get("risk_reward_ratio"),
                "strategy_name": item.get("strategy_name"),
                "explanation": item.get("explanation"),
                "indicator_values": dict(item.get("indicator_values", {})),
                "signal_timestamp": item.get("signal_timestamp"),
            }
        if technical_direction in {"BULLISH", "BEARISH"} and not aligned:
            item["direction"] = "NO_TRADE"
            item["entry_reference"] = None
            item["stop_reference"] = None
            item["target_reference"] = None
            item["risk_reward_ratio"] = None
            if fundamental_state != "complete":
                item["explanation"] = (
                    f"Technical setup is {technical_direction}, but automatic fundamental review is incomplete. "
                    f"Final Buy/Sell is withheld. Missing sections: {', '.join(missing[:4]) or 'required evidence unavailable'}.")
            elif fundamental_bias == "neutral":
                item["explanation"] = f"Technical setup is {technical_direction}, while the complete fundamental assessment is neutral. No final Buy/Sell signal is issued."
            else:
                item["explanation"] = f"Technical setup is {technical_direction}, but the fundamental assessment does not align. No final Buy/Sell signal is issued."
        elif aligned:
            item["explanation"] = f"Technical setup ({technical_direction}) aligns with completed automatic fundamental checks. Research signal only; no order is placed."
        gated.append(item)
    return gated


def _section(check_id: str, label: str, complete: bool, gaps: list[str], endpoint: str, findings: list[str]) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "state": "complete" if complete else "partial",
        "assessment": "unavailable" if not complete and gaps else "reviewed",
        "gaps": [] if complete else gaps,
        "evidence_source": endpoint,
        "findings": findings[:8],
    }


def _metric(label: str, value: Any, unit: str, period: Any, endpoint: str) -> dict[str, Any]:
    return {"label": label, "value": value, "unit": unit, "period": period, "source_endpoint": endpoint}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _categories(rows: Any) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for row in _list(rows):
        if not isinstance(row, dict):
            continue
        category = str(row.get("category", "")).strip().lower()
        history = [item for item in _list(row.get("history")) if isinstance(item, dict)]
        if category:
            result[category] = history
    return result


def _line_items(rows: Any) -> dict[str, dict[str, Any]]:
    result = {}
    for row in _list(rows):
        if isinstance(row, dict) and isinstance(row.get("particular"), str):
            key = _normalize_text(row["particular"])
            result[key] = row
    return result


def _find_line(rows: dict[str, dict[str, Any]], patterns: tuple[str, ...]) -> dict[str, Any] | None:
    normalized = tuple(_normalize_text(pattern) for pattern in patterns)
    for key, row in rows.items():
        if any(pattern in key for pattern in normalized):
            return row
    return None


def _latest(history: Any) -> dict[str, Any] | None:
    rows = _list(history)
    return rows[0] if rows and isinstance(rows[0], dict) else None


def _ratio_map(value: Any) -> dict[str, dict[str, Any]]:
    result = {}
    for item in _list(value):
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            result[item["name"].strip().lower()] = item
    return result


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        cleaned = value.strip().replace(",", "").replace("%", "")
        try:
            number = float(cleaned)
        except ValueError:
            return None
    else:
        return None
    return number if number == number and abs(number) != float("inf") else None


def _normalize_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

