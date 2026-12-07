"""Environment-backed settings. Secrets are never returned by the API."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    openai_api_key: str = ""
    openai_model: str = ""
    market_data_provider: str = ""
    market_data_api_key: str = ""
    cors_origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://localhost:5173")

    @classmethod
    def from_environment(cls) -> "Settings":
        origins = os.getenv("CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
        return cls(
            supabase_url=os.getenv("SUPABASE_URL", "").strip(),
            supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "").strip(),
            market_data_provider=os.getenv("MARKET_DATA_PROVIDER", "").strip(),
            market_data_api_key=os.getenv("MARKET_DATA_API_KEY", "").strip(),
            cors_origins=tuple(origin.strip() for origin in origins.split(",") if origin.strip()),
        )

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def market_data_configured(self) -> bool:
        return bool(self.market_data_provider and self.market_data_api_key)

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_model)

