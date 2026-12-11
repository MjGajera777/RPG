"""The main game loop."""
from __future__ import annotations

import pygame

from .camera import Camera
from .player import Player
from .render import draw_hud, draw_player, draw_world
from .settings import FPS, MAPS_DIR, TITLE, VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .tilemap import TileMap
from .tiles import TileSet

KEY_TO_DIRECTION = {
    pygame.K_UP: "up", pygame.K_w: "up",
    pygame.K_DOWN: "down", pygame.K_s: "down",
    pygame.K_LEFT: "left", pygame.K_a: "left",
    pygame.K_RIGHT: "right", pygame.K_d: "right",
}


class Game:
    def __init__(self) -> None:
        pygame.init()
        try:
            self.screen = pygame.display.set_mode(
                (VIEW_W, VIEW_H), pygame.SCALED | pygame.RESIZABLE)
        except pygame.error:
            self.screen = pygame.display.set_mode((VIEW_W, VIEW_H))
        pygame.display.set_caption(TITLE)

        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 24)

        self.tiles = TileSet()
        self.sprites = PlayerSprites()
        self.world = TileMap.load(MAPS_DIR / "starting_town.json")
        self.player = Player(*self.world.spawn)
        self.camera = Camera()
        self.camera.follow(*self.player.draw_position(),
                           self.world.width, self.world.height)

        self.held_keys: list[int] = []     # direction keys, newest last
        self.time = 0.0
        self.debug = False
        self.running = True

    # -- input ---------------------------------------------------------------
    def handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_F3:
                    self.debug = not self.debug
                elif event.key in KEY_TO_DIRECTION:
                    if event.key in self.held_keys:
                        self.held_keys.remove(event.key)
                    self.held_keys.append(event.key)
            elif event.type == pygame.KEYUP:
                if event.key in self.held_keys:
                    self.held_keys.remove(event.key)
            elif event.type == pygame.WINDOWFOCUSLOST:
                self.held_keys.clear()      # avoid a stuck key after alt-tab

    def wanted_direction(self) -> str | None:
        return KEY_TO_DIRECTION[self.held_keys[-1]] if self.held_keys else None

    # -- update and draw -----------------------------------------------------
    def update(self, dt: float) -> None:
        self.time += dt
        running = bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
        self.player.update(dt, self.wanted_direction(), running, self.world)
        self.camera.follow(*self.player.draw_position(),
                           self.world.width, self.world.height)

    def draw(self) -> None:
        draw_world(self.screen, self.world, self.tiles, self.camera, self.time)
        draw_player(self.screen, self.player, self.sprites, self.camera)
        draw_hud(self.screen, self.font, self.world, self.player,
                 self.clock.get_fps(), self.debug)
        pygame.display.flip()

    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            self.handle_events()
            self.update(dt)
            self.draw()
        pygame.quit()
