"""Application settings loaded from environment variables (.env file).

Copy .env.example to .env and fill in your own values. The .env file itself
must never be committed to GitHub.
"""

import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Simple settings container read once at startup."""

    def __init__(self) -> None:
        # Optional. If empty, the weather client uses the free Open-Meteo API
        # (no key required) so the service still returns live weather.
        self.openweather_api_key: str = os.getenv("OPENWEATHER_API_KEY", "").strip()
        # How long external API responses stay in the in-memory cache.
        self.cache_ttl_seconds: int = int(os.getenv("CACHE_TTL_SECONDS", "300"))
        # Strict timeout (seconds) for every external HTTP call.
        self.http_timeout_seconds: float = float(os.getenv("HTTP_TIMEOUT_SECONDS", "5"))
        # All quotes are priced in this currency, then converted with live FX.
        self.base_currency: str = os.getenv("BASE_CURRENCY", "USD").strip().upper()


settings = Settings()
