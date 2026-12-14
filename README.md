# Multi-Currency Exchange & Weather-Aware Logistics Quote API

**IT Simplera — Python Development Internship, Week 4 (Task 4 of 8)**
**Author: Muhammad Hashir** · Team Lead: Zafar Ullah

A production-structured FastAPI REST microservice that integrates live
weather and currency exchange APIs to produce weather-adjusted,
multi-currency shipping quotes — with strict timeouts, TTL caching,
structured error handling, and interactive Swagger documentation.

## Problem

Cross-border logistics teams waste time manually checking live foreign
exchange rates and destination weather risks on separate portals before
issuing accurate shipping quotes. This service orchestrates both external
APIs, normalizes their JSON payloads, applies dynamic weather surcharge
rules, and returns one clean, documented quote.

## Features

- **Live currency rates** — `GET /api/v1/rates` with base/target validation
- **Destination weather + risk level** — `GET /api/v1/weather/{city}`
  classifies shipping risk as `LOW`, `MODERATE`, or `HIGH` from the weather
  condition, wind speed, and temperature
- **Weather-aware quotes** — `POST /api/v1/quotes` prices weight + distance,
  adds a weather surcharge (LOW 0%, MODERATE 10%, HIGH 25%), and converts
  the total into the target currency at the live exchange rate
- **Resilience** — every external HTTP call enforces a 5-second timeout and
  `raise_for_status()`; upstream failures map to clean `404` / `502` / `504`
  responses, never raw tracebacks
- **TTL caching** — external weather/FX responses are cached in memory for
  5 minutes to avoid redundant calls and rate-limit exhaustion
- **Uniform errors** — every 4xx/5xx response uses the same JSON shape:
  `{"status_code": ..., "error": ..., "detail": ...}`
- **Interactive docs** — Swagger UI at `/docs`, ReDoc at `/redoc`

## Tech Stack

Python 3.11+ · FastAPI · Uvicorn · Requests · Pydantic · python-dotenv ·
pytest · Git & GitHub

External APIs: OpenWeatherMap (when `OPENWEATHER_API_KEY` is set) with a
free Open-Meteo fallback (no key required), and the ExchangeRate-API open
endpoint for live FX rates. Because of the fallback, the service returns
real live data even before any API key is configured.

## Project Structure

```
week4-rest-api-pipeline/
├── app/
│   ├── main.py                  # FastAPI app, lifespan, exception handlers
│   ├── config.py                # Environment settings (.env)
│   ├── schemas/
│   │   └── quote.py             # Pydantic request/response models
│   ├── clients/
│   │   ├── weather_client.py    # Weather API adapter + TTL cache + risk rules
│   │   └── currency_client.py   # Exchange-rate API adapter + TTL cache
│   ├── services/
│   │   └── quote_service.py     # Pricing engine (fees + surcharge + FX)
│   └── routers/
│       └── quotes.py            # /rates, /weather/{city}, /quotes endpoints
├── tests/
│   └── test_quotes_api.py       # 20 pytest tests, fully mocked HTTP
├── screenshots/                 # Swagger UI & pytest screenshots
├── .env.example                 # Environment template (never commit .env)
├── .gitignore
├── requirements.txt
└── README.md
```

Architecture: Routers → Pricing Service → External API Adapters, with
Pydantic schemas validating every request and response.

## Quote Formula

Quotes are priced in USD, then converted at the live exchange rate:

```
subtotal  = $10.00 base + (weight_kg × $2.50) + (distance_km × $0.05)
surcharge = subtotal × weather risk %   (LOW 0%, MODERATE 10%, HIGH 25%)
total_usd = subtotal + surcharge
total     = total_usd × live FX rate (USD → target currency)
```

## Setup

```bash
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment (optional OpenWeatherMap key)
copy .env.example .env       # Windows  (cp on macOS/Linux)
# Edit .env and add OPENWEATHER_API_KEY if you have one.
# Without a key, live weather comes from the free Open-Meteo API.

# 4. Run the server
uvicorn app.main:app --reload
```

Then open the interactive documentation:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

## API Examples (cURL)

Live exchange rate:

```bash
curl "http://127.0.0.1:8000/api/v1/rates?base=USD&target=PKR"
```

```json
{
  "base_currency": "USD",
  "target_currency": "PKR",
  "rate": 278.5,
  "last_updated": "Sun, 14 Dec 2026 00:02:31 +0000"
}
```

Destination weather and risk:

```bash
curl "http://127.0.0.1:8000/api/v1/weather/London"
```

```json
{
  "city": "London",
  "country": "United Kingdom",
  "temperature_c": 8.4,
  "condition": "Rain",
  "description": "Slight rain",
  "humidity_percent": 81.0,
  "wind_speed_ms": 5.2,
  "risk_level": "MODERATE"
}
```

Shipping quote (Karachi → London, priced in GBP):

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/quotes" \
  -H "Content-Type: application/json" \
  -d '{
        "origin_city": "Karachi",
        "destination_city": "London",
        "weight_kg": 12.5,
        "distance_km": 6300,
        "target_currency": "GBP"
      }'
```

```json
{
  "origin_city": "Karachi",
  "destination_city": "London",
  "weight_kg": 12.5,
  "distance_km": 6300.0,
  "base_currency": "USD",
  "target_currency": "GBP",
  "exchange_rate": 0.79,
  "weather_condition": "Rain",
  "weather_risk_level": "MODERATE",
  "weather_surcharge_percent": 10.0,
  "base_fee_usd": 10.0,
  "weight_fee_usd": 31.25,
  "distance_fee_usd": 315.0,
  "subtotal_usd": 356.25,
  "surcharge_usd": 35.62,
  "total_usd": 391.88,
  "total_target_currency": 309.58
}
```

Error response (same shape for every failure):

```json
{
  "status_code": 404,
  "error": "Not Found",
  "detail": "City 'Nowhereville' not found."
}
```

| Status | Meaning                                  |
|--------|------------------------------------------|
| 200    | Success                                  |
| 404    | Unknown city or unsupported currency     |
| 422    | Invalid input (Pydantic validation)      |
| 502    | Upstream weather/FX API error            |
| 504    | Upstream weather/FX API timed out        |

## Testing

The pytest suite uses FastAPI's `TestClient` with `unittest.mock.patch` to
simulate the external APIs, so it runs fully offline — no live calls during
testing. It covers success paths, risk classification, surcharge math,
404/422/502/504 handling, TTL caching, and the OpenWeatherMap code path.

```bash
pytest -v
```

## Notes

- The real `.env` file and API keys are never committed; only
  `.env.example` is tracked.
- The service is stateless (no database); the only state is the in-memory
  TTL cache for external API responses.
