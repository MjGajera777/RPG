"""Tile artwork, drawn with code so the game needs no image files yet.

Later you can replace these with real art (for example a PNG tile sheet)
without touching the rest of the game: only TileSet.get() is used elsewhere.
"""
from __future__ import annotations

import random

import pygame

from .settings import TILE_SIZE

T = TILE_SIZE


def _surface() -> pygame.Surface:
    return pygame.Surface((T, T), pygame.SRCALPHA)


def _grass(seed: int) -> pygame.Surface:
    rng = random.Random(seed)
    s = _surface()
    s.fill((88, 166, 69))
    for _ in range(14):
        x, y = rng.randrange(1, T - 2), rng.randrange(4, T - 1)
        colour = rng.choice([(70, 145, 55), (108, 184, 84)])
        pygame.draw.line(s, colour, (x, y), (x + rng.choice([-1, 0, 1]), y - 3))
    return s


def _flowers(seed: int) -> pygame.Surface:
    s = _grass(seed)
    rng = random.Random(seed + 100)
    for _ in range(5):
        x, y = rng.randrange(3, T - 3), rng.randrange(6, T - 3)
        pygame.draw.line(s, (60, 130, 50), (x, y), (x, y + 3))
        pygame.draw.circle(s, rng.choice(
            [(250, 250, 250), (250, 220, 70), (240, 130, 170), (180, 140, 240)]),
            (x, y), 2)
        pygame.draw.circle(s, (250, 200, 60), (x, y), 1)
    return s


def _path(seed: int) -> pygame.Surface:
    rng = random.Random(seed + 200)
    s = _surface()
    s.fill((209, 184, 135))
    for _ in range(10):
        x, y = rng.randrange(1, T - 5), rng.randrange(1, T - 4)
        colour = rng.choice([(176, 150, 106), (228, 208, 165)])
        pygame.draw.ellipse(s, colour, (x, y, rng.randint(3, 5), rng.randint(2, 3)))
    return s


def _water(phase: int) -> pygame.Surface:
    s = _surface()
    s.fill((58, 118, 200))
    for row in range(4):
        y = 4 + row * 8
        offset = (phase * 8 + row * 6) % T
        for x0 in (offset - T, offset):
            pygame.draw.line(s, (130, 180, 235), (x0 + 2, y), (x0 + 10, y), 2)
    return s


def _tree(seed: int) -> pygame.Surface:
    s = _grass(seed)
    pygame.draw.rect(s, (105, 72, 40), (13, 18, 6, 12))
    pygame.draw.circle(s, (34, 100, 48), (16, 13), 13)
    pygame.draw.circle(s, (48, 125, 60), (13, 10), 8)
    pygame.draw.circle(s, (70, 150, 78), (11, 8), 4)
    return s


def _wall() -> pygame.Surface:
    s = _surface()
    s.fill((226, 211, 181))
    for i, y in enumerate(range(0, T, 8)):
        pygame.draw.line(s, (200, 184, 152), (0, y + 7), (T, y + 7))
        for x in range((i % 2) * 8, T, 16):
            pygame.draw.line(s, (200, 184, 152), (x, y), (x, y + 7))
    return s


def _window() -> pygame.Surface:
    s = _wall()
    pygame.draw.rect(s, (110, 80, 50), (6, 6, 20, 18))
    pygame.draw.rect(s, (150, 200, 235), (8, 8, 16, 14))
    pygame.draw.line(s, (110, 80, 50), (16, 8), (16, 21), 2)
    pygame.draw.line(s, (110, 80, 50), (8, 15), (23, 15), 2)
    return s


def _roof() -> pygame.Surface:
    s = _surface()
    s.fill((172, 72, 62))
    for row in range(4):
        y = row * 8
        pygame.draw.line(s, (128, 48, 44), (0, y + 7), (T, y + 7), 2)
        for x in range((row % 2) * 8, T, 16):
            pygame.draw.line(s, (140, 56, 50), (x, y), (x, y + 6))
    return s


def _door() -> pygame.Surface:
    s = _wall()
    pygame.draw.rect(s, (100, 64, 36), (7, 3, 18, 29))
    pygame.draw.rect(s, (130, 88, 52), (9, 5, 14, 27))
    pygame.draw.circle(s, (232, 200, 64), (20, 19), 2)
    return s


def _dummy(seed: int) -> pygame.Surface:
    s = _grass(seed)
    pygame.draw.ellipse(s, (0, 0, 0, 70), (8, 24, 16, 5))
    pygame.draw.rect(s, (108, 72, 40), (14, 17, 4, 11))
    pygame.draw.rect(s, (148, 102, 58), (6, 12, 20, 4), border_radius=1)
    pygame.draw.rect(s, (184, 134, 82), (10, 10, 12, 11), border_radius=2)
    pygame.draw.circle(s, (214, 68, 62), (16, 15), 3)
    pygame.draw.circle(s, (206, 158, 104), (16, 7), 4)
    return s


def _monster(seed: int) -> pygame.Surface:
    s = _grass(seed)
    pygame.draw.ellipse(s, (0, 0, 0, 80), (7, 24, 18, 6))
    # Legs & ragged tunic
    pygame.draw.rect(s, (84, 56, 38), (11, 21, 4, 6))
    pygame.draw.rect(s, (84, 56, 38), (17, 21, 4, 6))
    pygame.draw.rect(s, (124, 52, 46), (10, 14, 12, 9), border_radius=2)
    # Goblin head, pointed ears, glowing eyes, and club
    pygame.draw.rect(s, (112, 76, 44), (22, 11, 4, 11))
    pygame.draw.polygon(s, (88, 152, 72), [(6, 9), (11, 7), (11, 12)])
    pygame.draw.polygon(s, (88, 152, 72), [(26, 9), (21, 7), (21, 12)])
    pygame.draw.circle(s, (96, 168, 78), (16, 10), 6)
    pygame.draw.circle(s, (248, 224, 72), (14, 10), 1)
    pygame.draw.circle(s, (248, 224, 72), (18, 10), 1)
    return s


class TileSet:
    """Holds every tile picture. Needs pygame to be initialised first."""

    def __init__(self) -> None:
        self.variants: dict[str, list[pygame.Surface]] = {
            "grass": [_grass(i) for i in range(4)],
            "flowers": [_flowers(i) for i in range(3)],
            "path": [_path(i) for i in range(3)],
            "tree": [_tree(i) for i in range(2)],
            "dummy": [_dummy(0)],
            "monster": [_monster(0)],
            "wall": [_wall()],
            "window": [_window()],
            "roof": [_roof()],
            "door": [_door()],
        }
        self.water = [_water(0), _water(1)]

    def get(self, name: str, x: int, y: int, t: float) -> pygame.Surface:
        """Picture for tile `name` at map position (x, y) at game time t."""
        if name == "water":
            return self.water[int(t * 2) % 2]       # two-frame animation
        options = self.variants[name]
        return options[(x * 31 + y * 17) % len(options)]  # stable variety
