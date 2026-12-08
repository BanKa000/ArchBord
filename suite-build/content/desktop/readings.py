#!/usr/bin/python3
import datetime
import json
import os
from pathlib import Path
import sys
import urllib.parse
import urllib.request
from tempfile import NamedTemporaryFile

data = Path(os.getenv("XDG_DATA_HOME", Path.home()/".local/share"))
sys.path.insert(0, str(data/"arch-dashboard"))
import backend

def weather():
    settings = backend.config().get("weather", {})
    if not isinstance(settings, dict):
        return "Погода · укажи координаты"
    try:
        lat = float(settings["latitude"])
        lon = float(settings["longitude"])
    except (ValueError, KeyError, TypeError):
        return "Погода · укажи координаты"
    place = str(settings.get("city") or "Погода")
    cache = Path(os.getenv("XDG_CACHE_HOME", Path.home()/".cache"))/"arch-suite"/"weather.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now().timestamp()
    last = {}
    try:
        last = json.loads(cache.read_text())
        if last["coords"] != [lat, lon]:
            last = {}
    except (OSError, ValueError, TypeError, KeyError):
        last = {}
    if now - last.get("at", 0) > 900:
        try:
            query = urllib.parse.urlencode(dict(latitude=lat, longitude=lon, current="temperature_2m"))
            with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?"+query, timeout=5) as r:
                temp = float(json.load(r)["current"]["temperature_2m"])
            last = dict(coords=[lat,lon], at=now, temp=temp)
            with NamedTemporaryFile("w", dir=cache.parent, delete=False) as f:
                json.dump(last,f)
            os.replace(f.name,cache)
        except (OSError, ValueError, KeyError, TypeError):
            if not last:
                return place+" · погода недоступна"
    stamp = datetime.datetime.fromtimestamp(last["at"]).strftime("%d.%m %H:%M")
    return f"{place}   {last['temp']:+.0f} °C\n{stamp}"

def hardware():
    import time
    backend.sample()
    time.sleep(.25)
    m = backend.sample()
    return f"CPU   {m['cpu']}%     RAM   {m['ram']}%"

def social():
    return "\n\n".join(f"{e.get('name','Аккаунт')}\nПодписчики  {fmt(e,'followers')}    Посты  {fmt(e,'posts')}    В очереди  {fmt(e,'queued')}" for e in backend.config_list("social") if isinstance(e,dict)) or "Аккаунты пока не добавлены"

def fmt(e,k):
    return "—" if e.get(k) is None else str(e[k])

def projects():
    return "\n\n".join(f"{p['name']}   {p['done']} / {p['total']}\n{p['note']}" for p in backend.projects()) or "Проекты пока не добавлены"

if __name__ == "__main__":
    from html import escape
    print(escape({"weather":weather, "hardware":hardware, "social":social, "projects":projects}[sys.argv[1]]()))
