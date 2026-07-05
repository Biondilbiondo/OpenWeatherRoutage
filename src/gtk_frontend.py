import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Shumate", "1.0")
from gi.repository import Gtk, Shumate
from tile_server import TilesServer

import logging
logging.basicConfig(encoding='utf-8', level=logging.DEBUG)

class MapApp(Gtk.Application):
    def __init__(self, tile_address=None, tile_port=80):
        super().__init__(application_id="org.example.shumatecolormap")
        self.logger = logging.getLogger(name="GtkMapApp")
        self.tile_address = tile_address
        self.tile_port = tile_port

    def do_activate(self):
        win = Gtk.ApplicationWindow(application=self)
        win.set_default_size(800, 600)
        win.set_title("GTK4 + libshumate + colormap overlay (local tile server)")

        Shumate.set_user_agent("gtk-shumate-colormap-demo/0.1 (you@example.com)")

        base_source = Shumate.RasterRenderer.new_from_url(
            "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        )
        base_source.set_property("id", "osm")
        base_source.set_property("name", "OpenStreetMap")
        base_source.set_property("license", "© OpenStreetMap contributors")
        base_source.set_property("license-uri", "https://www.openstreetmap.org/copyright")
        base_source.set_property("min-zoom-level", 0)
        base_source.set_property("max-zoom-level", 19)

        simple_map = Shumate.SimpleMap()
        simple_map.set_map_source(base_source)

        viewport = simple_map.get_viewport()
        viewport.set_zoom_level(6)
        map_widget = simple_map.get_map()
        map_widget.center_on(0.0, 0.0)

        if self.tile_address is not None:
            self.logger.info(f"Adding tile server {self.tile_address}:{self.tile_port}")
            overlay_source = Shumate.RasterRenderer.new_from_url(
                f"{self.tile_address}:{self.tile_port}/colormap/{{z}}/{{x}}/{{y}}.png"
            )
            overlay_source.set_property("id", "colormap-demo")
            overlay_source.set_property("name", "Example colormap layer")
            overlay_source.set_property("min-zoom-level", 0)
            overlay_source.set_property("max-zoom-level", 19)

            overlay_layer = Shumate.MapLayer.new(overlay_source, viewport)
            simple_map.add_overlay_layer(overlay_layer)
        else:
            self.logger.info(f"No tile server found.")

        win.set_child(simple_map)
        win.present()


if __name__ == "__main__":
    logger = logging.getLogger()
    my_tiles_server = TilesServer()
    my_tiles_server.run()
    logger.info(f"local tile server on 127.0.0.1:{my_tiles_server.port}")
    MapApp(tile_address=my_tiles_server.address,
           tile_port=my_tiles_server.port).run()
