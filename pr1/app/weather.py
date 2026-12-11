"""Інтеграція із зовнішнім API погоди Open-Meteo."""

import math
from typing import Any

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT = 8


class WeatherError(Exception):
    """Помилка отримання погоди, яку може обробити веб-рівень."""

    status_code = 502


class CityNotFoundError(WeatherError):
    """Місто з такою назвою не знайдено."""

    status_code = 404


class WeatherServiceUnavailableError(WeatherError):
    """Зовнішній сервіс недоступний або не відповідає вчасно."""

    status_code = 503


class WeatherTimeoutError(WeatherServiceUnavailableError):
    """Зовнішній сервіс не відповів до завершення таймауту."""

    status_code = 504


def _get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """Виконати GET-запит і перевірити статус та JSON-відповідь."""
    try:
        response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except requests.Timeout as exc:
        raise WeatherTimeoutError("Сервіс погоди не відповів вчасно.") from exc
    except requests.ConnectionError as exc:
        raise WeatherServiceUnavailableError(
            "Не вдалося з'єднатися із сервісом погоди."
        ) from exc
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        if status_code is not None and status_code >= 500:
            raise WeatherServiceUnavailableError(
                "Сервіс погоди тимчасово недоступний."
            ) from exc
        raise WeatherError("Сервіс погоди повернув помилку.") from exc
    except requests.RequestException as exc:
        raise WeatherServiceUnavailableError(
            "Не вдалося отримати дані від сервісу погоди."
        ) from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise WeatherError("Сервіс погоди повернув некоректні дані.") from exc

    if not isinstance(data, dict):
        raise WeatherError("Сервіс погоди повернув дані неочікуваного формату.")
    return data


def find_city(name: str) -> dict[str, Any]:
    """Знайти місто та повернути його назву, координати й адміністративні дані."""
    city_name = name.strip()
    if not city_name:
        raise ValueError("Введіть назву міста.")

    data = _get_json(
        GEOCODING_URL,
        {"name": city_name, "count": 1, "language": "uk", "format": "json"},
    )
    if data.get("error") is True:
        raise WeatherError("Сервіс геокодування не зміг обробити запит.")
    results = data.get("results")
    if results is None or results == []:
        raise CityNotFoundError(f"Місто «{city_name}» не знайдено.")
    if not isinstance(results, list) or not isinstance(results[0], dict):
        raise WeatherError("Сервіс геокодування повернув некоректні дані.")

    place = results[0]
    latitude = place.get("latitude")
    longitude = place.get("longitude")
    if not _is_number(latitude) or not _is_number(longitude):
        raise WeatherError("Сервіс геокодування не повернув координати міста.")

    return {
        "name": place.get("name") if isinstance(place.get("name"), str) else city_name,
        "country": place.get("country") if isinstance(place.get("country"), str) else "",
        "admin1": place.get("admin1") if isinstance(place.get("admin1"), str) else "",
        "latitude": latitude,
        "longitude": longitude,
    }


def get_current_weather(city: str) -> dict[str, Any]:
    """Повернути погоду в місті в компактному форматі для веб-застосунку."""
    place = find_city(city)
    data = _get_json(
        FORECAST_URL,
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,wind_speed_10m",
        },
    )
    current = data.get("current")
    if not isinstance(current, dict):
        raise WeatherError("Сервіс прогнозу не повернув поточну погоду.")

    temperature = current.get("temperature_2m")
    wind_speed = current.get("wind_speed_10m")
    if not _is_number(temperature) or not _is_number(wind_speed):
        raise WeatherError("Сервіс прогнозу повернув некоректні погодні дані.")

    units = data.get("current_units")
    if not isinstance(units, dict):
        units = {}
    return {
        **place,
        "temperature": temperature,
        "temperature_unit": _unit(units.get("temperature_2m"), "°C"),
        "wind_speed": wind_speed,
        "wind_speed_unit": _unit(units.get("wind_speed_10m"), "km/h"),
        "time": current.get("time") if isinstance(current.get("time"), str) else "",
    }


def _is_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _unit(value: Any, default: str) -> str:
    return value if isinstance(value, str) else default
