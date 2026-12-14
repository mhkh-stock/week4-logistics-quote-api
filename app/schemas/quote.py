"""Pydantic request/response schemas for the logistics quote API."""

from pydantic import BaseModel, Field, field_validator


class QuoteRequest(BaseModel):
    """Input payload for POST /api/v1/quotes."""

    origin_city: str = Field(..., min_length=2, examples=["Karachi"])
    destination_city: str = Field(..., min_length=2, examples=["London"])
    weight_kg: float = Field(..., gt=0, le=10000, examples=[12.5])
    distance_km: float = Field(..., gt=0, examples=[6300])
    target_currency: str = Field("USD", min_length=3, max_length=3, examples=["GBP"])

    @field_validator("origin_city", "destination_city")
    @classmethod
    def strip_city(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("City name is too short.")
        return value

    @field_validator("target_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if not value.isalpha():
            raise ValueError("Currency code must contain letters only, e.g. USD.")
        return value


class WeatherResponse(BaseModel):
    """Normalized destination weather with a logistics risk level."""

    city: str
    country: str
    temperature_c: float
    condition: str
    description: str
    humidity_percent: float
    wind_speed_ms: float
    risk_level: str = Field(..., examples=["LOW"])  # LOW | MODERATE | HIGH


class RateResponse(BaseModel):
    """Live exchange rate between two currencies."""

    base_currency: str
    target_currency: str
    rate: float
    last_updated: str | None = None


class QuoteResponse(BaseModel):
    """Full weather-aware, multi-currency shipping quote breakdown."""

    origin_city: str
    destination_city: str
    weight_kg: float
    distance_km: float
    base_currency: str
    target_currency: str
    exchange_rate: float
    weather_condition: str
    weather_risk_level: str
    weather_surcharge_percent: float
    base_fee_usd: float
    weight_fee_usd: float
    distance_fee_usd: float
    subtotal_usd: float
    surcharge_usd: float
    total_usd: float
    total_target_currency: float


class ErrorResponse(BaseModel):
    """Uniform error payload returned for every 4xx/5xx failure."""

    status_code: int
    error: str
    detail: str
