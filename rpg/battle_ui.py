"""Full-viewport flat 3D chess-arena battle UI with 4-button HUD & chess animations.

Features:
- Large flat 3D chessboard (10x10 default) filling the viewport cleanly.
- Removed heavy sidebars; replaced with a minimal top status bar and a clean
  4-button bottom command bar: Fight | Item | Rest | Run Away.
- Smooth chess-piece hop animation (cubic ease + parabolic lift arc) whenever
  party members or monsters move across squares.
- Active-turn yellow silhouette outline + slow vertical jump cue.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import pygame

from .battle import (
    AFFINITY_ELEMENTS,
    AFFINITY_OPPOSING,
    CLASH_DIRS,
    CLASH_KEY_NAMES,
    MAX_SP,
    BattleState,
    ClashChallenge,
    Combatant,
    clash_direction_vectors,
)
from .status import rank_index
from .render3d import (
    Camera3D,
    Face3D,
    box_faces,
    build_chess_piece_faces,
    frustum_faces,
)
from .settings import DATA_DIR, VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .status_ui import (
    ACCENT_BLUE,
    ACCENT_GREEN,
    ACCENT_RED,
    BORDER_INNER,
    BORDER_OUTER,
    CARD_BG,
    GOLD_ACCENT,
    PANEL_BG,
    PANEL_INNER,
    RANK_COLORS,
    ROW_HOVER,
    TEXT_DIM,
    TEXT_MUTED,
    TEXT_PRIMARY,
    _truncate,
    draw_rank_badge,
)

YELLOW_TURN = (255, 224, 56)
ARENA_RECT = pygame.Rect(4, 4, VIEW_W - 8, VIEW_H - 8)  # Unified full-screen 3D viewport (632x472)
FIGHT_PANEL_RECT = pygame.Rect(444, 58, 184, 172)  # Compact right-edge 2x3 skill grid
FIGHT_DESC_RECT = pygame.Rect(444, 236, 184, 112)  # Low-opacity skill description card
BASIC_CIRCLE_CENTER = (FIGHT_PANEL_RECT.centerx, FIGHT_PANEL_RECT.centery)
BASIC_CIRCLE_RADIUS = 23

AFFINITY_FX_COLORS = {
    "Fire": (244, 118, 56),
    "Water": (86, 178, 248),
    "Earth": (196, 152, 86),
    "Air": (132, 228, 206),
    "Light": (252, 232, 128),
    "Dark": (176, 118, 244),
}


@dataclass
class AttackLunge:
    dx: float
    dy: float
    elapsed: float = 0.0
    duration: float = 0.34

    @property
    def done(self) -> bool:
        return self.elapsed >= self.duration

    def offset(self) -> tuple[float, float, float]:
        u = max(0.0, min(1.0, self.elapsed / self.duration))
        # Quick lunge forward (0..0.35), smooth settle back (0.35..1.0)
        thrust = (u / 0.35) if u < 0.35 else max(0.0, 1.0 - (u - 0.35) / 0.65)
        ease = thrust * thrust * (3.0 - 2.0 * thrust)
        return (self.dx * 0.45 * ease, self.dy * 0.45 * ease, 0.22 * math.sin(math.pi * thrust))


@dataclass
class DamagePopup:
    gx: float
    gy: float
    amount: int
    is_crit: bool
    color: tuple[int, int, int]
    elapsed: float = 0.0
    duration: float = 1.15

    @property
    def done(self) -> bool:
        return self.elapsed >= self.duration


@dataclass
class SlashFx:
    x0: float
    y0: float
    x1: float
    y1: float
    style: str
    color: tuple[int, int, int]
    elapsed: float = 0.0
    duration: float = 0.42

    @property
    def done(self) -> bool:
        return self.elapsed >= self.duration


@dataclass
class MoveAnim:
    x0: int
    y0: int
    x1: int
    y1: int
    elapsed: float = 0.0
    duration: float = 0.28

    @property
    def done(self) -> bool:
        return self.elapsed >= self.duration

    def sample(self) -> tuple[float, float, float]:
        """Return interpolated `(gx, gy, arc_z)` for the chess-piece hop."""
        u = max(0.0, min(1.0, self.elapsed / self.duration))
        ease = u * u * (3.0 - 2.0 * u)
        gx = self.x0 + (self.x1 - self.x0) * ease
        gy = self.y0 + (self.y1 - self.y0) * ease
        arc_z = 0.62 * 4.0 * u * (1.0 - u)
        return gx, gy, arc_z


def jump_height(anim_time: float, amplitude: float = 0.24, speed: float = 1.6) -> float:
    """Smooth, very slow vertical jump curve in 3D world units for turn cue."""
    return amplitude * (math.sin(anim_time * speed) ** 2)


def _point_in_quad(px: float, py: float, quad: list[tuple[float, float]]) -> bool:
    """Return True if (px, py) lies inside convex polygon `quad` (handles clipped 3-5+ vertex quads)."""
    n = len(quad)
    if n < 3:
        return False
    sign: int | None = None
    for i in range(n):
        x1, y1 = quad[i]
        x2, y2 = quad[(i + 1) % n]
        cross = (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)
        if abs(cross) < 1e-6:
            continue
        cur = 1 if cross > 0 else -1
        if sign is None:
            sign = cur
        elif sign != cur:
            return False
    return True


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


def _build_chess_piece_surface(
    class_id: str,
    is_dummy: bool = False,
    is_monster: bool = False,
    gender: str = "male",
) -> pygame.Surface:
    """Render a standalone 3D chess piece preview surface (used in tests/icons)."""
    surf = pygame.Surface((64, 78), pygame.SRCALPHA)
    cam = Camera3D(yaw=0.18, pitch=0.52, distance=3.2, fov=135.0, center_x=32.0, center_y=60.0)
    faces = build_chess_piece_faces(0.0, 0.0, 0.0, class_id, is_dummy=is_dummy, is_monster=is_monster)
    cam.render_faces(surf, faces)
    return surf


class BattleScreen:
    """Large flat 3D chess-arena UI with 4 command buttons and chess animations."""

    def __init__(self, battle: BattleState, sprites: PlayerSprites) -> None:
        self.battle = battle
        # Simplified direct-damage combat: disable Clash minigames in live UI
        self.battle.defer_projectile_clash = False
        self.battle.defer_all_clashes = False
        self.sprites = sprites
        self._has_acted_this_turn = False
        self.anim_time = 0.0
        self.menu_mode = "root"         # "root" | "fight" | "item"
        self.selected_skill_idx = 0
        self.hovered_skill_idx: int | None = None
        self.hovered_basic = False
        self.selected_place_idx = 0
        self.selected_target_id: str | None = None
        self.exit_requested = False
        self.reset_requested = False
        self._move_queues: dict[str, list[MoveAnim]] = {}
        self._lunge_anims: dict[str, AttackLunge] = {}
        self._popups: list[DamagePopup] = []
        self._slash_fx: list[SlashFx] = []
        self._hit_flashes: dict[str, float] = {}
        self._attack_banner: str = ""
        self._banner_timer: float = 0.0

        # Hit-stop, micro-shake, hover/drag state & scrollable battle log
        self._hit_stop_timer: float = 0.0
        self._shake_timer: float = 0.0
        self._shake_mag: float = 0.0
        # Click-to-select state (strictly separated from camera dragging)
        self._hovered_tile: tuple[int, int] | None = None
        self._hovered_unit_id: str | None = None
        self._selected_place_unit_id: str | None = None
        self._inspected_unit_id: str | None = None
        self._left_down_empty = False
        self._left_drag_moved = False
        self._left_down_pos = (0, 0)
        # Dynamic top-right Role Emblem widget
        self._emblem_size = 66
        self._emblems: dict[str, pygame.Surface] = self._load_class_emblems(self._emblem_size)
        self._last_emblem_class: str | None = None
        self._emblem_pulse: float = 0.0
        self._log_scroll = 0
        self._last_log_len = len(battle.log)
        self._log_rect = pygame.Rect(12, VIEW_H - 96, 224, 84)
        # Unified HUD state: Danger Zone toggle, Hover-to-Expand Action Dock & Initiative Timeline
        self.show_danger_zone = False
        self._danger_btn_rect = pygame.Rect(12, VIEW_H - 126, 108, 24)
        self._dock_expand: dict[str, float] = {"fight": 0.0, "item": 0.0, "rest": 0.0, "run": 0.0}
        self._hovered_dock_key: str | None = None
        self._hovered_timeline_unit_id: str | None = None
        self._timeline_rects: list[tuple[str, pygame.Rect]] = []
        self._minimap_box: pygame.Rect | None = None
        self._minimap_cell = 10
        self._sky_surface = self._build_sky_backdrop(ARENA_RECT.width, ARENA_RECT.height)
        self._ambient_motes: list[tuple[float, float, float, float]] = [
            ((i * 73.1) % ARENA_RECT.width, (i * 41.7) % ARENA_RECT.height, 0.4 + (i % 4) * 0.25, 1.0 + (i % 3) * 0.5)
            for i in range(28)
        ]

        # Larger 3D camera spanning the wide 628x370 arena viewport
        span = max(battle.width, battle.height)
        self.default_distance = max(11.4, span * 1.50)
        self.overview_yaw = 0.0
        self.overview_pitch = 0.60
        self.overview_distance = self.default_distance
        self.fight_blend = 0.0
        self.clash_blend = 0.0
        self._clash_ref: ClashChallenge | None = None
        self._clash_mode = "prompts"
        self._clash_idx = 0
        self._clash_timer = 0.0
        self._clash_hits = 0
        self._clash_results: list[str] = []
        self._clash_gold_win = False
        self._clash_feedback = ""
        self._clash_feedback_timer = 0.0
        self._clash_quad_rects: dict[str, pygame.Rect] = {}
        self._shove_btn_rects: dict[str, pygame.Rect] = {}
        self._elem_btn_rects: dict[str, pygame.Rect] = {}
        self._blade_gauge = 0.50
        self._blade_elapsed = 0.0
        self._elem_idx = 0
        self._elem_timer = 0.0
        self._elem_hits = 0
        self._elem_results: list[str] = []
        self._last_clash_pose: tuple[float, float, float, float, float, float, tuple[float, float, float]] | None = None
        self.camera = Camera3D(
            yaw=self.overview_yaw,
            pitch=self.overview_pitch,
            distance=self.overview_distance,
            fov=535.0,
            center_x=float(ARENA_RECT.centerx),
            center_y=float(ARENA_RECT.centery - 6),
        )
        self._dragging_cam = False
        self._last_drag_pos = (0, 0)

        self._font_lg = pygame.font.Font(None, 24)
        self._font_md = pygame.font.Font(None, 20)
        self._font_sm = pygame.font.Font(None, 16)

        # Top-corner camera buttons
        self._rot_left_rect = pygame.Rect(ARENA_RECT.left + 8, ARENA_RECT.top + 6, 26, 20)
        self._rot_right_rect = pygame.Rect(ARENA_RECT.left + 38, ARENA_RECT.top + 6, 26, 20)
        self._rot_reset_rect = pygame.Rect(ARENA_RECT.right - 66, ARENA_RECT.top + 6, 58, 20)

        # Bottom-right expandable icon-to-pill Action Dock (4 compact icons, hover to expand)
        dock_size, dock_gap = 38, 8
        dx_right = VIEW_W - 14 - dock_size
        dy_start = VIEW_H - 16 - (4 * dock_size + 3 * dock_gap)
        self._main_btn_rects: list[tuple[str, pygame.Rect]] = [
            (key, pygame.Rect(dx_right, dy_start + i * (dock_size + dock_gap), dock_size, dock_size))
            for i, key in enumerate(("fight", "item", "rest", "run"))
        ]
        # Fight mode 6-part skill rectangle + bottom utility buttons
        cw, rh = FIGHT_PANEL_RECT.width // 2, FIGHT_PANEL_RECT.height // 3
        self._skill_grid_rects: list[pygame.Rect] = [
            pygame.Rect(FIGHT_PANEL_RECT.x + (i % 2) * cw, FIGHT_PANEL_RECT.y + (i // 2) * rh, cw, rh)
            for i in range(6)
        ]
        self._basic_circle_center = BASIC_CIRCLE_CENTER
        self._basic_circle_radius = BASIC_CIRCLE_RADIUS
        self._fight_btn_rects: list[tuple[str, pygame.Rect]] = [
            ("analyze", pygame.Rect(444, 356, 88, 30)),
            ("end_turn", pygame.Rect(538, 356, 90, 30)),
            ("back", pygame.Rect(444, 392, 184, 28)),
        ]
        # Item submenu bar (floating compact bottom-right tray)
        self._item_rects: list[pygame.Rect] = []
        self._sub_back_rect = pygame.Rect(532, VIEW_H - 44, 96, 32)
        # Skill selector cards
        self._skill_rects: list[pygame.Rect] = []
        # Placement bar (clean floating Start Battle button)
        self._place_card_rects: list[pygame.Rect] = []
        self._start_battle_rect = pygame.Rect(VIEW_W - 160, VIEW_H - 58, 144, 44)
        # Victory/Defeat bar
        self._rematch_rect = pygame.Rect(VIEW_W // 2 - 160, VIEW_H - 56, 150, 38)
        self._finish_exit_rect = pygame.Rect(VIEW_W // 2 + 10, VIEW_H - 56, 150, 38)

        # Drain any pre-existing move/attack events so initial placement starts settled
        self.battle.move_events.clear()
        self.battle.attack_events.clear()

    @property
    def skill_menu_open(self) -> bool:
        return self.menu_mode == "skills"

    @skill_menu_open.setter
    def skill_menu_open(self, value: bool) -> None:
        self.menu_mode = "skills" if value else "root"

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

    # -- Chess Movement & Combat Animation Queues ----------------------------
    def _sync_move_animations(self) -> None:
        while self.battle.move_events:
            uid, x0, y0, x1, y1 = self.battle.move_events.pop(0)
            if (x0, y0) == (x1, y1):
                continue
            self._move_queues.setdefault(uid, []).append(MoveAnim(x0, y0, x1, y1))

    def _sync_attack_animations(self) -> None:
        while self.battle.attack_events:
            ev = self.battle.attack_events.pop(0)
            attacker = next((c for c in self.battle.combatants if c.id == ev["attacker_id"]), None)
            targets = ev.get("targets", [])
            style = ev.get("style", "melee")
            aff = ev.get("affinity")
            fx_col = AFFINITY_FX_COLORS.get(aff or "", (246, 206, 92))
            self._attack_banner = ev.get("banner", "")
            self._banner_timer = 1.45

            if attacker is not None and targets:
                tx0, ty0 = targets[0][1], targets[0][2]
                dx, dy = float(tx0 - attacker.x), float(ty0 - attacker.y)
                mag = max(1e-4, math.hypot(dx, dy))
                if (tx0, ty0) != (attacker.x, attacker.y):
                    self._lunge_anims[attacker.id] = AttackLunge(dx / mag, dy / mag)

            for tid, tx, ty, dmg, is_crit in targets:
                if dmg > 0:
                    self._hit_flashes[tid] = 0.25
                    # Tactile 0.05s hit-pause & screen micro-shake on impact
                    self._hit_stop_timer = max(self._hit_stop_timer, 0.05)
                    self._shake_timer = max(self._shake_timer, 0.16 if is_crit else 0.11)
                    self._shake_mag = max(self._shake_mag, 5.0 if is_crit else 2.8)
                self._popups.append(DamagePopup(float(tx), float(ty), int(dmg), bool(is_crit), fx_col))
                if attacker is not None and (tx, ty) != (attacker.x, attacker.y):
                    self._slash_fx.append(
                        SlashFx(float(attacker.x), float(attacker.y), float(tx), float(ty), style, fx_col)
                    )

    @staticmethod
    def _build_sky_backdrop(w: int, h: int) -> pygame.Surface:
        """Pre-render a rich deep-twilight atmospheric sky with subtle radial vignette."""
        surf = pygame.Surface((w, h))
        for y in range(h):
            u = y / max(1, h - 1)
            # Deep indigo-violet zenith -> twilight plum -> muted amber-slate horizon
            if u < 0.65:
                t = u / 0.65
                r = int(12 + 24 * t)
                g = int(16 + 18 * t)
                b = int(34 + 34 * t)
            else:
                t = (u - 0.65) / 0.35
                r = int(36 + 28 * t)
                g = int(34 + 14 * t)
                b = int(68 - 16 * t)
            pygame.draw.line(surf, (r, g, b), (0, y), (w, y))

        # Distant faint starfield
        for i in range(42):
            sx = int((i * 137 + 29) % w)
            sy = int((i * 53 + 13) % int(h * 0.62))
            br = 110 + (i * 37) % 120
            col = (br, br, min(255, br + 24))
            surf.set_at((sx, sy), col)
            if i % 7 == 0 and sx + 1 < w:
                surf.set_at((sx + 1, sy), (br // 2, br // 2, br))

        # Smooth radial edge vignette
        vig = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(0, h, 2):
            edge_a = int(58 * ((abs(y - h * 0.5) / (h * 0.5)) ** 2.2))
            if edge_a > 0:
                pygame.draw.line(vig, (4, 6, 14, edge_a), (0, y), (w, y), 2)
        for x in range(0, w, 4):
            edge_a = int(68 * ((abs(x - w * 0.5) / (w * 0.5)) ** 2.6))
            if edge_a > 0:
                pygame.draw.line(vig, (4, 6, 14, edge_a), (x, 0), (x, h), 4)
        surf.blit(vig, (0, 0))
        return surf

    @staticmethod
    def _load_class_emblems(size: int) -> dict[str, pygame.Surface]:
        """Load circular-masked class emblem badges from data/emblems/."""
        emblems: dict[str, pygame.Surface] = {}
        emblem_dir = DATA_DIR / "emblems"
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(mask, (255, 255, 255, 255), (size // 2, size // 2), size // 2 - 2)
        for cid in ("warrior", "ranger", "rogue", "mage"):
            path = emblem_dir / f"{cid}.png"
            if path.exists():
                try:
                    raw = pygame.image.load(str(path)).convert_alpha()
                    scaled = pygame.transform.smoothscale(raw, (size, size))
                    scaled.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                    emblems[cid] = scaled
                except pygame.error:
                    pass
        return emblems

    def get_visual_pos(self, c: Combatant) -> tuple[float, float, float]:
        """Return `(gx, gy, arc_z)` including chess hop, attack lunge, and Blade-Lock pose."""
        q = self._move_queues.get(c.id)
        gx, gy, az = q[0].sample() if q else (float(c.x), float(c.y), 0.0)
        lunge = self._lunge_anims.get(c.id)
        if lunge is not None:
            lx, ly, lz = lunge.offset()
            gx += lx
            gy += ly
            az += lz
        clash = self.battle.pending_clash
        if (
            clash is not None
            and clash.clash_kind == "blade_lock"
            and self._clash_mode == "prompts"
            and c in (clash.player_unit, clash.enemy_unit)
        ):
            other = clash.enemy_unit if c is clash.player_unit else clash.player_unit
            dx, dy = float(other.x - c.x), float(other.y - c.y)
            mag = max(1e-4, math.hypot(dx, dy))
            shift = min(0.28, mag * 0.28)
            gx += (dx / mag) * shift
            gy += (dy / mag) * shift
        return gx, gy, az

    def is_animating(self) -> bool:
        return any(bool(q) for q in self._move_queues.values()) or bool(self._lunge_anims)

    # -- 3D World Coordinates & Projection -----------------------------------
    def _world_tile_center(self, gx: float, gy: float, z: float = 0.0) -> tuple[float, float, float]:
        return (gx - self.battle.width / 2.0, gy - self.battle.height / 2.0, z)

    def _board_point(self, gx: float, gy: float, z: float = 0.0) -> tuple[float, float]:
        wx, wy, wz = self._world_tile_center(gx, gy, z)
        sx, sy, _ = self.camera.project((wx, wy, wz))
        return (sx, sy)

    def _tile_top_quad(self, gx: int, gy: int) -> tuple[list[tuple[float, float]], float]:
        z = self.battle.elevation_at(gx, gy) + 0.03
        corners = [
            self._world_tile_center(gx, gy, z),
            self._world_tile_center(gx + 1, gy, z),
            self._world_tile_center(gx + 1, gy + 1, z),
            self._world_tile_center(gx, gy + 1, z),
        ]
        return self.camera.project_poly(corners)

    def _screen_to_tile(self, pos: tuple[int, int]) -> tuple[int, int] | None:
        px, py = float(pos[0]), float(pos[1])
        candidates: list[tuple[float, int, int]] = []
        for gy in range(self.battle.height):
            for gx in range(self.battle.width):
                quad, depth = self._tile_top_quad(gx, gy)
                if len(quad) >= 3 and _point_in_quad(px, py, quad):
                    candidates.append((depth, gx, gy))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        _, gx, gy = candidates[0]
        return gx, gy

    def _fight_skills(self, actor: Combatant) -> list:
        """Return up to 6 skills with attacking skills prioritized first."""
        attack_first = sorted(
            actor.sheet.skills,
            key=lambda s: 0 if s.base_action in ("Strike", "Area Burst", "Projectile") else 1,
        )
        return attack_first[:6]

    def _in_basic_circle(self, pos: tuple[int, int]) -> bool:
        cx, cy = self._basic_circle_center
        return math.hypot(pos[0] - cx, pos[1] - cy) <= self._basic_circle_radius

    def _in_red_feint(self, clash: ClashChallenge | None = None) -> bool:
        c = clash or self.battle.pending_clash
        if c is None or c.clash_kind != "blade_lock":
            return False
        return any(t0 <= self._blade_elapsed <= t1 for t0, t1 in c.feint_windows)

    def _sync_clash_state(self) -> None:
        c = self.battle.pending_clash
        if c is self._clash_ref:
            return
        self._clash_ref = c
        self._clash_quad_rects.clear()
        self._shove_btn_rects.clear()
        self._elem_btn_rects.clear()
        if c is None:
            self._clash_mode = "prompts"
            self._clash_results = []
            self._elem_results = []
            self._clash_gold_win = False
            return
        self._clash_mode = "prompts"
        self._clash_idx = 0
        self._clash_timer = c.prompt_window
        self._clash_hits = 0
        self._clash_results = ["pending"] * len(c.prompts)
        self._blade_gauge = c.initial_gauge
        self._blade_elapsed = 0.0
        self._elem_idx = 0
        self._elem_timer = c.duration
        self._elem_hits = 0
        self._elem_results = ["pending"] * len(c.element_prompts)
        self._clash_gold_win = False
        self._clash_feedback = ""
        self._clash_feedback_timer = 0.0
        self.menu_mode = "root"

    def _submit_blade_lock_tap(self) -> None:
        c = self.battle.pending_clash
        if c is None or self._clash_mode != "prompts" or c.clash_kind != "blade_lock":
            return
        if self._in_red_feint(c):
            self._blade_gauge = max(0.05, self._blade_gauge - 0.22)
            self._clash_feedback = "GUARD BREAK! -POISE"
            self._clash_feedback_timer = 0.45
            return
        self._blade_gauge = min(1.0, self._blade_gauge + 0.085)
        self._clash_feedback = "SURGE! +POISE"
        self._clash_feedback_timer = 0.22
        if self._blade_gauge >= 0.92:
            self._clash_hits = 1
            self._enter_clash_win_shove()

    def _submit_elemental_seal(self, element: str) -> None:
        c = self.battle.pending_clash
        if c is None or self._clash_mode != "prompts" or c.clash_kind != "elemental_seal":
            return
        if self._elem_idx >= len(c.element_prompts):
            return
        incoming = c.element_prompts[self._elem_idx]
        expected = AFFINITY_OPPOSING.get(incoming, incoming)
        u = max(0.0, min(1.0, 1.0 - self._elem_timer / max(0.05, c.duration)))
        band = c.counter_bands[self._elem_idx] if self._elem_idx < len(c.counter_bands) else 0.26
        in_ring = abs(u - 0.78) <= band
        if element == expected and in_ring:
            self._elem_results[self._elem_idx] = "hit"
            self._elem_hits += 1
            self._clash_feedback = f"SHATTER! {expected} > {incoming}"
            self._clash_feedback_timer = 0.35
        else:
            self._elem_results[self._elem_idx] = "miss"
            self._clash_feedback = f"NEED {expected.upper()} IN RING!" if element != expected else "OFF TIMING!"
            self._clash_feedback_timer = 0.35
        self._advance_elemental_seal()

    def _advance_elemental_seal(self) -> None:
        c = self.battle.pending_clash
        if c is None:
            return
        self._elem_idx += 1
        total = len(c.element_prompts)
        if self._elem_idx >= total:
            won = self._elem_hits >= c.required_hits
            self._clash_hits = self._elem_hits
            if won and c.enemy_unit.is_alive:
                self._enter_clash_win_shove()
            else:
                self.battle.resolve_clash(won=won, hits=self._elem_hits, total=total)
                self._sync_clash_state()
                self._sync_move_animations()
                self._sync_attack_animations()
        else:
            self._elem_timer = c.duration

    def _finish_clash_outcome(self, won: bool, hits: int, total: int, shove_dir: str | None = None) -> None:
        self.battle.resolve_clash(
            won=won,
            hits=hits,
            total=total,
            gold_win=self._clash_gold_win,
            shove_dir=shove_dir,
        )
        self._sync_clash_state()
        self._sync_move_animations()
        self._sync_attack_animations()

    def _submit_clash_input(self, dir_key: str) -> None:
        c = self.battle.pending_clash
        if c is None or self._clash_mode != "prompts":
            return
        if self._clash_idx >= len(c.prompts):
            return
        expected = c.prompts[self._clash_idx]
        if dir_key == expected:
            is_gold = (c.gold_index == self._clash_idx)
            self._clash_results[self._clash_idx] = "gold" if is_gold else "hit"
            self._clash_hits += 1
            self._clash_feedback = "GOLD CRIT!" if is_gold else ("PARRIED!" if c.is_defending else "LOCKED!")
            self._clash_feedback_timer = 0.35
            if is_gold:
                self._clash_gold_win = True
                self._enter_clash_win_shove()
                return
        else:
            self._clash_results[self._clash_idx] = "miss"
            self._clash_feedback = "WRONG STEP!"
            self._clash_feedback_timer = 0.30
        self._advance_clash_prompt()

    def _advance_clash_prompt(self) -> None:
        c = self.battle.pending_clash
        if c is None:
            return
        self._clash_idx += 1
        if self._clash_idx >= len(c.prompts):
            won = self._clash_gold_win or self._clash_hits >= c.required_hits
            if won and c.enemy_unit.is_alive:
                self._enter_clash_win_shove()
            else:
                self.battle.resolve_projectile_clash(
                    won=won,
                    hits=self._clash_hits,
                    total=len(c.prompts),
                    gold_win=self._clash_gold_win,
                )
                self._sync_clash_state()
                self._sync_move_animations()
                self._sync_attack_animations()
        else:
            self._clash_timer = c.prompt_window

    def _enter_clash_win_shove(self) -> None:
        c = self.battle.pending_clash
        if c is None:
            return
        if not c.enemy_unit.is_alive:
            self.battle.resolve_projectile_clash(
                won=True, hits=self._clash_hits, total=len(c.prompts), gold_win=self._clash_gold_win
            )
            self._sync_clash_state()
            self._sync_move_animations()
            self._sync_attack_animations()
            return
        self._clash_mode = "shove"
        self._clash_feedback = "CLASH WON! Choose Shove Direction"
        self._clash_feedback_timer = 1.6

    def _best_shove_direction(self) -> str:
        c = self.battle.pending_clash
        if c is None:
            return "N"
        best_dir = "N"
        best_score = -1
        for d in CLASH_DIRS:
            _, moved, allies = self.battle.clash_shove_preview(c, d, gold_win=self._clash_gold_win)
            score = (10 if allies else 0) + moved
            if score > best_score:
                best_score = score
                best_dir = d
        return best_dir

    def _finish_shove(self, dir_key: str) -> None:
        c = self.battle.pending_clash
        if c is None:
            return
        total = (
            len(c.element_prompts) if c.clash_kind == "elemental_seal"
            else (1 if c.clash_kind == "blade_lock" else len(c.prompts))
        )
        hits = self._elem_hits if c.clash_kind == "elemental_seal" else self._clash_hits
        self._finish_clash_outcome(won=True, hits=hits, total=total, shove_dir=dir_key)

    def _compute_clash_pose(
        self,
        c: ClashChallenge,
        base_fov: float,
    ) -> tuple[float, float, float, float, float, float, tuple[float, float, float]]:
        pu, eu = c.player_unit, c.enemy_unit
        p_vx, p_vy, _ = self.get_visual_pos(pu)
        pz = self.battle.elevation_at(pu.x, pu.y) + 0.03
        ax, ay, az = self._world_tile_center(p_vx + 0.5, p_vy + 0.5, pz + 0.52)

        e_vx, e_vy, _ = self.get_visual_pos(eu)
        ez = self.battle.elevation_at(eu.x, eu.y) + 0.03
        ex, ey, _ = self._world_tile_center(e_vx + 0.5, e_vy + 0.5, ez + 0.45)

        dx, dy = ex - ax, ey - ay
        dlen = max(1e-4, math.hypot(dx, dy))
        fx, fy = dx / dlen, dy / dlen
        aim_yaw = math.atan2(fx, -fy) + 0.14

        if self._clash_mode == "shove":
            return (
                aim_yaw,
                0.42,
                5.4,
                base_fov + 15.0,
                float(ARENA_RECT.centerx),
                float(ARENA_RECT.centery + 8.0),
                (ex, ey, ez + 0.28),
            )
        if c.clash_kind == "blade_lock":
            mx, my = (ax + ex) * 0.5, (ay + ey) * 0.5
            return (
                aim_yaw + 0.34,
                0.22,
                3.25,
                base_fov + 30.0,
                float(ARENA_RECT.centerx),
                float(ARENA_RECT.centery + 18.0),
                (mx, my, az + 0.18),
            )
        if c.clash_kind == "elemental_seal":
            mx, my = (ax + ex) * 0.5, (ay + ey) * 0.5
            return (
                aim_yaw + 0.10,
                0.28,
                3.85,
                base_fov + 20.0,
                float(ARENA_RECT.centerx),
                float(ARENA_RECT.centery + 14.0),
                (mx, my, az + 0.22),
            )
        return (
            aim_yaw,
            0.23,
            3.45,
            base_fov + 35.0,
            float(ARENA_RECT.centerx),
            float(ARENA_RECT.centery + 20.0),
            (ax + fx * 0.35, ay + fy * 0.35, az + 0.24),
        )

    def _apply_camera_blend(self) -> None:
        u = max(0.0, min(1.0, self.fight_blend))
        ease = u * u * (3.0 - 2.0 * u)
        base_cx = float(ARENA_RECT.centerx)
        base_cy = float(ARENA_RECT.centery - 6)
        base_fov = 535.0
        if ease <= 1e-5:
            yaw = self.overview_yaw
            pitch = self.overview_pitch
            dist = self.overview_distance
            fov = base_fov
            cx, cy = base_cx, base_cy
            tgt = (0.0, 0.0, 0.0)
        else:
            actor = self.battle.player_combatant
            enemy = self.current_target(actor)
            vx, vy, _ = self.get_visual_pos(actor)
            base_z = self.battle.elevation_at(actor.x, actor.y) + 0.03
            ax, ay, az = self._world_tile_center(vx + 0.5, vy + 0.5, base_z + 0.54)

            dx, dy = 0.0, -1.0
            if enemy is not None:
                ex, ey, _ = self._world_tile_center(enemy.x + 0.5, enemy.y + 0.5, 0.0)
                if math.hypot(ex - ax, ey - ay) > 1e-4:
                    dx, dy = ex - ax, ey - ay
            dlen = max(1e-4, math.hypot(dx, dy))
            fx, fy = dx / dlen, dy / dlen
            aim_yaw = math.atan2(fx, -fy) + 0.22
            yaw_diff = (aim_yaw - self.overview_yaw + math.pi) % (2.0 * math.pi) - math.pi

            yaw = self.overview_yaw + yaw_diff * ease
            # Low ground-level over-the-shoulder Tactical Engagement camera
            pitch = self.overview_pitch + (0.22 - self.overview_pitch) * ease
            dist = self.overview_distance + (2.95 - self.overview_distance) * ease
            fov = base_fov + (585.0 - base_fov) * ease
            cx = base_cx + ((ARENA_RECT.left + 236.0) - base_cx) * ease
            cy = base_cy + ((ARENA_RECT.centery + 34.0) - base_cy) * ease
            # Look slightly forward past the active character's shoulder toward the target
            look_x = ax + fx * 0.55
            look_y = ay + fy * 0.55
            look_z = az - 0.14
            tgt = (look_x * ease, look_y * ease, look_z * ease)

        if self.battle.pending_clash is not None:
            self._last_clash_pose = self._compute_clash_pose(self.battle.pending_clash, base_fov)

        cu = max(0.0, min(1.0, self.clash_blend))
        if cu > 1e-5 and self._last_clash_pose is not None:
            ce = cu * cu * (3.0 - 2.0 * cu)
            c_yaw, c_pitch, c_dist, c_fov, c_cx, c_cy, c_tgt = self._last_clash_pose
            c_diff = (c_yaw - yaw + math.pi) % (2.0 * math.pi) - math.pi
            yaw += c_diff * ce
            pitch += (c_pitch - pitch) * ce
            dist += (c_dist - dist) * ce
            fov += (c_fov - fov) * ce
            cx += (c_cx - cx) * ce
            cy += (c_cy - cy) * ce
            tgt = (
                tgt[0] + (c_tgt[0] - tgt[0]) * ce,
                tgt[1] + (c_tgt[1] - tgt[1]) * ce,
                tgt[2] + (c_tgt[2] - tgt[2]) * ce,
            )

        self.camera.set_pose(
            yaw=yaw,
            pitch=pitch,
            distance=dist,
            fov=fov,
            center_x=cx,
            center_y=cy,
            target=tgt,
        )

    def update(self, dt: float = 0.0) -> None:
        self._sync_move_animations()
        self._sync_attack_animations()
        self._sync_clash_state()

        # Auto-scroll battle log to newest line when new events arrive
        if len(self.battle.log) != self._last_log_len:
            self._last_log_len = len(self.battle.log)
            self._log_scroll = 0

        # Screen micro-shake timer always decays in real time
        if self._shake_timer > 0:
            self._shake_timer = max(0.0, self._shake_timer - dt)
            if self._shake_timer == 0.0:
                self._shake_mag = 0.0

        # Brief tactile hit-stop pause when heavy hits land (preserve remaining dt if large frame step)
        if self._hit_stop_timer > 0:
            if dt <= self._hit_stop_timer:
                self._hit_stop_timer -= dt
                return
            dt -= self._hit_stop_timer
            self._hit_stop_timer = 0.0

        # Smoothly animate bottom-right Action Dock hover expansion (icon -> pill)
        for key in self._dock_expand:
            target = 1.0 if (self._hovered_dock_key == key and self.menu_mode == "root" and self.battle.phase == "combat") else 0.0
            cur = self._dock_expand[key]
            spd = 8.5 * max(0.0, dt)
            if cur < target:
                self._dock_expand[key] = min(target, cur + spd)
            elif cur > target:
                self._dock_expand[key] = max(target, cur - spd)

        if self._emblem_pulse > 0:
            self._emblem_pulse = max(0.0, self._emblem_pulse - dt * 2.5)

        self.anim_time += dt
        for uid in list(self._move_queues):
            q = self._move_queues[uid]
            if not q:
                del self._move_queues[uid]
                continue
            q[0].elapsed += dt
            if q[0].done:
                q.pop(0)
            if not q:
                del self._move_queues[uid]

        for uid in list(self._lunge_anims):
            self._lunge_anims[uid].elapsed += dt
            if self._lunge_anims[uid].done:
                del self._lunge_anims[uid]

        for fx in self._slash_fx:
            fx.elapsed += dt
        self._slash_fx = [fx for fx in self._slash_fx if not fx.done]

        for pop in self._popups:
            pop.elapsed += dt
        self._popups = [pop for pop in self._popups if not pop.done]

        for uid in list(self._hit_flashes):
            self._hit_flashes[uid] -= dt
            if self._hit_flashes[uid] <= 0:
                del self._hit_flashes[uid]

        if self._banner_timer > 0:
            self._banner_timer = max(0.0, self._banner_timer - dt)
        if self._clash_feedback_timer > 0:
            self._clash_feedback_timer = max(0.0, self._clash_feedback_timer - dt)

        if self.battle.pending_clash is not None:
            self.clash_blend = min(1.0, self.clash_blend + 7.5 * max(0.0, dt))
            if self._clash_mode == "prompts":
                c = self.battle.pending_clash
                if c.clash_kind == "blade_lock":
                    self._blade_elapsed += max(0.0, dt)
                    self._blade_gauge = max(0.05, self._blade_gauge - 0.14 * max(0.0, dt))
                    if self._blade_gauge >= 0.92:
                        self._clash_hits = 1
                        self._enter_clash_win_shove()
                    elif self._blade_elapsed >= c.duration:
                        won = self._blade_gauge >= 0.50
                        self._clash_hits = 1 if won else 0
                        if won and c.enemy_unit.is_alive:
                            self._enter_clash_win_shove()
                        else:
                            self._finish_clash_outcome(won=won, hits=self._clash_hits, total=1)
                elif c.clash_kind == "elemental_seal":
                    self._elem_timer -= max(0.0, dt)
                    if self._elem_timer <= 0.0 and self._elem_idx < len(c.element_prompts):
                        self._elem_results[self._elem_idx] = "miss"
                        self._clash_feedback = "SEAL EXPIRED!"
                        self._clash_feedback_timer = 0.28
                        self._advance_elemental_seal()
                else:
                    self._clash_timer -= max(0.0, dt)
                    if self._clash_timer <= 0.0:
                        if self._clash_idx < len(c.prompts):
                            self._clash_results[self._clash_idx] = "miss"
                            self._clash_feedback = "TOO SLOW!"
                            self._clash_feedback_timer = 0.28
                            self._advance_clash_prompt()
        else:
            self.clash_blend = max(0.0, self.clash_blend - 4.2 * max(0.0, dt))

        if (
            self.battle.phase == "combat"
            and not self.battle.finished
            and self.battle.pending_clash is None
            and not self.battle.active_combatant.is_player
        ):
            self.battle.run_enemy_turn()
            self._sync_move_animations()
            self._sync_attack_animations()
            self._sync_clash_state()

        want_zoom = (
            self.battle.phase == "combat"
            and not self.battle.finished
            and self.battle.pending_clash is None
            and self.menu_mode == "fight"
            and self.battle.active_combatant.is_player
        )
        target_blend = 1.0 if want_zoom else 0.0
        step = 3.2 * max(0.0, dt)
        if self.fight_blend < target_blend:
            self.fight_blend = min(target_blend, self.fight_blend + step)
        elif self.fight_blend > target_blend:
            self.fight_blend = max(target_blend, self.fight_blend - step)
        self._apply_camera_blend()

    def _perform_end_turn(self) -> None:
        self.menu_mode = "root"
        self._has_acted_this_turn = False
        self.battle.end_turn()
        while (
            not self.battle.finished
            and self.battle.pending_clash is None
            and not self.battle.active_combatant.is_player
        ):
            self.battle.run_enemy_turn()
            self._sync_move_animations()
            self._sync_attack_animations()
            self._sync_clash_state()
            if self.battle.pending_clash is not None:
                break

    def _execute_player_basic_attack(self, player: Combatant, enemy: Combatant | None) -> None:
        """Execute Basic Attack (strict 1-action-per-turn; empty/out-of-range fires as Miss & ends turn)."""
        b = self.battle
        if self._has_acted_this_turn:
            return
        if enemy is not None and b.in_range(player, enemy, 1):
            b.basic_attack(player, enemy)
            self._sync_attack_animations()
        else:
            tx = enemy.x if enemy is not None else player.x
            ty = max(0, enemy.y - 1) if enemy is not None else max(0, player.y - 1)
            self._slash_fx.append(SlashFx(float(player.x), float(player.y), float(tx), float(ty), "melee", (220, 224, 240)))
            self._popups.append(DamagePopup(float(tx), float(ty), 0, False, TEXT_MUTED))
            b.add_log(f"{player.name} swung Basic Attack — Miss!")
        self._has_acted_this_turn = True
        self._perform_end_turn()

    def _execute_player_skill(self, player: Combatant, sk, enemy: Combatant | None) -> None:
        """Execute a skill (strict 1-action-per-turn; out-of-range whiffs into empty space & ends turn)."""
        b = self.battle
        if self._has_acted_this_turn:
            return
        avail = player.sheet.skill_status(sk, current_sp=player.sp)
        if avail.gated or not avail.affordable:
            return
        is_support = sk.base_action in ("Buff", "Heal", "Dash")
        if not is_support and enemy is not None:
            if sk.pattern is not None:
                in_rng = any((e.x, e.y) in b.skill_target_tiles(player, sk, enemy) for e in b.enemy_units)
            else:
                in_rng = b.in_range(player, enemy, b.skill_range(sk))
            if not in_rng:
                # Whiff mechanic: fire animation into empty space, log Miss, consume SP & end turn
                player.spend_sp(sk.sp_cost)
                tx, ty = enemy.x, enemy.y
                fx_col = AFFINITY_FX_COLORS.get(sk.affinity or "", (246, 206, 92))
                self._slash_fx.append(SlashFx(float(player.x), float(player.y), float(tx), float(ty), sk.base_action, fx_col))
                self._popups.append(DamagePopup(float(tx), float(ty), 0, False, fx_col))
                self._attack_banner = f"{player.name}: {sk.name} — MISS!"
                self._banner_timer = 1.2
                b.add_log(f"{player.name} cast {sk.name} — Miss!")
                self._has_acted_this_turn = True
                self._perform_end_turn()
                return
        if enemy is not None:
            b.use_skill(player, sk, enemy)
            self._sync_attack_animations()
            self._has_acted_this_turn = True
            self._perform_end_turn()

    def handle_event(self, event: pygame.event.Event) -> None:
        b = self.battle
        self._sync_clash_state()

        # Priority input handling during Clash minigames (A: Footwork, B: Blade-Lock, C: Elemental Seal) & Shove
        if b.pending_clash is not None:
            clash = b.pending_clash
            key_to_clash = {
                pygame.K_w: "N", pygame.K_UP: "N",
                pygame.K_d: "E", pygame.K_RIGHT: "E",
                pygame.K_s: "S", pygame.K_DOWN: "S",
                pygame.K_a: "W", pygame.K_LEFT: "W",
            }
            elem_hotkeys = {
                pygame.K_1: "Fire", pygame.K_2: "Water", pygame.K_3: "Earth",
                pygame.K_4: "Air", pygame.K_5: "Light", pygame.K_6: "Dark",
            }
            if event.type == pygame.KEYDOWN:
                if self._clash_mode == "prompts":
                    if clash.clash_kind == "blade_lock":
                        if event.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_b):
                            self._submit_blade_lock_tap()
                    elif clash.clash_kind == "elemental_seal":
                        if event.key in elem_hotkeys:
                            self._submit_elemental_seal(elem_hotkeys[event.key])
                    elif event.key in key_to_clash:
                        self._submit_clash_input(key_to_clash[event.key])
                elif self._clash_mode == "shove":
                    if event.key in key_to_clash:
                        self._finish_shove(key_to_clash[event.key])
                    elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self._finish_shove(self._best_shove_direction())
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = event.pos
                if self._clash_mode == "prompts":
                    if clash.clash_kind == "blade_lock":
                        self._submit_blade_lock_tap()
                        return
                    if clash.clash_kind == "elemental_seal":
                        for el, rect in self._elem_btn_rects.items():
                            if rect.collidepoint(pos):
                                self._submit_elemental_seal(el)
                                return
                        return
                    for dkey, rect in self._clash_quad_rects.items():
                        if rect.collidepoint(pos):
                            self._submit_clash_input(dkey)
                            return
                    tile = self._screen_to_tile(pos)
                    if tile is not None:
                        vecs = clash_direction_vectors(clash.player_unit, clash.enemy_unit)
                        for dkey, (dx, dy) in vecs.items():
                            if tile == (clash.player_unit.x + dx, clash.player_unit.y + dy):
                                self._submit_clash_input(dkey)
                                return
                elif self._clash_mode == "shove":
                    for dkey, rect in self._shove_btn_rects.items():
                        if rect.collidepoint(pos):
                            self._finish_shove(dkey)
                            return
                    tile = self._screen_to_tile(pos)
                    if tile is not None:
                        for dkey in CLASH_DIRS:
                            dest, moved, _ = b.clash_shove_preview(clash, dkey, gold_win=self._clash_gold_win)
                            if moved > 0 and tile == dest:
                                self._finish_shove(dkey)
                                return
                return
            return

        # 3D Camera orbit/zoom controls (locked during Tactical Engagement to prevent accidental spinning)
        cam_locked = (self.menu_mode == "fight" or self.fight_blend > 0.45)
        if event.type == pygame.KEYDOWN and event.key == pygame.K_v and not cam_locked:
            self.overview_yaw = 0.0
            self.overview_pitch = 0.60
            self.overview_distance = self.default_distance
            self._apply_camera_blend()
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (2, 3):
            if ARENA_RECT.collidepoint(event.pos) and not cam_locked:
                self._dragging_cam = True
                self._last_drag_pos = event.pos
                return
        elif event.type == pygame.MOUSEBUTTONUP and event.button in (2, 3):
            self._dragging_cam = False
            return
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._dragging_cam = False
            self._left_down_empty = False
            self._left_drag_moved = False
            return
        elif event.type == pygame.MOUSEMOTION:
            if (self._dragging_cam or (self._left_down_empty and (event.buttons[0] == 1))) and not cam_locked:
                dx = event.pos[0] - self._last_drag_pos[0]
                dy = event.pos[1] - self._last_drag_pos[1]
                self._last_drag_pos = event.pos
                if math.hypot(event.pos[0] - self._left_down_pos[0], event.pos[1] - self._left_down_pos[1]) > 4:
                    self._left_drag_moved = True
                self.overview_yaw += dx * 0.011
                self.overview_pitch = max(0.30, min(1.24, self.overview_pitch + dy * 0.008))
                self._apply_camera_blend()
                return
            # Track hover over Top-Left Initiative Timeline silhouettes
            self._hovered_timeline_unit_id = None
            for uid, trect in self._timeline_rects:
                if trect.collidepoint(event.pos):
                    self._hovered_timeline_unit_id = uid
                    break

            # Track hover over Bottom-Right Expandable Action Dock
            self._hovered_dock_key = None
            if self.menu_mode == "root" and b.phase == "combat" and not b.finished and b.active_combatant.is_player:
                for key, brect in self._main_btn_rects:
                    hit_rect = brect.copy()
                    if self._dock_expand.get(key, 0.0) > 0.2:
                        hit_rect.x -= int(164 * self._dock_expand[key])
                        hit_rect.w += int(164 * self._dock_expand[key])
                    if hit_rect.collidepoint(event.pos):
                        self._hovered_dock_key = key
                        break

            # Update hovered tile & hovered unit for diegetic UI, rim glow & path preview
            log_visible = (self.menu_mode != "fight" and b.pending_clash is None)
            if (
                self._hovered_dock_key is None
                and self._hovered_timeline_unit_id is None
                and ARENA_RECT.collidepoint(event.pos)
                and not (log_visible and self._log_rect.collidepoint(event.pos))
                and not (self._minimap_box is not None and self.menu_mode == "fight" and self._minimap_box.collidepoint(event.pos))
            ):
                tile = self._screen_to_tile(event.pos)
                self._hovered_tile = tile
                if tile is not None:
                    occ = b._occupied(tile[0], tile[1])
                    self._hovered_unit_id = occ.id if occ is not None else None
                else:
                    self._hovered_unit_id = None
            else:
                self._hovered_tile = None
                self._hovered_unit_id = None
            if self.menu_mode == "fight":
                self.hovered_basic = self._in_basic_circle(event.pos)
                self.hovered_skill_idx = None
                if not self.hovered_basic:
                    for idx, rect in enumerate(self._skill_grid_rects):
                        if rect.collidepoint(event.pos):
                            self.hovered_skill_idx = idx
                            self.selected_skill_idx = idx
                            break
            return
        elif event.type == pygame.MOUSEWHEEL:
            mpos = pygame.mouse.get_pos()
            log_visible = (self.menu_mode != "fight" and b.pending_clash is None)
            if log_visible and self._log_rect.collidepoint(mpos):
                max_scroll = max(0, len(b.log) - 4)
                self._log_scroll = max(0, min(max_scroll, self._log_scroll + event.y))
                return
            if ARENA_RECT.collidepoint(mpos) and not cam_locked:
                self.overview_distance = max(6.8, min(22.0, self.overview_distance - event.y * 0.7))
                self._apply_camera_blend()
                return

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.menu_mode in ("fight", "item"):
                    self.menu_mode = "root"
                else:
                    self.exit_requested = True
                return

            if b.finished:
                if event.key == pygame.K_r:
                    self.reset_requested = True
                elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.exit_requested = True
                return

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
                    self._sync_move_animations()
                return

            if not b.active_combatant.is_player:
                return

            player = b.active_combatant
            enemy = self.current_target(player)
            if enemy is None:
                return

            if self.menu_mode == "item":
                if event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    idx = event.key - pygame.K_1
                    if idx < len(b.items) and b.use_item(player, b.items[idx].id):
                        self.menu_mode = "root"
                return

            # Movement works in root mode (and updates camera target if used in fight)
            move_map = {
                pygame.K_UP: (0, -1), pygame.K_w: (0, -1),
                pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
                pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0),
                pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0),
            }
            if event.key in move_map:
                dx, dy = move_map[event.key]
                b.move_step(player, dx, dy)
                self._sync_move_animations()
                return
            if event.key == pygame.K_q:
                self.cycle_target()
                self._apply_camera_blend()
                return

            if self.menu_mode == "fight":
                skills = self._fight_skills(player)
                if event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5, pygame.K_6):
                    idx = event.key - pygame.K_1
                    if idx < len(skills):
                        self.selected_skill_idx = idx
                        self._execute_player_skill(player, skills[idx], enemy)
                elif event.key in (pygame.K_b, pygame.K_SPACE):
                    self._execute_player_basic_attack(player, enemy)
                elif event.key == pygame.K_f:
                    b.analyze(player, enemy)
                elif event.key in (pygame.K_e, pygame.K_RETURN):
                    self._perform_end_turn()
                return

            # Root 4-button mode shortcuts: 1=Fight, 2=Item, 3=Rest, 4=Run Away
            if event.key == pygame.K_1:
                self.menu_mode = "fight"
                self.selected_skill_idx = 0
            elif event.key == pygame.K_2:
                self.menu_mode = "item"
            elif event.key == pygame.K_3:
                b.rest(player)
                self._perform_end_turn()
            elif event.key == pygame.K_4:
                self.exit_requested = True
            elif event.key in (pygame.K_5, pygame.K_SPACE, pygame.K_RETURN):
                self._perform_end_turn()

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            # Danger Zone Toggle button
            if b.phase == "combat" and not b.finished and b.pending_clash is None and self._danger_btn_rect.collidepoint(pos):
                self.show_danger_zone = not self.show_danger_zone
                return
            # Ignore clicks inside the scrollable battle log panel (only when visible)
            if self.menu_mode != "fight" and b.pending_clash is None and self._log_rect.collidepoint(pos):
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
                    self._selected_place_unit_id = None
                    return
                tile = self._screen_to_tile(pos)
                if tile is not None and ARENA_RECT.collidepoint(pos):
                    tx, ty = tile
                    occ = b._occupied(tx, ty)
                    selected_unit = next(
                        (u for u in b.player_units if u.id == self._selected_place_unit_id), None
                    )
                    if occ is not None and occ.is_player:
                        # Toggle selection: clicking the same unit again deselects it
                        if selected_unit is occ:
                            self._selected_place_unit_id = None
                        else:
                            self._selected_place_unit_id = occ.id
                            for i, u in enumerate(b.player_units):
                                if u is occ:
                                    self.selected_place_idx = i
                                    break
                        return
                    if selected_unit is not None and b.is_valid_deploy_tile(tx, ty):
                        # Click-to-place Selected unit onto valid empty tile (no drag-latching!)
                        b.place_unit(selected_unit, tx, ty)
                        self._sync_move_animations()
                        return
                    # Clicking invalid/unapproachable tile deselects
                    self._selected_place_unit_id = None
                else:
                    self._selected_place_unit_id = None
                # Left-click drag on empty space smoothly orbits the camera
                if ARENA_RECT.collidepoint(pos):
                    self._left_down_empty = True
                    self._left_down_pos = pos
                    self._last_drag_pos = pos
                return

            if not b.active_combatant.is_player:
                return

            player = b.active_combatant
            enemy = self.current_target(player)
            if enemy is None:
                return

            if self.menu_mode == "item":
                if self._sub_back_rect.collidepoint(pos):
                    self.menu_mode = "root"
                    return
                for idx, rect in enumerate(self._item_rects):
                    if rect.collidepoint(pos) and idx < len(b.items):
                        if b.use_item(player, b.items[idx].id):
                            self.menu_mode = "root"
                        return
                return

            if self.menu_mode == "fight":
                # Check middle Basic Attack circle first, then the 6 skill rectangle parts
                if self._in_basic_circle(pos):
                    self._execute_player_basic_attack(player, enemy)
                    return
                skills = self._fight_skills(player)
                for idx, rect in enumerate(self._skill_grid_rects):
                    if rect.collidepoint(pos):
                        if idx < len(skills):
                            self.selected_skill_idx = idx
                            self._execute_player_skill(player, skills[idx], enemy)
                        return
                for key, rect in self._fight_btn_rects:
                    if rect.collidepoint(pos):
                        if key == "analyze":
                            b.analyze(player, enemy)
                        elif key == "end_turn":
                            self._perform_end_turn()
                        elif key == "back":
                            self.menu_mode = "root"
                        return
                # Clicking an enemy on the 2D Tactical Minimap locks onto them & smoothly rotates camera!
                if self._minimap_box is not None and self._minimap_box.collidepoint(pos):
                    ox, oy = self._minimap_box.x + 8, self._minimap_box.y + 19
                    gx = (pos[0] - ox) // max(1, self._minimap_cell)
                    gy = (pos[1] - oy) // max(1, self._minimap_cell)
                    if b.in_bounds(gx, gy):
                        occ = b._occupied(gx, gy)
                        if occ is not None and not occ.is_player:
                            self.selected_target_id = occ.id
                            self._apply_camera_blend()
                    return
                # Clicking an enemy on the zoomed board selects target
                tile = self._screen_to_tile(pos)
                if tile is not None and ARENA_RECT.collidepoint(pos):
                    occ = b._occupied(tile[0], tile[1])
                    if occ is not None and not occ.is_player:
                        self.selected_target_id = occ.id
                        self._apply_camera_blend()
                return

            # Check Bottom-Right Expandable Action Dock BEFORE board click-to-move
            for key, rect in self._main_btn_rects:
                hit_rect = rect.copy()
                if self._dock_expand.get(key, 0.0) > 0.2:
                    hit_rect.x -= int(164 * self._dock_expand[key])
                    hit_rect.w += int(164 * self._dock_expand[key])
                if hit_rect.collidepoint(pos):
                    if key == "fight":
                        self.menu_mode = "fight"
                        self.selected_skill_idx = 0
                    elif key == "item":
                        self.menu_mode = "item"
                    elif key == "rest":
                        b.rest(player)
                        self._perform_end_turn()
                    elif key == "run":
                        self.exit_requested = True
                    return

            # Click on board tile in root mode (click-to-move, inspect ally, or basic attack)
            tile = self._screen_to_tile(pos)
            if tile is not None and ARENA_RECT.collidepoint(pos):
                tx, ty = tile
                occ = b._occupied(tx, ty)
                if occ is not None and occ.is_player:
                    self._inspected_unit_id = occ.id
                    return
                if occ is not None and not occ.is_player:
                    self._inspected_unit_id = None
                    self.selected_target_id = occ.id
                    if b.in_range(player, occ, 1):
                        self._execute_player_basic_attack(player, occ)
                elif b.can_move_to(player, tx, ty):
                    self._inspected_unit_id = None
                    b.move_step(player, tx - player.x, ty - player.y)
                    self._sync_move_animations()
                else:
                    self._inspected_unit_id = None
                return

            # Empty arena left-drag orbits camera
            if ARENA_RECT.collidepoint(pos):
                self._left_down_empty = True
                self._left_down_pos = pos
                self._last_drag_pos = pos
                return

            # Root 4-button bar
            for key, rect in self._main_btn_rects:
                if rect.collidepoint(pos):
                    if key == "fight":
                        self.menu_mode = "fight"
                        self.selected_skill_idx = 0
                    elif key == "item":
                        self.menu_mode = "item"
                    elif key == "rest":
                        b.rest(player)
                        self._perform_end_turn()
                    elif key == "run":
                        self.exit_requested = True
                    return

    # -- rendering -----------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        surface.fill((12, 16, 26))
        self._draw_arena_3d(surface)
        self._draw_unified_overlays(surface)

    def _draw_top_strip(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(6, 6, VIEW_W - 12, 26)
        pygame.draw.rect(surface, PANEL_BG, bar, border_radius=5)
        pygame.draw.rect(surface, BORDER_INNER, bar, 1, border_radius=5)

        b = self.battle
        if b.phase == "placement":
            title = self._font_sm.render("STRATEGY PHASE", True, GOLD_ACCENT)
            surface.blit(title, (14, 13))
            sub = self._font_sm.render("Drag or click units to position your party", True, TEXT_MUTED)
            surface.blit(sub, (title.get_width() + 28, 13))
            return

        focus = b.player_combatant
        hp = focus.sheet.get_stat("hp")
        hp_s = f"HP {int(hp.current_units or 0)}/{int(hp.capacity_units)}" if hp else ""
        mov_s = f"Mov {focus.moves_left}/{focus.move_range}"
        crit_s = f"Crit {int(focus.sheet.crit_chance)}%"
        sp_s = f"SP {focus.sp}/{MAX_SP}"

        left_txt = f"R{b.round_num} | {focus.name} Lv{focus.sheet.level}  {hp_s}  {mov_s}  {crit_s}  {sp_s}"
        surface.blit(self._font_sm.render(left_txt, True, TEXT_PRIMARY), (12, 13))

        last_msg = b.log[-1] if b.log else ""
        if last_msg:
            col = GOLD_ACCENT if last_msg.startswith("LEVEL UP!") or last_msg.startswith("Victory!") else TEXT_MUTED
            if len(last_msg) > 36:
                last_msg = last_msg[:33] + "..."
            m_surf = self._font_sm.render(last_msg, True, col)
            surface.blit(m_surf, (VIEW_W - 12 - m_surf.get_width(), 13))

    def _draw_sky_and_motes(self, surface: pygame.Surface) -> None:
        """Render twilight sky backdrop, soft drifting clouds, and floating embers/motes."""
        surface.blit(self._sky_surface, ARENA_RECT.topleft)
        # Soft drifting twilight cloud bands
        for i in range(4):
            cw, ch = 150 + i * 28, 28 + (i % 2) * 14
            cx = int(((i * 190 + self.anim_time * (6 + i * 2)) % (ARENA_RECT.width + cw)) - cw)
            cy = ARENA_RECT.top + 38 + i * 64
            cloud = pygame.Surface((cw, ch), pygame.SRCALPHA)
            pygame.draw.ellipse(cloud, (52, 46, 86, 48), (0, 0, cw, ch))
            pygame.draw.ellipse(cloud, (84, 62, 102, 32), (cw // 6, 4, int(cw * 0.65), ch - 6))
            surface.blit(cloud, (ARENA_RECT.left + cx, cy))

        # Subtle glowing ambient dust motes / warm embers
        for i, (bx, by, spd, rad) in enumerate(self._ambient_motes):
            px = ARENA_RECT.left + int((bx + math.sin(self.anim_time * 0.6 + i) * 18) % ARENA_RECT.width)
            py = ARENA_RECT.top + int((by - self.anim_time * spd * 12) % ARENA_RECT.height)
            r = max(1, int(rad))
            col = (255, 206, 134, 90) if i % 3 == 0 else (156, 208, 255, 75)
            mote = pygame.Surface((r * 2 + 2, r * 2 + 2), pygame.SRCALPHA)
            pygame.draw.circle(mote, col, (r + 1, r + 1), r)
            surface.blit(mote, (px, py))

    def _draw_arena_3d(self, surface: pygame.Surface) -> None:
        b = self.battle
        focus_player = self.placement_unit if b.phase == "placement" else b.player_combatant
        enemy = self.current_target(focus_player)

        pygame.draw.rect(surface, (14, 18, 34), ARENA_RECT, border_radius=8)
        prev_clip = surface.get_clip()
        surface.set_clip(ARENA_RECT.inflate(-2, -2))

        # Subtle micro-shake offset on heavy attack impacts
        shake_ox = shake_oy = 0.0
        if self._shake_timer > 0 and self._shake_mag > 0:
            shake_ox = math.sin(self.anim_time * 88.0) * self._shake_mag * (self._shake_timer / 0.16)
            shake_oy = math.cos(self.anim_time * 74.0) * self._shake_mag * 0.7 * (self._shake_timer / 0.16)

        # 0. Atmospheric twilight void backdrop + clouds + floating embers
        self._draw_sky_and_motes(surface)

        hw = b.width / 2.0
        hh = b.height / 2.0

        # Soft ambient shadow / arcane aura beneath the floating island block
        glow_pt = self.camera.project((0.0, 0.0, -1.65))
        gx_c, gy_c = int(glow_pt[0] + shake_ox), int(glow_pt[1] + shake_oy)
        aura = pygame.Surface((320, 96), pygame.SRCALPHA)
        pygame.draw.ellipse(aura, (8, 10, 22, 130), (0, 0, 320, 96))
        pygame.draw.ellipse(aura, (72, 148, 224, 28), (44, 16, 232, 64))
        surface.blit(aura, (gx_c - 160, gy_c - 48))

        # 1. Thick multi-layered 3D floating island diorama (suspended in air)
        island_faces: list[Face3D] = []
        # Top grass/moss rim slab directly supporting the board
        island_faces.extend(box_faces(
            -hw - 0.42, -hh - 0.42, -0.22,
            hw + 0.42, hh + 0.42, -0.02,
            top_color=(72, 118, 72),
            side_color=(56, 86, 58),
            edge_color=(42, 62, 44),
        ))
        # Upper carved ruin stonework ledge
        island_faces.extend(box_faces(
            -hw - 0.36, -hh - 0.36, -0.62,
            hw + 0.36, hh + 0.36, -0.22,
            top_color=(82, 80, 92),
            side_color=(68, 66, 78),
            edge_color=(46, 46, 56),
        ))
        # Stepped earthen/slate rocky underside tapering inward
        island_faces.extend(box_faces(
            -hw + 0.28, -hh + 0.28, -1.04,
            hw - 0.28, hh - 0.28, -0.62,
            top_color=(62, 56, 62),
            side_color=(52, 46, 54),
            edge_color=(36, 32, 40),
        ))
        island_faces.extend(box_faces(
            -hw + 1.15, -hh + 1.15, -1.46,
            hw - 1.15, hh - 1.15, -1.04,
            top_color=(46, 42, 50),
            side_color=(40, 36, 44),
            edge_color=(28, 24, 34),
            include_bottom=True,
        ))
        # Hanging carved cliff shards beneath corners for true floating silhouette
        for cx in (-hw + 0.7, hw - 0.7):
            for cy in (-hh + 0.7, hh - 0.7):
                island_faces.extend(box_faces(
                    cx - 0.32, cy - 0.32, -1.28,
                    cx + 0.32, cy + 0.32, -0.62,
                    top_color=(64, 62, 74),
                    side_color=(48, 46, 58),
                    edge_color=(32, 32, 42),
                ))
        self.camera.render_faces(surface, island_faces, offset_xy=(shake_ox, shake_oy))

        # 2. Outer parapet rails, corner ruin pillars w/ crystal braziers & border props
        board_faces: list[Face3D] = []
        parapet_top = (128, 118, 94)
        parapet_side = (72, 72, 86)
        parapet_edge = (96, 92, 78)
        board_faces.extend(box_faces(-hw - 0.38, -hh - 0.38, -0.02, hw + 0.38, -hh - 0.08, 0.12,
                                     top_color=parapet_top, side_color=parapet_side, edge_color=parapet_edge))
        board_faces.extend(box_faces(-hw - 0.38, hh + 0.08, -0.02, hw + 0.38, hh + 0.38, 0.12,
                                     top_color=parapet_top, side_color=parapet_side, edge_color=parapet_edge))
        board_faces.extend(box_faces(-hw - 0.38, -hh - 0.08, -0.02, -hw - 0.08, hh + 0.08, 0.12,
                                     top_color=parapet_top, side_color=parapet_side, edge_color=parapet_edge))
        board_faces.extend(box_faces(hw + 0.08, -hh - 0.08, -0.02, hw + 0.38, hh + 0.08, 0.12,
                                     top_color=parapet_top, side_color=parapet_side, edge_color=parapet_edge))

        # Corner ruin pillars with glowing crystals (crimson on enemy side, cyan on player side)
        for cx in (-hw - 0.24, hw + 0.24):
            for cy in (-hh - 0.24, hh + 0.24):
                crys_col = (242, 92, 96) if cy < 0 else (98, 212, 252)
                board_faces.extend(box_faces(cx - 0.16, cy - 0.16, -0.02, cx + 0.16, cy + 0.16, 0.46,
                                             top_color=(152, 136, 98), side_color=(82, 86, 104), edge_color=(112, 102, 82)))
                board_faces.extend(frustum_faces(cx, cy, 0.46, 0.74, 0.12, 0.0, 6, crys_col))

        # Decorative border moss shrubs / carved stone blocks on non-playable rims
        for mx in (-hw + 1.5, hw - 1.5):
            for my in (-hh - 0.24, hh + 0.24):
                board_faces.extend(box_faces(mx - 0.20, my - 0.11, 0.12, mx + 0.20, my + 0.11, 0.26,
                                             top_color=(78, 146, 82), side_color=(48, 96, 54), edge_color=(36, 66, 40)))
        board_faces.extend(box_faces(-1.0, -hh - 0.36, 0.12, 1.0, -hh - 0.09, 0.34,
                                     top_color=(172, 138, 78), side_color=(96, 64, 54), edge_color=(206, 168, 96)))

        skill_preview: set[tuple[int, int]] = set()
        if (
            b.phase == "combat"
            and self.menu_mode == "fight"
            and not b.finished
            and b.active_combatant.is_player
            and not self.hovered_basic
        ):
            skills = self._fight_skills(focus_player)
            if 0 <= self.selected_skill_idx < len(skills):
                sk = skills[self.selected_skill_idx]
                skill_preview = set(b.skill_target_tiles(focus_player, sk, enemy))

        reachable = (
            set(b.reachable_adjacent_tiles(focus_player))
            if (b.phase == "combat" and not b.finished and b.active_combatant.is_player and self.menu_mode in ("root", "fight"))
            else set()
        )

        # Smooth Tactical Engagement morph factor (0 = tabletop board, 1 = ground-level battlefield)
        engage = self.fight_blend * self.fight_blend * (3.0 - 2.0 * self.fight_blend)

        # 3-4-3 Territory Tiles with subtle 3D height relief & Tactical Engagement terrain extrusion
        for gy in range(b.height):
            zone = b.tile_zone(gy)
            for gx in range(b.width):
                micro_h = (((gx * 17 + gy * 31) % 3) - 1) * 0.012
                # Subtle rolling terrain ripple that rises smoothly during Tactical Engagement
                ripple_h = engage * 0.055 * math.sin(gx * 1.1 + gy * 0.9)
                z_top = b.elevation_at(gx, gy) + 0.03 + micro_h + ripple_h
                light_sq = (gx + gy) % 2 == 0
                if zone == "player":
                    # Subtle tactical sapphire-blue territory (bottom 3 rows)
                    top_col = (68, 108, 152) if light_sq else (50, 82, 120)
                    side_col = (34, 56, 86)
                    edge_col = (94, 146, 198) if b.phase == "placement" else (78, 114, 154)
                elif zone == "enemy":
                    # Subtle crimson territory (top 3 rows)
                    top_col = (138, 72, 78) if light_sq else (106, 54, 62)
                    side_col = (68, 36, 44)
                    edge_col = (182, 96, 102) if b.phase == "placement" else (142, 78, 86)
                else:
                    # Neutral No-Man's-Land (middle 4 rows): weathered earth/stone
                    top_col = (126, 120, 114) if light_sq else (94, 90, 86)
                    side_col = (62, 58, 56)
                    edge_col = (146, 138, 128)

                # Keep 3D terrain textures clearly visible (no heavy solid fills for reachable/skill tiles)
                x0, y0 = gx - hw + 0.025, gy - hh + 0.025
                x1, y1 = gx + 1 - hw - 0.025, gy + 1 - hh - 0.025
                board_faces.extend(
                    box_faces(x0, y0, -0.02, x1, y1, z_top,
                              top_color=top_col, side_color=side_col,
                              edge_color=edge_col)
                )

                # Extrude subtle 3D battlefield rocks, grass tufts & ruin pillars along tile edges during engagement
                if engage > 0.04:
                    th = (gx * 43 + gy * 29) % 11
                    if th in (0, 3, 7):
                        # Low rocky outcrop / mossy boulder on outer tile corner
                        rx = x0 + 0.12 if (th % 2 == 0) else x1 - 0.18
                        ry = y0 + 0.12 if (gy % 2 == 0) else y1 - 0.18
                        rh = (0.14 if th == 0 else 0.09) * engage
                        col_t = (118, 124, 136) if th == 0 else (76, 142, 82)
                        col_s = (72, 76, 88) if th == 0 else (48, 96, 56)
                        board_faces.extend(
                            box_faces(rx, ry, z_top, rx + 0.11, ry + 0.11, z_top + rh,
                                      top_color=col_t, side_color=col_s, edge_color=(42, 46, 58))
                        )
                    elif th == 5 and (gx in (0, b.width - 1) or gy in (0, b.height - 1)):
                        # Rising ruined stone pillar framing the far battlefield border
                        ph = 0.42 * engage
                        board_faces.extend(
                            box_faces(x0 + 0.06, y0 + 0.06, z_top, x0 + 0.22, y0 + 0.22, z_top + ph,
                                      top_color=(154, 146, 132), side_color=(98, 92, 86), edge_color=(64, 60, 56))
                        )

        self.camera.render_faces(surface, board_faces, offset_xy=(shake_ox, shake_oy))

        # 3. Color-coded glowing tile border outlines (fill ONLY the hovered tile under cursor)
        danger_tiles = self._compute_danger_tiles() if self.show_danger_zone else set()
        for gx, gy in danger_tiles:
            quad, _ = self._tile_top_quad(gx, gy)
            if len(quad) >= 3:
                pygame.draw.polygon(surface, (232, 62, 74), quad, 2)

        threatened_enemies: set[str] = set()
        if skill_preview:
            for e_unit in b.enemy_units:
                if (e_unit.x, e_unit.y) in skill_preview:
                    threatened_enemies.add(e_unit.id)
            pulse = 0.55 + 0.45 * math.sin(self.anim_time * 6.0)
            for gx, gy in skill_preview:
                quad, _ = self._tile_top_quad(gx, gy)
                if len(quad) >= 3:
                    col = (255, int(112 + 78 * pulse), 62)
                    pygame.draw.polygon(surface, col, quad, 2)

        for gx, gy in reachable:
            quad, _ = self._tile_top_quad(gx, gy)
            if len(quad) >= 3:
                pygame.draw.polygon(surface, (82, 206, 255), quad, 2)

        # Subtle fill ONLY on the single tile currently under the mouse cursor
        if self._hovered_tile is not None and b.pending_clash is None:
            hx, hy = self._hovered_tile
            hquad, _ = self._tile_top_quad(hx, hy)
            if len(hquad) >= 3:
                is_valid = (
                    (b.phase == "placement" and b.is_valid_deploy_tile(hx, hy))
                    or (hx, hy) in reachable
                    or (hx, hy) in skill_preview
                )
                hcol = (
                    (255, 198, 72) if (hx, hy) in skill_preview
                    else ((86, 214, 255) if is_valid else (210, 224, 245))
                )
                hfill = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
                pygame.draw.polygon(hfill, (*hcol, 58), hquad)
                surface.blit(hfill, (0, 0))
                pygame.draw.polygon(surface, hcol, hquad, 2)
            # Dotted path preview ONLY from an actively selected unit (no stray yellow lines in Strategy Phase!)
            if b.phase == "placement":
                if self._selected_place_unit_id is not None and b.is_valid_deploy_tile(hx, hy):
                    sel_u = next((u for u in b.player_units if u.id == self._selected_place_unit_id), None)
                    if sel_u is not None and (hx, hy) != (sel_u.x, sel_u.y):
                        self._draw_dotted_arc(surface, sel_u.x, sel_u.y, hx, hy, (110, 224, 255), arch=0.32)
            elif (hx, hy) in reachable:
                self._draw_dotted_arc(surface, focus_player.x, focus_player.y, hx, hy, (110, 224, 255), arch=0.32)
        # Dotted aiming arc from active unit to target enemy during Fight skill selection
        if (
            self.menu_mode == "fight"
            and b.phase == "combat"
            and not b.finished
            and b.active_combatant.is_player
            and enemy is not None
            and enemy.is_alive
            and b.pending_clash is None
        ):
            self._draw_dotted_arc(surface, focus_player.x, focus_player.y, enemy.x, enemy.y, (255, 198, 86), arch=0.65)

        # Active unit ring (NO yellow selection border during Strategy Phase!)
        if not b.finished and focus_player.is_alive and b.phase == "combat" and b.active_combatant.is_player:
            quad, _ = self._tile_top_quad(focus_player.x, focus_player.y)
            if len(quad) >= 3:
                pygame.draw.polygon(surface, YELLOW_TURN, quad, 2)
        if enemy is not None and enemy.is_alive:
            quad, _ = self._tile_top_quad(enemy.x, enemy.y)
            if len(quad) >= 3:
                pygame.draw.polygon(surface, ACCENT_RED, quad, 2)

        if b.pending_clash is not None:
            self._draw_clash_board_wards(surface, b.pending_clash)

        # 4. 3D chess-piece models (sorted back-to-front using animated visual positions!)
        living = [u for u in b.combatants if u.is_alive]
        piece_depth: list[tuple[float, Combatant]] = []
        for c in living:
            vx, vy, _ = self.get_visual_pos(c)
            wx, wy, wz = self._world_tile_center(vx + 0.5, vy + 0.5, b.elevation_at(c.x, c.y) + 0.03)
            _, _, depth = self.camera.project((wx, wy, wz))
            piece_depth.append((depth, c))
        piece_depth.sort(key=lambda item: item[0], reverse=True)

        # Smooth scale morph: shrink units to human-proportioned scale inside open tiles during Tactical Engagement
        base_scale = min(1.0, 6.8 / max(1, b.width), 6.8 / max(1, b.height))
        piece_scale = base_scale * (1.0 - 0.52 * engage)
        for _, c in piece_depth:
            self._draw_combatant_piece_3d(surface, c, focus_player, piece_scale, is_threatened=(c.id in threatened_enemies))

        # Atmospheric horizon depth-of-field haze across far edge during Tactical Engagement
        if engage > 0.08:
            haze_h = 110
            haze = pygame.Surface((ARENA_RECT.width, haze_h), pygame.SRCALPHA)
            for hy in range(haze_h):
                ha = int(96 * engage * ((1.0 - hy / haze_h) ** 1.8))
                pygame.draw.line(haze, (32, 34, 58, ha), (0, hy), (ARENA_RECT.width, hy))
            surface.blit(haze, ARENA_RECT.topleft)

        self._sync_move_animations()
        self._sync_attack_animations()

        # 5. Diegetic sleek thin health bars for all living units; hover-only stat/move tags
        if self.clash_blend < 0.25:
            for _, c in piece_depth:
                self._draw_diegetic_health_bar(surface, c, focus_player, piece_scale)
                if c.id == self._hovered_unit_id:
                    self._draw_hover_unit_tag(surface, c, focus_player, piece_scale)

        # 5b. 3D slash/projectile combat FX, flying Clash projectile & floating damage numbers
        self._draw_slash_fx(surface)
        if b.pending_clash is not None and self._clash_mode == "prompts" and b.pending_clash.clash_kind == "footwork":
            self._draw_clash_projectile_3d(surface, b.pending_clash)
        self._draw_damage_popups(surface)

        # 5c. Left Turn Order portrait strip & top action callout banner
        if b.phase == "combat":
            self._draw_turn_order_strip(surface)
        if b.pending_clash is not None:
            self._draw_clash_overlay(surface, b.pending_clash)
        elif self._banner_timer > 0 and self._attack_banner:
            self._draw_action_banner(surface)

        # 6. Tactical Engagement: left-side 10x10 Minimap + projected HP/Hit preview + compact right-edge Skill HUD
        if (
            self.menu_mode == "fight"
            and b.phase == "combat"
            and not b.finished
            and b.pending_clash is None
            and b.active_combatant.is_player
        ):
            self._draw_tactical_minimap(surface, focus_player, enemy, skill_preview, threatened_enemies)
            if enemy is not None and enemy.is_alive:
                self._draw_target_damage_preview(surface, focus_player, enemy)
            self._draw_fight_panel_overlay(surface, focus_player, enemy)

        # 7. Scrollable semi-transparent Combat & Event Log box (hidden during Fight overlay)
        if self.menu_mode != "fight" and b.pending_clash is None:
            self._draw_battle_log_panel(surface)

        surface.set_clip(prev_clip)
        pygame.draw.rect(surface, BORDER_INNER, ARENA_RECT, 1, border_radius=8)

    def _draw_clash_board_wards(self, surface: pygame.Surface, clash: ClashChallenge) -> None:
        """Render glowing directional chess-tile wards (Footwork Prompts) or Shove targets on the 3D board."""
        b = self.battle
        if self._clash_mode == "prompts":
            if clash.clash_kind != "footwork":
                return
            pu, eu = clash.player_unit, clash.enemy_unit
            vecs = clash_direction_vectors(pu, eu)
            active_dir = clash.prompts[self._clash_idx] if self._clash_idx < len(clash.prompts) else None
            is_gold = (clash.gold_index == self._clash_idx)
            z = b.elevation_at(pu.x, pu.y) + 0.04
            for dkey, (dx, dy) in vecs.items():
                tx, ty = pu.x + dx, pu.y + dy
                corners = [
                    self._world_tile_center(tx + 0.06, ty + 0.06, z),
                    self._world_tile_center(tx + 0.94, ty + 0.06, z),
                    self._world_tile_center(tx + 0.94, ty + 0.94, z),
                    self._world_tile_center(tx + 0.06, ty + 0.94, z),
                ]
                quad, depth = self.camera.project_poly(corners)
                if len(quad) < 3 or depth <= 0.45:
                    continue
                is_target = (dkey == active_dir)
                fill_rgba = (
                    (252, 206, 54, 150) if (is_target and is_gold)
                    else ((64, 212, 248, 130) if is_target else (38, 62, 92, 72))
                )
                border_col = YELLOW_TURN if (is_target and is_gold) else ((120, 236, 255) if is_target else (94, 128, 176))
                ward_s = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
                pygame.draw.polygon(ward_s, fill_rgba, quad)
                surface.blit(ward_s, (0, 0))
                pygame.draw.polygon(surface, border_col, quad, 3 if is_target else 1)

                cx, cy, _ = self.camera.project(self._world_tile_center(tx + 0.5, ty + 0.5, z + 0.06))
                key_lbl = CLASH_KEY_NAMES[dkey]
                badge = self._font_md.render(f"[{key_lbl}]", True, TEXT_PRIMARY if is_target else TEXT_MUTED)
                surface.blit(badge, (int(cx) - badge.get_width() // 2, int(cy) - badge.get_height() // 2))
            return

        # Shove preview tiles around enemy unit
        eu = clash.enemy_unit
        ez = b.elevation_at(eu.x, eu.y) + 0.05
        e_pt = self._board_point(eu.x + 0.5, eu.y + 0.5, ez + 0.15)
        for dkey in CLASH_DIRS:
            (dx, dy), moved, allies = b.clash_shove_preview(clash, dkey, gold_win=self._clash_gold_win)
            if moved <= 0:
                continue
            corners = [
                self._world_tile_center(dx + 0.08, dy + 0.08, ez),
                self._world_tile_center(dx + 0.92, dy + 0.08, ez),
                self._world_tile_center(dx + 0.92, dy + 0.92, ez),
                self._world_tile_center(dx + 0.08, dy + 0.92, ez),
            ]
            quad, depth = self.camera.project_poly(corners)
            if len(quad) < 3 or depth <= 0.45:
                continue
            col = GOLD_ACCENT if allies else ACCENT_GREEN
            ws = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
            pygame.draw.polygon(ws, (*col, 118), quad)
            surface.blit(ws, (0, 0))
            pygame.draw.polygon(surface, col, quad, 2)
            d_pt = self._board_point(dx + 0.5, dy + 0.5, ez + 0.15)
            pygame.draw.line(surface, col, e_pt, d_pt, 2)
            key_lbl = CLASH_KEY_NAMES[dkey]
            tag = f"[{key_lbl}] ASSIST!" if allies else f"[{key_lbl}] Push {moved}"
            ts = self._font_sm.render(tag, True, TEXT_PRIMARY)
            surface.blit(ts, (int(d_pt[0]) - ts.get_width() // 2, int(d_pt[1]) - ts.get_height() // 2))
            for ally in allies:
                a_pt = self._board_point(ally.x + 0.5, ally.y + 0.5, ez + 0.35)
                pygame.draw.line(surface, YELLOW_TURN, a_pt, d_pt, 2)

    def _draw_clash_projectile_3d(self, surface: pygame.Surface, clash: ClashChallenge) -> None:
        """Render flying elemental projectile racing across tiles during the Clash."""
        if clash.prompt_window <= 0:
            return
        u = max(0.0, min(1.0, 1.0 - self._clash_timer / clash.prompt_window))
        start, end = (clash.attacker, clash.target)
        p0 = self._board_point(start.x + 0.5, start.y + 0.5, 0.72)
        p1 = self._board_point(end.x + 0.5, end.y + 0.5, 0.72 + 0.32 * math.sin(math.pi * u))
        px = p0[0] + (p1[0] - p0[0]) * u
        py = p0[1] + (p1[1] - p0[1]) * u
        fx_col = AFFINITY_FX_COLORS.get(clash.skill.affinity or "", (252, 206, 92))
        pygame.draw.line(surface, fx_col, p0, (px, py), 3)
        pygame.draw.circle(surface, (255, 252, 234), (int(px), int(py)), 7)
        pygame.draw.circle(surface, fx_col, (int(px), int(py)), 11, 2)

    def _draw_clash_overlay(self, surface: pygame.Surface, clash: ClashChallenge) -> None:
        """Render top Clash banner, spark pips, collapsing ring & 4 directional compass pads."""
        top = pygame.Rect(108, ARENA_RECT.top + 8, 502, 42)
        ts = pygame.Surface(top.size, pygame.SRCALPHA)
        ts.fill((12, 14, 22, 226))
        surface.blit(ts, top.topleft)
        pygame.draw.rect(surface, GOLD_ACCENT, top, 2, border_radius=6)

        if self._clash_mode == "shove":
            hd = self._font_md.render("CLASH WON! Choose Shove Direction (1-2 Tiles)", True, GOLD_ACCENT)
            surface.blit(hd, (top.centerx - hd.get_width() // 2, top.y + 6))
            sub = self._font_sm.render("Shove near another ally for an automatic Follow-Up Strike!", True, ACCENT_GREEN)
            surface.blit(sub, (top.centerx - sub.get_width() // 2, top.y + 24))
            return

        if clash.clash_kind == "blade_lock":
            self._draw_blade_lock_overlay(surface, clash, top)
            return
        if clash.clash_kind == "elemental_seal":
            self._draw_elemental_seal_overlay(surface, clash, top)
            return

        role_lbl = "DEFEND CLASH" if clash.is_defending else "PROJECTILE CLASH"
        hd = self._font_sm.render(
            f"{role_lbl}  |  {clash.skill.name}  [W/A/S/D or Click]", True, GOLD_ACCENT
        )
        surface.blit(hd, (top.centerx - hd.get_width() // 2, top.y + 5))

        # Sequence pips (3 to 5 sparks)
        total = len(clash.prompts)
        pip_gap = 24
        px0 = top.centerx - ((total - 1) * pip_gap) // 2
        py = top.y + 28
        for i in range(total):
            st = self._clash_results[i] if i < len(self._clash_results) else "pending"
            is_cur = (i == self._clash_idx)
            is_g = (clash.gold_index == i)
            col = (
                GOLD_ACCENT if st == "gold" or (is_cur and is_g)
                else (ACCENT_GREEN if st == "hit" else (ACCENT_RED if st == "miss" else ((96, 226, 255) if is_cur else TEXT_DIM)))
            )
            pygame.draw.circle(surface, col, (px0 + i * pip_gap, py), 8 if is_cur else 6)
            pygame.draw.circle(surface, TEXT_PRIMARY if is_cur else (20, 24, 34), (px0 + i * pip_gap, py), 8 if is_cur else 6, 1)
            dl = self._font_sm.render(CLASH_KEY_NAMES[clash.prompts[i]], True, (14, 16, 24) if st != "pending" or is_cur else TEXT_PRIMARY)
            surface.blit(dl, (px0 + i * pip_gap - dl.get_width() // 2, py - dl.get_height() // 2))

        # Collapsing Spatial Reflex Ring + 4 Clickable Compass Quadrants
        cx, cy = ARENA_RECT.centerx + 16, ARENA_RECT.centery - 14
        active_dir = clash.prompts[self._clash_idx] if self._clash_idx < total else None
        is_gold = (clash.gold_index == self._clash_idx)
        ratio = max(0.0, min(1.0, self._clash_timer / max(0.05, clash.prompt_window)))

        pygame.draw.circle(surface, (18, 22, 34), (cx, cy), 22)
        pygame.draw.circle(surface, GOLD_ACCENT if is_gold else (120, 228, 255), (cx, cy), 22, 2)
        collapse_r = 22 + int(42 * ratio)
        ring_col = YELLOW_TURN if is_gold else ((88, 228, 255) if ratio > 0.3 else ACCENT_RED)
        pygame.draw.circle(surface, ring_col, (cx, cy), collapse_r, 3)

        if active_dir is not None:
            key_txt = self._font_lg.render(CLASH_KEY_NAMES[active_dir], True, YELLOW_TURN if is_gold else TEXT_PRIMARY)
            surface.blit(key_txt, (cx - key_txt.get_width() // 2, cy - key_txt.get_height() // 2))

        quad_boxes = {
            "N": pygame.Rect(cx - 24, cy - 66, 48, 24),
            "S": pygame.Rect(cx - 24, cy + 42, 48, 24),
            "W": pygame.Rect(cx - 84, cy - 12, 48, 24),
            "E": pygame.Rect(cx + 36, cy - 12, 48, 24),
        }
        arrow_names = {"N": "W ^", "S": "S v", "W": "< A", "E": "D >"}
        self._clash_quad_rects = quad_boxes
        for dkey, qr in quad_boxes.items():
            lit = (dkey == active_dir)
            bg_c = (158, 122, 26) if (lit and is_gold) else ((24, 96, 132) if lit else (16, 20, 30))
            bd_c = YELLOW_TURN if (lit and is_gold) else ((96, 232, 255) if lit else BORDER_INNER)
            pygame.draw.rect(surface, bg_c, qr, border_radius=5)
            pygame.draw.rect(surface, bd_c, qr, 2 if lit else 1, border_radius=5)
            ql = self._font_sm.render(arrow_names[dkey], True, TEXT_PRIMARY if lit else TEXT_MUTED)
            surface.blit(ql, (qr.centerx - ql.get_width() // 2, qr.centery - ql.get_height() // 2))

        if self._clash_feedback_timer > 0 and self._clash_feedback:
            fb_col = GOLD_ACCENT if "CRIT" in self._clash_feedback or "WON" in self._clash_feedback else (ACCENT_GREEN if "!" in self._clash_feedback and "WRONG" not in self._clash_feedback and "SLOW" not in self._clash_feedback else ACCENT_RED)
            fb = self._font_lg.render(self._clash_feedback, True, fb_col)
            surface.blit(fb, (cx - fb.get_width() // 2, cy + 72))

    def _draw_blade_lock_overlay(self, surface: pygame.Surface, clash: ClashChallenge, top: pygame.Rect) -> None:
        """Render B. Blade-Lock nose-to-nose clash sparks, Might gauge & 0.35s Red Guard-Break Eye."""
        in_feint = self._in_red_feint(clash)
        hd_col = ACCENT_RED if in_feint else GOLD_ACCENT
        hd = self._font_sm.render(
            _truncate(self._font_sm, f"BLADE-LOCK! {clash.skill.name}  |  Tap [Space]/Click — Freeze on Red!", top.width - 16),
            True, hd_col,
        )
        surface.blit(hd, (top.centerx - hd.get_width() // 2, top.y + 5))

        rem = max(0.0, clash.duration - self._blade_elapsed)
        sub = self._font_sm.render(
            f"Might Bias: {int(clash.initial_gauge * 100)}%   |   Time: {rem:.1f}s", True, TEXT_MUTED
        )
        surface.blit(sub, (top.centerx - sub.get_width() // 2, top.y + 23))

        p_pt = self._board_point(clash.player_unit.x + 0.5, clash.player_unit.y + 0.5, 0.72)
        e_pt = self._board_point(clash.enemy_unit.x + 0.5, clash.enemy_unit.y + 0.5, 0.72)
        mx, my = int((p_pt[0] + e_pt[0]) * 0.5), int((p_pt[1] + e_pt[1]) * 0.5)
        for ang_deg in range(0, 360, 45):
            rad = math.radians(ang_deg + self.anim_time * 240.0)
            r_out = 18 + int(6 * math.sin(self.anim_time * 18.0 + ang_deg))
            pygame.draw.line(
                surface,
                ACCENT_RED if in_feint else GOLD_ACCENT,
                (mx, my),
                (mx + int(math.cos(rad) * r_out), my + int(math.sin(rad) * r_out)),
                2,
            )

        gw, gh = 300, 22
        gx, gy = ARENA_RECT.centerx - gw // 2, ARENA_RECT.centery + 36
        pygame.draw.rect(surface, (18, 20, 30), (gx - 3, gy - 3, gw + 6, gh + 6), border_radius=6)
        fill_w = max(4, min(gw, int(gw * self._blade_gauge)))
        pygame.draw.rect(surface, ACCENT_RED, (gx, gy, gw, gh), border_radius=4)
        pygame.draw.rect(surface, (66, 178, 242), (gx, gy, fill_w, gh), border_radius=4)
        pygame.draw.line(surface, TEXT_PRIMARY, (gx + gw // 2, gy - 4), (gx + gw // 2, gy + gh + 4), 2)
        pygame.draw.rect(surface, ACCENT_RED if in_feint else GOLD_ACCENT, (gx, gy, gw, gh), 2, border_radius=4)

        p_lbl = self._font_sm.render(clash.player_unit.name, True, TEXT_PRIMARY)
        e_lbl = self._font_sm.render(clash.enemy_unit.name, True, TEXT_PRIMARY)
        surface.blit(p_lbl, (gx + 6, gy + 4))
        surface.blit(e_lbl, (gx + gw - e_lbl.get_width() - 6, gy + 4))

        ecx, ecy = ARENA_RECT.centerx, ARENA_RECT.centery - 28
        if in_feint:
            eye = [(ecx - 34, ecy), (ecx, ecy - 18), (ecx + 34, ecy), (ecx, ecy + 18)]
            pygame.draw.polygon(surface, (52, 10, 14), eye)
            pygame.draw.polygon(surface, ACCENT_RED, eye, 3)
            pygame.draw.circle(surface, ACCENT_RED, (ecx, ecy), 11)
            pygame.draw.circle(surface, (255, 210, 210), (ecx, ecy), 4)
            warn = self._font_lg.render("FREEZE! RED GUARD-BREAK EYE!", True, ACCENT_RED)
            surface.blit(warn, (ecx - warn.get_width() // 2, ecy - 40))
        else:
            cue = self._font_md.render("TAP [SPACE] / CLICK TO OVERPOWER!", True, GOLD_ACCENT)
            surface.blit(cue, (ecx - cue.get_width() // 2, ecy - 10))

        if self._clash_feedback_timer > 0 and self._clash_feedback:
            fb_col = ACCENT_RED if "BREAK" in self._clash_feedback else ACCENT_GREEN
            fb = self._font_md.render(self._clash_feedback, True, fb_col)
            surface.blit(fb, (ARENA_RECT.centerx - fb.get_width() // 2, gy + 32))

    def _draw_elemental_seal_overlay(self, surface: pygame.Surface, clash: ClashChallenge, top: pygame.Rect) -> None:
        """Render C. Elemental Seal Affinity Ring with rushing runes & F->S rank catch band."""
        total = len(clash.element_prompts)
        hd = self._font_sm.render(
            _truncate(self._font_sm, "ELEMENTAL SEAL CLASH  |  Counter Runes [1-6] (F<->W  E<->A  L<->D)", top.width - 16),
            True, GOLD_ACCENT,
        )
        surface.blit(hd, (top.centerx - hd.get_width() // 2, top.y + 5))

        pip_gap = 26
        px0 = top.centerx - ((total - 1) * pip_gap) // 2
        py = top.y + 27
        for i, elem in enumerate(clash.element_prompts):
            st = self._elem_results[i] if i < len(self._elem_results) else "pending"
            is_cur = (i == self._elem_idx)
            el_col = AFFINITY_FX_COLORS.get(elem, GOLD_ACCENT)
            col = ACCENT_GREEN if st == "hit" else (ACCENT_RED if st == "miss" else el_col)
            pygame.draw.circle(surface, col, (px0 + i * pip_gap, py), 8 if is_cur else 6)
            pygame.draw.circle(surface, TEXT_PRIMARY if is_cur else (20, 24, 34), (px0 + i * pip_gap, py), 8 if is_cur else 6, 1)

        cx, cy = ARENA_RECT.centerx, ARENA_RECT.centery - 22
        outer_r = 74
        pygame.draw.circle(surface, (42, 48, 66), (cx, cy), outer_r, 2)

        if self._elem_idx < total:
            incoming = clash.element_prompts[self._elem_idx]
            counter = AFFINITY_OPPOSING.get(incoming, incoming)
            el_col = AFFINITY_FX_COLORS.get(incoming, GOLD_ACCENT)
            band = clash.counter_bands[self._elem_idx] if self._elem_idx < len(clash.counter_bands) else 0.24
            catch_r = int(outer_r * (1.0 - 0.78))
            band_half = max(6, int(outer_r * band * 0.55))
            u = max(0.0, min(1.0, 1.0 - self._elem_timer / max(0.05, clash.duration)))
            in_zone = abs(u - 0.78) <= band

            pygame.draw.circle(surface, (28, 86, 62) if in_zone else (24, 30, 44), (cx, cy), catch_r + band_half)
            pygame.draw.circle(surface, ACCENT_GREEN if in_zone else GOLD_ACCENT, (cx, cy), catch_r + band_half, 2)

            rune_r = max(4, int(outer_r * (1.0 - u)))
            pts = [(cx, cy - rune_r - 8), (cx + 9, cy - rune_r), (cx, cy - rune_r + 8), (cx - 9, cy - rune_r)]
            pygame.draw.polygon(surface, el_col, pts)
            pygame.draw.polygon(surface, TEXT_PRIMARY, pts, 2)
            pygame.draw.circle(surface, el_col, (cx, cy), max(2, rune_r), 2)

            c_aff = clash.player_unit.sheet.get_affinity(counter)
            rk_str = c_aff.rank if c_aff else "F"
            mid_lbl = self._font_sm.render(f"In: {incoming} -> Hit {counter} ({rk_str})", True, TEXT_PRIMARY)
            surface.blit(mid_lbl, (cx - mid_lbl.get_width() // 2, cy - 6))

        self._elem_btn_rects = {}
        bw, gap = 78, 6
        sx0 = ARENA_RECT.centerx - (6 * bw + 5 * gap) // 2
        by = cy + outer_r + 12
        for idx, elem in enumerate(AFFINITY_ELEMENTS):
            rect = pygame.Rect(sx0 + idx * (bw + gap), by, bw, 28)
            self._elem_btn_rects[elem] = rect
            ec = AFFINITY_FX_COLORS.get(elem, GOLD_ACCENT)
            pygame.draw.rect(surface, (20, 24, 36), rect, border_radius=5)
            pygame.draw.rect(surface, ec, rect, 2, border_radius=5)
            txt = self._font_sm.render(f"[{idx + 1}] {elem}", True, TEXT_PRIMARY)
            surface.blit(txt, (rect.centerx - txt.get_width() // 2, rect.centery - txt.get_height() // 2))

        if self._clash_feedback_timer > 0 and self._clash_feedback:
            fb_col = ACCENT_GREEN if "SHATTER" in self._clash_feedback else ACCENT_RED
            fb = self._font_md.render(self._clash_feedback, True, fb_col)
            surface.blit(fb, (cx - fb.get_width() // 2, by + 32))

    def _draw_slash_fx(self, surface: pygame.Surface) -> None:
        """Render glowing 3D slash arcs & projectile bursts across tiles."""
        for fx in self._slash_fx:
            u = max(0.0, min(1.0, fx.elapsed / fx.duration))
            z0 = 0.65
            z1 = 0.65 + (0.45 * math.sin(math.pi * u) if fx.style == "Projectile" else 0.0)
            p0 = self._board_point(fx.x0 + 0.5, fx.y0 + 0.5, z0)
            p1 = self._board_point(fx.x1 + 0.5, fx.y1 + 0.5, z1)
            if fx.style == "Projectile":
                px = p0[0] + (p1[0] - p0[0]) * u
                py = p0[1] + (p1[1] - p0[1]) * u
                pygame.draw.line(surface, fx.color, p0, (px, py), 3)
                pygame.draw.circle(surface, (255, 250, 224), (int(px), int(py)), 6)
                pygame.draw.circle(surface, fx.color, (int(px), int(py)), 9, 2)
            elif fx.style == "Area Burst":
                rad = int(10 + 34 * u)
                pygame.draw.circle(surface, fx.color, (int(p1[0]), int(p1[1])), rad, 2)
                pygame.draw.circle(surface, (255, 244, 210), (int(p1[0]), int(p1[1])), max(3, rad // 2), 1)
            else:
                span = 26
                cx, cy = p1[0], p1[1]
                prog = min(1.0, u * 1.6)
                a = (cx - span, cy + span * 0.6)
                b = (cx - span + 2 * span * prog, cy + span * 0.6 - 1.2 * span * prog)
                pygame.draw.line(surface, (255, 252, 238), a, b, 4)
                pygame.draw.line(surface, fx.color, (a[0], a[1] + 2), (b[0], b[1] + 2), 2)

    def _draw_dotted_arc(
        self,
        surface: pygame.Surface,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        color: tuple[int, int, int],
        arch: float = 0.45,
    ) -> None:
        """Draw a sleek animated dotted parabolic arc between two board tiles."""
        steps = 12
        phase = (self.anim_time * 1.8) % 1.0
        for i in range(steps):
            u = min(1.0, (i + phase * 0.6) / steps)
            gx = x0 + (x1 - x0) * u + 0.5
            gy = y0 + (y1 - y0) * u + 0.5
            gz = 0.22 + arch * 4.0 * u * (1.0 - u)
            sx, sy, depth = self.camera.project(self._world_tile_center(gx, gy, gz))
            if depth > 0.45:
                r = 3 if (i % 2 == 0) else 2
                pygame.draw.circle(surface, (18, 22, 34), (int(sx), int(sy)), r + 1)
                pygame.draw.circle(surface, color, (int(sx), int(sy)), r)

    def _filtered_log_entries(self) -> list[str]:
        """Return only major combat & objective events (filter out routine movement spam)."""
        skip_markers = (" moved to (", " swapped with ", " stepped to ")
        return [msg for msg in self.battle.log if not any(m in msg for m in skip_markers)]

    def _compute_danger_tiles(self) -> set[tuple[int, int]]:
        """Return all board tiles currently threatened by living enemy attack ranges."""
        b = self.battle
        tiles: set[tuple[int, int]] = set()
        for e in b.enemy_units:
            if e.is_dummy:
                continue
            max_r = 1
            for sk in e.sheet.skills:
                if sk.base_action not in ("Buff", "Heal", "Dash"):
                    max_r = max(max_r, b.skill_range(sk))
            for gy in range(max(0, e.y - max_r), min(b.height, e.y + max_r + 1)):
                for gx in range(max(0, e.x - max_r), min(b.width, e.x + max_r + 1)):
                    if 0 < abs(gx - e.x) + abs(gy - e.y) <= max_r:
                        tiles.add((gx, gy))
        return tiles

    def _draw_battle_log_panel(self, surface: pygame.Surface) -> None:
        """Draw a clean, semi-transparent, scrollable event-only Battle Log box."""
        lr = self._log_rect
        bg = pygame.Surface(lr.size, pygame.SRCALPHA)
        pygame.draw.rect(bg, (12, 16, 28, 178), bg.get_rect(), border_radius=6)
        pygame.draw.rect(bg, (118, 134, 164, 170), bg.get_rect(), 1, border_radius=6)
        surface.blit(bg, lr.topleft)

        hdr = self._font_sm.render("Events", True, GOLD_ACCENT)
        surface.blit(hdr, (lr.x + 8, lr.y + 4))
        pygame.draw.line(surface, (74, 86, 112), (lr.x + 6, lr.y + 19), (lr.right - 6, lr.y + 19), 1)

        logs = self._filtered_log_entries()
        max_visible = 4
        max_scroll = max(0, len(logs) - max_visible)
        self._log_scroll = max(0, min(max_scroll, self._log_scroll))
        end_idx = len(logs) - self._log_scroll
        start_idx = max(0, end_idx - max_visible)
        visible = logs[start_idx:end_idx]

        for i, msg in enumerate(visible):
            col = GOLD_ACCENT if ("LEVEL UP" in msg or "Victory" in msg) else (TEXT_PRIMARY if i == len(visible) - 1 and self._log_scroll == 0 else TEXT_MUTED)
            clipped = _truncate(self._font_sm, msg, lr.width - 20)
            surface.blit(self._font_sm.render(clipped, True, col), (lr.x + 8, lr.y + 23 + i * 15))

        if max_scroll > 0:
            track_h = lr.height - 26
            thumb_h = max(12, int(track_h * (max_visible / len(logs))))
            ratio = 1.0 - (self._log_scroll / max_scroll)
            ty = lr.y + 22 + int((track_h - thumb_h) * ratio)
            pygame.draw.rect(surface, (116, 132, 164), (lr.right - 6, ty, 3, thumb_h), border_radius=2)

    def _draw_target_damage_preview(
        self,
        surface: pygame.Surface,
        actor: Combatant,
        enemy: Combatant,
    ) -> None:
        """Sleek NUMBERLESS visual damage preview bar above targeted enemy (no raw HP/Hit%/dmg digits)."""
        b = self.battle
        hp_stat = enemy.sheet.get_stat("hp")
        if not hp_stat or hp_stat.capacity_units <= 0:
            return
        cur_hp = int(round(hp_stat.current_units or 0))
        max_hp = int(round(hp_stat.capacity_units))

        # Estimate deterministic damage ratio for visual preview bar only (no numbers displayed)
        skills = self._fight_skills(actor)
        if not self.hovered_basic and 0 <= self.selected_skill_idx < len(skills):
            sk = skills[self.selected_skill_idx]
            bp = b._skill_base_power(actor, sk)
            mult = b._affinity_multiplier(sk, enemy)
            hg_bonus = 1.15 if b.elevation_at(actor.x, actor.y) > b.elevation_at(enemy.x, enemy.y) else 1.0
            an_bonus = 1.25 if enemy.analyzed else 1.0
            base_dmg = max(1, int(round(max(12.0, bp * mult * hg_bonus * an_bonus))))
            label = sk.name
        else:
            might = actor.sheet.get_stat("might")
            def_st = enemy.sheet.get_stat("defence")
            m_val = might.value if might else 10
            d_val = def_st.value if def_st else 5
            base_dmg = max(1, int(round(m_val * 1.4 - d_val * 0.45)))
            label = "Basic Attack"
        proj_hp = max(0, cur_hp - base_dmg)

        # Compact numberless card near top-center
        card = pygame.Rect(ARENA_RECT.centerx - 112, ARENA_RECT.top + 48, 208, 42)
        bg = pygame.Surface(card.size, pygame.SRCALPHA)
        pygame.draw.rect(bg, (14, 16, 28, 188), bg.get_rect(), border_radius=6)
        pygame.draw.rect(bg, (238, 132, 74, 200), bg.get_rect(), 1, border_radius=6)
        surface.blit(bg, card.topleft)

        title = _truncate(self._font_sm, f"{enemy.name}  vs  {label}", card.width - 14)
        surface.blit(self._font_sm.render(title, True, TEXT_PRIMARY), (card.x + 8, card.y + 5))

        # Purely visual projected HP bar (blinking orange segment shows expected damage drop)
        bx, by, bw, bh = card.x + 8, card.y + 23, card.width - 16, 11
        pygame.draw.rect(surface, (28, 20, 26), (bx, by, bw, bh), border_radius=3)
        cur_w = int(bw * (cur_hp / max_hp))
        proj_w = int(bw * (proj_hp / max_hp))
        if cur_w > 0:
            blink = 0.55 + 0.45 * math.sin(self.anim_time * 8.0)
            dmg_col = (int(215 + 40 * blink), int(76 + 54 * blink), 48)
            pygame.draw.rect(surface, dmg_col, (bx, by, cur_w, bh), border_radius=3)
        if proj_w > 0:
            pygame.draw.rect(surface, ACCENT_GREEN, (bx, by, proj_w, bh), border_radius=3)
        pygame.draw.rect(surface, (186, 196, 218), (bx, by, bw, bh), 1, border_radius=3)

    def _draw_diegetic_health_bar(
        self,
        surface: pygame.Surface,
        c: Combatant,
        focus_player: Combatant,
        piece_scale: float,
    ) -> None:
        """Sleek thin health bar anchored cleanly above each character piece."""
        b = self.battle
        vx, vy, arc_z = self.get_visual_pos(c)
        base_z = b.elevation_at(c.x, c.y) + 0.03
        is_turn = (
            not b.finished
            and (
                (b.phase == "placement" and c is focus_player)
                or (b.phase == "combat" and c is b.active_combatant and c.is_player)
            )
        )
        idle_jump_z = jump_height(self.anim_time) if (is_turn and arc_z == 0.0) else 0.0
        wx, wy, _ = self._world_tile_center(vx + 0.5, vy + 0.5, base_z)
        head_z = base_z + arc_z + idle_jump_z + (1.36 if c.sheet.class_id == "mage" else 1.22) * piece_scale
        sx, sy, depth = self.camera.project((wx, wy, head_z))
        if depth <= 0.45:
            return

        bw, bh = 30, 5
        bx = int(round(sx)) - bw // 2
        by = int(round(sy)) - 8
        ratio = max(0.0, min(1.0, c.hp_ratio))
        fill_w = int(round((bw - 2) * ratio))
        fill_col = (ACCENT_GREEN if ratio > 0.5 else (GOLD_ACCENT if ratio > 0.25 else ACCENT_RED)) if c.is_player else ACCENT_RED

        pygame.draw.rect(surface, (14, 18, 28), (bx, by, bw, bh), border_radius=2)
        if fill_w > 0:
            pygame.draw.rect(surface, fill_col, (bx + 1, by + 1, fill_w, bh - 2), border_radius=1)
        pygame.draw.rect(surface, (200, 212, 232) if is_turn else (64, 74, 96), (bx, by, bw, bh), 1, border_radius=2)

    def _draw_hover_unit_tag(
        self,
        surface: pygame.Surface,
        c: Combatant,
        focus_player: Combatant,
        piece_scale: float,
    ) -> None:
        """Show compact movement/stat tag ONLY while hovering directly over a unit."""
        b = self.battle
        vx, vy, arc_z = self.get_visual_pos(c)
        base_z = b.elevation_at(c.x, c.y) + 0.03
        wx, wy, _ = self._world_tile_center(vx + 0.5, vy + 0.5, base_z)
        head_z = base_z + arc_z + (1.52 if c.sheet.class_id == "mage" else 1.38) * piece_scale
        sx, sy, depth = self.camera.project((wx, wy, head_z))
        if depth <= 0.45:
            return

        label = c.name
        txt = self._font_sm.render(label, True, TEXT_PRIMARY)
        pw, ph = txt.get_width() + 12, 17
        pill = pygame.Rect(int(round(sx)) - pw // 2, int(round(sy)) - ph - 10, pw, ph)
        bg = (18, 42, 72) if c.is_player else (64, 24, 30)
        bd = ACCENT_BLUE if c.is_player else ACCENT_RED
        pygame.draw.rect(surface, bg, pill, border_radius=6)
        pygame.draw.rect(surface, bd, pill, 1, border_radius=6)
        surface.blit(txt, (pill.centerx - txt.get_width() // 2, pill.centery - txt.get_height() // 2))

    def _draw_damage_popups(self, surface: pygame.Surface) -> None:
        """Draw crisp floating damage numbers (-15, CRIT!) that pop upward and fade out."""
        pop_font = pygame.font.Font(None, 30)
        crit_font = pygame.font.Font(None, 18)
        for pop in self._popups:
            u = max(0.0, min(1.0, pop.elapsed / pop.duration))
            ease_up = 1.0 - (1.0 - u) ** 2
            alpha = int(255 * max(0.0, 1.0 - max(0.0, (u - 0.55) / 0.45)))
            wx, wy, wz = self._world_tile_center(pop.gx + 0.5, pop.gy + 0.5, 1.15 + ease_up * 0.95)
            sx, sy, depth = self.camera.project((wx, wy, wz))
            if depth <= 0.45 or alpha <= 4:
                continue
            if pop.amount < 0:
                txt_str = "HEAL"
                col = ACCENT_GREEN
            elif pop.amount == 0:
                txt_str = "MISS"
                col = TEXT_MUTED
            else:
                txt_str = "CRIT!" if pop.is_crit else "HIT!"
                col = GOLD_ACCENT if pop.is_crit else (255, 224, 148)

            sh = pop_font.render(txt_str, True, (18, 12, 10))
            fg = pop_font.render(txt_str, True, col)
            sh.set_alpha(alpha)
            fg.set_alpha(alpha)
            ix, iy = int(round(sx)) - fg.get_width() // 2, int(round(sy))
            surface.blit(sh, (ix + 2, iy + 2))
            surface.blit(fg, (ix, iy))
            if pop.is_crit:
                cs = crit_font.render("CRIT!", True, ACCENT_RED)
                cs.set_alpha(alpha)
                surface.blit(cs, (ix + fg.get_width() // 2 - cs.get_width() // 2, iy - 13))

    def _draw_unit_silhouette(
        self,
        surface: pygame.Surface,
        cx: int,
        cy: int,
        c: Combatant,
        color: tuple[int, int, int],
    ) -> None:
        """Draw a crisp miniature 2D silhouette icon for the Initiative Timeline."""
        cid = c.sheet.class_id
        # Head
        pygame.draw.circle(surface, color, (cx, cy - 6), 4)
        # Body/torso
        pygame.draw.polygon(surface, color, [(cx - 5, cy + 7), (cx - 3, cy - 2), (cx + 3, cy - 2), (cx + 5, cy + 7)])
        # Class cue silhouette
        if cid == "mage":
            pygame.draw.polygon(surface, color, [(cx - 6, cy - 8), (cx, cy - 14), (cx + 6, cy - 8)])
        elif cid == "warrior":
            pygame.draw.line(surface, color, (cx + 6, cy + 5), (cx + 6, cy - 10), 2)
        elif cid in ("rogue", "assassin"):
            pygame.draw.polygon(surface, color, [(cx - 4, cy - 9), (cx, cy - 13), (cx + 4, cy - 9)])
        elif cid == "ranger":
            pygame.draw.arc(surface, color, (cx + 3, cy - 8, 6, 14), -1.4, 1.4, 2)
        elif cid == "monster":
            pygame.draw.polygon(surface, color, [(cx - 7, cy - 6), (cx - 3, cy - 9), (cx - 3, cy - 4)])
            pygame.draw.polygon(surface, color, [(cx + 7, cy - 6), (cx + 3, cy - 9), (cx + 3, cy - 4)])

    def _draw_turn_order_strip(self, surface: pygame.Surface) -> None:
        """Top-left horizontal visual Initiative Timeline showing next 5-6 turns with 2D silhouettes."""
        b = self.battle
        self._timeline_rects = []
        if not b.turn_order:
            return
        ordered: list[Combatant] = []
        n = len(b.turn_order)
        for off in range(n):
            u = b.turn_order[(b.turn_index + off) % n]
            if u.is_alive:
                ordered.append(u)
            if len(ordered) >= 6:
                break

        x0, y0 = ARENA_RECT.left + 8, ARENA_RECT.top + 8
        size, gap = 32, 6
        for i, u in enumerate(ordered):
            card = pygame.Rect(x0 + i * (size + gap), y0, size, size)
            self._timeline_rects.append((u.id, card))
            is_active = (i == 0)
            is_hov = (u.id == self._hovered_timeline_unit_id)
            bg_s = pygame.Surface(card.size, pygame.SRCALPHA)
            bg_rgba = (56, 44, 18, 224) if is_active else ((24, 52, 92, 206) if u.is_player else (84, 28, 36, 206))
            bg_s.fill(bg_rgba)
            surface.blit(bg_s, card.topleft)
            border = YELLOW_TURN if (is_active or is_hov) else (ACCENT_BLUE if u.is_player else ACCENT_RED)
            pygame.draw.rect(surface, border, card, 2 if (is_active or is_hov) else 1, border_radius=5)
            sil_col = (255, 246, 212) if is_active else ((182, 224, 255) if u.is_player else (255, 198, 198))
            self._draw_unit_silhouette(surface, card.centerx, card.centery + 2, u, sil_col)
            if is_hov:
                tip = self._font_sm.render(u.name, True, TEXT_PRIMARY)
                surface.blit(tip, (card.centerx - tip.get_width() // 2, card.bottom + 2))

    def _draw_action_banner(self, surface: pygame.Surface) -> None:
        """Draw top-center dark brushed action banner when skills or attacks trigger."""
        if self.menu_mode == "fight":
            bar = pygame.Rect(98, ARENA_RECT.top + 8, 274, 24)
        else:
            bar = pygame.Rect(ARENA_RECT.centerx - 132, ARENA_RECT.top + 8, 264, 24)
        bs = pygame.Surface(bar.size, pygame.SRCALPHA)
        bs.fill((14, 14, 20, 212))
        surface.blit(bs, bar.topleft)
        pygame.draw.line(surface, GOLD_ACCENT, (bar.left + 12, bar.bottom - 1), (bar.right - 12, bar.bottom - 1), 1)
        txt = _truncate(self._font_md, self._attack_banner, bar.width - 18)
        ts = self._font_md.render(txt, True, (246, 242, 232))
        surface.blit(ts, (bar.centerx - ts.get_width() // 2, bar.centery - ts.get_height() // 2))

    def get_move_badge_text(self, c: Combatant) -> str:
        """Return overhead tile-move counter label for `c`."""
        if self.battle.phase == "combat" and c is self.battle.active_combatant:
            return f"MV {c.moves_left}/{c.move_range}"
        return f"MV {c.move_range}"

    def _draw_overhead_move_counter(
        self,
        surface: pygame.Surface,
        c: Combatant,
        focus_player: Combatant,
        piece_scale: float,
    ) -> None:
        b = self.battle
        vx, vy, arc_z = self.get_visual_pos(c)
        base_z = b.elevation_at(c.x, c.y) + 0.03
        is_turn = (
            not b.finished
            and (
                (b.phase == "placement" and c is focus_player)
                or (b.phase == "combat" and c is b.active_combatant and c.is_player)
            )
        )
        idle_jump_z = jump_height(self.anim_time) if (is_turn and arc_z == 0.0) else 0.0
        total_z = arc_z + idle_jump_z
        wx, wy, _ = self._world_tile_center(vx + 0.5, vy + 0.5, base_z)
        head_z = base_z + total_z + (1.36 if c.sheet.class_id == "mage" else 1.22) * piece_scale
        sx, sy, depth = self.camera.project((wx, wy, head_z))
        if depth <= 0.45:
            return

        label = self.get_move_badge_text(c)
        txt = self._font_sm.render(label, True, TEXT_PRIMARY if c.is_player else (255, 224, 198))
        pw = txt.get_width() + 10
        ph = 15
        pill = pygame.Rect(int(round(sx)) - pw // 2, int(round(sy)) - ph - 3, pw, ph)
        if is_turn and c.moves_left > 0:
            bg, border = (22, 62, 102), ACCENT_BLUE
        elif not c.is_player:
            bg, border = (64, 28, 32), ACCENT_RED
        elif b.phase == "combat" and c is b.active_combatant and c.moves_left == 0:
            bg, border = (32, 34, 44), TEXT_DIM
        else:
            bg, border = (20, 32, 52), BORDER_OUTER
        pygame.draw.rect(surface, bg, pill, border_radius=7)
        pygame.draw.rect(surface, border, pill, 1, border_radius=7)
        surface.blit(txt, (pill.centerx - txt.get_width() // 2, pill.centery - txt.get_height() // 2))

    def _draw_tactical_minimap(
        self,
        surface: pygame.Surface,
        active_unit: Combatant,
        enemy: Combatant | None,
        skill_preview: set[tuple[int, int]],
        threatened_enemies: set[str],
    ) -> None:
        """Render clean top-down 10x10 Tactical Minimap on the left during Tactical Engagement."""
        b = self.battle
        cell = 10 if max(b.width, b.height) <= 10 else 8
        mw, mh = b.width * cell, b.height * cell
        box = pygame.Rect(ARENA_RECT.left + 10, ARENA_RECT.bottom - mh - 36, mw + 16, mh + 26)
        self._minimap_box = box
        self._minimap_cell = cell

        bg = pygame.Surface(box.size, pygame.SRCALPHA)
        pygame.draw.rect(bg, (12, 16, 28, 128), bg.get_rect(), border_radius=6)
        pygame.draw.rect(bg, (164, 146, 102, 175), bg.get_rect(), 1, border_radius=6)
        surface.blit(bg, box.topleft)

        hdr = self._font_sm.render("TACTICAL MAP", True, GOLD_ACCENT)
        surface.blit(hdr, (box.centerx - hdr.get_width() // 2, box.y + 4))

        ox, oy = box.x + 8, box.y + 19
        pulse = 0.55 + 0.45 * math.sin(self.anim_time * 6.0)
        for gy in range(b.height):
            zone = b.tile_zone(gy)
            for gx in range(b.width):
                rect = pygame.Rect(ox + gx * cell, oy + gy * cell, cell - 1, cell - 1)
                if (gx, gy) in skill_preview:
                    col = (242, int(92 + 56 * pulse), 42, 220)
                elif zone == "player":
                    col = (44, 78, 122, 150)
                elif zone == "enemy":
                    col = (118, 46, 54, 150)
                else:
                    col = (84, 82, 86, 130)
                cs = pygame.Surface(rect.size, pygame.SRCALPHA)
                cs.fill(col)
                surface.blit(cs, rect.topleft)

        # Units on minimap (allies blue, enemies red, threatened enemies glowing ring, active unit gold + facing)
        for u in b.combatants:
            if not u.is_alive:
                continue
            ux = ox + u.x * cell + cell // 2
            uy = oy + u.y * cell + cell // 2
            if u is active_unit:
                pygame.draw.circle(surface, YELLOW_TURN, (ux, uy), 4)
                if enemy is not None:
                    dx, dy = enemy.x - u.x, enemy.y - u.y
                    mag = max(1e-4, math.hypot(dx, dy))
                    fx, fy = dx / mag, dy / mag
                    pygame.draw.line(surface, (255, 248, 200), (ux, uy), (int(ux + fx * 8), int(uy + fy * 8)), 2)
            elif u.is_player:
                pygame.draw.circle(surface, ACCENT_BLUE, (ux, uy), 3)
            else:
                if u.id in threatened_enemies:
                    pygame.draw.circle(surface, (255, 198, 72), (ux, uy), 5, 1)
                pygame.draw.circle(surface, ACCENT_RED, (ux, uy), 3)

    def _draw_fight_panel_overlay(
        self,
        surface: pygame.Surface,
        player: Combatant,
        enemy: Combatant | None,
    ) -> None:
        """Draw compact, low-opacity right-edge Skill HUD keeping the center battlefield unobstructed."""
        b = self.battle
        panel_surf = pygame.Surface(FIGHT_PANEL_RECT.size, pygame.SRCALPHA)
        pygame.draw.rect(panel_surf, (12, 16, 26, 108), panel_surf.get_rect(), border_radius=6)
        surface.blit(panel_surf, FIGHT_PANEL_RECT.topleft)

        hdr = pygame.Rect(FIGHT_PANEL_RECT.x, FIGHT_PANEL_RECT.y - 17, FIGHT_PANEL_RECT.width, 15)
        hs = pygame.Surface(hdr.size, pygame.SRCALPHA)
        pygame.draw.rect(hs, (14, 18, 30, 128), hs.get_rect(), border_radius=3)
        pygame.draw.rect(hs, (224, 188, 98, 190), hs.get_rect(), 1, border_radius=3)
        surface.blit(hs, hdr.topleft)
        h_txt = self._font_sm.render(f"{player.name}  •  Skills", True, GOLD_ACCENT)
        surface.blit(h_txt, (hdr.centerx - h_txt.get_width() // 2, hdr.centery - h_txt.get_height() // 2))

        skills = self._fight_skills(player)
        for idx, rect in enumerate(self._skill_grid_rects):
            sk = skills[idx] if idx < len(skills) else None
            is_sel = (idx == self.selected_skill_idx and not self.hovered_basic) or (self.hovered_skill_idx == idx)
            cell_rgba = (64, 72, 98, 138) if (sk and is_sel) else ((12, 14, 22, 68) if sk is None else (16, 20, 32, 96))
            cs = pygame.Surface(rect.size, pygame.SRCALPHA)
            cs.fill(cell_rgba)
            surface.blit(cs, rect.topleft)
            if sk is None:
                empty_lbl = self._font_sm.render("—", True, TEXT_DIM)
                surface.blit(empty_lbl, (rect.centerx - empty_lbl.get_width() // 2, rect.centery - 6))
                continue

            avail = player.sheet.skill_status(sk, current_sp=player.sp)
            in_rng = True
            if enemy is not None and sk.base_action not in ("Buff", "Heal", "Dash"):
                if sk.pattern is not None:
                    in_rng = any((e.x, e.y) in b.skill_target_tiles(player, sk, enemy) for e in b.enemy_units)
                else:
                    in_rng = b.in_range(player, enemy, b.skill_range(sk))

            ready = (not avail.gated) and avail.affordable and in_rng
            st_col = (
                ACCENT_RED if avail.gated
                else (GOLD_ACCENT if not avail.affordable else (ACCENT_GREEN if ready else TEXT_MUTED))
            )
            name_col = TEXT_DIM if avail.gated else TEXT_PRIMARY

            row = idx // 2
            col = idx % 2
            if row == 1 and col == 1:
                pad_left = 26
                max_w = rect.width - pad_left - 4
                tx = rect.x + pad_left
            elif row == 1 and col == 0:
                max_w = rect.width - 28
                tx = rect.x + 5
            else:
                max_w = rect.width - 10
                tx = rect.x + 5

            ty = rect.y + 6
            title = _truncate(self._font_sm, sk.name, max_w)
            surface.blit(self._font_sm.render(title, True, name_col), (tx, ty))

            rk_col = TEXT_DIM if avail.gated else RANK_COLORS.get(sk.rank, TEXT_PRIMARY)
            meta = _truncate(self._font_sm, f"{sk.sp_cost} SP • R{b.skill_range(sk)}", max_w)
            surface.blit(self._font_sm.render(meta, True, rk_col if not avail.gated else TEXT_DIM), (tx, ty + 17))

            status_lbl = (
                (f"Req {avail.min_rank}" if avail.min_rank else "Locked") if avail.gated
                else (f"Need {sk.sp_cost}" if not avail.affordable else ("Ready" if in_rng else f"Rng {b.skill_range(sk)}"))
            )
            surface.blit(self._font_sm.render(status_lbl, True, st_col), (tx, ty + 33))

        cw, rh = FIGHT_PANEL_RECT.width // 2, FIGHT_PANEL_RECT.height // 3
        pygame.draw.line(
            surface, (164, 142, 92),
            (FIGHT_PANEL_RECT.x + cw, FIGHT_PANEL_RECT.y),
            (FIGHT_PANEL_RECT.x + cw, FIGHT_PANEL_RECT.bottom), 1,
        )
        for r in (1, 2):
            pygame.draw.line(
                surface, (164, 142, 92),
                (FIGHT_PANEL_RECT.x, FIGHT_PANEL_RECT.y + r * rh),
                (FIGHT_PANEL_RECT.right, FIGHT_PANEL_RECT.y + r * rh), 1,
            )
        pygame.draw.rect(surface, (186, 154, 92), FIGHT_PANEL_RECT, 1, border_radius=6)
        if not self.hovered_basic and 0 <= self.selected_skill_idx < len(self._skill_grid_rects):
            pygame.draw.rect(surface, GOLD_ACCENT, self._skill_grid_rects[self.selected_skill_idx], 2)

        cx, cy = self._basic_circle_center
        rad = self._basic_circle_radius
        in_basic_rng = enemy is not None and b.in_range(player, enemy, 1)
        fill_col = (146, 38, 46, 175) if (self.hovered_basic or in_basic_rng) else (24, 30, 44, 145)
        ring_col = YELLOW_TURN if self.hovered_basic else (ACCENT_RED if in_basic_rng else GOLD_ACCENT)
        bs = pygame.Surface((rad * 2 + 6, rad * 2 + 6), pygame.SRCALPHA)
        pygame.draw.circle(bs, fill_col, (rad + 3, rad + 3), rad)
        pygame.draw.circle(bs, ring_col, (rad + 3, rad + 3), rad, 2)
        surface.blit(bs, (cx - rad - 3, cy - rad - 3))

        b1 = self._font_sm.render("BASIC", True, TEXT_PRIMARY)
        b2 = self._font_sm.render("ATK", True, TEXT_PRIMARY)
        surface.blit(b1, (cx - b1.get_width() // 2, cy - 11))
        surface.blit(b2, (cx - b2.get_width() // 2, cy + 2))

        self._draw_fight_description_box(surface, player, enemy, skills)

    def _draw_fight_description_box(
        self,
        surface: pygame.Surface,
        player: Combatant,
        enemy: Combatant | None,
        skills: list,
    ) -> None:
        dr = FIGHT_DESC_RECT
        box_s = pygame.Surface(dr.size, pygame.SRCALPHA)
        pygame.draw.rect(box_s, (12, 16, 26, 112), box_s.get_rect(), border_radius=6)
        surface.blit(box_s, dr.topleft)
        pygame.draw.rect(surface, (152, 124, 74), dr, 1, border_radius=6)

        cstat = player.sheet.class_stats[0] if player.sheet.class_stats else None
        if cstat is not None:
            dcx, dcy = dr.right - 22, dr.top + 22
            d_pts = [(dcx, dcy - 14), (dcx + 14, dcy), (dcx, dcy + 14), (dcx - 14, dcy)]
            d_col = RANK_COLORS.get(cstat.rank, GOLD_ACCENT)
            pygame.draw.polygon(surface, (28, 32, 46), d_pts)
            pygame.draw.polygon(surface, d_col, d_pts, 2)
            rl = self._font_md.render(cstat.rank, True, GOLD_ACCENT)
            surface.blit(rl, (dcx - rl.get_width() // 2, dcy - rl.get_height() // 2))

        if self.hovered_basic or not (0 <= self.selected_skill_idx < len(skills)):
            title = "Basic Attack"
            meta = f"Rng 1  |  +1 SP  |  Crit {int(player.sheet.crit_chance)}%"
            desc_text = "Physical melee strike (+1 SP). Scales with Might and Luck Crit%."
            rk = "F"
            gated = False
        else:
            sk = skills[self.selected_skill_idx]
            avail = player.sheet.skill_status(sk, current_sp=player.sp)
            title = sk.name
            aff_s = sk.affinity or "Neutral"
            meta = f"Rng {self.battle.skill_range(sk)}  |  {aff_s}  |  {sk.sp_cost} SP"
            desc_text = sk.description
            rk = sk.rank
            gated = avail.gated

        surface.blit(self._font_md.render(_truncate(self._font_md, title, dr.width - 54), True, GOLD_ACCENT),
                     (dr.x + 10, dr.y + 8))
        draw_rank_badge(surface, self._font_sm, (dr.x + 10, dr.y + 29), rk, dimmed=gated)
        surface.blit(self._font_sm.render(_truncate(self._font_sm, meta, dr.width - 108), True, TEXT_MUTED),
                     (dr.x + 68, dr.y + 30))

        words = desc_text.split()
        lines: list[str] = []
        cur = ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if self._font_sm.size(trial)[0] <= dr.width - 20:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        for li, line in enumerate(lines[:3]):
            surface.blit(self._font_sm.render(line, True, TEXT_PRIMARY), (dr.x + 10, dr.y + 50 + li * 15))

        if cstat is not None:
            pygame.draw.line(surface, (62, 56, 44), (dr.x + 10, dr.bottom - 20), (dr.right - 10, dr.bottom - 20))
            spd = player.sheet.skill_mastery_speed(skills[self.selected_skill_idx] if not self.hovered_basic and 0 <= self.selected_skill_idx < len(skills) else None)
            c_txt = f"{cstat.name} {cstat.rank} (Mastery x{spd:.2f})  |  SP {player.sp}/{MAX_SP}"
            surface.blit(self._font_sm.render(_truncate(self._font_sm, c_txt, dr.width - 20), True, ACCENT_BLUE),
                         (dr.x + 10, dr.bottom - 16))

    def _draw_combatant_piece_3d(
        self,
        surface: pygame.Surface,
        c: Combatant,
        focus_player: Combatant,
        piece_scale: float,
        is_threatened: bool = False,
    ) -> None:
        b = self.battle
        vx, vy, arc_z = self.get_visual_pos(c)
        base_z = b.elevation_at(c.x, c.y) + 0.03
        wx, wy, wz = self._world_tile_center(vx + 0.5, vy + 0.5, base_z)

        is_turn = (
            not b.finished
            and (
                (b.phase == "placement" and c is focus_player)
                or (b.phase == "combat" and c is b.active_combatant and c.is_player)
            )
        )
        idle_jump_z = jump_height(self.anim_time) if (is_turn and arc_z == 0.0) else 0.0
        total_z = arc_z + idle_jump_z

        sh_rad = 0.34 * piece_scale * max(0.55, 1.0 - 0.35 * total_z)
        sh_pts = []
        for i in range(8):
            ang = 2.0 * math.pi * i / 8
            sx, sy, _ = self.camera.project((wx + sh_rad * math.cos(ang), wy + sh_rad * math.sin(ang), wz + 0.005))
            sh_pts.append((sx, sy))
        sh_xs = [p[0] for p in sh_pts]
        sh_ys = [p[1] for p in sh_pts]
        bx, by = int(min(sh_xs)), int(min(sh_ys))
        bw, bh = max(4, int(max(sh_xs) - bx) + 2), max(4, int(max(sh_ys) - by) + 2)
        sh_surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
        pygame.draw.polygon(sh_surf, (0, 0, 0, 115), [(p[0] - bx, p[1] - by) for p in sh_pts])
        surface.blit(sh_surf, (bx, by))

        if c.guarding:
            g_pts = []
            gr = 0.42 * piece_scale
            for i in range(10):
                ang = 2.0 * math.pi * i / 10
                sx, sy, _ = self.camera.project((wx + gr * math.cos(ang), wy + gr * math.sin(ang), wz + total_z + 0.02))
                g_pts.append((sx, sy))
            pygame.draw.polygon(surface, ACCENT_BLUE, g_pts, 2)

        faces = build_chess_piece_faces(
            wx, wy, wz + total_z,
            c.sheet.class_id,
            is_dummy=c.is_dummy,
            is_monster=(not c.is_player and not c.is_dummy),
            scale=piece_scale,
        )

        is_selected_place = (b.phase == "placement" and c.id == self._selected_place_unit_id)
        if is_selected_place:
            # Subtle glowing circular ground ring under the Selected unit (NO yellow border!)
            ring_pts = []
            rr = 0.44 * piece_scale * (1.0 + 0.06 * math.sin(self.anim_time * 5.0))
            for i in range(14):
                ang = 2.0 * math.pi * i / 14
                sx, sy, _ = self.camera.project((wx + rr * math.cos(ang), wy + rr * math.sin(ang), wz + 0.015))
                ring_pts.append((sx, sy))
            pygame.draw.polygon(surface, (110, 224, 255), ring_pts, 2)

        is_turn = (
            not b.finished
            and b.phase == "combat"
            and c is b.active_combatant
            and c.is_player
        )
        is_hovered = (c.id == self._hovered_unit_id or c.id == self._hovered_timeline_unit_id)
        low_hp = c.hp_ratio <= 0.35
        rim_col = (
            (255, 112, 48) if is_threatened
            else (
                YELLOW_TURN if is_turn
                else (
                    (110, 224, 255) if ((is_hovered or is_selected_place) and c.is_player)
                    else (ACCENT_RED if (is_hovered or (low_hp and math.sin(self.anim_time * 5.0) > 0.2)) else None)
                )
            )
        )
        if rim_col is None:
            self.camera.render_faces(surface, faces)
            return

        proj_pts = [self.camera.project(v) for f in faces for v in f.verts]
        min_x = int(min(p[0] for p in proj_pts)) - 4
        min_y = int(min(p[1] for p in proj_pts)) - 4
        max_x = int(max(p[0] for p in proj_pts)) + 4
        max_y = int(max(p[1] for p in proj_pts)) + 4
        pw = max(8, max_x - min_x)
        ph = max(8, max_y - min_y)
        piece_buf = pygame.Surface((pw, ph), pygame.SRCALPHA)
        self.camera.render_faces(piece_buf, faces, offset_xy=(-min_x, -min_y))
        outline = _make_outline_surface(piece_buf, rim_col)
        surface.blit(outline, (min_x - 3, min_y - 3))
        surface.blit(piece_buf, (min_x, min_y))

    def _draw_dock_icon(self, surface: pygame.Surface, key: str, cx: int, cy: int, color: tuple[int, int, int]) -> None:
        """Draw crisp vector action icons for the compact Bottom-Right Action Dock."""
        if key == "fight":
            # Crossed sword blade
            pygame.draw.line(surface, color, (cx - 7, cy + 7), (cx + 7, cy - 7), 2)
            pygame.draw.line(surface, color, (cx - 6, cy + 1), (cx - 1, cy + 6), 2)
        elif key == "item":
            # Potion flask
            pygame.draw.circle(surface, color, (cx, cy + 3), 6, 2)
            pygame.draw.rect(surface, color, (cx - 2, cy - 7, 4, 4), 1)
        elif key == "rest":
            # Shield / guard crest
            pts = [(cx, cy - 7), (cx + 6, cy - 4), (cx + 5, cy + 3), (cx, cy + 8), (cx - 5, cy + 3), (cx - 6, cy - 4)]
            pygame.draw.polygon(surface, color, pts, 2)
        else:  # run
            # Exit arrow
            pygame.draw.line(surface, color, (cx - 6, cy), (cx + 6, cy), 2)
            pygame.draw.line(surface, color, (cx + 2, cy - 4), (cx + 6, cy), 2)
            pygame.draw.line(surface, color, (cx + 2, cy + 4), (cx + 6, cy), 2)

    def _draw_role_emblem(self, surface: pygame.Surface) -> None:
        """Render the circular-masked class emblem medallion in the top-right corner."""
        b = self.battle
        # Hide during Tactical Engagement so it never collides with the right-edge Skill HUD
        if self.menu_mode == "fight" or b.pending_clash is not None:
            return

        active_unit: Combatant | None = None
        if b.phase == "placement":
            if self._selected_place_unit_id is not None:
                active_unit = next((u for u in b.player_units if u.id == self._selected_place_unit_id), None)
        else:
            if self._inspected_unit_id is not None:
                active_unit = next((u for u in b.player_units if u.id == self._inspected_unit_id), None)
            if active_unit is None:
                active_unit = b.active_combatant

        cid = active_unit.sheet.class_id if (active_unit is not None and active_unit.is_player) else None
        if cid != self._last_emblem_class:
            self._last_emblem_class = cid
            self._emblem_pulse = 1.0

        size = self._emblem_size
        cx = VIEW_W - size // 2 - 14
        cy = size // 2 + 12

        # Soft metallic glow ring behind badge
        pulse_r = int(round(4 * self._emblem_pulse))
        ring_col = (
            (226, 178, 86) if cid == "warrior"
            else ((96, 204, 134) if cid == "ranger"
            else ((178, 128, 226) if cid == "rogue"
            else ((134, 186, 255) if cid == "mage" else (82, 94, 118))))
        )
        glow_s = pygame.Surface((size + 24, size + 24), pygame.SRCALPHA)
        gcx, gcy = glow_s.get_width() // 2, glow_s.get_height() // 2
        if cid is not None and cid in self._emblems:
            pygame.draw.circle(glow_s, (*ring_col, int(55 + 85 * self._emblem_pulse)), (gcx, gcy), size // 2 + 4 + pulse_r)
            pygame.draw.circle(glow_s, (18, 22, 34, 210), (gcx, gcy), size // 2 + 1)
            surface.blit(glow_s, (cx - gcx, cy - gcy))
            emblem = self._emblems[cid]
            surface.blit(emblem, (cx - size // 2, cy - size // 2))
            pygame.draw.circle(surface, ring_col, (cx, cy), size // 2, 2)
        else:
            # Dimmed circular crest socket when no ally is selected in Strategy Phase
            pygame.draw.circle(glow_s, (16, 22, 36, 128), (gcx, gcy), size // 2)
            pygame.draw.circle(glow_s, (92, 108, 134, 150), (gcx, gcy), size // 2, 2)
            surface.blit(glow_s, (cx - gcx, cy - gcy))

    def _draw_unified_overlays(self, surface: pygame.Surface) -> None:
        """Draw clean floating controls directly over the unified single-screen 3D viewport."""
        b = self.battle
        self._draw_role_emblem(surface)

        # Danger Zone Toggle icon button (sits cleanly above the log / beside minimap)
        if b.phase == "combat" and not b.finished and b.pending_clash is None:
            dz_y = (self._minimap_box.top - 30) if (self.menu_mode == "fight" and self._minimap_box is not None) else (self._log_rect.top - 30)
            self._danger_btn_rect = pygame.Rect(12, dz_y, 114, 24)
            dz_bg = pygame.Surface(self._danger_btn_rect.size, pygame.SRCALPHA)
            fill = (128, 32, 42, 210) if self.show_danger_zone else (16, 22, 36, 178)
            border = ACCENT_RED if self.show_danger_zone else (118, 134, 164)
            pygame.draw.rect(dz_bg, fill, dz_bg.get_rect(), border_radius=5)
            pygame.draw.rect(dz_bg, border, dz_bg.get_rect(), 1, border_radius=5)
            surface.blit(dz_bg, self._danger_btn_rect.topleft)
            lbl = "Danger Zone: ON" if self.show_danger_zone else "Danger Zone"
            ts = self._font_sm.render(lbl, True, (255, 220, 220) if self.show_danger_zone else TEXT_MUTED)
            surface.blit(ts, (self._danger_btn_rect.centerx - ts.get_width() // 2, self._danger_btn_rect.centery - ts.get_height() // 2))

        if b.finished:
            msg = f"{b.winner} Win!"
            t = self._font_lg.render(msg, True, GOLD_ACCENT)
            surface.blit(t, (VIEW_W // 2 - t.get_width() // 2, VIEW_H - 86))
            for rect, lbl, col in (
                (self._rematch_rect, "Rematch", ACCENT_BLUE),
                (self._finish_exit_rect, "Return to Town", ACCENT_GREEN),
            ):
                bg = pygame.Surface(rect.size, pygame.SRCALPHA)
                pygame.draw.rect(bg, (18, 24, 38, 218), bg.get_rect(), border_radius=6)
                pygame.draw.rect(bg, col, bg.get_rect(), 2, border_radius=6)
                surface.blit(bg, rect.topleft)
                s = self._font_md.render(lbl, True, TEXT_PRIMARY)
                surface.blit(s, (rect.centerx - s.get_width() // 2, rect.centery - s.get_height() // 2))
            return

        if b.pending_clash is not None:
            clash = b.pending_clash
            if self._clash_mode == "prompts":
                return
            self._shove_btn_rects = {}
            dir_labels = {"N": "[W] Forward", "E": "[D] Right", "S": "[S] Pull", "W": "[A] Left"}
            for idx, dkey in enumerate(CLASH_DIRS):
                rect = pygame.Rect(14 + idx * 154, VIEW_H - 58, 146, 44)
                self._shove_btn_rects[dkey] = rect
                _, moved, allies = b.clash_shove_preview(clash, dkey, gold_win=self._clash_gold_win)
                has_assist = len(allies) > 0
                border = GOLD_ACCENT if has_assist else (ACCENT_GREEN if moved > 0 else BORDER_INNER)
                bg = pygame.Surface(rect.size, pygame.SRCALPHA)
                pygame.draw.rect(bg, (18, 22, 36, 214), bg.get_rect(), border_radius=5)
                pygame.draw.rect(bg, border, bg.get_rect(), 2 if has_assist else 1, border_radius=5)
                surface.blit(bg, rect.topleft)
                t1 = self._font_md.render(dir_labels[dkey], True, TEXT_PRIMARY)
                sub_t = f"Push {moved} + {allies[0].name}!" if has_assist else (f"Shove {moved} tile(s)" if moved > 0 else "Blocked")
                t2 = self._font_sm.render(sub_t, True, GOLD_ACCENT if has_assist else TEXT_MUTED)
                surface.blit(t1, (rect.centerx - t1.get_width() // 2, rect.y + 5))
                surface.blit(t2, (rect.centerx - t2.get_width() // 2, rect.y + 24))
            return

        if b.phase == "placement":
            # Minimal floating Strategy Phase pill + clean clickable Start Battle button
            pill = pygame.Rect(12, 12, 152, 24)
            ps = pygame.Surface(pill.size, pygame.SRCALPHA)
            pygame.draw.rect(ps, (16, 22, 36, 185), ps.get_rect(), border_radius=6)
            pygame.draw.rect(ps, GOLD_ACCENT, ps.get_rect(), 1, border_radius=6)
            surface.blit(ps, pill.topleft)
            pt = self._font_sm.render("STRATEGY PHASE", True, GOLD_ACCENT)
            surface.blit(pt, (pill.centerx - pt.get_width() // 2, pill.centery - pt.get_height() // 2))

            sb_bg = pygame.Surface(self._start_battle_rect.size, pygame.SRCALPHA)
            pygame.draw.rect(sb_bg, (24, 82, 54, 225), sb_bg.get_rect(), border_radius=7)
            pygame.draw.rect(sb_bg, ACCENT_GREEN, sb_bg.get_rect(), 2, border_radius=7)
            surface.blit(sb_bg, self._start_battle_rect.topleft)
            sb = self._font_lg.render("Start Battle", True, (244, 255, 248))
            surface.blit(sb, (self._start_battle_rect.centerx - sb.get_width() // 2,
                              self._start_battle_rect.centery - sb.get_height() // 2))
            return

        player = b.active_combatant
        enemy = self.current_target(player)
        if enemy is None or not player.is_player:
            return

        if self.menu_mode == "item":
            self._item_rects = []
            for idx, it in enumerate(b.items[:3]):
                rect = pygame.Rect(VIEW_W - 188, VIEW_H - 182 + idx * 44, 174, 38)
                self._item_rects.append(rect)
                avail = it.quantity > 0
                bg = pygame.Surface(rect.size, pygame.SRCALPHA)
                pygame.draw.rect(bg, (16, 22, 36, 210 if avail else 130), bg.get_rect(), border_radius=6)
                pygame.draw.rect(bg, ACCENT_GREEN if avail else BORDER_INNER, bg.get_rect(), 1, border_radius=6)
                surface.blit(bg, rect.topleft)
                surface.blit(self._font_sm.render(f"{it.name}  (x{it.quantity})", True, TEXT_PRIMARY if avail else TEXT_DIM),
                             (rect.x + 10, rect.y + 12))
            bk_bg = pygame.Surface(self._sub_back_rect.size, pygame.SRCALPHA)
            pygame.draw.rect(bk_bg, (18, 22, 34, 198), bk_bg.get_rect(), border_radius=6)
            pygame.draw.rect(bk_bg, BORDER_INNER, bk_bg.get_rect(), 1, border_radius=6)
            surface.blit(bk_bg, self._sub_back_rect.topleft)
            bk = self._font_sm.render("Back", True, TEXT_PRIMARY)
            surface.blit(bk, (self._sub_back_rect.centerx - bk.get_width() // 2,
                              self._sub_back_rect.centery - bk.get_height() // 2))
            return

        if self.menu_mode == "fight":
            f_labels = {
                "analyze": ("Analyze", ACCENT_BLUE),
                "end_turn": ("End Turn", ACCENT_BLUE),
                "back": ("Cancel / Zoom Out", BORDER_INNER),
            }
            for key, rect in self._fight_btn_rects:
                lbl, border = f_labels[key]
                bg = pygame.Surface(rect.size, pygame.SRCALPHA)
                pygame.draw.rect(bg, (14, 18, 30, 142), bg.get_rect(), border_radius=5)
                pygame.draw.rect(bg, border, bg.get_rect(), 1, border_radius=5)
                surface.blit(bg, rect.topleft)
                s1 = self._font_sm.render(lbl, True, TEXT_PRIMARY)
                surface.blit(s1, (rect.centerx - s1.get_width() // 2, rect.centery - s1.get_height() // 2))
            return

        # Bottom-Right Expandable Icon-to-Pill Action Dock (hover expands horizontally leftward!)
        dock_meta = {
            "fight": ("Fight", "Enter Tactical Engagement", ACCENT_RED),
            "item": ("Item", "Use a healing or tonic item", ACCENT_GREEN),
            "rest": ("Rest", "Recover +2 SP & guard", ACCENT_BLUE),
            "run": ("Run Away", "Retreat back to town", GOLD_ACCENT),
        }
        for key, icon_rect in self._main_btn_rects:
            title, tip, accent = dock_meta[key]
            exp = self._dock_expand.get(key, 0.0)
            ext_w = int(round(166 * exp))
            pill = pygame.Rect(icon_rect.x - ext_w, icon_rect.y, icon_rect.w + ext_w, icon_rect.h)

            bg = pygame.Surface(pill.size, pygame.SRCALPHA)
            alpha = int(172 + 54 * exp)
            pygame.draw.rect(bg, (16, 22, 36, alpha), bg.get_rect(), border_radius=10)
            pygame.draw.rect(bg, accent, bg.get_rect(), 2 if exp > 0.2 else 1, border_radius=10)
            surface.blit(bg, pill.topleft)

            # Icon stays anchored on the right
            self._draw_dock_icon(surface, key, icon_rect.centerx, icon_rect.centery, TEXT_PRIMARY if exp > 0.2 else accent)

            # Text fades/slides cleanly into the expanded leftward pill
            if exp > 0.25:
                text_alpha = int(255 * min(1.0, (exp - 0.25) / 0.55))
                t_surf = self._font_md.render(title, True, TEXT_PRIMARY)
                s_surf = self._font_sm.render(tip, True, TEXT_MUTED)
                t_surf.set_alpha(text_alpha)
                s_surf.set_alpha(text_alpha)
                surface.blit(t_surf, (pill.x + 12, pill.y + 5))
                surface.blit(s_surf, (pill.x + 12, pill.y + 21))
