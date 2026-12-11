"""The player: grid-based walking with smooth movement between tiles.

Like Pokemon, the player always stands exactly on a tile. Moving takes a short
time while the sprite slides to the next tile. If a direction is still held
when a step finishes, the next step starts immediately with no stutter.
"""
from __future__ import annotations

from .settings import RUN_MULTIPLIER, WALK_SPEED
from .status import CharacterSheet
from .tilemap import TileMap

DIRECTIONS = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}


class Player:
    def __init__(self, tile_x: int, tile_y: int, facing: str = "down",
                 status: CharacterSheet | None = None):
        self.tile_x = tile_x
        self.tile_y = tile_y
        self.facing = facing
        self.moving = False
        self.progress = 0.0          # 0..1 through the current step
        self.step_foot = 0           # alternates 0/1 so legs swap each tile
        self._target = (tile_x, tile_y)
        self.status = status or CharacterSheet.create_default()

    def update(self, dt: float, wanted: str | None, running: bool,
               world: TileMap) -> None:
        """Advance by dt seconds. `wanted` is the held direction or None."""
        speed = WALK_SPEED * (RUN_MULTIPLIER if running else 1.0)
        budget = speed * dt          # tiles we may travel this frame

        while True:
            if not self.moving:
                if wanted is None:
                    break
                self.facing = wanted     # always turn, even if blocked
                dx, dy = DIRECTIONS[wanted]
                nx, ny = self.tile_x + dx, self.tile_y + dy
                if not world.is_walkable(nx, ny):
                    break                # bumped into something
                self.moving = True
                self.progress = 0.0
                self._target = (nx, ny)

            need = 1.0 - self.progress
            if budget >= need:
                # Step finished this frame; carry leftover into the next step.
                budget -= need
                self.tile_x, self.tile_y = self._target
                self.moving = False
                self.progress = 0.0
                self.step_foot ^= 1
                if budget <= 1e-9:
                    break
            else:
                self.progress += budget
                break

    def draw_position(self) -> tuple[float, float]:
        """Position in tile units, including the slide towards the target."""
        if not self.moving:
            return float(self.tile_x), float(self.tile_y)
        dx, dy = DIRECTIONS[self.facing]
        return (self.tile_x + dx * self.progress,
                self.tile_y + dy * self.progress)

    def facing_tile(self) -> tuple[int, int]:
        """Return the coordinates of the tile directly in front of the player."""
        dx, dy = DIRECTIONS[self.facing]
        return self.tile_x + dx, self.tile_y + dy

    def sprite_frame(self) -> int:
        """0 = standing, 1 or 2 = the two walking poses."""
        if not self.moving:
            return 0
        return 1 + (int(self.progress >= 0.5) ^ self.step_foot)
