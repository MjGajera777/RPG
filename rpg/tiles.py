"""Tile artwork, drawn with code so the game needs no image files yet.

Styled after vibrant 2.5D cel-shaded JRPG overworlds with crisp outlines,
blocky 3D bevels, warm/cool lighting, and tall overlapping canopies.
"""
from __future__ import annotations

import math
import random

import pygame

from .settings import TILE_SIZE

T = TILE_SIZE

# Shared ink outline & shadow palette (deep slate-navy instead of harsh pure black)
INK = (34, 38, 54)
SHADOW_COL = (22, 34, 54, 76)


def _surface(w: int = T, h: int = T) -> pygame.Surface:
    return pygame.Surface((w, h), pygame.SRCALPHA)


def _feathered_shadow(w: int, h: int, alpha_max: int = 80) -> pygame.Surface:
    """Create a soft multi-ring feathered ground shadow ellipse."""
    s = _surface(w, h)
    for i in range(4):
        pad_x = int(i * w * 0.08)
        pad_y = int(i * h * 0.08)
        a = int(alpha_max * (0.28 + 0.18 * i))
        pygame.draw.ellipse(s, (22, 36, 48, a), (pad_x, pad_y, max(2, w - 2 * pad_x), max(2, h - 2 * pad_y)))
    return s


def _grass(seed: int) -> pygame.Surface:
    """Painterly emerald-and-moss meadow grass with soft vertical gradient and organic brush dabs."""
    rng = random.Random(seed)
    s = _surface()
    # Multi-stop vertical meadow gradient (warmer sunlit top -> cooler lush bottom)
    for y in range(T):
        u = y / max(1, T - 1)
        r = int(88 - 4 * u)
        g = int(184 - 5 * u)
        b = int(80 - 3 * u)
        pygame.draw.line(s, (r, g, b), (0, y), (T, y))

    # Soft rounded moss & sunlight brush patches
    for _ in range(6):
        bw = rng.randint(8, 15)
        bh = rng.randint(6, 12)
        bx = rng.randrange(0, T - bw + 1)
        by = rng.randrange(0, T - bh + 1)
        col = rng.choice([(78, 168, 72, 110), (118, 208, 92, 95), (104, 198, 86, 100)])
        patch = pygame.Surface((bw, bh), pygame.SRCALPHA)
        pygame.draw.ellipse(patch, col, (0, 0, bw, bh))
        s.blit(patch, (bx, by))

    # Subtle hand-painted grass blade tufts
    for _ in range(3):
        x, y = rng.randrange(5, T - 5), rng.randrange(8, T - 4)
        pygame.draw.line(s, (56, 134, 58), (x, y), (x - 1, y - 3), 1)
        pygame.draw.line(s, (56, 134, 58), (x + 2, y), (x + 3, y - 2), 1)
        pygame.draw.line(s, (148, 224, 104), (x, y - 1), (x, y - 4), 1)
    return s


def _flowers(seed: int) -> pygame.Surface:
    """Lush grass speckled with chunky cel-shaded wildflower clusters."""
    s = _grass(seed)
    rng = random.Random(seed + 101)
    palettes = [
        ((252, 248, 232), (244, 196, 56)),   # cream daisy
        ((255, 224, 78), (222, 146, 36)),    # golden buttercup
        ((248, 144, 182), (255, 228, 118)),  # blossom pink
        ((134, 204, 255), (252, 244, 164)),  # sky bluebell
    ]
    for _ in range(5):
        x, y = rng.randrange(5, T - 5), rng.randrange(7, T - 5)
        petal, core = rng.choice(palettes)
        # Drop shadow & leafy base
        pygame.draw.ellipse(s, (38, 98, 42), (x - 3, y + 1, 6, 3))
        pygame.draw.line(s, (44, 114, 48), (x, y + 2), (x, y - 1), 1)
        # Chunky 4-petal flower with dark rim
        pygame.draw.circle(s, INK, (x, y - 1), 3)
        pygame.draw.circle(s, petal, (x - 1, y - 1), 2)
        pygame.draw.circle(s, petal, (x + 1, y - 1), 2)
        pygame.draw.circle(s, petal, (x, y - 2), 2)
        pygame.draw.circle(s, core, (x, y - 1), 1)
    return s


def _path(seed: int) -> pygame.Surface:
    """Warm golden-tan storybook dirt road with soft vertical gradient and scattered pebbles."""
    rng = random.Random(seed + 202)
    s = _surface()
    for y in range(T):
        u = y / max(1, T - 1)
        r = int(222 - 4 * u)
        g = int(186 - 4 * u)
        b = int(128 - 4 * u)
        pygame.draw.line(s, (r, g, b), (0, y), (T, y))

    # Soft painterly earth wash ellipses
    for _ in range(6):
        w, h = rng.randint(8, 16), rng.randint(6, 11)
        x, y = rng.randrange(0, T - w + 1), rng.randrange(0, T - h + 1)
        col = rng.choice([(208, 168, 112, 90), (240, 210, 152, 90)])
        patch = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(patch, col, (0, 0, w, h))
        s.blit(patch, (x, y))

    # Small rounded sunlit pebbles
    for _ in range(2):
        sx = rng.randrange(5, T - 10)
        sy = rng.randrange(5, T - 8)
        sw, sh = rng.randint(4, 7), rng.randint(3, 5)
        pygame.draw.ellipse(s, (176, 136, 86), (sx, sy + 1, sw, sh))
        pygame.draw.ellipse(s, (238, 212, 162), (sx, sy, sw, sh))
        pygame.draw.line(s, (252, 238, 198), (sx + 1, sy + 1), (sx + sw - 2, sy + 1), 1)
    return s


def _water(phase: int) -> pygame.Surface:
    """Clear turquoise storybook pond water with vertical gradient & soft sunlit ripples."""
    s = _surface()
    for y in range(T):
        u = y / max(1, T - 1)
        r = int(52 - 14 * u)
        g = int(186 - 30 * u)
        b = int(208 - 18 * u)
        pygame.draw.line(s, (r, g, b), (0, y), (T, y))

    # Gentle animated caustic wave arcs
    for row in range(3):
        y = 6 + row * 10
        offset = (phase * 6 + row * 11) % T
        for x0 in (offset - T, offset):
            pygame.draw.line(s, (124, 224, 236), (x0 + 2, y), (x0 + 10, y), 2)
            pygame.draw.line(s, (206, 248, 255), (x0 + 4, y - 1), (x0 + 8, y - 1), 1)
    return s


def _build_tall_tree(style: str, seed: int) -> pygame.Surface:
    """Build a chunky 2.5D stylized tree sprite (40x52) that pops upward over tiles."""
    w, h = 40, 52
    s = _surface(w, h)
    cx = w // 2

    # Palette presets matching the vibrant Nexomon-style towns
    palettes = {
        "emerald": ((28, 86, 56), (46, 134, 72), (82, 182, 86), (144, 224, 112)),
        "teal":    ((24, 78, 72), (38, 124, 108), (66, 172, 146), (126, 218, 186)),
        "amber":   ((126, 54, 34), (192, 92, 42), (236, 146, 54), (255, 206, 98)),
        "blossom": ((132, 52, 88), (206, 96, 136), (244, 148, 182), (255, 208, 224)),
    }
    deep, mid, bright, spec = palettes.get(style, palettes["emerald"])

    # Feathered soft ground shadow ellipse beneath tree trunk & canopy
    sh = _feathered_shadow(30, 12, alpha_max=90)
    s.blit(sh, (cx - 15, h - 13))

    # Chunky 3D bark trunk with shadow side & highlight
    trunk_rect = pygame.Rect(cx - 5, h - 22, 10, 17)
    pygame.draw.rect(s, INK, trunk_rect.inflate(2, 2), border_radius=3)
    pygame.draw.rect(s, (108, 68, 42), trunk_rect, border_radius=2)
    pygame.draw.rect(s, (142, 96, 58), (cx - 4, h - 21, 5, 14), border_radius=2)
    pygame.draw.rect(s, (82, 48, 30), (cx + 1, h - 21, 3, 14), border_radius=1)
    # Flared root nubs
    pygame.draw.rect(s, (92, 56, 34), (cx - 7, h - 8, 4, 3), border_radius=1)
    pygame.draw.rect(s, (78, 46, 28), (cx + 3, h - 8, 4, 3), border_radius=1)

    if style in ("emerald", "teal") and seed % 2 == 1:
        # Stacked blocky-3D pine tree (3 crisp cel-shaded tiers)
        tiers = [
            (h - 20, 17, 13),  # bottom tier (base_y, half_w, tier_h)
            (h - 30, 14, 13),  # middle tier
            (h - 39, 10, 12),  # top crown
        ]
        for base_y, hw, th in tiers:
            pts = [
                (cx, base_y - th),
                (cx + hw, base_y),
                (cx + hw - 4, base_y + 3),
                (cx, base_y + 5),
                (cx - hw + 4, base_y + 3),
                (cx - hw, base_y),
            ]
            pygame.draw.polygon(s, INK, [(x, y + 1) for x, y in pts])
            pygame.draw.polygon(s, deep, pts)
            # Midtone upper slope
            mid_pts = [
                (cx, base_y - th + 1),
                (cx + hw - 2, base_y - 1),
                (cx, base_y + 1),
                (cx - hw + 2, base_y - 1),
            ]
            pygame.draw.polygon(s, mid, mid_pts)
            # Sunlit left slope highlight (top-left light source)
            lite_pts = [
                (cx, base_y - th + 1),
                (cx - 1, base_y),
                (cx - hw + 3, base_y - 1),
            ]
            pygame.draw.polygon(s, bright, lite_pts)
            # Crisp specular ridge line
            pygame.draw.line(s, spec, (cx - 1, base_y - th + 3), (cx - hw // 2, base_y - 3), 2)
    else:
        # Lush chunky rounded-blocky broadleaf/blossom canopy with layered puffs
        blobs = [
            (cx - 9, h - 25, 10, deep),
            (cx + 9, h - 25, 10, deep),
            (cx, h - 23, 12, deep),
            (cx - 10, h - 29, 9, mid),
            (cx + 8, h - 30, 9, mid),
            (cx, h - 34, 11, mid),
            (cx - 5, h - 33, 8, bright),
            (cx - 2, h - 37, 7, bright),
            (cx + 5, h - 34, 5, bright),
        ]
        # Ink silhouette behind all puffs
        for bx, by, br, _ in blobs[:6]:
            pygame.draw.circle(s, INK, (bx, by), br + 2)
        for bx, by, br, col in blobs:
            pygame.draw.circle(s, col, (bx, by), br)
        # Warm top-left specular crown tufts
        pygame.draw.circle(s, spec, (cx - 6, h - 35), 4)
        pygame.draw.circle(s, spec, (cx - 1, h - 39), 3)
        pygame.draw.circle(s, spec, (cx - 10, h - 30), 2)

    return s


def _tree(seed: int) -> pygame.Surface:
    """Compact 32x32 fallback tile (used if TileSet.get('tree', ...) is called directly)."""
    s = _grass(seed)
    tall = _build_tall_tree("emerald", seed)
    scaled = pygame.transform.smoothscale(tall, (T, T))
    s.blit(scaled, (0, 0))
    return s


def _wall() -> pygame.Surface:
    """Warm cream-plaster wall with 3D dark-oak half-timber framing."""
    s = _surface()
    # Warm sunlit stucco fill
    s.fill((236, 220, 192))
    # Subtle blocky plaster shading
    pygame.draw.rect(s, (226, 208, 178), (0, 14, T, 10))
    pygame.draw.rect(s, (244, 232, 208), (0, 0, T, 4))
    # Stone course plinth along lower strip
    pygame.draw.rect(s, (112, 116, 132), (0, 23, T, 9))
    for sx in range(0, T, 8):
        pygame.draw.rect(s, (148, 152, 166), (sx + 1, 24, 6, 7), border_radius=1)
        pygame.draw.line(s, (186, 190, 202), (sx + 2, 25), (sx + 5, 25), 1)
    # Dark oak horizontal beam separating timber & stone
    pygame.draw.rect(s, INK, (0, 21, T, 3))
    pygame.draw.rect(s, (112, 74, 46), (0, 22, T, 2))
    # Subtle mortar line on top
    pygame.draw.line(s, (194, 174, 144), (0, 11), (T, 11), 1)
    return s


def _window() -> pygame.Surface:
    """Recessed 3D-framed window with warm golden interior glow & shutters."""
    s = _wall()
    # Shutters flanking the frame
    pygame.draw.rect(s, INK, (2, 4, 6, 17), border_radius=1)
    pygame.draw.rect(s, (62, 116, 132), (3, 5, 4, 15))
    pygame.draw.rect(s, INK, (24, 4, 6, 17), border_radius=1)
    pygame.draw.rect(s, (62, 116, 132), (25, 5, 4, 15))

    # Recessed outer timber frame
    pygame.draw.rect(s, INK, (7, 3, 18, 18), border_radius=2)
    pygame.draw.rect(s, (124, 80, 46), (8, 4, 16, 16), border_radius=1)
    # Warm sunlit / cozy glowing pane
    pygame.draw.rect(s, (252, 214, 118), (10, 6, 12, 12))
    pygame.draw.rect(s, (255, 240, 178), (10, 6, 12, 5))
    # Glass diagonal shine
    pygame.draw.line(s, (255, 252, 232), (11, 16), (17, 7), 2)
    # Cross mullions
    pygame.draw.line(s, (104, 66, 38), (16, 6), (16, 17), 2)
    pygame.draw.line(s, (104, 66, 38), (10, 12), (21, 12), 2)
    # Projecting 3D window sill
    pygame.draw.rect(s, INK, (6, 19, 20, 4), border_radius=1)
    pygame.draw.rect(s, (192, 168, 138), (7, 20, 18, 2))
    return s


def _roof() -> pygame.Surface:
    """Blocky 3D terracotta shingled roof tile with beveled highlights."""
    s = _surface()
    s.fill((176, 68, 56))
    for row in range(4):
        y = row * 8
        shift = (row % 2) * 8
        for x in range(shift - 8, T + 8, 16):
            # Shingle drop shadow
            pygame.draw.rect(s, (122, 40, 36), (x, y + 5, 15, 3), border_radius=1)
            # Main rounded shingle body
            pygame.draw.rect(s, (196, 82, 66), (x + 1, y, 14, 6), border_radius=2)
            # Top sunlit ridge highlight
            pygame.draw.line(s, (232, 124, 96), (x + 2, y + 1), (x + 13, y + 1), 1)
    return s


def _door() -> pygame.Surface:
    """Heavy arched oak cottage door with stone surround & golden knob."""
    s = _wall()
    # Stone arch surround
    pygame.draw.rect(s, INK, (4, 2, 24, 30), border_top_left_radius=10, border_top_right_radius=10)
    pygame.draw.rect(s, (164, 168, 182), (5, 3, 22, 29), border_top_left_radius=9, border_top_right_radius=9)
    # Wooden door recess
    pygame.draw.rect(s, INK, (7, 5, 18, 27), border_top_left_radius=8, border_top_right_radius=8)
    pygame.draw.rect(s, (138, 86, 48), (8, 6, 16, 26), border_top_left_radius=7, border_top_right_radius=7)
    # Plank seams & highlight
    pygame.draw.line(s, (98, 58, 32), (13, 6), (13, 31), 1)
    pygame.draw.line(s, (98, 58, 32), (18, 6), (18, 31), 1)
    pygame.draw.line(s, (176, 118, 68), (10, 8), (10, 29), 1)
    # Iron strap hinge + golden doorknob
    pygame.draw.rect(s, (56, 62, 76), (8, 12, 6, 2))
    pygame.draw.rect(s, (56, 62, 76), (8, 24, 6, 2))
    pygame.draw.circle(s, INK, (20, 19), 3)
    pygame.draw.circle(s, (248, 212, 82), (20, 19), 2)
    # Sunlit stone threshold step
    pygame.draw.rect(s, (192, 194, 204), (4, 29, 24, 3), border_radius=1)
    return s


def _dummy(seed: int) -> pygame.Surface:
    """Chunky 3D-shaded wooden training dummy with crisp outline."""
    s = _surface()
    # Ground shadow
    pygame.draw.ellipse(s, SHADOW_COL, (7, 24, 18, 6))
    # Wooden stand base
    pygame.draw.rect(s, INK, (10, 23, 12, 5), border_radius=2)
    pygame.draw.rect(s, (136, 92, 52), (11, 24, 10, 3), border_radius=1)
    # Post
    pygame.draw.rect(s, INK, (13, 16, 6, 9))
    pygame.draw.rect(s, (124, 80, 44), (14, 17, 4, 8))
    # Crossbar arms
    pygame.draw.rect(s, INK, (4, 10, 24, 6), border_radius=2)
    pygame.draw.rect(s, (166, 114, 64), (5, 11, 22, 4), border_radius=1)
    pygame.draw.line(s, (208, 156, 94), (6, 12), (25, 12), 1)
    # Stuffed torso
    pygame.draw.rect(s, INK, (9, 9, 14, 12), border_radius=3)
    pygame.draw.rect(s, (202, 148, 92), (10, 10, 12, 10), border_radius=2)
    pygame.draw.rect(s, (166, 116, 66), (17, 10, 5, 10), border_radius=2)
    # Painted bullseye target
    pygame.draw.circle(s, (226, 68, 62), (15, 15), 4)
    pygame.draw.circle(s, (248, 242, 224), (15, 15), 2)
    pygame.draw.circle(s, (226, 68, 62), (15, 15), 1)
    # Wooden head with cap highlight
    pygame.draw.circle(s, INK, (16, 6), 5)
    pygame.draw.circle(s, (218, 172, 114), (16, 6), 4)
    pygame.draw.circle(s, (242, 206, 152), (15, 5), 2)
    return s


def _monster(seed: int) -> pygame.Surface:
    """Crisp anime-chibi Goblin Raider with spiked club & glowing eyes."""
    s = _surface()
    # Ground shadow
    pygame.draw.ellipse(s, SHADOW_COL, (6, 24, 20, 7))
    # Spiked wooden club held raised
    pygame.draw.rect(s, INK, (22, 8, 6, 14), border_radius=2)
    pygame.draw.rect(s, (132, 88, 48), (23, 9, 4, 12), border_radius=1)
    pygame.draw.rect(s, (192, 202, 218), (22, 8, 6, 4), border_radius=1)
    # Legs
    pygame.draw.rect(s, INK, (10, 20, 6, 7), border_radius=2)
    pygame.draw.rect(s, INK, (16, 20, 6, 7), border_radius=2)
    pygame.draw.rect(s, (88, 58, 40), (11, 21, 4, 5), border_radius=1)
    pygame.draw.rect(s, (88, 58, 40), (17, 21, 4, 5), border_radius=1)
    # Armored crimson tunic
    pygame.draw.rect(s, INK, (8, 13, 16, 10), border_radius=3)
    pygame.draw.rect(s, (168, 56, 52), (9, 14, 14, 8), border_radius=2)
    pygame.draw.rect(s, (206, 84, 72), (9, 14, 9, 4), border_radius=1)
    # Gold belt buckle
    pygame.draw.rect(s, (242, 198, 74), (13, 19, 6, 2))
    # Pointed goblin ears with ink outline
    pygame.draw.polygon(s, INK, [(4, 8), (11, 5), (11, 13)])
    pygame.draw.polygon(s, INK, [(28, 8), (21, 5), (21, 13)])
    pygame.draw.polygon(s, (92, 174, 76), [(6, 8), (11, 6), (11, 11)])
    pygame.draw.polygon(s, (92, 174, 76), [(26, 8), (21, 6), (21, 11)])
    # Head with cel-shaded highlight
    pygame.draw.circle(s, INK, (16, 9), 7)
    pygame.draw.circle(s, (88, 164, 72), (16, 9), 6)
    pygame.draw.circle(s, (124, 206, 92), (14, 7), 4)
    # Glowing amber eyes
    pygame.draw.ellipse(s, (28, 30, 38), (11, 8, 4, 3))
    pygame.draw.ellipse(s, (28, 30, 38), (17, 8, 4, 3))
    pygame.draw.circle(s, (255, 224, 68), (13, 9), 1)
    pygame.draw.circle(s, (255, 224, 68), (19, 9), 1)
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
        self.water = [_water(i) for i in range(4)]

        # Tall 2.5D overlapping tree canopies (40x52) for the depth-sorted renderer
        self.tall_trees: dict[str, list[pygame.Surface]] = {
            "emerald": [_build_tall_tree("emerald", 0), _build_tall_tree("emerald", 1)],
            "teal":    [_build_tall_tree("teal", 0), _build_tall_tree("teal", 1)],
            "amber":   [_build_tall_tree("amber", 0)],
            "blossom": [_build_tall_tree("blossom", 0)],
        }

    def get(self, name: str, x: int, y: int, t: float) -> pygame.Surface:
        """Picture for tile `name` at map position (x, y) at game time t."""
        if name == "water":
            phase = (int(t * 2.5) + (x + y)) % len(self.water)
            return self.water[phase]
        options = self.variants[name]
        return options[(x * 31 + y * 17) % len(options)]

    def get_tall_tree(self, x: int, y: int) -> pygame.Surface:
        """Return a tall 2.5D overlapping tree sprite with subtle Nexomon-style color variety."""
        h = (x * 73 + y * 41) % 100
        if h < 10:
            group = self.tall_trees["amber"]
        elif h < 17:
            group = self.tall_trees["blossom"]
        elif h < 34:
            group = self.tall_trees["teal"]
        else:
            group = self.tall_trees["emerald"]
        return group[(x * 13 + y * 7) % len(group)]
