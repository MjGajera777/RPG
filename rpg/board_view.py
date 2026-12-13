"""Unified Ursina application: 2D Orthographic Top-Down Overworld <-> 3D Floating Battle Board.

Strictly isolated scene roots inside a single `Ursina()` window:
- `overworld_root` / `overworld_ui`: Pure 2D top-down RPG map (`camera.orthographic = True`)
  built from layered 2D quad tiles straight from `data/maps/starting_town.json`.
- `battle_root` / `battle_ui`: Dedicated 3D Floating Tactical Battle Board
  (`camera.orthographic = False`, pulled-back camera framing the full 10x10 island)
  with 3-4-3 territory split, Tactical Engagement zoom, click-to-select/move,
  and custom dark-slate + gold/metallic styled `camera.ui` panels.

Core rules (`rpg/battle.py`, `rpg/status.py`, `rpg/tilemap.py`, `rpg/player.py`)
contain ZERO `ursina` imports so pytest continues running completely headless.
"""
from __future__ import annotations

import math

from ursina import (
    AmbientLight,
    Button,
    Cone,
    Cylinder,
    DirectionalLight,
    Entity,
    Text,
    Ursina,
    Vec3,
    camera,
    color,
    curve,
    destroy,
    held_keys,
    lerp,
    mouse,
    scene,
    time,
    window,
)

from .battle import (
    BattleState,
    Combatant,
    load_monster_sheet,
    make_training_dummy_sheet,
)
from .settings import BATTLE_BOARD_H, BATTLE_BOARD_W, DATA_DIR, MAPS_DIR
from .status import MAX_SP, CharacterSheet
from .tilemap import TileMap

TEST_ROSTER_CLASSES = ("mage", "warrior", "rogue", "ranger")

# Temporary debug flag: keep enemy patrols & battle enemies stationary
FREEZE_ENEMY_AI = True

# Cohesive dark-slate + warm-gold RPG palette
COL_VOID = color.rgb32(14, 18, 34)
COL_SLATE = color.rgba32(18, 24, 40, 218)
COL_SLATE_SOFT = color.rgba32(16, 22, 36, 182)
COL_GOLD = color.rgb32(236, 196, 98)
COL_GOLD_DIM = color.rgb32(158, 132, 74)
COL_CYAN = color.rgb32(96, 218, 255)
COL_ORANGE = color.rgb32(255, 132, 58)
COL_CRIMSON = color.rgb32(232, 72, 82)
COL_GREEN = color.rgb32(78, 204, 128)
COL_BORDER_SUBTLE = color.rgb32(82, 98, 128)

COL_PLAYER_LIGHT = color.rgb32(66, 108, 152)
COL_PLAYER_DARK = color.rgb32(48, 80, 118)
COL_NEUTRAL_LIGHT = color.rgb32(124, 118, 112)
COL_NEUTRAL_DARK = color.rgb32(94, 90, 86)
COL_ENEMY_LIGHT = color.rgb32(138, 72, 78)
COL_ENEMY_DARK = color.rgb32(106, 54, 62)

CLASS_EMBLEM_TINTS = {
    "warrior": color.rgb32(226, 178, 86),
    "ranger": color.rgb32(96, 204, 134),
    "rogue": color.rgb32(178, 128, 226),
    "mage": color.rgb32(134, 186, 255),
}


def grid_to_world(gx: float, gy: float, width: int, height: int, y: float = 0.0) -> Vec3:
    """Map 2D board cell `(gx, gy)` to Ursina Y-up 3D coordinates `(x, y, z)`."""
    wx = gx - width / 2.0 + 0.5
    wz = height / 2.0 - gy - 0.5
    return Vec3(wx, y, wz)


def _make_cone(resolution: int = 12, radius: float = 0.5, height: float = 1.0) -> Cone:
    m = Cone(resolution=resolution, radius=radius, height=height)
    m.generate_normals()
    return m


def _make_cylinder(resolution: int = 12, radius: float = 0.5, height: float = 1.0) -> Cylinder:
    m = Cylinder(resolution=resolution, radius=radius, height=height)
    m.generate_normals()
    return m


def _make_panel(
    parent: Entity,
    pos: tuple[float, float],
    scale: tuple[float, float],
    bg_color=COL_SLATE,
    border_color=COL_GOLD_DIM,
    border_px: float = 0.004,
) -> Entity:
    """Create a sleek dark-slate translucent UI panel with crisp metallic border strips."""
    panel = Entity(parent=parent, model="quad", position=(pos[0], pos[1], 0.02), scale=scale, color=bg_color, unlit=True)
    # 4 thin border quads around the panel perimeter (in local normalized space)
    bx = border_px / max(0.01, scale[0])
    by = border_px / max(0.01, scale[1])
    for bp, bs in (
        ((0, 0.5 - by * 0.5, -0.01), (1.0, by)),
        ((0, -0.5 + by * 0.5, -0.01), (1.0, by)),
        ((-0.5 + bx * 0.5, 0, -0.01), (bx, 1.0)),
        ((0.5 - bx * 0.5, 0, -0.01), (bx, 1.0)),
    ):
        Entity(parent=panel, model="quad", position=bp, scale=bs, color=border_color, unlit=True)
    return panel


def _make_styled_button(
    parent: Entity,
    text: str,
    pos: tuple[float, float],
    scale: tuple[float, float],
    bg_color=COL_SLATE,
    border_color=COL_GOLD_DIM,
    highlight_color=None,
    text_color=color.white,
    on_click=None,
) -> Button:
    """Styled dark-slate button with crisp colored border frame (replaces raw gray Ursina boxes)."""
    kwargs = dict(
        parent=parent,
        text=text,
        position=pos,
        scale=scale,
        color=bg_color,
        highlight_color=highlight_color or color.rgba32(42, 54, 82, 235),
        pressed_color=color.rgba32(28, 36, 56, 240),
    )
    # Ursina 7.0 skips creating text_entity when text is empty; only set text_color if text is non-empty
    if text:
        kwargs["text_color"] = text_color
    btn = Button(**kwargs)
    bx = 0.0035 / max(0.01, scale[0])
    by = 0.0035 / max(0.01, scale[1])
    for bp, bs in (
        ((0, 0.5 - by * 0.5, -0.01), (1.0, by)),
        ((0, -0.5 + by * 0.5, -0.01), (1.0, by)),
        ((-0.5 + bx * 0.5, 0, -0.01), (bx, 1.0)),
        ((0.5 - bx * 0.5, 0, -0.01), (bx, 1.0)),
    ):
        Entity(parent=btn, model="quad", position=bp, scale=bs, color=border_color, unlit=True)
    if on_click is not None:
        btn.on_click = on_click
    return btn


def _create_default_battle(mode: str = "monster") -> BattleState:
    w, h = BATTLE_BOARD_W, BATTLE_BOARD_H
    zone_rows = max(1, round(h * 0.3))
    min_y = max(0, h - zone_rows)

    slots = [
        (min(w - 1, max(0, w // 2 - 2)), min(h - 1, min_y + 1)),  # Mage
        (min(w - 1, max(0, w // 2)), min(h - 1, min_y)),          # Warrior
        (min(w - 1, max(0, w // 2 + 2)), min(h - 1, min_y + 1)),  # Rogue
        (min(w - 1, max(0, w // 2 + 1)), h - 1),                  # Ranger
    ]
    party: list[Combatant] = []
    for idx, cid in enumerate(TEST_ROSTER_CLASSES):
        sheet = CharacterSheet.create_default(class_id=cid, name=cid.title())
        sx, sy = slots[idx]
        party.append(Combatant(id=f"party_{cid}", name=sheet.class_name, sheet=sheet, x=sx, y=sy, is_player=True))

    if mode == "dummy":
        enemies = [
            Combatant(id="dummy", name="Training Dummy", sheet=make_training_dummy_sheet(), x=w // 2, y=1, is_dummy=True)
        ]
        xp_reward = 60
    else:
        raider_sheet, xp_reward = load_monster_sheet("goblin_raider")
        slinger_l, _ = load_monster_sheet("goblin_slinger")
        slinger_r, _ = load_monster_sheet("goblin_slinger")
        enemies = [
            Combatant(id="m_raider", name=raider_sheet.name, sheet=raider_sheet, x=w // 2, y=min(2, h // 2 - 1)),
            Combatant(id="m_slinger_l", name="Goblin Slinger L", sheet=slinger_l, x=1, y=1),
            Combatant(id="m_slinger_r", name="Goblin Slinger R", sheet=slinger_r, x=w - 2, y=1),
        ]

    battle = BattleState(party + enemies, width=w, height=h, victory_xp_bonus=xp_reward, start_in_placement=True)
    battle.defer_projectile_clash = False
    battle.defer_all_clashes = False
    return battle


def _build_tile_border(tile_ent: Entity, thickness: float = 0.045, y_off: float = 0.14) -> list[Entity]:
    edges: list[Entity] = []
    specs = (
        (Vec3(0, y_off, 0.46), Vec3(0.96, 0.02, thickness)),
        (Vec3(0, y_off, -0.46), Vec3(0.96, 0.02, thickness)),
        (Vec3(-0.46, y_off, 0), Vec3(thickness, 0.02, 0.96)),
        (Vec3(0.46, y_off, 0), Vec3(thickness, 0.02, 0.96)),
    )
    for pos, scl in specs:
        edges.append(Entity(parent=tile_ent, model="cube", position=pos, scale=scl, color=COL_CYAN, unlit=True, enabled=False))
    return edges


def _build_chibi_model(parent: Entity, class_id: str, is_player: bool = True, is_dummy: bool = False) -> None:
    """Attach a multi-part procedural 3D chibi adventurer / monster model to `parent`."""
    Entity(
        parent=parent,
        model="circle",
        rotation_x=90,
        y=0.02,
        scale=0.72,
        color=color.rgba32(10, 14, 24, 155),
        unlit=True,
    )
    skin = color.rgb32(242, 202, 166)
    boot = color.rgb32(72, 48, 34)

    if is_dummy:
        Entity(parent=parent, model="cube", position=(0, 0.05, 0), scale=(0.44, 0.10, 0.44), color=color.rgb32(108, 72, 42))
        Entity(parent=parent, model="cube", position=(0, 0.45, 0), scale=(0.14, 0.72, 0.14), color=color.rgb32(128, 86, 48))
        Entity(parent=parent, model="cube", position=(0, 0.62, 0), scale=(0.62, 0.10, 0.10), color=color.rgb32(156, 108, 62))
        Entity(parent=parent, model="cube", position=(0, 0.56, 0), scale=(0.36, 0.40, 0.24), color=color.rgb32(188, 138, 84))
        Entity(parent=parent, model="sphere", position=(0, 0.90, 0), scale=0.30, color=color.rgb32(212, 166, 112))
    elif not is_player:
        body_c = color.rgb32(156, 56, 52)
        g_c = color.rgb32(94, 168, 74)
        Entity(parent=parent, model="cube", position=(-0.11, 0.12, 0), scale=(0.16, 0.24, 0.18), color=boot)
        Entity(parent=parent, model="cube", position=(0.11, 0.12, 0), scale=(0.16, 0.24, 0.18), color=boot)
        Entity(parent=parent, model="cube", position=(0, 0.42, 0), scale=(0.44, 0.42, 0.30), color=body_c)
        Entity(parent=parent, model="sphere", position=(0, 0.80, 0), scale=0.38, color=g_c)
        Entity(parent=parent, model="cube", position=(-0.24, 0.80, 0), scale=(0.18, 0.08, 0.08), color=g_c)
        Entity(parent=parent, model="cube", position=(0.24, 0.80, 0), scale=(0.18, 0.08, 0.08), color=g_c)
        Entity(parent=parent, model="cube", position=(0.28, 0.56, 0.05), scale=(0.09, 0.62, 0.09), color=color.rgb32(124, 82, 48))
        Entity(parent=parent, model="cube", position=(0.28, 0.84, 0.05), scale=(0.17, 0.17, 0.17), color=color.rgb32(182, 190, 204))
    elif class_id == "mage":
        robe = color.rgb32(62, 118, 224)
        robe_d = color.rgb32(42, 82, 168)
        gold = color.rgb32(242, 206, 98)
        Entity(parent=parent, model=_make_cone(), position=(0, 0.0, 0), scale=(0.60, 0.72, 0.60), color=robe_d)
        Entity(parent=parent, model="cube", position=(0, 0.46, 0), scale=(0.36, 0.34, 0.28), color=robe)
        Entity(parent=parent, model="sphere", position=(0, 0.80, 0), scale=0.36, color=skin)
        Entity(parent=parent, model=_make_cylinder(), position=(0, 0.94, 0), scale=(0.62, 0.05, 0.62), color=robe_d)
        Entity(parent=parent, model=_make_cone(), position=(0, 0.98, 0), scale=(0.38, 0.42, 0.38), color=robe)
        Entity(parent=parent, model="cube", position=(0.28, 0.52, 0), scale=(0.06, 1.0, 0.06), color=color.rgb32(124, 84, 48))
        Entity(parent=parent, model="sphere", position=(0.28, 1.08, 0), scale=0.17, color=color.rgb32(128, 226, 255), unlit=True)
        Entity(parent=parent, model="cube", position=(0, 0.40, 0), scale=(0.38, 0.06, 0.30), color=gold)
    elif class_id == "warrior":
        armor = color.rgb32(176, 186, 206)
        red = color.rgb32(204, 68, 58)
        gold = color.rgb32(242, 198, 86)
        Entity(parent=parent, model="cube", position=(-0.11, 0.12, 0), scale=(0.16, 0.24, 0.20), color=color.rgb32(88, 96, 114))
        Entity(parent=parent, model="cube", position=(0.11, 0.12, 0), scale=(0.16, 0.24, 0.20), color=color.rgb32(88, 96, 114))
        Entity(parent=parent, model="cube", position=(0, 0.44, 0), scale=(0.42, 0.42, 0.30), color=red)
        Entity(parent=parent, model="cube", position=(-0.27, 0.56, 0), scale=(0.16, 0.16, 0.28), color=armor)
        Entity(parent=parent, model="cube", position=(0.27, 0.56, 0), scale=(0.16, 0.16, 0.28), color=armor)
        Entity(parent=parent, model="cube", position=(0, 0.84, 0), scale=(0.38, 0.34, 0.36), color=armor)
        Entity(parent=parent, model="cube", position=(0, 1.06, 0), scale=(0.08, 0.20, 0.30), color=gold)
        Entity(parent=parent, model="cube", position=(0.32, 0.66, 0.04), scale=(0.07, 0.78, 0.06), color=color.rgb32(224, 232, 244))
        Entity(parent=parent, model="cube", position=(-0.34, 0.44, 0.10), scale=(0.10, 0.48, 0.34), color=red)
    elif class_id == "rogue":
        cloak = color.rgb32(76, 62, 108)
        scarf = color.rgb32(224, 78, 108)
        Entity(parent=parent, model="cube", position=(-0.11, 0.11, 0), scale=(0.15, 0.22, 0.18), color=boot)
        Entity(parent=parent, model="cube", position=(0.11, 0.11, 0.04), scale=(0.15, 0.22, 0.18), color=boot)
        Entity(parent=parent, model="cube", position=(0, 0.40, 0), scale=(0.36, 0.38, 0.26), color=cloak)
        Entity(parent=parent, model="cube", position=(0, 0.58, 0), scale=(0.38, 0.08, 0.28), color=scarf)
        Entity(parent=parent, model="sphere", position=(0, 0.78, 0), scale=0.34, color=skin)
        Entity(parent=parent, model=_make_cone(), position=(0, 0.86, -0.02), scale=(0.38, 0.30, 0.38), color=cloak)
        Entity(parent=parent, model="cube", position=(-0.27, 0.46, 0.06), scale=(0.05, 0.40, 0.06), color=color.rgb32(218, 226, 238))
        Entity(parent=parent, model="cube", position=(0.27, 0.46, 0.06), scale=(0.05, 0.40, 0.06), color=color.rgb32(218, 226, 238))
    else:  # ranger
        tunic = color.rgb32(58, 152, 88)
        gold = color.rgb32(236, 202, 88)
        Entity(parent=parent, model="cube", position=(-0.10, 0.12, 0), scale=(0.15, 0.24, 0.18), color=boot)
        Entity(parent=parent, model="cube", position=(0.10, 0.12, 0), scale=(0.15, 0.24, 0.18), color=boot)
        Entity(parent=parent, model="cube", position=(0, 0.42, 0), scale=(0.36, 0.40, 0.26), color=tunic)
        Entity(parent=parent, model="cube", position=(-0.06, 0.58, -0.18), scale=(0.14, 0.44, 0.14), color=color.rgb32(132, 86, 48))
        Entity(parent=parent, model="sphere", position=(0, 0.80, 0), scale=0.35, color=skin)
        Entity(parent=parent, model=_make_cone(), position=(0, 0.90, 0), scale=(0.38, 0.26, 0.38), color=tunic)
        Entity(parent=parent, model="cube", position=(0.28, 0.56, 0.05), scale=(0.06, 0.72, 0.06), color=color.rgb32(158, 108, 58))
        Entity(parent=parent, model="cube", position=(-0.16, 1.02, 0), scale=(0.12, 0.18, 0.04), color=gold)


class TacticalBoardApp:
    """Single Ursina app switching cleanly between 2D Orthographic Overworld and 3D Battle Board."""

    def __init__(self, battle: BattleState | None = None, start_state: str = "OVERWORLD") -> None:
        win_w, win_h = int(1280), int(720)
        self.app = Ursina(title="Untitled RPG", borderless=False, size=(win_w, win_h))
        window.size = (int(win_w), int(win_h))
        window.color = COL_VOID
        window.fps_counter.enabled = False
        window.entity_counter.enabled = False
        window.collider_counter.enabled = False

        # Shared lightweight lighting
        AmbientLight(color=color.rgba32(156, 166, 206, 255))
        sun = DirectionalLight(shadows=False, color=color.rgba32(255, 236, 204, 255))
        sun.look_at(Vec3(1.1, -2.0, 1.3))

        self.overworld_root = Entity(enabled=(start_state == "OVERWORLD"))
        self.battle_root = Entity(enabled=(start_state == "BATTLE"))
        self.overworld_ui = Entity(parent=camera.ui, enabled=(start_state == "OVERWORLD"))
        self.battle_ui = Entity(parent=camera.ui, enabled=(start_state == "BATTLE"))
        self.state = start_state

        # -- 2D Orthographic Overworld state ---------------------------------
        self.world = TileMap.load(MAPS_DIR / "starting_town.json")
        self.ow_px, self.ow_py = float(self.world.spawn[0]), float(self.world.spawn[1])
        self.ow_target: tuple[float, float] | None = None
        self.ow_speed = 5.2
        self.ow_encounter_cooldown = 0.0
        self.ow_monster_pos = (12.0, 11.0)
        self.ow_dummy_pos = (18.0, 11.0)
        self.ow_player_ent: Entity | None = None
        self._build_overworld_2d()

        # -- 3D Floating Battle Board state (pulled-back camera!) ------------
        self.battle = battle or _create_default_battle("monster")
        self.selected_unit_id: str | None = None
        self.selected_target_id: str | None = None
        self.menu_mode = "root"
        self.show_danger_zone = False
        self.has_acted_this_turn = False
        self.selected_skill_idx = 0

        # Full 3D spherical Strategic camera + smooth STRATEGIC_VIEW <-> BATTLE_VIEW tween
        self.default_cam_dist = 24.0
        self.default_cam_pitch = 54.0
        self.cam_yaw = 0.0
        self.cam_pitch = self.default_cam_pitch
        self.cam_dist = self.default_cam_dist
        self.saved_cam_state = (self.cam_yaw, self.cam_pitch, self.cam_dist)
        self.battle_cam_blend = 0.0  # 0.0 = STRATEGIC_VIEW, 1.0 = BATTLE_VIEW
        self.focused_skill_index = 3  # 0..2 left wing, 3 center Basic Attack, 4..6 right wing
        self.locket_blend = 0.0
        # Tier 3: SKILL_POSITION 8-directional aim state
        self.aim_skill = None
        self.aim_dir_idx = 0  # 0=N, 1=NE, 2=E, 3=SE, 4=S, 5=SW, 6=W, 7=NW
        self._skill_pos_ents: list[Entity] = []
        self._orbit_dragging = False
        self._mouse_down_pos: tuple[float, float] | None = None
        self._drag_exceeded = False

        self.tile_entities: dict[tuple[int, int], Entity] = {}
        self.tile_borders: dict[tuple[int, int], list[Entity]] = {}
        self.territory_overlays: list[Entity] = []
        self.unit_entities: dict[str, Entity] = {}
        self.unit_hp_bgs: dict[str, Entity] = {}
        self.unit_hp_fills: dict[str, Entity] = {}
        self.unit_sel_rings: dict[str, Entity] = {}
        self._timeline_cards: list[Entity] = []
        self._party_strip_cards: list[Entity] = []
        self._dock_buttons: list[tuple[str, Button, str]] = []
        self._skill_buttons: list[tuple[int, Button, object]] = []
        self._skill_desc_ents: list[Entity] = []
        self._minimap_dots: list[Entity] = []
        # Orbital camera pivot anchored at the exact center of the 10x10 battle board
        self.cam_pivot = Entity(parent=self.battle_root, position=(0, 0, 0))
        self._right_click_moved = False
        self._build_battle_scene()
        self._build_battle_ui()
        self._refresh_battle_visuals()
        self._apply_scene_camera_mode()

        ctrl = Entity()
        ctrl.update = self._tick
        ctrl.input = self._handle_input

    def _apply_scene_camera_mode(self) -> None:
        """Explicitly reset orthographic/perspective projection, parent & transforms on switch."""
        if self.state == "OVERWORLD":
            scene.fog_density = 0.0
            camera.parent = scene
            camera.orthographic = True
            camera.fov = 16
            p = grid_to_world(self.ow_px, self.ow_py, self.world.width, self.world.height, y=0.0)
            camera.position = (p.x, 20.0, p.z)
            camera.rotation = (90, 0, 0)
        else:
            scene.fog_color = COL_VOID
            scene.fog_density = 0.012
            camera.orthographic = False
            camera.fov = 40
            # Parent camera to exact board center pivot for rock-solid 360 deg orbital rotation
            camera.parent = self.cam_pivot
            camera.position = (0, 0, -self.cam_dist)
            camera.rotation = (0, 0, 0)
            self.cam_pivot.position = (0, 0, 0)
            self.cam_pivot.rotation = (self.cam_pitch, self.cam_yaw, 0)

    # -- Pure Top-Down 2D Overworld (orthographic quads) ---------------------
    def _build_overworld_2d(self) -> None:
        w, h = self.world.width, self.world.height
        for gy in range(h):
            for gx in range(w):
                tile = self.world.grid[gy][gx]
                p = grid_to_world(gx, gy, w, h, y=0.0)
                light_sq = (gx + gy) % 2 == 0

                # Layer 0: base grass / path / water 2D quad
                if tile == "water":
                    base_c = color.rgb32(48, 174, 202) if light_sq else color.rgb32(40, 158, 188)
                elif tile == "path":
                    base_c = color.rgb32(222, 190, 138) if light_sq else color.rgb32(210, 176, 126)
                else:
                    base_c = color.rgb32(88, 180, 82) if light_sq else color.rgb32(80, 168, 76)
                ground = Entity(
                    parent=self.overworld_root,
                    model="quad",
                    rotation_x=90,
                    position=(p.x, 0.0, p.z),
                    scale=1.01,
                    color=base_c,
                    unlit=True,
                    collider="box" if self.world.is_walkable(gx, gy) else None,
                )
                if ground.collider is not None:
                    ground.on_click = lambda x=gx, y=gy: self._on_ow_tile_click(x, y)

                # Layer 1: 2D sprite quads for props & landmarks
                if tile == "flowers":
                    Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x - 0.18, 0.04, p.z + 0.12), scale=0.22, color=color.rgb32(252, 224, 92), unlit=True)
                    Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x + 0.18, 0.04, p.z - 0.14), scale=0.20, color=color.rgb32(246, 146, 188), unlit=True)
                elif tile == "tree":
                    Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x, 0.02, p.z - 0.08), scale=0.86, color=color.rgba32(18, 34, 28, 120), unlit=True)
                    Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x, 0.06, p.z), scale=0.84, color=color.rgb32(36, 114, 68), unlit=True)
                    Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x - 0.06, 0.08, p.z + 0.08), scale=0.58, color=color.rgb32(72, 168, 86), unlit=True)
                elif tile == "wall":
                    Entity(parent=self.overworld_root, model="quad", rotation_x=90, position=(p.x, 0.05, p.z), scale=1.0, color=color.rgb32(226, 212, 184), unlit=True)
                elif tile == "window":
                    Entity(parent=self.overworld_root, model="quad", rotation_x=90, position=(p.x, 0.05, p.z), scale=1.0, color=color.rgb32(226, 212, 184), unlit=True)
                    Entity(parent=self.overworld_root, model="quad", rotation_x=90, position=(p.x, 0.07, p.z), scale=(0.56, 0.48), color=color.rgb32(252, 218, 118), unlit=True)
                elif tile == "door":
                    Entity(parent=self.overworld_root, model="quad", rotation_x=90, position=(p.x, 0.05, p.z), scale=1.0, color=color.rgb32(226, 212, 184), unlit=True)
                    Entity(parent=self.overworld_root, model="quad", rotation_x=90, position=(p.x, 0.07, p.z), scale=(0.54, 0.80), color=color.rgb32(132, 84, 48), unlit=True)
                elif tile == "roof":
                    Entity(parent=self.overworld_root, model="quad", rotation_x=90, position=(p.x, 0.06, p.z), scale=1.02, color=color.rgb32(182, 72, 62), unlit=True)
                elif tile == "dummy":
                    self.ow_dummy_pos = (float(gx), float(gy))
                    dum = Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x, 0.08, p.z), scale=0.68, color=color.rgb32(198, 144, 88), unlit=True, collider="box")
                    Entity(parent=dum, model="circle", position=(0, 0, -0.02), scale=0.45, color=COL_CRIMSON, unlit=True)
                    dum.on_click = lambda: self.enter_battle(mode="dummy")
                elif tile == "monster":
                    self.ow_monster_pos = (float(gx), float(gy))
                    gob = Entity(parent=self.overworld_root, model="circle", rotation_x=90, position=(p.x, 0.08, p.z), scale=0.72, color=color.rgb32(94, 174, 78), unlit=True, collider="box")
                    Entity(parent=gob, model="circle", position=(0, 0, 0.02), scale=1.45, color=color.rgba32(236, 68, 78, 95), unlit=True)
                    gob.on_click = lambda: self.enter_battle(mode="monster")

        # Player 2D marker (crisp layered circle icon with soft shadow)
        sp = grid_to_world(self.ow_px, self.ow_py, w, h, y=0.10)
        self.ow_player_ent = Entity(parent=self.overworld_root, position=sp)
        Entity(parent=self.ow_player_ent, model="circle", rotation_x=90, position=(0, -0.02, -0.06), scale=0.72, color=color.rgba32(14, 22, 34, 140), unlit=True)
        Entity(parent=self.ow_player_ent, model="circle", rotation_x=90, scale=0.68, color=color.rgb32(58, 118, 226), unlit=True)
        Entity(parent=self.ow_player_ent, model="circle", rotation_x=90, position=(0, 0.02, 0.06), scale=0.38, color=color.rgb32(246, 206, 170), unlit=True)

        # Minimal styled 2D Overworld HUD
        _make_panel(self.overworld_ui, (-0.76, 0.43), (0.24, 0.06), bg_color=COL_SLATE_SOFT, border_color=COL_GOLD)
        Text(parent=self.overworld_ui, text="Starting Town", position=(-0.85, 0.442), scale=0.92, color=COL_GOLD)
        for i, (lbl, col_b) in enumerate((("P", COL_CYAN), ("B", COL_GREEN), ("M", COL_GOLD))):
            _make_styled_button(self.overworld_ui, lbl, (0.72 + i * 0.072, 0.43), (0.058, 0.058), bg_color=COL_SLATE_SOFT, border_color=col_b)

    def _on_ow_tile_click(self, gx: int, gy: int) -> None:
        if self.state != "OVERWORLD":
            return
        if self.world.is_walkable(gx, gy):
            self.ow_target = (float(gx), float(gy))

    # -- Scene transitions (2D OVERWORLD <-> 3D BATTLE) ----------------------
    def enter_battle(self, mode: str = "monster") -> None:
        if self.state == "BATTLE":
            return
        self.state = "BATTLE"
        self.ow_target = None
        self.overworld_root.enabled = False
        self.overworld_ui.enabled = False
        self.battle_root.enabled = True
        self.battle_ui.enabled = True

        self.battle = _create_default_battle(mode=mode)
        self.selected_unit_id = None
        self.selected_target_id = None
        self.menu_mode = "root"
        self.has_acted_this_turn = False
        self.cam_yaw = 0.0
        self.cam_pitch = self.default_cam_pitch
        self.cam_dist = self.default_cam_dist
        self._clear_skill_buttons()
        for ent in list(self.unit_entities.values()):
            destroy(ent)
        self.unit_entities.clear()
        self.unit_hp_bgs.clear()
        self.unit_hp_fills.clear()
        self.unit_sel_rings.clear()
        self._build_units()
        self.start_btn.enabled = True
        self.phase_badge.enabled = True
        self.phase_panel.enabled = True
        self.return_btn.enabled = False
        self._refresh_battle_visuals()
        self._apply_scene_camera_mode()

    def exit_battle(self) -> None:
        self.state = "OVERWORLD"
        self.menu_mode = "root"
        self._clear_skill_buttons()
        self.battle_root.enabled = False
        self.battle_ui.enabled = False
        self.overworld_root.enabled = True
        self.overworld_ui.enabled = True
        self.ow_encounter_cooldown = 1.8
        self._apply_scene_camera_mode()

    # -- Dedicated 3D Floating Tactical Battle Board -------------------------
    def _build_battle_scene(self) -> None:
        b = self.battle
        w, h = b.width, b.height

        Entity(parent=self.battle_root, model="cube", position=(0, -0.32, 0), scale=(w + 0.8, 0.36, h + 0.8), color=color.rgb32(68, 114, 72))
        Entity(parent=self.battle_root, model="cube", position=(0, -0.78, 0), scale=(w + 0.6, 0.56, h + 0.6), color=color.rgb32(78, 76, 90))
        Entity(parent=self.battle_root, model="cube", position=(0, -1.36, 0), scale=(w - 0.8, 0.60, h - 0.8), color=color.rgb32(58, 52, 62))
        Entity(parent=self.battle_root, model="cube", position=(0, -1.90, 0), scale=(w - 2.6, 0.50, h - 2.6), color=color.rgb32(42, 38, 48))

        for sx in (-1, 1):
            for sz in (-1, 1):
                px = sx * (w / 2.0 + 0.32)
                pz = sz * (h / 2.0 + 0.32)
                Entity(parent=self.battle_root, model="cube", position=(px, 0.25, pz), scale=(0.40, 0.90, 0.40), color=color.rgb32(126, 118, 102))
                crys_col = COL_CRIMSON if sz > 0 else COL_CYAN
                Entity(parent=self.battle_root, model=_make_cone(), position=(px, 0.85, pz), scale=(0.28, 0.42, 0.28), color=crys_col, unlit=True)

        # 10x10 natural stone checkerboard tiles + Strategy-Phase-only translucent 3-4-3 overlays
        self.territory_overlays.clear()
        for gy in range(h):
            zone = b.tile_zone(gy)
            for gx in range(w):
                light_sq = (gx + gy) % 2 == 0
                # Natural stone/slate board texture stays visible during combat
                tcol = color.rgb32(126, 122, 118) if light_sq else color.rgb32(92, 90, 94)

                micro_y = (((gx * 17 + gy * 31) % 3) - 1) * 0.015
                pos = grid_to_world(gx, gy, w, h, y=micro_y)
                tile = Entity(
                    parent=self.battle_root,
                    model="cube",
                    position=pos,
                    scale=(0.95, 0.24, 0.95),
                    color=tcol,
                    collider="box",
                )
                tile.on_click = lambda x=gx, y=gy: self._on_tile_click(x, y)
                self.tile_entities[(gx, gy)] = tile
                self.tile_borders[(gx, gy)] = _build_tile_border(tile)

                # Translucent territory tint overlay (alpha ~0.28, hidden after Strategy Phase!)
                if zone == "player":
                    ov_col = color.rgba32(62, 148, 242, 76)
                elif zone == "enemy":
                    ov_col = color.rgba32(232, 68, 78, 76)
                else:
                    ov_col = color.rgba32(182, 174, 162, 46)
                ov = Entity(
                    parent=tile,
                    model="quad",
                    rotation_x=90,
                    position=(0, 0.53, 0),
                    scale=(0.98, 0.98, 1.0),
                    color=ov_col,
                    unlit=True,
                )
                self.territory_overlays.append(ov)

    def _build_units(self) -> None:
        b = self.battle
        for c in b.combatants:
            root = Entity(parent=self.battle_root, collider="box")
            root.on_click = lambda uid=c.id: self._on_unit_click(uid)
            Entity(parent=root, model="cube", scale=(0.68, 1.35, 0.68), y=0.68, visible=False)
            sel_ring = Entity(
                parent=root,
                model="circle",
                rotation_x=90,
                y=0.03,
                scale=0.88,
                color=color.rgba32(110, 224, 255, 165),
                unlit=True,
                enabled=False,
            )
            _build_chibi_model(root, c.sheet.class_id, is_player=c.is_player, is_dummy=c.is_dummy)
            hp_bg = Entity(
                parent=root,
                model="quad",
                billboard=True,
                position=(0, 1.38, 0),
                scale=(0.66, 0.08),
                color=color.rgb32(18, 22, 34),
                unlit=True,
            )
            hp_fill = Entity(
                parent=hp_bg,
                model="quad",
                position=(0, 0, -0.01),
                scale=(0.94, 0.68),
                color=COL_GREEN if c.is_player else COL_CRIMSON,
                unlit=True,
            )
            root.position = grid_to_world(c.x, c.y, b.width, b.height, y=0.14)
            self.unit_entities[c.id] = root
            self.unit_hp_bgs[c.id] = hp_bg
            self.unit_hp_fills[c.id] = hp_fill
            self.unit_sel_rings[c.id] = sel_ring

    def _build_battle_ui(self) -> None:
        # Styled Strategy Phase pill (top-left)
        self.phase_panel = _make_panel(self.battle_ui, (-0.72, 0.43), (0.28, 0.056), bg_color=COL_SLATE, border_color=COL_GOLD)
        self.phase_badge = Text(parent=self.battle_ui, text="STRATEGY PHASE", position=(-0.83, 0.442), scale=0.95, color=COL_GOLD)

        # Top-Right "Locket" Role Emblem -> Expanding Circular Tactical Minimap
        self.emblem_ring = Entity(parent=self.battle_ui, model="circle", position=(0.79, 0.36), scale=0.132, color=COL_GOLD, unlit=True)
        self.emblem_img = Entity(parent=self.battle_ui, model="quad", position=(0.79, 0.36, -0.01), scale=0.12, enabled=False)
        self.minimap_root = Entity(parent=self.battle_ui, position=(0.76, 0.33, -0.02), enabled=False)
        Entity(parent=self.minimap_root, model="circle", scale=0.255, color=color.rgba32(16, 22, 38, 224), unlit=True)
        self.minimap_content = Entity(parent=self.minimap_root, position=(0, 0, -0.01))

        # Clean single-line Latest Event Display (bottom-left, no cluttered multi-line log or Danger Zone)
        _make_panel(self.battle_ui, (-0.48, -0.415), (0.76, 0.068), bg_color=COL_SLATE_SOFT, border_color=COL_GOLD_DIM, border_px=0.003)
        self.log_body = Text(parent=self.battle_ui, text="", position=(-0.835, -0.402), scale=0.88, color=color.rgb32(248, 240, 212))

        self.start_btn = _make_styled_button(
            self.battle_ui, "Start Battle", (0.72, -0.40), (0.26, 0.078),
            bg_color=color.rgba32(24, 96, 62, 235), border_color=COL_GREEN,
            highlight_color=color.rgba32(34, 128, 82, 245),
            on_click=self._start_combat,
        )

        self.return_btn = _make_styled_button(
            self.battle_ui, "Return to Town", (0.0, -0.30), (0.26, 0.072),
            bg_color=color.rgba32(24, 96, 62, 235), border_color=COL_GREEN,
            on_click=self.exit_battle,
        )
        self.return_btn.enabled = False

        self.debug_exit_btn = _make_styled_button(
            self.battle_ui, "[DEBUG] Exit to Overworld", (0.0, 0.445), (0.31, 0.046),
            bg_color=color.rgba32(92, 32, 42, 220), border_color=COL_CRIMSON,
            highlight_color=color.rgba32(148, 48, 58, 240),
            on_click=self.exit_battle,
        )

        # Radial Action Arc curving cleanly around bottom-left edge of Top-Right Role Emblem (generous spacing)
        arc_cx, arc_cy, arc_r = 0.80, 0.40, 0.215
        dock_specs = (
            ("fight", "Fight", 166, COL_CRIMSON),
            ("item", "Item", 204, COL_GREEN),
            ("rest", "Rest", 242, COL_CYAN),
            ("run", "Run Away", 280, COL_GOLD),
        )
        for key, label, ang_deg, col_accent in dock_specs:
            rad = math.radians(ang_deg)
            bx = arc_cx + math.cos(rad) * arc_r - 0.035
            by = arc_cy + math.sin(rad) * (arc_r * 0.96)
            btn = Button(
                parent=self.battle_ui,
                text=label,
                position=(bx, by),
                scale=(0.135, 0.044),
                color=color.rgba32(14, 18, 32, 138),
                highlight_color=color.rgba32(34, 42, 66, 210),
                pressed_color=color.rgba32(20, 26, 44, 225),
                text_color=col_accent,
                enabled=False,
            )
            btn.on_click = lambda k=key: self._on_dock_click(k)
            self._dock_buttons.append((key, btn, label))

        self.skill_header = Text(parent=self.battle_ui, text="", position=(0.14, 0.25), scale=0.82, color=COL_GOLD)
        self.cancel_skill_btn = _make_styled_button(
            self.battle_ui, "Back", (0.34, -0.15), (0.14, 0.044),
            bg_color=COL_SLATE_SOFT, border_color=COL_BORDER_SUBTLE,
            on_click=self._cancel_fight_mode,
        )
        self.cancel_skill_btn.enabled = False

    # -- battle actions ------------------------------------------------------
    def _toggle_danger_zone(self) -> None:
        self.show_danger_zone = not self.show_danger_zone
        self._refresh_battle_visuals()

    def _start_combat(self) -> None:
        self.battle.begin_combat()
        # Lock selection strictly to the currently active turn unit once combat begins
        act = self.battle.active_combatant
        self.selected_unit_id = act.id if act.is_player else None
        self.start_btn.enabled = False
        self.phase_badge.enabled = False
        self.phase_panel.enabled = False
        self._refresh_battle_visuals()

    def _cancel_fight_mode(self) -> None:
        self.menu_mode = "root"
        self._clear_skill_buttons()
        self._refresh_battle_visuals()

    def _on_dock_click(self, key: str) -> None:
        if self.state != "BATTLE":
            return
        b = self.battle
        if b.phase != "combat" or b.finished or not b.active_combatant.is_player:
            return
        actor = b.active_combatant
        if key == "fight":
            self.saved_cam_state = (self.cam_yaw, self.cam_pitch, self.cam_dist)
            self.menu_mode = "fight"
            self.focused_skill_index = 3  # Start focused on center Basic Attack
            self._rebuild_skill_wheel(actor)
        elif key == "item":
            b.use_item(actor, "potion")
        elif key == "rest":
            b.rest(actor)
            self._end_player_turn()
        elif key == "run":
            self.exit_battle()
            return
        self._refresh_battle_visuals()

    def _on_unit_click(self, uid: str) -> None:
        if self.state != "BATTLE" or self._drag_exceeded:
            return
        b = self.battle
        unit = next((u for u in b.combatants if u.id == uid and u.is_alive), None)
        if unit is None:
            return
        if b.phase == "placement":
            if unit.is_player:
                self.selected_unit_id = None if self.selected_unit_id == uid else uid
            self._refresh_battle_visuals()
            return
        # Active combat: selection is locked to the active turn unit; clicking enemies targets skills only
        if not unit.is_player and self.menu_mode == "fight":
            self.selected_target_id = unit.id
            self._refresh_battle_visuals()

    def _on_tile_click(self, gx: int, gy: int) -> None:
        if self.state != "BATTLE" or self._drag_exceeded:
            return
        b = self.battle
        if b.phase == "placement":
            if self.selected_unit_id is not None:
                sel = next((u for u in b.player_units if u.id == self.selected_unit_id), None)
                if sel is not None and b.is_valid_deploy_tile(gx, gy):
                    b.place_unit(sel, gx, gy)
                else:
                    self.selected_unit_id = None
            self._refresh_battle_visuals()
            return

        # In SKILL_POSITION, remain in orientation preview state (no attack execution yet)
        if self.menu_mode == "skill_pos":
            return

        if b.finished or not b.active_combatant.is_player or self.menu_mode == "fight":
            return
        actor = b.active_combatant
        occ = b._occupied(gx, gy)
        if occ is not None and not occ.is_player:
            self.selected_target_id = occ.id
            if b.in_range(actor, occ, 1):
                self._execute_attack(actor, None, occ)
        elif b.can_move_to(actor, gx, gy):
            b.move_step(actor, gx - actor.x, gy - actor.y)
        self._refresh_battle_visuals()

    def _execute_attack(self, actor: Combatant, skill, enemy: Combatant | None) -> None:
        if self.has_acted_this_turn:
            return
        b = self.battle
        if skill is None:
            if enemy is not None and b.in_range(actor, enemy, 1):
                b.basic_attack(actor, enemy)
            else:
                b.add_log(f"{actor.name} swung Basic Attack — Miss!")
        else:
            avail = actor.sheet.skill_status(skill, current_sp=actor.sp)
            if avail.gated or not avail.affordable:
                return
            is_sup = skill.base_action in ("Buff", "Heal", "Dash")
            in_rng = True
            if not is_sup and enemy is not None:
                if skill.pattern is not None:
                    in_rng = any((e.x, e.y) in b.skill_target_tiles(actor, skill, enemy) for e in b.enemy_units)
                else:
                    in_rng = b.in_range(actor, enemy, b.skill_range(skill))
            if not in_rng:
                actor.spend_sp(skill.sp_cost)
                b.add_log(f"{actor.name} cast {skill.name} — Miss!")
            elif enemy is not None:
                b.use_skill(actor, skill, enemy)
        self.has_acted_this_turn = True
        self._end_player_turn()

    def _end_player_turn(self) -> None:
        self.menu_mode = "root"
        self.has_acted_this_turn = False
        self._clear_skill_buttons()
        self.battle.end_turn()
        while not self.battle.finished and not self.battle.active_combatant.is_player:
            if FREEZE_ENEMY_AI:
                enemy_u = self.battle.active_combatant
                enemy_u.moves_left = 0
                self.battle.add_log(f"{enemy_u.name} holds position (frozen).")
                self.battle.end_turn()
            else:
                self.battle.run_enemy_turn()
        act = self.battle.active_combatant
        self.selected_unit_id = act.id if (not self.battle.finished and act.is_player) else None
        self._refresh_battle_visuals()

    def _clear_skill_buttons(self) -> None:
        for _, btn, _ in self._skill_buttons:
            destroy(btn)
        self._skill_buttons.clear()
        for ent in self._skill_desc_ents:
            destroy(ent)
        self._skill_desc_ents.clear()
        for ent in self._skill_pos_ents:
            destroy(ent)
        self._skill_pos_ents.clear()
        self.skill_header.text = ""
        self.cancel_skill_btn.enabled = False

    def _enter_skill_position(self, actor: Combatant, skill) -> None:
        """Transition from BATTLE_VIEW into Tier 3: SKILL_POSITION 8-way aim preview (all 7 slots allowed)."""
        self.aim_skill = skill
        self.menu_mode = "skill_pos"
        # Initialize aim direction toward the nearest enemy
        enemy = self._current_target(actor)
        if enemy is not None:
            dx = enemy.x - actor.x
            dz = actor.y - enemy.y  # +Z is North (decreasing gy)
            if dx != 0 or dz != 0:
                deg = (math.degrees(math.atan2(dx, dz))) % 360.0
                self.aim_dir_idx = int(round(deg / 45.0)) % 8
        self._rebuild_skill_pos_hud(actor)
        self._refresh_battle_visuals()

    def _cancel_skill_position(self) -> None:
        """Return cleanly from SKILL_POSITION back to BATTLE_VIEW Orbital Wheel (no AP spent)."""
        self.aim_skill = None
        self.menu_mode = "fight"
        self._rebuild_skill_wheel(self.battle.active_combatant)
        self._refresh_battle_visuals()

    @staticmethod
    def _compass_name(dir_idx: int) -> str:
        return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[dir_idx % 8]

    def _skill_relative_offsets(self, skill) -> list[tuple[int, int]]:
        """Relative `(right, forward)` offsets assuming North-facing origin."""
        if skill is None:
            return [(0, 1)]
        if skill.base_action in ("Buff", "Heal", "Dash"):
            return [(0, 0)]
        pat = (skill.pattern or "").lower()
        if pat == "horizontal_slash":
            return [(-1, 1), (0, 1), (1, 1)]
        if pat == "vertical_slash":
            return [(0, 1), (0, 2)]
        if skill.base_action == "Projectile":
            rng = max(1, self.battle.skill_range(skill))
            return [(0, d) for d in range(1, rng + 1)]
        if skill.base_action == "Area Burst":
            return [(-1, 1), (0, 1), (1, 1), (-1, 2), (0, 2), (1, 2)]
        return [(0, 1)]

    def _aimed_board_tiles(self, actor: Combatant, skill, dir_idx: int) -> list[tuple[int, int]]:
        """Rotate relative skill shape offsets to match the 8-way compass facing."""
        # Basis vectors in grid space (gx right, gy down -> North is (0, -1))
        fwd_table = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
        fx, fy = fwd_table[dir_idx % 8]
        # Right perpendicular vector
        rx, ry = -fy, fx
        out: list[tuple[int, int]] = []
        seen: set[tuple[int, int]] = set()
        for lx, lf in self._skill_relative_offsets(skill):
            tx = actor.x + rx * lx + fx * lf
            ty = actor.y + ry * lx + fy * lf
            if self.battle.in_bounds(tx, ty) and (tx, ty) not in seen:
                seen.add((tx, ty))
                out.append((tx, ty))
        return out

    def _rebuild_skill_pos_hud(self, actor: Combatant) -> None:
        """Minimalist Skill Lock banner & bottom prompt bar for SKILL_POSITION (orientation preview only)."""
        self._clear_skill_buttons()
        sk = self.aim_skill
        name = sk.name if sk is not None else "Base Attack"
        d_str = self._compass_name(self.aim_dir_idx)

        obsidian = color.rgba32(14, 18, 28, 232)
        banner = _make_panel(self.battle_ui, (0.0, 0.36), (0.46, 0.056), bg_color=obsidian, border_color=COL_GOLD, border_px=0.003)
        bt = Text(parent=self.battle_ui, text=f"{name}   |   Aim: {d_str}", position=(-0.175, 0.372, -0.04), scale=0.72, color=COL_GOLD)
        prompt_bar = _make_panel(self.battle_ui, (0.0, -0.44), (0.74, 0.038), bg_color=obsidian, border_color=COL_GOLD_DIM, border_px=0.002)
        prompt_txt = Text(
            parent=self.battle_ui,
            text="[Mouse / Q-E] Rotate Aim   |   [Enter] Execute   |   [Right-Click / Esc] Back to Skills",
            position=(-0.315, -0.430, -0.04),
            scale=0.56,
            color=color.rgb32(238, 232, 212),
        )
        self._skill_pos_ents.extend([banner, bt, prompt_bar, prompt_txt])

    def _execute_aimed_attack(self, actor: Combatant) -> None:
        """Execute the selected SKILL_POSITION skill/attack against enemies in the aimed crimson tiles."""
        if self.has_acted_this_turn:
            return
        b = self.battle
        sk = self.aim_skill
        if sk is not None:
            avail = actor.sheet.skill_status(sk, current_sp=actor.sp)
            if avail.gated or not avail.affordable:
                b.add_log(f"Not enough AP for {sk.name} ({sk.sp_cost} AP needed).")
                self._refresh_battle_visuals()
                return

        aimed = set(self._aimed_board_tiles(actor, sk, self.aim_dir_idx))
        hit_enemies = [e for e in b.enemy_units if e.is_alive and (e.x, e.y) in aimed]
        self.aim_skill = None

        if sk is None:
            if hit_enemies:
                b.basic_attack(actor, hit_enemies[0])
            else:
                b.add_log(f"{actor.name} swung Base Attack ({self._compass_name(self.aim_dir_idx)}) — Miss!")
        elif sk.base_action in ("Buff", "Heal", "Dash"):
            b.use_skill(actor, sk, hit_enemies[0] if hit_enemies else actor)
        else:
            if hit_enemies:
                b.attack_events.clear()
                actor.spend_sp(sk.sp_cost)
                base_power = b._skill_base_power(actor, sk)
                total_dmg = 0
                crit_any = False
                ev_targets = []
                for tgt in hit_enemies:
                    raw, is_crit = b._compute_skill_raw(actor, sk, tgt, base_power)
                    dmg = int(b._apply_damage(actor, tgt, raw))
                    total_dmg += dmg
                    crit_any = crit_any or is_crit
                    ev_targets.append((tgt.id, tgt.x, tgt.y, dmg, is_crit))
                    if not tgt.is_alive:
                        b.add_log(f"{tgt.name} defeated!")
                b.attack_events.append({
                    "attacker_id": actor.id,
                    "targets": ev_targets,
                    "banner": f"{actor.name} uses {sk.name}!",
                    "style": "ranged" if sk.base_action == "Projectile" else "melee",
                    "affinity": sk.affinity,
                })
                names = ", ".join(e.name for e in hit_enemies)
                crit_tag = " CRIT!" if crit_any else ""
                b.add_log(f"{actor.name} hit {names} with {sk.name} for {total_dmg}!{crit_tag}")
                b._award_xp(actor, 15)
                b._check_battle_end()
            else:
                actor.spend_sp(sk.sp_cost)
                b.add_log(f"{actor.name} cast {sk.name} ({self._compass_name(self.aim_dir_idx)}) — Miss!")

        self.has_acted_this_turn = True
        self._end_player_turn()

    def _focused_skill_obj(self, actor: Combatant):
        """Return currently focused SkillEntry (or None if center Basic Attack node 3 is focused)."""
        skills = actor.sheet.skills[:6]
        if self.focused_skill_index == 3:
            return None
        slot = self.focused_skill_index if self.focused_skill_index < 3 else self.focused_skill_index - 1
        return skills[slot] if 0 <= slot < len(skills) else None

    def _active_vision_radius(self, actor: Combatant) -> float:
        """Elevation-based Line-of-Sight radius: base 7 tiles on flat ground, 9-10+ on elevated terrain."""
        elev = self.battle.elevation_at(actor.x, actor.y)
        return max(7.0, min(12.0, 7.0 + elev * 2.5))

    def _rebuild_skill_wheel(self, actor: Combatant) -> None:
        """Build finalized Orbital Radial Skill Wheel: center BASE ATK + 6 spoke-linked orbital nodes."""
        self._clear_skill_buttons()
        self.skill_header.text = f"{actor.name}  •  AP {actor.sp}/{MAX_SP}"
        self.skill_header.position = (0.04, 0.29, -0.04)
        self.cancel_skill_btn.enabled = True
        self.cancel_skill_btn.position = (0.14, -0.22)
        enemy = self._current_target(actor)
        skills = actor.sheet.skills[:6]

        hub_cx, hub_cy = 0.14, 0.06
        orbit_r = 0.158
        obsidian = color.rgba32(14, 18, 28, 232)
        obsidian_foc = color.rgba32(36, 44, 68, 244)
        obsidian_dim = color.rgba32(16, 18, 26, 200)

        # Concentric ring accent behind the hub
        ring_bg = Entity(parent=self.battle_ui, model="circle", position=(hub_cx, hub_cy, 0.01), scale=orbit_r * 2.04, color=color.rgba32(236, 196, 98, 28), unlit=True)
        ring_inner = Entity(parent=self.battle_ui, model="circle", position=(hub_cx, hub_cy, 0.008), scale=orbit_r * 1.98, color=color.rgba32(14, 18, 30, 140), unlit=True)
        self._skill_desc_ents.extend([ring_bg, ring_inner])

        # 6 orbital angles: 3 left arc (0,1,2) + 3 right arc (4,5,6)
        node_specs = [
            (0, 140, -1), (1, 180, -1), (2, 220, -1),
            (4, 40, 1),   (5, 0, 1),    (6, -40, 1),
        ]
        for node_idx, deg, side in node_specs:
            rad = math.radians(deg)
            nx = hub_cx + math.cos(rad) * orbit_r
            ny = hub_cy + math.sin(rad) * (orbit_r * 0.92)

            # Thin gold radial spoke connecting center hub to orbital node
            spoke_len = orbit_r * 0.88
            sx = hub_cx + math.cos(rad) * (spoke_len * 0.52)
            sy = hub_cy + math.sin(rad) * (spoke_len * 0.52 * 0.92)
            spoke = Entity(
                parent=self.battle_ui, model="quad",
                position=(sx, sy, 0.005),
                scale=(spoke_len, 0.0035),
                rotation_z=-deg,
                color=color.rgba32(236, 196, 98, 125) if node_idx != self.focused_skill_index else COL_GOLD,
                unlit=True,
            )
            self._skill_desc_ents.append(spoke)

            slot = node_idx if node_idx < 3 else node_idx - 1
            sk = skills[slot] if slot < len(skills) else None
            is_foc = (node_idx == self.focused_skill_index)
            affordable = False
            if sk is not None:
                avail = actor.sheet.skill_status(sk, current_sp=actor.sp)
                affordable = (not avail.gated) and avail.affordable

            bd_col = COL_GOLD if is_foc else (COL_CYAN if affordable else color.rgb32(96, 102, 118))
            node_bg = color.rgba32(58, 48, 22, 240) if is_foc else (obsidian if affordable else obsidian_dim)
            btn = Button(
                parent=self.battle_ui,
                model="circle",
                text="",
                position=(nx, ny, -0.01),
                scale=0.062 if is_foc else 0.052,
                color=node_bg,
                highlight_color=obsidian_foc,
                on_click=(lambda s=sk: self._enter_skill_position(actor, s)) if sk is not None else None,
            )
            Entity(parent=btn, model="circle", position=(0, 0, 0.02), scale=1.12, color=bd_col, unlit=True)
            self._skill_buttons.append((node_idx, btn, sk))

            if sk is None:
                continue

            # Compact icon letter inside circular node (z = -0.03)
            ic_txt = Text(parent=self.battle_ui, text=sk.name[:1].upper(), position=(nx - 0.008, ny + 0.010, -0.03), scale=0.66, color=COL_GOLD if is_foc else color.white)
            self._skill_desc_ents.append(ic_txt)

            # Pill tab anchored outward (left wing expands left, right wing expands right; full name + "AP")
            pill_w = 0.255 if is_foc else 0.228
            pill_h = 0.102 if is_foc else 0.044
            px = nx + side * (pill_w * 0.5 + 0.036)
            py = ny
            pill = _make_panel(self.battle_ui, (px, py), (pill_w, pill_h), bg_color=obsidian_foc if is_foc else obsidian, border_color=bd_col, border_px=0.003)
            self._skill_desc_ents.append(pill)

            lp = px - pill_w * 0.5 + 0.012
            if is_foc:
                rng = self.battle.skill_range(sk)
                ap_lbl = f"{sk.sp_cost} AP" + ("" if affordable else " (LOW)")
                t1 = Text(parent=self.battle_ui, text=f"{sk.name}  •  {ap_lbl}", position=(lp, py + pill_h * 0.5 - 0.014, -0.04), scale=0.60, color=COL_GOLD if affordable else COL_CRIMSON)
                t2 = Text(parent=self.battle_ui, text=f"{sk.base_action}  |  Rng {rng}", position=(lp, py + pill_h * 0.5 - 0.036, -0.04), scale=0.52, color=COL_CYAN)
                t3 = Text(parent=self.battle_ui, text=sk.description, position=(lp, py + pill_h * 0.5 - 0.056, -0.04), scale=0.48, color=color.light_gray)
                t3.wordwrap = 34
                self._skill_desc_ents.extend([t1, t2, t3])
            else:
                t1 = Text(parent=self.battle_ui, text=f"{sk.name} • {sk.sp_cost} AP", position=(lp, py + 0.009, -0.04), scale=0.54, color=color.white if affordable else color.light_gray)
                self._skill_desc_ents.append(t1)

        # Glowing central circular "BASE ATK" hub
        center_foc = (self.focused_skill_index == 3)
        c_btn = Button(
            parent=self.battle_ui,
            model="circle",
            text="BASE\nATK",
            position=(hub_cx, hub_cy, -0.02),
            scale=0.118 if center_foc else 0.102,
            color=color.rgba32(132, 32, 42, 240) if center_foc else color.rgba32(62, 20, 28, 232),
            highlight_color=color.rgba32(158, 42, 52, 245),
            text_color=color.white,
        )
        Entity(parent=c_btn, model="circle", position=(0, 0, 0.02), scale=1.10, color=COL_GOLD if center_foc else COL_GOLD_DIM, unlit=True)
        c_btn.on_click = lambda: self._enter_skill_position(actor, None)
        self._skill_buttons.append((3, c_btn, None))

        # Sleek bottom-center micro prompt bar lowered to y = -0.44
        prompt_bar = _make_panel(self.battle_ui, (0.0, -0.44), (0.56, 0.038), bg_color=obsidian, border_color=COL_GOLD_DIM, border_px=0.002)
        prompt_txt = Text(
            parent=self.battle_ui,
            text="[L-Click] Confirm   |   [Q / E] Rotate Aim   |   [Esc] Back",
            position=(-0.235, -0.430, -0.04),
            scale=0.58,
            color=color.rgb32(238, 232, 212),
        )
        self._skill_desc_ents.extend([prompt_bar, prompt_txt])

    def _current_target(self, actor: Combatant) -> Combatant | None:
        enemies = self.battle.enemy_units
        if not enemies:
            return None
        if self.selected_target_id:
            for e in enemies:
                if e.id == self.selected_target_id:
                    return e
        return self.battle.nearest_opponent(actor)

    def _filtered_logs(self) -> list[str]:
        skip = (" moved to (", " swapped with ", " stepped to ")
        return [m for m in self.battle.log if not any(s in m for s in skip)]

    def _compute_danger_tiles(self) -> set[tuple[int, int]]:
        b = self.battle
        tiles: set[tuple[int, int]] = set()
        for e in b.enemy_units:
            if e.is_dummy:
                continue
            max_r = max((b.skill_range(sk) for sk in e.sheet.skills if sk.base_action not in ("Buff", "Heal", "Dash")), default=1)
            for gy in range(max(0, e.y - max_r), min(b.height, e.y + max_r + 1)):
                for gx in range(max(0, e.x - max_r), min(b.width, e.x + max_r + 1)):
                    if 0 < abs(gx - e.x) + abs(gy - e.y) <= max_r:
                        tiles.add((gx, gy))
        return tiles

    def _build_silhouette_card(self, u: Combatant, pos: tuple[float, float], is_active: bool) -> Entity:
        """Build a framed 2D class-silhouette portrait card for the vertical Turn-Order Timeline."""
        bd_col = COL_GOLD if is_active else (COL_CYAN if u.is_player else COL_CRIMSON)
        bg_col = color.rgba32(62, 48, 22, 232) if is_active else (color.rgba32(20, 44, 78, 220) if u.is_player else color.rgba32(74, 24, 34, 220))
        sil_col = color.rgb32(255, 244, 204) if is_active else (color.rgb32(182, 222, 255) if u.is_player else color.rgb32(255, 192, 192))
        size = 0.082 if is_active else 0.072
        card = _make_panel(self.battle_ui, pos, (size, size), bg_color=bg_col, border_color=bd_col, border_px=0.0045 if is_active else 0.003)

        # Head + torso silhouette
        Entity(parent=card, model="circle", position=(0, 0.14, -0.02), scale=0.30, color=sil_col, unlit=True)
        Entity(parent=card, model="quad", position=(0, -0.18, -0.02), scale=(0.46, 0.36), color=sil_col, unlit=True)

        # Class-specific silhouette accent
        cid = u.sheet.class_id
        if cid == "mage":
            Entity(parent=card, model="quad", position=(0, 0.34, -0.03), scale=(0.50, 0.09), color=sil_col, unlit=True)
            Entity(parent=card, model="quad", position=(0, 0.44, -0.03), scale=(0.24, 0.18), color=sil_col, unlit=True)
        elif cid == "warrior":
            Entity(parent=card, model="quad", position=(0.30, 0.05, -0.03), scale=(0.10, 0.62), color=sil_col, unlit=True)
        elif cid in ("rogue", "assassin"):
            Entity(parent=card, model="quad", position=(0, 0.32, -0.03), scale=(0.34, 0.16), color=sil_col, unlit=True)
        elif cid == "ranger":
            Entity(parent=card, model="quad", position=(0.28, 0.06, -0.03), scale=(0.08, 0.56), color=sil_col, unlit=True)
            Entity(parent=card, model="quad", position=(0.20, 0.06, -0.03), scale=(0.24, 0.06), color=sil_col, unlit=True)
        elif not u.is_player:
            Entity(parent=card, model="quad", position=(-0.24, 0.16, -0.03), scale=(0.18, 0.10), color=sil_col, unlit=True)
            Entity(parent=card, model="quad", position=(0.24, 0.16, -0.03), scale=(0.18, 0.10), color=sil_col, unlit=True)
        return card

    def _refresh_battle_visuals(self) -> None:
        b = self.battle
        # Show 3-4-3 territory overlays ONLY during Strategy Phase
        show_zones = (b.phase == "placement")
        for ov in self.territory_overlays:
            ov.enabled = show_zones

        # In active combat, strictly lock selection ring & emblem to the active turn unit
        locked_id = (
            self.selected_unit_id
            if b.phase == "placement"
            else (b.active_combatant.id if (not b.finished and b.active_combatant.is_player) else None)
        )
        # Elevation-based FOV visibility in BATTLE_VIEW / SKILL_POSITION (full board revealed in STRATEGIC_VIEW)
        in_bv = (self.menu_mode in ("fight", "skill_pos") and b.phase == "combat")
        act_u = b.active_combatant
        vis_r = self._active_vision_radius(act_u) if in_bv else 999.0

        # Dim tiles beyond active character's vision radius during BATTLE_VIEW
        for (gx, gy), t_ent in self.tile_entities.items():
            light_sq = (gx + gy) % 2 == 0
            base_c = color.rgb32(126, 122, 118) if light_sq else color.rgb32(92, 90, 94)
            if in_bv and math.hypot(gx - act_u.x, gy - act_u.y) > vis_r:
                t_ent.color = color.rgb32(34, 38, 52)
            else:
                t_ent.color = base_c

        for c in b.combatants:
            ent = self.unit_entities.get(c.id)
            if ent is None:
                continue
            in_sight = (not in_bv) or c.is_player or (math.hypot(c.x - act_u.x, c.y - act_u.y) <= vis_r)
            ent.enabled = c.is_alive and in_sight
            if not c.is_alive:
                continue
            target_pos = grid_to_world(c.x, c.y, b.width, b.height, y=0.14)
            ent.animate_position(target_pos, duration=0.20, curve=curve.out_cubic)
            hp_bg = self.unit_hp_bgs[c.id]
            # Hide floating 3D overhead HP bars during close-up Battle View so they never block top HUD
            hp_bg.enabled = (self.menu_mode != "fight")
            hp_fill = self.unit_hp_fills[c.id]
            ratio = max(0.02, min(1.0, c.hp_ratio))
            hp_fill.scale_x = 0.94 * ratio
            hp_fill.x = -0.47 * (1.0 - ratio)
            self.unit_sel_rings[c.id].enabled = (c.id == locked_id)

        reachable = (
            set(b.reachable_adjacent_tiles(b.active_combatant))
            if (b.phase == "combat" and not b.finished and b.active_combatant.is_player and self.menu_mode == "root")
            else set()
        )
        danger = self._compute_danger_tiles() if self.show_danger_zone else set()
        skill_prev: set[tuple[int, int]] = set()
        if b.phase == "combat" and self.menu_mode == "skill_pos" and b.active_combatant.is_player:
            skill_prev = set(self._aimed_board_tiles(b.active_combatant, self.aim_skill, self.aim_dir_idx))
        elif b.phase == "combat" and self.menu_mode == "fight" and b.active_combatant.is_player:
            act_f = b.active_combatant
            tgt = self._current_target(act_f)
            dir_idx = self.aim_dir_idx
            if tgt is not None and (tgt.x != act_f.x or tgt.y != act_f.y):
                deg = math.degrees(math.atan2(tgt.x - act_f.x, act_f.y - tgt.y)) % 360.0
                dir_idx = int(round(deg / 45.0)) % 8
            foc_sk = self._focused_skill_obj(act_f)
            skill_prev = set(self._aimed_board_tiles(act_f, foc_sk, dir_idx))

        crimson_hit = color.rgb32(255, 52, 66)
        for pos, edges in self.tile_borders.items():
            if pos in skill_prev:
                col_e, on = crimson_hit, True
            elif pos in reachable:
                col_e, on = COL_CYAN, True
            elif pos in danger:
                col_e, on = COL_CRIMSON, True
            else:
                col_e, on = COL_CYAN, False
            for edge in edges:
                edge.enabled = on
                edge.color = col_e

        # Single-line Latest Event Headline Banner (replaces multi-line scrolling log)
        ev_list = self._filtered_logs()
        self.log_body.text = ev_list[-1] if ev_list else ""
        self.return_btn.enabled = b.finished

        # Rebuild circular Tactical Minimap contents during BATTLE_VIEW & SKILL_POSITION
        for ent in self._minimap_dots:
            destroy(ent)
        self._minimap_dots.clear()
        if self.menu_mode in ("fight", "skill_pos") and b.phase == "combat":
            self.minimap_root.enabled = True
            self.minimap_root.position = (0.76, 0.33, -0.02)
            self.minimap_content.position = (0, 0, -0.02)
            act = b.active_combatant
            vis_r = self._active_vision_radius(act)
            # Center radar grid strictly on the active character's gold dot at (0, 0)
            step = 0.095 / max(6.0, vis_r)
            for gy in range(b.height):
                for gx in range(b.width):
                    if math.hypot(gx - act.x, gy - act.y) > vis_r:
                        continue
                    dx = (gx - act.x) * step
                    dz = (act.y - gy) * step
                    if math.hypot(dx, dz) > 0.112:
                        continue
                    tcol = (
                        color.rgba32(255, 52, 66, 232) if (gx, gy) in skill_prev
                        else color.rgba32(68, 84, 114, 135)
                    )
                    self._minimap_dots.append(Entity(parent=self.minimap_content, model="quad", position=(dx, dz, 0), scale=step * 0.88, color=tcol, unlit=True))
            # Active character gold dot dead-center (0, 0)
            self._minimap_dots.append(Entity(parent=self.minimap_content, model="circle", position=(0, 0, -0.04), scale=0.022, color=COL_GOLD, unlit=True))
            # Plot visible allies (cyan) and ALL enemies within vision radius (bright foreground red)
            for u in b.combatants:
                if not u.is_alive or u is act:
                    continue
                if not u.is_player and math.hypot(u.x - act.x, u.y - act.y) > vis_r:
                    continue
                dx = (u.x - act.x) * step
                dz = (act.y - u.y) * step
                dist = math.hypot(dx, dz)
                if dist > 0.106:
                    dx, dz = (dx / dist) * 0.106, (dz / dist) * 0.106
                dc = COL_CYAN if u.is_player else color.rgb32(255, 58, 68)
                dz_layer = -0.035 if u.is_player else -0.05
                self._minimap_dots.append(Entity(parent=self.minimap_content, model="circle", position=(dx, dz, dz_layer), scale=0.019, color=dc, unlit=True))
        else:
            self.minimap_root.enabled = False

        # Elevated Full-Body Active Card + Build Snapshot during BATTLE_VIEW
        for card in self._party_strip_cards:
            destroy(card)
        self._party_strip_cards.clear()
        if b.phase == "combat":
            allies = [u for u in b.combatants if u.is_player][:4]
            weapons = {"mage": "Arcane Staff", "warrior": "Broadsword", "rogue": "Twin Daggers", "ranger": "Longbow"}
            for idx, u in enumerate(allies):
                is_act = (not b.finished and u is b.active_combatant)
                elevated = is_act and self.menu_mode == "fight"
                cx = 0.21 + idx * 0.198
                cw = 0.184
                ch = 0.225 if elevated else 0.135
                cy = -0.345 if elevated else -0.39
                bd_col = COL_GOLD if is_act else (COL_BORDER_SUBTLE if u.is_alive else COL_CRIMSON)
                bg_col = color.rgba32(52, 42, 22, 238) if is_act else COL_SLATE_SOFT
                card = _make_panel(self.battle_ui, (cx, cy), (cw, ch), bg_color=bg_col, border_color=bd_col, border_px=0.0045 if is_act else 0.0025)
                self._party_strip_cards.append(card)

                sil_c = COL_GOLD if is_act else color.rgb32(184, 220, 255)
                cid = u.sheet.class_id
                sy = 0.18 if elevated else 0.12
                Entity(parent=card, model="circle", position=(-0.30, sy, -0.02), scale=(0.18, 0.20 if elevated else 0.26), color=sil_c, unlit=True)
                Entity(parent=card, model="quad", position=(-0.30, sy - (0.20 if elevated else 0.22), -0.02), scale=(0.24, 0.28 if elevated else 0.24), color=sil_c, unlit=True)
                if cid == "mage":
                    Entity(parent=card, model="quad", position=(-0.30, sy + 0.14, -0.03), scale=(0.30, 0.06), color=sil_c, unlit=True)
                elif cid == "warrior":
                    Entity(parent=card, model="quad", position=(-0.14, sy - 0.08, -0.03), scale=(0.06, 0.42), color=sil_c, unlit=True)
                elif cid == "ranger":
                    Entity(parent=card, model="quad", position=(-0.15, sy - 0.06, -0.03), scale=(0.05, 0.36), color=sil_c, unlit=True)

                status_tag = "DOWN" if not u.is_alive else ("GUARD" if u.guarding else "READY")
                st_col = COL_CRIMSON if not u.is_alive else (COL_CYAN if u.guarding else COL_GREEN)
                tx = cx - 0.015
                top_y = cy + (0.086 if elevated else 0.046)
                self._party_strip_cards.append(Text(parent=self.battle_ui, text=u.name, position=(tx, top_y, -0.03), scale=0.82, color=color.white))
                self._party_strip_cards.append(Text(parent=self.battle_ui, text=f"AP: {u.sp}/{MAX_SP}", position=(tx, top_y - 0.032, -0.03), scale=0.68, color=COL_GOLD))
                self._party_strip_cards.append(Text(parent=self.battle_ui, text=status_tag, position=(tx, top_y - 0.062, -0.03), scale=0.64, color=st_col))
                if elevated:
                    wpn = weapons.get(cid, "Relic")
                    aff = (u.sheet.primary_affinity or "Focus").title()
                    self._party_strip_cards.append(Text(parent=self.battle_ui, text=f"Gear: {wpn}", position=(tx, cy - 0.022, -0.04), scale=0.56, color=color.white))
                    self._party_strip_cards.append(Text(parent=self.battle_ui, text=f"Rune: {aff}", position=(tx, cy - 0.054, -0.04), scale=0.56, color=COL_CYAN))

                hp_bg = Entity(parent=card, model="quad", position=(0, -0.37, -0.02), scale=(0.86, 0.12 if not elevated else 0.08), color=color.rgb32(16, 20, 32), unlit=True)
                ratio = max(0.02, min(1.0, u.hp_ratio)) if u.is_alive else 0.0
                if ratio > 0:
                    hp_col = COL_GREEN if ratio > 0.5 else (COL_GOLD if ratio > 0.25 else COL_CRIMSON)
                    Entity(parent=hp_bg, model="quad", position=(-0.47 * (1.0 - ratio), 0, -0.01), scale=(0.94 * ratio, 0.68), color=hp_col, unlit=True)

        emblem_unit = (
            next((u for u in b.player_units if u.id == self.selected_unit_id), None)
            if b.phase == "placement"
            else (next((u for u in b.player_units if u.id == self.selected_unit_id), None) or b.active_combatant)
        )
        cid = emblem_unit.sheet.class_id if (emblem_unit is not None and emblem_unit.is_player) else None
        emblem_path = DATA_DIR / "emblems" / f"{cid}.png" if cid else None
        if emblem_path and emblem_path.exists() and self.menu_mode not in ("fight", "skill_pos"):
            self.emblem_ring.color = CLASS_EMBLEM_TINTS.get(cid, COL_GOLD)
            self.emblem_img.texture = str(emblem_path)
            self.emblem_img.enabled = True
            self.emblem_ring.enabled = True
        else:
            self.emblem_img.enabled = False
            self.emblem_ring.enabled = (self.menu_mode not in ("fight", "skill_pos"))
            self.emblem_ring.color = color.rgb32(62, 72, 92)

        show_dock = (b.phase == "combat" and not b.finished and b.active_combatant.is_player and self.menu_mode == "root")
        for _, btn, _ in self._dock_buttons:
            btn.enabled = show_dock

        # Vertical Top-Left Turn-Order Timeline with 2D class silhouette cards
        for card in self._timeline_cards:
            destroy(card)
        self._timeline_cards.clear()
        if b.phase == "combat" and b.turn_order:
            n = len(b.turn_order)
            shown = 0
            for off in range(n):
                u = b.turn_order[(b.turn_index + off) % n]
                if not u.is_alive:
                    continue
                is_act = (shown == 0)
                cy = 0.40 - shown * 0.096
                card = self._build_silhouette_card(u, (-0.82, cy), is_active=is_act)
                self._timeline_cards.append(card)
                shown += 1
                if shown >= 6:
                    break

    # -- shared input & frame update -----------------------------------------
    def _handle_input(self, key: str) -> None:
        if self.state != "BATTLE":
            return
        if key == "scroll up":
            self.cam_dist = max(14.0, self.cam_dist - 1.5)
        elif key == "scroll down":
            self.cam_dist = min(32.0, self.cam_dist + 1.5)
        elif key in ("right mouse down", "middle mouse down"):
            self._orbit_dragging = True
            self._mouse_down_pos = (mouse.x, mouse.y)
            self._drag_exceeded = False
            self._right_click_moved = False
        elif key in ("right mouse up", "middle mouse up"):
            # Quick right-click (no drag) steps back: SKILL_POSITION -> BATTLE_VIEW -> STRATEGIC_VIEW
            if key == "right mouse up" and not self._right_click_moved:
                if self.menu_mode == "skill_pos":
                    self._cancel_skill_position()
                elif self.menu_mode == "fight":
                    self._cancel_fight_mode()
                elif self.battle.phase == "placement":
                    self.selected_unit_id = None
                    self._refresh_battle_visuals()
            self._orbit_dragging = False
        elif key == "left mouse down":
            self._mouse_down_pos = (mouse.x, mouse.y)
            self._drag_exceeded = False
        elif key == "left mouse up":
            if not self._drag_exceeded and mouse.hovered_entity is None and self.battle.phase == "placement" and self.selected_unit_id is not None:
                self.selected_unit_id = None
                self._refresh_battle_visuals()
            self._orbit_dragging = False
        elif key in ("escape", "gamepad b"):
            if self.menu_mode == "skill_pos":
                self._cancel_skill_position()
            elif self.menu_mode == "fight":
                self._cancel_fight_mode()
        elif self.menu_mode == "skill_pos" and self.battle.active_combatant.is_player:
            # 8-directional aim stepping with Q/E or Left/Right arrow keys
            if key in ("q", "left arrow", "gamepad dpad left"):
                self.aim_dir_idx = (self.aim_dir_idx - 1) % 8
                self._rebuild_skill_pos_hud(self.battle.active_combatant)
                self._refresh_battle_visuals()
            elif key in ("e", "right arrow", "gamepad dpad right"):
                self.aim_dir_idx = (self.aim_dir_idx + 1) % 8
                self._rebuild_skill_pos_hud(self.battle.active_combatant)
                self._refresh_battle_visuals()
            elif key in ("enter", "space", "gamepad a"):
                self._execute_aimed_attack(self.battle.active_combatant)
        elif self.menu_mode == "fight" and self.battle.active_combatant.is_player:
            # Unified keyboard / controller navigation over the 7-node Split-Wing Skill Wheel
            if key in ("left arrow", "a", "gamepad dpad left"):
                self.focused_skill_index = (self.focused_skill_index - 1) % 7
                self._rebuild_skill_wheel(self.battle.active_combatant)
                self._refresh_battle_visuals()
            elif key in ("right arrow", "d", "gamepad dpad right"):
                self.focused_skill_index = (self.focused_skill_index + 1) % 7
                self._rebuild_skill_wheel(self.battle.active_combatant)
                self._refresh_battle_visuals()
            elif key in ("up arrow", "w", "gamepad dpad up"):
                self.focused_skill_index = max(0, self.focused_skill_index - 1)
                self._rebuild_skill_wheel(self.battle.active_combatant)
                self._refresh_battle_visuals()
            elif key in ("down arrow", "s", "gamepad dpad down"):
                self.focused_skill_index = min(6, self.focused_skill_index + 1)
                self._rebuild_skill_wheel(self.battle.active_combatant)
                self._refresh_battle_visuals()
            elif key in ("enter", "space", "gamepad a"):
                act = self.battle.active_combatant
                self._enter_skill_position(act, self._focused_skill_obj(act))
            elif key in ("q", "e"):
                # Cycle enemy aim target smoothly in BATTLE_VIEW
                enemies = self.battle.enemy_units
                if enemies:
                    cur_i = next((i for i, en in enumerate(enemies) if en.id == self.selected_target_id), 0)
                    step = -1 if key == "q" else 1
                    self.selected_target_id = enemies[(cur_i + step) % len(enemies)].id
                    self._refresh_battle_visuals()

    def _update_camera(self, dt: float) -> None:
        if self.state == "OVERWORLD":
            p = grid_to_world(self.ow_px, self.ow_py, self.world.width, self.world.height, y=0.0)
            camera.position = lerp(camera.position, Vec3(p.x, 20.0, p.z), min(1.0, dt * 8.0))
            camera.rotation = (90, 0, 0)
            return

        # Smooth ~0.35-0.4s tween between STRATEGIC_VIEW (0.0) and BATTLE_VIEW / SKILL_POSITION (1.0)
        want_battle = (self.menu_mode in ("fight", "skill_pos") and self.battle.phase == "combat" and not self.battle.finished)
        target_b = 1.0 if want_battle else 0.0
        self.battle_cam_blend = lerp(self.battle_cam_blend, target_b, min(1.0, dt * 7.5))
        e = self.battle_cam_blend * self.battle_cam_blend * (3.0 - 2.0 * self.battle_cam_blend)

        # Smoothly expand/shrink top-right Locket Role Emblem <-> Circular Tactical Minimap
        self.locket_blend = lerp(self.locket_blend, target_b, min(1.0, dt * 8.0))
        l_scale = 0.132 + (0.270 - 0.132) * self.locket_blend
        l_pos = Vec3(0.79 - 0.03 * self.locket_blend, 0.36 - 0.03 * self.locket_blend, 0)
        self.emblem_ring.scale = l_scale
        self.emblem_ring.position = l_pos
        self.emblem_img.position = (l_pos.x, l_pos.y, -0.01)

        # Smoothly shrink ALL character models 1.0x <-> 0.25x & anchor feet on tile top (y=0.12)
        char_scale = lerp(1.0, 0.25, e)
        for c in self.battle.combatants:
            ent = self.unit_entities.get(c.id)
            if ent is not None and c.is_alive:
                ent.scale = char_scale
                ent.y = 0.12

        # Interpolate camera pivot: STRATEGIC center <-> BATTLE over-the-shoulder <-> SKILL_POSITION 8-way aim
        act = self.battle.active_combatant
        if e > 0.01 and act.is_player:
            ap = grid_to_world(act.x, act.y, self.battle.width, self.battle.height, y=0.22)
            if self.menu_mode == "skill_pos":
                aim_yaw = (self.aim_dir_idx * 45.0) % 360.0
                act_ent = self.unit_entities.get(act.id)
                if act_ent is not None:
                    d_ent = (aim_yaw - act_ent.rotation_y + 180.0) % 360.0 - 180.0
                    act_ent.rotation_y = (act_ent.rotation_y + d_ent * min(1.0, dt * 14.0)) % 360.0
                d_cam = (aim_yaw - self.cam_pivot.rotation_y + 180.0) % 360.0 - 180.0
                ry = math.radians(aim_yaw)
                fwd_vec = Vec3(math.sin(ry), 0, math.cos(ry))
                pivot_target = ap + fwd_vec * 0.85 + Vec3(0, 0.08, 0)
                self.cam_pivot.position = lerp(self.cam_pivot.position, pivot_target, min(1.0, dt * 10.0))
                self.cam_pivot.rotation_x = lerp(self.cam_pivot.rotation_x, 26.0, min(1.0, dt * 10.0))
                self.cam_pivot.rotation_y = (self.cam_pivot.rotation_y + d_cam * min(1.0, dt * 10.0)) % 360.0
                camera.position = (0, 0, -lerp(abs(camera.position.z), 3.6, min(1.0, dt * 10.0)))
            else:
                tgt = self._current_target(act)
                tp = grid_to_world(tgt.x, tgt.y, self.battle.width, self.battle.height, y=0.22) if tgt else ap + Vec3(0, 0, 3)
                dx, dz = tp.x - ap.x, tp.z - ap.z
                aim_yaw = math.degrees(math.atan2(dx, dz))
                diff = (aim_yaw - self.cam_yaw + 180.0) % 360.0 - 180.0
                ry = math.radians(aim_yaw)
                right_vec = Vec3(math.cos(ry), 0, -math.sin(ry))
                fwd_vec = Vec3(math.sin(ry), 0, math.cos(ry))
                pivot_target = ap + right_vec * 0.22 + fwd_vec * 0.22 + Vec3(0, 0.06, 0)
                self.cam_pivot.position = lerp(Vec3(0, 0, 0), pivot_target, e)
                self.cam_pivot.rotation_x = lerp(self.cam_pitch, 12.0, e)
                self.cam_pivot.rotation_y = self.cam_yaw + diff * e
                camera.position = (0, 0, -lerp(self.cam_dist, 1.78, e))
        else:
            self.cam_pivot.position = (0, 0, 0)
            self.cam_pivot.rotation_x = self.cam_pitch
            self.cam_pivot.rotation_y = self.cam_yaw
            camera.position = (0, 0, -self.cam_dist)
        camera.rotation = (0, 0, 0)

    def _tick_overworld(self, dt: float) -> None:
        if self.ow_encounter_cooldown > 0:
            self.ow_encounter_cooldown = max(0.0, self.ow_encounter_cooldown - dt)

        mx = float(held_keys["d"] or held_keys["right arrow"]) - float(held_keys["a"] or held_keys["left arrow"])
        my = float(held_keys["s"] or held_keys["down arrow"]) - float(held_keys["w"] or held_keys["up arrow"])
        if mx != 0 or my != 0:
            self.ow_target = None
            ln = math.hypot(mx, my)
            nx = self.ow_px + (mx / ln) * self.ow_speed * dt
            ny = self.ow_py + (my / ln) * self.ow_speed * dt
            if self.world.is_walkable(int(round(nx)), int(round(ny))):
                self.ow_px, self.ow_py = nx, ny
        elif self.ow_target is not None:
            tx, ty = self.ow_target
            dx, dy = tx - self.ow_px, ty - self.ow_py
            dist = math.hypot(dx, dy)
            if dist < 0.08:
                self.ow_px, self.ow_py = tx, ty
                self.ow_target = None
            else:
                step = min(dist, self.ow_speed * dt)
                nx = self.ow_px + (dx / dist) * step
                ny = self.ow_py + (dy / dist) * step
                if self.world.is_walkable(int(round(nx)), int(round(ny))):
                    self.ow_px, self.ow_py = nx, ny
                else:
                    self.ow_target = None

        if self.ow_player_ent is not None:
            self.ow_player_ent.position = grid_to_world(self.ow_px, self.ow_py, self.world.width, self.world.height, y=0.10)

        if self.ow_encounter_cooldown <= 0:
            if math.hypot(self.ow_px - self.ow_monster_pos[0], self.ow_py - self.ow_monster_pos[1]) < 0.9:
                self.enter_battle(mode="monster")
            elif math.hypot(self.ow_px - self.ow_dummy_pos[0], self.ow_py - self.ow_dummy_pos[1]) < 0.9:
                self.enter_battle(mode="dummy")

    def _tick(self) -> None:
        dt = time.dt
        if self.state == "OVERWORLD":
            self._tick_overworld(dt)
            self._update_camera(dt)
            return

        # Mouse hover updates unified `focused_skill_index` during BATTLE_VIEW
        if self.menu_mode == "fight" and self.battle.active_combatant.is_player:
            for node_idx, btn, _ in list(self._skill_buttons):
                if btn and btn.hovered and node_idx != self.focused_skill_index:
                    self.focused_skill_index = node_idx
                    self._rebuild_skill_wheel(self.battle.active_combatant)
                    self._refresh_battle_visuals()
                    break

        # Mouse-cursor 8-directional aim snapping during SKILL_POSITION
        if self.menu_mode == "skill_pos" and self.battle.active_combatant.is_player:
            act = self.battle.active_combatant
            wp = mouse.world_point
            hov = mouse.hovered_entity
            if wp is not None and hov is not None and hov in self.tile_entities.values():
                ap = grid_to_world(act.x, act.y, self.battle.width, self.battle.height, y=0.0)
                dx = wp.x - ap.x
                dz = wp.z - ap.z
                if math.hypot(dx, dz) > 0.35:
                    deg = math.degrees(math.atan2(dx, dz)) % 360.0
                    new_dir = int(round(deg / 45.0)) % 8
                    if new_dir != self.aim_dir_idx:
                        self.aim_dir_idx = new_dir
                        self._rebuild_skill_pos_hud(act)
                        self._refresh_battle_visuals()

        if self._mouse_down_pos is not None and (held_keys["right mouse"] or held_keys["middle mouse"] or held_keys["left mouse"]) and self.menu_mode not in ("fight", "skill_pos"):
            if math.hypot(mouse.x - self._mouse_down_pos[0], mouse.y - self._mouse_down_pos[1]) > 0.012:
                self._drag_exceeded = True
                if held_keys["right mouse"] or held_keys["middle mouse"]:
                    self._right_click_moved = True
            if self._drag_exceeded:
                # Full 3D spherical orbit around `self.cam_pivot`: 360 deg yaw, pitch clamped 10..85 deg
                self.cam_yaw = (self.cam_yaw + mouse.velocity[0] * 145.0) % 360.0
                self.cam_pitch = max(10.0, min(85.0, self.cam_pitch - mouse.velocity[1] * 95.0))

        self._update_camera(dt)

    def run(self) -> None:
        self.app.run()


def launch_ursina_battle() -> None:
    TacticalBoardApp(start_state="OVERWORLD").run()
