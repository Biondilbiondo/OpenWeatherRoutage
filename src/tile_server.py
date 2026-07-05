""" This is the web server that provides tiles generated 
from weather data and forecast to the frontend"""

import threading
import logging
from flask import Flask, Response, abort
import io
import numpy as np
from scipy.interpolate import RegularGridInterpolator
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
        self.app.add_url_rule("/ecmwf_msl/<int:z>/<int:x>/<int:y>.png", 
                              view_func=self.grib_colormap_tile)

    def colormap_tile(self, z, x, y):
        #try:
        print("ColormapTile")
        png_bytes = ColormapTileRenderer().render_png(x, y, z)
        #except Exception:
        #    abort(500)
        return Response(png_bytes, mimetype="image/png")
    
    def grib_colormap_tile(self, z, x, y):
        if not hasattr(self, 'gribrender'):
            self.gribrender = GribTileRenderer('test.grib2', 'msl')
        png_bytes = self.gribrender.render_png(x, y, z)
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
    
import xarray as xr

class GribTileRenderer:

    def __init__(
        self,
        grib_path,
        field,
        cmap_name="turbo",
        vmin=None,
        vmax=None,
        alpha=0.7,
        method="linear",
    ):
        from ecmwf.opendata import Client
        import tempfile

        self.logger = logging.getLogger()
        
        self.logger.debug("Retriving forecast from ECMWF")
    
        ecmwf_client = Client(source="ecmwf")
        ecmwf_client.retrieve(
             time=0,
             type="fc",
             step=24,
             param=[field],
             target=grib_path,
        )
        self.logger.debug("Forecast retrived from ECMWF")

        lats, lons, values = self._load_field(grib_path, field)
        self._build_interpolator(lats, lons, values, method)

        # auto-range if not specified
        self.vmin = float(vmin) if vmin is not None else float(np.nanmin(values))
        self.vmax = float(vmax) if vmax is not None else float(np.nanmax(values))

        # precompute 256-entry RGBA LUT
        cmap = plt.get_cmap(cmap_name, 256)
        lut = (cmap(np.linspace(0, 1, 256)) * 255).astype(np.uint8)
        lut[:, 3] = int(255 * alpha)
        self._lut = lut

    # ------------------------------------------------------------------
    # public interface
    # ------------------------------------------------------------------

    def render_png(self, x, y, zoom, size=TILE_SIZE):
        """Return PNG bytes for tile (x, y, zoom) as a 256x256 RGBA image."""
        lat, lon = self._tile_pixel_coords(x, y, zoom, size)
        values = self._sample(lat, lon)
        rgba = self._apply_lut(values)
        return self._encode_png(rgba)

    # ------------------------------------------------------------------
    # internal helpers
    # ------------------------------------------------------------------

    def _load_field(self, grib_path, field):
        """
        Open a GRIB file with cfgrib and return (lats, lons, values) as
        1-D / 2-D numpy arrays suitable for RegularGridInterpolator.

        cfgrib maps GRIB records onto xarray DataArrays with named
        dimensions (latitude, longitude), so we don't need to worry about
        the raw GRIB grid type here - it works for regular lat/lon grids
        (most global model output: ECMWF, GFS, ICON).  For reduced
        Gaussian or other unstructured grids the interpolation step below
        would need replacing with scipy.interpolate.griddata, but that's
        a separate concern.
        """
        ds = xr.open_dataset(grib_path,
                             engine='cfgrib',
                             backend_kwargs={'read_keys': [field]})

        # grab the first (and expected only) data variable
        var_name = list(ds.data_vars)[0]
        da = ds[var_name]

        lats = da.latitude.values   # shape (nlat,), may be descending (N→S)
        lons = da.longitude.values  # shape (nlon,), may be 0→360

        # RegularGridInterpolator requires strictly ascending axes
        if lats[0] > lats[-1]:
            lats = lats[::-1]
            da = da.values[::-1, :]   # flip the data to match
        else:
            da = da.values

        # normalise longitudes to -180..180 if the field uses 0..360
        if lons.max() > 180.0:
            lons = np.where(lons > 180.0, lons - 360.0, lons)
            sort_idx = np.argsort(lons)
            lons = lons[sort_idx]
            da = da[:, sort_idx]

        return lats, lons, da

    def _build_interpolator(self, lats, lons, values, method):
        """
        Build a RegularGridInterpolator over (lat, lon).

        bounds_error=False + fill_value=nan means tiles that fall outside
        the GRIB domain (e.g. a regional model) get NaN pixels rendered
        as fully transparent rather than raising an exception.
        """
        self._interp = RegularGridInterpolator(
            (lats, lons),
            values,
            method=method,
            bounds_error=False,
            fill_value=np.nan,
        )

    @staticmethod
    def _tile_pixel_coords(x, y, zoom, size):
        """
        Return (lat, lon) arrays of shape (size, size) for the given tile.
        Each value is the geographic coordinate of the centre of that pixel.
        Web Mercator, same math as ColormapTileRenderer._sample_field.
        """
        px, py = np.meshgrid(np.arange(size), np.arange(size))
        xt = x + (px + 0.5) / size
        yt = y + (py + 0.5) / size

        n = 2.0 ** zoom
        lon = xt / n * 360.0 - 180.0
        lat_rad = np.arctan(np.sinh(np.pi * (1.0 - 2.0 * yt / n)))
        lat = np.degrees(lat_rad)
        return lat, lon

    def _sample(self, lat, lon):
        """
        Sample the interpolator at pixel lat/lon.
        Returns a (size, size) float array; out-of-domain pixels are NaN.
        """
        pts = np.stack([lat.ravel(), lon.ravel()], axis=-1)
        return self._interp(pts).reshape(lat.shape)

    def _apply_lut(self, values):
        """
        Map float values through vmin/vmax normalisation to the RGBA LUT.
        NaN pixels (out of domain or missing data) are rendered fully
        transparent regardless of the LUT alpha setting.
        """
        nan_mask = np.isnan(values)
        normalized = np.clip((values - self.vmin) / (self.vmax - self.vmin), 0.0, 1.0)
        idx = (normalized * 255).astype(np.uint8)
        rgba = self._lut[idx].copy()
        rgba[nan_mask] = 0   # fully transparent for missing data
        return rgba

    @staticmethod
    def _encode_png(rgba):
        buf = io.BytesIO()
        Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
        return buf.getvalue()