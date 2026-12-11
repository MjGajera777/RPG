"""Player artwork, drawn with code (replace with real sprites later)."""
from __future__ import annotations

import pygame

from .settings import TILE_SIZE

T = TILE_SIZE
SKIN = (240, 200, 160)
HAIR = (62, 42, 32)
TUNIC = (52, 92, 200)
TUNIC_DARK = (38, 68, 160)
PANTS = (70, 60, 90)


def _make_frame(direction: str, frame: int) -> pygame.Surface:
    s = pygame.Surface((T, T), pygame.SRCALPHA)
    pygame.draw.ellipse(s, (0, 0, 0, 70), (8, 25, 16, 6))        # shadow

    # Legs: swap which leg is lifted on the two walking frames.
    left_y = right_y = 0
    left_x = right_x = 0
    if direction in ("up", "down"):
        if frame == 1:
            left_y = -2
        elif frame == 2:
            right_y = -2
    else:
        if frame == 1:
            left_x, right_x = -3, 3
        elif frame == 2:
            left_x, right_x = 3, -3
    pygame.draw.rect(s, PANTS, (11 + left_x, 22 + left_y, 4, 6))
    pygame.draw.rect(s, PANTS, (17 + right_x, 22 + right_y, 4, 6))

    # Body and arms.
    pygame.draw.rect(s, TUNIC, (10, 14, 12, 10), border_radius=2)
    pygame.draw.rect(s, TUNIC_DARK, (10, 21, 12, 3))
    if direction in ("up", "down"):
        pygame.draw.rect(s, TUNIC_DARK, (7, 15, 3, 7), border_radius=1)
        pygame.draw.rect(s, TUNIC_DARK, (22, 15, 3, 7), border_radius=1)
    else:
        pygame.draw.rect(s, TUNIC_DARK, (14, 15, 4, 7), border_radius=1)

    # Head, hair and face.
    pygame.draw.circle(s, SKIN, (16, 10), 7)
    if direction == "down":
        pygame.draw.rect(s, HAIR, (9, 3, 14, 5), border_top_left_radius=6,
                         border_top_right_radius=6)
        pygame.draw.circle(s, (30, 30, 40), (13, 11), 1)
        pygame.draw.circle(s, (30, 30, 40), (19, 11), 1)
    elif direction == "up":
        pygame.draw.circle(s, HAIR, (16, 10), 7)
    elif direction == "left":
        pygame.draw.circle(s, HAIR, (18, 9), 6)
        pygame.draw.circle(s, SKIN, (13, 11), 4)
        pygame.draw.circle(s, (30, 30, 40), (12, 11), 1)
    else:  # right
        pygame.draw.circle(s, HAIR, (14, 9), 6)
        pygame.draw.circle(s, SKIN, (19, 11), 4)
        pygame.draw.circle(s, (30, 30, 40), (20, 11), 1)
    return s


class PlayerSprites:
    def __init__(self) -> None:
        self.frames = {
            d: [_make_frame(d, f) for f in range(3)]
            for d in ("up", "down", "left", "right")
        }

    def get(self, facing: str, frame: int) -> pygame.Surface:
        return self.frames[facing][frame]
