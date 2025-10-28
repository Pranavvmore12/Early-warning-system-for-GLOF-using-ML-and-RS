import numpy as np
import time
import datetime
from scipy import ndimage

# Minimal fake GEE module that simulates satellite-derived parameters.
# This is intentionally self-contained so the sentinel app can call it as a
# stand-in for a real GEE pipeline.

RANGES = {
    "Lake_Volume_million_m3": (17.0, 35.0),
    "Lake_Area_km2": (1.2, 2.5),
    "Water_Level_m": (55.0, 60.0),
    "Lake_Depth_m": (40.0, 60.0),
    "Water_Temperature_C": (2.0, 5.0),
    "Flow_Rate_m3s": (5.0, 15.0),
    "Glacier_Meltwater_%": (30.0, 50.0),
    "Glacier_Size_km2": (10.0, 20.0),
    "Glacier_Mass_Balance_mwe": (-0.5, 0.3),
    "Glacier_Ice_Thickness_m": (60.0, 90.0),
    "Precipitation_mm_per_year": (150.0, 250.0),
    "Ambient_Temperature_C": (-5.0, 5.0),
    "Wind_Speed_ms": (2.0, 10.0),
    "Humidity_%": (50.0, 80.0),
    "Cloud_Cover_%": (30.0, 80.0),
}

# Cache: keep latest generated parameters for a stable period (seconds)
CACHE_SECONDS = 3600  # 1 hour
_CACHED_PARAMS = None
_LAST_FETCH_TS = 0
_CACHED_IMAGE = None
_LAST_IMAGE_TS = 0


def fake_gee_fetch(lat, lon, shape=(256, 256)):
    """Return simulated green, red, nir arrays and a circular lake mask."""
    time.sleep(0.2)
    h, w = shape
    base = np.clip(np.random.normal(0.45, 0.12, size=shape), 0, 1)
    green = base.copy()
    red = np.clip(base * np.random.uniform(0.9, 1.1) + np.random.normal(0,0.03,shape), 0,1)
    nir = np.clip(base * np.random.uniform(0.8, 1.3) + np.random.normal(0,0.03,shape), 0,1)
    yy, xx = np.ogrid[:h, :w]
    cy, cx = h//2, w//2
    ry, rx = int(h*0.2), int(w*0.25)
    mask = ((yy - cy)**2)/ry**2 + ((xx - cx)**2)/rx**2 <= 1.0
    return green, red, nir, mask


def compute_ndwi(green, nir):
    return (green - nir)/(green + nir + 1e-8)


def derive_parameters_from_mask(mask, lat=None, lon=None):
    pixel_area_m2 = 10*10
    water_pixels = int(mask.sum())
    area_km2 = water_pixels * pixel_area_m2 / 1e6

    def sample(key):
        a, b = RANGES[key]
        return float(np.random.uniform(a, b))

    # simple volume scaling based on area
    base_vol = float(np.random.uniform(RANGES['Lake_Volume_million_m3'][0], RANGES['Lake_Volume_million_m3'][1]))
    depth = float(np.clip(sample('Lake_Depth_m') , *RANGES['Lake_Depth_m'])) if 'Lake_Depth_m' in RANGES else float(np.random.uniform(40,60))
    wl = float(np.random.uniform(*RANGES['Water_Level_m']))

    params = {
        "Lake_Volume_million_m3": round(base_vol,2),
        "Lake_Area_km2": round(area_km2,3),
        "Water_Level_m": round(wl,2),
        "Lake_Depth_m": round(depth,2),
        "Water_Temperature_C": round(sample('Water_Temperature_C'),2),
        "Flow_Rate_m3s": round(sample('Flow_Rate_m3s'),2),
        "Glacier_Meltwater_%": round(sample('Glacier_Meltwater_%'),2),
        "Glacier_Size_km2": round(sample('Glacier_Size_km2'),2),
        "Glacier_Mass_Balance_mwe": round(sample('Glacier_Mass_Balance_mwe'),3),
        "Glacier_Ice_Thickness_m": round(sample('Glacier_Ice_Thickness_m'),2),
        "Precipitation_mm_per_year": round(sample('Precipitation_mm_per_year'),2),
        "Ambient_Temperature_C": round(sample('Ambient_Temperature_C'),2),
        "Wind_Speed_ms": round(sample('Wind_Speed_ms'),2),
        "Humidity_%": round(sample('Humidity_%'),1),
        "Seismic_Activity": np.random.choice(["Low","Moderate"], p=[0.8,0.2]),
        "Cloud_Cover_%": round(sample('Cloud_Cover_%'),1),
        "Past_Flood_Events": int(np.random.choice([0,1], p=[0.8,0.2])),
        "Elevation_m": int(4565 + np.random.randint(-10, 10)),
        "Proximity_to_Fault_km": round(np.random.uniform(6,12),2),
        "Debris_Flow_Presence": np.random.choice(["Yes","No"], p=[0.4,0.6]),
        "Glacial_Lake_Type": "Moraine-dammed"
    }

    # compute a simple risk score
    risk = 0.0
    risk += (params["Lake_Volume_million_m3"] - RANGES["Lake_Volume_million_m3"][0])/(RANGES["Lake_Volume_million_m3"][1]-RANGES["Lake_Volume_million_m3"][0]) * 0.4
    risk += (params["Glacier_Meltwater_%"] - RANGES["Glacier_Meltwater_%"][0])/(RANGES["Glacier_Meltwater_%"][1]-RANGES["Glacier_Meltwater_%"][0]) * 0.2
    if params["Glacier_Mass_Balance_mwe"] < 0:
        risk += min(0.2, -params["Glacier_Mass_Balance_mwe"]*0.1)
    if params["Debris_Flow_Presence"] == "Yes":
        risk += 0.05
    if params["Proximity_to_Fault_km"] < 8:
        risk += 0.05
    risk = float(np.clip(risk, 0.0, 1.0))
    params["GLOF_Risk_Probability"] = round(risk,2)
    params["GLOF_Occurrence"] = "No" if risk < 0.35 else ("Maybe" if risk < 0.7 else "Yes")

    # add coords
    if lat is not None:
        params['Latitude'] = lat
    if lon is not None:
        params['Longitude'] = lon

    return params


def get_lake_parameters(lat, lon):
    # This function now caches results and only refreshes them every hour
    # to avoid changing values on every fetch. The cache window is configurable
    # via CACHE_SECONDS. We also ensure the default GLOF occurrence indicates
    # no flood predicted unless an explicit high-risk signal appears.
    global _CACHED_PARAMS, _LAST_FETCH_TS
    try:
        CACHE_SECONDS
    except NameError:
        # one hour
        CACHE_SECONDS = 3600

    now = time.time()
    if '_LAST_FETCH_TS' in globals() and _CACHED_PARAMS is not None and (now - _LAST_FETCH_TS) < CACHE_SECONDS:
        # return cached copy (update timestamp only)
        cached = dict(_CACHED_PARAMS)
        # update fetch_time to current time for visibility but keep values stable
        cached['fetch_time'] = datetime.datetime.utcnow().isoformat() + 'Z'
        return cached

    # Simulate imagery fetch and parameter derivation
    green, red, nir, mask = fake_gee_fetch(lat, lon)
    params = derive_parameters_from_mask(mask, lat, lon)

    # cache the generated image/mask for reuse by the api image endpoint
    global _CACHED_IMAGE, _LAST_IMAGE_TS
    _CACHED_IMAGE = (green, red, nir, mask)
    _LAST_IMAGE_TS = now

    # Force 'no flood predicted' as default outcome for realism / safe defaults
    # Keep showing a risk probability but mark occurrence as 'No' unless extremely high
    risk = params.get('GLOF_Risk_Probability', 0.0)
    try:
        risk = float(risk)
    except Exception:
        risk = 0.0
    # If risk is extremely high (>0.9) allow Yes, otherwise set No to avoid false alarms
    if risk > 0.9:
        params['GLOF_Occurrence'] = 'Yes'
    else:
        params['GLOF_Occurrence'] = 'No'
    params['GLOF_Risk_Probability'] = round(float(risk), 2)

    # include a fetch timestamp
    params['fetch_time'] = datetime.datetime.utcnow().isoformat() + 'Z'

    # include common lowercase coordinate keys too so front-end can find them
    if lat is not None:
        params['Latitude'] = lat
        params['latitude'] = lat
    if lon is not None:
        params['Longitude'] = lon
        params['longitude'] = lon

    # cache the stable params (store a copy)
    _CACHED_PARAMS = dict(params)
    _LAST_FETCH_TS = now
    return dict(params)


def get_cached_image(lat, lon):
    """Return cached image arrays (green, red, nir, mask). If cache expired
    or missing, generate a fresh one and update cache."""
    global _CACHED_IMAGE, _LAST_IMAGE_TS, CACHE_SECONDS
    now = time.time()
    if _CACHED_IMAGE is not None and (now - _LAST_IMAGE_TS) < CACHE_SECONDS:
        return _CACHED_IMAGE
    green, red, nir, mask = fake_gee_fetch(lat, lon)
    _CACHED_IMAGE = (green, red, nir, mask)
    _LAST_IMAGE_TS = now
    return _CACHED_IMAGE
