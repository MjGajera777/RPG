"""A camera that follows the player and stays inside the map."""
from __future__ import annotations

from .settings import TILE_SIZE, VIEW_H, VIEW_W


class Camera:
    def __init__(self):
        self.x = 0.0
        self.y = 0.0

    @staticmethod
    def _axis(centre: float, view: int, world: int) -> float:
        if world <= view:                       # small map: keep it centred
            return (world - view) / 2
        return min(max(centre - view / 2, 0), world - view)

    def follow(self, tile_x: float, tile_y: float,
               map_w_tiles: int, map_h_tiles: int) -> None:
        centre_x = (tile_x + 0.5) * TILE_SIZE
        centre_y = (tile_y + 0.5) * TILE_SIZE
        self.x = self._axis(centre_x, VIEW_W, map_w_tiles * TILE_SIZE)
        self.y = self._axis(centre_y, VIEW_H, map_h_tiles * TILE_SIZE)
