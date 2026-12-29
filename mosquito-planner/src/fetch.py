"""Download public inputs: USGS 3DEP lidar DEM, USFWS wetlands (NWI), Census 2020 blocks."""
import json
from pathlib import Path

import geopandas as gpd
import requests
from pyproj import Transformer

DATA = Path(__file__).resolve().parents[1] / "data"
CRS = 26917  # NAD83 / UTM 17N, metres
# Vero Beach, FL: barrier island, Indian River Lagoon marsh and the mainland edge
BBOX_LL = (-80.420, 27.600, -80.350, 27.660)
CELL = 3  # metres
DEM_URL = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
NWI_URL = "https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0/query"
TIGER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Tracts_Blocks/MapServer"


def bbox_utm():
    t = Transformer.from_crs(4326, CRS, always_xy=True)
    w, s, e, n = BBOX_LL
    xs, ys = zip(*(t.transform(x, y) for x in (w, e) for y in (s, n)))
    return tuple(round(v / CELL) * CELL for v in (min(xs), min(ys), max(xs), max(ys)))


def get(url, **params):
    r = requests.get(url, params=params, timeout=180)
    r.raise_for_status()
    return r


def fetch_dem():
    x0, y0, x1, y1 = bbox_utm()
    r = get(DEM_URL, bbox=f"{x0},{y0},{x1},{y1}", bboxSR=CRS, imageSR=CRS,
            size=f"{int((x1 - x0) / CELL)},{int((y1 - y0) / CELL)}", format="tiff",
            pixelType="F32", interpolation="RSP_BilinearInterpolation", f="image")
    if r.content[:2] not in (b"II", b"MM"):
        raise RuntimeError(f"DEM service did not return a TIFF: {r.text[:200]}")
    (DATA / "dem.tif").write_bytes(r.content)


def fetch_features(url, out_fields, name):
    x0, y0, x1, y1 = bbox_utm()
    feats, offset = [], 0
    while True:
        page = get(url, where="1=1", geometry=f"{x0},{y0},{x1},{y1}", inSR=CRS, outSR=4326,
                   geometryType="esriGeometryEnvelope", spatialRel="esriSpatialRelIntersects",
                   outFields=out_fields, f="geojson", resultOffset=offset,
                   resultRecordCount=1000).json()
        if "error" in page:
            raise RuntimeError(f"{name}: {page['error']}")
        got = page.get("features", [])
        feats += got
        if len(got) < 1000:
            break
        offset += len(got)
    gdf = gpd.GeoDataFrame.from_features(json.loads(json.dumps(feats)), crs=4326).to_crs(CRS)
    gdf.geometry = gdf.geometry.make_valid()
    gdf.to_file(DATA / f"{name}.gpkg", driver="GPKG")
    print(name, len(gdf), list(gdf.columns))


def block_layer():
    for lyr in get(TIGER, f="json").json()["layers"]:
        if lyr["name"] == "2020 Census Blocks":
            return lyr["id"]
    raise RuntimeError("2020 Census Blocks layer not found")


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    fetch_dem()
    fetch_features(NWI_URL, "*", "nwi")
    fetch_features(f"{TIGER}/{block_layer()}/query", "GEOID,POP100,AREALAND", "blocks")
