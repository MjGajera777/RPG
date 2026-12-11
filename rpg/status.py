"""Character status model: 0-100 stats, Luck crit %, F-S skill/affinity ranks, and level-up stat points.

Design rules:
- Stars are removed completely.
- Stats (`HP`, `Might`, `Agility`, `Defence`, `Luck`, Class stats, Hidden stats) range from 0 to 100.
- `Luck` directly determines Critical Hit chance in percent (0% to 100%).
- Rankings (`F`, `E`, `D`, `C`, `B`, `A`, `S`) apply ONLY to Skills and Elemental Affinities.
- Battle rewards XP; reaching XP thresholds levels up (max Lv 100) and grants +3 Stat Points
  to allocate manually toward any stat (0..100).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import random

from .settings import DATA_DIR

MIN_STAT_VALUE = 0
MAX_STAT_VALUE = 100
MAX_LEVEL = 100
STAT_POINTS_PER_LEVEL = 3
START_SP = 3
MAX_SP = 24

RANKS: tuple[str, ...] = ("F", "E", "D", "C", "B", "A", "S")


def rank_index(rank: str) -> int:
    """Return ordinal 0..6 for rank `'F'..'S'`, raising ValueError on invalid rank."""
    norm = rank.upper()
    if norm not in RANKS:
        raise ValueError(f"Rank must be one of {RANKS}, got {rank!r}")
    return RANKS.index(norm)


def format_percent(percent: float) -> str:
    """Format a percentage concisely without losing small non-zero values."""
    if percent <= 0:
        return "0%"
    if percent < 0.1:
        return "<0.1%"
    rounded = round(percent)
    if abs(percent - rounded) < 0.05:
        return f"{rounded}%"
    return f"{percent:.1f}%"


def format_rank(rank: str, proficiency: float = 0.0) -> str:
    """Format a skill/affinity rank string cleanly (e.g., 'C Rank (40%)')."""
    idx = rank_index(rank)
    if idx == len(RANKS) - 1 and proficiency >= 100.0 - 1e-9:
        return f"{RANKS[idx]} Rank (MAX)"
    return f"{RANKS[idx]} Rank ({format_percent(proficiency)})"


def _advance_rank_proficiency(rank: str, proficiency: float, delta_percent: float) -> tuple[str, float, float, bool]:
    """Advance proficiency within F..S ranks; returns `(new_rank, new_prof, gained, promoted)`."""
    idx = rank_index(rank)
    prof = max(0.0, min(100.0, float(proficiency)))
    if delta_percent <= 0:
        return (RANKS[idx], prof, 0.0, False)
    if idx >= len(RANKS) - 1 and prof >= 100.0 - 1e-9:
        return (RANKS[idx], 100.0, 0.0, False)

    total = prof + float(delta_percent)
    promoted = False
    start_score = idx * 100.0 + prof
    while total >= 100.0 - 1e-9 and idx < len(RANKS) - 1:
        total -= 100.0
        idx += 1
        promoted = True
    if idx >= len(RANKS) - 1:
        total = min(100.0, total)
    new_score = idx * 100.0 + total
    return (RANKS[idx], max(0.0, total), max(0.0, new_score - start_score), promoted)


@dataclass
class StatEntry:
    id: str
    name: str
    description: str
    value: int = 0
    max_value: int = MAX_STAT_VALUE
    pool_multiplier: int = 1
    current_units: float | None = None
    category: str = "fixed"        # "fixed", "class", or "hidden"
    unlocked: bool = True
    training_hint: str = ""
    rank_scaled: bool = False
    rank: str = "F"
    proficiency: float = 0.0

    def __post_init__(self) -> None:
        self.rank = RANKS[rank_index(self.rank)]
        self.proficiency = max(0.0, min(100.0, float(self.proficiency)))
        if self.rank_scaled:
            self._sync_value_from_rank()
        else:
            self.value = max(MIN_STAT_VALUE, min(self.max_value, int(round(self.value))))
        if self.current_units is not None:
            self.current_units = max(0.0, min(self.capacity_units, float(self.current_units)))

    def _sync_value_from_rank(self) -> None:
        """Compute clean numeric score (0..100) from F..S rank + proficiency %."""
        if not self.unlocked:
            self.value = 0
            return
        idx = rank_index(self.rank)
        self.value = min(100, int(round(12 + idx * 13 + self.proficiency * 0.13)))

    @property
    def capacity_units(self) -> float:
        """Battle pool / scalar capacity derived from `value` or affinity-like rank."""
        if self.rank_scaled:
            if not self.unlocked:
                return 0.0
            idx = rank_index(self.rank)
            return float(self.pool_multiplier * (10.0 + idx * 10.0 + self.proficiency * 0.10))
        return float(self.value * self.pool_multiplier)

    @property
    def proficiency_ratio(self) -> float:
        return max(0.0, min(1.0, self.proficiency / 100.0))

    @property
    def is_pooled(self) -> bool:
        return self.current_units is not None

    @property
    def value_ratio(self) -> float:
        if self.rank_scaled:
            return self.proficiency_ratio
        if self.max_value <= 0:
            return 0.0
        return max(0.0, min(1.0, self.value / self.max_value))

    @property
    def is_maxed(self) -> bool:
        if self.rank_scaled:
            return self.rank == "S" and self.proficiency >= 100.0 - 1e-9
        return self.value >= self.max_value

    def gain_proficiency(self, delta_percent: float) -> tuple[float, bool]:
        """Advance F..S rank proficiency on rank-scaled class/hidden stats."""
        if not self.rank_scaled or not self.unlocked:
            return (0.0, False)
        old_cap = self.capacity_units
        new_rank, new_prof, gained, promoted = _advance_rank_proficiency(
            self.rank, self.proficiency, delta_percent
        )
        self.rank = new_rank
        self.proficiency = new_prof
        self._sync_value_from_rank()
        if self.current_units is not None and gained > 0:
            headroom = max(0.0, self.capacity_units - old_cap)
            self.current_units = min(self.capacity_units, self.current_units + headroom)
        return (gained, promoted)

    @property
    def pool_ratio(self) -> float:
        if self.current_units is None:
            return self.value_ratio
        cap = self.capacity_units
        if cap <= 0:
            return 0.0
        return max(0.0, min(1.0, self.current_units / cap))

    def has_capacity(self, cost_units: float) -> bool:
        return self.capacity_units + 1e-9 >= cost_units

    def can_afford(self, cost_units: float) -> bool:
        if not self.has_capacity(cost_units):
            return False
        if self.current_units is None:
            return True
        return self.current_units + 1e-9 >= cost_units

    def casts_available(self, cost_units: float) -> int:
        if cost_units <= 0:
            return 99
        if not self.has_capacity(cost_units):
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
        cap = self.capacity_units
        if amount_units is None:
            self.current_units = cap
        else:
            self.current_units = min(cap, self.current_units + amount_units)

    def increase(self, points: int = 1) -> int:
        """Increase stat `value` up to `max_value` (100). Returns actual points added."""
        if not self.unlocked or points <= 0 or self.value >= self.max_value:
            return 0
        new_val = min(self.max_value, self.value + int(points))
        gained = new_val - self.value
        self.value = new_val
        if self.current_units is not None and gained > 0:
            self.current_units = min(self.capacity_units, self.current_units + gained * self.pool_multiplier)
        return gained


@dataclass
class AffinityEntry:
    id: str
    name: str
    identity: str
    color: tuple[int, int, int]
    rank: str = "F"
    proficiency: float = 0.0
    opposing: str | None = None
    is_primary: bool = False
    is_fusion: bool = False
    ingredients: tuple[str, ...] = ()
    unlocked: bool = True

    def __post_init__(self) -> None:
        self.rank = RANKS[rank_index(self.rank)]
        self.proficiency = max(0.0, min(100.0, float(self.proficiency)))

    @property
    def is_trained(self) -> bool:
        return self.is_primary or self.rank != "F" or self.proficiency > 0.0

    @property
    def rank_score(self) -> float:
        return rank_index(self.rank) * 100.0 + self.proficiency

    @property
    def proficiency_ratio(self) -> float:
        return max(0.0, min(1.0, self.proficiency / 100.0))

    def gain_proficiency(self, delta_percent: float) -> tuple[float, bool]:
        if not self.unlocked:
            return (0.0, False)
        new_rank, new_prof, gained, promoted = _advance_rank_proficiency(
            self.rank, self.proficiency, delta_percent
        )
        self.rank = new_rank
        self.proficiency = new_prof
        return (gained, promoted)


@dataclass
class SkillEntry:
    id: str
    name: str
    base_action: str
    cost_stat: str
    cost: float
    affinity: str | None
    modifiers: tuple[str, ...]
    description: str
    rank: str = "F"
    proficiency: float = 0.0
    sp_cost: int = 0
    min_rank: str | None = None
    pattern: str | None = None
    range_override: int | None = None

    def __post_init__(self) -> None:
        self.rank = RANKS[rank_index(self.rank)]
        self.proficiency = max(0.0, min(100.0, float(self.proficiency)))
        if int(self.sp_cost) <= 0:
            self.sp_cost = max(1, min(5, int(round(max(10.0, float(self.cost)) / 10.0))))
        else:
            self.sp_cost = max(1, int(self.sp_cost))

    @property
    def cost_units(self) -> float:
        return float(self.cost)

    @property
    def rank_multiplier(self) -> float:
        """Damage/effect scalar from skill rank (F=1.00 .. S=1.72)."""
        return 1.0 + 0.12 * rank_index(self.rank)

    @property
    def proficiency_ratio(self) -> float:
        return max(0.0, min(1.0, self.proficiency / 100.0))

    def gain_proficiency(self, delta_percent: float) -> tuple[float, bool]:
        new_rank, new_prof, gained, promoted = _advance_rank_proficiency(
            self.rank, self.proficiency, delta_percent
        )
        self.rank = new_rank
        self.proficiency = new_prof
        return (gained, promoted)


@dataclass(frozen=True)
class SkillAvailability:
    gated: bool
    affordable: bool
    casts_possible: int
    stat_name: str
    min_rank: str | None = None
    sp_cost: int = 1


@dataclass(frozen=True)
class LevelUpResult:
    new_level: int
    points_gained: int


def xp_for_level(level: int) -> int:
    """XP required to advance from `level` to `level + 1` (0 at max Lv 100)."""
    if level >= MAX_LEVEL:
        return 0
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


@dataclass
class CharacterSheet:
    name: str
    class_id: str
    class_name: str
    role: str
    leans_on: tuple[str, ...]
    primary_affinity: str
    gender: str = "male"
    move_range: int = 3
    fixed_stats: list[StatEntry] = field(default_factory=list)
    class_stats: list[StatEntry] = field(default_factory=list)
    hidden_stats: list[StatEntry] = field(default_factory=list)
    affinities: list[AffinityEntry] = field(default_factory=list)
    fusion_affinities: list[AffinityEntry] = field(default_factory=list)
    skills: list[SkillEntry] = field(default_factory=list)
    condition: str = "Ready"
    level: int = 1
    xp: int = 0
    stat_points: int = 0

    def __post_init__(self) -> None:
        self.level = max(1, min(MAX_LEVEL, int(self.level)))
        if self.level >= MAX_LEVEL:
            self.xp = 0

    @property
    def xp_to_next_level(self) -> int:
        return xp_for_level(self.level)

    @property
    def xp_ratio(self) -> float:
        if self.level >= MAX_LEVEL:
            return 1.0
        req = self.xp_to_next_level
        return max(0.0, min(1.0, self.xp / req)) if req > 0 else 1.0

    @property
    def crit_chance(self) -> float:
        """Critical hit chance in percent (0..100%) driven by the Luck stat."""
        luck = self.get_stat("luck")
        if luck is None:
            return 0.0
        return float(max(0, min(100, luck.value)))

    def all_stats(self, include_locked: bool = False) -> list[StatEntry]:
        stats = list(self.fixed_stats) + list(self.class_stats)
        for stat in self.hidden_stats:
            if include_locked or stat.unlocked:
                stats.append(stat)
        return stats

    def visible_stats(self) -> list[StatEntry]:
        return self.all_stats(include_locked=False)

    def visible_affinities(self) -> list[AffinityEntry]:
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

    def resolve_skill_cost_stat(self, skill: SkillEntry) -> StatEntry | None:
        """Resolve which stat entry pays for `skill` (`class` maps to primary class stat)."""
        if skill.cost_stat == "none":
            return None
        if skill.cost_stat == "class":
            return self.class_stats[0] if self.class_stats else None
        return self.get_stat(skill.cost_stat)

    def skill_status(self, skill: SkillEntry, current_sp: int | None = None) -> SkillAvailability:
        sp_req = max(1, int(skill.sp_cost))
        if skill.cost_stat == "none" or (skill.cost <= 0 and not skill.min_rank):
            affordable = True if current_sp is None else (current_sp >= sp_req)
            return SkillAvailability(
                gated=False,
                affordable=affordable,
                casts_possible=(99 if current_sp is None else current_sp // sp_req),
                stat_name="SP",
                min_rank=None,
                sp_cost=sp_req,
            )
        stat = self.resolve_skill_cost_stat(skill)
        if stat is None:
            return SkillAvailability(
                gated=True, affordable=False, casts_possible=0,
                stat_name=skill.cost_stat.title(), min_rank=skill.min_rank, sp_cost=sp_req,
            )
        rank_locked = False
        if skill.min_rank:
            if stat.rank_scaled:
                rank_locked = rank_index(stat.rank) < rank_index(skill.min_rank)
            else:
                rank_locked = stat.value < rank_index(skill.min_rank) * 15
        gated = rank_locked
        if current_sp is None:
            affordable = (not gated) and stat.can_afford(skill.cost_units)
            casts = 0 if gated else stat.casts_available(skill.cost_units)
        else:
            affordable = (not gated) and (current_sp >= sp_req)
            casts = 0 if gated else (current_sp // sp_req)
        return SkillAvailability(
            gated=gated,
            affordable=affordable,
            casts_possible=casts,
            stat_name=stat.name,
            min_rank=skill.min_rank,
            sp_cost=sp_req,
        )

    # -- XP, Level-Up & Manual Stat Point Allocation -------------------------
    def gain_xp(self, amount: int) -> list[LevelUpResult]:
        """Add battle XP. Each level up (up to Lv 100) grants +3 Stat Points."""
        if amount <= 0 or self.level >= MAX_LEVEL:
            return []
        self.xp += int(amount)
        level_ups: list[LevelUpResult] = []
        while self.level < MAX_LEVEL:
            req = self.xp_to_next_level
            if req <= 0 or self.xp < req:
                break
            self.xp -= req
            self.level += 1
            self.stat_points += STAT_POINTS_PER_LEVEL
            level_ups.append(LevelUpResult(new_level=self.level, points_gained=STAT_POINTS_PER_LEVEL))
        if self.level >= MAX_LEVEL:
            self.level = MAX_LEVEL
            self.xp = 0
        return level_ups

    def allocate_stat_point(self, stat_id: str, points: int = 1) -> bool:
        """Spend `points` Stat Points to raise a 0-100 fixed stat (not rank-scaled class stats)."""
        if points <= 0 or self.stat_points < points:
            return False
        stat = self.get_stat(stat_id)
        if stat is None or not stat.unlocked or stat.rank_scaled or stat.value >= stat.max_value:
            return False
        gained = stat.increase(points)
        if gained <= 0:
            return False
        self.stat_points -= gained
        if stat.id == "hp":
            self._refresh_condition()
        return True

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

    def record_damage_taken(self, damage_units: float) -> None:
        """Apply HP loss and refresh character condition (does NOT auto-raise stats)."""
        if damage_units <= 0:
            return
        hp = self.get_stat("hp")
        if hp is not None and hp.current_units is not None:
            hp.current_units = max(0.0, hp.current_units - damage_units)
        self._refresh_condition()

    def spend_skill_cost(self, skill: SkillEntry) -> bool:
        if skill.cost_stat == "none" or skill.cost_units <= 0:
            return True
        stat = self.resolve_skill_cost_stat(skill)
        if stat is None:
            return False
        return stat.spend(skill.cost_units)

    def skill_mastery_speed(self, skill: SkillEntry | None = None) -> float:
        """Multiplier for how fast skills gain proficiency from Mana/Rage/Stealth/Focus/Aura."""
        stat = self.resolve_skill_cost_stat(skill) if skill is not None else None
        if stat is None and self.class_stats:
            stat = self.class_stats[0]
        if stat is None:
            return 1.0
        return 1.0 + 0.15 * rank_index(stat.rank) + 0.001 * stat.proficiency

    def record_skill_mastery(
        self,
        skill: SkillEntry,
        skill_gain: float = 15.0,
        affinity_gain: float = 12.0,
        class_stat_gain: float = 14.0,
    ) -> tuple[bool, bool, bool]:
        """Advance F-S rank proficiency for `skill` (boosted by class stat), `affinity`, and class stat."""
        speed = self.skill_mastery_speed(skill)
        _, skill_prom = skill.gain_proficiency(skill_gain * speed)
        aff_prom = False
        if skill.affinity:
            aff = self.get_affinity(skill.affinity)
            if aff is not None:
                _, aff_prom = aff.gain_proficiency(affinity_gain)
        cstat_prom = False
        cstat = self.resolve_skill_cost_stat(skill)
        if cstat is not None and cstat.rank_scaled:
            _, cstat_prom = cstat.gain_proficiency(class_stat_gain)
        return (skill_prom, aff_prom, cstat_prom)

    def unlock_hidden_stat(self, stat_id: str) -> bool:
        for stat in self.hidden_stats:
            if stat.id == stat_id:
                if stat.unlocked:
                    return False
                stat.unlocked = True
                stat.rank = "F"
                stat.proficiency = 0.0
                if stat.rank_scaled:
                    stat._sync_value_from_rank()
                else:
                    stat.value = max(1, stat.value)
                if stat.pool_multiplier > 1 or stat.current_units is not None:
                    stat.current_units = stat.capacity_units
                return True
        return False

    def unlock_fusion(self, fusion_id: str, rank: str = "F", proficiency: float = 0.0) -> bool:
        for fusion in self.fusion_affinities:
            if fusion.id == fusion_id:
                if fusion.unlocked:
                    return False
                fusion.unlocked = True
                fusion.rank = RANKS[rank_index(rank)]
                fusion.proficiency = max(0.0, min(100.0, float(proficiency)))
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
        """Create a character with role-weighted random 0-100 stats and ranked affinities."""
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
                val = rng.randint(stat_ranges[sid]["min"], stat_ranges[sid]["max"])
            else:
                val = int(class_cfg["starting_stats"][sid])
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
                    training_hint=sdef.get("training_hint", ""),
                )
            )

        class_stats: list[StatEntry] = []
        for cdef in class_cfg["class_stats"]:
            if rng is not None and "min_rank" in cdef and "max_rank" in cdef:
                lo_i = rank_index(cdef["min_rank"])
                hi_i = rank_index(cdef["max_rank"])
                rk = RANKS[rng.randint(min(lo_i, hi_i), max(lo_i, hi_i))]
                pct = float(rng.randint(10, 75))
            else:
                rk = cdef.get("rank", "F")
                pct = float(cdef.get("percent", 0.0))
            mult = int(cdef.get("pool_multiplier", 10 if cdef["pooled"] else 1))
            entry = StatEntry(
                id=cdef["id"],
                name=cdef["name"],
                description=cdef["description"],
                pool_multiplier=mult,
                current_units=1.0 if cdef["pooled"] else None,
                category="class",
                unlocked=True,
                training_hint=cdef.get("training_hint", ""),
                rank_scaled=True,
                rank=rk,
                proficiency=pct,
            )
            if entry.is_pooled:
                entry.current_units = entry.capacity_units
            class_stats.append(entry)

        hidden_stats: list[StatEntry] = []
        for hdef in class_cfg["hidden_stats"]:
            mult = int(hdef.get("pool_multiplier", 10 if hdef["pooled"] else 1))
            hidden_stats.append(
                StatEntry(
                    id=hdef["id"],
                    name=hdef["name"],
                    description=hdef["description"],
                    value=0,
                    pool_multiplier=mult,
                    current_units=0.0 if hdef["pooled"] else None,
                    category="hidden",
                    unlocked=False,
                    training_hint=hdef.get("training_hint", ""),
                    rank_scaled=True,
                    rank="F",
                    proficiency=0.0,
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
            start_affs: dict[str, tuple[str, float]] = {
                primary_aff: (rng.choice(["D", "C"]), float(rng.randint(10, 60)))
            }
            others = [aid for aid in all_base_ids if aid != primary_aff]
            for sec_id in rng.sample(others, k=rng.choice([1, 2])):
                start_affs[sec_id] = ("F", float(rng.randint(20, 75)))
        else:
            primary_aff = class_cfg["primary_affinity"]
            start_affs = {
                aid: (vals["rank"], float(vals["percent"]))
                for aid, vals in class_cfg.get("starting_affinities", {}).items()
            }

        affinities: list[AffinityEntry] = []
        for adef in affinities_data["base"]:
            rk, pct = start_affs.get(adef["id"], ("F", 0.0))
            affinities.append(
                AffinityEntry(
                    id=adef["id"],
                    name=adef["name"],
                    identity=adef["identity"],
                    color=tuple(adef["color"]),
                    rank=rk,
                    proficiency=pct,
                    opposing=adef.get("opposing"),
                    is_primary=(adef["id"] == primary_aff),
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
                    rank="F",
                    proficiency=0.0,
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
                    cost=float(sk.get("cost", 0)),
                    sp_cost=int(sk.get("sp_cost", 0)),
                    rank=sk.get("rank", "F"),
                    proficiency=float(sk.get("proficiency", 0.0)),
                    min_rank=sk.get("min_rank"),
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
            move_range=int(class_cfg.get("move_range", 3)),
            fixed_stats=fixed_stats,
            class_stats=class_stats,
            hidden_stats=hidden_stats,
            affinities=affinities,
            fusion_affinities=fusions,
            skills=skills,
        )
