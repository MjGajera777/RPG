"""Drawing helpers: vibrant 2.5D overworld, depth-sorted props, player and HUD."""
from __future__ import annotations

import math

import pygame

from .camera import Camera
from .player import Player
from .settings import TILE_SIZE, VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .tilemap import TileMap
from .tiles import INK, SHADOW_COL, TileSet

T = TILE_SIZE
BUILDING_TILES = {"wall", "window", "roof", "door"}
GROUND_GRASS_TILES = {"grass", "flowers", "tree", "dummy", "monster"}

# Cached soft radial glow surface for warm windows & lanterns
_GLOW_CACHE: dict[tuple[int, tuple[int, int, int]], pygame.Surface] = {}


def _get_glow(radius: int, color: tuple[int, int, int]) -> pygame.Surface:
    key = (radius, color)
    surf = _GLOW_CACHE.get(key)
    if surf is None:
        size = radius * 2
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        for r in range(radius, 0, -3):
            alpha = int(42 * (1.0 - r / radius) ** 1.7)
            pygame.draw.circle(surf, (*color, alpha), (radius, radius), r)
        _GLOW_CACHE[key] = surf
    return surf


def _draw_path_borders(
    surface: pygame.Surface,
    world: TileMap,
    x: int,
    y: int,
    sx: int,
    sy: int,
) -> None:
    """Add crisp 3D recessed curbs where sandstone paths meet grass."""
    n = world.tile_at(x, y - 1)
    s = world.tile_at(x, y + 1)
    w = world.tile_at(x - 1, y)
    e = world.tile_at(x + 1, y)

    edge_dark = (146, 108, 66)
    grass_lip = (58, 134, 56)
    grass_hi = (122, 206, 94)

    if n in GROUND_GRASS_TILES:
        # Overhanging grass lip + subtle recessed drop shadow on path
        pygame.draw.rect(surface, grass_lip, (sx, sy, T, 3))
        pygame.draw.rect(surface, edge_dark, (sx, sy + 3, T, 2))
        pygame.draw.line(surface, grass_hi, (sx, sy), (sx + T - 1, sy), 1)
    if s in GROUND_GRASS_TILES:
        pygame.draw.rect(surface, (186, 148, 96), (sx, sy + T - 3, T, 2))
        pygame.draw.line(surface, grass_lip, (sx, sy + T - 1), (sx + T - 1, sy + T - 1), 1)
    if w in GROUND_GRASS_TILES:
        pygame.draw.rect(surface, grass_lip, (sx, sy, 2, T))
        pygame.draw.line(surface, edge_dark, (sx + 2, sy), (sx + 2, sy + T - 1), 1)
    if e in GROUND_GRASS_TILES:
        pygame.draw.line(surface, edge_dark, (sx + T - 3, sy), (sx + T - 3, sy + T - 1), 1)
        pygame.draw.rect(surface, grass_lip, (sx + T - 2, sy, 2, T))


def _draw_water_banks(
    surface: pygame.Surface,
    world: TileMap,
    x: int,
    y: int,
    sx: int,
    sy: int,
    t: float,
) -> None:
    """Draw blocky-3D grassy cliff banks and animated shoreline foam on pond edges."""
    n = world.tile_at(x, y - 1)
    s = world.tile_at(x, y + 1)
    w = world.tile_at(x - 1, y)
    e = world.tile_at(x + 1, y)

    # Deeper warm-brown layered rock cliff banks dropping into turquoise water
    foam_shift = 1 if int(t * 2.5 + x + y) % 2 == 0 else 0
    foam_col = (224, 250, 255)
    deep_edge = (24, 128, 152)
    bank_earth = (156, 108, 66)
    bank_mid = (126, 84, 48)
    bank_earth_dark = (92, 60, 36)
    grass_edge = (76, 174, 72)
    grass_hi = (146, 224, 104)

    if n is not None and n != "water":
        # Thick tiered warm-brown cliff wall + overhanging lush grass rim + shoreline foam
        pygame.draw.rect(surface, grass_hi, (sx, sy, T, 2))
        pygame.draw.rect(surface, grass_edge, (sx, sy + 2, T, 3))
        pygame.draw.rect(surface, bank_earth, (sx, sy + 5, T, 4))
        pygame.draw.rect(surface, bank_mid, (sx, sy + 9, T, 3))
        pygame.draw.rect(surface, bank_earth_dark, (sx, sy + 12, T, 2))
        # Subtle vertical cliff striations
        for rx in (sx + 6, sx + 16, sx + 25):
            pygame.draw.line(surface, bank_earth_dark, (rx, sy + 5), (rx, sy + 13), 1)
        pygame.draw.line(surface, deep_edge, (sx, sy + 14), (sx + T - 1, sy + 14), 2)
        pygame.draw.line(surface, foam_col, (sx + 2, sy + 15 + foam_shift), (sx + T - 3, sy + 15 + foam_shift), 1)
    if s is not None and s != "water":
        pygame.draw.line(surface, deep_edge, (sx, sy + T - 4), (sx + T - 1, sy + T - 4), 2)
        pygame.draw.line(surface, foam_col, (sx + 2, sy + T - 5 - foam_shift), (sx + T - 3, sy + T - 5 - foam_shift), 1)
        pygame.draw.rect(surface, grass_edge, (sx, sy + T - 2, T, 2))
    if w is not None and w != "water":
        pygame.draw.rect(surface, bank_earth, (sx, sy, 3, T))
        pygame.draw.line(surface, deep_edge, (sx + 3, sy), (sx + 3, sy + T - 1), 2)
        pygame.draw.line(surface, foam_col, (sx + 5 + foam_shift, sy + 2), (sx + 5 + foam_shift, sy + T - 3), 1)
    if e is not None and e != "water":
        pygame.draw.rect(surface, bank_earth, (sx + T - 3, sy, 3, T))
        pygame.draw.line(surface, deep_edge, (sx + T - 4, sy), (sx + T - 4, sy + T - 1), 2)
        pygame.draw.line(surface, foam_col, (sx + T - 6 - foam_shift, sy + 2), (sx + T - 6 - foam_shift, sy + T - 3), 1)


def _draw_building_tile_overlay(
    surface: pygame.Surface,
    world: TileMap,
    tile: str,
    x: int,
    y: int,
    sx: int,
    sy: int,
    t: float,
) -> None:
    """Add neighbor-aware 3D eaves, timber corner beams, outlines, and chimney."""
    n = world.tile_at(x, y - 1)
    s = world.tile_at(x, y + 1)
    w = world.tile_at(x - 1, y)
    e = world.tile_at(x + 1, y)

    if tile == "roof":
        # Thick sunlit terracotta ridge along top edge
        if n != "roof":
            pygame.draw.rect(surface, INK, (sx, sy, T, 2))
            pygame.draw.rect(surface, (238, 134, 98), (sx, sy + 2, T, 3))
        # Thick 3D beveled wooden fascia/eave overhang along bottom edge
        if s != "roof":
            pygame.draw.rect(surface, INK, (sx, sy + T - 6, T, 6))
            pygame.draw.rect(surface, (116, 70, 42), (sx, sy + T - 5, T, 4))
            pygame.draw.line(surface, (166, 108, 66), (sx, sy + T - 5), (sx + T - 1, sy + T - 5), 1)
        # Left / right roof edges
        if w != "roof":
            pygame.draw.rect(surface, INK, (sx, sy, 2, T))
            pygame.draw.line(surface, (234, 126, 94), (sx + 2, sy + 2), (sx + 2, sy + T - 6), 2)
        if e != "roof":
            pygame.draw.rect(surface, INK, (sx + T - 2, sy, 2, T))
            pygame.draw.line(surface, (112, 34, 30), (sx + T - 4, sy + 2), (sx + T - 4, sy + T - 6), 2)
        # Chunky 3D stone chimney on top-right roof corner of each cottage
        if n != "roof" and e != "roof":
            cx, cy = sx + 8, sy - 10
            pygame.draw.rect(surface, INK, (cx, cy, 14, 18), border_radius=2)
            pygame.draw.rect(surface, (132, 134, 150), (cx + 1, cy + 1, 12, 16), border_radius=1)
            pygame.draw.rect(surface, (176, 178, 192), (cx + 1, cy + 1, 7, 15))
            pygame.draw.rect(surface, INK, (cx - 2, cy - 2, 18, 5), border_radius=1)
            pygame.draw.rect(surface, (164, 166, 180), (cx - 1, cy - 1, 16, 3))
            # Gentle animated chimney smoke puff
            puff_y = cy - 6 - int((t * 10 + x) % 14)
            puff_x = cx + 7 + int(math.sin(t * 1.8 + x) * 3)
            puff_r = 3 + int(((cy - 6) - puff_y) / 5)
            smoke = pygame.Surface((puff_r * 2 + 2, puff_r * 2 + 2), pygame.SRCALPHA)
            alpha = max(0, 120 - (cy - 6 - puff_y) * 8)
            pygame.draw.circle(smoke, (240, 244, 250, alpha), (puff_r + 1, puff_r + 1), puff_r)
            surface.blit(smoke, (puff_x - puff_r - 1, puff_y - puff_r - 1))

    elif tile in ("wall", "window", "door"):
        # Soft overhang shadow cast from the roof directly onto the wall top
        if n == "roof":
            shade = pygame.Surface((T, 6), pygame.SRCALPHA)
            shade.fill((28, 22, 36, 95))
            surface.blit(shade, (sx, sy))
        # Dark-oak vertical corner beams & stone corner quoins on left/right house edges
        if w not in ("wall", "window", "door"):
            pygame.draw.rect(surface, INK, (sx, sy, 5, T))
            pygame.draw.rect(surface, (112, 74, 46), (sx + 1, sy, 3, 22))
            pygame.draw.rect(surface, (158, 162, 178), (sx + 1, sy + 23, 3, 8))
        if e not in ("wall", "window", "door"):
            pygame.draw.rect(surface, INK, (sx + T - 5, sy, 5, T))
            pygame.draw.rect(surface, (92, 58, 36), (sx + T - 4, sy, 3, 22))
            pygame.draw.rect(surface, (132, 136, 152), (sx + T - 4, sy + 23, 3, 8))
        # Bottom foundation ink line
        if s not in ("wall", "window", "door"):
            pygame.draw.line(surface, INK, (sx, sy + T - 1), (sx + T - 1, sy + T - 1), 2)


def _draw_door_lantern(surface: pygame.Surface, sx: int, sy: int, t: float) -> None:
    """Draw a tiny glowing wooden lantern mounted beside a cottage door."""
    lx, ly = sx + 2, sy + 14
    pygame.draw.rect(surface, INK, (lx - 1, ly - 1, 6, 8), border_radius=1)
    pygame.draw.rect(surface, (255, 224, 128), (lx, ly, 4, 5))
    pulse = 1.0 + 0.08 * math.sin(t * 3.5 + sx)
    glow = _get_glow(int(26 * pulse), (255, 206, 108))
    surface.blit(glow, (lx + 2 - glow.get_width() // 2, ly + 2 - glow.get_height() // 2))


def _draw_swaying_grass_tuft(surface: pygame.Surface, sx: int, sy: int, x: int, y: int, t: float) -> None:
    """Subtle swaying tall wild-grass patch for encounter atmosphere."""
    sway = math.sin(t * 2.1 + x * 0.9 + y * 0.6) * 2.0
    for off_x, h in ((-7, 8), (-2, 10), (3, 9), (8, 7)):
        bx = sx + 16 + off_x
        by = sy + 24
        pygame.draw.line(surface, (42, 118, 52), (bx, by), (int(bx + sway), by - h), 2)
        pygame.draw.line(surface, (132, 218, 96), (bx, by - 2), (int(bx + sway * 1.1), by - h), 1)


def _draw_signpost(surface: pygame.Surface, sx: int, sy: int) -> None:
    """Small storybook wooden directional signpost near the town crossroads."""
    pygame.draw.ellipse(surface, (22, 36, 48, 72), (sx + 8, sy + 24, 16, 6))
    pygame.draw.rect(surface, INK, (sx + 13, sy + 8, 6, 19), border_radius=1)
    pygame.draw.rect(surface, (134, 88, 50), (sx + 14, sy + 9, 4, 17))
    pts = [(sx + 5, sy + 10), (sx + 25, sy + 10), (sx + 29, sy + 14), (sx + 25, sy + 18), (sx + 5, sy + 18)]
    pygame.draw.polygon(surface, INK, [(p[0], p[1] + 1) for p in pts])
    pygame.draw.polygon(surface, (176, 124, 72), pts)
    pygame.draw.line(surface, (224, 176, 112), (sx + 7, sy + 12), (sx + 24, sy + 12), 1)


def _draw_wooden_fence(surface: pygame.Surface, sx: int, sy: int) -> None:
    """Low rustic storybook wooden fence segment."""
    pygame.draw.rect(surface, INK, (sx + 1, sy + 14, 30, 5), border_radius=1)
    pygame.draw.rect(surface, (162, 112, 66), (sx + 2, sy + 15, 28, 3))
    for px in (sx + 4, sx + 22):
        pygame.draw.rect(surface, INK, (px, sy + 10, 6, 14), border_radius=1)
        pygame.draw.rect(surface, (138, 92, 52), (px + 1, sy + 11, 4, 12))
        pygame.draw.line(surface, (206, 156, 98), (px + 1, sy + 11), (px + 4, sy + 11), 1)


def _draw_ambient_particles(surface: pygame.Surface, cam_x: int, cam_y: int, t: float) -> None:
    """Warm diagonal sunbeams, faint drifting cloud shadows, and floating pollen/petals."""
    for i in range(3):
        cw, ch = 220 + i * 45, 92 + i * 18
        cx = int((i * 270 + t * (10 + i * 3) - cam_x * 0.25) % (VIEW_W + cw)) - cw
        cy = int((i * 150 + 40 - cam_y * 0.18) % (VIEW_H + ch)) - ch // 2
        cloud_sh = pygame.Surface((cw, ch), pygame.SRCALPHA)
        pygame.draw.ellipse(cloud_sh, (18, 38, 52, 24), (0, 0, cw, ch))
        surface.blit(cloud_sh, (cx, cy))

    rays = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
    for rx in (-60, 140, 340):
        pts = [(rx, 0), (rx + 96, 0), (rx + 290, VIEW_H), (rx + 180, VIEW_H)]
        pygame.draw.polygon(rays, (255, 244, 198, 12), pts)
    surface.blit(rays, (0, 0))

    for i in range(18):
        px = int((i * 97 + t * (10 + (i % 5) * 3) - cam_x * 0.6) % (VIEW_W + 40)) - 20
        py = int((i * 61 + math.sin(t * 0.9 + i) * 14 + t * 5 - cam_y * 0.4) % (VIEW_H + 40)) - 20
        if i % 3 == 0:
            pygame.draw.ellipse(surface, (255, 212, 226), (px, py, 4, 2))
        else:
            mote = pygame.Surface((4, 4), pygame.SRCALPHA)
            alpha = 115 + int(65 * math.sin(t * 2.2 + i * 1.3))
            pygame.draw.circle(mote, (255, 248, 200, alpha), (2, 2), 1)
            surface.blit(mote, (px, py))


def draw_overworld(
    surface: pygame.Surface,
    world: TileMap,
    tiles: TileSet,
    camera: Camera,
    t: float,
    player: Player | None = None,
    sprites: PlayerSprites | None = None,
) -> None:
    """Render the full 2.5D overworld with auto-tiled curbs, shadows, tall trees & Y-sorting."""
    surface.fill((22, 34, 48))
    cam_x, cam_y = round(camera.x), round(camera.y)
    # Expand tile window slightly so tall trees / chimneys near edges never pop in/out
    first_x = max(0, (cam_x - T) // T)
    first_y = max(0, (cam_y - T) // T)
    last_x = min(world.width - 1, (cam_x + VIEW_W + T) // T)
    last_y = min(world.height - 1, (cam_y + VIEW_H + T * 2) // T)

    # -- Pass 1: Base terrain (grass, flowers, path curbs, water banks) -------
    for y in range(first_y, last_y + 1):
        sy = y * T - cam_y
        for x in range(first_x, last_x + 1):
            sx = x * T - cam_x
            tile = world.grid[y][x]
            if tile == "water":
                surface.blit(tiles.get("water", x, y, t), (sx, sy))
                _draw_water_banks(surface, world, x, y, sx, sy, t)
                if (x * 37 + y * 19) % 8 == 0:
                    sp = (math.sin(t * 2.6 + x + y) + 1.0) * 0.5
                    if sp > 0.65:
                        wx = sx + 10 + (x * 7) % 12
                        wy = sy + 12 + (y * 5) % 10
                        pygame.draw.line(surface, (232, 250, 255), (wx - 2, wy), (wx + 2, wy), 1)
                        pygame.draw.line(surface, (232, 250, 255), (wx, wy - 2), (wx, wy + 2), 1)
            elif tile == "path":
                surface.blit(tiles.get("path", x, y, t), (sx, sy))
                _draw_path_borders(surface, world, x, y, sx, sy)
            elif tile == "flowers":
                surface.blit(tiles.get("flowers", x, y, t), (sx, sy))
            else:
                # Draw lush grass beneath trees, buildings, dummy, and monster
                surface.blit(tiles.get("grass", x, y, t), (sx, sy))

    # -- Pass 2: Soft directional building cast shadows (sun from top-left) ---
    shadow_surf = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
    for y in range(first_y, last_y + 1):
        sy = y * T - cam_y
        for x in range(first_x, last_x + 1):
            tile = world.grid[y][x]
            if tile in BUILDING_TILES:
                sx = x * T - cam_x
                # Project soft shadow slightly down-right onto ground tiles
                if world.tile_at(x, y + 1) not in BUILDING_TILES:
                    pygame.draw.rect(shadow_surf, SHADOW_COL, (sx + 4, sy + T, T, 8), border_radius=2)
                if world.tile_at(x + 1, y) not in BUILDING_TILES:
                    pygame.draw.rect(shadow_surf, SHADOW_COL, (sx + T, sy + 6, 8, T - 2), border_radius=2)
    surface.blit(shadow_surf, (0, 0))

    # -- Pass 3: Depth-sorted buildings, tall 2.5D trees, props & player ------
    player_row = -1
    if player is not None and sprites is not None:
        _, py_tile = player.draw_position()
        player_row = int(round(py_tile))

    glow_points: list[tuple[int, int, int, tuple[int, int, int]]] = []
    lantern_spots: list[tuple[int, int]] = []

    for y in range(first_y, last_y + 1):
        sy = y * T - cam_y
        for x in range(first_x, last_x + 1):
            sx = x * T - cam_x
            tile = world.grid[y][x]
            if tile in BUILDING_TILES:
                surface.blit(tiles.get(tile, x, y, t), (sx, sy))
                _draw_building_tile_overlay(surface, world, tile, x, y, sx, sy, t)
                if tile == "window":
                    glow_points.append((sx + 16, sy + 12, 24, (255, 212, 118)))
                elif tile == "door":
                    lantern_spots.append((sx, sy))
            elif tile == "dummy":
                surface.blit(tiles.get("dummy", x, y, t), (sx, sy))
            elif tile == "monster":
                bob = round(math.sin(t * 3.8 + x) * 1.2)
                surface.blit(tiles.get("monster", x, y, t), (sx, sy + bob))
            elif tile == "tree":
                tree_surf = tiles.get_tall_tree(x, y)
                sway = round(math.sin(t * 1.3 + x * 0.7 + y * 0.5) * 0.9)
                tx = sx - (tree_surf.get_width() - T) // 2 + sway
                ty = sy - (tree_surf.get_height() - T)
                surface.blit(tree_surf, (tx, ty))
            elif tile == "grass":
                if (x, y) == (13, 10):
                    _draw_signpost(surface, sx, sy)
                elif y == 7 and x in (11, 12, 18, 19):
                    _draw_wooden_fence(surface, sx, sy)
                elif (x * 43 + y * 29) % 19 == 0 and world.tile_at(x, y - 1) == "grass":
                    _draw_swaying_grass_tuft(surface, sx, sy, x, y, t)

        # Draw the player cleanly at their depth row (can walk behind tall tree tops!)
        if player is not None and sprites is not None and y == player_row:
            draw_player(surface, player, sprites, camera)

    # Fallback if player row was outside the clamped loop bounds
    if player is not None and sprites is not None and not (first_y <= player_row <= last_y):
        draw_player(surface, player, sprites, camera)

    # -- Pass 4: Cozy warm window glows, door lanterns & ambient motes --------
    for gx, gy, rad, col in glow_points:
        glow = _get_glow(rad, col)
        surface.blit(glow, (gx - rad, gy - rad))
    for lsx, lsy in lantern_spots:
        _draw_door_lantern(surface, lsx, lsy, t)

    _draw_ambient_particles(surface, cam_x, cam_y, t)


def draw_world(surface: pygame.Surface, world: TileMap, tiles: TileSet,
               camera: Camera, t: float) -> None:
    """Backwards-compatible entry point to draw the 2.5D world without the player."""
    draw_overworld(surface, world, tiles, camera, t)


def draw_player(surface: pygame.Surface, player: Player,
                sprites: PlayerSprites, camera: Camera) -> None:
    tx, ty = player.draw_position()
    px = round(tx * T - camera.x)
    py = round(ty * T - camera.y)
    surface.blit(sprites.get(player.facing, player.sprite_frame()), (px, py))


def draw_text(surface: pygame.Surface, font: pygame.font.Font, text: str,
              pos: tuple[int, int]) -> None:
    surface.blit(font.render(text, True, (18, 22, 34)), (pos[0] + 1, pos[1] + 1))
    surface.blit(font.render(text, True, (252, 248, 238)), pos)


def _draw_hud_pill(
    surface: pygame.Surface,
    text_surf: pygame.Surface,
    x: int,
    y: int,
    border_col: tuple[int, int, int] = (232, 192, 96),
) -> pygame.Rect:
    """Draw a sleek beveled dark-slate RPG badge with warm gold rim."""
    pad_x, pad_y = 10, 5
    rect = pygame.Rect(x, y, text_surf.get_width() + pad_x * 2, text_surf.get_height() + pad_y * 2)
    shadow = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(shadow, (10, 14, 24, 110), (0, 0, rect.w, rect.h), border_radius=6)
    surface.blit(shadow, (rect.x + 2, rect.y + 2))

    box = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(box, (22, 28, 44, 210), (0, 0, rect.w, rect.h), border_radius=6)
    pygame.draw.rect(box, border_col, (0, 0, rect.w, rect.h), 1, border_radius=6)
    surface.blit(box, rect.topleft)
    surface.blit(text_surf, (rect.x + pad_x, rect.y + pad_y))
    return rect


def _draw_corner_icon_btn(
    surface: pygame.Surface,
    rect: pygame.Rect,
    kind: str,
    accent: tuple[int, int, int],
) -> None:
    """Sleek rounded icon button keeping 95% of the overworld unobstructed."""
    sh = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(sh, (14, 20, 32, 95), (0, 0, rect.w, rect.h), border_radius=9)
    surface.blit(sh, (rect.x + 1, rect.y + 2))
    box = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(box, (22, 28, 44, 196), (0, 0, rect.w, rect.h), border_radius=9)
    pygame.draw.rect(box, accent, (0, 0, rect.w, rect.h), 1, border_radius=9)
    surface.blit(box, rect.topleft)
    cx, cy = rect.center
    if kind == "party":
        pygame.draw.circle(surface, (238, 244, 255), (cx, cy - 3), 4)
        pygame.draw.arc(surface, (238, 244, 255), (cx - 7, cy + 1, 14, 10), 0.1, 3.04, 2)
    elif kind == "bag":
        pygame.draw.rect(surface, (242, 224, 188), (cx - 5, cy - 2, 10, 9), border_radius=3)
        pygame.draw.arc(surface, (242, 224, 188), (cx - 4, cy - 7, 8, 8), 0.0, 3.14, 2)
    else:  # menu
        for dy in (-5, 0, 5):
            pygame.draw.line(surface, (232, 238, 252), (cx - 6, cy + dy), (cx + 6, cy + dy), 2)


def draw_hud(surface: pygame.Surface, font: pygame.font.Font, world: TileMap,
             player: Player, fps: float, debug: bool,
             status_open: bool = False, prompt: str | None = None) -> None:
    if not status_open:
        label = font.render(world.name, True, (252, 246, 224))
        _draw_hud_pill(surface, label, 10, 10)

        for i, (kind, accent) in enumerate((
            ("party", (134, 186, 255)),
            ("bag", (134, 218, 152)),
            ("menu", (236, 196, 98)),
        )):
            rect = pygame.Rect(VIEW_W - 12 - (3 - i) * 34 + 4, 10, 28, 28)
            _draw_corner_icon_btn(surface, rect, kind, accent)

        if prompt:
            p_lbl = font.render(prompt, True, (255, 226, 122))
            px = (VIEW_W - (p_lbl.get_width() + 20)) // 2
            py = VIEW_H - (p_lbl.get_height() + 10) - 12
            _draw_hud_pill(surface, p_lbl, px, py, border_col=(244, 198, 82))

    if debug:
        draw_text(surface, font,
                  f"tile ({player.tile_x}, {player.tile_y})  "
                  f"facing {player.facing}  {fps:.0f} fps", (8, VIEW_H - 24))
