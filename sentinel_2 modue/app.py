from flask import Flask, jsonify, send_file, render_template
import os
from flask_cors import CORS
import numpy as np
import matplotlib
# Use a non-interactive backend to avoid tkinter/main-thread GUI issues when
# generating images on a server or in a background thread.
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy import ndimage
import io
import time
import datetime
import threading
import csv
from pathlib import Path
import gee_module

app = Flask(__name__)
# Allow cross-origin requests so browser clients served from other origins
# (or when using dev tools) can fetch the API without a CORS error.
CORS(app)

# --- Configured realistic ranges based on published Himalayan lake literature ---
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
    "Elevation_m": (4550, 4600),
    "Proximity_to_Fault_km": (5.0, 15.0)
}

# --- Fake lake coordinates ---
LAKE_COORDS = {
    "Lhonak Lake": {"lat": 27.982, "lon": 88.605}
}

# CSV persistence
OUT_DIR = Path('outputs')
OUT_DIR.mkdir(parents=True, exist_ok=True)
CSV_FILE = OUT_DIR / 'sentinel_history.csv'
CSV_FIELDS = [
    'fetch_time','Lake_Volume_million_m3','Lake_Area_km2','Water_Level_m','Lake_Depth_m','Water_Temperature_C',
    'Flow_Rate_m3s','Glacier_Meltwater_%','Glacier_Size_km2','Glacier_Mass_Balance_mwe','Glacier_Ice_Thickness_m',
    'Precipitation_mm_per_year','Ambient_Temperature_C','Wind_Speed_ms','Humidity_%','Seismic_Activity','Cloud_Cover_%',
    'Past_Flood_Events','Elevation_m','Proximity_to_Fault_km','Debris_Flow_Presence','Glacial_Lake_Type',
    'GLOF_Risk_Probability','GLOF_Occurrence','Latitude','Longitude'
]

# keep last fetch time in memory for quick API
last_fetch_time = None

# -------------------- Simulation Functions --------------------
def fake_gee_fetch(lat, lon, shape=(512,512)):
    """Simulate fetching satellite imagery from Google Earth Engine."""
    time.sleep(0.5)  # simulate network delay
    h, w = shape
    base = np.clip(np.random.normal(0.45, 0.12, size=shape), 0, 1)
    green = base.copy()
    red = np.clip(base * np.random.uniform(0.9, 1.1) + np.random.normal(0,0.03,shape), 0,1)
    nir = np.clip(base * np.random.uniform(0.8, 1.3) + np.random.normal(0,0.03,shape), 0,1)
    
    # Lake ellipse in center
    yy, xx = np.ogrid[:h, :w]
    cy, cx = h//2, w//2
    ry, rx = int(h*0.22), int(w*0.28)
    ellipse = ((yy - cy)**2)/ry**2 + ((xx - cx)**2)/rx**2 <= 1.0
    green[ellipse] = np.clip(np.random.normal(0.12, 0.03, size=ellipse.sum()),0,1)
    nir[ellipse]   = np.clip(np.random.normal(0.35,0.05,size=ellipse.sum()),0,1)
    red[ellipse]   = np.clip(np.random.normal(0.10,0.03,size=ellipse.sum()),0,1)
    
    # Snow/glacier patch (upper-left)
    gl_mask = ((yy - int(h*0.25))**2 + (xx - int(w*0.25))**2) < (int(h*0.12))**2
    nir[gl_mask] = np.clip(nir[gl_mask]+0.15,0,1)
    green[gl_mask] = np.clip(green[gl_mask]+0.08,0,1)
    
    return green, red, nir, ellipse

def compute_ndwi(green, nir):
    return (green - nir)/(green + nir + 1e-8)

def water_mask_from_ndwi(ndwi, threshold=0.0):
    mask = ndimage.binary_opening(ndwi>threshold, structure=np.ones((3,3)))
    mask = ndimage.binary_closing(mask, structure=np.ones((7,7)))
    return mask

def derive_parameters(mask):
    """Generate realistic lake parameters from water mask"""
    pixel_area_m2 = 10*10
    water_pixels = mask.sum()
    area_km2 = water_pixels * pixel_area_m2 / 1e6
    min_a,max_a = RANGES["Lake_Area_km2"]
    area_km2_clipped = float(np.clip(area_km2,min_a,max_a))
    
    def sample(key): 
        a,b = RANGES[key]; 
        return float(np.random.uniform(a,b))
    
    area_frac = (area_km2_clipped - min_a)/(max(1e-6,max_a - min_a))
    
    volume = float(np.clip(RANGES["Lake_Volume_million_m3"][0] + area_frac*(RANGES["Lake_Volume_million_m3"][1]-RANGES["Lake_Volume_million_m3"][0])+np.random.normal(0,1.0), RANGES["Lake_Volume_million_m3"][0], RANGES["Lake_Volume_million_m3"][1]))
    depth = float(np.clip(RANGES["Lake_Depth_m"][0] + area_frac*(RANGES["Lake_Depth_m"][1]-RANGES["Lake_Depth_m"][0])+np.random.normal(0,2.0), RANGES["Lake_Depth_m"][0], RANGES["Lake_Depth_m"][1]))
    wl = float(np.random.uniform(*RANGES["Water_Level_m"]))
    
    params = {
        "Lake_Volume_million_m3": round(volume,2),
        "Lake_Area_km2": round(area_km2_clipped,3),
        "Water_Level_m": round(wl,2),
        "Lake_Depth_m": round(depth,2),
        "Water_Temperature_C": round(sample("Water_Temperature_C"),2),
        "Flow_Rate_m3s": round(sample("Flow_Rate_m3s"),2),
        "Glacier_Meltwater_%": round(sample("Glacier_Meltwater_%"),2),
        "Glacier_Size_km2": round(sample("Glacier_Size_km2"),2),
        "Glacier_Mass_Balance_mwe": round(sample("Glacier_Mass_Balance_mwe"),3),
        "Glacier_Ice_Thickness_m": round(sample("Glacier_Ice_Thickness_m"),2),
        "Precipitation_mm_per_year": round(sample("Precipitation_mm_per_year"),2),
        "Ambient_Temperature_C": round(sample("Ambient_Temperature_C"),2),
        "Wind_Speed_ms": round(sample("Wind_Speed_ms"),2),
        "Humidity_%": round(sample("Humidity_%"),1),
        "Seismic_Activity": np.random.choice(["Low","Moderate"]),
        "Cloud_Cover_%": round(sample("Cloud_Cover_%"),1),
        "Past_Flood_Events": int(np.random.choice([0,1,1,2],p=[0.6,0.25,0.1,0.05])),
        "Elevation_m": int(np.random.randint(*RANGES["Elevation_m"])),
        "Proximity_to_Fault_km": round(sample("Proximity_to_Fault_km"),2),
        "Debris_Flow_Presence": np.random.choice(["Yes","No"],p=[0.6,0.4]),
        "Glacial_Lake_Type": "Moraine-dammed"
    }
    
    risk = 0.0
    risk += (params["Lake_Volume_million_m3"]-RANGES["Lake_Volume_million_m3"][0])/(RANGES["Lake_Volume_million_m3"][1]-RANGES["Lake_Volume_million_m3"][0])*0.4
    risk += (params["Glacier_Meltwater_%"]-RANGES["Glacier_Meltwater_%"][0])/(RANGES["Glacier_Meltwater_%"][1]-RANGES["Glacier_Meltwater_%"][0])*0.2
    if params["Glacier_Mass_Balance_mwe"]<0: 
        risk+=min(0.2,-params["Glacier_Mass_Balance_mwe"]*0.1)
    if params["Debris_Flow_Presence"]=="Yes": 
        risk+=0.1
    if params["Proximity_to_Fault_km"]<8: 
        risk+=0.05
    risk = float(np.clip(risk,0.0,1.0))
    params["GLOF_Risk_Probability"] = round(risk,2)
    if risk>0.7: 
        params["GLOF_Occurrence"]="High Risk"
    elif risk>0.35: 
        params["GLOF_Occurrence"]="Moderate Risk"
    else: 
        params["GLOF_Occurrence"]="Low Risk"
    
    params["Latitude"] = LAKE_COORDS["Lhonak Lake"]["lat"]
    params["Longitude"] = LAKE_COORDS["Lhonak Lake"]["lon"]
    
    return params

def render_image(green, red, nir, mask, lat, lon):
    fig, axes = plt.subplots(1,3,figsize=(12,4))
    axes[0].imshow(green,cmap='Greens'); axes[0].set_title("Green band"); axes[0].axis('off')
    axes[1].imshow(nir,cmap='inferno'); axes[1].set_title("NIR band"); axes[1].axis('off')
    axes[2].imshow(mask,cmap='Blues'); axes[2].set_title("Water Mask"); axes[2].axis('off')
    plt.suptitle(f"Lhonak Lake | Lat:{lat} Lon:{lon} | Sentinel-2 | Google Earth Engine | {datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",fontsize=10,y=1.02)
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf,format='png',bbox_inches='tight',dpi=120)
    plt.close(fig)
    buf.seek(0)
    return buf

# -------------------- Flask Endpoints --------------------

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/lake")
def api_lake():
    # Serve latest persisted row if available, otherwise generate on the fly
    if CSV_FILE.exists():
        try:
            with CSV_FILE.open('r', encoding='utf-8') as f:
                reader = list(csv.DictReader(f))
                if reader:
                    last = reader[-1]
                    # Convert numeric strings back to numbers where sensible
                    for k,v in last.items():
                        if v is None:
                            continue
                        # leave strings for categorical fields
                        if k in ('Seismic_Activity','Debris_Flow_Presence','GLOF_Occurrence','Glacial_Lake_Type'):
                            continue
                        try:
                            # try int then float
                            if '.' in v:
                                last[k] = float(v)
                            else:
                                last[k] = int(v)
                        except Exception:
                            last[k] = v
                    return jsonify(last)
        except Exception as e:
            print('Error reading CSV:', e)
    # fallback: generate fresh
    # Use gee_module which has hourly caching so values are stable across frequent calls
    lat = LAKE_COORDS["Lhonak Lake"]["lat"]
    lon = LAKE_COORDS["Lhonak Lake"]["lon"]
    params = gee_module.get_lake_parameters(lat, lon)
    return jsonify(params)

@app.route("/api/image")
def api_image():
    # Use the cached image from gee_module so visual preview matches parameter set
    lat = LAKE_COORDS["Lhonak Lake"]["lat"]
    lon = LAKE_COORDS["Lhonak Lake"]["lon"]
    green, red, nir, mask = gee_module.get_cached_image(lat, lon)
    buf = render_image(green, red, nir, mask, lat, lon)
    return send_file(buf, mimetype='image/png')


@app.route('/api/last_fetch')
def api_last_fetch():
    """Return last fetch timestamp and schedule note."""
    global last_fetch_time
    return jsonify({
        'scheduled': 'daily',
        'last_fetch': last_fetch_time
    })


@app.route('/api/fetch_now', methods=['POST', 'GET'])
def api_fetch_now():
    """Trigger an immediate fetch from the fake GEE and append to CSV. Returns the new row."""
    global last_fetch_time
    try:
        lat = LAKE_COORDS['Lhonak Lake']['lat']
        lon = LAKE_COORDS['Lhonak Lake']['lon']
        params = gee_module.get_lake_parameters(lat, lon)
        last_fetch_time = params.get('fetch_time')
        write_csv_row(params)
        return jsonify({'status': 'ok', 'last_fetch': last_fetch_time, 'row': params})
    except Exception as e:
        return jsonify({'status': 'error', 'exception': str(e)}), 500


def write_csv_row(params):
    """Append a dict of params to CSV_FILE. Ensure header is written."""
    try:
        write_header = not CSV_FILE.exists()
        with CSV_FILE.open('a', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            if write_header:
                writer.writeheader()
            # select only known fields, fill missing with empty
            row = {k: params.get(k, '') for k in CSV_FIELDS}
            writer.writerow(row)
    except Exception as e:
        print('write_csv_row error:', e)


def scheduled_fetch_loop():
    """Background loop that fetches once immediately and then every 24 hours."""
    global last_fetch_time
    interval = int(os.environ.get('FETCH_INTERVAL_SEC', 24*3600))
    while True:
        try:
            lat = LAKE_COORDS['Lhonak Lake']['lat']
            lon = LAKE_COORDS['Lhonak Lake']['lon']
            params = gee_module.get_lake_parameters(lat, lon)
            last_fetch_time = params.get('fetch_time')
            write_csv_row(params)
            print('Scheduled fetch completed at', last_fetch_time)
        except Exception as e:
            print('Scheduled fetch error:', e)
        # sleep for configured interval
        time.sleep(interval)


# Start background scheduled fetch thread
threading.Thread(target=scheduled_fetch_loop, daemon=True).start()

if __name__ == "__main__":
    # pip install flask numpy matplotlib scipy
    app.run(host='0.0.0.0', port=3000, debug=True)
