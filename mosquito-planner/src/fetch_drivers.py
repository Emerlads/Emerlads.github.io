"""Soils once; weather, lagoon tide and ocean surge whenever you want a fresh worklist."""
import json
from datetime import date, timedelta

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
from shapely import wkt

from fetch import BBOX_LL, DATA
from fetch_wetness import fetch_tide

SDA = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest"
COOPS = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
DAILY = "precipitation_sum,temperature_2m_mean,et0_fao_evapotranspiration"


def soils():
    w, s, e, n = BBOX_LL
    q = f"""~DeclareGeometry(@a)~ SELECT @a=geometry::STPolyFromText('POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))',4326);
~DeclareIdGeomTable(@t)~ ~GetClippedMapunits(@a,polygon,geo,@t)~
SELECT t.id, t.geom.STAsText() g, ma.muname, ma.drclassdcd, ma.pondfreqprs FROM @t t JOIN muaggatt ma ON ma.mukey=t.id"""
    t = requests.post(SDA, json={"query": q, "format": "JSON+COLUMNNAME"}, timeout=90).json()["Table"]
    df = pd.DataFrame(t[1:], columns=t[0])
    gpd.GeoDataFrame(df.drop(columns="g"), geometry=[wkt.loads(v) for v in df.g], crs=4326).to_crs(26917).to_file(DATA / "soils.gpkg", driver="GPKG")


def surge(first, last):
    """Daily mean of measured minus predicted sea level at Port Canaveral: the rise that wind and season add."""
    def hourly(product, a, b):
        r = requests.get(COOPS, params={"product": product, "station": "8721604", "begin_date": f"{a:%Y%m%d}", "end_date": f"{b:%Y%m%d}", "datum": "NAVD",
                                        "units": "metric", "time_zone": "lst_ldt", "interval": "h", "format": "json"}, timeout=60).json()
        return {x["t"]: float(x["v"]) for x in r.get("data", r.get("predictions", [])) if x["v"]}
    out, a = {}, first
    while a <= last:
        b = min(a + timedelta(days=30), last)
        got, want = hourly("water_level", a, b), hourly("predictions", a, b)
        for t, v in got.items():
            if t in want:
                out.setdefault(t[:10], []).append(v - want[t])
        a = b + timedelta(days=1)
    return {d: round(float(np.mean(v)), 3) for d, v in out.items()}


def recent(days_back=90):
    """Weather to seven days ahead, tide for this year and next, surge to yesterday."""
    t = date.today()
    wx = requests.get("https://api.open-meteo.com/v1/forecast", params={"latitude": 27.63, "longitude": -80.39, "past_days": days_back, "forecast_days": 7,
                      "daily": DAILY, "timezone": "America/New_York"}, timeout=60).json()["daily"]
    if any(v is None for k in wx if k != "time" for v in wx[k]):
        raise RuntimeError("weather service returned gaps; not writing a worklist from partial data")
    return wx, fetch_tide(t.year - 1, t.year + 1), surge(t - timedelta(days=days_back), t)


if __name__ == "__main__":
    soils()
    wx = requests.get("https://archive-api.open-meteo.com/v1/archive", params={"latitude": 27.63, "longitude": -80.39, "start_date": "2025-01-01",
                      "end_date": "2026-12-27", "daily": DAILY, "timezone": "America/New_York"}, timeout=60).json()
    (DATA / "weather.json").write_text(json.dumps(wx))
    (DATA / "surge.json").write_text(json.dumps(surge(date(2025, 1, 1), date(2026, 12, 27))))
