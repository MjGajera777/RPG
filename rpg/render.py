"""Drawing helpers: the map, the player and the on-screen text."""
from __future__ import annotations

import pygame

from .camera import Camera
from .player import Player
from .settings import TILE_SIZE, VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .tilemap import TileMap
from .tiles import TileSet


def draw_world(surface: pygame.Surface, world: TileMap, tiles: TileSet,
               camera: Camera, t: float) -> None:
    surface.fill((0, 0, 0))
    cam_x, cam_y = round(camera.x), round(camera.y)
    first_x = max(0, cam_x // TILE_SIZE)
    first_y = max(0, cam_y // TILE_SIZE)
    last_x = min(world.width - 1, (cam_x + VIEW_W) // TILE_SIZE)
    last_y = min(world.height - 1, (cam_y + VIEW_H) // TILE_SIZE)
    for y in range(first_y, last_y + 1):
        for x in range(first_x, last_x + 1):
            picture = tiles.get(world.grid[y][x], x, y, t)
            surface.blit(picture, (x * TILE_SIZE - cam_x, y * TILE_SIZE - cam_y))


def draw_player(surface: pygame.Surface, player: Player,
                sprites: PlayerSprites, camera: Camera) -> None:
    tx, ty = player.draw_position()
    px = round(tx * TILE_SIZE - camera.x)
    py = round(ty * TILE_SIZE - camera.y)
    surface.blit(sprites.get(player.facing, player.sprite_frame()), (px, py))


def draw_text(surface: pygame.Surface, font: pygame.font.Font, text: str,
              pos: tuple[int, int]) -> None:
    surface.blit(font.render(text, True, (0, 0, 0)), (pos[0] + 1, pos[1] + 1))
    surface.blit(font.render(text, True, (255, 255, 255)), pos)


def draw_hud(surface: pygame.Surface, font: pygame.font.Font, world: TileMap,
             player: Player, fps: float, debug: bool,
             status_open: bool = False, prompt: str | None = None) -> None:
    if not status_open:
        label = font.render(world.name, True, (255, 255, 255))
        box = pygame.Surface((label.get_width() + 16, label.get_height() + 8),
                             pygame.SRCALPHA)
        box.fill((0, 0, 0, 140))
        surface.blit(box, (8, 8))
        surface.blit(label, (16, 12))

        hint = font.render(f"[F2] {player.status.class_name}   [Tab / M] Menu", True, (230, 236, 250))
        hbox = pygame.Surface((hint.get_width() + 16, hint.get_height() + 8),
                              pygame.SRCALPHA)
        hbox.fill((0, 0, 0, 140))
        hx = VIEW_W - hbox.get_width() - 8
        surface.blit(hbox, (hx, 8))
        surface.blit(hint, (hx + 8, 12))

        if prompt:
            p_lbl = font.render(prompt, True, (248, 224, 120))
            pbox = pygame.Surface((p_lbl.get_width() + 20, p_lbl.get_height() + 10),
                                  pygame.SRCALPHA)
            pbox.fill((0, 0, 0, 170))
            px = (VIEW_W - pbox.get_width()) // 2
            py = VIEW_H - pbox.get_height() - 12
            surface.blit(pbox, (px, py))
            surface.blit(p_lbl, (px + 10, py + 5))

    if debug:
        draw_text(surface, font,
                  f"tile ({player.tile_x}, {player.tile_y})  "
                  f"facing {player.facing}  {fps:.0f} fps", (8, VIEW_H - 24))
