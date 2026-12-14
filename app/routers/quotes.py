"""REST endpoints: /api/v1/rates, /api/v1/weather/{city}, /api/v1/quotes."""

from fastapi import APIRouter, Path, Query

from app.clients.currency_client import fetch_rate
from app.clients.weather_client import fetch_weather
from app.schemas.quote import QuoteRequest, QuoteResponse, RateResponse, WeatherResponse
from app.services.quote_service import calculate_quote

router = APIRouter(prefix="/api/v1", tags=["Logistics Quotes"])

CURRENCY_PATTERN = r"^[A-Za-z]{3}$"


@router.get(
    "/rates",
    response_model=RateResponse,
    summary="Get a live currency exchange rate",
    description=(
        "Fetches the live exchange rate from the base currency to the target "
        "currency. Both must be valid 3-letter ISO currency codes (e.g. USD, "
        "PKR, GBP). Responses are cached in memory for 5 minutes."
    ),
)
def get_rate(
    base: str = Query("USD", pattern=CURRENCY_PATTERN, examples=["USD"]),
    target: str = Query(..., pattern=CURRENCY_PATTERN, examples=["PKR"]),
) -> dict:
    return fetch_rate(base.upper(), target.upper())


@router.get(
    "/weather/{city}",
    response_model=WeatherResponse,
    summary="Get destination weather and shipping risk level",
    description=(
        "Retrieves live weather for the destination city and classifies the "
        "shipping risk as LOW, MODERATE, or HIGH based on the condition, wind "
        "speed, and temperature. Returns 404 for an unknown city."
    ),
)
def get_weather(
    city: str = Path(..., min_length=2, examples=["London"]),
) -> dict:
    return fetch_weather(city)


@router.post(
    "/quotes",
    response_model=QuoteResponse,
    summary="Calculate a weather-aware multi-currency shipping quote",
    description=(
        "Calculates a shipping quote from weight (kg) and distance (km), "
        "applies a weather surcharge for the destination city "
        "(LOW 0%, MODERATE 10%, HIGH 25%), and converts the total from USD "
        "into the target currency using the live exchange rate."
    ),
)
def create_quote(request: QuoteRequest) -> dict:
    return calculate_quote(request)
