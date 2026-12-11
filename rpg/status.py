"""Character status model, 7-star scale, proficiency progression, affinities, and skills (no pygame).

Follows the planning document:
    Character = Class + Stats + Affinities + Skills
All stats, affinities, and skill costs share the same 7-star logarithmic scale
(each star is 100x the previous star).

Proficiency & Star Cap rule:
- Each stat tracks its current `star` (1..7) and `proficiency` (0%..100%).
- Using a stat raises its proficiency within its current star.
- Once proficiency reaches 100%, it stops increasing and will NOT auto-jump
  to the next star until an upgrade quest promotes it via `upgrade_star()`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import random

from .settings import DATA_DIR

MIN_STAR = 0
MAX_STARS = 5
STAR_RATIO = 5


def star_capacity(star: int) -> float:
    """Full 100% capacity in base units for `star` (0★=100, 1★=1000, ..., 5★=625,000)."""
    if not MIN_STAR <= star <= MAX_STARS:
        raise ValueError(f"Star level must be between {MIN_STAR} and {MAX_STARS}, got {star}")
    if star == 0:
        return 100.0
    return float(200 * (STAR_RATIO ** star))


def to_base_units(star: int, percent: float) -> float:
    """Convert a (star, percent) reading to underlying base units.

    0★ spans 0..100 units (so 0★ 10% = 10 units).
    Each star 1..5 scales by 5x at 0%: 1★ 0% = 500 (50 casts of 0★ 10%),
    2★ 0% = 2,500, ..., 5★ 0% = 312,500, and fills +100% up to 2x its base.
    """
    if not MIN_STAR <= star <= MAX_STARS:
        raise ValueError(f"Star level must be between {MIN_STAR} and {MAX_STARS}, got {star}")
    if percent < 0:
        raise ValueError(f"Percent cannot be negative, got {percent}")
    if star == 0:
        return float(percent)
    base = 100.0 * (STAR_RATIO ** star)
    return base * (1.0 + percent / 100.0)


def from_base_units(units: float) -> tuple[int, float]:
    """Convert underlying base units into (star, percent) on the 0..5 star scale."""
    if units <= 0:
        return (0, 0.0)
    if units <= 100.0:
        return (0, float(units))
    for star in range(1, MAX_STARS + 1):
        base = 100.0 * (STAR_RATIO ** star)
        top = base * 2.0
        if units < base:
            return (star - 1, 100.0)
        if units <= top or star == MAX_STARS:
            pct = ((units / base) - 1.0) * 100.0
            if star == MAX_STARS:
                pct = min(pct, 100.0)
            return (star, pct)
    return (MAX_STARS, 100.0)


def format_percent(percent: float) -> str:
    """Format a star percentage concisely without losing small non-zero values."""
    if percent <= 0:
        return "0%"
    if percent < 0.1:
        return "<0.1%"
    rounded = round(percent)
    if abs(percent - rounded) < 0.05:
        return f"{rounded}%"
    return f"{percent:.1f}%"


def format_star(star: int, percent: float) -> str:
    """Format a (star, percent) pair as e.g. '3★ 25%'."""
    return f"{star}★ {format_percent(percent)}"


def format_units(units: float) -> str:
    """Format raw base units as star + percent."""
    star, pct = from_base_units(units)
    return format_star(star, pct)


@dataclass
class StatEntry:
    id: str
    name: str
    description: str
    capacity_units: float = 0.0
    current_units: float | None = None
    category: str = "fixed"        # "fixed", "class", or "hidden"
    unlocked: bool = True
    star: int | None = None
    proficiency: float | None = None
    training_hint: str = ""

    def __post_init__(self) -> None:
        if self.star is None or self.proficiency is None:
            s, p = from_base_units(self.capacity_units)
            self.star = s if self.star is None else self.star
            self.proficiency = p if self.proficiency is None else self.proficiency
        self.proficiency = max(0.0, min(100.0, float(self.proficiency)))
        self.capacity_units = to_base_units(self.star, self.proficiency)

    @property
    def is_pooled(self) -> bool:
        return self.current_units is not None

    @property
    def star_and_percent(self) -> tuple[int, float]:
        assert self.star is not None and self.proficiency is not None
        return (self.star, self.proficiency)

    @property
    def current_star_and_percent(self) -> tuple[int, float]:
        if self.current_units is None:
            return self.star_and_percent
        return from_base_units(self.current_units)

    @property
    def proficiency_ratio(self) -> float:
        """Progress (0..1) within the current star toward the 100% upgrade threshold."""
        assert self.proficiency is not None
        return max(0.0, min(1.0, self.proficiency / 100.0))

    @property
    def remaining_to_upgrade(self) -> float:
        """Percentage points remaining before this stat reaches 100% and awaits a quest."""
        assert self.proficiency is not None
        return max(0.0, 100.0 - self.proficiency)

    @property
    def is_upgrade_ready(self) -> bool:
        """True when capped at 100% of current star and eligible for an upgrade quest."""
        assert self.star is not None and self.proficiency is not None
        return self.unlocked and self.proficiency >= 100.0 - 1e-9 and self.star < MAX_STARS

    @property
    def is_maxed(self) -> bool:
        assert self.star is not None and self.proficiency is not None
        return self.star >= MAX_STARS and self.proficiency >= 100.0 - 1e-9

    @property
    def pool_ratio(self) -> float:
        if self.current_units is None:
            return self.proficiency_ratio
        if self.capacity_units <= 0:
            return 0.0
        return max(0.0, min(1.0, self.current_units / self.capacity_units))

    def has_capacity(self, cost_units: float) -> bool:
        """Natural gating: total capacity must be at least the action's cost."""
        return self.capacity_units + 1e-9 >= cost_units

    def can_afford(self, cost_units: float) -> bool:
        if not self.has_capacity(cost_units):
            return False
        if self.current_units is None:
            return True
        return self.current_units + 1e-9 >= cost_units

    def casts_available(self, cost_units: float) -> int:
        if cost_units <= 0 or not self.has_capacity(cost_units):
            return 0
        available = self.capacity_units if self.current_units is None else self.current_units
        return max(0, int((available + 1e-9) // cost_units))

    def spend(self, cost_units: float) -> bool:
        if not self.can_afford(cost_units):
            return False
        if self.current_units is not None:
            self.current_units = max(0.0, self.current_units - cost_units)
        return True

    def restore(self, amount_units: float | None = None) -> None:
        if self.current_units is None:
            return
        if amount_units is None:
            self.current_units = self.capacity_units
        else:
            self.current_units = min(self.capacity_units, self.current_units + amount_units)

    def gain_proficiency(self, delta_percent: float) -> float:
        """Raise proficiency within the current star, capping strictly at 100%.

        Does NOT jump to the next star; an upgrade quest must call `upgrade_star()`.
        Returns the actual percentage points gained.
        """
        assert self.star is not None and self.proficiency is not None
        if not self.unlocked or delta_percent <= 0 or self.proficiency >= 100.0 - 1e-9:
            return 0.0

        old_cap = self.capacity_units
        new_prof = min(100.0, self.proficiency + delta_percent)
        gained = new_prof - self.proficiency
        self.proficiency = new_prof
        self.capacity_units = to_base_units(self.star, self.proficiency)

        if self.current_units is not None:
            headroom = max(0.0, self.capacity_units - old_cap)
            self.current_units = min(self.capacity_units, self.current_units + headroom)
        return gained

    def upgrade_star(self) -> bool:
        """Promote to the next star after reaching 100% (used by upgrade quests)."""
        if not self.is_upgrade_ready:
            return False
        assert self.star is not None
        old_cap = self.capacity_units
        self.star += 1
        self.proficiency = 0.0
        self.capacity_units = to_base_units(self.star, self.proficiency)
        if self.current_units is not None:
            headroom = max(0.0, self.capacity_units - old_cap)
            self.current_units = min(self.capacity_units, self.current_units + headroom)
        return True


@dataclass
class AffinityEntry:
    id: str
    name: str
    identity: str
    color: tuple[int, int, int]
    units: float = 0.0
    opposing: str | None = None
    is_primary: bool = False
    is_fusion: bool = False
    ingredients: tuple[str, ...] = ()
    unlocked: bool = True

    @property
    def star_and_percent(self) -> tuple[int, float]:
        return from_base_units(self.units)


@dataclass
class SkillEntry:
    id: str
    name: str
    base_action: str
    cost_stat: str
    cost_star: int
    cost_percent: float
    affinity: str | None
    modifiers: tuple[str, ...]
    description: str
    pattern: str | None = None
    range_override: int | None = None

    @property
    def cost_units(self) -> float:
        return to_base_units(self.cost_star, self.cost_percent)

    @property
    def cost_label(self) -> str:
        return format_star(self.cost_star, self.cost_percent)


@dataclass(frozen=True)
class SkillAvailability:
    gated: bool
    affordable: bool
    casts_possible: int
    stat_name: str


@dataclass(frozen=True)
class LevelUpResult:
    new_level: int
    stat_gains: dict[str, float]


def xp_for_level(level: int) -> int:
    """XP required to advance from `level` to `level + 1`."""
    return 100 + max(0, level - 1) * 50


@dataclass(frozen=True)
class ClassSummary:
    id: str
    name: str
    role: str
    summary: str
    leans_on: tuple[str, ...]
    class_stat_name: str
    primary_affinity: str


def list_classes(data_dir: Path = DATA_DIR) -> list[ClassSummary]:
    """Return all available classes from data/classes.json in definition order."""
    data = json.loads((data_dir / "classes.json").read_text(encoding="utf-8"))
    result: list[ClassSummary] = []
    for cid, cfg in data["classes"].items():
        cstat = cfg["class_stats"][0]["name"] if cfg.get("class_stats") else "-"
        result.append(
            ClassSummary(
                id=cid,
                name=cfg["name"],
                role=cfg["role"],
                summary=cfg.get("summary", cfg["role"]),
                leans_on=tuple(cfg.get("leans_on", ())),
                class_stat_name=cstat,
                primary_affinity=cfg["primary_affinity"],
            )
        )
    return result


def _roll_star_and_percent(lo: dict, hi: dict, rng: random.Random) -> tuple[int, float]:
    """Roll a clean (star, percent) uniformly in base units between `lo` and `hi`."""
    min_u = to_base_units(lo["star"], lo["percent"])
    max_u = to_base_units(hi["star"], hi["percent"])
    raw = rng.uniform(min_u, max_u)
    star, pct = from_base_units(raw)
    clean_pct = float(max(1, min(100, round(pct))))
    return (star, clean_pct)


def _roll_units(lo: dict, hi: dict, rng: random.Random) -> float:
    star, pct = _roll_star_and_percent(lo, hi, rng)
    return to_base_units(star, pct)


@dataclass
class CharacterSheet:
    name: str
    class_id: str
    class_name: str
    role: str
    leans_on: tuple[str, ...]
    primary_affinity: str
    gender: str = "male"
    fixed_stats: list[StatEntry] = field(default_factory=list)
    class_stats: list[StatEntry] = field(default_factory=list)
    hidden_stats: list[StatEntry] = field(default_factory=list)
    affinities: list[AffinityEntry] = field(default_factory=list)
    fusion_affinities: list[AffinityEntry] = field(default_factory=list)
    skills: list[SkillEntry] = field(default_factory=list)
    condition: str = "Ready"
    level: int = 1
    xp: int = 0
    pending_training: dict[str, float] = field(default_factory=dict)

    @property
    def xp_to_next_level(self) -> int:
        return xp_for_level(self.level)

    @property
    def xp_ratio(self) -> float:
        req = self.xp_to_next_level
        return max(0.0, min(1.0, self.xp / req)) if req > 0 else 1.0

    def all_stats(self, include_locked: bool = False) -> list[StatEntry]:
        stats = list(self.fixed_stats) + list(self.class_stats)
        for stat in self.hidden_stats:
            if include_locked or stat.unlocked:
                stats.append(stat)
        return stats

    def visible_stats(self) -> list[StatEntry]:
        """Fixed + class stats + unlocked hidden stats (locked ones stay hidden)."""
        return self.all_stats(include_locked=False)

    def visible_affinities(self) -> list[AffinityEntry]:
        """Base affinities + unlocked fusion affinities."""
        visible = list(self.affinities)
        visible.extend(a for a in self.fusion_affinities if a.unlocked)
        return visible

    def get_stat(self, stat_id: str) -> StatEntry | None:
        for stat in self.all_stats(include_locked=True):
            if stat.id == stat_id and stat.unlocked:
                return stat
        return None

    def get_affinity(self, affinity_id: str) -> AffinityEntry | None:
        for aff in self.visible_affinities():
            if aff.id == affinity_id:
                return aff
        return None

    def skill_status(self, skill: SkillEntry) -> SkillAvailability:
        stat = self.get_stat(skill.cost_stat)
        if stat is None:
            return SkillAvailability(
                gated=True, affordable=False, casts_possible=0,
                stat_name=skill.cost_stat.title(),
            )
        cost = skill.cost_units
        return SkillAvailability(
            gated=not stat.has_capacity(cost),
            affordable=stat.can_afford(cost),
            casts_possible=stat.casts_available(cost),
            stat_name=stat.name,
        )

    # -- Stat proficiency & level-up progression ------------------------------
    def gain_stat_proficiency(self, stat_id: str, delta_percent: float) -> float:
        stat = self.get_stat(stat_id)
        if stat is None:
            return 0.0
        return stat.gain_proficiency(delta_percent)

    def upgrade_stat_star(self, stat_id: str) -> bool:
        """Promote a stat to the next star (to be invoked by stat upgrade quests)."""
        stat = self.get_stat(stat_id)
        if stat is None:
            return False
        return stat.upgrade_star()

    def _queue_training(
        self,
        stat_id: str,
        effort_units: float,
        scale: float = 4.0,
        min_weight: float = 0.5,
        max_weight: float = 10.0,
    ) -> float:
        """Record battle usage so the stat grows when the character levels up."""
        stat = self.get_stat(stat_id)
        if stat is None or stat.proficiency is None or stat.proficiency >= 100.0 - 1e-9:
            return 0.0
        ratio = effort_units / max(stat.capacity_units, 1e-6)
        weight = max(min_weight, min(max_weight, ratio * scale))
        self.pending_training[stat_id] = self.pending_training.get(stat_id, 0.0) + weight
        return weight

    def gain_xp(self, amount: int) -> list[LevelUpResult]:
        """Add battle XP and apply stat growth only when leveling up."""
        if amount <= 0:
            return []
        self.xp += int(amount)
        level_ups: list[LevelUpResult] = []
        while self.xp >= self.xp_to_next_level:
            self.xp -= self.xp_to_next_level
            self.level += 1
            gains = self._apply_level_up_growth()
            level_ups.append(LevelUpResult(new_level=self.level, stat_gains=gains))
        return level_ups

    def _apply_level_up_growth(self) -> dict[str, float]:
        weights = {
            sid: w for sid, w in self.pending_training.items()
            if w > 0 and (st := self.get_stat(sid)) is not None and not st.is_upgrade_ready and not st.is_maxed
        }
        if not weights:
            # Fallback if a level-up occurred without recorded battle actions
            fallback_ids = [s.lower() for s in self.leans_on] + ["hp", "stamina"]
            for sid in fallback_ids:
                st = self.get_stat(sid)
                if st is not None and not st.is_upgrade_ready and not st.is_maxed:
                    weights[sid] = weights.get(sid, 0.0) + 1.0

        total_w = sum(weights.values())
        gains: dict[str, float] = {}
        if total_w > 0:
            level_budget = 14.0
            for sid, w in weights.items():
                delta = max(1.0, min(10.0, (w / total_w) * level_budget))
                actual = self.gain_stat_proficiency(sid, delta)
                if actual > 0:
                    gains[sid] = actual
        self.pending_training.clear()
        return gains

    def _refresh_condition(self) -> None:
        hp = self.get_stat("hp")
        if hp is None or hp.current_units is None:
            self.condition = "Ready"
            return
        if hp.current_units <= 1e-9:
            self.condition = "Defeated"
        elif hp.pool_ratio < 0.35:
            self.condition = "Wounded"
        else:
            self.condition = "Ready"

    def record_damage_taken(
        self,
        damage_units: float,
        mitigated_units: float = 0.0,
    ) -> dict[str, float]:
        """Taking hits consumes HP and queues HP + Defence growth for level-up."""
        if damage_units <= 0 and mitigated_units <= 0:
            return {}
        hp = self.get_stat("hp")
        if hp is not None and hp.current_units is not None and damage_units > 0:
            hp.current_units = max(0.0, hp.current_units - damage_units)
        self._refresh_condition()

        queued: dict[str, float] = {}
        if damage_units > 0:
            w_hp = self._queue_training("hp", damage_units, scale=5.0)
            if w_hp > 0:
                queued["hp"] = w_hp
        w_def = self._queue_training(
            "defence", damage_units + mitigated_units * 1.5, scale=5.0
        )
        if w_def > 0:
            queued["defence"] = w_def
        return queued

    def record_physical_attack(
        self,
        stamina_cost_units: float,
        damage_dealt_units: float | None = None,
    ) -> dict[str, float]:
        """Physical attacks spend Stamina and queue Might + Stamina growth for level-up."""
        stamina = self.get_stat("stamina")
        if stamina is not None and stamina_cost_units > 0:
            if not stamina.spend(stamina_cost_units):
                return {}

        queued: dict[str, float] = {}
        might = self.get_stat("might")
        effort = (
            damage_dealt_units
            if damage_dealt_units is not None
            else (might.capacity_units * 0.25 if might else stamina_cost_units)
        )
        w_might = self._queue_training("might", effort, scale=4.5)
        if w_might > 0:
            queued["might"] = w_might
        w_sta = self._queue_training("stamina", max(stamina_cost_units, 0.1), scale=5.0)
        if w_sta > 0:
            queued["stamina"] = w_sta
        return queued

    def record_special_attack(
        self,
        cost_stat_id: str,
        cost_units: float = 0.0,
        power_units: float | None = None,
    ) -> dict[str, float]:
        """Class/special attacks spend pool and queue class stat + Sense growth."""
        pool = self.get_stat(cost_stat_id)
        if pool is None:
            return {}
        if cost_units > 0 and not pool.spend(cost_units):
            return {}

        queued: dict[str, float] = {}
        w_cls = self._queue_training(
            cost_stat_id, max(cost_units, pool.capacity_units * 0.1), scale=5.0
        )
        if w_cls > 0:
            queued[cost_stat_id] = w_cls
        sense = self.get_stat("sense")
        effort = power_units if power_units is not None else (sense.capacity_units * 0.15 if sense else 1.0)
        w_sense = self._queue_training("sense", effort, scale=2.5, max_weight=4.0)
        if w_sense > 0:
            queued["sense"] = w_sense
        return queued

    def record_dodge(self, threat_units: float | None = None) -> dict[str, float]:
        """Evading attacks queues Agility growth for level-up."""
        agility = self.get_stat("agility")
        effort = threat_units if threat_units is not None else (agility.capacity_units * 0.25 if agility else 1.0)
        w_agi = self._queue_training("agility", effort, scale=4.5)
        return {"agility": w_agi} if w_agi > 0 else {}

    def record_board_move(self, stamina_cost_units: float) -> dict[str, float]:
        """Board battle movement costs Stamina and queues Stamina growth for level-up."""
        stamina = self.get_stat("stamina")
        if stamina is None or stamina_cost_units <= 0:
            return {}
        if not stamina.spend(stamina_cost_units):
            return {}
        w_sta = self._queue_training("stamina", stamina_cost_units, scale=12.0, min_weight=0.5)
        return {"stamina": w_sta} if w_sta > 0 else {}

    def record_sense_use(self, difficulty_units: float | None = None) -> dict[str, float]:
        """Spotting traps, weaknesses, or hidden clues queues Sense growth."""
        sense = self.get_stat("sense")
        effort = difficulty_units if difficulty_units is not None else (sense.capacity_units * 0.25 if sense else 1.0)
        w_sense = self._queue_training("sense", effort, scale=4.5)
        return {"sense": w_sense} if w_sense > 0 else {}

    def record_guard(self, brace_units: float = 10.0) -> dict[str, float]:
        """Guarding queues Defence (and Guard class stat if present) for level-up."""
        queued: dict[str, float] = {}
        w_def = self._queue_training("defence", brace_units, scale=4.5)
        if w_def > 0:
            queued["defence"] = w_def
        if self.get_stat("guard") is not None:
            w_guard = self._queue_training("guard", brace_units, scale=4.5)
            if w_guard > 0:
                queued["guard"] = w_guard
        return queued

    def record_class_action(self, cost_stat_id: str, cost_units: float) -> dict[str, float]:
        """Using class-specific abilities queues growth for that class stat."""
        pool = self.get_stat(cost_stat_id)
        if pool is None:
            return {}
        if cost_units > 0 and not pool.spend(cost_units):
            return {}
        w = self._queue_training(cost_stat_id, max(cost_units, pool.capacity_units * 0.1), scale=5.0)
        return {cost_stat_id: w} if w > 0 else {}

    def unlock_hidden_stat(self, stat_id: str) -> bool:
        for stat in self.hidden_stats:
            if stat.id == stat_id:
                if stat.unlocked:
                    return False
                stat.unlocked = True
                stat.star = 1
                stat.proficiency = 0.0
                stat.capacity_units = to_base_units(1, 0.0)
                if stat.is_pooled:
                    stat.current_units = stat.capacity_units
                return True
        return False

    def unlock_fusion(self, fusion_id: str) -> bool:
        for fusion in self.fusion_affinities:
            if fusion.id == fusion_id:
                if fusion.unlocked:
                    return False
                fusion.unlocked = True
                fusion.units = max(fusion.units, to_base_units(1, 0.0))
                return True
        return False

    @classmethod
    def create_default(
        cls,
        class_id: str | None = None,
        name: str = "Avatar",
        gender: str = "male",
        data_dir: Path = DATA_DIR,
    ) -> "CharacterSheet":
        return cls._build(
            class_id=class_id, name=name, gender=gender,
            rng=None, data_dir=data_dir,
        )

    @classmethod
    def roll_for_class(
        cls,
        class_id: str,
        gender: str = "male",
        name: str = "Avatar",
        rng: random.Random | None = None,
        data_dir: Path = DATA_DIR,
    ) -> "CharacterSheet":
        """Create a character with role-weighted random stats and affinities."""
        return cls._build(
            class_id=class_id, name=name, gender=gender,
            rng=rng or random.Random(), data_dir=data_dir,
        )

    @classmethod
    def _build(
        cls,
        class_id: str | None,
        name: str,
        gender: str,
        rng: random.Random | None,
        data_dir: Path,
    ) -> "CharacterSheet":
        norm_gender = gender.lower()
        if norm_gender not in ("male", "female"):
            raise ValueError(f"Gender must be 'male' or 'female', got {gender!r}")

        classes_data = json.loads((data_dir / "classes.json").read_text(encoding="utf-8"))
        affinities_data = json.loads((data_dir / "affinities.json").read_text(encoding="utf-8"))
        skills_data = json.loads((data_dir / "skills.json").read_text(encoding="utf-8"))["skills"]

        chosen_id = class_id or classes_data["default_class"]
        class_cfg = classes_data["classes"][chosen_id]
        stat_ranges = class_cfg.get("stat_ranges", {})

        fixed_stats: list[StatEntry] = []
        for sdef in classes_data["fixed_stat_definitions"]:
            sid = sdef["id"]
            if rng is not None and sid in stat_ranges:
                star, pct = _roll_star_and_percent(stat_ranges[sid]["min"], stat_ranges[sid]["max"], rng)
            else:
                init = class_cfg["starting_stats"][sid]
                star, pct = init["star"], float(init["percent"])
            cap = to_base_units(star, pct)
            fixed_stats.append(
                StatEntry(
                    id=sid,
                    name=sdef["name"],
                    description=sdef["description"],
                    capacity_units=cap,
                    current_units=cap if sdef["pooled"] else None,
                    category="fixed",
                    unlocked=True,
                    star=star,
                    proficiency=pct,
                    training_hint=sdef.get("training_hint", ""),
                )
            )

        class_stats: list[StatEntry] = []
        for cdef in class_cfg["class_stats"]:
            if rng is not None and "min" in cdef and "max" in cdef:
                star, pct = _roll_star_and_percent(cdef["min"], cdef["max"], rng)
            else:
                star, pct = cdef["star"], float(cdef["percent"])
            cap = to_base_units(star, pct)
            class_stats.append(
                StatEntry(
                    id=cdef["id"],
                    name=cdef["name"],
                    description=cdef["description"],
                    capacity_units=cap,
                    current_units=cap if cdef["pooled"] else None,
                    category="class",
                    unlocked=True,
                    star=star,
                    proficiency=pct,
                    training_hint=cdef.get("training_hint", ""),
                )
            )

        hidden_stats: list[StatEntry] = []
        for hdef in class_cfg["hidden_stats"]:
            hidden_stats.append(
                StatEntry(
                    id=hdef["id"],
                    name=hdef["name"],
                    description=hdef["description"],
                    capacity_units=0.0,
                    current_units=0.0 if hdef["pooled"] else None,
                    category="hidden",
                    unlocked=False,
                    star=0,
                    proficiency=0.0,
                    training_hint=hdef.get("training_hint", ""),
                )
            )

        if rng is not None:
            preferred = class_cfg.get("preferred_affinities") or [class_cfg["primary_affinity"]]
            all_base_ids = [a["id"] for a in affinities_data["base"]]
            weights = [
                (4 if aid == preferred[0] else 3 if aid in preferred else 1)
                for aid in all_base_ids
            ]
            primary_aff = rng.choices(all_base_ids, weights=weights, k=1)[0]
            start_affs: dict[str, float] = {
                primary_aff: _roll_units({"star": 2, "percent": 8}, {"star": 2, "percent": 25}, rng)
            }
            others = [aid for aid in all_base_ids if aid != primary_aff]
            sec_count = rng.choice([1, 2])
            for sec_id in rng.sample(others, k=sec_count):
                start_affs[sec_id] = _roll_units(
                    {"star": 1, "percent": 20}, {"star": 1, "percent": 75}, rng
                )
        else:
            primary_aff = class_cfg["primary_affinity"]
            start_affs = {
                aid: to_base_units(vals["star"], vals["percent"])
                for aid, vals in class_cfg.get("starting_affinities", {}).items()
            }

        affinities: list[AffinityEntry] = []
        for adef in affinities_data["base"]:
            units = start_affs.get(adef["id"], 0.0)
            affinities.append(
                AffinityEntry(
                    id=adef["id"],
                    name=adef["name"],
                    identity=adef["identity"],
                    color=tuple(adef["color"]),
                    units=units,
                    opposing=adef.get("opposing"),
                    is_primary=(adef["id"] == primary_aff),
                    is_fusion=False,
                    unlocked=True,
                )
            )

        fusions: list[AffinityEntry] = []
        for fdef in affinities_data["fusions"]:
            fusions.append(
                AffinityEntry(
                    id=fdef["id"],
                    name=fdef["name"],
                    identity=fdef["identity"],
                    color=tuple(fdef["color"]),
                    units=0.0,
                    is_fusion=True,
                    ingredients=tuple(fdef["ingredients"]),
                    unlocked=False,
                )
            )

        skills: list[SkillEntry] = []
        for skill_id in class_cfg.get("starting_skills", []):
            sk = skills_data[skill_id]
            skills.append(
                SkillEntry(
                    id=skill_id,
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

        return cls(
            name=name,
            class_id=chosen_id,
            class_name=class_cfg["name"],
            role=class_cfg["role"],
            leans_on=tuple(class_cfg.get("leans_on", ())),
            primary_affinity=primary_aff,
            gender=norm_gender,
            fixed_stats=fixed_stats,
            class_stats=class_stats,
            hidden_stats=hidden_stats,
            affinities=affinities,
            fusion_affinities=fusions,
            skills=skills,
        )
