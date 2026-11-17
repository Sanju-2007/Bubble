"""Weather integration for Prixy using Open-Meteo API.

Free, open-source, and requires zero API keys.
"""

from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.core.logging import get_logger

logger = get_logger("integrations.weather")

WMO_WEATHER_CODES = {
    0: "Clear sky ☀️",
    1: "Mainly clear 🌤️",
    2: "Partly cloudy ⛅",
    3: "Overcast ☁️",
    45: "Fog 🌫️",
    48: "Depositing rime fog 🌫️",
    51: "Light drizzle 🌦️",
    53: "Moderate drizzle 🌦️",
    55: "Dense drizzle 🌧️",
    61: "Slight rain 🌧️",
    63: "Moderate rain 🌧️",
    65: "Heavy rain 🌧️",
    71: "Slight snow 🌨️",
    73: "Moderate snow 🌨️",
    75: "Heavy snow ❄️",
    80: "Slight rain showers 🌦️",
    81: "Moderate rain showers 🌧️",
    82: "Violent rain showers ⛈️",
    95: "Thunderstorm ⛈️",
    96: "Thunderstorm with slight hail ⛈️",
    99: "Thunderstorm with heavy hail ⛈️",
}


async def fetch_weather_for_location(city: str) -> dict[str, Any]:
    """Fetch live weather metrics for a named city via Open-Meteo."""
    loop = asyncio.get_running_loop()

    # 1. Geocode city name to lat/lon
    geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city)}&count=1&language=en&format=json"

    def _get_json(url: str) -> dict[str, Any]:
        req = urllib.request.Request(url, headers={"User-Agent": "Prixy-Assistant/1.0"})
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    geo_data = await loop.run_in_executor(None, _get_json, geo_url)
    results = geo_data.get("results")
    if not results:
        raise ValueError(f"Could not find coordinates for '{city}'.")

    top = results[0]
    lat = top["latitude"]
    lon = top["longitude"]
    location_name = f"{top.get('name', city)}, {top.get('country', '')}".strip(" ,")

    # 2. Fetch current weather
    weather_url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m"
        f"&timezone=auto"
    )
    data = await loop.run_in_executor(None, _get_json, weather_url)
    current = data.get("current", {})

    code = current.get("weather_code", 0)
    condition = WMO_WEATHER_CODES.get(code, "Clear")
    temp = current.get("temperature_2m")
    feels_like = current.get("apparent_temperature")
    humidity = current.get("relative_humidity_2m")
    wind = current.get("wind_speed_10m")

    return {
        "location": location_name,
        "temperature": temp,
        "feels_like": feels_like,
        "condition": condition,
        "humidity": humidity,
        "wind_speed": wind,
    }


class GetWeatherAction(BaseAction):
    """Fetch current weather for any location."""

    def __init__(self, mock_mode: bool = False) -> None:
        self.mock_mode = mock_mode

    @property
    def name(self) -> str:
        return "get_weather"

    @property
    def description(self) -> str:
        return "Get the current weather forecast, temperature, and conditions for a specific city or location."

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "location": {
                    "type": "string",
                    "description": "City or location name (e.g., 'San Francisco', 'London', 'Mumbai'). Defaults to 'San Francisco'.",
                }
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        location = params.get("location", "").strip() or "San Francisco"

        if self.mock_mode:
            mock_data = {
                "location": location,
                "temperature": 21.5,
                "feels_like": 21.0,
                "condition": "Partly cloudy ⛅",
                "humidity": 65,
                "wind_speed": 12.0,
            }
            msg = f"In {location}, it's currently 21.5°C and Partly cloudy."
            return ActionResult.ok(data=mock_data, message=msg)

        try:
            w = await fetch_weather_for_location(location)
            msg = f"In {w['location']}, it's currently {w['temperature']}°C ({w['condition']}) with a feels-like of {w['feels_like']}°C."
            return ActionResult.ok(data=w, message=msg)
        except Exception as e:
            logger.warning(f"Could not fetch weather: {e}")
            fallback_msg = f"I couldn't retrieve the live weather for {location} right now."
            return ActionResult.fail(error=str(e), message=fallback_msg)
