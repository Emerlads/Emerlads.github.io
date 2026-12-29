"""Observed wetness from Sentinel-2 (20 m), used only to test the model. Also tide levels for the same dates."""
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

from fetch import BBOX_LL, DATA, bbox_utm

STAC = "https://earth-search.aws.element84.com/v1/search"
TIDE = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
STATION, NAVD_FT = "8722125", 3.89  # Vero Beach, Indian River; NAVD88 zero above station datum
ENV = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MULTIRANGE": "YES", "GDAL_HTTP_MAX_RETRY": "3", "GDAL_HTTP_RETRY_DELAY": "1"}


def grid():
    x0, y0, x1, y1 = bbox_utm()
    x0, y0 = np.ceil(x0 / 20) * 20, np.ceil(y0 / 20) * 20
    w, h = int((x1 - x0) // 20), int((y1 - y0) // 20)
    return x0, y0, x0 + w * 20, y0 + h * 20, h, w


def read(item):
    x0, y0, x1, y1, h, w = grid()
    out = {}
    with rasterio.Env(**ENV):
        for k in ("green", "nir", "swir16", "scl"):
            with rasterio.open(item["assets"][k]["href"]) as d:
                rs = Resampling.nearest if k == "scl" else Resampling.average
                out[k] = d.read(1, window=from_bounds(x0, y0, x1, y1, d.transform), out_shape=(h, w), resampling=rs)
    clear = np.isin(out["scl"], (4, 5, 6, 7)) & (out["green"] > 0) & (out["swir16"] > 0)
    off = 0 if item["properties"].get("earthsearch:boa_offset_applied", True) else -1000
    g, n, s = (np.clip(out[k].astype("f4") + off, 1, None) for k in ("green", "nir", "swir16"))
    mndwi, ndwi = (g - s) / (g + s), (g - n) / (g + n)
    return item["properties"]["datetime"][:10], np.where(clear, mndwi, np.nan).astype("f4"), np.where(clear, ndwi, np.nan).astype("f4")


def fetch_tide(year0, year1):
    levels = {}
    for y in range(year0, year1 + 1):
        r = requests.get(TIDE, params={"product": "predictions", "station": STATION, "begin_date": f"{y}0101", "end_date": f"{y}1231",
                                       "datum": "STND", "units": "english", "time_zone": "lst_ldt", "interval": "hilo", "format": "json"}, timeout=60).json()
        if "predictions" not in r:
            raise RuntimeError(r)
        for p in r["predictions"]:
            d = p["t"][:10]
            levels[d] = max(levels.get(d, -99), round((float(p["v"]) - NAVD_FT) * 0.3048, 3))
    (DATA / "tide.json").write_text(json.dumps(levels))
    return levels


if __name__ == "__main__":
    q = {"collections": ["sentinel-2-l2a"], "bbox": BBOX_LL, "datetime": "2025-01-01T00:00:00Z/2026-12-28T00:00:00Z",
         "query": {"eo:cloud_cover": {"lt": 40}}, "limit": 250}
    items = requests.post(STAC, json=q, timeout=60).json()["features"]
    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(read, items))
    keep = {}
    for d, m, n in got:
        share = np.isfinite(m).mean()
        if share > 0.6 and share > keep.get(d, (0,))[0]:
            keep[d] = (share, m, n)
    ds = sorted(keep)
    np.savez_compressed(DATA / "wetness.npz", dates=ds, mndwi=np.stack([keep[d][1] for d in ds]), ndwi=np.stack([keep[d][2] for d in ds]))
    t = fetch_tide(2025, 2026)
    print(len(items), "images,", len(ds), "usable dates", ds[0], ds[-1], "| tide days", len(t), "daily high range", min(t.values()), max(t.values()))
