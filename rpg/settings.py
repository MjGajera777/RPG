"""Global settings. Change numbers here to tune the feel of the game."""
from pathlib import Path

TITLE = "Untitled RPG"

# Tiles and window ------------------------------------------------------------
TILE_SIZE = 32
VIEW_TILES_X = 20            # how many tiles are visible across
VIEW_TILES_Y = 15            # how many tiles are visible down
VIEW_W = VIEW_TILES_X * TILE_SIZE
VIEW_H = VIEW_TILES_Y * TILE_SIZE
FPS = 60

# Walking ---------------------------------------------------------------------
WALK_SPEED = 4.5             # tiles per second
RUN_MULTIPLIER = 1.8         # hold Shift to run

# Battle board (flat 10x10 by default, adjustable for testing) ---------------
BATTLE_BOARD_W = 10
BATTLE_BOARD_H = 10

# Paths -----------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MAPS_DIR = DATA_DIR / "maps"
