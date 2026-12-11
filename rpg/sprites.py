"""Player artwork, drawn with code (replace with real sprites later)."""
from __future__ import annotations

import pygame

from .settings import TILE_SIZE

T = TILE_SIZE
SKIN = (240, 200, 160)
MALE_HAIR = (62, 42, 32)
FEMALE_HAIR = (128, 64, 44)
PANTS = (64, 56, 84)

CLASS_COLORS = {
    "mage": ((52, 92, 200), (38, 68, 160), (140, 205, 248)),
    "warrior": ((186, 64, 56), (138, 44, 38), (232, 186, 74)),
    "rogue": ((68, 60, 92), (44, 38, 64), (208, 76, 98)),
    "ranger": ((54, 134, 78), (36, 94, 54), (222, 192, 86)),
    "assassin": ((58, 62, 86), (38, 42, 60), (192, 64, 84)),
    "tank": ((96, 122, 138), (64, 86, 102), (222, 184, 78)),
}


def _make_frame(direction: str, frame: int, gender: str = "male",
                class_id: str = "mage") -> pygame.Surface:
    s = pygame.Surface((T, T), pygame.SRCALPHA)
    tunic, tunic_dark, accent = CLASS_COLORS.get(class_id, CLASS_COLORS["mage"])
    hair = FEMALE_HAIR if gender == "female" else MALE_HAIR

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

    # Back hair layer for female avatar when facing down/side
    if gender == "female" and direction == "down":
        pygame.draw.rect(s, hair, (8, 8, 16, 12), border_radius=4)

    # Body and arms.
    if gender == "female":
        pygame.draw.rect(s, tunic, (10, 14, 12, 8), border_radius=2)
        pygame.draw.polygon(s, tunic_dark, [(10, 20), (22, 20), (24, 24), (8, 24)])
    else:
        pygame.draw.rect(s, tunic, (10, 14, 12, 10), border_radius=2)
        pygame.draw.rect(s, tunic_dark, (10, 21, 12, 3))

    # Class accent belt/collar
    pygame.draw.rect(s, accent, (11, 19, 10, 2))
    if class_id == "tank":
        pygame.draw.rect(s, accent, (9, 14, 3, 3))
        pygame.draw.rect(s, accent, (20, 14, 3, 3))

    if direction in ("up", "down"):
        pygame.draw.rect(s, tunic_dark, (7, 15, 3, 7), border_radius=1)
        pygame.draw.rect(s, tunic_dark, (22, 15, 3, 7), border_radius=1)
    else:
        pygame.draw.rect(s, tunic_dark, (14, 15, 4, 7), border_radius=1)

    # Head, hair and face.
    pygame.draw.circle(s, SKIN, (16, 10), 7)
    if direction == "down":
        pygame.draw.rect(s, hair, (9, 3, 14, 5), border_top_left_radius=6,
                         border_top_right_radius=6)
        if gender == "female":
            pygame.draw.rect(s, hair, (8, 7, 3, 9), border_radius=1)
            pygame.draw.rect(s, hair, (21, 7, 3, 9), border_radius=1)
        pygame.draw.circle(s, (30, 30, 40), (13, 11), 1)
        pygame.draw.circle(s, (30, 30, 40), (19, 11), 1)
    elif direction == "up":
        pygame.draw.circle(s, hair, (16, 10), 7)
        if gender == "female":
            pygame.draw.rect(s, hair, (9, 10, 14, 10), border_radius=3)
    elif direction == "left":
        pygame.draw.circle(s, hair, (18, 9), 6)
        if gender == "female":
            pygame.draw.rect(s, hair, (17, 9, 6, 11), border_radius=2)
        pygame.draw.circle(s, SKIN, (13, 11), 4)
        pygame.draw.circle(s, (30, 30, 40), (12, 11), 1)
    else:  # right
        pygame.draw.circle(s, hair, (14, 9), 6)
        if gender == "female":
            pygame.draw.rect(s, hair, (9, 9, 6, 11), border_radius=2)
        pygame.draw.circle(s, SKIN, (19, 11), 4)
        pygame.draw.circle(s, (30, 30, 40), (20, 11), 1)
    return s


class PlayerSprites:
    def __init__(self, gender: str = "male", class_id: str = "mage") -> None:
        self.gender = gender
        self.class_id = class_id
        self.frames = {
            d: [_make_frame(d, f, gender=gender, class_id=class_id) for f in range(3)]
            for d in ("up", "down", "left", "right")
        }

    def get(self, facing: str, frame: int) -> pygame.Surface:
        return self.frames[facing][frame]
