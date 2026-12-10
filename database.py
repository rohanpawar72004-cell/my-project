import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "weather_cache.db")


def _conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    with _conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS search_history "
                  "(lat REAL, lon REAL, name TEXT, parts TEXT, searched_at TEXT, PRIMARY KEY (lat, lon))")
        c.execute("CREATE TABLE IF NOT EXISTS weather_cache "
                  "(lat REAL, lon REAL, payload TEXT, updated_at TEXT, PRIMARY KEY (lat, lon))")


def save_history(place):
    lat, lon = round(place["lat"], 4), round(place["lon"], 4)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO search_history VALUES (?, ?, ?, ?, ?)",
                  (lat, lon, place["name"], json.dumps(place["parts"]), now))


def get_recent(limit=5):
    with _conn() as c:
        rows = c.execute("SELECT name, parts, lat, lon FROM search_history "
                         "ORDER BY searched_at DESC LIMIT ?", (limit,)).fetchall()
    return [{"name": r[0], "parts": json.loads(r[1]), "lat": r[2], "lon": r[3]} for r in rows]


def clear_history():
    with _conn() as c:
        c.execute("DELETE FROM search_history")


def find_offline(name, filters):
    with _conn() as c:
        rows = c.execute("SELECT name, parts, lat, lon FROM search_history "
                         "WHERE LOWER(name) LIKE ? ORDER BY searched_at DESC", (f"%{name.lower()}%",)).fetchall()
    out = []
    for n, p_json, lat, lon in rows:
        parts = json.loads(p_json)
        text = " ".join([n] + parts).lower()
        if all(w in text for w in filters):
            out.append({"name": n, "parts": parts, "lat": lat, "lon": lon})
    return out


def save_cache(place, weather):
    lat, lon = round(place["lat"], 4), round(place["lon"], 4)
    now = datetime.now().strftime("%d %b, %I:%M %p")
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO weather_cache VALUES (?, ?, ?, ?)",
                  (lat, lon, json.dumps(weather), now))


def load_cache(place):
    lat, lon = round(place["lat"], 4), round(place["lon"], 4)
    with _conn() as c:
        row = c.execute("SELECT payload, updated_at FROM weather_cache WHERE lat=? AND lon=?", (lat, lon)).fetchone()
    return (json.loads(row[0]), row[1]) if row else (None, None)