import numpy as np
from scipy import ndimage
import time

def fetch_image(lat, lon, shape=(512,512)):
    """
    Simulate fetching satellite imagery for a lake.
    Returns (green, red, nir, water_mask)
    """
    time.sleep(0.5)  # simulate network delay

    h, w = shape
    # Base terrain
    base = np.clip(np.random.normal(0.45, 0.12, size=shape), 0, 1)
    green = base.copy()
    red = np.clip(base * np.random.uniform(0.9, 1.1) + np.random.normal(0,0.03,shape), 0, 1)
    nir = np.clip(base * np.random.uniform(0.8, 1.3) + np.random.normal(0,0.03,shape), 0, 1)

    # Lake ellipse in center
    yy, xx = np.ogrid[:h, :w]
    cy, cx = h//2, w//2
    ry, rx = int(h*0.22), int(w*0.28)
    lake_mask = ((yy - cy)**2)/ry**2 + ((xx - cx)**2)/rx**2 <= 1.0
    green[lake_mask] = np.clip(np.random.normal(0.12, 0.03, size=lake_mask.sum()), 0, 1)
    nir[lake_mask] = np.clip(np.random.normal(0.35,0.05, size=lake_mask.sum()), 0, 1)
    red[lake_mask] = np.clip(np.random.normal(0.10,0.03, size=lake_mask.sum()), 0, 1)

    # Glacier patch (upper-left)
    gl_mask = ((yy - int(h*0.25))**2 + (xx - int(w*0.25))**2) < (int(h*0.12))**2
    nir[gl_mask] = np.clip(nir[gl_mask] + 0.15,0,1)
    green[gl_mask] = np.clip(green[gl_mask] + 0.08,0,1)

    # NDWI water mask
    ndwi = (green - nir) / (green + nir + 1e-8)
    water_mask = ndimage.binary_opening(ndwi>0, structure=np.ones((3,3)))
    water_mask = ndimage.binary_closing(water_mask, structure=np.ones((7,7)))

    return green, red, nir, water_mask
