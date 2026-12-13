"""Player artwork, drawn with code in a crisp 2.5D cel-shaded chibi RPG style."""
from __future__ import annotations

import pygame

from .settings import TILE_SIZE

T = TILE_SIZE
INK = (32, 34, 52)
SHADOW = (22, 34, 54, 82)
SKIN = (246, 206, 170)
SKIN_SHADE = (222, 176, 140)
MALE_HAIR = (66, 44, 34)
MALE_HAIR_HI = (112, 78, 56)
FEMALE_HAIR = (138, 62, 48)
FEMALE_HAIR_HI = (188, 96, 74)
PANTS = (58, 56, 82)
BOOTS = (82, 52, 36)

CLASS_COLORS = {
    "mage":     ((58, 108, 218), (38, 72, 162), (144, 218, 255)),
    "warrior":  ((204, 68, 58),  (144, 42, 36), (244, 198, 78)),
    "rogue":    ((86, 68, 118),  (54, 42, 82),  (228, 78, 108)),
    "ranger":   ((58, 152, 88),  (36, 102, 58), (238, 204, 88)),
    "assassin": ((66, 70, 98),   (42, 44, 66),  (212, 70, 96)),
    "tank":     ((104, 134, 156),(68, 92, 112), (242, 198, 82)),
}


def _make_frame(direction: str, frame: int, gender: str = "male",
                class_id: str = "mage") -> pygame.Surface:
    s = pygame.Surface((T, T), pygame.SRCALPHA)
    tunic, tunic_dark, accent = CLASS_COLORS.get(class_id, CLASS_COLORS["mage"])
    hair = FEMALE_HAIR if gender == "female" else MALE_HAIR
    hair_hi = FEMALE_HAIR_HI if gender == "female" else MALE_HAIR_HI
    bob = -1 if frame in (1, 2) else 0

    # Soft oval contact shadow anchored under the feet
    pygame.draw.ellipse(s, SHADOW, (7, 24, 18, 7))

    # Legs & boots with animated stride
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

    for lx, ly in ((10 + left_x, 21 + left_y), (16 + right_x, 21 + right_y)):
        pygame.draw.rect(s, INK, (lx, ly, 6, 8), border_radius=2)
        pygame.draw.rect(s, PANTS, (lx + 1, ly + 1, 4, 3))
        pygame.draw.rect(s, BOOTS, (lx + 1, ly + 4, 4, 3), border_radius=1)

    # Back hair layer for female avatar
    if gender == "female" and direction == "down":
        pygame.draw.rect(s, INK, (7, 7 + bob, 18, 13), border_radius=5)
        pygame.draw.rect(s, hair, (8, 8 + bob, 16, 11), border_radius=4)

    # Arms (drawn slightly behind/beside torso)
    if direction in ("up", "down"):
        for ax in (6, 21):
            pygame.draw.rect(s, INK, (ax, 14 + bob, 5, 8), border_radius=2)
            pygame.draw.rect(s, tunic_dark, (ax + 1, 15 + bob, 3, 4), border_radius=1)
            pygame.draw.rect(s, SKIN, (ax + 1, 19 + bob, 3, 2))
    else:
        ax = 13
        pygame.draw.rect(s, INK, (ax, 14 + bob, 6, 8), border_radius=2)
        pygame.draw.rect(s, tunic_dark, (ax + 1, 15 + bob, 4, 4), border_radius=1)
        pygame.draw.rect(s, SKIN, (ax + 1, 19 + bob, 4, 2))

    # Torso / tunic with crisp outline and cel-shaded highlight
    pygame.draw.rect(s, INK, (9, 13 + bob, 14, 11), border_radius=3)
    if gender == "female":
        pygame.draw.rect(s, tunic, (10, 14 + bob, 12, 6), border_radius=2)
        pygame.draw.polygon(s, INK, [(9, 19 + bob), (23, 19 + bob), (25, 24 + bob), (7, 24 + bob)])
        pygame.draw.polygon(s, tunic_dark, [(10, 19 + bob), (22, 19 + bob), (23, 23 + bob), (9, 23 + bob)])
    else:
        pygame.draw.rect(s, tunic, (10, 14 + bob, 12, 9), border_radius=2)
        pygame.draw.rect(s, tunic_dark, (16, 14 + bob, 6, 9), border_radius=1)

    # Class accent sash / belt & shoulder armor trim
    pygame.draw.rect(s, accent, (10, 18 + bob, 12, 2))
    if class_id == "tank":
        pygame.draw.rect(s, INK, (7, 13 + bob, 5, 4), border_radius=1)
        pygame.draw.rect(s, INK, (20, 13 + bob, 5, 4), border_radius=1)
        pygame.draw.rect(s, accent, (8, 14 + bob, 3, 2))
        pygame.draw.rect(s, accent, (21, 14 + bob, 3, 2))
    elif class_id == "mage":
        pygame.draw.circle(s, accent, (16, 15 + bob), 2)

    # Head with crisp dark ink outline & warm chin shading
    hy = 9 + bob
    pygame.draw.circle(s, INK, (16, hy), 8)
    pygame.draw.circle(s, SKIN, (16, hy), 7)
    pygame.draw.arc(s, SKIN_SHADE, (10, hy - 5, 12, 12), 3.4, 5.9, 2)

    if direction == "down":
        # Crown hair + bangs + bright anime specular band
        pygame.draw.rect(s, INK, (7, hy - 8, 18, 8), border_top_left_radius=8, border_top_right_radius=8)
        pygame.draw.rect(s, hair, (8, hy - 7, 16, 6), border_top_left_radius=7, border_top_right_radius=7)
        pygame.draw.polygon(s, hair, [(8, hy - 2), (12, hy + 1), (14, hy - 2)])
        pygame.draw.polygon(s, hair, [(18, hy - 2), (20, hy + 1), (24, hy - 2)])
        pygame.draw.arc(s, hair_hi, (10, hy - 6, 11, 5), 0.3, 2.7, 2)
        if gender == "female":
            pygame.draw.rect(s, hair, (8, hy - 2, 3, 8), border_radius=1)
            pygame.draw.rect(s, hair, (21, hy - 2, 3, 8), border_radius=1)
        # Expressive anime eyes with white specular glint
        for ex in (12, 18):
            pygame.draw.rect(s, (28, 30, 44), (ex, hy, 2, 3), border_radius=1)
            pygame.draw.rect(s, (255, 255, 255), (ex, hy, 1, 1))
        # Subtle rosy cheek highlights
        pygame.draw.rect(s, (242, 154, 148), (10, hy + 3, 2, 1))
        pygame.draw.rect(s, (242, 154, 148), (20, hy + 3, 2, 1))
    elif direction == "up":
        pygame.draw.circle(s, INK, (16, hy), 8)
        pygame.draw.circle(s, hair, (16, hy), 7)
        pygame.draw.arc(s, hair_hi, (10, hy - 5, 12, 7), 0.3, 2.7, 2)
        if gender == "female":
            pygame.draw.rect(s, INK, (8, hy + 1, 16, 10), border_radius=4)
            pygame.draw.rect(s, hair, (9, hy + 1, 14, 9), border_radius=3)
    elif direction == "left":
        pygame.draw.circle(s, hair, (18, hy - 1), 6)
        pygame.draw.rect(s, hair, (12, hy - 7, 10, 5), border_top_left_radius=6, border_top_right_radius=6)
        pygame.draw.line(s, hair_hi, (14, hy - 5), (19, hy - 5), 2)
        if gender == "female":
            pygame.draw.rect(s, hair, (17, hy, 6, 10), border_radius=2)
        pygame.draw.rect(s, (28, 30, 44), (11, hy, 2, 3), border_radius=1)
        pygame.draw.rect(s, (255, 255, 255), (11, hy, 1, 1))
    else:  # right
        pygame.draw.circle(s, hair, (14, hy - 1), 6)
        pygame.draw.rect(s, hair, (10, hy - 7, 10, 5), border_top_left_radius=6, border_top_right_radius=6)
        pygame.draw.line(s, hair_hi, (12, hy - 5), (17, hy - 5), 2)
        if gender == "female":
            pygame.draw.rect(s, hair, (9, hy, 6, 10), border_radius=2)
        pygame.draw.rect(s, (28, 30, 44), (19, hy, 2, 3), border_radius=1)
        pygame.draw.rect(s, (255, 255, 255), (20, hy, 1, 1))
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
