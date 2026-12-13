"""Turn-based 8x8+ tactical board battle engine with strategy placement (no pygame).

Rules:
- Pre-battle Strategy Phase lets the player position all party members in the
  bottom half of the board to counter the visible enemy formation.
- Agility determines turn order across all party members and enemies.
- Each unit has a class-based tile movement allowance (`move_range`) each turn;
  moving 1 tile consumes 1 move and queues Agility growth.
- Basic Attack requires target in range 1, deals Might-based damage, and queues
  Might growth.
- Directional slash skills (Horizontal Slash, Vertical Slash, etc.) can hit
  multiple enemies inside their target tiles at once.
- Stat growth happens only when a character levels up from battle XP.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import random

from .settings import BATTLE_BOARD_H, BATTLE_BOARD_W, DATA_DIR
from .status import (
    MAX_SP,
    START_SP,
    AffinityEntry,
    CharacterSheet,
    SkillEntry,
    StatEntry,
    rank_index,
)

BOARD_W = BATTLE_BOARD_W
BOARD_H = BATTLE_BOARD_H
VICTORY_XP_BONUS = 60
CLASH_DIRS = ("N", "E", "S", "W")
CLASH_KEY_NAMES = {"N": "W", "E": "D", "S": "S", "W": "A"}
AFFINITY_ELEMENTS: tuple[str, ...] = ("Fire", "Water", "Earth", "Air", "Light", "Dark")
AFFINITY_OPPOSING: dict[str, str] = {
    "Fire": "Water",
    "Water": "Fire",
    "Earth": "Air",
    "Air": "Earth",
    "Light": "Dark",
    "Dark": "Light",
}

SKILL_RANGES = {
    "Buff": 0,
    "Heal": 0,
    "Dash": 0,
    "Strike": 1,
    "Area Burst": 2,
    "Projectile": 3,
}


def make_training_dummy_sheet() -> CharacterSheet:
    """Create a sturdy Training Dummy with lower Agility so party moves first."""
    sheet = CharacterSheet.create_default(class_id="tank", name="Training Dummy")
    sheet.move_range = 0
    for sid, val in (("hp", 35), ("agility", 5), ("defence", 8), ("might", 8), ("luck", 0)):
        st = sheet.get_stat(sid)
        if st:
            st.value = val
            if st.current_units is not None:
                st.current_units = st.capacity_units
    return sheet


def load_monster_sheet(
    monster_id: str | None = None,
    data_dir: Path = DATA_DIR,
) -> tuple[CharacterSheet, int]:
    """Load a monster CharacterSheet and XP reward from data/monsters.json."""
    monsters_data = json.loads((data_dir / "monsters.json").read_text(encoding="utf-8"))
    classes_data = json.loads((data_dir / "classes.json").read_text(encoding="utf-8"))
    affinities_data = json.loads((data_dir / "affinities.json").read_text(encoding="utf-8"))
    skills_data = json.loads((data_dir / "skills.json").read_text(encoding="utf-8"))["skills"]

    mid = monster_id or monsters_data["default_monster"]
    cfg = monsters_data["monsters"][mid]

    fixed_stats: list[StatEntry] = []
    for sdef in classes_data["fixed_stat_definitions"]:
        sid = sdef["id"]
        val = int(cfg["stats"][sid])
        mult = int(sdef.get("pool_multiplier", 10 if sdef["pooled"] else 1))
        cap = float(val * mult)
        fixed_stats.append(
            StatEntry(
                id=sid,
                name=sdef["name"],
                description=sdef["description"],
                value=val,
                pool_multiplier=mult,
                current_units=cap if sdef["pooled"] else None,
                category="fixed",
                unlocked=True,
            )
        )

    primary_aff = cfg["primary_affinity"]
    affinities: list[AffinityEntry] = []
    for adef in affinities_data["base"]:
        is_prim = adef["id"] == primary_aff
        affinities.append(
            AffinityEntry(
                id=adef["id"],
                name=adef["name"],
                identity=adef["identity"],
                color=tuple(adef["color"]),
                rank="D" if is_prim else "F",
                proficiency=20.0 if is_prim else 0.0,
                opposing=adef.get("opposing"),
                is_primary=is_prim,
                unlocked=True,
            )
        )

    skills: list[SkillEntry] = []
    for sk_id in cfg.get("skills", []):
        sk = skills_data[sk_id]
        skills.append(
            SkillEntry(
                id=sk_id,
                name=sk["name"],
                base_action=sk["base_action"],
                cost_stat=sk["cost_stat"],
                cost=float(sk.get("cost", 0)),
                sp_cost=int(sk.get("sp_cost", 0)),
                rank=sk.get("rank", "F"),
                min_rank=sk.get("min_rank"),
                affinity=sk.get("affinity"),
                modifiers=tuple(sk.get("modifiers", ())),
                description=sk["description"],
                pattern=sk.get("pattern"),
                range_override=sk.get("range"),
            )
        )

    sheet = CharacterSheet(
        name=cfg["name"],
        class_id="monster",
        class_name=cfg["role"],
        role=cfg["role"],
        leans_on=("Might", "Agility"),
        primary_affinity=primary_aff,
        move_range=int(cfg.get("move_range", 2)),
        fixed_stats=fixed_stats,
        class_stats=[],
        affinities=affinities,
        skills=skills,
    )
    return sheet, int(cfg.get("xp_reward", VICTORY_XP_BONUS))


@dataclass
class Combatant:
    id: str
    name: str
    sheet: CharacterSheet
    x: int
    y: int
    is_player: bool = False
    is_dummy: bool = False
    guarding: bool = False
    analyzed: bool = False
    sp: int = START_SP
    moves_left: int = field(init=False)

    def __post_init__(self) -> None:
        self.sp = max(0, min(MAX_SP, int(self.sp)))
        self.moves_left = self.move_range

    def gain_sp(self, amount: int) -> int:
        if amount <= 0:
            return 0
        before = self.sp
        self.sp = min(MAX_SP, self.sp + int(amount))
        return self.sp - before

    def spend_sp(self, amount: int) -> bool:
        cost = max(0, int(amount))
        if self.sp < cost:
            return False
        self.sp -= cost
        return True

    def reset_sp(self, amount: int = START_SP) -> None:
        self.sp = max(0, min(MAX_SP, int(amount)))

    @property
    def move_range(self) -> int:
        return 0 if self.is_dummy else max(0, int(self.sheet.move_range))

    def reset_moves(self) -> None:
        self.moves_left = self.move_range

    @property
    def agility_units(self) -> float:
        agi = self.sheet.get_stat("agility")
        return agi.capacity_units if agi else 0.0

    @property
    def is_alive(self) -> bool:
        hp = self.sheet.get_stat("hp")
        return hp is not None and (hp.current_units or 0.0) > 1e-9

    @property
    def hp_ratio(self) -> float:
        hp = self.sheet.get_stat("hp")
        return hp.pool_ratio if hp else 0.0


def manhattan(x1: int, y1: int, x2: int, y2: int) -> int:
    return abs(x1 - x2) + abs(y1 - y2)


def clash_direction_vectors(player_unit: Combatant, enemy_unit: Combatant) -> dict[str, tuple[int, int]]:
    """Map camera-relative N/E/S/W (W/D/S/A) to board (dx, dy) vectors."""
    vx = enemy_unit.x - player_unit.x
    vy = enemy_unit.y - player_unit.y
    if abs(vy) >= abs(vx):
        fwd = (0, 1 if vy > 0 else -1)
    else:
        fwd = (1 if vx > 0 else -1, 0)
    return {
        "N": fwd,
        "S": (-fwd[0], -fwd[1]),
        "E": (-fwd[1], fwd[0]),
        "W": (fwd[1], -fwd[0]),
    }


@dataclass
class ClashChallenge:
    """Interactive Reflex Clash: Footwork (`footwork`), Blade-Lock (`blade_lock`), or Elemental Seal (`elemental_seal`)."""

    attacker: Combatant
    target: Combatant
    hit_targets: list[Combatant]
    skill: SkillEntry
    player_unit: Combatant
    enemy_unit: Combatant
    is_defending: bool
    prompts: tuple[str, ...]
    prompt_window: float
    gold_index: int | None
    required_hits: int
    shove_distance: int
    clash_kind: str = "footwork"
    duration: float = 2.8
    initial_gauge: float = 0.50
    feint_windows: tuple[tuple[float, float], ...] = ()
    element_prompts: tuple[str, ...] = ()
    counter_bands: tuple[float, ...] = ()
    ended_enemy_turn: bool = False


@dataclass
class BattleItem:
    id: str
    name: str
    stat_id: str           # "hp", "moves", or "sp"
    restore_ratio: float
    quantity: int
    description: str


def default_battle_items() -> list[BattleItem]:
    return [
        BattleItem("potion", "Healing Potion", "hp", 0.50, 3, "Restores 50% of max HP."),
        BattleItem("swift_tonic", "Swift Tonic", "moves", 2.0, 3, "Grants +2 move tiles this turn."),
        BattleItem("elixir", "SP Tonic", "sp", 6.0, 2, "Restores +6 SP (max 24)."),
    ]


@dataclass
class BattleState:
    combatants: list[Combatant]
    width: int = BOARD_W
    height: int = BOARD_H
    round_num: int = 1
    turn_index: int = 0
    turn_order: list[Combatant] = field(init=False)
    log: list[str] = field(default_factory=list)
    finished: bool = False
    winner: str | None = None
    victory_xp_bonus: int = VICTORY_XP_BONUS
    rng: random.Random = field(default_factory=random.Random)
    start_in_placement: bool = False
    tile_heights: dict[tuple[int, int], float] = field(default_factory=dict)
    items: list[BattleItem] = field(default_factory=default_battle_items)
    move_events: list[tuple[str, int, int, int, int]] = field(default_factory=list)
    attack_events: list[dict] = field(default_factory=list)
    defer_projectile_clash: bool = False
    defer_all_clashes: bool = False
    pending_clash: ClashChallenge | None = None
    phase: str = field(init=False)

    def __post_init__(self) -> None:
        self._rebuild_turn_order()
        if self.start_in_placement:
            self.phase = "placement"
            self.add_log("Strategy Phase: Position your party on the blue tiles.")
        else:
            self.phase = "combat"
            first = self.active_combatant
            self.add_log(f"Battle start! {first.name} moves first (higher Agility).")

    def _rebuild_turn_order(self) -> None:
        self.turn_order = sorted(
            [c for c in self.combatants if c.is_alive],
            key=lambda c: (c.agility_units, 1 if c.is_player else 0),
            reverse=True,
        )
        self.turn_index = 0

    @property
    def player_units(self) -> list[Combatant]:
        return [c for c in self.combatants if c.is_player and c.is_alive]

    @property
    def enemy_units(self) -> list[Combatant]:
        return [c for c in self.combatants if not c.is_player and c.is_alive]

    @property
    def active_combatant(self) -> Combatant:
        if not self.turn_order:
            return self.combatants[0]
        return self.turn_order[self.turn_index % len(self.turn_order)]

    @property
    def player_combatant(self) -> Combatant:
        active = self.active_combatant
        if active.is_player and active.is_alive:
            return active
        living = self.player_units
        return living[0] if living else next(c for c in self.combatants if c.is_player)

    @property
    def enemy_combatant(self) -> Combatant:
        living = self.enemy_units
        if not living:
            return next(c for c in self.combatants if not c.is_player)
        p = self.player_combatant
        return min(living, key=lambda e: manhattan(p.x, p.y, e.x, e.y))

    def nearest_opponent(self, actor: Combatant) -> Combatant | None:
        opponents = self.enemy_units if actor.is_player else self.player_units
        if not opponents:
            return None
        return min(opponents, key=lambda o: manhattan(actor.x, actor.y, o.x, o.y))

    # -- Pre-battle Strategy Placement Phase (3-4-3 territory split) ---------
    @property
    def deploy_zone_rows(self) -> int:
        return max(1, round(self.height * 0.3))

    @property
    def enemy_deploy_max_y(self) -> int:
        return max(0, self.deploy_zone_rows - 1)

    @property
    def player_deploy_min_y(self) -> int:
        return max(0, self.height - self.deploy_zone_rows)

    def tile_zone(self, y: int) -> str:
        if y <= self.enemy_deploy_max_y:
            return "enemy"
        if y >= self.player_deploy_min_y:
            return "player"
        return "neutral"

    def is_valid_deploy_tile(self, x: int, y: int) -> bool:
        return self.in_bounds(x, y) and y >= self.player_deploy_min_y

    def place_unit(self, unit: Combatant, x: int, y: int) -> bool:
        """Place or swap a player unit in the bottom deployment zone during Strategy Phase."""
        if self.phase != "placement" or not unit.is_player or not unit.is_alive:
            return False
        if not self.is_valid_deploy_tile(x, y):
            return False
        occupant = self._occupied(x, y)
        if occupant is unit:
            return True
        if occupant is not None:
            if not occupant.is_player:
                return False
            old_ox, old_oy = occupant.x, occupant.y
            occupant.x, occupant.y = unit.x, unit.y
            self.move_events.append((occupant.id, old_ox, old_oy, occupant.x, occupant.y))
        old_x, old_y = unit.x, unit.y
        unit.x, unit.y = x, y
        self.move_events.append((unit.id, old_x, old_y, x, y))
        if occupant is not None:
            self.add_log(f"{unit.name} swapped with {occupant.name} at ({x}, {y}).")
        else:
            self.add_log(f"{unit.name} moved to ({x}, {y}).")
        return True

    def begin_combat(self) -> None:
        if self.phase == "combat":
            return
        self.phase = "combat"
        self.round_num = 1
        for c in self.combatants:
            c.reset_moves()
            c.reset_sp(START_SP)
        self._rebuild_turn_order()
        first = self.active_combatant
        self.add_log(f"Combat begins! {first.name} moves first (higher Agility).")

    # -- Logging & XP --------------------------------------------------------
    def add_log(self, message: str) -> None:
        self.log.append(message)
        if len(self.log) > 40:
            self.log = self.log[-40:]

    def _occupied(self, x: int, y: int) -> Combatant | None:
        for c in self.combatants:
            if c.is_alive and c.x == x and c.y == y:
                return c
        return None

    def elevation_at(self, x: int, y: int) -> float:
        return self.tile_heights.get((x, y), 0.0)

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def can_move_to(self, actor: Combatant, tx: int, ty: int) -> bool:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return False
        if not self.in_bounds(tx, ty) or manhattan(actor.x, actor.y, tx, ty) != 1:
            return False
        if self._occupied(tx, ty) is not None:
            return False
        return actor.moves_left > 0

    def reachable_adjacent_tiles(self, actor: Combatant) -> list[tuple[int, int]]:
        return [
            (actor.x + dx, actor.y + dy)
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
            if self.can_move_to(actor, actor.x + dx, actor.y + dy)
        ]

    def _award_xp(self, actor: Combatant, amount: int) -> None:
        if not actor.is_player or amount <= 0:
            return
        level_ups = actor.sheet.gain_xp(amount)
        for lv in level_ups:
            self.add_log(
                f"LEVEL UP! {actor.name} Lv {lv.new_level} (+{lv.points_gained} Stat Pts)"
            )

    def _check_battle_end(self) -> bool:
        if not self.enemy_units:
            self.finished = True
            self.winner = "Party"
            self.add_log(f"Victory! Party earned +{self.victory_xp_bonus} XP!")
            for p in self.combatants:
                if p.is_player:
                    self._award_xp(p, self.victory_xp_bonus)
            return True
        if not self.player_units:
            self.finished = True
            self.winner = "Enemies"
            self.add_log("Party defeated!")
            return True
        return False

    def move_step(self, actor: Combatant, dx: int, dy: int) -> bool:
        tx, ty = actor.x + dx, actor.y + dy
        if not self.can_move_to(actor, tx, ty):
            return False
        old_x, old_y = actor.x, actor.y
        actor.moves_left = max(0, actor.moves_left - 1)
        actor.x, actor.y = tx, ty
        self.move_events.append((actor.id, old_x, old_y, tx, ty))
        xp_note = ", +5 XP" if actor.is_player else ""
        self.add_log(f"{actor.name} moved to ({tx},{ty}) ({actor.moves_left} moves left{xp_note}).")
        self._award_xp(actor, 5)
        return True

    def in_range(self, attacker: Combatant, target: Combatant, max_range: int) -> bool:
        return manhattan(attacker.x, attacker.y, target.x, target.y) <= max_range

    def crit_chance(self, attacker: Combatant, target: Combatant) -> float:
        """Return effective Critical Hit % from attacker's Luck (+15% if target is Analyzed)."""
        bonus = 15.0 if target.analyzed else 0.0
        return max(0.0, min(100.0, attacker.sheet.crit_chance + bonus))

    def _roll_crit(self, attacker: Combatant, target: Combatant) -> bool:
        chance = self.crit_chance(attacker, target)
        if chance <= 0.0:
            return False
        if chance >= 100.0:
            return True
        return (self.rng.random() * 100.0) < chance

    def _apply_damage(
        self,
        attacker: Combatant,
        target: Combatant,
        raw_damage: float,
    ) -> float:
        dfn = target.sheet.get_stat("defence")
        def_v = float(dfn.value) if dfn else 0.0
        mitigated = min(raw_damage * 0.70, def_v * 0.60)
        dmg = max(4.0, round(raw_damage - mitigated))
        if target.guarding:
            half = dmg * 0.5
            dmg = max(2.0, round(dmg - half))
        target.sheet.record_damage_taken(dmg)
        return dmg

    def basic_attack(self, attacker: Combatant, target: Combatant) -> bool:
        if self.phase != "combat" or self.finished or not attacker.is_alive or not target.is_alive:
            return False
        if not self.in_range(attacker, target, 1):
            self.add_log("Target out of range (must be adjacent).")
            return False

        might = attacker.sheet.get_stat("might")
        might_v = float(might.value) if might else 10.0
        hg_bonus = 1.15 if self.elevation_at(attacker.x, attacker.y) > self.elevation_at(target.x, target.y) else 1.0
        is_crit = self._roll_crit(attacker, target)
        crit_mult = 1.5 if is_crit else 1.0
        raw = might_v * 1.4 * hg_bonus * (1.25 if target.analyzed else 1.0) * crit_mult

        dmg = self._apply_damage(attacker, target, raw)
        sp_gain = attacker.gain_sp(1)
        self.attack_events.append({
            "attacker_id": attacker.id,
            "targets": [(target.id, target.x, target.y, int(dmg), is_crit)],
            "banner": f"{attacker.name} strikes {target.name}!",
            "style": "melee",
            "affinity": attacker.sheet.primary_affinity,
        })
        crit_tag = " CRIT!" if is_crit else ""
        sp_tag = f", +{sp_gain} SP" if sp_gain > 0 else ""
        xp_note = " (+15 XP)" if attacker.is_player else ""
        self.add_log(f"{attacker.name} hit {target.name} for {int(dmg)}!{crit_tag}{sp_tag}{xp_note}")
        if not target.is_alive:
            self.add_log(f"{target.name} defeated!")
        self._award_xp(attacker, 15)
        if target.is_player:
            self._award_xp(target, 10)
        self._check_battle_end()
        return True

    def skill_range(self, skill: SkillEntry) -> int:
        if skill.range_override is not None:
            return skill.range_override
        if skill.pattern == "horizontal_slash":
            return 2
        if skill.pattern == "vertical_slash":
            return 3
        return SKILL_RANGES.get(skill.base_action, 1)

    def skill_target_tiles(
        self,
        actor: Combatant,
        skill: SkillEntry,
        target: Combatant | None = None,
    ) -> list[tuple[int, int]]:
        """Return all board tiles targeted by `skill` from `actor`'s position."""
        forward = 1 if (target is not None and target.y > actor.y) else -1
        if skill.pattern == "horizontal_slash":
            return [
                (actor.x + dx, actor.y + forward * step)
                for step in (1, 2)
                for dx in (-1, 0, 1)
                if self.in_bounds(actor.x + dx, actor.y + forward * step)
            ]
        if skill.pattern == "vertical_slash":
            depth = self.skill_range(skill)
            return [
                (actor.x, actor.y + forward * step)
                for step in range(1, depth + 1)
                if self.in_bounds(actor.x, actor.y + forward * step)
            ]
        if skill.base_action in ("Buff", "Heal", "Dash"):
            return [(actor.x, actor.y)]
        max_rng = self.skill_range(skill)
        return [
            (gx, gy)
            for gy in range(self.height)
            for gx in range(self.width)
            if 1 <= manhattan(actor.x, actor.y, gx, gy) <= max_rng
        ]

    def _affinity_multiplier(self, skill: SkillEntry, target: Combatant) -> float:
        if not skill.affinity:
            return 1.0
        aff_entry = target.sheet.get_affinity(target.sheet.primary_affinity)
        if aff_entry and aff_entry.opposing == skill.affinity:
            return 1.3
        skill_aff = target.sheet.get_affinity(skill.affinity)
        if skill_aff and skill_aff.opposing == target.sheet.primary_affinity:
            return 0.75
        return 1.0

    def _skill_base_power(self, actor: Combatant, skill: SkillEntry) -> float:
        might = actor.sheet.get_stat("might")
        might_v = float(might.value) if might else 10.0
        resolved = actor.sheet.resolve_skill_cost_stat(skill)
        if skill.pattern == "horizontal_slash":
            base_power = might_v * 1.75
        elif skill.pattern == "vertical_slash":
            base_power = might_v * 2.00
        else:
            cstat_v = float(resolved.value) if resolved else 0.0
            base_power = cstat_v * 0.85 + might_v * 1.15
        return base_power * skill.rank_multiplier

    def _compute_skill_raw(
        self,
        actor: Combatant,
        skill: SkillEntry,
        tgt: Combatant,
        base_power: float,
    ) -> tuple[float, bool]:
        mult = self._affinity_multiplier(skill, tgt)
        hg_bonus = 1.15 if self.elevation_at(actor.x, actor.y) > self.elevation_at(tgt.x, tgt.y) else 1.0
        is_crit = self._roll_crit(actor, tgt)
        crit_mult = 1.5 if is_crit else 1.0
        raw = max(12.0, base_power * mult * hg_bonus * (1.25 if tgt.analyzed else 1.0) * crit_mult)
        return raw, is_crit

    def _initiate_clash(
        self,
        actor: Combatant,
        skill: SkillEntry,
        target: Combatant,
        hit_targets: list[Combatant],
        clash_kind: str = "footwork",
    ) -> ClashChallenge:
        player_unit = actor if actor.is_player else target
        enemy_unit = target if actor.is_player else actor
        sk_idx = rank_index(skill.rank)
        might = player_unit.sheet.get_stat("might")
        e_might = enemy_unit.sheet.get_stat("might")
        might_v = float(might.value) if might else 10.0
        e_might_v = float(e_might.value) if e_might else 10.0
        shove_dist = 2 if might_v >= 20 else 1

        if clash_kind == "blade_lock":
            gauge0 = max(0.30, min(0.70, 0.50 + (might_v - e_might_v) * 0.015))
            clash = ClashChallenge(
                attacker=actor,
                target=target,
                hit_targets=list(hit_targets),
                skill=skill,
                player_unit=player_unit,
                enemy_unit=enemy_unit,
                is_defending=not actor.is_player,
                prompts=(),
                prompt_window=2.8,
                gold_index=None,
                required_hits=1,
                shove_distance=shove_dist,
                clash_kind="blade_lock",
                duration=2.8,
                initial_gauge=gauge0,
                feint_windows=((0.68, 1.03), (1.72, 2.07)),
            )
            self.pending_clash = clash
            self.add_log(f"BLADE-LOCK CLASH! {player_unit.name} locks blades vs {skill.name}!")
            return clash

        if clash_kind == "elemental_seal":
            count = 3 if sk_idx <= 2 else 4
            pool: list[str] = []
            if skill.affinity in AFFINITY_ELEMENTS:
                pool.append(skill.affinity)
            if enemy_unit.sheet.primary_affinity in AFFINITY_ELEMENTS:
                pool.append(enemy_unit.sheet.primary_affinity)
            elems = tuple(
                pool[i] if i < len(pool) else self.rng.choice(AFFINITY_ELEMENTS)
                for i in range(count)
            )
            bands = []
            for elem in elems:
                counter_elem = AFFINITY_OPPOSING.get(elem, elem)
                aff = player_unit.sheet.get_affinity(counter_elem)
                rk_i = rank_index(aff.rank) if aff else 0
                bands.append(round(0.24 + 0.03 * rk_i, 3))
            req_hits = 2 if count <= 3 else 3
            clash = ClashChallenge(
                attacker=actor,
                target=target,
                hit_targets=list(hit_targets),
                skill=skill,
                player_unit=player_unit,
                enemy_unit=enemy_unit,
                is_defending=not actor.is_player,
                prompts=(),
                prompt_window=1.45,
                gold_index=None,
                required_hits=req_hits,
                shove_distance=shove_dist,
                clash_kind="elemental_seal",
                duration=1.45,
                element_prompts=elems,
                counter_bands=tuple(bands),
            )
            self.pending_clash = clash
            self.add_log(f"ELEMENTAL SEAL CLASH! Counter {count} rushing runes for {skill.name}!")
            return clash

        count = 3 if sk_idx <= 1 else (4 if sk_idx <= 3 else 5)
        prompts = tuple(self.rng.choice(CLASH_DIRS) for _ in range(count))

        p_agi = player_unit.sheet.get_stat("agility")
        e_agi = enemy_unit.sheet.get_stat("agility")
        p_agi_v = float(p_agi.value) if p_agi else 14.0
        e_agi_v = float(e_agi.value) if e_agi else 14.0
        window = round(max(0.42, min(0.75, 0.52 + p_agi_v * 0.005 - e_agi_v * 0.002)), 3)

        crit_pct = self.crit_chance(player_unit, enemy_unit)
        gold_idx: int | None = None
        if crit_pct > 0 and (self.rng.random() * 100.0) < min(85.0, crit_pct + 10.0):
            gold_idx = self.rng.randrange(count)

        req_hits = {3: 2, 4: 3, 5: 3}.get(count, 3)

        clash = ClashChallenge(
            attacker=actor,
            target=target,
            hit_targets=list(hit_targets),
            skill=skill,
            player_unit=player_unit,
            enemy_unit=enemy_unit,
            is_defending=not actor.is_player,
            prompts=prompts,
            prompt_window=window,
            gold_index=gold_idx,
            required_hits=req_hits,
            shove_distance=shove_dist,
            clash_kind="footwork",
        )
        self.pending_clash = clash
        verb = "intercepts" if clash.is_defending else "overcharges"
        self.add_log(f"PROJECTILE CLASH! {player_unit.name} {verb} {skill.name} ({count} sparks)!")
        return clash

    def _initiate_projectile_clash(
        self,
        actor: Combatant,
        skill: SkillEntry,
        target: Combatant,
        hit_targets: list[Combatant],
    ) -> ClashChallenge:
        return self._initiate_clash(actor, skill, target, hit_targets, clash_kind="footwork")

    def clash_shove_preview(
        self,
        clash: ClashChallenge,
        dir_key: str,
        gold_win: bool = False,
    ) -> tuple[tuple[int, int], int, list[Combatant]]:
        """Preview final `(x, y)`, tiles pushed (`0..2`), and eligible Follow-Up allies."""
        vecs = clash_direction_vectors(clash.player_unit, clash.enemy_unit)
        dx, dy = vecs.get(dir_key, vecs["N"])
        steps = 2 if gold_win else clash.shove_distance
        cx, cy = clash.enemy_unit.x, clash.enemy_unit.y
        moved = 0
        path_tiles: list[tuple[int, int]] = []
        for _ in range(steps):
            nx, ny = cx + dx, cy + dy
            if not self.in_bounds(nx, ny):
                break
            occ = self._occupied(nx, ny)
            if occ is not None and occ is not clash.enemy_unit:
                break
            cx, cy = nx, ny
            moved += 1
            path_tiles.append((cx, cy))
        check_tiles = path_tiles or [(cx, cy)]
        allies = [
            a for a in self.player_units
            if a is not clash.player_unit
            and a.is_alive
            and any(
                manhattan(a.x, a.y, tx, ty) <= (2 if a.sheet.class_id == "ranger" else 1)
                for tx, ty in check_tiles
            )
        ]
        return (cx, cy), moved, allies

    def resolve_clash(
        self,
        won: bool,
        hits: int,
        total: int,
        gold_win: bool = False,
        shove_dir: str | None = None,
    ) -> dict:
        """Apply outcome of Footwork, Blade-Lock, or Elemental Seal Clash, Shove, & Follow-Up."""
        return self.resolve_projectile_clash(
            won=won, hits=hits, total=total, gold_win=gold_win, shove_dir=shove_dir
        )

    def resolve_projectile_clash(
        self,
        won: bool,
        hits: int,
        total: int,
        gold_win: bool = False,
        shove_dir: str | None = None,
    ) -> dict:
        """Apply outcome of a Projectile Clash, optional Shove (1-2 tiles), & Ally Follow-Up."""
        clash = self.pending_clash
        if clash is None:
            return {"won": False, "shoved": 0, "followup_ally": None}
        self.pending_clash = None

        pu = clash.player_unit
        eu = clash.enemy_unit
        skill = clash.skill
        hit_events: list[tuple[str, int, int, int, bool]] = []
        total_hits: list[str] = []

        if clash.is_defending:
            if won:
                # Deflect enemy projectile right back at the shooter!
                base_p = self._skill_base_power(pu, skill) * (1.45 if gold_win else 0.95)
                raw, is_crit = self._compute_skill_raw(pu, skill, eu, base_p)
                if gold_win:
                    is_crit = True
                dmg = self._apply_damage(pu, eu, raw)
                hit_events.append((eu.id, eu.x, eu.y, int(dmg), is_crit))
                if pu.sheet.class_stats:
                    pu.sheet.class_stats[0].gain_proficiency(12.0)
                self._award_xp(pu, 15)
                banner = f"CLASH DEFLECT! {pu.name} turns {skill.name} back!"
                self.add_log(
                    f"CLASH WON ({hits}/{total})! {pu.name} deflected {skill.name} for {int(dmg)}! (+15 XP)"
                )
            else:
                glance = max(0.75, 1.0 - 0.08 * hits)
                base_p = self._skill_base_power(clash.attacker, skill) * glance
                raw, is_crit = self._compute_skill_raw(clash.attacker, skill, pu, base_p)
                dmg = self._apply_damage(clash.attacker, pu, raw)
                hit_events.append((pu.id, pu.x, pu.y, int(dmg), is_crit))
                self._award_xp(pu, 10)
                banner = f"{clash.attacker.name} breaks guard with {skill.name}!"
                self.add_log(f"CLASH LOST ({hits}/{total})! {skill.name} hit {pu.name} for {int(dmg)}.")
            self.attack_events.append({
                "attacker_id": pu.id if won else clash.attacker.id,
                "targets": hit_events,
                "banner": banner,
                "style": "Area Burst" if clash.clash_kind == "elemental_seal" else ("melee" if clash.clash_kind == "blade_lock" else "Projectile"),
                "affinity": skill.affinity,
            })
        else:
            win_mult = 1.45 if clash.clash_kind == "elemental_seal" else (1.65 if gold_win else 1.35)
            power_mult = win_mult if won else 0.65
            base_p = self._skill_base_power(pu, skill) * power_mult
            for tgt in clash.hit_targets:
                if not tgt.is_alive:
                    continue
                raw, is_crit = self._compute_skill_raw(pu, skill, tgt, base_p)
                if won and (gold_win or clash.clash_kind == "elemental_seal"):
                    is_crit = is_crit or gold_win
                dmg = self._apply_damage(pu, tgt, raw)
                hit_events.append((tgt.id, tgt.x, tgt.y, int(dmg), is_crit))
                crit_tag = " CRIT!" if is_crit else ""
                total_hits.append(f"{tgt.name} ({int(dmg)}{crit_tag})")
                if not tgt.is_alive:
                    self.add_log(f"{tgt.name} defeated!")
            if won:
                skill.gain_proficiency(15.0 if clash.clash_kind == "elemental_seal" else 10.0)
                if skill.affinity:
                    aff_e = pu.sheet.get_affinity(skill.affinity)
                    if aff_e:
                        aff_e.gain_proficiency(15.0 if clash.clash_kind == "elemental_seal" else 8.0)
                if pu.sheet.class_stats:
                    pu.sheet.class_stats[0].gain_proficiency(10.0)
            self._award_xp(pu, 20 if won else 12)
            state_lbl = (
                "ELEMENTAL SHATTER!" if (won and clash.clash_kind == "elemental_seal")
                else ("BLADE BREAK!" if (won and clash.clash_kind == "blade_lock") else ("OVERPOWER!" if won else "Glanced!"))
            )
            self.attack_events.append({
                "attacker_id": pu.id,
                "targets": hit_events,
                "banner": f"{pu.name} {state_lbl} {skill.name}!",
                "style": "Area Burst" if clash.clash_kind == "elemental_seal" else (skill.pattern or skill.base_action),
                "affinity": skill.affinity,
            })
            self.add_log(f"CLASH {'WON' if won else 'LOST'} ({hits}/{total}) -> {', '.join(total_hits)}")

        moved = 0
        followup_ally_name: str | None = None
        if won and eu.is_alive:
            (dest_x, dest_y), moved, allies = self.clash_shove_preview(
                clash, shove_dir or "N", gold_win=gold_win
            )
            if moved > 0:
                ox, oy = eu.x, eu.y
                eu.x, eu.y = dest_x, dest_y
                self.move_events.append((eu.id, ox, oy, dest_x, dest_y))
                self.add_log(f"SHOVE! {eu.name} knocked {moved} tile(s) to ({dest_x},{dest_y})!")
            if allies:
                best_ally = max(
                    allies,
                    key=lambda a: (a.sheet.get_stat("might").value if a.sheet.get_stat("might") else 0),
                )
                might = best_ally.sheet.get_stat("might")
                might_v = float(might.value) if might else 10.0
                f_crit = self._roll_crit(best_ally, eu)
                f_raw = might_v * 1.15 * (1.25 if eu.analyzed else 1.0) * (1.5 if f_crit else 1.0)
                f_dmg = self._apply_damage(best_ally, eu, f_raw)
                followup_ally_name = best_ally.name
                self._award_xp(best_ally, 10)
                self.attack_events.append({
                    "attacker_id": best_ally.id,
                    "targets": [(eu.id, eu.x, eu.y, int(f_dmg), f_crit)],
                    "banner": f"FOLLOW-UP! {best_ally.name} assists!",
                    "style": "Projectile" if best_ally.sheet.class_id == "ranger" else "melee",
                    "affinity": best_ally.sheet.primary_affinity,
                })
                self.add_log(f"FOLLOW-UP STRIKE! {best_ally.name} hit {eu.name} for {int(f_dmg)}! (+10 XP)")
                if not eu.is_alive:
                    self.add_log(f"{eu.name} defeated by Follow-Up!")

        self._check_battle_end()
        if clash.ended_enemy_turn and not self.finished:
            self.end_turn()
        return {
            "won": won,
            "gold_win": gold_win,
            "shoved": moved,
            "followup_ally": followup_ally_name,
        }

    def use_skill(self, actor: Combatant, skill: SkillEntry, target: Combatant) -> bool:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return False
        avail = actor.sheet.skill_status(skill, current_sp=actor.sp)
        if avail.gated:
            req_txt = f"{avail.stat_name} {avail.min_rank} Rank" if avail.min_rank else avail.stat_name
            self.add_log(f"{skill.name} is locked (requires {req_txt}).")
            return False
        if not avail.affordable or actor.sp < skill.sp_cost:
            self.add_log(f"Not enough SP for {skill.name} (needs {skill.sp_cost} SP, has {actor.sp}/{MAX_SP})!")
            return False

        opponents = self.enemy_units if actor.is_player else self.player_units
        if skill.pattern is not None:
            tiles = set(self.skill_target_tiles(actor, skill, target))
            hit_targets = [o for o in opponents if (o.x, o.y) in tiles]
            if not hit_targets:
                self.add_log(f"No target inside {skill.name}'s area.")
                return False
        elif skill.base_action in ("Buff", "Heal", "Dash"):
            hit_targets = []
        else:
            max_rng = self.skill_range(skill)
            if not self.in_range(actor, target, max_rng):
                self.add_log(f"{target.name} out of {skill.name} range ({max_rng}).")
                return False
            if skill.base_action == "Area Burst":
                hit_targets = [o for o in opponents if manhattan(target.x, target.y, o.x, o.y) <= 1]
            else:
                hit_targets = [target]

        actor.spend_sp(skill.sp_cost)
        sk_prom, aff_prom, cstat_prom = actor.sheet.record_skill_mastery(skill)
        if sk_prom:
            self.add_log(f"{skill.name} reached {skill.rank} Rank!")
        if aff_prom and skill.affinity:
            aff_entry = actor.sheet.get_affinity(skill.affinity)
            if aff_entry:
                self.add_log(f"{aff_entry.name} Affinity reached {aff_entry.rank} Rank!")
        if cstat_prom:
            cstat_entry = actor.sheet.resolve_skill_cost_stat(skill)
            if cstat_entry:
                self.add_log(f"{cstat_entry.name} reached {cstat_entry.rank} Rank!")

        if hit_targets and (actor.is_player or target.is_player):
            if skill.base_action == "Projectile" and (self.defer_projectile_clash or self.defer_all_clashes):
                self._initiate_clash(actor, skill, target, hit_targets, clash_kind="footwork")
                return True
            if skill.base_action == "Strike" and self.defer_all_clashes:
                self._initiate_clash(actor, skill, target, hit_targets, clash_kind="blade_lock")
                return True
            if skill.base_action == "Area Burst" and self.defer_all_clashes:
                self._initiate_clash(actor, skill, target, hit_targets, clash_kind="elemental_seal")
                return True

        if skill.base_action in ("Buff", "Dash"):
            actor.guarding = True
            self.attack_events.append({
                "attacker_id": actor.id,
                "targets": [(actor.id, actor.x, actor.y, 0, False)],
                "banner": f"{actor.name} invokes {skill.name}.",
                "style": skill.base_action,
                "affinity": skill.affinity,
            })
            xp_note = " (+10 XP)" if actor.is_player else ""
            self.add_log(f"{actor.name} used {skill.name}!{xp_note}")
            self._award_xp(actor, 10)
            return True

        if skill.base_action == "Heal":
            hp = actor.sheet.get_stat("hp")
            healed = int(hp.capacity_units * 0.25) if hp else 0
            if hp:
                hp.restore(hp.capacity_units * 0.25)
            self.attack_events.append({
                "attacker_id": actor.id,
                "targets": [(actor.id, actor.x, actor.y, -healed, False)],
                "banner": f"{actor.name} casts {skill.name}!",
                "style": "Heal",
                "affinity": skill.affinity,
            })
            xp_note = " (+10 XP)" if actor.is_player else ""
            self.add_log(f"{actor.name} used {skill.name} and recovered HP!{xp_note}")
            self._award_xp(actor, 10)
            return True

        base_power = self._skill_base_power(actor, skill)

        total_hits = []
        hit_events: list[tuple[str, int, int, int, bool]] = []
        for tgt in hit_targets:
            raw, is_crit = self._compute_skill_raw(actor, skill, tgt, base_power)
            dmg = self._apply_damage(actor, tgt, raw)
            hit_events.append((tgt.id, tgt.x, tgt.y, int(dmg), is_crit))
            crit_tag = " CRIT!" if is_crit else ""
            total_hits.append(f"{tgt.name} ({int(dmg)}{crit_tag})")
            if not tgt.is_alive:
                self.add_log(f"{tgt.name} defeated!")
            if tgt.is_player:
                self._award_xp(tgt, 10)

        self.attack_events.append({
            "attacker_id": actor.id,
            "targets": hit_events,
            "banner": f"{actor.name} triggers {skill.name}.",
            "style": skill.pattern or skill.base_action,
            "affinity": skill.affinity,
        })

        xp_note = " (+15 XP)" if actor.is_player else ""
        self.add_log(f"{actor.name} used {skill.name} -> {', '.join(total_hits)}!{xp_note}")
        self._award_xp(actor, 15)
        self._check_battle_end()
        return True

    def guard(self, actor: Combatant) -> None:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return
        actor.guarding = True
        sp_gain = actor.gain_sp(2)
        rest_note = f"+{sp_gain} SP ({actor.sp}/{MAX_SP}), "
        xp_note = ", +10 XP" if actor.is_player else ""
        self.add_log(f"{actor.name} rested ({rest_note}half dmg{xp_note}).")
        self._award_xp(actor, 10)

    def rest(self, actor: Combatant) -> None:
        """Rest on turn: recover +2 SP, brace for half damage, and end turn."""
        self.guard(actor)

    def use_item(self, actor: Combatant, item_id: str) -> bool:
        """Consume a party item on `actor`."""
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return False
        item = next((it for it in self.items if it.id == item_id), None)
        if item is None or item.quantity <= 0:
            self.add_log("No charges left for that item.")
            return False

        if item.stat_id == "moves":
            bonus = max(1, int(round(item.restore_ratio)))
            actor.moves_left += bonus
            item.quantity -= 1
            self.add_log(f"{actor.name} used {item.name} (+{bonus} Move tiles)!")
            return True

        if item.stat_id == "sp":
            gained = actor.gain_sp(max(1, int(round(item.restore_ratio))))
            item.quantity -= 1
            self.add_log(f"{actor.name} used {item.name} (+{gained} SP -> {actor.sp}/{MAX_SP})!")
            return True

        target_stat_id = item.stat_id
        if target_stat_id == "class":
            if not actor.sheet.class_stats:
                return False
            target_stat_id = actor.sheet.class_stats[0].id
        stat = actor.sheet.get_stat(target_stat_id)
        if stat is None or not stat.is_pooled:
            return False

        amount = stat.capacity_units * item.restore_ratio
        stat.restore(amount)
        if target_stat_id == "hp":
            actor.sheet._refresh_condition()
        item.quantity -= 1
        self.add_log(f"{actor.name} used {item.name} (+{int(amount)} {stat.name})!")
        return True

    def analyze(self, actor: Combatant, target: Combatant) -> None:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return
        target.analyzed = True
        xp_note = ", +10 XP" if actor.is_player else ""
        self.add_log(f"{actor.name} analyzed {target.name} (+25% dmg, +15% Crit{xp_note}).")
        self._award_xp(actor, 10)

    def end_turn(self) -> None:
        if self.phase != "combat" or self.finished:
            return
        for _ in range(len(self.turn_order)):
            self.turn_index = (self.turn_index + 1) % len(self.turn_order)
            if self.turn_index == 0:
                self.round_num += 1
            if self.active_combatant.is_alive:
                self.active_combatant.guarding = False
                self.active_combatant.reset_moves()
                self.active_combatant.gain_sp(1)
                break

    def _monster_usable_attacks(self, actor: Combatant, target: Combatant) -> list[tuple[str, SkillEntry | None]]:
        options: list[tuple[str, SkillEntry | None]] = []
        if self.in_range(actor, target, 1):
            options.append(("basic", None))
        for sk in actor.sheet.skills:
            avail = actor.sheet.skill_status(sk, current_sp=actor.sp)
            if avail.gated or not avail.affordable:
                continue
            if sk.base_action in ("Buff", "Heal", "Dash"):
                options.append(("skill", sk))
            elif sk.pattern is not None:
                if (target.x, target.y) in self.skill_target_tiles(actor, sk, target):
                    options.append(("skill", sk))
            elif self.in_range(actor, target, self.skill_range(sk)):
                options.append(("skill", sk))
        return options

    def _step_toward(self, actor: Combatant, target: Combatant) -> bool:
        candidates: list[tuple[int, int]] = []
        if target.x != actor.x:
            candidates.append((1 if target.x > actor.x else -1, 0))
        if target.y != actor.y:
            candidates.append((0, 1 if target.y > actor.y else -1))
        for dx, dy in candidates:
            if self.can_move_to(actor, actor.x + dx, actor.y + dy):
                return self.move_step(actor, dx, dy)
        return False

    def run_enemy_turn(self) -> None:
        actor = self.active_combatant
        if self.phase != "combat" or self.finished or actor.is_player:
            return
        target = self.nearest_opponent(actor)
        if target is None:
            return
        if actor.is_dummy:
            if self.in_range(actor, target, 1):
                raw = 18.0
                dmg = self._apply_damage(actor, target, raw)
                self.add_log(f"Dummy counter-tapped {target.name} for {int(dmg)} (+10 XP).")
                self._award_xp(target, 10)
                self._check_battle_end()
            else:
                self.add_log("Dummy holds still (step adjacent to test HP/Def).")
        else:
            usable = self._monster_usable_attacks(actor, target)
            offensive = [
                opt for opt in usable
                if not (opt[0] == "skill" and opt[1].base_action in ("Buff", "Heal", "Dash"))
            ]
            if not offensive or (not self.in_range(actor, target, 1) and self.rng.random() < 0.65):
                while actor.moves_left > 0:
                    if self.in_range(actor, target, 1):
                        break
                    if not self._step_toward(actor, target):
                        break
                target = self.nearest_opponent(actor) or target
                usable = self._monster_usable_attacks(actor, target)

            choices = list(usable) + [("guard", None)]
            kind, skill = self.rng.choice(choices)
            if kind == "basic":
                self.basic_attack(actor, target)
            elif kind == "skill" and skill is not None:
                self.use_skill(actor, skill, target)
                if self.pending_clash is not None:
                    self.pending_clash.ended_enemy_turn = True
                    return
            else:
                self.guard(actor)
        if not self.finished:
            self.end_turn()
