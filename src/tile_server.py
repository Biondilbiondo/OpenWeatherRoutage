""" This is the web server that provides tiles generated 
from weather data and forecast to the frontend"""

import threading
from flask import Flask, Response, abort
import io
import numpy as np
import matplotlib.pyplot as plt
from PIL import Image
TILE_SIZE = 256

class TilesServer():
    def __init__(self, address='127.0.0.1', port=0):
        self.address = address
        self.port = port
        self.app = Flask("TileServer")
        self.app.add_url_rule("/colormap/<int:z>/<int:x>/<int:y>.png", 
                              view_func=self.colormap_tile)

    def colormap_tile(self, z, x, y):
        #try:
        png_bytes = ColormapTileRenderer().render_png(x, y, z)
        #except Exception:
        #    abort(500)
        return Response(png_bytes, mimetype="image/png")

    def run(self):
        from werkzeug.serving import make_server

        server = make_server(self.address, self.port, self.app, threaded=True)
        self.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return
    

class ColormapTileRenderer:
    def __init__(self, cmap_name="turbo", vmin=-1.0, vmax=1.0, alpha=0.6):
        self.vmin, self.vmax = vmin, vmax
        cmap = plt.get_cmap(cmap_name, 256)
        lut = (cmap(np.linspace(0, 1, 256)) * 255).astype(np.uint8)
        lut[:, 3] = int(255 * alpha)
        self._lut = lut

    def _sample_field(self, lat, lon):
        """Synthetic example data - replace with your real field lookup."""
        return np.sin(np.radians(lon) * 3) * np.cos(np.radians(lat) * 3)

    def render_png(self, x, y, zoom, size=TILE_SIZE):
        px, py = np.meshgrid(np.arange(size), np.arange(size))
        xt = x + (px + 0.5) / size
        yt = y + (py + 0.5) / size

        n = 2.0 ** zoom
        lon = xt / n * 360.0 - 180.0
        lat_rad = np.arctan(np.sinh(np.pi * (1 - 2 * yt / n)))
        lat = np.degrees(lat_rad)

        val = self._sample_field(lat, lon)
        normalized = np.clip((val - self.vmin) / (self.vmax - self.vmin), 0, 1)
        idx = (normalized * 255).astype(np.uint8)
        rgba = self._lut[idx]

        buf = io.BytesIO()
        Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
        return buf.getvalue()