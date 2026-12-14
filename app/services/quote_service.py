"""Pricing engine: weight/distance fees + weather surcharge + live FX.

Quote formula (priced in USD, then converted to the target currency):
    subtotal = BASE_FEE + (weight_kg * PER_KG) + (distance_km * PER_KM)
    surcharge = subtotal * weather risk percentage
                (LOW 0%, MODERATE 10%, HIGH 25%)
    total_usd = subtotal + surcharge
    total_target = total_usd * live exchange rate (USD -> target)
"""

from app.clients.currency_client import fetch_rate
from app.clients.weather_client import fetch_weather
from app.config import settings
from app.schemas.quote import QuoteRequest

BASE_FEE_USD = 10.00
PER_KG_USD = 2.50
PER_KM_USD = 0.05

WEATHER_SURCHARGE = {
    "LOW": 0.00,
    "MODERATE": 0.10,
    "HIGH": 0.25,
}


def calculate_quote(request: QuoteRequest) -> dict:
    """Build a weather-aware, multi-currency shipping quote.

    Raises HTTPException (404/502/504) from the client adapters when the
    destination city or currency is invalid or an upstream API fails.
    """
    weather = fetch_weather(request.destination_city)
    fx = fetch_rate(settings.base_currency, request.target_currency)

    risk_level = weather["risk_level"]
    surcharge_percent = WEATHER_SURCHARGE[risk_level]

    weight_fee = request.weight_kg * PER_KG_USD
    distance_fee = request.distance_km * PER_KM_USD
    subtotal = BASE_FEE_USD + weight_fee + distance_fee
    surcharge = subtotal * surcharge_percent
    total_usd = subtotal + surcharge
    total_target = total_usd * fx["rate"]

    return {
        "origin_city": request.origin_city,
        "destination_city": weather["city"],
        "weight_kg": request.weight_kg,
        "distance_km": request.distance_km,
        "base_currency": settings.base_currency,
        "target_currency": request.target_currency,
        "exchange_rate": round(fx["rate"], 6),
        "weather_condition": weather["condition"],
        "weather_risk_level": risk_level,
        "weather_surcharge_percent": surcharge_percent * 100,
        "base_fee_usd": round(BASE_FEE_USD, 2),
        "weight_fee_usd": round(weight_fee, 2),
        "distance_fee_usd": round(distance_fee, 2),
        "subtotal_usd": round(subtotal, 2),
        "surcharge_usd": round(surcharge, 2),
        "total_usd": round(total_usd, 2),
        "total_target_currency": round(total_target, 2),
    }
