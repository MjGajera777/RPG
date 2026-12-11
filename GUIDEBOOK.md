# Untitled RPG — Game Mechanics Guidebook

A complete reference to every system, formula, control, and data rule currently implemented in the game.

---

## 1. Core Character Formula

Every character (player avatar or enemy) follows one unified structure defined in [status.py](rpg/status.py) and loaded from [data/classes.json](data/classes.json), [data/affinities.json](data/affinities.json), and [data/skills.json](data/skills.json):

```text
Character = Class + Stats + Affinities + Skills + Level/XP
```

During the current testing build, [game.py](rpg/game.py) spawns you directly into **Starting Town** with a 4-character testing roster (**Mage**, **Warrior**, **Rogue**, **Ranger**) that you can cycle anytime with **`F2`**. *(The Main Menu, Avatar Gender Selection, and Class Selection screens exist in [menus.py](rpg/menus.py) and can be re-enabled later.)*

---

## 2. The 5-Star Scale (`0★` to `5★`)

All stats, affinities, and skill costs share the same **0-to-5 star logarithmic scale** (`5×` scaling per star level at `0%`):

| Star | `0%` Base Units | `50%` Base Units | `100%` Base Units |
|---|---|---|---|
| `0★` | `0` | `50` | `100` |
| `1★` | `500` | `750` | `1,000` |
| `2★` | `2,500` | `3,750` | `5,000` |
| `3★` | `12,500` | `18,750` | `25,000` |
| `4★` | `62,500` | `93,750` | `125,000` |
| `5★` | `312,500` | `468,750` | `625,000` |

### Formulas
- **`0★`:** `base_units = percent` (e.g., `0★ 10%` = `10` units).
- **`1★`–`5★`:** `base_units = 100 × (5 ^ star) × (1 + percent / 100)`.
- **Worked example:** A skill or Basic Attack costing `0★ 10%` Stamina uses `10` units. A character with `1★ 0%` Stamina (`500` units) can perform it **`500 ÷ 10 = 50` times**.

---

## 3. Stats & Roles

### Fixed Stats (All Classes)
| Stat | Pooled? | Role in Game | Queued When |
|---|---|---|---|
| **HP** | Yes | Total health before defeat | Taking damage |
| **Might** | No | Attack damage dealt | Physical attacks |
| **Agility** | No | Turn order priority & dodging | Dodging attacks |
| **Defence** | No | Reduces physical & special damage | Taking damage, Guarding |
| **Sense** | No | Accuracy, weakness spotting, clues | Analyze, casting skills, Sense checks |
| **Stamina** | Yes | Pays for board movement & attacks | Board movement, physical attacks |

### Class-Specific Stats (Pooled) & Hidden Stats
Each class in [data/classes.json](data/classes.json) has one signature pooled resource and one **hidden stat** (invisible in menus until unlocked via `unlock_hidden_stat()`):

| Class | Class Stat | Hidden Stat (Locked Initially) | Primary Affinity |
|---|---|---|---|
| **Mage** | `Mana` | `Arcana` (spell shaping) | `Air` |
| **Warrior** | `Rage` | `Resolve` (endures lethal hits) | `Fire` |
| **Rogue** | `Focus` | `Instinct` (reads enemy moves) | `Dark` |
| **Ranger** | `Focus` | `Deadeye` (extends critical range) | `Air` |
| **Assassin** | `Focus` | `Instinct` (reads enemy moves) | `Dark` |
| **Tank** | `Guard` | `Aegis` (hardens defence/counters) | `Earth` |

### Capacity vs. Current Pool
- **Pooled stats** (`HP`, `Stamina`, and the Class Stat) track both a **maximum capacity** (shown as `star + percent` and the main proficiency bar) and a **current available pool** (shown as the thin green bar underneath in the Status Window, and as `current/max` in battle).
- **Resting:** Walk up to any house **Door** in town and press `E` / `Enter` / `Space` to restore all pools (`HP`, `Stamina`, `Mana`) to `100%`.

---

## 4. Experience, Level-Up & the 100% Star Cap

Stat progression follows two strict rules in [status.py](rpg/status.py):

### Rule 1 — Stats Only Change on Level Up
- **In battle**, actions do **not** raise stats immediately. Instead, each action awards **Battle XP** and adds a training weight to `pending_training` for the stats you actually used:
  - Moving 1 tile on the battle board -> queues **`Stamina`** (`+5 XP`)
  - Basic Attack -> queues **`Might`** + **`Stamina`** (`+15 XP`)
  - Casting a class skill -> queues **Class Stat** + **`Sense`** (`+15 XP`, or `+10 XP` for Buff/Dash/Heal)
  - Guarding -> queues **`Defence`** (and `Guard` for Tank) (`+10 XP`)
  - Analyzing -> queues **`Sense`** (`+10 XP`)
  - Taking a hit -> queues **`HP`** + **`Defence`** (`+10 XP` to player)
  - Defeating an enemy -> **`+60 XP` victory bonus**
- **XP Thresholds:** `xp_for_level(level) = 100 + (level - 1) × 50`
  - Lv 1 -> 2: `100 XP`
  - Lv 2 -> 3: `150 XP`
  - Lv 3 -> 4: `200 XP`
- When `xp >= xp_to_next_level`, the character **Levels Up**: a `14.0` percentage-point growth budget (clamped `1.0%`–`10.0%` per stat) is distributed proportionally across the stats queued in `pending_training` (falling back to the class's `leans_on` stats + `HP` + `Stamina` if nothing was queued), and `pending_training` resets for the next level.

### Rule 2 — 100% Star Cap (No Auto-Jump)
- A stat's proficiency fills from `0%` to `100%` within its current star (`0★` through `5★`).
- Once a stat reaches **`100%`**, further level-ups **cannot** push it past `100%` or jump it to the next star.
- In the Status Window, capped stats display a gold **`Quest!`** badge; advancing from `k★ 100%` to `(k+1)★ 0%` requires completing a star-upgrade quest (`upgrade_stat_star()`, to be hooked to the quest system later).

---

## 5. Elemental Affinities & Hidden Fusions

Defined in [data/affinities.json](data/affinities.json):

### Six Base Affinities (Opposing Counter Pairs)
- **Fire** ↔ **Water** *(Burn/burst vs. Control/slow/healing)*
- **Earth** ↔ **Air** *(Defence/durability vs. Speed/repositioning)*
- **Light** ↔ **Dark** *(Support/cleansing vs. Draining/debuffs/stealth)*

### Hidden Fusion Affinities
- **Ice** (`Water + Air`), **Lava** (`Fire + Earth`), and **Steam** (`Fire + Water`) exist in data as `hidden` fusions.
- They **do not appear** in the Status Window until unlocked (`unlock_fusion()`), at which point they start at `1★ 0%`.

---

## 6. Skills & Natural Gating

Skills in [data/skills.json](data/skills.json) define a `base_action`, `cost_stat`, `cost_star`, `cost_percent`, optional `affinity`, and `modifiers`.

- **Natural Gating:** If a stat's **total capacity** is lower than a skill's cost (for example, `Tempest Surge` costs `2★ 10%` Mana while a starter Mage has `1★ 20%` Mana), the skill is marked **`Gated`** and cannot be cast at all.
- **Skill Patterns & Ranges in Battle:**
  - `Buff`, `Heal`, `Dash`: Range `0` (self)
  - `Strike`: Range `1` (adjacent tile), or directional slash patterns:
    - `Horizontal Slash` (`0★ 15%` Stamina): sweeps **3 tiles wide × 2 blocks ahead** (`dx = -1, 0, +1`, `1–2` rows forward).
    - `Vertical Slash` (`0★ 15%` Stamina): pierces **3 blocks straight ahead** along your column (`dx = 0`, `1–3` rows forward).
  - `Area Burst`: Range `2`
  - `Projectile`: Range `3`

---

## 7. Board-Based Turn Battle System

Implemented in [battle.py](rpg/battle.py) and [battle_ui.py](rpg/battle_ui.py) on an **adjustable 2.5D perspective chessboard of at least `8 × 8`** (default `8 × 8` via `BATTLE_BOARD_W` / `BATTLE_BOARD_H` in [settings.py](rpg/settings.py)) facing inward (your party at the bottom front, enemy squad at the far top).

- **Overworld vs. Battle:** In `Starting Town`, **only your main character** is visible on the map (`F2` switches who leads). When combat starts, **all 4 party members** (`Mage`, `Warrior`, `Rogue`, `Ranger`) deploy onto the `8 × 8` board together!
- **Pre-Battle Strategy Phase:** Before Round 1 begins, you can view the enemy formation and place or swap your 4 party members anywhere in the bottom half (`rows 4–7`) using `[1–4]` + `[WASD]` / clicking tiles, then press `Enter` / `Space` or click **Start Battle**.
- **Active Turn Cue:** When it is a party member's turn, their 3D chess piece displays a **yellow silhouette outline** and **slowly jumps up and down**:

1. **Turn Order (Agility):** Combatants are sorted by `Agility` descending at battle start (ties favor the player). The Turn Order bar at the top highlights whose turn is active.
2. **Movement (`WASD` / Arrow keys / Click cyan tile):**
   - Moves 1 orthogonal tile at a time onto unoccupied in-bounds tiles.
   - Costs **`0★ 5%` Stamina** (`5` units) per tile, awards `+5 XP`, and queues `Stamina` growth.
3. **Basic Attack (`[1]` or Click adjacent enemy):**
   - Requires target within **Manhattan distance `1`**.
   - Costs **`0★ 10%` Stamina** (`10` units).
   - Raw damage: `Might × 0.45` (`× 1.25` if the target is **Analyzed**).
4. **Skills (`[2]`):**
   - Offensive skills deal `max(12, (ClassStat × 0.22 + Might × 0.30) × AffinityMult × AnalyzeMult)`.
   - **Affinity Counter Multiplier:** `1.3×` if your skill's element counters the target's primary element; `0.75×` if countered; `1.0×` otherwise.
   - `Buff` / `Dash` skills apply `Guarding` (halves incoming damage until your next turn); `Heal` restores `25%` of max HP.
5. **Defence Mitigation & Guarding (`[3]`):**
   - Mitigation reduces raw damage by `min(raw × 0.75, Defence × 0.25)`, with a minimum of `4` damage (or `2` if `Guarding`, which halves post-mitigation damage).
   - **Guard** sets `Guarding = True`, restores **`0★ 15%` Stamina** (`15` units), queues `Defence` growth, awards `+10 XP`, and ends your turn.
6. **Analyze (`[4]`):**
   - Marks the target as `Analyzed` (`+25%` damage from attacks/skills), queues `Sense` growth, and awards `+10 XP`.
7. **Training Dummy & Goblin Raider (`Starting Town`):**
   - **Training Dummy** (`(18, 11)`, east of spawn): predictable sparring target that counter-taps when adjacent.
   - **Goblin Raider** (`(12, 11)`, west of spawn, loaded from [data/monsters.json](data/monsters.json)): real monster that advances across the board and **randomly chooses** between `Claw Swipe`, `Rock Toss` (range 3), `Feral Lunge` (3-tile charge), and `Savage Guard` on its turn (`+85 XP` on defeat).

---

## 8. Overworld & UI Controls

### Starting Town (Overworld)
| Input | Action |
|---|---|
| `WASD` / `Arrow keys` | Walk tile-by-tile (`4.5` tiles/sec) |
| `Shift` (held) | Run (`1.8×` speed) |
| `E` / `Enter` / `Space` | Spar with Training Dummy or Rest at a Door |
| `Tab` / `C` | Open / close the **Status Window** |
| `F3` | Toggle debug coordinates & FPS |
| `Esc` | Quit game (or close Status Window / exit battle) |

### Status Window (`Tab` / `C`)
| Input | Action |
|---|---|
| `1` / `2` / `3` or `Left` / `Right` | Switch between **Stats**, **Affinities**, and **Skills** tabs |
| `Up` / `Down` or Click row | Inspect item description, remaining `%` to upgrade, and training hint |
| `Tab` / `C` / `Esc` | Close Status Window |

### Board Battle
| Input | Action |
|---|---|
| `WASD` / `Arrows` / Click cyan tile | Move 1 tile (`0★ 5%` Stamina) |
| `1` / Click adjacent enemy | Basic Attack (`0★ 10%` Stamina, Range `1`) |
| `2` | Open Skills menu (`Up`/`Down` + `Enter` to cast) |
| `3` | Guard (`+15` Stamina, half damage, ends turn) |
| `4` | Analyze (`+25%` damage, trains `Sense`) |
| `5` / `Space` / `Enter` | End Turn |
| `Tab` / `C` | Inspect Status Window mid-battle |
| `R` (when battle finished) | Spar Again |
| `Esc` | Exit back to Starting Town |
