"""A tile map: a grid of named tiles loaded from a JSON file.

This file has no drawing code and does not need pygame, so the rules for
walking can be tested without opening a window.
"""
from __future__ import annotations

import json
from pathlib import Path

# Tiles the player cannot walk onto.
SOLID_TILES = {"water", "tree", "wall", "window", "roof", "dummy", "monster"}


class TileMap:
    def __init__(self, name: str, legend: dict[str, str], rows: list[str],
                 spawn: tuple[int, int]):
        if not rows:
            raise ValueError("Map has no rows")
        width = len(rows[0])
        for y, row in enumerate(rows):
            if len(row) != width:
                raise ValueError(
                    f"Row {y} has {len(row)} tiles but row 0 has {width}")
            for x, ch in enumerate(row):
                if ch not in legend:
                    raise ValueError(
                        f"Unknown tile character {ch!r} at x={x}, y={y}")

        self.name = name
        self.legend = legend
        self.width = width
        self.height = len(rows)
        self.grid = [[legend[ch] for ch in row] for row in rows]
        self.spawn = (int(spawn[0]), int(spawn[1]))

        if not self.is_walkable(*self.spawn):
            raise ValueError(f"Spawn point {self.spawn} is not walkable")

    @classmethod
    def load(cls, path: str | Path) -> "TileMap":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["name"], data["legend"], data["rows"], data["spawn"])

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def tile_at(self, x: int, y: int) -> str | None:
        return self.grid[y][x] if self.in_bounds(x, y) else None

    def is_walkable(self, x: int, y: int) -> bool:
        tile = self.tile_at(x, y)
        return tile is not None and tile not in SOLID_TILES
