import threading
import tkinter as tk
import webbrowser
from datetime import datetime
import database as db
import weather_api as api

BG, CARD, TEXT, MUTED, ACCENT = "#0f172a", "#1e293b", "#f1f5f9", "#94a3b8", "#38bdf8"
GREEN, YELLOW, ORANGE, RED = "#4ade80", "#facc15", "#fb923c", "#f87171"
REFRESH_MIN = 10


def fmt(val, suffix="", digits=0):
    return "--" if val is None else f"{val:.{digits}f}{suffix}"


def aqi_info(v):
    if v is None: return "--", MUTED
    if v <= 50: return f"{v:.0f} · Good", GREEN
    if v <= 100: return f"{v:.0f} · Moderate", YELLOW
    if v <= 150: return f"{v:.0f} · Sensitive", ORANGE
    return f"{v:.0f} · Poor", RED


def uv_info(v):
    if v is None: return "--", MUTED
    if v < 3: return f"{v:.1f} · Low", GREEN
    if v < 6: return f"{v:.1f} · Moderate", YELLOW
    if v < 8: return f"{v:.1f} · High", ORANGE
    return f"{v:.1f} · Very High", RED


def lbl(parent, size, color=TEXT, bold=False, bg=CARD, emoji=False, text=""):
    return tk.Label(parent, text=text, fg=color, bg=bg,
                    font=("Segoe UI Emoji" if emoji else "Segoe UI", size, "bold" if bold else "normal"))


def make_boxes(parent, titles, pady):
    row = tk.Frame(parent, bg=CARD)
    row.pack(fill="x", padx=15, pady=pady)
    out = {}
    for i, t in enumerate(titles):
        row.columnconfigure(i, weight=1, uniform=str(titles))
        b = tk.Frame(row, bg=BG)
        b.grid(row=0, column=i, padx=4, sticky="nsew")
        lbl(b, 9, MUTED, bg=BG, text=t).pack(pady=(4, 0))
        out[t] = lbl(b, 12, bold=True, bg=BG, text="--")
        out[t].pack(pady=(0, 4))
    return out


class WeatherApp:
    def __init__(self, root):
        self.root = root
        root.title("India Live Weather & Air Quality")
        root.geometry("860x810")
        root.minsize(760, 750)
        root.configure(bg=BG)

        db.init_db()
        self.places, self.place, self.last_days = [], None, []
        self.build_ui()
        self.update_recent()
        self.start_search("Mumbai")
        self.auto_refresh()

    def build_ui(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=20, pady=(10, 2))
        self.entry = tk.Entry(top, font=("Segoe UI", 13), bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.entry.insert(0, "Mumbai")
        self.entry.bind("<Return>", lambda e: self.start_search(self.entry.get().strip()))
        tk.Button(top, text="🔍 Search", command=lambda: self.start_search(self.entry.get().strip()),
                  bg=ACCENT, fg=BG, font=("Segoe UI", 11, "bold"), relief="flat", cursor="hand2",
                  padx=14, pady=4).pack(side="left", padx=(8, 0))
        tk.Button(top, text="🔄", command=self.manual_refresh, bg=CARD, fg=TEXT,
                  font=("Segoe UI", 11, "bold"), relief="flat", cursor="hand2",
                  padx=10, pady=4).pack(side="left", padx=(6, 0))

        lbl(self.root, 9, MUTED, bg=BG,
            text="Examples:  Sonake, Satara   |   Pushkar, Rajasthan   |   18.52, 73.85").pack(anchor="w", padx=20)
        self.recent_bar = tk.Frame(self.root, bg=BG)
        self.recent_bar.pack(fill="x", padx=20, pady=(4, 2))

        self.listbox = tk.Listbox(self.root, height=2, bg=CARD, fg=TEXT, relief="flat", font=("Segoe UI", 11),
                                  selectbackground=ACCENT, selectforeground=BG, highlightthickness=0,
                                  activestyle="none", exportselection=False)
        self.listbox.pack(fill="x", padx=20, pady=4)
        self.listbox.bind("<<ListboxSelect>>", self.on_pick)

        card = tk.Frame(self.root, bg=CARD)
        card.pack(fill="x", padx=20, pady=4)
        self.name = lbl(card, 20, bold=True)
        self.name.pack(pady=(6, 0))
        self.area = lbl(card, 11, ACCENT)
        self.area.pack()

        wrow = tk.Frame(card, bg=CARD)
        wrow.pack(pady=2)
        self.where = lbl(wrow, 10, MUTED, emoji=True)
        self.where.pack(side="left")
        tk.Button(wrow, text="🗺️ Verify on map", command=self.open_map, bg=BG, fg=TEXT,
                  font=("Segoe UI", 9, "bold"), relief="flat", cursor="hand2", padx=8).pack(side="left", padx=10)

        mid = tk.Frame(card, bg=CARD)
        mid.pack(pady=2)
        self.icon = lbl(mid, 42, emoji=True)
        self.icon.pack(side="left", padx=(0, 18))
        self.temp = lbl(mid, 38, ACCENT, bold=True, text="--")
        self.temp.pack(side="left")
        self.desc = lbl(card, 13)
        self.desc.pack()

        self.vals = make_boxes(card, ["Feels like", "Humidity", "Wind", "Pressure", "Rain now"], (5, 4))
        self.aq_vals = make_boxes(card, ["Air Quality (AQI)", "PM2.5", "PM10", "UV Index"], (0, 5))

        self.sun = lbl(card, 10, MUTED, emoji=True)
        self.sun.pack()
        self.models = lbl(card, 10, TEXT)
        self.models.pack(pady=(2, 0))
        self.conf = lbl(card, 10, GREEN, emoji=True)
        self.conf.pack(pady=(0, 6))

        lbl(self.root, 11, bold=True, bg=BG,
            text="Weather Timeline (Yesterday → +3 Days)   •   Max (Orange) / Min (Blue)"
            ).pack(anchor="w", padx=22, pady=(4, 2))
        self.forecast = tk.Frame(self.root, bg=BG)
        self.forecast.pack(fill="x", padx=15)

        self.chart = tk.Canvas(self.root, height=88, bg=CARD, highlightthickness=0)
        self.chart.pack(fill="x", padx=20, pady=(6, 2))
        self.chart.bind("<Configure>", lambda e: self.draw_chart())

        self.status = lbl(self.root, 10, MUTED, bg=BG)
        self.status.pack(side="bottom", pady=5)

    def set_status(self, text, color=MUTED):
        self.status.config(text=text, fg=color)

    def manual_refresh(self):
        if self.place:
            self.load_weather()

    def clear_recent(self):
        db.clear_history()
        self.update_recent()
        self.set_status("Search history cleared.", MUTED)

    def update_recent(self):
        for w in self.recent_bar.winfo_children():
            w.destroy()
        recent = db.get_recent(5)
        if not recent:
            return
        lbl(self.recent_bar, 9, MUTED, bg=BG, text="Recent:").pack(side="left", padx=(0, 6))
        for p in recent:
            tk.Button(self.recent_bar, text=p["name"], bg=CARD, fg=ACCENT, font=("Segoe UI", 9, "bold"),
                      relief="flat", cursor="hand2", padx=8, pady=1,
                      command=lambda pl=p: self.show_places([pl])).pack(side="left", padx=3)
        tk.Button(self.recent_bar, text="🗑️ Clear", bg=BG, fg=RED, font=("Segoe UI", 9, "bold"),
                  relief="flat", cursor="hand2", padx=6, command=self.clear_recent).pack(side="right")

    def open_map(self):
        if self.place:
            webbrowser.open(f"https://www.google.com/maps?q={self.place['lat']},{self.place['lon']}")

    def start_search(self, text):
        if not text:
            return
        parts = [p.strip() for p in text.split(",")]
        try:
            lat, lon = float(parts[0]), float(parts[1])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                self.set_status("Invalid coordinates (Lat: -90..90, Lon: -180..180).", RED)
                return
            self.show_places([{"name": f"{lat:.4f}, {lon:.4f}", "lat": lat, "lon": lon, "parts": ["Custom"]}])
            return
        except (ValueError, IndexError):
            pass

        self.set_status(f"Searching for {parts[0]}...")
        threading.Thread(target=self.find_places, args=(parts[0], [p.lower() for p in parts[1:] if p]), daemon=True).start()

    def find_places(self, name, filters):
        try:
            places = api.search_places(name, filters)
        except Exception:
            places = db.find_offline(name, filters)
            if not places:
                self.root.after(0, lambda: self.set_status("No internet & no offline cache found.", RED))
                return
        if places:
            self.root.after(0, self.show_places, places)
        else:
            self.root.after(0, lambda: self.set_status(f'"{name}" not found.', RED))

    def show_places(self, places):
        self.places = places
        self.listbox.delete(0, "end")
        for p in places:
            self.listbox.insert("end", p["name"] + "  —  " + ", ".join(p["parts"]))
        self.listbox.selection_set(0)
        self.place = places[0]
        db.save_history(self.place)
        self.update_recent()
        self.load_weather()

    def on_pick(self, _):
        sel = self.listbox.curselection()
        if sel:
            self.place = self.places[sel[0]]
            db.save_history(self.place)
            self.update_recent()
            self.load_weather()

    def auto_refresh(self):
        if self.place:
            self.load_weather()
        self.root.after(REFRESH_MIN * 60 * 1000, self.auto_refresh)

    def load_weather(self):
        self.set_status("Fetching 3 weather models + Air Quality...")
        threading.Thread(target=self.fetch_weather, args=(self.place,), daemon=True).start()

    def fetch_weather(self, place):
        w = api.build_weather(place)
        if w:
            db.save_cache(place, w)
            self.root.after(0, self.show_weather, place, w, None)
        else:
            cw, ctime = db.load_cache(place)
            if cw:
                self.root.after(0, self.show_weather, place, cw, ctime)
            else:
                self.root.after(0, lambda: self.set_status("Could not fetch weather & no cache.", RED))

    def draw_chart(self, days=None):
        if days is not None:
            self.last_days = days
        self.chart.delete("all")
        data = [d for d in self.last_days if d["max"] is not None and d["min"] is not None]
        if len(data) < 2:
            return
        w = self.chart.winfo_width()
        w = w if w > 100 else 800
        h, px, py = 88, 52, 20
        hi, lo = max(d["max"] for d in data), min(d["min"] for d in data)
        span = max(hi - lo, 1)

        def pt(i, t):
            return px + i * (w - 2 * px) / (len(data) - 1), h - py - (t - lo) / span * (h - 2 * py)

        for key, col, dy in (("max", ORANGE, -10), ("min", ACCENT, 11)):
            pts = [pt(i, d[key]) for i, d in enumerate(data)]
            self.chart.create_line(*[c for p in pts for c in p], fill=col, width=2, smooth=True)
            for i, (x, y) in enumerate(pts):
                self.chart.create_oval(x - 3, y - 3, x + 3, y + 3, fill=col, outline="")
                self.chart.create_text(x, y + dy, text=f"{data[i][key]:.0f}°", fill=col, font=("Segoe UI", 8, "bold"))

    def show_weather(self, place, w, cached_time=None):
        if place is not self.place:
            return
        now, air = w["now"], w.get("air") or {}
        text, icon = api.CODES.get(now["weather_code"], ("Unknown", "🌡️"))

        self.name.config(text=place["name"])
        self.area.config(text="📍 " + " › ".join(place["parts"] + ["India"]))
        elev = f"  ·  Elevation {w['elevation']:.0f} m" if w["elevation"] is not None else ""
        lat_d, lon_d = ("N" if place["lat"] >= 0 else "S"), ("E" if place["lon"] >= 0 else "W")
        self.where.config(text=f"🧭 {abs(place['lat']):.3f}°{lat_d}, {abs(place['lon']):.3f}°{lon_d}{elev}")
        self.icon.config(text=icon)
        self.temp.config(text=fmt(now["temperature_2m"], "°C", 1))
        self.desc.config(text=text)

        self.vals["Feels like"].config(text=fmt(now["apparent_temperature"], "°C", 1))
        self.vals["Humidity"].config(text=fmt(now["relative_humidity_2m"], "%"))
        self.vals["Wind"].config(text=fmt(now["wind_speed_10m"], " km/h"))
        self.vals["Pressure"].config(text=fmt(now["surface_pressure"], " hPa"))
        self.vals["Rain now"].config(text=fmt(now["precipitation"], " mm", 1))

        aqi_t, aqi_c = aqi_info(air.get("us_aqi"))
        uv_t, uv_c = uv_info(air.get("uv_index"))
        self.aq_vals["Air Quality (AQI)"].config(text=aqi_t, fg=aqi_c)
        self.aq_vals["PM2.5"].config(text=fmt(air.get("pm2_5"), " µg/m³", 1))
        self.aq_vals["PM10"].config(text=fmt(air.get("pm10"), " µg/m³", 1))
        self.aq_vals["UV Index"].config(text=uv_t, fg=uv_c)

        try:
            r = datetime.fromisoformat(w["sunrise"]).strftime("%I:%M %p") if w.get("sunrise") else "--"
            s = datetime.fromisoformat(w["sunset"]).strftime("%I:%M %p") if w.get("sunset") else "--"
        except ValueError:
            r, s = "--", "--"
        self.sun.config(text=f"🌅 Sunrise {r}      🌇 Sunset {s}")

        temps = w["model_temps"]
        self.models.config(text=f"Average of {len(temps)} model(s):   " +
                           "   •   ".join(f"{n} {fmt(t, '°', 1)}" for n, t in temps.items()))
        if len(temps) <= 1:
            self.conf.config(text="🟡 Only 1 model answered - approximate", fg=YELLOW)
        else:
            sp = max(temps.values()) - min(temps.values())
            msg = (("✅ Models agree - high confidence", GREEN) if sp <= 2 else
                   ("🟡 Small difference - good confidence", YELLOW) if sp <= 4 else
                   ("⚠️ Models disagree - check IMD too", RED))
            self.conf.config(text=msg[0], fg=msg[1])

        for w_child in self.forecast.winfo_children():
            w_child.destroy()
        today = datetime.now().date()
        for i, day in enumerate(w["days"]):
            self.forecast.columnconfigure(i, weight=1, uniform="f")
            d_date = datetime.strptime(day["date"], "%Y-%m-%d").date()
            diff = (d_date - today).days
            t_lbl, t_col = (("Yesterday", MUTED) if diff == -1 else
                            ("Today", ACCENT) if diff == 0 else
                            ("Tomorrow", TEXT) if diff == 1 else
                            (d_date.strftime("%a"), TEXT))
            _, s_icon = api.CODES.get(day["code"], ("", "🌡️"))

            box = tk.Frame(self.forecast, bg=CARD)
            box.grid(row=0, column=i, padx=4, sticky="nsew")
            lbl(box, 10, t_col, bold=True, text=t_lbl).pack(pady=(5, 0))
            lbl(box, 8, MUTED, text=d_date.strftime("%d %b")).pack()
            lbl(box, 18, emoji=True, text=s_icon).pack()
            lbl(box, 11, bold=True, text=fmt(day["max"], "°")).pack()
            lbl(box, 10, MUTED, text=fmt(day["min"], "°")).pack()
            lbl(box, 9, ACCENT, emoji=True, text="💧 " + fmt(day["rain"], " mm", 1)).pack(pady=(0, 5))

        self.draw_chart(w["days"])

        if cached_time:
            self.set_status(f"🟡 OFFLINE CACHE  •  saved {cached_time}  •  no internet", YELLOW)
        else:
            self.set_status(f"● LIVE  •  updated {datetime.now().strftime('%I:%M %p')}  •  "
                            f"auto-refresh every {REFRESH_MIN} min", GREEN)


if __name__ == "__main__":
    root = tk.Tk()
    WeatherApp(root)
    root.mainloop()