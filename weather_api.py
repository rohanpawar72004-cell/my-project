import json
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

MODELS = {"ECMWF": "ecmwf_ifs025", "GFS": "gfs_seamless", "ICON": "icon_seamless"}
CURRENT_KEYS = ["temperature_2m", "apparent_temperature", "relative_humidity_2m",
                "wind_speed_10m", "surface_pressure", "precipitation"]

CODES = {
    0: ("Clear sky", "☀️"), 1: ("Mostly clear", "🌤️"), 2: ("Partly cloudy", "⛅"),
    3: ("Cloudy", "☁️"), 45: ("Fog", "🌫️"), 48: ("Fog", "🌫️"),
    51: ("Light drizzle", "🌦️"), 53: ("Drizzle", "🌦️"), 55: ("Heavy drizzle", "🌦️"),
    61: ("Light rain", "🌧️"), 63: ("Rain", "🌧️"), 65: ("Heavy rain", "🌧️"),
    71: ("Snow", "❄️"), 73: ("Snow", "❄️"), 75: ("Heavy snow", "❄️"),
    80: ("Rain showers", "🌧️"), 81: ("Rain showers", "🌧️"), 82: ("Heavy showers", "🌧️"),
    95: ("Thunderstorm", "⛈️"), 96: ("Thunderstorm", "⛈️"), 99: ("Thunderstorm", "⛈️"),
}


def get_json(url):
    with urllib.request.urlopen(url, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


def avg(vals):
    nums = [v for v in vals if v is not None]
    return sum(nums) / len(nums) if nums else None


def mode(vals):
    vals = [v for v in vals if v is not None]
    return Counter(vals).most_common(1)[0][0] if vals else None


def search_places(name, filters):
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name, "count": 100, "language": "en", "countryCode": "IN"})
    places = []
    for r in get_json(url).get("results", []):
        parts = []
        for k in ("admin4", "admin3", "admin2", "admin1"):
            v = r.get(k)
            if v and v != r["name"] and v not in parts:
                parts.append(v)
        if all(w in " ".join([r["name"]] + parts).lower() for w in filters):
            places.append({"name": r["name"], "lat": r["latitude"], "lon": r["longitude"], "parts": parts})
    return places


def _fetch_model(lat, lon, model):
    params = {
        "latitude": lat, "longitude": lon,
        "current": ",".join(CURRENT_KEYS + ["weather_code"]),
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,sunrise,sunset",
        "timezone": "Asia/Kolkata", "past_days": 1, "forecast_days": 5, "cell_selection": "land",
    }
    if model:
        params["models"] = model
    try:
        return get_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params))
    except Exception:
        return None


def _fetch_aqi(lat, lon):
    url = "https://air-quality-api.open-meteo.com/v1/air-quality?" + urllib.parse.urlencode(
        {"latitude": lat, "longitude": lon, "current": "us_aqi,pm2_5,pm10,uv_index", "timezone": "Asia/Kolkata"})
    try:
        return get_json(url).get("current")
    except Exception:
        return None


def build_weather(place):
    results = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {n: ex.submit(_fetch_model, place["lat"], place["lon"], m) for n, m in MODELS.items()}
        aq_fut = ex.submit(_fetch_aqi, place["lat"], place["lon"])
        for n, f in futs.items():
            d = f.result()
            if d and d.get("current") and d["current"].get("temperature_2m") is not None:
                results[n] = d
        air = aq_fut.result()

    if not results:
        d = _fetch_model(place["lat"], place["lon"], None)
        if d and d.get("current") and d["current"].get("temperature_2m") is not None:
            results["Auto"] = d
    if not results:
        return None

    runs = list(results.values())
    now = {k: avg([r["current"].get(k) for r in runs]) for k in CURRENT_KEYS}
    now["weather_code"] = mode([r["current"].get("weather_code") for r in runs])

    days, today_idx = [], 0
    d_runs = [r["daily"] for r in runs if r.get("daily") and r["daily"].get("time")]
    if d_runs:
        times = d_runs[0]["time"]
        today_str = datetime.now().strftime("%Y-%m-%d")
        today_idx = times.index(today_str) if today_str in times else (1 if len(times) > 1 else 0)
        for i in range(min(6, min(len(d["time"]) for d in d_runs))):
            days.append({
                "date": times[i],
                "code": mode([x["weather_code"][i] for x in d_runs if i < len(x.get("weather_code", []))]),
                "max": avg([x["temperature_2m_max"][i] for x in d_runs if i < len(x.get("temperature_2m_max", []))]),
                "min": avg([x["temperature_2m_min"][i] for x in d_runs if i < len(x.get("temperature_2m_min", []))]),
                "rain": avg([x["precipitation_sum"][i] for x in d_runs if i < len(x.get("precipitation_sum", []))]),
            })

    sun_r = d_runs[0].get("sunrise", []) if d_runs else []
    sun_s = d_runs[0].get("sunset", []) if d_runs else []
    return {
        "now": now, "days": days, "air": air,
        "model_temps": {n: r["current"]["temperature_2m"] for n, r in results.items()},
        "elevation": runs[0].get("elevation"),
        "sunrise": sun_r[today_idx] if today_idx < len(sun_r) else None,
        "sunset": sun_s[today_idx] if today_idx < len(sun_s) else None,
    }