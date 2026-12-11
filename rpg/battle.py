"""Turn-based 8x8+ tactical board battle engine with strategy placement (no pygame).

Rules:
- Pre-battle Strategy Phase lets the player position all party members in the
  bottom half of the board to counter the visible enemy formation.
- Agility determines turn order across all party members and enemies.
- Moving 1 tile on the board costs Stamina and queues Stamina growth.
- Basic Attack costs 0★ 10% Stamina (50 casts at 1★ 0%), requires target in
  range 1, deals Might-based damage, and queues Might + Stamina growth.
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
    AffinityEntry,
    CharacterSheet,
    SkillEntry,
    StatEntry,
    format_percent,
    to_base_units,
)

BOARD_W = BATTLE_BOARD_W
BOARD_H = BATTLE_BOARD_H
MOVE_STAMINA_COST = to_base_units(0, 5)          # 5 units per tile
BASIC_ATTACK_STAMINA_COST = to_base_units(0, 10) # 10 units -> 50 casts at 1★ 0%
VICTORY_XP_BONUS = 60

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
    hp = sheet.get_stat("hp")
    agi = sheet.get_stat("agility")
    dfn = sheet.get_stat("defence")
    might = sheet.get_stat("might")
    if hp:
        hp.star, hp.proficiency = 1, 50.0
        hp.capacity_units = to_base_units(1, 50.0)
        hp.current_units = hp.capacity_units
    if agi:
        agi.star, agi.proficiency = 0, 20.0
        agi.capacity_units = to_base_units(0, 20.0)
    if dfn:
        dfn.star, dfn.proficiency = 0, 40.0
        dfn.capacity_units = to_base_units(0, 40.0)
    if might:
        might.star, might.proficiency = 0, 25.0
        might.capacity_units = to_base_units(0, 25.0)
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
        init = cfg["stats"][sid]
        cap = to_base_units(init["star"], init["percent"])
        fixed_stats.append(
            StatEntry(
                id=sid,
                name=sdef["name"],
                description=sdef["description"],
                capacity_units=cap,
                current_units=cap if sdef["pooled"] else None,
                category="fixed",
                unlocked=True,
                star=init["star"],
                proficiency=float(init["percent"]),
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
                units=to_base_units(1, 0.0) if is_prim else 0.0,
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
                cost_star=sk["cost_star"],
                cost_percent=sk["cost_percent"],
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
        leans_on=("Might", "Stamina"),
        primary_affinity=primary_aff,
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
    phase: str = field(init=False)

    def __post_init__(self) -> None:
        self._rebuild_turn_order()
        if self.start_in_placement:
            self.phase = "placement"
            self.add_log("Strategy Phase: Position your party, then Start Battle!")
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

    # -- Pre-battle Strategy Placement Phase ---------------------------------
    @property
    def player_deploy_min_y(self) -> int:
        return self.height // 2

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
            occupant.x, occupant.y = unit.x, unit.y
        unit.x, unit.y = x, y
        return True

    def begin_combat(self) -> None:
        if self.phase == "combat":
            return
        self.phase = "combat"
        self.round_num = 1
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

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def can_move_to(self, actor: Combatant, tx: int, ty: int) -> bool:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return False
        if not self.in_bounds(tx, ty) or manhattan(actor.x, actor.y, tx, ty) != 1:
            return False
        if self._occupied(tx, ty) is not None:
            return False
        sta = actor.sheet.get_stat("stamina")
        return sta is not None and sta.can_afford(MOVE_STAMINA_COST)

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
            changes = ", ".join(
                f"+{format_percent(v)} {k.title()}" for k, v in lv.stat_gains.items()
            )
            msg = f"LEVEL UP! {actor.name} Lv {lv.new_level}"
            if changes:
                msg += f": {changes}"
            self.add_log(msg)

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
        actor.sheet.record_board_move(MOVE_STAMINA_COST)
        actor.x, actor.y = tx, ty
        xp_note = ", +5 XP" if actor.is_player else ""
        self.add_log(f"{actor.name} moved to ({tx},{ty}) (-5 Sta{xp_note}).")
        self._award_xp(actor, 5)
        return True

    def in_range(self, attacker: Combatant, target: Combatant, max_range: int) -> bool:
        return manhattan(attacker.x, attacker.y, target.x, target.y) <= max_range

    def _apply_damage(
        self,
        attacker: Combatant,
        target: Combatant,
        raw_damage: float,
    ) -> float:
        dfn = target.sheet.get_stat("defence")
        def_u = dfn.capacity_units if dfn else 0.0
        mitigated = min(raw_damage * 0.75, def_u * 0.25)
        dmg = max(4.0, round(raw_damage - mitigated))
        if target.guarding:
            half = dmg * 0.5
            mitigated += half
            dmg = max(2.0, round(dmg - half))
        target.sheet.record_damage_taken(dmg, mitigated_units=mitigated)
        return dmg

    def basic_attack(self, attacker: Combatant, target: Combatant) -> bool:
        if self.phase != "combat" or self.finished or not attacker.is_alive or not target.is_alive:
            return False
        if not self.in_range(attacker, target, 1):
            self.add_log("Target out of range (must be adjacent).")
            return False

        might = attacker.sheet.get_stat("might")
        might_u = might.capacity_units if might else 10.0
        raw = might_u * 0.45 * (1.25 if target.analyzed else 1.0)
        queued = attacker.sheet.record_physical_attack(BASIC_ATTACK_STAMINA_COST, raw)
        if not queued and not attacker.sheet.get_stat("stamina").can_afford(BASIC_ATTACK_STAMINA_COST):
            self.add_log("Not enough Stamina for Basic Attack!")
            return False

        dmg = self._apply_damage(attacker, target, raw)
        xp_note = " (+15 XP)" if attacker.is_player else ""
        self.add_log(f"{attacker.name} hit {target.name} for {int(dmg)}!{xp_note}")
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

    def use_skill(self, actor: Combatant, skill: SkillEntry, target: Combatant) -> bool:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return False
        avail = actor.sheet.skill_status(skill)
        if avail.gated:
            self.add_log(f"{skill.name} is gated (capacity below {skill.cost_label}).")
            return False
        if not avail.affordable:
            self.add_log(f"Not enough {avail.stat_name} for {skill.name}!")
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
                # Hits primary target + any opponent adjacent to it
                hit_targets = [o for o in opponents if manhattan(target.x, target.y, o.x, o.y) <= 1]
            else:
                hit_targets = [target]

        if skill.cost_stat == "stamina":
            actor.sheet.record_physical_attack(skill.cost_units)
        else:
            actor.sheet.record_special_attack(skill.cost_stat, skill.cost_units)

        if skill.base_action in ("Buff", "Dash"):
            actor.guarding = True
            xp_note = " (+10 XP)" if actor.is_player else ""
            self.add_log(f"{actor.name} used {skill.name}!{xp_note}")
            self._award_xp(actor, 10)
            return True

        if skill.base_action == "Heal":
            hp = actor.sheet.get_stat("hp")
            if hp:
                hp.restore(hp.capacity_units * 0.25)
            xp_note = " (+10 XP)" if actor.is_player else ""
            self.add_log(f"{actor.name} used {skill.name} and recovered HP!{xp_note}")
            self._award_xp(actor, 10)
            return True

        might = actor.sheet.get_stat("might")
        might_u = might.capacity_units if might else 0.0
        if skill.pattern == "horizontal_slash":
            base_power = might_u * 0.65
        elif skill.pattern == "vertical_slash":
            base_power = might_u * 0.75
        else:
            cstat = actor.sheet.get_stat(skill.cost_stat)
            base_power = (cstat.capacity_units * 0.22 if cstat else 0.0) + might_u * 0.30

        total_hits = []
        for tgt in hit_targets:
            mult = self._affinity_multiplier(skill, tgt)
            raw = max(12.0, base_power * mult * (1.25 if tgt.analyzed else 1.0))
            dmg = self._apply_damage(actor, tgt, raw)
            total_hits.append(f"{tgt.name} ({int(dmg)})")
            if not tgt.is_alive:
                self.add_log(f"{tgt.name} defeated!")
            if tgt.is_player:
                self._award_xp(tgt, 10)

        xp_note = " (+15 XP)" if actor.is_player else ""
        self.add_log(f"{actor.name} used {skill.name} -> {', '.join(total_hits)}!{xp_note}")
        self._award_xp(actor, 15)
        self._check_battle_end()
        return True

    def guard(self, actor: Combatant) -> None:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return
        actor.guarding = True
        sta = actor.sheet.get_stat("stamina")
        if sta:
            sta.restore(to_base_units(0, 15))
        actor.sheet.record_guard()
        xp_note = ", +10 XP" if actor.is_player else ""
        self.add_log(f"{actor.name} guarded (+Stamina, half dmg{xp_note}).")
        self._award_xp(actor, 10)

    def analyze(self, actor: Combatant, target: Combatant) -> None:
        if self.phase != "combat" or self.finished or not actor.is_alive:
            return
        target.analyzed = True
        actor.sheet.record_sense_use()
        xp_note = ", +10 XP" if actor.is_player else ""
        self.add_log(f"{actor.name} analyzed {target.name} (+25% dmg{xp_note}).")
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
                break

    def _monster_usable_attacks(self, actor: Combatant, target: Combatant) -> list[tuple[str, SkillEntry | None]]:
        options: list[tuple[str, SkillEntry | None]] = []
        sta = actor.sheet.get_stat("stamina")
        if self.in_range(actor, target, 1) and sta and sta.can_afford(BASIC_ATTACK_STAMINA_COST):
            options.append(("basic", None))
        for sk in actor.sheet.skills:
            avail = actor.sheet.skill_status(sk)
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
                for _ in range(2):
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
            else:
                self.guard(actor)
        if not self.finished:
            self.end_turn()
