"""ASTRA research API. Simulated market values are always labeled as such."""

import asyncio
import logging
import threading
from datetime import datetime

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.market.analysis import AnalysisContext, UnconfiguredAnalysisProvider
from app.market_contracts import market_overview_payload, system_status_payload
from app.market.risk import RiskSettings, market_session_status
from app.market.fundamentals import validate_review_row
from app.market.service import DEMO_INSTRUMENTS, MarketDataService, normalize_instrument
from app.market.strategies import STRATEGY_CATALOG
from app.market.upstox import INSTRUMENT_KEY_RE, UpstoxAPIError, UpstoxMarketDataProvider, extract_live_update, search_upstox_instruments
from app.settings import Settings

settings = Settings.from_environment()
logger = logging.getLogger("astra.api")
market_provider = UpstoxMarketDataProvider(settings.upstox_access_token) if settings.upstox_configured else None
market_service = MarketDataService(provider=market_provider) if market_provider else MarketDataService()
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


async def _verify_supabase_user_token(access_token: str) -> dict:
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(status_code=503, detail="Supabase account verification is not configured")
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(
                f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
                headers={
                    "apikey": settings.supabase_publishable_key,
                    "Authorization": f"Bearer {access_token}",
                },
            )
    except httpx.RequestError as error:
        raise HTTPException(status_code=503, detail="Account verification is temporarily unavailable") from error
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Sign in is required")
    user = response.json()
    user_id = str(user.get("id", "")).strip() if isinstance(user, dict) else ""
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in is required")
    return {"id": user_id}


async def _verify_market_owner_token(access_token: str) -> dict:
    if not settings.market_owner_auth_configured:
        raise HTTPException(status_code=503, detail="Personal market-data access is not configured")
    user = await _verify_supabase_user_token(access_token)
    if user["id"] != settings.upstox_allowed_user_id:
        raise HTTPException(status_code=403, detail="Market data is restricted to the personal account owner")
    return user


async def _load_fundamental_reviews(access_token: str) -> dict[tuple[str, str], dict]:
    """Read only the signed-in user's filings/reviews through Supabase RLS."""
    if not settings.supabase_url or not settings.supabase_publishable_key:
        return {}
    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }
    rest_url = f"{settings.supabase_url.rstrip('/')}/rest/v1"
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            reviews_response = await client.get(
                f"{rest_url}/fundamental_reviews",
                params={"select": "symbol,exchange,review_state,checks,verified_at"},
                headers=headers,
            )
            filings_response = await client.get(
                f"{rest_url}/fundamental_filings",
                params={"select": "id,symbol,exchange,extraction_status,official_source_confirmed"},
                headers=headers,
            )
        reviews_response.raise_for_status()
        filings_response.raise_for_status()
        review_rows = reviews_response.json()
        filing_rows = filings_response.json()
        if not isinstance(review_rows, list) or not isinstance(filing_rows, list):
            raise ValueError("Unexpected Supabase response shape")
        result: dict[tuple[str, str], dict] = {}
        for row in review_rows:
            if not isinstance(row, dict):
                continue
            review = validate_review_row(row, filing_rows)
            result[(review["symbol"], review["exchange"])] = review
        return result
    except (httpx.HTTPError, ValueError, TypeError) as error:
        logger.warning("fundamental review lookup failed (%s); directional signals remain blocked", type(error).__name__)
        return {}


async def _require_upstox_owner_if_enabled(
    authorization: str | None = Header(default=None),
) -> dict | None:
    if not settings.upstox_requested:
        return None
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in to your personal ASTRA account")
    if not settings.upstox_configured:
        raise HTTPException(status_code=503, detail="Upstox access token is not configured")
    return await _verify_market_owner_token(authorization.removeprefix("Bearer ").strip())


@app.get("/api/v1/health", tags=["system"])
def health() -> dict:
    return {"status": "ok", "service": "astra-api", "version": app.version}


@app.get("/api/v1/system/status", tags=["system"])
def system_status() -> dict:
    result = system_status_payload(
        supabase_configured=settings.supabase_configured,
        market_data_configured=settings.market_data_configured,
        market_data_adapter_ready=not market_service.provider.simulated,
        openai_configured=settings.openai_configured,
    )
    result["demo_data"] = "simulated" if market_service.provider.simulated else "unavailable"
    result["live_execution"] = "disabled"
    return result


@app.get("/api/v1/market/overview", tags=["market"])
def market_overview(owner: dict | None = Depends(_require_upstox_owner_if_enabled)) -> dict:
    # Upstox values are returned only to the verified personal account owner.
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
def market_instruments(owner: dict | None = Depends(_require_upstox_owner_if_enabled)) -> dict:
    if not market_service.provider.simulated:
        return {
            "universe": "upstox-personal",
            "simulated": False,
            "instruments": [],
            "message": "Search Upstox instruments and add them to your private watchlist.",
        }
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
def market_data_status(owner: dict | None = Depends(_require_upstox_owner_if_enabled)) -> dict:
    live_provider = not market_service.provider.simulated
    return {
        **market_service.health(),
        "session": market_session_status(),
        "real_market_feed": "upstox-v3-websocket" if live_provider else "not_configured",
        "index_quotes": "available_via_instrument_search" if live_provider else "unavailable",
    }


@app.get("/api/v1/market/candles/{symbol}", tags=["market"])
def market_candles(
    symbol: str,
    interval: str = "1d",
    limit: int = 260,
    name: str | None = None,
    exchange: str | None = None,
    provider_symbol: str | None = None,
    instrument_token: str | None = None,
    owner: dict | None = Depends(_require_upstox_owner_if_enabled),
) -> dict:
    try:
        instrument = normalize_instrument(
            symbol, name=name, exchange=exchange, provider_symbol=provider_symbol, instrument_token=instrument_token,
        )
        return market_service.fetch(instrument, interval=interval, limit=limit)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Market data provider request failed") from error


@app.post("/api/v1/market/scanner", tags=["market"])
async def market_scanner(
    request: ScannerRequest,
    authorization: str | None = Header(default=None),
    owner: dict | None = Depends(_require_upstox_owner_if_enabled),
) -> dict:
    try:
        access_token = authorization.removeprefix("Bearer ").strip() if authorization and authorization.startswith("Bearer ") else ""
        if authorization and not access_token:
            raise HTTPException(status_code=401, detail="Invalid account authorization")
        if access_token:
            await _verify_supabase_user_token(access_token)
            fundamental_reviews = await _load_fundamental_reviews(access_token)
        else:
            fundamental_reviews = {}
        instruments = [normalize_instrument(**item.model_dump()) for item in request.instruments]
        return market_service.scan(
            instruments,
            fundamental_reviews=fundamental_reviews,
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


@app.get("/api/v1/market/search", tags=["market"])
def market_search(
    query: str = Query(min_length=2, max_length=50),
    exchange: str = Query(default="NSE", pattern="^(NSE|BSE)$"),
    owner: dict | None = Depends(_require_upstox_owner_if_enabled),
) -> dict:
    if not settings.upstox_configured:
        raise HTTPException(status_code=503, detail="Upstox market data is not configured")
    try:
        instruments = search_upstox_instruments(settings.upstox_access_token, query, exchange)
        return {"provider": "upstox", "instruments": instruments}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except UpstoxAPIError as error:
        details = []
        if error.status_code is not None:
            details.append(f"HTTP {error.status_code}")
        if error.error_code:
            details.append(f"Upstox code {error.error_code}")
        if error.error_code == "UDAPI100058":
            detail = "Upstox reports no active segments. Re-enable a segment in the Upstox app or website."
        elif details:
            detail = f"Upstox instrument search failed ({'; '.join(details)})."
        else:
            detail = "Upstox instrument search is unavailable. Check the account and token, then retry."
        raise HTTPException(status_code=503, detail=detail) from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Upstox instrument search failed") from error


@app.websocket("/api/v1/market/stream")
async def market_stream(websocket: WebSocket, instrument_key: str = Query(max_length=100)) -> None:
    await websocket.accept()
    if not settings.upstox_configured:
        await websocket.close(code=1013, reason="Upstox feed is not configured")
        return
    if not instrument_key or not INSTRUMENT_KEY_RE.fullmatch(instrument_key):
        await websocket.close(code=4400, reason="Unsupported Upstox instrument")
        return

    try:
        auth_message = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        access_token = auth_message.get("access_token") if isinstance(auth_message, dict) else None
        if not isinstance(access_token, str) or not access_token:
            raise HTTPException(status_code=401, detail="Sign in is required")
        await _verify_market_owner_token(access_token)
    except asyncio.TimeoutError:
        await websocket.close(code=4401, reason="Authentication timeout")
        return
    except HTTPException:
        await websocket.close(code=4403, reason="Market stream is restricted to the account owner")
        return
    except WebSocketDisconnect:
        return

    try:
        import upstox_client

        configuration = upstox_client.Configuration()
        configuration.access_token = settings.upstox_access_token
        api_client = upstox_client.ApiClient(configuration)
        streamer = upstox_client.MarketDataStreamerV3(api_client, [instrument_key], "full")
    except Exception:
        await websocket.close(code=1011, reason="Upstox stream is unavailable")
        return

    loop = asyncio.get_running_loop()
    updates: asyncio.Queue[dict] = asyncio.Queue(maxsize=32)

    def on_message(message: object) -> None:
        update = extract_live_update(message, instrument_key)
        if update is None:
            return
        def enqueue() -> None:
            if updates.full():
                try:
                    updates.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            updates.put_nowait(update)
        loop.call_soon_threadsafe(enqueue)

    def on_error(error: object) -> None:
        def enqueue_error() -> None:
            if not updates.full():
                updates.put_nowait({"type": "error", "message": "Upstox live stream disconnected"})
        loop.call_soon_threadsafe(enqueue_error)

    streamer.on("message", on_message)
    streamer.on("error", on_error)
    stream_thread = threading.Thread(target=streamer.connect, name="astra-upstox-stream", daemon=True)
    stream_thread.start()
    try:
        while True:
            try:
                update = await asyncio.wait_for(updates.get(), timeout=35)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "status", "state": "waiting_for_ticks"})
                continue
            await websocket.send_json(update)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        try:
            await asyncio.to_thread(streamer.disconnect)
        except Exception:
            pass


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


