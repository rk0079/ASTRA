"""Environment-backed settings. Secrets are never returned by the API."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_service_role_key: str = ""
    openai_api_key: str = ""
    openai_model: str = ""
    market_data_provider: str = ""
    market_data_api_key: str = ""
    upstox_access_token: str = ""
    upstox_allowed_user_id: str = ""
    cors_origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://localhost:5173")

    @classmethod
    def from_environment(cls) -> "Settings":
        origins = os.getenv("CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
        return cls(
            supabase_url=os.getenv("SUPABASE_URL", "").strip(),
            supabase_publishable_key=os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip(),
            supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "").strip(),
            market_data_provider=os.getenv("MARKET_DATA_PROVIDER", "").strip(),
            market_data_api_key=os.getenv("MARKET_DATA_API_KEY", "").strip(),
            upstox_access_token=os.getenv("UPSTOX_ACCESS_TOKEN", "").strip(),
            upstox_allowed_user_id=os.getenv("UPSTOX_ALLOWED_USER_ID", "").strip(),
            cors_origins=tuple(origin.strip() for origin in origins.split(",") if origin.strip()),
        )

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def market_data_configured(self) -> bool:
        if self.upstox_requested:
            return self.upstox_configured and self.market_owner_auth_configured
        return bool(self.market_data_provider and self.market_data_api_key)

    @property
    def upstox_requested(self) -> bool:
        return self.market_data_provider.strip().lower() == "upstox"

    @property
    def upstox_configured(self) -> bool:
        return self.upstox_requested and bool(self.upstox_access_token)

    @property
    def market_owner_auth_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_publishable_key and self.upstox_allowed_user_id)

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_model)

