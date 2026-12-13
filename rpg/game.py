"""The main game loop."""
from __future__ import annotations

import pygame

from .battle import (
    BattleState,
    Combatant,
    load_monster_sheet,
    make_training_dummy_sheet,
)
from .battle_ui import BattleScreen
from .camera import Camera
from .overworld3d import Overworld3D
from .player import Player
from .render import draw_hud
from .settings import (
    BATTLE_BOARD_H,
    BATTLE_BOARD_W,
    FPS,
    MAPS_DIR,
    TITLE,
    VIEW_H,
    VIEW_W,
)
from .sprites import PlayerSprites
from .status import CharacterSheet
from .status_ui import StatusWindow
from .tilemap import TileMap
from .tiles import TileSet

TEST_ROSTER_CLASSES = ("mage", "warrior", "rogue", "ranger")

KEY_TO_DIRECTION = {
    pygame.K_UP: "up", pygame.K_w: "up",
    pygame.K_DOWN: "down", pygame.K_s: "down",
    pygame.K_LEFT: "left", pygame.K_a: "left",
    pygame.K_RIGHT: "right", pygame.K_d: "right",
}


class Game:
    def __init__(self) -> None:
        pygame.init()
        try:
            if pygame.display.get_driver() == "dummy":
                self.screen = pygame.display.set_mode((VIEW_W, VIEW_H))
            else:
                self.screen = pygame.display.set_mode(
                    (VIEW_W, VIEW_H), pygame.SCALED | pygame.RESIZABLE
                )
        except pygame.error:
            self.screen = pygame.display.set_mode((VIEW_W, VIEW_H))
        pygame.display.set_caption(TITLE)

        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 24)

        self.tiles = TileSet()
        self.roster = [
            CharacterSheet.create_default(class_id=cid, name=cid.title())
            for cid in TEST_ROSTER_CLASSES
        ]
        self.roster_index = 0
        self.world = TileMap.load(MAPS_DIR / "starting_town.json")
        self.overworld3d = Overworld3D(self.world)
        self.player = Player(*self.world.spawn, status=self.roster[0])
        self.sprites = PlayerSprites(
            gender=self.player.status.gender,
            class_id=self.player.status.class_id,
        )
        self.camera = Camera()
        self.camera.follow(*self.player.draw_position(),
                           self.world.width, self.world.height)

        self.held_keys: list[int] = []     # direction keys, newest last
        self.time = 0.0
        self.debug = False
        self.status_window = StatusWindow()
        self.battle_screen: BattleScreen | None = None
        self.battle_mode: str | None = None
        self.toast_message: str | None = None
        self.toast_timer = 0.0
        self.running = True

    def switch_character(self, delta: int = 1) -> CharacterSheet:
        self.roster_index = (self.roster_index + delta) % len(self.roster)
        sheet = self.roster[self.roster_index]
        self.player.status = sheet
        self.sprites = PlayerSprites(gender=sheet.gender, class_id=sheet.class_id)
        self.toast_message = f"Switched to {sheet.class_name} (Lv {sheet.level})"
        self.toast_timer = 2.0
        return sheet

    def _party_combatants(self, w: int, h: int) -> list[Combatant]:
        """Deploy all party members inside the bottom 3-row player territory."""
        zone_rows = max(1, round(h * 0.3))
        min_y = max(0, h - zone_rows)
        slots = [
            (min(w - 1, max(0, w // 2 - 2)), min(h - 1, min_y + 1)),  # Mage (mid-back)
            (min(w - 1, max(0, w // 2)), min(h - 1, min_y)),          # Warrior (frontline)
            (min(w - 1, max(0, w // 2 + 2)), min(h - 1, min_y + 1)),  # Rogue (flank)
            (min(w - 1, max(0, w // 2 + 1)), h - 1),                  # Ranger (backline)
        ]
        used: set[tuple[int, int]] = set()
        units: list[Combatant] = []
        for idx, sheet in enumerate(self.roster):
            sx, sy = slots[idx % len(slots)]
            while (sx, sy) in used:
                sx = (sx + 1) % w
                if sx == 0:
                    sy = min(h - 1, max(min_y, sy + 1))
            used.add((sx, sy))
            units.append(
                Combatant(
                    id=f"party_{sheet.class_id}",
                    name=sheet.class_name,
                    sheet=sheet,
                    x=sx,
                    y=sy,
                    is_player=True,
                )
            )
        return units

    def _start_battle(
        self,
        enemies: list[Combatant],
        board_w: int | None = None,
        board_h: int | None = None,
        victory_xp_bonus: int = 60,
        mode: str = "dummy",
        start_in_placement: bool = True,
    ) -> None:
        self.held_keys.clear()
        w = max(2, board_w or BATTLE_BOARD_W)
        h = max(2, board_h or BATTLE_BOARD_H)
        party = self._party_combatants(w, h)
        battle = BattleState(
            party + enemies,
            width=w,
            height=h,
            victory_xp_bonus=victory_xp_bonus,
            start_in_placement=start_in_placement,
        )
        self.battle_screen = BattleScreen(battle, self.sprites)
        self.battle_mode = mode

    def start_dummy_battle(
        self,
        board_w: int | None = None,
        board_h: int | None = None,
    ) -> None:
        w = max(2, board_w or BATTLE_BOARD_W)
        h = max(2, board_h or BATTLE_BOARD_H)
        dummy_c = Combatant(
            id="dummy", name="Training Dummy",
            sheet=make_training_dummy_sheet(), x=w // 2, y=min(1, h - 1), is_dummy=True,
        )
        self._start_battle([dummy_c], board_w=w, board_h=h, mode="dummy")

    def start_monster_battle(
        self,
        monster_id: str | None = None,
        board_w: int | None = None,
        board_h: int | None = None,
    ) -> None:
        w = max(2, board_w or BATTLE_BOARD_W)
        h = max(2, board_h or BATTLE_BOARD_H)
        raider_sheet, xp_reward = load_monster_sheet(monster_id or "goblin_raider")
        slinger_l, _ = load_monster_sheet("goblin_slinger")
        slinger_r, _ = load_monster_sheet("goblin_slinger")
        enemies = [
            Combatant(id="m_raider", name=raider_sheet.name, sheet=raider_sheet, x=w // 2, y=min(2, h // 2 - 1)),
            Combatant(id="m_slinger_l", name="Goblin Slinger L", sheet=slinger_l, x=min(1, w - 1), y=min(1, h // 2 - 1)),
            Combatant(id="m_slinger_r", name="Goblin Slinger R", sheet=slinger_r, x=max(0, w - 2), y=min(1, h // 2 - 1)),
        ]
        self._start_battle(
            enemies, board_w=w, board_h=h,
            victory_xp_bonus=xp_reward, mode="monster",
        )

    def _interaction_target(self) -> str | None:
        fx, fy = self.player.facing_tile()
        tile = self.world.tile_at(fx, fy)
        if tile in ("dummy", "monster", "door"):
            return tile
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            adj = self.world.tile_at(self.player.tile_x + dx, self.player.tile_y + dy)
            if adj in ("dummy", "monster"):
                return adj
        return None

    def _current_prompt(self) -> str | None:
        if self.toast_timer > 0 and self.toast_message:
            return self.toast_message
        target = self._interaction_target()
        if target == "dummy":
            return "[E / Enter] Spar with Training Dummy"
        if target == "monster":
            return "[E / Enter] Fight Goblin Raider"
        if target == "door":
            return "[E / Enter] Rest & Restore Pools"
        return None

    def _interact(self) -> None:
        target = self._interaction_target()
        if target == "dummy":
            self.start_dummy_battle()
        elif target == "monster":
            self.start_monster_battle()
        elif target == "door":
            for sheet in self.roster:
                for st in sheet.visible_stats():
                    st.restore()
                sheet.condition = "Ready"
            self.toast_message = "Rested! Full party HP and skill pools restored."
            self.toast_timer = 2.5

    # -- input ---------------------------------------------------------------
    def handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.WINDOWFOCUSLOST:
                self.held_keys.clear()      # avoid a stuck key after alt-tab
            elif self.status_window.is_open:
                active_sheet = self.player.status
                if self.battle_screen is not None:
                    b = self.battle_screen.battle
                    active_sheet = (
                        self.battle_screen.placement_unit.sheet
                        if b.phase == "placement"
                        else b.player_combatant.sheet
                    )
                self.status_window.handle_event(event, active_sheet, roster=self.roster)
            elif self.battle_screen is not None:
                if event.type == pygame.KEYDOWN and event.key in (pygame.K_TAB, pygame.K_c, pygame.K_m):
                    b = self.battle_screen.battle
                    active_sheet = (
                        self.battle_screen.placement_unit.sheet
                        if b.phase == "placement"
                        else b.player_combatant.sheet
                    )
                    self.status_window.hero_index = next(
                        (i for i, s in enumerate(self.roster) if s is active_sheet),
                        self.roster_index,
                    )
                    self.status_window.open(view_mode="menu")
                else:
                    self.battle_screen.handle_event(event)
            elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION, pygame.MOUSEWHEEL):
                self.overworld3d.handle_event(event)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_F2:
                    self.switch_character(1)
                elif event.key in (pygame.K_TAB, pygame.K_c, pygame.K_m):
                    self.held_keys.clear()
                    self.status_window.hero_index = self.roster_index
                    self.status_window.open(view_mode="menu")
                elif event.key in (pygame.K_e, pygame.K_RETURN, pygame.K_SPACE):
                    self._interact()
                elif event.key == pygame.K_F3:
                    self.debug = not self.debug
                elif event.key in KEY_TO_DIRECTION:
                    if event.key in self.held_keys:
                        self.held_keys.remove(event.key)
                    self.held_keys.append(event.key)
            elif event.type == pygame.KEYUP:
                if event.key in self.held_keys:
                    self.held_keys.remove(event.key)

    def wanted_direction(self) -> str | None:
        if self.status_window.is_open or self.battle_screen is not None:
            return None
        return KEY_TO_DIRECTION[self.held_keys[-1]] if self.held_keys else None

    # -- update and draw -----------------------------------------------------
    def update(self, dt: float) -> None:
        self.time += dt
        if self.toast_timer > 0:
            self.toast_timer = max(0.0, self.toast_timer - dt)

        if self.battle_screen is not None:
            if not self.status_window.is_open:
                self.battle_screen.update(dt)
            if self.battle_screen.reset_requested:
                if self.battle_mode == "monster":
                    self.start_monster_battle()
                else:
                    self.start_dummy_battle()
            elif self.battle_screen.exit_requested:
                # Never leave any party member at 0 HP after returning to town
                for sheet in self.roster:
                    hp = sheet.get_stat("hp")
                    if hp and (hp.current_units or 0.0) <= 0:
                        hp.restore(hp.capacity_units * 0.25)
                        sheet.condition = "Ready"
                self.battle_screen = None
                self.battle_mode = None
            return

        running = (not self.status_window.is_open
                   and bool(pygame.key.get_mods() & pygame.KMOD_SHIFT))
        self.player.update(dt, self.wanted_direction(), running, self.world)
        self.camera.follow(*self.player.draw_position(),
                           self.world.width, self.world.height)

    def draw(self) -> None:
        if self.battle_screen is not None:
            self.battle_screen.draw(self.screen)
        else:
            self.overworld3d.draw(self.screen, self.player, self.roster, self.time)
            draw_hud(self.screen, self.font, self.world, self.player,
                     self.clock.get_fps(), self.debug,
                     status_open=self.status_window.is_open,
                     prompt=self._current_prompt())
        active_sheet = self.player.status
        if self.battle_screen is not None:
            b = self.battle_screen.battle
            active_sheet = (
                self.battle_screen.placement_unit.sheet
                if b.phase == "placement"
                else b.player_combatant.sheet
            )
        self.status_window.draw(
            self.screen,
            Player(self.player.tile_x, self.player.tile_y, self.player.facing, status=active_sheet),
            self.sprites,
            self.world.name,
            roster=self.roster,
            play_time=self.time,
        )
        pygame.display.flip()

    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            self.handle_events()
            self.update(dt)
            self.draw()
        pygame.quit()
