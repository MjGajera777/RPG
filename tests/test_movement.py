import pytest

from rpg.player import Player
from rpg.settings import MAPS_DIR, WALK_SPEED
from rpg.tilemap import TileMap

LEGEND = {"G": "grass", "W": "water", "T": "tree"}
STEP = 0.25                      # 0.25 s at 4.5 tiles/s = 1.125 tiles


def small_map(*rows, spawn=(0, 0)):
    return TileMap("test", LEGEND, list(rows), spawn)


def test_real_map_loads_and_spawn_is_walkable():
    world = TileMap.load(MAPS_DIR / "starting_town.json")
    assert world.is_walkable(*world.spawn)
    assert world.width == 32 and world.height == 24


def test_one_step_moves_one_tile():
    world = small_map("GGG", "GGG")
    p = Player(0, 0)
    p.update(STEP, "right", False, world)
    assert (p.tile_x, p.tile_y) == (1, 0)      # one whole tile done...
    assert p.moving                            # ...and already into the next
    assert p.progress == pytest.approx(0.125)


def test_holding_a_key_keeps_walking_smoothly():
    world = small_map("GGGGGGGGGG")
    p = Player(0, 0)
    for _ in range(60):               # one second at 60 fps
        p.update(1 / 60, "right", False, world)
    assert p.tile_x == int(WALK_SPEED)           # 4 tiles done...
    assert p.moving                              # ...and half way into the 5th


def test_blocked_by_water_but_still_turns():
    world = small_map("GWG")
    p = Player(0, 0)
    p.update(STEP, "right", False, world)
    assert (p.tile_x, p.tile_y) == (0, 0)
    assert p.facing == "right"
    assert not p.moving


def test_cannot_leave_the_map():
    world = small_map("GG")
    p = Player(0, 0)
    p.update(1.0, "left", False, world)
    p.update(1.0, "up", False, world)
    assert (p.tile_x, p.tile_y) == (0, 0)


def test_finishes_the_current_step_then_stops_when_key_released():
    world = small_map("GGGGGG")
    p = Player(0, 0)
    p.update(STEP * 2, "right", False, world)   # 2 tiles done, 0.25 into 3rd
    assert p.tile_x == 2 and p.moving
    p.update(1.0, None, False, world)           # key released
    assert p.tile_x == 3 and not p.moving       # never stops between tiles


def test_running_is_faster():
    world = small_map("GGGGGGGGGGGG")
    walker, runner = Player(0, 0), Player(0, 0)
    walker.update(1.0, "right", False, world)
    runner.update(1.0, "right", True, world)
    assert runner.tile_x > walker.tile_x


def test_bad_maps_are_rejected():
    with pytest.raises(ValueError):
        small_map("GG", "GGG")                       # uneven rows
    with pytest.raises(ValueError):
        TileMap("t", LEGEND, ["GX"], (0, 0))         # unknown tile
    with pytest.raises(ValueError):
        TileMap("t", LEGEND, ["WG"], (0, 0))         # spawn on water
