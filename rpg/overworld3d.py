"""High-contrast 3D Tilt-Shift Diorama Overworld renderer (Octopath / Tunic / Death's Door style).

Uses the lightweight software 3D renderer (`rpg/render3d.py`) so the overworld
visually matches the 3D Floating Tactical Battle Board, with:
- 45-degree isometric-angled 3D camera (mouse-drag orbit + scroll-wheel zoom)
- Floating stone-and-moss archipelago foundation with glowing misty void backdrop
- Stylized geometric 3D pine/crystal trees, pitched-roof cottages, cobblestones & pond foam
- Emissive Runic Obelisk, flickering warm stone braziers, and crystal clusters
- 3D chibi party trailing in a single-file formation behind the lead character
- Red sight-cone beneath the Goblin Raider patrol
- Tilt-shift depth-of-field fog/vignette & drifting golden fireflies
"""
from __future__ import annotations

import math

import pygame

from .player import Player
from .render3d import (
    Camera3D,
    Face3D,
    box_faces,
    build_chess_piece_faces,
    frustum_faces,
    sphere_faces,
)
from .settings import VIEW_H, VIEW_W
from .status import CharacterSheet
from .tilemap import TileMap

BUILDING_TILES = {"wall", "window", "roof", "door"}


class Overworld3D:
    """Interactive 3D tilt-shift diorama overworld rendered over the TileMap grid."""

    def __init__(self, world: TileMap) -> None:
        self.world = world
        self.yaw = 0.56
        self.pitch = 0.62
        self.distance = 13.8
        self.camera = Camera3D(
            yaw=self.yaw,
            pitch=self.pitch,
            distance=self.distance,
            fov=540.0,
            center_x=VIEW_W * 0.5,
            center_y=VIEW_H * 0.5 + 14.0,
        )
        self._dragging = False
        self._last_pos = (0, 0)
        # Breadcrumb trail so party members trail in a crisp single-file formation
        sx, sy = world.spawn
        self._trail: list[tuple[float, float]] = [(float(sx) - i * 0.01, float(sy) + i * 0.85) for i in range(48)]
        self._sky_surface = self._build_void_backdrop(VIEW_W, VIEW_H)
        self._glow_cache: dict[tuple[int, tuple[int, int, int]], pygame.Surface] = {}
        self._fireflies: list[tuple[float, float, float, float]] = [
            ((i * 83.3) % VIEW_W, (i * 47.9) % VIEW_H, 0.35 + (i % 4) * 0.2, 1.0 + (i % 3) * 0.5)
            for i in range(26)
        ]

    @staticmethod
    def _build_void_backdrop(w: int, h: int) -> pygame.Surface:
        """Atmospheric twilight void gradient with soft vignette matching the battle arena."""
        surf = pygame.Surface((w, h))
        for y in range(h):
            u = y / max(1, h - 1)
            r = int(16 + 22 * u)
            g = int(22 + 26 * u)
            b = int(42 + 34 * (1.0 - abs(u - 0.55) * 1.4))
            pygame.draw.line(surf, (r, g, max(28, min(92, b))), (0, y), (w, y))
        vig = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(0, h, 2):
            a = int(68 * ((abs(y - h * 0.5) / (h * 0.5)) ** 2.2))
            if a > 0:
                pygame.draw.line(vig, (6, 8, 18, a), (0, y), (w, y), 2)
        surf.blit(vig, (0, 0))
        return surf

    def _get_glow(self, radius: int, color: tuple[int, int, int]) -> pygame.Surface:
        key = (radius, color)
        surf = self._glow_cache.get(key)
        if surf is None:
            size = radius * 2
            surf = pygame.Surface((size, size), pygame.SRCALPHA)
            for r in range(radius, 0, -4):
                alpha = int(52 * (1.0 - r / radius) ** 1.7)
                pygame.draw.circle(surf, (*color, alpha), (radius, radius), r)
            self._glow_cache[key] = surf
        return surf

    # -- camera input --------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> bool:
        """Handle mouse-drag orbit & scroll-wheel zoom. Returns True if consumed."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 2, 3):
            self._dragging = True
            self._last_pos = event.pos
            return event.button in (2, 3)
        if event.type == pygame.MOUSEBUTTONUP and event.button in (1, 2, 3):
            self._dragging = False
            return False
        if event.type == pygame.MOUSEMOTION and self._dragging:
            dx = event.pos[0] - self._last_pos[0]
            dy = event.pos[1] - self._last_pos[1]
            self._last_pos = event.pos
            self.yaw += dx * 0.010
            self.pitch = max(0.38, min(1.18, self.pitch + dy * 0.008))
            return True
        if event.type == pygame.MOUSEWHEEL:
            self.distance = max(8.5, min(21.0, self.distance - event.y * 0.85))
            return True
        return False

    # -- party breadcrumb formation ------------------------------------------
    def update_trail(self, player: Player) -> None:
        px, py = player.draw_position()
        hx, hy = self._trail[0]
        if math.hypot(px - hx, py - hy) >= 0.08:
            self._trail.insert(0, (px, py))
            if len(self._trail) > 64:
                self._trail.pop()

    # -- 3D geometry helpers -------------------------------------------------
    def _world_pt(self, gx: float, gy: float, z: float, ox: float, oy: float) -> tuple[float, float, float]:
        return (gx - ox, gy - oy, z)

    def _add_stylized_tree(self, faces: list[Face3D], wx: float, wy: float, x: int, y: int, t: float) -> None:
        """Geometric 3D pine / crystal-leaf tree with two-tone sunlit/teal shading."""
        sway = math.sin(t * 1.4 + x * 0.7 + y * 0.5) * 0.03
        h = (x * 73 + y * 41) % 100
        # Bark trunk
        faces.extend(box_faces(wx - 0.12, wy - 0.12, 0.0, wx + 0.12, wy + 0.12, 0.48, (112, 74, 48), (78, 50, 34)))
        if h < 18:
            # Crystal-leaf amber/cyan accent tree
            c1 = (232, 148, 66) if h < 10 else (84, 212, 224)
            c2 = (176, 86, 48) if h < 10 else (46, 144, 174)
            faces.extend(frustum_faces(wx + sway, wy, 0.42, 0.96, 0.48, 0.16, 6, c2, top_color=c1))
            faces.extend(frustum_faces(wx + sway * 1.4, wy, 0.88, 1.42, 0.36, 0.0, 6, c1))
        else:
            # Rich two-tone geometric pine (warm sunlit green top, cool teal shadow tiers)
            faces.extend(frustum_faces(wx + sway * 0.5, wy, 0.40, 0.88, 0.54, 0.18, 6, (34, 108, 92), top_color=(82, 188, 106)))
            faces.extend(frustum_faces(wx + sway, wy, 0.78, 1.24, 0.44, 0.12, 6, (44, 132, 102), top_color=(112, 212, 118)))
            faces.extend(frustum_faces(wx + sway * 1.5, wy, 1.12, 1.58, 0.32, 0.0, 6, (88, 198, 112)))

    def _add_obelisk(self, faces: list[Face3D], wx: float, wy: float, t: float) -> tuple[float, float, float]:
        """Glowing cyan Runic Obelisk landmark."""
        faces.extend(box_faces(wx - 0.36, wy - 0.36, 0.0, wx + 0.36, wy + 0.36, 0.24, (132, 142, 162), (76, 82, 102)))
        faces.extend(frustum_faces(wx, wy, 0.24, 1.55, 0.26, 0.14, 4, (62, 74, 98), top_color=(118, 138, 164)))
        bob = 0.06 * math.sin(t * 2.8)
        faces.extend(frustum_faces(wx, wy, 1.62 + bob, 2.02 + bob, 0.14, 0.0, 4, (112, 238, 255)))
        return (wx, wy, 1.55)

    def _add_brazier(self, faces: list[Face3D], wx: float, wy: float) -> tuple[float, float, float]:
        """Flickering warm amber stone brazier/lantern."""
        faces.extend(box_faces(wx - 0.14, wy - 0.14, 0.0, wx + 0.14, wy + 0.14, 0.56, (148, 142, 134), (82, 82, 98)))
        faces.extend(box_faces(wx - 0.18, wy - 0.18, 0.56, wx + 0.18, wy + 0.18, 0.68, (186, 174, 152), (96, 92, 102)))
        faces.extend(sphere_faces(wx, wy, 0.80, 0.12, (255, 198, 86), sides=6))
        return (wx, wy, 0.80)

    def draw(
        self,
        surface: pygame.Surface,
        player: Player,
        roster: list[CharacterSheet],
        t: float,
    ) -> None:
        self.update_trail(player)
        surface.blit(self._sky_surface, (0, 0))

        ox, oy = player.draw_position()
        ox += 0.5
        oy += 0.5
        self.camera.set_pose(
            yaw=self.yaw,
            pitch=self.pitch,
            distance=self.distance,
            fov=540.0,
            center_x=VIEW_W * 0.5,
            center_y=VIEW_H * 0.5 + 16.0,
            target=(0.0, 0.0, 0.35),
        )

        # Compact visible 3D diorama island window centered around the player
        rad_x, rad_y = 9, 7
        fx0 = max(0, int(ox) - rad_x)
        fx1 = min(self.world.width - 1, int(ox) + rad_x)
        fy0 = max(0, int(oy) - rad_y)
        fy1 = min(self.world.height - 1, int(oy) + rad_y)

        # 1. Thick floating stone archipelago foundation slab beneath the visible slice
        island_faces: list[Face3D] = []
        ix0, iy0 = fx0 - ox - 0.25, fy0 - oy - 0.25
        ix1, iy1 = fx1 + 1 - ox + 0.25, fy1 + 1 - oy + 0.25
        island_faces.extend(box_faces(ix0, iy0, -0.58, ix1, iy1, -0.08, (64, 72, 92), (52, 56, 74), (36, 40, 54)))
        island_faces.extend(box_faces(ix0 + 0.65, iy0 + 0.65, -1.25, ix1 - 0.65, iy1 - 0.65, -0.58, (46, 48, 66), (38, 40, 58), (28, 30, 44)))
        self.camera.render_faces(surface, island_faces)

        # 2. Sculpted 3D terrain tiles, cottages, trees, emissive landmarks & crystal clusters
        world_faces: list[Face3D] = []
        glows: list[tuple[tuple[float, float, float], int, tuple[int, int, int]]] = []
        enemy_patrols: list[tuple[float, float]] = []

        for gy in range(fy0, fy1 + 1):
            for gx in range(fx0, fx1 + 1):
                tile = self.world.grid[gy][gx]
                wx0, wy0 = gx - ox, gy - oy
                wx1, wy1 = wx0 + 1.0, wy0 + 1.0
                wxc, wyc = wx0 + 0.5, wy0 + 0.5
                light_sq = (gx + gy) % 2 == 0

                if tile == "water":
                    world_faces.extend(box_faces(wx0, wy0, -0.22, wx1, wy1, -0.09,
                                                 top_color=(42, 168, 198), side_color=(28, 108, 142)))
                elif tile == "path":
                    top = (212, 184, 142) if light_sq else (198, 170, 128)
                    world_faces.extend(box_faces(wx0 + 0.02, wy0 + 0.02, -0.08, wx1 - 0.02, wy1 - 0.02, 0.03,
                                                 top_color=top, side_color=(128, 104, 78), edge_color=(148, 126, 96)))
                else:
                    top = (76, 164, 96) if light_sq else (64, 146, 86)
                    world_faces.extend(box_faces(wx0, wy0, -0.08, wx1, wy1, 0.0,
                                                 top_color=top, side_color=(46, 96, 66)))

                if tile == "flowers":
                    world_faces.extend(box_faces(wxc - 0.16, wyc - 0.10, 0.0, wxc - 0.02, wyc + 0.04, 0.08, (252, 224, 96)))
                    world_faces.extend(box_faces(wxc + 0.06, wyc + 0.02, 0.0, wxc + 0.20, wyc + 0.16, 0.09, (248, 148, 196)))
                elif tile == "tree":
                    self._add_stylized_tree(world_faces, wxc, wyc, gx, gy, t)
                elif tile in ("wall", "window", "door"):
                    world_faces.extend(box_faces(wx0, wy0, 0.0, wx1, wy1, 0.96,
                                                 top_color=(224, 212, 188), side_color=(196, 180, 154), edge_color=(102, 84, 68)))
                    if tile == "window":
                        world_faces.extend(box_faces(wx0 + 0.24, wy1 - 0.02, 0.34, wx1 - 0.24, wy1 + 0.05, 0.72, (255, 224, 124)))
                        glows.append(((wxc, wy1 + 0.05, 0.52), 28, (255, 204, 98)))
                    elif tile == "door":
                        world_faces.extend(box_faces(wx0 + 0.24, wy1 - 0.02, 0.0, wx1 - 0.24, wy1 + 0.05, 0.68, (132, 84, 48)))
                elif tile == "roof":
                    world_faces.extend(box_faces(wx0 - 0.04, wy0 - 0.04, 0.88, wx1 + 0.04, wy1 + 0.04, 1.44,
                                                 top_color=(188, 72, 62), side_color=(128, 46, 42), edge_color=(96, 36, 34)))
                elif tile == "dummy":
                    world_faces.extend(build_chess_piece_faces(wxc, wyc, 0.0, "dummy", is_dummy=True, scale=0.88))
                elif tile == "monster":
                    bob = 0.03 * abs(math.sin(t * 2.6 + gx))
                    world_faces.extend(build_chess_piece_faces(wxc, wyc, bob, "monster", is_monster=True, scale=0.90))
                    enemy_patrols.append((wxc, wyc))

                # Emissive landmark props anchored cleanly around Starting Town crossroads
                if (gx, gy) == (16, 13):
                    gp = self._add_obelisk(world_faces, wxc, wyc, t)
                    glows.append((gp, 44, (86, 228, 255)))
                elif (gx, gy) in ((12, 7), (19, 7)):
                    gp = self._add_brazier(world_faces, wxc, wyc)
                    glows.append((gp, 32, (255, 192, 82)))
                elif (gx, gy) == (10, 14):
                    world_faces.extend(frustum_faces(wxc, wyc, 0.0, 0.52, 0.16, 0.0, 5, (108, 234, 255)))
                    glows.append(((wxc, wyc, 0.32), 26, (92, 224, 255)))

        self.camera.render_faces(surface, world_faces)

        # Red sight-cones beneath Goblin Raider patrols
        for ex, ey in enemy_patrols:
            pts = [
                self.camera.project((ex, ey, 0.02))[:2],
                self.camera.project((ex - 0.85, ey + 1.45, 0.02))[:2],
                self.camera.project((ex + 0.85, ey + 1.45, 0.02))[:2],
            ]
            cone = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
            pygame.draw.polygon(cone, (238, 62, 72, 62), pts)
            pygame.draw.polygon(cone, (255, 96, 98, 135), pts, 1)
            surface.blit(cone, (0, 0))

        # 3. 3D Chibi Party trailing behind lead character in single-file formation
        party_faces: list[Face3D] = []
        trail_spacing = 10
        lead_sheet = player.status
        ordered_party = [lead_sheet] + [s for s in roster if s is not lead_sheet]
        for idx, sheet in enumerate(ordered_party[:4]):
            if idx == 0:
                tx, ty = 0.0, 0.0
            else:
                ti = min(len(self._trail) - 1, idx * trail_spacing)
                px_t, py_t = self._trail[ti]
                tx, ty = px_t + 0.5 - ox, py_t + 0.5 - oy
            bob = 0.04 * abs(math.sin(t * 5.0 - idx)) if (player.moving or idx == 0) else 0.0
            # Soft contact shadow beneath each party member
            sh_pt = self.camera.project((tx, ty, 0.02))
            sh_s = pygame.Surface((26, 12), pygame.SRCALPHA)
            pygame.draw.ellipse(sh_s, (14, 22, 34, 118), (0, 0, 26, 12))
            surface.blit(sh_s, (int(sh_pt[0]) - 13, int(sh_pt[1]) - 6))
            party_faces.extend(build_chess_piece_faces(tx, ty, bob, sheet.class_id, scale=0.86))
        self.camera.render_faces(surface, party_faces)

        # 4. Real colored emissive point-light glows & drifting golden fireflies
        for pos3, rad, col in glows:
            sx, sy, depth = self.camera.project(pos3)
            if depth > 0.45:
                g = self._get_glow(rad, col)
                surface.blit(g, (int(sx) - rad, int(sy) - rad))

        for i, (bx, by, spd, rad) in enumerate(self._fireflies):
            px = int((bx + math.sin(t * 0.8 + i) * 16) % VIEW_W)
            py = int((by - t * spd * 14) % VIEW_H)
            pulse = 110 + int(90 * math.sin(t * 3.0 + i))
            dot = pygame.Surface((6, 6), pygame.SRCALPHA)
            pygame.draw.circle(dot, (255, 224, 122, pulse), (3, 3), max(1, int(rad)))
            surface.blit(dot, (px, py))

        # 5. Subtle tilt-shift depth-of-field atmospheric fog band at far top edge
        haze = pygame.Surface((VIEW_W, 68), pygame.SRCALPHA)
        for hy in range(68):
            a = int(84 * ((1.0 - hy / 68.0) ** 1.9))
            pygame.draw.line(haze, (18, 24, 46, a), (0, hy), (VIEW_W, hy))
        surface.blit(haze, (0, 0))
