"""Static layers on one 3 m grid: ground height, how high the lagoon must rise to reach each cell, rain storage, soils."""
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from skimage.morphology import reconstruction

ROOT = Path(__file__).resolve().parents[1]
FLOODWATER = {"A", "C", "J", "P", "N", "E"}  # NWI regimes that wet and dry, where floodwater eggs survive


def regime(code):
    """Water regime letter from an NWI code such as E2SS3Pd (P) or PUBHx (H); None if absent."""
    caps = [c for c in str(code) if c.isupper()]
    return caps[-1] if len(caps) > 2 and caps[-1] in "ABCEFHJLNPV" else None


def reach_level(dem, lagoon):
    """Lowest lagoon level that floods each cell: the highest bank on the easiest path from open water."""
    seed = np.where(lagoon, dem, dem.max())
    return reconstruction(seed, dem, method="erosion")


def storage(dem):
    """Depth of rain a cell can hold before it spills off the map."""
    seed = dem.copy()
    seed[1:-1, 1:-1] = dem.max()
    return reconstruction(seed, dem, method="erosion") - dem


@dataclass
class Layers:
    dem: np.ndarray
    reach: np.ndarray
    store: np.ndarray
    seep: np.ndarray
    marsh: np.ndarray
    lagoon: np.ndarray
    soil_pond: np.ndarray
    nwi: np.ndarray
    tf: object
    crs: object


def load(cfg):
    with rasterio.open(ROOT / "data/dem.tif") as d:
        dem, tf, crs = d.read(1).astype("f8"), d.transform, d.crs

    def burn(geoms, vals, fill=0, dtype="f4"):
        items = [(g, v) for g, v in zip(geoms, vals) if g is not None and not g.is_empty]
        return rasterize(items, out_shape=dem.shape, transform=tf, fill=fill, dtype=dtype)

    nwi = gpd.read_file(ROOT / "data/nwi.gpkg").to_crs(crs)
    soils = gpd.read_file(ROOT / "data/soils.gpkg").to_crs(crs)
    open_water = nwi[nwi.ATTRIBUTE.str.match(r"^(E1|M1)")]
    lagoon = burn(open_water.geometry, [1] * len(open_water)).astype(bool) & (dem < 0)
    wets = nwi[nwi.ATTRIBUTE.map(regime).isin(FLOODWATER) & ~nwi.index.isin(open_water.index)]
    fresh = nwi[nwi.ATTRIBUTE.str.match(r"^(PUB|R[1-5]UB|L1)")]
    mapped = burn(wets.geometry, [1] * len(wets)).astype(bool) & ~lagoon
    pond = burn(soils.geometry, soils.pondfreqprs.astype(float).fillna(0))
    s = cfg["seepage_mm"]
    seep = burn(soils.geometry, soils.drclassdcd.map(s).fillna(s["other"]), s["other"])
    ponds = burn(fresh.geometry, [1] * len(fresh)).astype(bool)
    return Layers(dem, reach_level(dem, lagoon), storage(dem), seep, mapped & ~ponds, lagoon, pond, mapped, tf, crs)
