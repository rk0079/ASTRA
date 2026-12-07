"""ASTRA research API. Simulated market values are always labeled as such."""

from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.market.analysis import AnalysisContext, UnconfiguredAnalysisProvider
from app.market_contracts import market_overview_payload, system_status_payload
from app.market.risk import RiskSettings, market_session_status
from app.market.service import DEMO_INSTRUMENTS, MarketDataService, normalize_instrument
from app.market.strategies import STRATEGY_CATALOG
from app.settings import Settings

settings = Settings.from_environment()
market_service = MarketDataService()
analysis_provider = UnconfiguredAnalysisProvider()
app = FastAPI(
    title="ASTRA API",
    version="0.1.0",
    description="Market research API. The default adapter emits synthetic demo candles; live execution is disabled.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/api/v1/health", tags=["system"])
def health() -> dict:
    return {"status": "ok", "service": "astra-api", "version": app.version}


@app.get("/api/v1/system/status", tags=["system"])
def system_status() -> dict:
    result = system_status_payload(
        supabase_configured=settings.supabase_configured,
        market_data_configured=settings.market_data_configured,
        market_data_adapter_ready=False,
        openai_configured=settings.openai_configured,
    )
    result["demo_data"] = "simulated"
    result["live_execution"] = "disabled"
    return result


@app.get("/api/v1/market/overview", tags=["market"])
def market_overview() -> dict:
    # A provider key alone is not sufficient; only an implemented, licensed adapter may emit quotes.
    return market_overview_payload(provider_configured=settings.market_data_configured)


class InstrumentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    symbol: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, max_length=160)
    exchange: str | None = None
    provider_symbol: str | None = Field(default=None, max_length=100)
    instrument_token: str | None = Field(default=None, max_length=100)
    source: str = Field(default="user-entered", max_length=120)
    source_as_of: str | None = Field(default=None, max_length=32)


class ScannerRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    instruments: list[InstrumentInput] = Field(default_factory=list, max_length=100)
    interval: str = "1d"
    capital: float = Field(default=0, ge=0, le=1_000_000_000_000)
    current_exposure: float = Field(default=0, ge=0, le=1_000_000_000_000)
    open_positions: int = Field(default=0, ge=0, le=100_000)
    daily_loss: float = Field(default=0, ge=0, le=1_000_000_000_000)
    risk_per_trade_fraction: float = Field(default=0.005, gt=0, le=1)
    max_open_positions: int = Field(default=5, ge=1, le=100_000)
    max_daily_loss_fraction: float = Field(default=0.02, gt=0, le=1)
    max_portfolio_exposure_fraction: float = Field(default=0.80, gt=0, le=1)
    minimum_risk_reward: float = Field(default=1.5, gt=0, le=100)


class InstrumentListRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    instruments: list[InstrumentInput] = Field(default_factory=list, max_length=1000)


class AnalysisRequest(BaseModel):
    instrument: str = Field(min_length=1, max_length=32)
    data_source: str = Field(min_length=1, max_length=120)
    data_timestamp: datetime
    simulated: bool
    quality_usable: bool
    evidence: list[str] = Field(min_length=1, max_length=20)

    @field_validator("data_timestamp")
    @classmethod
    def timestamp_must_include_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("data_timestamp must include a timezone")
        return value


@app.get("/api/v1/market/instruments", tags=["market"])
def market_instruments() -> dict:
    return {
        "universe": "synthetic-demo-universe",
        "simulated": True,
        "instruments": [instrument.to_dict() for instrument in DEMO_INSTRUMENTS],
        "message": "Fictional demo instruments only. Import a verified instrument list to add user-declared symbols.",
    }


@app.get("/api/v1/market/strategies", tags=["market"])
def market_strategies() -> dict:
    return {"strategies": list(STRATEGY_CATALOG), "live_execution": "disabled"}


@app.get("/api/v1/market/data-status", tags=["market"])
def market_data_status() -> dict:
    return {
        **market_service.health(),
        "session": market_session_status(),
        "real_market_feed": "not_configured",
        "index_quotes": "unavailable",
    }


@app.get("/api/v1/market/candles/{symbol}", tags=["market"])
def market_candles(
    symbol: str,
    interval: str = "1d",
    limit: int = 260,
    name: str | None = None,
    exchange: str | None = None,
) -> dict:
    try:
        instrument = normalize_instrument(symbol, name=name, exchange=exchange)
        return market_service.fetch(instrument, interval=interval, limit=limit)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Market data provider request failed") from error


@app.post("/api/v1/market/scanner", tags=["market"])
def market_scanner(request: ScannerRequest) -> dict:
    try:
        instruments = [normalize_instrument(**item.model_dump()) for item in request.instruments]
        return market_service.scan(
            instruments,
            interval=request.interval,
            capital=request.capital,
            current_exposure=request.current_exposure,
            open_positions=request.open_positions,
            daily_loss=request.daily_loss,
            risk_settings=RiskSettings(
                risk_per_trade_fraction=request.risk_per_trade_fraction,
                max_open_positions=request.max_open_positions,
                max_daily_loss_fraction=request.max_daily_loss_fraction,
                max_portfolio_exposure_fraction=request.max_portfolio_exposure_fraction,
                minimum_risk_reward=request.minimum_risk_reward,
            ),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Market data provider request failed") from error


@app.post("/api/v1/market/instruments/validate", tags=["market"])
def validate_instruments(request: InstrumentListRequest) -> dict:
    parsed = []
    errors = []
    seen = set()
    for index, item in enumerate(request.instruments, start=1):
        try:
            instrument = normalize_instrument(**item.model_dump())
            if instrument.symbol in seen:
                errors.append({"row": index, "symbol": instrument.symbol, "error": "duplicate_symbol"})
                continue
            if not item.source.strip() or item.source == "user-entered":
                raise ValueError("instrument source declaration is required")
            if not item.source_as_of:
                raise ValueError("source_as_of date is required")
            seen.add(instrument.symbol)
            parsed.append(instrument.to_dict())
        except ValueError as error:
            errors.append({"row": index, "symbol": item.symbol, "error": str(error)})
    return {
        "valid": not errors and bool(parsed),
        "validated_count": len(parsed),
        "errors": errors,
        "instruments": parsed,
        "provenance_note": "ASTRA validates the row format only; source, exchange membership, and license remain user-declared and unverified.",
    }


@app.get("/api/v1/analysis/status", tags=["analysis"])
def analysis_status() -> dict:
    return analysis_provider.status()


@app.post("/api/v1/analysis/explain", tags=["analysis"])
def explain_research_context(request: AnalysisRequest) -> dict:
    if request.simulated:
        return {
            "available": False,
            "analysis": None,
            "reason": "simulated_market_data_is_not_eligible_for_ai_analysis",
            "live_execution": "disabled",
        }
    if not request.quality_usable:
        return {
            "available": False,
            "analysis": None,
            "reason": "market_data_quality_not_usable",
            "live_execution": "disabled",
        }
    return analysis_provider.explain(AnalysisContext(
        instrument=request.instrument,
        data_source=request.data_source,
        data_timestamp=request.data_timestamp,
        evidence=tuple(request.evidence),
    ))

