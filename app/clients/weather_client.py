"""External weather API adapter with TTL caching and risk classification.

Primary provider: OpenWeatherMap (used when OPENWEATHER_API_KEY is set in
.env). Fallback provider: Open-Meteo, a free live weather API that needs no
key, so the service returns real weather even before a key is configured.

Every external call enforces a strict timeout and maps upstream failures to
clean HTTP errors: 404 unknown city, 504 timeout, 502 other upstream errors.
Raw tracebacks are never leaked to the client.
"""

import time

import requests
from fastapi import HTTPException

from app.config import settings

OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# In-memory TTL cache: city (lowercase) -> (saved_at_epoch, normalized dict)
_cache: dict[str, tuple[float, dict]] = {}


def _cache_get(city: str) -> dict | None:
    entry = _cache.get(city.lower())
    if entry is None:
        return None
    saved_at, payload = entry
    if time.time() - saved_at > settings.cache_ttl_seconds:
        del _cache[city.lower()]
        return None
    return payload


def _cache_set(city: str, payload: dict) -> None:
    _cache[city.lower()] = (time.time(), payload)


def classify_risk(condition_group: str, wind_speed_ms: float, temperature_c: float) -> str:
    """Classify shipping weather risk as LOW, MODERATE, or HIGH.

    condition_group is a normalized label such as "Clear", "Rain",
    "Thunderstorm", "Snow", "Fog", etc.
    """
    high_conditions = {"Thunderstorm", "Snow", "Heavy Rain", "Freezing Rain"}
    moderate_conditions = {"Rain", "Drizzle", "Fog", "Mist", "Haze", "Showers"}

    if condition_group in high_conditions:
        return "HIGH"
    if wind_speed_ms >= 15 or temperature_c <= -10 or temperature_c >= 45:
        return "HIGH"
    if condition_group in moderate_conditions or wind_speed_ms >= 8:
        return "MODERATE"
    return "LOW"


def fetch_weather(city: str) -> dict:
    """Return normalized live weather for a city (cached for the TTL)."""
    cached = _cache_get(city)
    if cached is not None:
        return cached

    if settings.openweather_api_key:
        result = _fetch_openweathermap(city, settings.openweather_api_key)
    else:
        result = _fetch_open_meteo(city)

    _cache_set(city, result)
    return result


def _fetch_openweathermap(city: str, api_key: str) -> dict:
    try:
        resp = requests.get(
            OPENWEATHER_URL,
            params={"q": city, "appid": api_key, "units": "metric"},
            timeout=settings.http_timeout_seconds,
        )
        if resp.status_code == 404:
            raise HTTPException(status_code=404, detail=f"City '{city}' not found.")
        resp.raise_for_status()
        data = resp.json()
    except requests.Timeout:
        raise HTTPException(
            status_code=504, detail="Upstream weather service timed out."
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Weather API error: {exc}")

    weather = data["weather"][0]
    condition = _openweather_condition_group(weather["id"], weather["main"])
    temperature = float(data["main"]["temp"])
    wind_speed = float(data.get("wind", {}).get("speed", 0.0))

    return {
        "city": data.get("name", city),
        "country": data.get("sys", {}).get("country", ""),
        "temperature_c": temperature,
        "condition": condition,
        "description": weather.get("description", condition).capitalize(),
        "humidity_percent": float(data["main"].get("humidity", 0)),
        "wind_speed_ms": wind_speed,
        "risk_level": classify_risk(condition, wind_speed, temperature),
    }


def _openweather_condition_group(condition_id: int, main_label: str) -> str:
    """Map an OpenWeatherMap condition id to a normalized condition label."""
    if 200 <= condition_id < 300:
        return "Thunderstorm"
    if 300 <= condition_id < 400:
        return "Drizzle"
    if 500 <= condition_id < 600:
        return "Heavy Rain" if condition_id >= 502 else "Rain"
    if 600 <= condition_id < 700:
        return "Snow"
    if 700 <= condition_id < 800:
        return "Fog"
    if condition_id == 800:
        return "Clear"
    return "Clouds" if main_label == "Clouds" else main_label


# WMO weather codes used by Open-Meteo -> (condition label, description)
_WMO_CODES = {
    0: ("Clear", "Clear sky"),
    1: ("Clouds", "Mainly clear"),
    2: ("Clouds", "Partly cloudy"),
    3: ("Clouds", "Overcast"),
    45: ("Fog", "Fog"),
    48: ("Fog", "Depositing rime fog"),
    51: ("Drizzle", "Light drizzle"),
    53: ("Drizzle", "Moderate drizzle"),
    55: ("Drizzle", "Dense drizzle"),
    56: ("Freezing Rain", "Light freezing drizzle"),
    57: ("Freezing Rain", "Dense freezing drizzle"),
    61: ("Rain", "Slight rain"),
    63: ("Rain", "Moderate rain"),
    65: ("Heavy Rain", "Heavy rain"),
    66: ("Freezing Rain", "Light freezing rain"),
    67: ("Freezing Rain", "Heavy freezing rain"),
    71: ("Snow", "Slight snow fall"),
    73: ("Snow", "Moderate snow fall"),
    75: ("Snow", "Heavy snow fall"),
    77: ("Snow", "Snow grains"),
    80: ("Showers", "Slight rain showers"),
    81: ("Showers", "Moderate rain showers"),
    82: ("Heavy Rain", "Violent rain showers"),
    85: ("Snow", "Slight snow showers"),
    86: ("Snow", "Heavy snow showers"),
    95: ("Thunderstorm", "Thunderstorm"),
    96: ("Thunderstorm", "Thunderstorm with slight hail"),
    99: ("Thunderstorm", "Thunderstorm with heavy hail"),
}


def _fetch_open_meteo(city: str) -> dict:
    try:
        geo = requests.get(
            OPEN_METEO_GEOCODE_URL,
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=settings.http_timeout_seconds,
        )
        geo.raise_for_status()
        results = geo.json().get("results") or []
        if not results:
            raise HTTPException(status_code=404, detail=f"City '{city}' not found.")
        place = results[0]

        forecast = requests.get(
            OPEN_METEO_FORECAST_URL,
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": (
                    "temperature_2m,relative_humidity_2m,"
                    "weather_code,wind_speed_10m"
                ),
                "wind_speed_unit": "ms",
            },
            timeout=settings.http_timeout_seconds,
        )
        forecast.raise_for_status()
        current = forecast.json()["current"]
    except requests.Timeout:
        raise HTTPException(
            status_code=504, detail="Upstream weather service timed out."
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Weather API error: {exc}")

    condition, description = _WMO_CODES.get(
        int(current["weather_code"]), ("Clouds", "Unknown conditions")
    )
    temperature = float(current["temperature_2m"])
    wind_speed = float(current["wind_speed_10m"])

    return {
        "city": place.get("name", city),
        "country": place.get("country", ""),
        "temperature_c": temperature,
        "condition": condition,
        "description": description,
        "humidity_percent": float(current["relative_humidity_2m"]),
        "wind_speed_ms": wind_speed,
        "risk_level": classify_risk(condition, wind_speed, temperature),
    }
