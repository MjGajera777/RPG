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
from .settings import VIEW_H, VIEW_W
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
ARENA_RECT = pygame.Rect(6, 36, VIEW_W - 12, 370)  # 628 x 370 big 3D viewport
FIGHT_PANEL_RECT = pygame.Rect(382, 54, 236, 186)  # Compact 2x3 = 6-part skill grid
FIGHT_DESC_RECT = pygame.Rect(382, 248, 236, 118)  # Brushed skill/class description panel
BASIC_CIRCLE_CENTER = (FIGHT_PANEL_RECT.centerx, FIGHT_PANEL_RECT.centery)
BASIC_CIRCLE_RADIUS = 28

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
        self.battle.defer_projectile_clash = True
        self.battle.defer_all_clashes = True
        self.sprites = sprites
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

        # Main 4-button bar (Fight, Item, Rest, Run Away)
        bw, gap = 148, 10
        bx = (VIEW_W - (4 * bw + 3 * gap)) // 2
        self._main_btn_rects: list[tuple[str, pygame.Rect]] = [
            (key, pygame.Rect(bx + i * (bw + gap), 416, bw, 48))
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
            ("analyze", pygame.Rect(246, 418, 126, 44)),
            ("end_turn", pygame.Rect(382, 418, 134, 44)),
            ("back", pygame.Rect(526, 418, 100, 44)),
        ]
        # Item submenu bar
        self._item_rects: list[pygame.Rect] = []
        self._sub_back_rect = pygame.Rect(536, 418, 90, 44)
        # Skill selector cards
        self._skill_rects: list[pygame.Rect] = []
        # Placement bar
        self._place_card_rects: list[pygame.Rect] = []
        self._start_battle_rect = pygame.Rect(486, 416, 140, 48)
        # Victory/Defeat bar
        self._rematch_rect = pygame.Rect(160, 422, 152, 38)
        self._finish_exit_rect = pygame.Rect(328, 422, 164, 38)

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
                self._popups.append(DamagePopup(float(tx), float(ty), int(dmg), bool(is_crit), fx_col))
                if attacker is not None and (tx, ty) != (attacker.x, attacker.y):
                    self._slash_fx.append(
                        SlashFx(float(attacker.x), float(attacker.y), float(tx), float(ty), style, fx_col)
                    )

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
            pitch = self.overview_pitch + (0.28 - self.overview_pitch) * ease
            dist = self.overview_distance + (3.25 - self.overview_distance) * ease
            fov = base_fov + (570.0 - base_fov) * ease
            cx = base_cx + ((ARENA_RECT.left + 162.0) - base_cx) * ease
            cy = base_cy + ((ARENA_RECT.centery + 26.0) - base_cy) * ease
            tgt = (ax * ease, ay * ease, az * ease)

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
        self.anim_time += dt
        self._sync_move_animations()
        self._sync_attack_animations()
        self._sync_clash_state()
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

        # 3D Camera orbit/zoom controls
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_z:
                self.overview_yaw -= 0.22
                self._apply_camera_blend()
                return
            if event.key == pygame.K_x:
                self.overview_yaw += 0.22
                self._apply_camera_blend()
                return
            if event.key == pygame.K_v:
                self.overview_yaw = 0.0
                self.overview_pitch = 0.60
                self.overview_distance = self.default_distance
                self._apply_camera_blend()
                return
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (2, 3):
            if ARENA_RECT.collidepoint(event.pos):
                self._dragging_cam = True
                self._last_drag_pos = event.pos
                return
        elif event.type == pygame.MOUSEBUTTONUP and event.button in (2, 3):
            self._dragging_cam = False
            return
        elif event.type == pygame.MOUSEMOTION and self._dragging_cam:
            dx = event.pos[0] - self._last_drag_pos[0]
            dy = event.pos[1] - self._last_drag_pos[1]
            self._last_drag_pos = event.pos
            self.overview_yaw += dx * 0.012
            self.overview_pitch = max(0.32, min(1.22, self.overview_pitch + dy * 0.008))
            self._apply_camera_blend()
            return
        elif event.type == pygame.MOUSEMOTION and self.menu_mode == "fight":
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
            if ARENA_RECT.collidepoint(pygame.mouse.get_pos()):
                self.overview_distance = max(7.0, min(22.0, self.overview_distance - event.y * 0.7))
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
                        b.use_skill(player, skills[idx], enemy)
                        self._sync_clash_state()
                elif event.key in (pygame.K_b, pygame.K_SPACE):
                    b.basic_attack(player, enemy)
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
            if self._rot_left_rect.collidepoint(pos):
                self.overview_yaw -= 0.25
                self._apply_camera_blend()
                return
            if self._rot_right_rect.collidepoint(pos):
                self.overview_yaw += 0.25
                self._apply_camera_blend()
                return
            if self._rot_reset_rect.collidepoint(pos):
                self.overview_yaw = 0.0
                self.overview_pitch = 0.60
                self.overview_distance = self.default_distance
                self._apply_camera_blend()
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
                    occ = b._occupied(tx, ty)
                    if occ is not None and occ.is_player:
                        for i, u in enumerate(b.player_units):
                            if u is occ:
                                self.selected_place_idx = i
                                return
                    elif b.is_valid_deploy_tile(tx, ty):
                        b.place_unit(self.placement_unit, tx, ty)
                        self._sync_move_animations()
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
                    b.basic_attack(player, enemy)
                    return
                skills = self._fight_skills(player)
                for idx, rect in enumerate(self._skill_grid_rects):
                    if rect.collidepoint(pos):
                        if idx < len(skills):
                            self.selected_skill_idx = idx
                            b.use_skill(player, skills[idx], enemy)
                            self._sync_clash_state()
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
                # Clicking an enemy on the zoomed board selects target (or attacks if adjacent)
                tile = self._screen_to_tile(pos)
                if tile is not None and ARENA_RECT.collidepoint(pos):
                    occ = b._occupied(tile[0], tile[1])
                    if occ is not None and not occ.is_player:
                        self.selected_target_id = occ.id
                        self._apply_camera_blend()
                return

            # Click on board tile in root mode (move or basic attack)
            tile = self._screen_to_tile(pos)
            if tile is not None and ARENA_RECT.collidepoint(pos):
                tx, ty = tile
                occ = b._occupied(tx, ty)
                if occ is not None and not occ.is_player:
                    self.selected_target_id = occ.id
                    if b.in_range(player, occ, 1):
                        b.basic_attack(player, occ)
                elif b.can_move_to(player, tx, ty):
                    b.move_step(player, tx - player.x, ty - player.y)
                    self._sync_move_animations()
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
        self._draw_top_strip(surface)
        self._draw_arena_3d(surface)
        self._draw_bottom_bar(surface)

    def _draw_top_strip(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(6, 6, VIEW_W - 12, 26)
        pygame.draw.rect(surface, PANEL_BG, bar, border_radius=5)
        pygame.draw.rect(surface, BORDER_INNER, bar, 1, border_radius=5)

        b = self.battle
        if b.phase == "placement":
            txt = "STRATEGY PHASE  |  Place party in blue tiles  |  [Z/X] Orbit  |  [Enter] Start Battle"
            surface.blit(self._font_sm.render(txt, True, GOLD_ACCENT), (14, 13))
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

    def _draw_arena_3d(self, surface: pygame.Surface) -> None:
        b = self.battle
        focus_player = self.placement_unit if b.phase == "placement" else b.player_combatant
        enemy = self.current_target(focus_player)

        pygame.draw.rect(surface, (15, 20, 32), ARENA_RECT, border_radius=8)
        pygame.draw.rect(surface, BORDER_INNER, ARENA_RECT, 1, border_radius=8)

        prev_clip = surface.get_clip()
        surface.set_clip(ARENA_RECT.inflate(-2, -2))

        hw = b.width / 2.0
        hh = b.height / 2.0

        # 1. Flat arena foundation slab (strictly below z = -0.02)
        foundation_faces = box_faces(
            -hw - 0.34, -hh - 0.34, -0.38,
            hw + 0.34, hh + 0.34, -0.02,
            top_color=(56, 58, 70),
            side_color=(46, 40, 34),
            edge_color=(148, 124, 78),
        )
        self.camera.render_faces(surface, foundation_faces)

        # 2. Outer parapet rails, corner crystal pillars, gate crest & flat 3D tiles
        board_faces: list[Face3D] = []
        board_faces.extend(box_faces(-hw - 0.34, -hh - 0.34, -0.02, hw + 0.34, -hh - 0.06, 0.10,
                                     top_color=(148, 126, 80), side_color=(68, 72, 86), edge_color=(110, 98, 72)))
        board_faces.extend(box_faces(-hw - 0.34, hh + 0.06, -0.02, hw + 0.34, hh + 0.34, 0.10,
                                     top_color=(148, 126, 80), side_color=(68, 72, 86), edge_color=(110, 98, 72)))
        board_faces.extend(box_faces(-hw - 0.34, -hh - 0.06, -0.02, -hw - 0.06, hh + 0.06, 0.10,
                                     top_color=(148, 126, 80), side_color=(68, 72, 86), edge_color=(110, 98, 72)))
        board_faces.extend(box_faces(hw + 0.06, -hh - 0.06, -0.02, hw + 0.34, hh + 0.06, 0.10,
                                     top_color=(148, 126, 80), side_color=(68, 72, 86), edge_color=(110, 98, 72)))
        for cx in (-hw - 0.22, hw + 0.22):
            for cy in (-hh - 0.22, hh + 0.22):
                board_faces.extend(box_faces(cx - 0.14, cy - 0.14, -0.02, cx + 0.14, cy + 0.14, 0.42,
                                             top_color=(162, 138, 86), side_color=(78, 86, 106), edge_color=(128, 114, 84)))
                board_faces.extend(frustum_faces(cx, cy, 0.42, 0.66, 0.11, 0.0, 6, (108, 204, 248)))
        board_faces.extend(box_faces(-1.0, -hh - 0.32, 0.10, 1.0, -hh - 0.08, 0.32,
                                     top_color=(188, 156, 88), side_color=(92, 78, 56), edge_color=(212, 178, 102)))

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

        # Flat 3D tiles (uniform elevation)
        for gy in range(b.height):
            for gx in range(b.width):
                z_top = b.elevation_at(gx, gy) + 0.03
                light_sq = (gx + gy) % 2 == 0
                if b.phase == "placement" and b.is_valid_deploy_tile(gx, gy):
                    top_col = (56, 92, 130) if light_sq else (42, 70, 102)
                    side_col = (34, 52, 76)
                else:
                    top_col = (114, 118, 136) if light_sq else (72, 78, 96)
                    side_col = (48, 52, 66)

                if (gx, gy) in skill_preview:
                    top_col = (212, 136, 54)
                    side_col = (138, 84, 34)
                elif (gx, gy) in reachable:
                    top_col = (64, 142, 186)
                    side_col = (42, 88, 122)

                x0, y0 = gx - hw + 0.02, gy - hh + 0.02
                x1, y1 = gx + 1 - hw - 0.02, gy + 1 - hh - 0.02
                board_faces.extend(
                    box_faces(x0, y0, -0.02, x1, y1, z_top,
                              top_color=top_col, side_color=side_col,
                              edge_color=(128, 136, 158))
                )

        self.camera.render_faces(surface, board_faces)

        # 3. Tile highlight rings (skip empty quads clipped behind camera)
        for gx, gy in skill_preview:
            quad, _ = self._tile_top_quad(gx, gy)
            if len(quad) >= 3:
                pygame.draw.polygon(surface, (255, 206, 86), quad, 2)
        for gx, gy in reachable:
            quad, _ = self._tile_top_quad(gx, gy)
            if len(quad) >= 3:
                pygame.draw.polygon(surface, ACCENT_BLUE, quad, 2)
        if not b.finished and focus_player.is_alive and (b.phase == "placement" or b.active_combatant.is_player):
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

        piece_scale = min(1.0, 6.8 / max(1, b.width), 6.8 / max(1, b.height))
        for _, c in piece_depth:
            self._draw_combatant_piece_3d(surface, c, focus_player, piece_scale)

        self._sync_move_animations()
        self._sync_attack_animations()

        # 5. Tile movement counter badges above each moving unit's head
        if self.fight_blend < 0.65 and self.clash_blend < 0.25:
            for _, c in piece_depth:
                if c.move_range > 0:
                    self._draw_overhead_move_counter(surface, c, focus_player, piece_scale)

        # 5b. 3D slash/projectile combat FX, flying Clash projectile & floating damage numbers
        self._draw_slash_fx(surface)
        if b.pending_clash is not None and self._clash_mode == "prompts" and b.pending_clash.clash_kind == "footwork":
            self._draw_clash_projectile_3d(surface, b.pending_clash)
        self._draw_damage_popups(surface)

        # 5c. Clair Obscur left Turn Order portrait strip & top action callout banner
        if b.phase == "combat":
            self._draw_turn_order_strip(surface)
        if b.pending_clash is not None:
            self._draw_clash_overlay(surface, b.pending_clash)
        elif self._banner_timer > 0 and self._attack_banner:
            self._draw_action_banner(surface)

        # 6. Fight zoom overlay: smaller 6-part Skill Rectangle + middle Basic Circle + Description Box
        if (
            self.menu_mode == "fight"
            and b.phase == "combat"
            and not b.finished
            and b.pending_clash is None
            and b.active_combatant.is_player
        ):
            self._draw_fight_panel_overlay(surface, focus_player, enemy)

        surface.set_clip(prev_clip)

        # 7. Subtle 3D camera orbit buttons (shown on right in root/placement mode)
        if self.menu_mode != "fight" and b.pending_clash is None:
            for rect, lbl in (
                (self._rot_left_rect, "<Z"),
                (self._rot_right_rect, "X>"),
                (self._rot_reset_rect, "Reset [V]"),
            ):
                pygame.draw.rect(surface, CARD_BG, rect, border_radius=4)
                pygame.draw.rect(surface, BORDER_INNER, rect, 1, border_radius=4)
                t = self._font_sm.render(lbl, True, TEXT_MUTED)
                surface.blit(t, (rect.centerx - t.get_width() // 2, rect.centery - t.get_height() // 2))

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

    def _draw_damage_popups(self, surface: pygame.Surface) -> None:
        """Draw floating gold damage numbers & crystal icons above struck units."""
        pop_font = pygame.font.Font(None, 30)
        crit_font = pygame.font.Font(None, 18)
        for pop in self._popups:
            u = max(0.0, min(1.0, pop.elapsed / pop.duration))
            wx, wy, wz = self._world_tile_center(pop.gx + 0.5, pop.gy + 0.5, 1.15 + u * 0.85)
            sx, sy, depth = self.camera.project((wx, wy, wz))
            if depth <= 0.45:
                continue
            if pop.amount < 0:
                txt_str = f"+{-pop.amount}"
                col = ACCENT_GREEN
            elif pop.amount == 0:
                txt_str = "GUARD"
                col = ACCENT_BLUE
            else:
                txt_str = f"{pop.amount:,}"
                col = GOLD_ACCENT if pop.is_crit else (250, 224, 144)

            sh = pop_font.render(txt_str, True, (18, 12, 10))
            fg = pop_font.render(txt_str, True, col)
            ix, iy = int(round(sx)) - fg.get_width() // 2, int(round(sy))
            surface.blit(sh, (ix + 2, iy + 2))
            surface.blit(fg, (ix, iy))
            dcx, dcy = ix + fg.get_width() + 7, iy + fg.get_height() // 2
            pts = [(dcx, dcy - 6), (dcx + 5, dcy), (dcx, dcy + 6), (dcx - 5, dcy)]
            pygame.draw.polygon(surface, pop.color, pts)
            pygame.draw.polygon(surface, (255, 255, 255), pts, 1)
            if pop.is_crit:
                cs = crit_font.render("CRIT!", True, ACCENT_RED)
                surface.blit(cs, (ix + fg.get_width() // 2 - cs.get_width() // 2, iy - 13))

    def _draw_turn_order_strip(self, surface: pygame.Surface) -> None:
        """Draw left-side vertical turn-order stack inspired by Expedition 33."""
        b = self.battle
        if not b.turn_order:
            return
        start_y = ARENA_RECT.top + 32 if self.menu_mode != "fight" else ARENA_RECT.top + 8
        ordered: list[Combatant] = []
        n = len(b.turn_order)
        for off in range(n):
            u = b.turn_order[(b.turn_index + off) % n]
            if u.is_alive:
                ordered.append(u)
            if len(ordered) >= 5:
                break

        for i, u in enumerate(ordered):
            card = pygame.Rect(ARENA_RECT.left + 8, start_y + i * 26, 72, 22)
            bg_s = pygame.Surface(card.size, pygame.SRCALPHA)
            bg_s.fill((16, 18, 26, 208) if i > 0 else (46, 36, 18, 232))
            surface.blit(bg_s, card.topleft)
            border = GOLD_ACCENT if i == 0 else (ACCENT_RED if not u.is_player else BORDER_OUTER)
            pygame.draw.rect(surface, border, card, 2 if i == 0 else 1, border_radius=3)
            dot_col = GOLD_ACCENT if i == 0 else (ACCENT_RED if not u.is_player else ACCENT_BLUE)
            pygame.draw.rect(surface, dot_col, (card.x + 3, card.y + 3, 5, card.height - 6), border_radius=1)
            nm = _truncate(self._font_sm, u.name, card.width - 14)
            surface.blit(self._font_sm.render(nm, True, TEXT_PRIMARY), (card.x + 11, card.y + 4))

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

    def _draw_fight_panel_overlay(
        self,
        surface: pygame.Surface,
        player: Combatant,
        enemy: Combatant | None,
    ) -> None:
        """Draw compact 6-part Skill Rectangle + middle Basic Circle + Brushed Description Box."""
        b = self.battle
        panel_surf = pygame.Surface(FIGHT_PANEL_RECT.size, pygame.SRCALPHA)
        pygame.draw.rect(panel_surf, (14, 16, 24, 224), panel_surf.get_rect(), border_radius=6)
        surface.blit(panel_surf, FIGHT_PANEL_RECT.topleft)

        hdr = pygame.Rect(FIGHT_PANEL_RECT.x, FIGHT_PANEL_RECT.y - 18, FIGHT_PANEL_RECT.width, 16)
        pygame.draw.rect(surface, (18, 20, 28), hdr, border_radius=3)
        pygame.draw.rect(surface, GOLD_ACCENT, hdr, 1, border_radius=3)
        h_txt = self._font_sm.render(f"{player.name}  |  Skills [1-6] / Basic [B]", True, GOLD_ACCENT)
        surface.blit(h_txt, (hdr.centerx - h_txt.get_width() // 2, hdr.centery - h_txt.get_height() // 2))

        skills = self._fight_skills(player)
        for idx, rect in enumerate(self._skill_grid_rects):
            sk = skills[idx] if idx < len(skills) else None
            is_sel = (idx == self.selected_skill_idx and not self.hovered_basic) or (self.hovered_skill_idx == idx)
            cell_col = (44, 50, 68) if (sk and is_sel) else ((16, 18, 26) if sk is None else (20, 24, 36))
            pygame.draw.rect(surface, cell_col, rect)
            if sk is None:
                empty_lbl = self._font_sm.render(f"[{idx + 1}] —", True, TEXT_DIM)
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
                pad_left = 32
                max_w = rect.width - pad_left - 6
                tx = rect.x + pad_left
            elif row == 1 and col == 0:
                max_w = rect.width - 36
                tx = rect.x + 6
            else:
                max_w = rect.width - 12
                tx = rect.x + 6

            ty = rect.y + 6
            title = _truncate(self._font_sm, f"[{idx + 1}] {sk.name}", max_w)
            surface.blit(self._font_sm.render(title, True, name_col), (tx, ty))

            rk_col = TEXT_DIM if avail.gated else RANK_COLORS.get(sk.rank, TEXT_PRIMARY)
            meta = _truncate(self._font_sm, f"[{sk.rank}] R{b.skill_range(sk)} | {sk.sp_cost} SP", max_w)
            surface.blit(self._font_sm.render(meta, True, rk_col if not avail.gated else TEXT_DIM), (tx, ty + 18))

            status_lbl = (
                (f"Req {avail.min_rank}" if avail.min_rank else "Locked") if avail.gated
                else (f"Need {sk.sp_cost} SP" if not avail.affordable else ("Ready" if in_rng else f"Rng {b.skill_range(sk)}"))
            )
            surface.blit(self._font_sm.render(status_lbl, True, st_col), (tx, ty + 35))

        cw, rh = FIGHT_PANEL_RECT.width // 2, FIGHT_PANEL_RECT.height // 3
        pygame.draw.line(
            surface, (164, 142, 92),
            (FIGHT_PANEL_RECT.x + cw, FIGHT_PANEL_RECT.y),
            (FIGHT_PANEL_RECT.x + cw, FIGHT_PANEL_RECT.bottom), 2,
        )
        for r in (1, 2):
            pygame.draw.line(
                surface, (164, 142, 92),
                (FIGHT_PANEL_RECT.x, FIGHT_PANEL_RECT.y + r * rh),
                (FIGHT_PANEL_RECT.right, FIGHT_PANEL_RECT.y + r * rh), 2,
            )
        pygame.draw.rect(surface, (186, 154, 92), FIGHT_PANEL_RECT, 2, border_radius=6)
        if not self.hovered_basic and 0 <= self.selected_skill_idx < len(self._skill_grid_rects):
            pygame.draw.rect(surface, GOLD_ACCENT, self._skill_grid_rects[self.selected_skill_idx], 2)

        cx, cy = self._basic_circle_center
        rad = self._basic_circle_radius
        in_basic_rng = enemy is not None and b.in_range(player, enemy, 1)
        fill_col = (128, 34, 42) if (self.hovered_basic or in_basic_rng) else (28, 32, 46)
        ring_col = YELLOW_TURN if self.hovered_basic else (ACCENT_RED if in_basic_rng else GOLD_ACCENT)
        pygame.draw.circle(surface, (10, 12, 18), (cx, cy), rad + 3)
        pygame.draw.circle(surface, fill_col, (cx, cy), rad)
        pygame.draw.circle(surface, ring_col, (cx, cy), rad, 2)

        b1 = self._font_sm.render("BASIC", True, TEXT_PRIMARY)
        b2 = self._font_sm.render("ATTACK", True, TEXT_PRIMARY)
        b3 = self._font_sm.render("[B]", True, GOLD_ACCENT if in_basic_rng else TEXT_MUTED)
        surface.blit(b1, (cx - b1.get_width() // 2, cy - 17))
        surface.blit(b2, (cx - b2.get_width() // 2, cy - 4))
        surface.blit(b3, (cx - b3.get_width() // 2, cy + 10))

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
        pygame.draw.rect(box_s, (12, 14, 20, 232), box_s.get_rect(), border_radius=6)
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

        if not is_turn:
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
        outline = _make_outline_surface(piece_buf, YELLOW_TURN)
        surface.blit(outline, (min_x - 3, min_y - 3))
        surface.blit(piece_buf, (min_x, min_y))

    def _draw_bottom_bar(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(6, 410, VIEW_W - 12, 64)
        pygame.draw.rect(surface, PANEL_BG, panel, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, panel, 1, border_radius=6)

        b = self.battle
        if b.finished:
            msg = f"{b.winner} win!  [R] Rematch   [Enter] Return to Town"
            t = self._font_md.render(msg, True, GOLD_ACCENT)
            surface.blit(t, (18, 434))
            for rect, lbl, col in (
                (self._rematch_rect, "Rematch [R]", ACCENT_BLUE),
                (self._finish_exit_rect, "Return [Enter]", ACCENT_GREEN),
            ):
                pygame.draw.rect(surface, ROW_HOVER, rect, border_radius=5)
                pygame.draw.rect(surface, col, rect, 1, border_radius=5)
                s = self._font_sm.render(lbl, True, TEXT_PRIMARY)
                surface.blit(s, (rect.centerx - s.get_width() // 2, rect.centery - s.get_height() // 2))
            return

        if b.pending_clash is not None:
            clash = b.pending_clash
            if self._clash_mode == "prompts":
                if clash.clash_kind == "blade_lock":
                    msg = "BLADE-LOCK CLASH! Tap [Space] / Click to push Might — FREEZE on Red Eye!"
                elif clash.clash_kind == "elemental_seal":
                    msg = f"ELEMENTAL SEAL CLASH! Press [1-6] Counter Element inside Ring (Need {clash.required_hits}/{len(clash.element_prompts)})"
                else:
                    msg = (
                        f"PROJECTILE CLASH! Press [W / A / S / D], Arrows, or Click matching ward "
                        f"(Need {clash.required_hits}/{len(clash.prompts)})"
                    )
                ms = self._font_md.render(msg, True, GOLD_ACCENT)
                surface.blit(ms, (VIEW_W // 2 - ms.get_width() // 2, 434))
                return

            self._shove_btn_rects = {}
            dir_labels = {"N": "[W] Forward", "E": "[D] Right", "S": "[S] Pull", "W": "[A] Left"}
            for idx, dkey in enumerate(CLASH_DIRS):
                rect = pygame.Rect(14 + idx * 156, 418, 148, 46)
                self._shove_btn_rects[dkey] = rect
                _, moved, allies = b.clash_shove_preview(clash, dkey, gold_win=self._clash_gold_win)
                has_assist = len(allies) > 0
                border = GOLD_ACCENT if has_assist else (ACCENT_GREEN if moved > 0 else BORDER_INNER)
                pygame.draw.rect(surface, PANEL_INNER, rect, border_radius=5)
                pygame.draw.rect(surface, border, rect, 2 if has_assist else 1, border_radius=5)
                t1 = self._font_md.render(dir_labels[dkey], True, TEXT_PRIMARY)
                sub_t = f"Push {moved} + {allies[0].name}!" if has_assist else (f"Shove {moved} tile(s)" if moved > 0 else "Blocked (Assist)")
                t2 = self._font_sm.render(sub_t, True, GOLD_ACCENT if has_assist else TEXT_MUTED)
                surface.blit(t1, (rect.centerx - t1.get_width() // 2, rect.y + 6))
                surface.blit(t2, (rect.centerx - t2.get_width() // 2, rect.y + 26))
            return

        if b.phase == "placement":
            self._place_card_rects = []
            units = b.player_units
            sel = self.placement_unit
            for idx, u in enumerate(units[:4]):
                rect = pygame.Rect(14 + idx * 116, 418, 110, 46)
                self._place_card_rects.append(rect)
                is_sel = (u is sel)
                pygame.draw.rect(surface, ROW_HOVER if is_sel else CARD_BG, rect, border_radius=5)
                pygame.draw.rect(surface, YELLOW_TURN if is_sel else BORDER_INNER, rect, 2 if is_sel else 1, border_radius=5)
                surface.blit(self._font_md.render(f"[{idx + 1}] {u.name}", True, TEXT_PRIMARY), (rect.x + 8, rect.y + 7))
                surface.blit(self._font_sm.render(f"({u.x},{u.y}) | Agi {int(u.agility_units)}", True, TEXT_MUTED), (rect.x + 8, rect.y + 27))

            pygame.draw.rect(surface, PANEL_INNER, self._start_battle_rect, border_radius=6)
            pygame.draw.rect(surface, ACCENT_GREEN, self._start_battle_rect, 2, border_radius=6)
            sb1 = self._font_md.render("Start Battle", True, TEXT_PRIMARY)
            sb2 = self._font_sm.render("[Enter]", True, ACCENT_GREEN)
            surface.blit(sb1, (self._start_battle_rect.centerx - sb1.get_width() // 2, self._start_battle_rect.y + 8))
            surface.blit(sb2, (self._start_battle_rect.centerx - sb2.get_width() // 2, self._start_battle_rect.y + 27))
            return

        player = b.active_combatant
        enemy = self.current_target(player)
        if enemy is None:
            return

        if self.menu_mode == "item":
            self._item_rects = []
            short_map = {
                "potion": "+50% HP",
                "swift_tonic": "+2 Move Tiles",
                "elixir": "+6 SP (Max 24)",
            }
            for idx, it in enumerate(b.items[:3]):
                rect = pygame.Rect(14 + idx * 172, 416, 166, 48)
                self._item_rects.append(rect)
                avail = it.quantity > 0
                pygame.draw.rect(surface, PANEL_INNER if avail else CARD_BG, rect, border_radius=5)
                pygame.draw.rect(surface, ACCENT_GREEN if avail else BORDER_INNER, rect, 1, border_radius=5)
                surface.blit(self._font_md.render(f"[{idx + 1}] {it.name}", True, TEXT_PRIMARY if avail else TEXT_DIM),
                             (rect.x + 8, rect.y + 7))
                desc = short_map.get(it.id, it.description[:14])
                surface.blit(self._font_sm.render(f"Qty: {it.quantity}  |  {desc}", True, TEXT_MUTED),
                             (rect.x + 8, rect.y + 27))
            pygame.draw.rect(surface, CARD_BG, self._sub_back_rect, border_radius=5)
            pygame.draw.rect(surface, BORDER_INNER, self._sub_back_rect, 1, border_radius=5)
            bk = self._font_sm.render("Back [Esc]", True, TEXT_MUTED)
            surface.blit(bk, (self._sub_back_rect.centerx - bk.get_width() // 2,
                              self._sub_back_rect.centery - bk.get_height() // 2))
            return

        if self.menu_mode == "fight":
            ehp = enemy.sheet.get_stat("hp")
            ehp_txt = f"{int(ehp.current_units or 0)}/{int(ehp.capacity_units)}" if ehp else ""
            tgt_lbl = f"Target: {enemy.name}"
            surface.blit(self._font_md.render(tgt_lbl, True, ACCENT_RED), (16, 422))
            surface.blit(self._font_sm.render(f"HP {ehp_txt}  |  [Q] Switch Target", True, TEXT_MUTED), (16, 444))

            f_labels = {
                "analyze": ("Analyze [F]", "+25% Dmg/+15% Crit", ACCENT_BLUE),
                "end_turn": ("End Turn [E]", "Next Unit", ACCENT_BLUE),
                "back": ("Back [Esc]", "Zoom Out", BORDER_INNER),
            }
            for key, rect in self._fight_btn_rects:
                t1, t2, border = f_labels[key]
                pygame.draw.rect(surface, PANEL_INNER, rect, border_radius=5)
                pygame.draw.rect(surface, border, rect, 1, border_radius=5)
                s1 = self._font_md.render(t1, True, TEXT_PRIMARY)
                s2 = self._font_sm.render(t2, True, TEXT_MUTED)
                surface.blit(s1, (rect.centerx - s1.get_width() // 2, rect.y + 7))
                surface.blit(s2, (rect.centerx - s2.get_width() // 2, rect.y + 26))
            return

        # Clean 4-button Battle UI: Fight | Item | Rest | Run Away
        total_items = sum(it.quantity for it in b.items)
        main_labels = {
            "fight": ("[1] Fight", f"SP {player.sp}/{MAX_SP}", ACCENT_RED),
            "item": ("[2] Item", f"{total_items} left", ACCENT_GREEN),
            "rest": ("[3] Rest", "+2 SP & Guard", ACCENT_BLUE),
            "run": ("[4] Run Away", "Return to Town", GOLD_ACCENT),
        }
        for key, rect in self._main_btn_rects:
            t1, t2, border = main_labels[key]
            pygame.draw.rect(surface, PANEL_INNER, rect, border_radius=6)
            pygame.draw.rect(surface, border, rect, 2, border_radius=6)
            s1 = self._font_lg.render(t1, True, TEXT_PRIMARY)
            s2 = self._font_sm.render(t2, True, TEXT_MUTED)
            surface.blit(s1, (rect.centerx - s1.get_width() // 2, rect.y + 7))
            surface.blit(s2, (rect.centerx - s2.get_width() // 2, rect.y + 29))
