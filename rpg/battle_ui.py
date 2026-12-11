"""2.5D inward-facing chess-arena battle UI for Pygame (8x8+ multi-unit strategy).

Features:
- Pre-battle Strategy Phase: position/swap all party members in the bottom
  half of the 8x8 board to counter the visible enemy formation.
- Multi-unit combat: party members & monsters fight alongside each other in
  Agility turn order with yellow silhouette + slow jump on the active unit.
- Live orange area previews for directional skills (Horizontal/Vertical Slash).
"""
from __future__ import annotations

import math

import pygame

from .battle import (
    BASIC_ATTACK_STAMINA_COST,
    MOVE_STAMINA_COST,
    BattleState,
    Combatant,
)
from .settings import VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .status_ui import (
    ACCENT_BLUE,
    ACCENT_GREEN,
    ACCENT_RED,
    BORDER_INNER,
    CARD_BG,
    PANEL_BG,
    PANEL_INNER,
    ROW_HOVER,
    STAR_GOLD,
    TEXT_DIM,
    TEXT_MUTED,
    TEXT_PRIMARY,
    draw_star_text,
)

# Center inward-receding 2.5D perspective chessboard bounds (8x8+ friendly)
TOP_LEFT = (214.0, 56.0)
TOP_RIGHT = (426.0, 56.0)
BOT_LEFT = (152.0, 328.0)
BOT_RIGHT = (488.0, 328.0)
SLAB_THICKNESS = 14

YELLOW_TURN = (255, 224, 56)

PIECE_PALETTES = {
    "mage": ((64, 118, 224), (36, 68, 152), (144, 212, 255), (238, 206, 108)),
    "warrior": ((204, 72, 64), (128, 38, 36), (242, 168, 148), (232, 192, 86)),
    "rogue": ((86, 72, 116), (48, 40, 68), (178, 164, 218), (218, 76, 104)),
    "ranger": ((62, 148, 88), (36, 94, 54), (156, 224, 168), (232, 196, 84)),
    "assassin": ((74, 78, 108), (40, 42, 64), (168, 174, 216), (212, 74, 96)),
    "tank": ((104, 134, 154), (58, 80, 98), (186, 212, 232), (232, 194, 84)),
    "dummy": ((178, 128, 78), (112, 74, 42), (224, 178, 124), (214, 68, 62)),
    "monster": ((136, 56, 52), (82, 30, 30), (206, 102, 92), (242, 206, 74)),
}


def jump_height(anim_time: float, amplitude: float = 8.0, speed: float = 1.6) -> float:
    """Smooth, very slow vertical jump curve (0..amplitude px) for turn cue."""
    return amplitude * (math.sin(anim_time * speed) ** 2)


def _point_in_quad(px: float, py: float, quad: list[tuple[float, float]]) -> bool:
    """Return True if (px, py) lies inside convex 4-point polygon `quad`."""
    sign: int | None = None
    for i in range(4):
        x1, y1 = quad[i]
        x2, y2 = quad[(i + 1) % 4]
        cross = (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)
        if abs(cross) < 1e-6:
            continue
        cur = 1 if cross > 0 else -1
        if sign is None:
            sign = cur
        elif sign != cur:
            return False
    return True


def _wrap(font: pygame.font.Font, text: str, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if font.size(trial)[0] <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _build_chess_piece_surface(
    class_id: str,
    is_dummy: bool = False,
    is_monster: bool = False,
    gender: str = "male",
) -> pygame.Surface:
    """Render a 3D-shaded chess piece figure onto a 64x78 transparent surface."""
    s = pygame.Surface((64, 78), pygame.SRCALPHA)
    key = "dummy" if is_dummy else ("monster" if is_monster else class_id)
    mid, dark, hi, accent = PIECE_PALETTES.get(key, PIECE_PALETTES["mage"])
    cx = 32
    base_y = 64

    ped_dark = (52, 42, 34) if is_dummy else ((62, 30, 32) if is_monster else (42, 48, 66))
    ped_mid = (84, 66, 52) if is_dummy else ((104, 46, 48) if is_monster else (72, 82, 108))
    ped_hi = (124, 98, 76) if is_dummy else ((162, 82, 78) if is_monster else (124, 140, 178))
    pygame.draw.ellipse(s, ped_dark, (cx - 17, base_y - 4, 34, 12))
    pygame.draw.rect(s, ped_dark, (cx - 17, base_y - 7, 34, 9))
    pygame.draw.rect(s, ped_mid, (cx - 16, base_y - 7, 22, 8))
    pygame.draw.ellipse(s, ped_mid, (cx - 17, base_y - 11, 34, 11))
    pygame.draw.ellipse(s, ped_hi, (cx - 14, base_y - 10, 26, 8), 1)
    pygame.draw.ellipse(s, accent, (cx - 11, base_y - 9, 22, 6), 1)

    if is_dummy:
        pygame.draw.rect(s, dark, (cx - 4, base_y - 18, 8, 12))
        pygame.draw.rect(s, mid, (cx - 3, base_y - 18, 4, 12))
        pygame.draw.rect(s, dark, (cx - 17, base_y - 36, 34, 6), border_radius=2)
        pygame.draw.rect(s, hi, (cx - 16, base_y - 36, 26, 2), border_radius=1)
        pygame.draw.rect(s, dark, (cx - 10, base_y - 41, 20, 25), border_radius=4)
        pygame.draw.rect(s, mid, (cx - 10, base_y - 41, 14, 24), border_radius=4)
        pygame.draw.rect(s, hi, (cx - 9, base_y - 40, 5, 21), border_radius=2)
        pygame.draw.circle(s, accent, (cx, base_y - 29), 6)
        pygame.draw.circle(s, (242, 236, 224), (cx, base_y - 29), 3)
        pygame.draw.circle(s, accent, (cx, base_y - 29), 1)
        pygame.draw.circle(s, dark, (cx, base_y - 50), 8)
        pygame.draw.circle(s, mid, (cx - 1, base_y - 50), 7)
        pygame.draw.circle(s, hi, (cx - 3, base_y - 53), 3)
        return s

    if is_monster:
        body_pts = [(cx - 13, base_y - 8), (cx + 13, base_y - 8), (cx + 10, base_y - 35), (cx - 10, base_y - 35)]
        pygame.draw.polygon(s, dark, body_pts)
        pygame.draw.polygon(s, mid, [(cx - 13, base_y - 8), (cx + 4, base_y - 8), (cx + 2, base_y - 35), (cx - 10, base_y - 35)])
        pygame.draw.polygon(s, hi, [(cx - 11, base_y - 9), (cx - 4, base_y - 9), (cx - 4, base_y - 34), (cx - 8, base_y - 34)])
        pygame.draw.rect(s, accent, (cx - 10, base_y - 23, 20, 3))
        pygame.draw.polygon(s, (108, 72, 42), [(cx + 12, base_y - 12), (cx + 16, base_y - 12), (cx + 20, base_y - 46), (cx + 13, base_y - 46)])
        pygame.draw.circle(s, (176, 184, 198), (cx + 18, base_y - 42), 2)
        pygame.draw.circle(s, (176, 184, 198), (cx + 14, base_y - 36), 2)
        g_dark, g_mid, g_hi = (58, 112, 48), (94, 164, 74), (144, 212, 116)
        pygame.draw.polygon(s, g_dark, [(cx - 16, base_y - 47), (cx - 7, base_y - 51), (cx - 7, base_y - 41)])
        pygame.draw.polygon(s, g_mid, [(cx + 16, base_y - 47), (cx + 7, base_y - 51), (cx + 7, base_y - 41)])
        pygame.draw.circle(s, g_dark, (cx, base_y - 45), 9)
        pygame.draw.circle(s, g_mid, (cx - 1, base_y - 45), 8)
        pygame.draw.circle(s, g_hi, (cx - 3, base_y - 48), 3)
        pygame.draw.circle(s, (255, 224, 56), (cx - 3, base_y - 45), 2)
        pygame.draw.circle(s, (255, 224, 56), (cx + 3, base_y - 45), 2)
        return s

    body_pts = [(cx - 12, base_y - 8), (cx + 12, base_y - 8), (cx + 8, base_y - 37), (cx - 8, base_y - 37)]
    pygame.draw.polygon(s, dark, body_pts)
    mid_pts = [(cx - 12, base_y - 8), (cx + 4, base_y - 8), (cx + 2, base_y - 37), (cx - 8, base_y - 37)]
    pygame.draw.polygon(s, mid, mid_pts)
    hi_pts = [(cx - 11, base_y - 9), (cx - 4, base_y - 9), (cx - 3, base_y - 36), (cx - 7, base_y - 36)]
    pygame.draw.polygon(s, hi, hi_pts)

    if gender == "female":
        pygame.draw.polygon(
            s, mid,
            [(cx - 14, base_y - 8), (cx + 14, base_y - 8), (cx + 9, base_y - 20), (cx - 9, base_y - 20)],
        )
    pygame.draw.rect(s, accent, (cx - 9, base_y - 24, 18, 3), border_radius=1)

    if class_id == "mage":
        pygame.draw.line(s, (124, 84, 48), (cx + 13, base_y - 9), (cx + 15, base_y - 54), 3)
        pygame.draw.circle(s, hi, (cx + 15, base_y - 56), 4)
        pygame.draw.circle(s, (245, 250, 255), (cx + 14, base_y - 57), 2)
    elif class_id == "warrior":
        pygame.draw.polygon(
            s, (206, 214, 228),
            [(cx + 12, base_y - 22), (cx + 16, base_y - 22), (cx + 15, base_y - 55), (cx + 13, base_y - 58)],
        )
        pygame.draw.rect(s, accent, (cx + 9, base_y - 23, 10, 3))
    elif class_id in ("assassin", "rogue"):
        pygame.draw.line(s, (196, 204, 220), (cx - 12, base_y - 22), (cx - 18, base_y - 38), 2)
        pygame.draw.line(s, (196, 204, 220), (cx + 12, base_y - 22), (cx + 18, base_y - 38), 2)
    elif class_id == "ranger":
        pygame.draw.arc(s, (148, 102, 54), (cx + 8, base_y - 50, 14, 34), -math.pi / 2, math.pi / 2, 3)
        pygame.draw.line(s, (216, 212, 198), (cx + 15, base_y - 49), (cx + 15, base_y - 17), 1)
        pygame.draw.rect(s, (112, 74, 42), (cx - 14, base_y - 38, 5, 14), border_radius=1)
    elif class_id == "tank":
        pygame.draw.rect(s, dark, (cx - 16, base_y - 34, 13, 21), border_radius=3)
        pygame.draw.rect(s, mid, (cx - 16, base_y - 34, 10, 20), border_radius=3)
        pygame.draw.rect(s, accent, (cx - 14, base_y - 31, 9, 14), 1, border_radius=2)

    skin = (238, 198, 158)
    skin_shadow = (196, 152, 118)
    pygame.draw.circle(s, skin_shadow, (cx, base_y - 45), 8)
    pygame.draw.circle(s, skin, (cx - 1, base_y - 45), 7)
    pygame.draw.circle(s, (28, 30, 42), (cx - 3, base_y - 45), 1)
    pygame.draw.circle(s, (28, 30, 42), (cx + 2, base_y - 45), 1)

    if class_id == "mage":
        pygame.draw.ellipse(s, dark, (cx - 12, base_y - 52, 24, 6))
        pygame.draw.polygon(s, mid, [(cx - 9, base_y - 50), (cx + 9, base_y - 50), (cx, base_y - 68)])
        pygame.draw.polygon(s, hi, [(cx - 8, base_y - 50), (cx - 2, base_y - 50), (cx, base_y - 66)])
    elif class_id == "warrior":
        pygame.draw.arc(s, (186, 194, 210), (cx - 9, base_y - 54, 18, 16), 0, math.pi, 4)
        pygame.draw.polygon(s, accent, [(cx - 2, base_y - 54), (cx + 2, base_y - 54), (cx + 1, base_y - 64), (cx - 3, base_y - 62)])
    elif class_id in ("assassin", "rogue"):
        pygame.draw.arc(s, dark, (cx - 10, base_y - 56, 20, 18), 0, math.pi, 5)
        pygame.draw.polygon(s, mid, [(cx - 9, base_y - 48), (cx, base_y - 59), (cx + 9, base_y - 48)])
        pygame.draw.rect(s, accent, (cx - 7, base_y - 41, 14, 3))
    elif class_id == "ranger":
        pygame.draw.polygon(s, mid, [(cx - 10, base_y - 49), (cx + 10, base_y - 49), (cx - 2, base_y - 61)])
        pygame.draw.line(s, accent, (cx - 4, base_y - 57), (cx - 12, base_y - 65), 2)
    elif class_id == "tank":
        pygame.draw.rect(s, mid, (cx - 9, base_y - 56, 18, 7), border_radius=1)
        for bx in (-9, -3, 3):
            pygame.draw.rect(s, hi, (cx + bx, base_y - 61, 5, 5))
    return s


def _make_outline_surface(piece_surf: pygame.Surface, color: tuple[int, int, int]) -> pygame.Surface:
    """Create a 2px-dilated silhouette surface in `color` for crisp turn outlines."""
    w, h = piece_surf.get_size()
    out = pygame.Surface((w + 6, h + 6), pygame.SRCALPHA)
    mask = pygame.mask.from_surface(piece_surf)
    sil = mask.to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
    for dx in (-2, -1, 0, 1, 2):
        for dy in (-2, -1, 0, 1, 2):
            if dx * dx + dy * dy <= 5:
                out.blit(sil, (3 + dx, 3 + dy))
    return out


class BattleScreen:
    """Interactive 2.5D inward-facing chess-arena UI with Strategy Placement."""

    def __init__(self, battle: BattleState, sprites: PlayerSprites) -> None:
        self.battle = battle
        self.sprites = sprites
        self.anim_time = 0.0
        self.skill_menu_open = False
        self.selected_skill_idx = 0
        self.selected_place_idx = 0
        self.selected_target_id: str | None = None
        self.exit_requested = False
        self.reset_requested = False

        self._font_lg = pygame.font.Font(None, 23)
        self._font_md = pygame.font.Font(None, 19)
        self._font_sm = pygame.font.Font(None, 16)

        self._exit_rect = pygame.Rect(VIEW_W - 98, 9, 88, 26)
        card_w = 116
        gap = 7
        ax = 16
        self._action_rects: list[tuple[str, pygame.Rect]] = []
        for idx, key in enumerate(("attack", "skills", "guard", "analyze", "end_turn")):
            self._action_rects.append((key, pygame.Rect(ax + idx * (card_w + gap), 382, card_w, 52)))

        self._place_card_rects: list[pygame.Rect] = []
        self._start_battle_rect = pygame.Rect(482, 384, 142, 46)
        self._skill_rects: list[pygame.Rect] = []
        self._skill_back_rect = pygame.Rect(532, 360, 92, 18)
        self._rematch_rect = pygame.Rect(160, 416, 152, 36)
        self._finish_exit_rect = pygame.Rect(328, 416, 164, 36)

        self._piece_surfs: dict[str, pygame.Surface] = {}
        self._outline_surfs: dict[str, pygame.Surface] = {}
        for c in battle.combatants:
            surf = _build_chess_piece_surface(
                c.sheet.class_id,
                is_dummy=c.is_dummy,
                is_monster=(not c.is_player and not c.is_dummy),
                gender=c.sheet.gender if c.is_player else "male",
            )
            self._piece_surfs[c.id] = surf
            self._outline_surfs[c.id] = _make_outline_surface(surf, YELLOW_TURN)

    @property
    def placement_unit(self) -> Combatant:
        units = self.battle.player_units
        if not units:
            return self.battle.player_combatant
        return units[self.selected_place_idx % len(units)]

    def current_target(self, actor: Combatant) -> Combatant | None:
        enemies = self.battle.enemy_units
        if not enemies:
            return None
        if self.selected_target_id:
            for e in enemies:
                if e.id == self.selected_target_id:
                    return e
        nearest = self.battle.nearest_opponent(actor)
        if nearest:
            self.selected_target_id = nearest.id
        return nearest

    def cycle_target(self) -> None:
        enemies = self.battle.enemy_units
        if not enemies:
            self.selected_target_id = None
            return
        cur_idx = 0
        for i, e in enumerate(enemies):
            if e.id == self.selected_target_id:
                cur_idx = (i + 1) % len(enemies)
                break
        self.selected_target_id = enemies[cur_idx].id

    # -- 2.5D inward perspective geometry -----------------------------------
    def _board_point(self, gx: float, gy: float) -> tuple[float, float]:
        u = gy / self.battle.height
        t = (u * 0.65) + (u * u * 0.35)
        ly = TOP_LEFT[1] + (BOT_LEFT[1] - TOP_LEFT[1]) * t
        lx = TOP_LEFT[0] + (BOT_LEFT[0] - TOP_LEFT[0]) * t
        rx = TOP_RIGHT[0] + (BOT_RIGHT[0] - TOP_RIGHT[0]) * t
        px = lx + (rx - lx) * (gx / self.battle.width)
        return (px, ly)

    def _tile_quad(self, gx: int, gy: int) -> list[tuple[float, float]]:
        return [
            self._board_point(gx, gy),
            self._board_point(gx + 1, gy),
            self._board_point(gx + 1, gy + 1),
            self._board_point(gx, gy + 1),
        ]

    def _screen_to_tile(self, pos: tuple[int, int]) -> tuple[int, int] | None:
        px, py = float(pos[0]), float(pos[1])
        for gy in range(self.battle.height):
            for gx in range(self.battle.width):
                if _point_in_quad(px, py, self._tile_quad(gx, gy)):
                    return gx, gy
        return None

    def update(self, dt: float = 0.0) -> None:
        self.anim_time += dt
        if (
            self.battle.phase == "combat"
            and not self.battle.finished
            and not self.battle.active_combatant.is_player
        ):
            self.battle.run_enemy_turn()

    def _perform_end_turn(self) -> None:
        self.skill_menu_open = False
        self.battle.end_turn()
        while (
            not self.battle.finished
            and not self.battle.active_combatant.is_player
        ):
            self.battle.run_enemy_turn()

    def handle_event(self, event: pygame.event.Event) -> None:
        b = self.battle

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.skill_menu_open:
                    self.skill_menu_open = False
                else:
                    self.exit_requested = True
                return

            if b.finished:
                if event.key == pygame.K_r:
                    self.reset_requested = True
                elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.exit_requested = True
                return

            # Strategy Placement Phase controls
            if b.phase == "placement":
                units = b.player_units
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    b.begin_combat()
                    return
                if event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                    idx = event.key - pygame.K_1
                    if idx < len(units):
                        self.selected_place_idx = idx
                    return
                move_map = {
                    pygame.K_UP: (0, -1), pygame.K_w: (0, -1),
                    pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
                    pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0),
                    pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0),
                }
                if event.key in move_map and units:
                    u = self.placement_unit
                    dx, dy = move_map[event.key]
                    b.place_unit(u, u.x + dx, u.y + dy)
                return

            if not b.active_combatant.is_player:
                return

            player = b.active_combatant
            enemy = self.current_target(player)
            if enemy is None:
                return

            if self.skill_menu_open:
                skills = player.sheet.skills[:8]
                if event.key in (pygame.K_LEFT, pygame.K_a) and skills:
                    self.selected_skill_idx = (self.selected_skill_idx - 1) % len(skills)
                elif event.key in (pygame.K_RIGHT, pygame.K_d) and skills:
                    self.selected_skill_idx = (self.selected_skill_idx + 1) % len(skills)
                elif event.key in (pygame.K_UP, pygame.K_w) and skills:
                    self.selected_skill_idx = (self.selected_skill_idx - 4) % len(skills)
                elif event.key in (pygame.K_DOWN, pygame.K_s) and skills:
                    self.selected_skill_idx = (self.selected_skill_idx + 4) % len(skills)
                elif event.key in (pygame.K_RETURN, pygame.K_SPACE) and skills:
                    if b.use_skill(player, skills[self.selected_skill_idx], enemy):
                        self.skill_menu_open = False
                return

            move_map = {
                pygame.K_UP: (0, -1), pygame.K_w: (0, -1),
                pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
                pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0),
                pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0),
            }
            if event.key in move_map:
                dx, dy = move_map[event.key]
                b.move_step(player, dx, dy)
            elif event.key == pygame.K_q:
                self.cycle_target()
            elif event.key == pygame.K_1:
                b.basic_attack(player, enemy)
            elif event.key == pygame.K_2:
                self.skill_menu_open = True
                self.selected_skill_idx = 0
            elif event.key == pygame.K_3:
                b.guard(player)
                self._perform_end_turn()
            elif event.key == pygame.K_4:
                b.analyze(player, enemy)
            elif event.key in (pygame.K_5, pygame.K_SPACE, pygame.K_RETURN):
                self._perform_end_turn()

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self._exit_rect.collidepoint(pos):
                self.exit_requested = True
                return

            if b.finished:
                if self._rematch_rect.collidepoint(pos):
                    self.reset_requested = True
                elif self._finish_exit_rect.collidepoint(pos):
                    self.exit_requested = True
                return

            if b.phase == "placement":
                if self._start_battle_rect.collidepoint(pos):
                    b.begin_combat()
                    return
                for idx, rect in enumerate(self._place_card_rects):
                    if rect.collidepoint(pos) and idx < len(b.player_units):
                        self.selected_place_idx = idx
                        return
                tile = self._screen_to_tile(pos)
                if tile is not None:
                    tx, ty = tile
                    # Clicking a party member selects them unless swapping via bottom zone
                    occ = b._occupied(tx, ty)
                    if occ is not None and occ.is_player:
                        for i, u in enumerate(b.player_units):
                            if u is occ:
                                self.selected_place_idx = i
                                return
                    elif b.is_valid_deploy_tile(tx, ty):
                        b.place_unit(self.placement_unit, tx, ty)
                return

            if not b.active_combatant.is_player:
                return

            player = b.active_combatant
            enemy = self.current_target(player)
            if enemy is None:
                return

            if self.skill_menu_open:
                if self._skill_back_rect.collidepoint(pos):
                    self.skill_menu_open = False
                    return
                for idx, rect in enumerate(self._skill_rects):
                    if rect.collidepoint(pos) and idx < len(player.sheet.skills):
                        self.selected_skill_idx = idx
                        if b.use_skill(player, player.sheet.skills[idx], enemy):
                            self.skill_menu_open = False
                        return
                return

            tile = self._screen_to_tile(pos)
            if tile is not None:
                tx, ty = tile
                occ = b._occupied(tx, ty)
                if occ is not None and not occ.is_player:
                    self.selected_target_id = occ.id
                    if b.in_range(player, occ, 1):
                        b.basic_attack(player, occ)
                elif b.can_move_to(player, tx, ty):
                    b.move_step(player, tx - player.x, ty - player.y)
                return

            for key, rect in self._action_rects:
                if rect.collidepoint(pos):
                    if key == "attack":
                        b.basic_attack(player, enemy)
                    elif key == "skills":
                        self.skill_menu_open = True
                        self.selected_skill_idx = 0
                    elif key == "guard":
                        b.guard(player)
                        self._perform_end_turn()
                    elif key == "analyze":
                        b.analyze(player, enemy)
                    elif key == "end_turn":
                        self._perform_end_turn()
                    return

    # -- rendering -----------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        surface.fill((14, 18, 28))
        self._draw_top_bar(surface)
        self._draw_arena_25d(surface)
        self._draw_left_vitals(surface)
        self._draw_right_panel(surface)
        self._draw_bottom_actions(surface)

    def _draw_top_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(8, 6, VIEW_W - 16, 32)
        pygame.draw.rect(surface, PANEL_BG, bar, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, bar, 1, border_radius=6)

        b = self.battle
        if b.phase == "placement":
            msg = "STRATEGY PHASE  |  Position your party to counter the enemy formation!"
            surface.blit(self._font_md.render(msg, True, STAR_GOLD), (16, 14))
        else:
            surface.blit(
                self._font_md.render(f"R{b.round_num} | Turn:", True, TEXT_MUTED),
                (16, 14),
            )
            living_order = [c for c in b.turn_order if c.is_alive]
            act = b.active_combatant
            idx = living_order.index(act) if act in living_order else 0
            ordered = living_order[idx:] + living_order[:idx]
            tx = 96
            for i, c in enumerate(ordered[:4]):
                active = (i == 0 and not b.finished)
                pill = pygame.Rect(tx, 10, 104, 24)
                pygame.draw.rect(surface, ROW_HOVER if active else CARD_BG, pill, border_radius=4)
                border = YELLOW_TURN if active else (ACCENT_RED if not c.is_player else BORDER_INNER)
                pygame.draw.rect(surface, border, pill, 1, border_radius=4)
                lbl = self._font_sm.render(c.name[:13], True, TEXT_PRIMARY if active else TEXT_DIM)
                surface.blit(lbl, (pill.x + 6, pill.y + 6))
                tx += 108

        pygame.draw.rect(surface, CARD_BG, self._exit_rect, border_radius=4)
        pygame.draw.rect(surface, BORDER_INNER, self._exit_rect, 1, border_radius=4)
        ex = self._font_sm.render("Exit [Esc]", True, TEXT_MUTED)
        surface.blit(ex, (self._exit_rect.centerx - ex.get_width() // 2,
                          self._exit_rect.centery - ex.get_height() // 2))

    def _draw_arena_25d(self, surface: pygame.Surface) -> None:
        b = self.battle
        focus_player = self.placement_unit if b.phase == "placement" else b.player_combatant
        enemy = self.current_target(focus_player)

        arena_bg = pygame.Rect(146, 42, 348, 308)
        pygame.draw.rect(surface, (18, 24, 36), arena_bg, border_radius=8)
        pygame.draw.rect(surface, BORDER_INNER, arena_bg, 1, border_radius=8)

        tl, tr, br, bl = TOP_LEFT, TOP_RIGHT, BOT_RIGHT, BOT_LEFT

        slab_front = [
            (bl[0] - 8, bl[1] + 4), (br[0] + 8, br[1] + 4),
            (br[0] + 8, br[1] + 4 + SLAB_THICKNESS),
            (bl[0] - 8, bl[1] + 4 + SLAB_THICKNESS),
        ]
        pygame.draw.polygon(surface, (52, 46, 38), slab_front)
        pygame.draw.polygon(surface, (132, 110, 74), slab_front, 1)

        outer_rim = [
            (tl[0] - 7, tl[1] - 5), (tr[0] + 7, tr[1] - 5),
            (br[0] + 9, br[1] + 4), (bl[0] - 9, bl[1] + 4),
        ]
        pygame.draw.polygon(surface, (68, 72, 84), outer_rim)
        pygame.draw.polygon(surface, (164, 138, 86), outer_rim, 2)

        gate = pygame.Rect(int((tl[0] + tr[0]) / 2 - 36), int(tl[1] - 12), 72, 9)
        pygame.draw.rect(surface, (92, 78, 56), gate, border_radius=3)
        pygame.draw.rect(surface, (194, 160, 92), gate, 1, border_radius=3)

        skill_preview: set[tuple[int, int]] = set()
        if (
            b.phase == "combat"
            and self.skill_menu_open
            and not b.finished
            and b.active_combatant.is_player
            and 0 <= self.selected_skill_idx < len(focus_player.sheet.skills)
        ):
            sk = focus_player.sheet.skills[self.selected_skill_idx]
            skill_preview = set(b.skill_target_tiles(focus_player, sk, enemy))

        reachable = (
            set(b.reachable_adjacent_tiles(focus_player))
            if (b.phase == "combat" and not b.finished and b.active_combatant.is_player and not self.skill_menu_open)
            else set()
        )

        # Draw chess squares back-to-front
        for gy in range(b.height):
            for gx in range(b.width):
                quad = self._tile_quad(gx, gy)
                light_sq = (gx + gy) % 2 == 0
                if b.phase == "placement" and b.is_valid_deploy_tile(gx, gy):
                    fill = (44, 72, 102) if light_sq else (34, 56, 82)
                else:
                    fill = (94, 98, 114) if light_sq else (58, 63, 78)

                if (gx, gy) in skill_preview:
                    fill = (138, 90, 42)
                elif (gx, gy) in reachable:
                    fill = (48, 102, 136)

                pygame.draw.polygon(surface, fill, quad)
                pygame.draw.polygon(surface, (124, 130, 150), quad, 1)

                if (gx, gy) in skill_preview:
                    cx = sum(p[0] for p in quad) / 4
                    cy = sum(p[1] for p in quad) / 4
                    inner = [(cx + (p[0] - cx) * 0.76, cy + (p[1] - cy) * 0.76) for p in quad]
                    pygame.draw.polygon(surface, (250, 186, 68), inner, 2)
                elif (gx, gy) in reachable:
                    cx = sum(p[0] for p in quad) / 4
                    cy = sum(p[1] for p in quad) / 4
                    inner = [(cx + (p[0] - cx) * 0.76, cy + (p[1] - cy) * 0.76) for p in quad]
                    pygame.draw.polygon(surface, ACCENT_BLUE, inner, 1)

        # Highlight active/selected unit's square in yellow & targeted enemy in red
        if not b.finished and focus_player.is_alive and (b.phase == "placement" or b.active_combatant.is_player):
            pygame.draw.polygon(surface, YELLOW_TURN, self._tile_quad(focus_player.x, focus_player.y), 2)
        if enemy is not None and enemy.is_alive:
            pygame.draw.polygon(surface, ACCENT_RED, self._tile_quad(enemy.x, enemy.y), 2)

        for px, py, sz in (
            (tl[0] - 8, tl[1] - 4, 9),
            (tr[0] + 8, tr[1] - 4, 9),
            (bl[0] - 8, bl[1] + 2, 12),
            (br[0] + 8, br[1] + 2, 12),
        ):
            r = pygame.Rect(int(px - sz / 2), int(py - sz), sz, sz + 3)
            pygame.draw.rect(surface, (76, 84, 102), r, border_radius=2)
            pygame.draw.rect(surface, (176, 148, 92), r, 1, border_radius=2)
            pygame.draw.circle(surface, (112, 196, 246), (r.centerx, r.top + 3), max(2, sz // 4))

        for c in sorted((u for u in b.combatants if u.is_alive), key=lambda u: (u.y, u.x)):
            self._draw_combatant_piece(surface, c, focus_player)

    def _draw_combatant_piece(
        self,
        surface: pygame.Surface,
        c: Combatant,
        focus_player: Combatant,
    ) -> None:
        b = self.battle
        ax, ay = self._board_point(c.x + 0.5, c.y + 0.74)
        tile_fit = min(1.0, 5.6 / max(1, b.width), 7.6 / max(1, b.height))
        depth_scale = (0.64 + 0.30 * (c.y / max(1, b.height - 1))) * tile_fit

        is_turn = (
            not b.finished
            and (
                (b.phase == "placement" and c is focus_player)
                or (b.phase == "combat" and c is b.active_combatant and c.is_player)
            )
        )
        jump_px = jump_height(self.anim_time) if is_turn else 0.0

        sh_scale = 1.0 - 0.22 * (jump_px / 8.0)
        sh_w = max(10, round(34 * depth_scale * sh_scale))
        sh_h = max(5, round(12 * depth_scale * sh_scale))
        shadow = pygame.Surface((sh_w, sh_h), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 125), (0, 0, sh_w, sh_h))
        surface.blit(shadow, (round(ax - sh_w / 2), round(ay - sh_h / 2 + 2)))

        base_surf = self._piece_surfs[c.id]
        pw = round(base_surf.get_width() * depth_scale)
        ph = round(base_surf.get_height() * depth_scale)
        piece_surf = pygame.transform.smoothscale(base_surf, (pw, ph))

        anchor_y = ay - jump_px
        draw_x = round(ax - pw / 2)
        draw_y = round(anchor_y - ph + 12 * depth_scale)

        if is_turn:
            base_out = self._outline_surfs[c.id]
            ow = round(base_out.get_width() * depth_scale)
            oh = round(base_out.get_height() * depth_scale)
            out_surf = pygame.transform.smoothscale(base_out, (ow, oh))
            surface.blit(out_surf, (draw_x - round(3 * depth_scale), draw_y - round(3 * depth_scale)))

        surface.blit(piece_surf, (draw_x, draw_y))

        if c.guarding:
            pygame.draw.ellipse(
                surface, ACCENT_BLUE,
                pygame.Rect(round(ax - 17 * depth_scale), round(anchor_y - 6),
                            round(34 * depth_scale), round(12 * depth_scale)),
                2,
            )

    def _draw_bar(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        ratio: float,
        color: tuple[int, int, int],
    ) -> None:
        pygame.draw.rect(surface, (14, 16, 24), rect, border_radius=3)
        if ratio > 0:
            fw = max(2, int(rect.width * min(1.0, ratio)))
            pygame.draw.rect(surface, color, (rect.x, rect.y, fw, rect.height), border_radius=3)
        pygame.draw.rect(surface, BORDER_INNER, rect, 1, border_radius=3)

    def _draw_left_vitals(self, surface: pygame.Surface) -> None:
        card = pygame.Rect(8, 42, 132, 308)
        pygame.draw.rect(surface, PANEL_BG, card, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, card, 1, border_radius=6)

        p = self.placement_unit if self.battle.phase == "placement" else self.battle.player_combatant
        x = card.x + 8
        y = card.y + 10
        w = card.width - 16

        surface.blit(self._font_md.render(f"{p.name}", True, TEXT_PRIMARY), (x, y))
        lv_surf = self._font_sm.render(f"Lv {p.sheet.level}", True, STAR_GOLD)
        surface.blit(lv_surf, (card.right - 8 - lv_surf.get_width(), y + 2))
        y += 18
        surface.blit(self._font_sm.render(f"{p.sheet.class_name} | {p.sheet.primary_affinity}", True, TEXT_MUTED), (x, y))
        y += 16
        surface.blit(self._font_sm.render(f"XP {p.sheet.xp}/{p.sheet.xp_to_next_level}", True, STAR_GOLD), (x, y))
        y += 14
        self._draw_bar(surface, pygame.Rect(x, y, w, 6), p.sheet.xp_ratio, STAR_GOLD)
        y += 16

        pygame.draw.line(surface, BORDER_INNER, (x, y), (card.right - 8, y))
        y += 10

        stat_ids = ["hp", "stamina"]
        if p.sheet.class_stats:
            stat_ids.append(p.sheet.class_stats[0].id)
        for sid, col in zip(stat_ids, (ACCENT_GREEN, (236, 182, 68), ACCENT_BLUE)):
            st = p.sheet.get_stat(sid)
            if st is None:
                continue
            cur = int(st.current_units or 0)
            cap = int(st.capacity_units)
            surface.blit(self._font_sm.render(st.name, True, TEXT_PRIMARY), (x, y))
            s, pct = st.star_and_percent
            draw_star_text(surface, self._font_sm, (card.right - 8, y), s, pct, right_align=True)
            y += 15
            self._draw_bar(surface, pygame.Rect(x, y, w, 7), st.pool_ratio, col)
            y += 10
            surface.blit(self._font_sm.render(f"{cur}/{cap}", True, TEXT_DIM), (x, y))
            y += 18

        sta = p.sheet.get_stat("stamina")
        atk_casts = sta.casts_available(BASIC_ATTACK_STAMINA_COST) if sta else 0
        pygame.draw.line(surface, BORDER_INNER, (x, y), (card.right - 8, y))
        y += 10
        surface.blit(self._font_sm.render("Basic Atk (0* 10%)", True, TEXT_MUTED), (x, y))
        surface.blit(self._font_sm.render(f"{atk_casts} uses left", True, STAR_GOLD), (x, y + 15))

    def _draw_right_panel(self, surface: pygame.Surface) -> None:
        card = pygame.Rect(500, 42, 132, 308)
        pygame.draw.rect(surface, PANEL_BG, card, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, card, 1, border_radius=6)

        b = self.battle
        focus = self.placement_unit if b.phase == "placement" else b.player_combatant
        e = self.current_target(focus)
        x = card.x + 8
        y = card.y + 10
        w = card.width - 16

        if e is not None:
            surface.blit(self._font_md.render(e.name[:15], True, TEXT_PRIMARY), (x, y))
            y += 18
            ehp = e.sheet.get_stat("hp")
            if ehp:
                surface.blit(self._font_sm.render(f"HP {int(ehp.current_units or 0)}/{int(ehp.capacity_units)}", True, TEXT_MUTED), (x, y))
                y += 14
                self._draw_bar(surface, pygame.Rect(x, y, w, 7), ehp.pool_ratio, ACCENT_RED)
                y += 11
            surface.blit(self._font_sm.render(f"{e.sheet.primary_affinity} | ({e.x},{e.y})", True, TEXT_DIM), (x, y))
            y += 15
            if len(b.enemy_units) > 1:
                surface.blit(self._font_sm.render(f"Foes: {len(b.enemy_units)} [Q] Swap", True, STAR_GOLD), (x, y))
                y += 15

        pygame.draw.line(surface, BORDER_INNER, (x, y), (card.right - 8, y))
        y += 8
        surface.blit(self._font_sm.render("BATTLE LOG", True, TEXT_DIM), (x, y))
        y += 16

        lines: list[str] = []
        for entry in b.log[-7:]:
            lines.extend(_wrap(self._font_sm, entry, w))
        for line in lines[-10:]:
            if line.startswith("LEVEL UP!") or line.startswith("Victory!"):
                col = STAR_GOLD
            elif "(+" in line:
                col = ACCENT_GREEN
            else:
                col = TEXT_MUTED
            surface.blit(self._font_sm.render(line, True, col), (x, y))
            y += 15

    def _draw_bottom_actions(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(8, 356, VIEW_W - 16, 116)
        pygame.draw.rect(surface, PANEL_BG, panel, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, panel, 1, border_radius=6)

        b = self.battle
        if b.finished:
            msg = f"{b.winner} win! Proficiency & XP saved."
            t_msg = self._font_lg.render(msg, True, STAR_GOLD)
            surface.blit(t_msg, (panel.centerx - t_msg.get_width() // 2, 370))
            sub = self._font_sm.render("Press [Tab] anytime in town to inspect your party's status.", True, TEXT_MUTED)
            surface.blit(sub, (panel.centerx - sub.get_width() // 2, 392))
            for rect, label, col in (
                (self._rematch_rect, "Rematch [R]", ACCENT_BLUE),
                (self._finish_exit_rect, "Return to Town [Enter]", ACCENT_GREEN),
            ):
                pygame.draw.rect(surface, ROW_HOVER, rect, border_radius=5)
                pygame.draw.rect(surface, col, rect, 1, border_radius=5)
                t = self._font_sm.render(label, True, TEXT_PRIMARY)
                surface.blit(t, (rect.centerx - t.get_width() // 2, rect.centery - t.get_height() // 2))
            return

        if b.phase == "placement":
            surface.blit(
                self._font_sm.render("PARTY PLACEMENT  ([1-4] or Click unit, Click blue tile or [WASD] to move/swap)", True, TEXT_DIM),
                (16, 364),
            )
            self._place_card_rects = []
            units = b.player_units
            sel = self.placement_unit
            for idx, u in enumerate(units[:4]):
                rect = pygame.Rect(16 + idx * 115, 384, 110, 48)
                self._place_card_rects.append(rect)
                is_sel = (u is sel)
                pygame.draw.rect(surface, ROW_HOVER if is_sel else CARD_BG, rect, border_radius=5)
                pygame.draw.rect(surface, YELLOW_TURN if is_sel else BORDER_INNER, rect, 2 if is_sel else 1, border_radius=5)
                surface.blit(self._font_md.render(f"[{idx + 1}] {u.name}", True, TEXT_PRIMARY), (rect.x + 7, rect.y + 7))
                surface.blit(self._font_sm.render(f"Pos ({u.x},{u.y}) | Agi {int(u.agility_units)}", True, TEXT_MUTED), (rect.x + 7, rect.y + 27))

            pygame.draw.rect(surface, PANEL_INNER, self._start_battle_rect, border_radius=6)
            pygame.draw.rect(surface, ACCENT_GREEN, self._start_battle_rect, 2, border_radius=6)
            sb1 = self._font_md.render("Start Battle", True, TEXT_PRIMARY)
            sb2 = self._font_sm.render("[Enter / Space]", True, ACCENT_GREEN)
            surface.blit(sb1, (self._start_battle_rect.centerx - sb1.get_width() // 2, self._start_battle_rect.y + 8))
            surface.blit(sb2, (self._start_battle_rect.centerx - sb2.get_width() // 2, self._start_battle_rect.y + 27))

            surface.blit(
                self._font_sm.render("Counter Tip: Place Warrior upfront, Ranger/Mage behind, Rogue on flank.", True, TEXT_DIM),
                (16, 446),
            )
            return

        player = b.active_combatant
        enemy = self.current_target(player)
        if enemy is None:
            return

        if self.skill_menu_open:
            surface.blit(
                self._font_sm.render(f"{player.name.upper()} SKILLS  ([Arrows] Select, [Enter] Cast — orange = area)", True, TEXT_DIM),
                (16, 362),
            )
            self._skill_rects = []
            for idx, sk in enumerate(player.sheet.skills[:8]):
                col_i = idx % 4
                row_i = idx // 4
                rect = pygame.Rect(16 + col_i * 154, 382 + row_i * 44, 148, 40)
                self._skill_rects.append(rect)
                avail = player.sheet.skill_status(sk)
                sel = (idx == self.selected_skill_idx)
                pygame.draw.rect(surface, ROW_HOVER if sel else CARD_BG, rect, border_radius=5)
                pygame.draw.rect(surface, (250, 186, 68) if sel else BORDER_INNER, rect, 1, border_radius=5)
                col = TEXT_DIM if avail.gated else TEXT_PRIMARY
                surface.blit(self._font_sm.render(f"{sk.name}", True, col), (rect.x + 7, rect.y + 5))
                status_txt = "Gated" if avail.gated else (f"{avail.casts_possible}x" if avail.affordable else "Low")
                st_col = ACCENT_RED if avail.gated else (ACCENT_GREEN if avail.affordable else STAR_GOLD)
                rng_surf = self._font_sm.render(f"R{b.skill_range(sk)} | ", True, st_col)
                surface.blit(rng_surf, (rect.x + 7, rect.y + 22))
                w_star = draw_star_text(
                    surface, self._font_sm, (rect.x + 7 + rng_surf.get_width(), rect.y + 22),
                    sk.cost_star, sk.cost_percent, color=st_col,
                    star_color=STAR_GOLD if not avail.gated else ACCENT_RED,
                )
                surface.blit(
                    self._font_sm.render(f" ({status_txt})", True, st_col),
                    (rect.x + 7 + rng_surf.get_width() + w_star, rect.y + 22),
                )

            pygame.draw.rect(surface, CARD_BG, self._skill_back_rect, border_radius=4)
            pygame.draw.rect(surface, BORDER_INNER, self._skill_back_rect, 1, border_radius=4)
            bk = self._font_sm.render("Back [Esc]", True, TEXT_MUTED)
            surface.blit(bk, (self._skill_back_rect.centerx - bk.get_width() // 2,
                              self._skill_back_rect.centery - bk.get_height() // 2))
            return

        surface.blit(
            self._font_sm.render(f"{player.name.upper()}'S TURN  (Move: [WASD/Arrows] or Click cyan tile | [Q] Target)", True, TEXT_DIM),
            (16, 364),
        )
        in_rng = b.in_range(player, enemy, 1)
        labels = {
            "attack": ("[1] Basic Atk", "In Range" if in_rng else "Range 1", in_rng),
            "skills": ("[2] Skills", f"{len(player.sheet.skills)} known", True),
            "guard": ("[3] Guard", "+15 Sta, 1/2 Dmg", True),
            "analyze": ("[4] Analyze", "Trains Sense", True),
            "end_turn": ("[5] End Turn", "Next Unit", True),
        }
        for key, rect in self._action_rects:
            title, sub, enabled = labels[key]
            pygame.draw.rect(surface, PANEL_INNER if enabled else CARD_BG, rect, border_radius=5)
            border = ACCENT_RED if (key == "attack" and in_rng) else (ACCENT_BLUE if enabled else BORDER_INNER)
            pygame.draw.rect(surface, border, rect, 1, border_radius=5)
            t1 = self._font_md.render(title, True, TEXT_PRIMARY if enabled else TEXT_DIM)
            t2 = self._font_sm.render(sub, True, STAR_GOLD if (key == "attack" and in_rng) else TEXT_MUTED)
            surface.blit(t1, (rect.centerx - t1.get_width() // 2, rect.y + 8))
            surface.blit(t2, (rect.centerx - t2.get_width() // 2, rect.y + 29))

        hint = self._font_sm.render(
            f"Move: 0* 5% Sta ({int(MOVE_STAMINA_COST)})   |   Basic Atk: 0* 10% Sta ({int(BASIC_ATTACK_STAMINA_COST)})   |   [Tab] Status",
            True, TEXT_DIM,
        )
        surface.blit(hint, (16, 446))
