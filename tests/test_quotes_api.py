"""Pytest suite for the logistics quote API.

All external HTTP calls are mocked with unittest.mock.patch, so the suite
runs fully offline: success (200), unknown city/currency (404), validation
(422), upstream failure (502), and timeout (504) paths are all covered.
"""

from unittest.mock import patch

import pytest
import requests
from fastapi.testclient import TestClient

from app.clients import currency_client, weather_client
from app.main import app

client = TestClient(app)


class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


def make_dispatcher(
    weather_code=0,
    wind_speed=3.0,
    temperature=25.0,
    city_found=True,
    fx_rates=None,
    fx_error=False,
    fx_timeout=False,
):
    """Build a fake requests.get that answers by URL, like the real APIs."""
    if fx_rates is None:
        fx_rates = {"USD": 1.0, "GBP": 0.79, "PKR": 278.50, "EUR": 0.92}
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(url)
        assert timeout == 5  # every external call must enforce the 5s timeout
        if "geocoding-api" in url:
            if not city_found:
                return FakeResponse(200, {"results": []})
            return FakeResponse(
                200,
                {
                    "results": [
                        {
                            "name": "London",
                            "country": "United Kingdom",
                            "latitude": 51.5074,
                            "longitude": -0.1278,
                        }
                    ]
                },
            )
        if "api.open-meteo.com" in url:
            return FakeResponse(
                200,
                {
                    "current": {
                        "temperature_2m": temperature,
                        "relative_humidity_2m": 55,
                        "weather_code": weather_code,
                        "wind_speed_10m": wind_speed,
                    }
                },
            )
        if "er-api.com" in url:
            if fx_timeout:
                raise requests.Timeout("timed out")
            if fx_error:
                return FakeResponse(200, {"result": "error"})
            return FakeResponse(
                200,
                {
                    "result": "success",
                    "base_code": "USD",
                    "rates": fx_rates,
                    "time_last_update_utc": "Sun, 14 Dec 2026 00:02:31 +0000",
                },
            )
        raise AssertionError(f"Unexpected URL in test: {url}")

    fake_get.calls = calls
    return fake_get


@pytest.fixture(autouse=True)
def clean_state():
    """Clear TTL caches and force the no-key weather path for every test."""
    weather_client._cache.clear()
    currency_client._cache.clear()
    with patch.object(weather_client.settings, "openweather_api_key", ""):
        yield
    weather_client._cache.clear()
    currency_client._cache.clear()


QUOTE_PAYLOAD = {
    "origin_city": "Karachi",
    "destination_city": "London",
    "weight_kg": 12.5,
    "distance_km": 6300,
    "target_currency": "GBP",
}


# ---------------------------------------------------------------- health ---

def test_root_health_check():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "running"


# ----------------------------------------------------------------- rates ---

def test_get_rate_success():
    with patch("app.clients.currency_client.requests.get", make_dispatcher()):
        response = client.get("/api/v1/rates", params={"base": "USD", "target": "PKR"})
    assert response.status_code == 200
    body = response.json()
    assert body["base_currency"] == "USD"
    assert body["target_currency"] == "PKR"
    assert body["rate"] == 278.50


def test_get_rate_invalid_currency_format_returns_422():
    response = client.get("/api/v1/rates", params={"base": "USD", "target": "PK"})
    assert response.status_code == 422
    body = response.json()
    assert body["status_code"] == 422
    assert body["error"] == "Validation Error"
    assert "detail" in body


def test_get_rate_unknown_currency_returns_404():
    with patch("app.clients.currency_client.requests.get", make_dispatcher()):
        response = client.get("/api/v1/rates", params={"base": "USD", "target": "XXX"})
    assert response.status_code == 404
    assert response.json()["error"] == "Not Found"


def test_get_rate_unsupported_base_returns_404():
    with patch(
        "app.clients.currency_client.requests.get", make_dispatcher(fx_error=True)
    ):
        response = client.get("/api/v1/rates", params={"base": "XXX", "target": "USD"})
    assert response.status_code == 404


def test_get_rate_timeout_returns_504():
    with patch(
        "app.clients.currency_client.requests.get",
        side_effect=requests.Timeout("timed out"),
    ):
        response = client.get("/api/v1/rates", params={"base": "USD", "target": "PKR"})
    assert response.status_code == 504
    assert response.json()["error"] == "Gateway Timeout"


# --------------------------------------------------------------- weather ---

def test_get_weather_clear_sky_is_low_risk():
    with patch("app.clients.weather_client.requests.get", make_dispatcher(weather_code=0)):
        response = client.get("/api/v1/weather/London")
    assert response.status_code == 200
    body = response.json()
    assert body["city"] == "London"
    assert body["condition"] == "Clear"
    assert body["risk_level"] == "LOW"


def test_get_weather_rain_is_moderate_risk():
    with patch("app.clients.weather_client.requests.get", make_dispatcher(weather_code=61)):
        response = client.get("/api/v1/weather/London")
    assert response.status_code == 200
    assert response.json()["risk_level"] == "MODERATE"


def test_get_weather_thunderstorm_is_high_risk():
    with patch("app.clients.weather_client.requests.get", make_dispatcher(weather_code=95)):
        response = client.get("/api/v1/weather/London")
    assert response.status_code == 200
    assert response.json()["risk_level"] == "HIGH"


def test_get_weather_unknown_city_returns_404():
    with patch(
        "app.clients.weather_client.requests.get",
        make_dispatcher(city_found=False),
    ):
        response = client.get("/api/v1/weather/Nowhereville")
    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


def test_get_weather_timeout_returns_504():
    with patch(
        "app.clients.weather_client.requests.get",
        side_effect=requests.Timeout("timed out"),
    ):
        response = client.get("/api/v1/weather/London")
    assert response.status_code == 504


def test_get_weather_upstream_error_returns_502():
    with patch(
        "app.clients.weather_client.requests.get",
        return_value=FakeResponse(500, {}),
    ):
        response = client.get("/api/v1/weather/London")
    assert response.status_code == 502
    assert response.json()["error"] == "Bad Gateway"


def test_weather_response_is_cached():
    dispatcher = make_dispatcher(weather_code=0)
    with patch("app.clients.weather_client.requests.get", dispatcher):
        first = client.get("/api/v1/weather/London")
        calls_after_first = len(dispatcher.calls)
        second = client.get("/api/v1/weather/London")
    assert first.status_code == second.status_code == 200
    assert calls_after_first == 2  # geocode + forecast
    assert len(dispatcher.calls) == calls_after_first  # second hit the cache


def test_weather_openweathermap_path_when_key_configured():
    owm_payload = {
        "name": "Karachi",
        "sys": {"country": "PK"},
        "main": {"temp": 31.0, "humidity": 60},
        "weather": [{"id": 800, "main": "Clear", "description": "clear sky"}],
        "wind": {"speed": 4.1},
    }
    with patch.object(weather_client.settings, "openweather_api_key", "test-key"):
        with patch(
            "app.clients.weather_client.requests.get",
            return_value=FakeResponse(200, owm_payload),
        ):
            response = client.get("/api/v1/weather/Karachi")
    assert response.status_code == 200
    body = response.json()
    assert body["city"] == "Karachi"
    assert body["country"] == "PK"
    assert body["risk_level"] == "LOW"


# ---------------------------------------------------------------- quotes ---

def test_create_quote_low_risk_math():
    with patch("app.clients.weather_client.requests.get", make_dispatcher(weather_code=0)):
        response = client.post("/api/v1/quotes", json=QUOTE_PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    # base 10 + weight 12.5*2.50=31.25 + distance 6300*0.05=315.00
    assert body["subtotal_usd"] == 356.25
    assert body["weather_risk_level"] == "LOW"
    assert body["surcharge_usd"] == 0.0
    assert body["total_usd"] == 356.25
    assert body["exchange_rate"] == 0.79
    assert body["total_target_currency"] == 281.44  # 356.25 * 0.79


def test_create_quote_high_risk_applies_25_percent_surcharge():
    with patch("app.clients.weather_client.requests.get", make_dispatcher(weather_code=95)):
        response = client.post("/api/v1/quotes", json=QUOTE_PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert body["weather_risk_level"] == "HIGH"
    assert body["weather_surcharge_percent"] == 25.0
    assert body["surcharge_usd"] == 89.06  # 356.25 * 0.25
    assert body["total_usd"] == 445.31


def test_create_quote_moderate_risk_applies_10_percent_surcharge():
    with patch("app.clients.weather_client.requests.get", make_dispatcher(weather_code=61)):
        response = client.post("/api/v1/quotes", json=QUOTE_PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert body["weather_risk_level"] == "MODERATE"
    assert body["surcharge_usd"] == 35.62  # 356.25 * 0.10 = 35.625, rounded to cents


def test_create_quote_invalid_weight_returns_422():
    bad_payload = dict(QUOTE_PAYLOAD, weight_kg=0)
    response = client.post("/api/v1/quotes", json=bad_payload)
    assert response.status_code == 422
    body = response.json()
    assert body["status_code"] == 422
    assert body["error"] == "Validation Error"


def test_create_quote_unknown_destination_returns_404():
    with patch(
        "app.clients.weather_client.requests.get",
        make_dispatcher(city_found=False),
    ):
        response = client.post("/api/v1/quotes", json=QUOTE_PAYLOAD)
    assert response.status_code == 404


def test_create_quote_fx_timeout_returns_504():
    with patch(
        "app.clients.weather_client.requests.get",
        make_dispatcher(weather_code=0, fx_timeout=True),
    ):
        response = client.post("/api/v1/quotes", json=QUOTE_PAYLOAD)
    assert response.status_code == 504
