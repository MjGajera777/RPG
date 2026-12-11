# Untitled RPG — Game Mechanics Guidebook

A complete reference to every system, formula, control, and data rule currently implemented in the game.

---

## 1. Core Character Formula

Every character (player avatar or enemy) follows one unified structure defined in [status.py](rpg/status.py) and loaded from [data/classes.json](data/classes.json), [data/affinities.json](data/affinities.json), and [data/skills.json](data/skills.json):

```text
Character = Class + Stats (0-100) + Affinity Ranks (F-S) + Skill Ranks (F-S) + Level/Stat Points
```

During the current testing build, [game.py](rpg/game.py) spawns you directly into **Starting Town** with a 4-character testing roster (**Mage**, **Warrior**, **Rogue**, **Ranger**) that you can cycle anytime with **`F2`**. *(The Main Menu, Avatar Gender Selection, and Class Selection screens exist in [menus.py](rpg/menus.py) and can be re-enabled later.)*

---

## 2. Ranks (`F` to `S`) for Skills & Affinities

Stars are removed completely. Rankings **`F`, `E`, `D`, `C`, `B`, `A`, `S`** apply strictly to **Skills** and **Elemental Affinities**:

| Rank | Role |
|---|---|
| `F` -> `E` -> `D` -> `C` -> `B` -> `A` -> `S` | Proficiency fills `0%–100%` within each rank; reaching `100%` promotes to the next rank (`S 100%` max). |

- **Skill Rank Damage Multiplier:** Higher skill ranks deal stronger damage (`F = 1.00×`, `E = 1.12×`, `D = 1.24×`, `C = 1.36×`, `B = 1.48×`, `A = 1.60×`, `S = 1.72×`).
- **Worked Examples:**
  - `Mage` starts with **`F` Rank `Fire`** affinity and **`D` Rank `Air`** affinity.
  - `Horizontal Slash` and `Vertical Slash` start at **`C` Rank proficiency**.
  - Casting skills in battle advances both that skill's rank proficiency and its matching elemental affinity's rank proficiency!

---

## 3. Stats (`0` to `100`), `Luck` Crit %, & Class Roles

### Fixed Stats (All Classes, `0`–`100`)
| Stat | Pooled? | Role in Game |
|---|---|---|
| **HP** | Yes (`Value × 10` pool) | Maximum health points (`100..1,000` HP pool at `10..100`) |
| **Might** | No | Attack damage dealt |
| **Agility** | No | Turn order priority & dodging |
| **Defence** | No | Reduces physical & special damage |
| **Luck** | No | **Critical Hit chance in percent (`0%` to `100%`)** — critical hits deal `1.5×` damage |

### Class-Specific Stats (`F–S` Rank-Scaled), Hidden Stats & Move Tiles
Each class in [data/classes.json](data/classes.json) has one signature mastery stat scaling on **`F -> E -> D -> C -> B -> A -> S` Ranks (`0%–100%` proficiency)** like Affinities—unlocking signature `C`-Rank skills and **accelerating how fast you master skills** (`1.00×` at `F` up to `2.00×` at `S`)—plus one **hidden stat** and a **tile movement range**:

| Class | Mastery Stat (`F–S` Rank) | Move Tiles / Turn | Hidden Stat (Locked Initially) | Primary Affinity |
|---|---|---|---|---|
| **Mage** | `Mana` | `2` | `Arcana` (spell shaping) | `Air` |
| **Warrior** | `Rage` | `3` | `Resolve` (endures lethal hits) | `Fire` |
| **Rogue** | `Stealth` | `4` | `Instinct` (reads enemy moves) | `Dark` |
| **Ranger** | `Focus` | `3` | `Deadeye` (extends critical range) | `Air` |
| **Assassin** | `Stealth` | `4` | `Instinct` (reads enemy moves) | `Dark` |
| **Tank** | `Aura` | `2` | `Aegis` (hardens defence/counters) | `Earth` |

### Battle `SP` System (`3` Start / `24` Max) & Resting
- **SP Pool:** Everyone in your party starts battle with **`3 SP`** (capped at **`24 SP`**).
- **Skill Costs:** Every skill costs `SP` (`1 SP` for light steps/throws up to `4 SP` for heavy `B`-Rank ultimates).
- **Earning `SP`:** Basic Attacking gives **`+1 SP`**, starting your turn gives **`+1 SP`**, **Rest** (`[3]`) gives **`+2 additional SP`** and ends your turn guarding, and **SP Tonic** restores **`+6 SP`**.
- Walk up to any house **Door** in town and press `E` / `Enter` / `Space` to restore HP & party status.

---

## 4. Experience, Level-Up (`Max Lv 100`) & `+3 Stat Points`

Stat progression follows strict rules in [status.py](rpg/status.py):

- **Battle gives XP, Leveling gives Stat Points:** Battle actions do **not** raise stats automatically. Actions and victories award **XP**; each time you level up (up to **Max Level `100`**), you receive **`+3 Stat Points`**.
- **XP Thresholds:** `xp_for_level(level) = 100 + (level - 1) × 50`
  - Lv 1 -> 2: `100 XP`
  - Lv 2 -> 3: `150 XP`
  - Lv 3 -> 4: `200 XP`
  - Level caps at **`Lv 100`** (`xp_for_level(100) = 0`).
- **Allocating Stat Points (`0`–`100`):** Open **Menu** (`Tab` / `M` / `C`), select **Status**, select any fixed stat (`HP`, `Might`, `Agility`, `Defence`, `Luck`), and press `Enter` / `+` or click **`[+]`** to spend 1 Stat Point and raise that stat by `+1` (capped at **`100`**). Class-specific stats (`Mana`, `Rage`, `Stealth`, `Focus`, `Aura`) and Affinities advance strictly via **`F–S` Rank mastery**.

---

## 5. Elemental Affinities & Hidden Fusions

Defined in [data/affinities.json](data/affinities.json):

### Six Base Affinities (Opposing Counter Pairs)
- **Fire** ↔ **Water** *(Burn/burst vs. Control/slow/healing)*
- **Earth** ↔ **Air** *(Defence/durability vs. Speed/repositioning)*
- **Light** ↔ **Dark** *(Support/cleansing vs. Draining/debuffs/stealth)*

### Hidden Fusion Affinities
- **Ice** (`Water + Air`), **Lava** (`Fire + Earth`), and **Steam** (`Fire + Water`) exist as unlockable fusions (`unlock_fusion()`), starting at **`F` Rank** when discovered.

---

## 6. Skills & Stat Unlock Requirements

Skills in [data/skills.json](data/skills.json) define a `base_action`, `cost_stat`, numeric `cost`, starting `rank` (`F`–`S`), optional `min_rank` unlock requirement, optional `affinity`, and `modifiers`.

- **Rank Requirements (`min_rank`):** Signature high-tier skills (such as `Tempest Surge` requiring `Mana C Rank` or `War Surge` requiring `Rage C Rank`) unlock automatically as your class stat advances through combat mastery.
- **Skill Patterns & Ranges in Battle:**
  - `Buff`, `Heal`, `Dash`: Range `0` (self)
  - `Strike`: Range `1` (adjacent tile), or directional slash patterns:
    - `Horizontal Slash` (`C` Rank, `15` Class Pool): sweeps **3 tiles wide × 2 blocks ahead** (`dx = -1, 0, +1`, `1–2` rows forward).
    - `Vertical Slash` (`C` Rank, `15` Class Pool): pierces **3 blocks straight ahead** along your column (`dx = 0`, `1–3` rows forward).
  - `Area Burst`: Range `2`
  - `Projectile`: Range `3`

---

## 7. Board-Based Turn Battle System

Implemented in [battle.py](rpg/battle.py), [render3d.py](rpg/render3d.py), and [battle_ui.py](rpg/battle_ui.py) on a large **flat 3D projected chessboard** (`BATTLE_BOARD_W = 10`, `BATTLE_BOARD_H = 10` in [settings.py](rpg/settings.py)) with extruded 3D tiles, 3D corner crystal pillars, 3D faceted chess-piece models, and **smooth chess-hop movement animations**.

- **3D Camera Controls:** Press **`Z` / `X`** (or right-click drag) to orbit the 3D board, scroll wheel to zoom, and **`V`** to reset view.
- **Overworld vs. Battle:** In `Starting Town`, **only your main character** is visible on the map (`F2` switches who leads). When combat starts, **all 4 party members** (`Mage`, `Warrior`, `Rogue`, `Ranger`) deploy onto the flat `10 × 10` 3D board together!
- **Pre-Battle Strategy Phase:** Before Round 1 begins, you can view the enemy formation and place or swap your 4 party members anywhere in your deployment half (`rows 5–9` on the `10 × 10` board) using `[1–4]` + `[WASD]` / clicking tiles, then press `Enter` / `Space` or click **Start Battle**.
- **Active Turn Cue & Chess Animations:** When it is a party member's turn, their 3D chess piece displays a **yellow silhouette outline** and **slowly jumps up and down**. Moving or swapping tiles glides each piece with a smooth **chess-piece lift-and-drop arc**.

1. **Turn Order (Agility):** Combatants are sorted by `Agility` descending at battle start (ties favor the player).
2. **Movement (`WASD` / Arrow keys / Click cyan tile):**
   - Each character displays an **overhead movement counter** (`MV X/Y`) above its head based on its class (`2` for Mage/Tank, `3` for Warrior/Ranger, `4` for Rogue/Assassin).
   - Moves 1 orthogonal tile at a time (`-1` move tile, awards `+5 XP`). Remaining moves refresh at the start of each turn.
3. **4-Button Battle Menu (`Fight`, `Item`, `Rest`, `Run Away`):**
   - **`[1]` Fight** smoothly **zooms the 3D camera in behind your active character** (positioned on the left half of the screen) and opens a **compact 6-part Skill Rectangle** on the right with a **circular Basic Attack button in the middle** plus a **Skill Description Panel & Class Rank Emblem** directly beneath it, alongside the left **Turn-Order Portrait Strip** and top **Action Banner**:
     - Click the center circle (or press `B` / `Space`) for **Basic Attack** (Manhattan distance `1`, **grants `+1 SP`**, raw damage `Might × 1.4`, `× 1.25` if **Analyzed**, `× 1.5` on **Crit** rolled from `Luck%`).
     - Click or hover any of the 6 skill parts (or press `1–6`) to spend **SP (`1–4`)** and cast it with a **3D attack lunge, slash/projectile burst, and floating elemental damage numbers**, or use **`Analyze [F]`**, **`End Turn [E]`**, or **`Back [Esc]`** (smoothly zooms back out).
   - **`[2]` Item** opens your battle satchel (`Healing Potion`, `Swift Tonic`, `SP Tonic`).
   - **`[3]` Rest** sets `Guarding = True` (halves incoming damage until your next turn), grants **`+2 additional SP`** (max `24`), awards `+10 XP`, and ends your turn.
   - **`[4]` Run Away** retreats from battle and returns to `Starting Town`.
4. **Skills & Affinity Counters:**
   - Offensive skills scale with `(ClassStat × 0.85 + Might × 1.15) × SkillRankMult × AffinityMult × AnalyzeMult × CritMult`, and skill rank mastery speed scales upward with your Class Stat (`Mana`, `Rage`, `Stealth`, `Focus`, `Aura`).
   - **Affinity Counter Multiplier:** `1.3×` if your skill's element counters the target's primary element; `0.75×` if countered; `1.0×` otherwise.
   - `Buff` / `Dash` skills apply `Guarding` (halves incoming hits until next turn); `Heal` restores `25%` of max HP.
5. **Defence Mitigation:**
   - Mitigation reduces raw damage by `min(raw × 0.70, Defence × 0.60)`, with a minimum of `4` damage (or `2` if `Guarding`, which halves post-mitigation damage).
6. **Three Reflex Clash Modes (Shove + Follow-Up Ally Strike):**
   - **A. Directional Chess-Footwork Clash (`Projectile` skills):** Camera drops behind the player character as 4 `W / A / S / D` floor wards light up; match `3 to 5` directional sparks (`1.5–2.5s`) before the ring collapses.
   - **B. Blade-Lock with Red Feints (`Strike` melee skills):** Both 3D pieces lock nose-to-nose with a `Might vs. Might` Clash Gauge; tap `Space` / Click to overpower—**freeze instantly on `0.35s` Red Guard-Break Eye telegraphs** or snap your poise backward!
   - **C. Elemental Seal Clash (`Area Burst` skills):** Rushing enemy elemental runes approach the Affinity Ring (`Fire ↔ Water`, `Earth ↔ Air`, `Light ↔ Dark`); press `[1–6]` (or click) for the **opposing counter element** as it enters the center catch band (widened by your **Affinity Rank `F -> S`**) to trigger **Elemental Shatter**!
   - **Shove & Follow-Up:** Winning any Clash lets you choose `W/A/S/D` (or Click) to **shove the enemy `1–2` tiles**; pushing them into another ally's threat range triggers an automatic **Follow-Up Ally Strike**!
7. **Analyze (inside `Fight`):**
   - Marks the target as `Analyzed` (`+25%` damage and `+15%` Critical Hit chance against that target) and awards `+10 XP`.
8. **Training Dummy & Goblin Raider (`Starting Town`):**
   - **Training Dummy** (`(18, 11)`, east of spawn): predictable sparring target (`0` Move) that counter-taps when adjacent.
   - **Goblin Raider** (`(12, 11)`, west of spawn, loaded from [data/monsters.json](data/monsters.json)): advances across the board and randomly chooses between `Claw Swipe`, `Rock Toss` (range 3), `Feral Lunge` (3-tile charge), and `Savage Guard` on its turn (`+85 XP` on defeat).

---

## 8. Overworld & UI Controls

### Starting Town (Overworld)
| Input | Action |
|---|---|
| `WASD` / `Arrow keys` | Walk tile-by-tile (`4.5` tiles/sec) |
| `Shift` (held) | Run (`1.8×` speed) |
| `E` / `Enter` / `Space` | Spar with Training Dummy or Rest at a Door |
| `M` / `Tab` / `C` | Open / close the parchment **Menu** (select **Status** inside for detailed stats, affinities, and skills) |
| `F2` | Switch overworld party leader (`Mage` / `Warrior` / `Rogue` / `Ranger`) |
| `F3` | Toggle debug coordinates & FPS |
| `Esc` | Quit game (or go Back inside Menu / exit battle) |

### Party Menu & Nested Status Window (`M` / `Tab` / `C`)
| Input | Action |
|---|---|
| `Enter` (on `Status` in Menu) | Open **Status** (`[1] Stats`, `[2] Affinities`, `[3] Skills`) inside Menu |
| `Q` / `E` (or Click `<Q` / `E>`) | Switch inspected party character |
| `1` / `2` / `3` or `Left` / `Right` | Switch between **Stats** (with Radar Web), **Affinities**, and **Skills** tabs inside **Status** |
| `Up` / `Down` or Click row | Inspect stat, affinity rank, or skill rank details |
| `Enter` / `+` / Click `[+]` | Spend 1 **Stat Point** to raise a fixed stat (`0–100`) on level up |
| `Esc` | Return from **Status** back to **Menu**, or close **Menu** |
| `Tab` / `M` / `C` | Close **Menu** immediately |

### Board Battle
| Input | Action |
|---|---|
| `WASD` / `Arrows` / Click cyan tile | Move 1 tile (uses class `MV` tile counter) |
| `1` / Click **Fight** | Zoom behind character + open 6-part Skills & Basic Attack circle |
| `2` / Click **Item** | Open Item submenu (`Healing Potion`, `Swift Tonic`, `Class Elixir`) |
| `3` / Click **Rest** | Rest (`+15%` class pool, half damage, ends turn) |
| `4` / Click **Run Away** | Retreat back to `Starting Town` |
| `1–6` / `B` (in Fight zoom) | Cast Skill 1–6 / Basic Attack (`Space` or center circle) |
| `F` / `E` (in Fight zoom) | Analyze (`+25%` Dmg / `+15%` Crit) / End Turn |
| `W / A / S / D` / Arrows / Click (Clash) | Match footwork wards on **Projectile Clash**, then pick **Shove** direction (`1–2` tiles) |
| `Esc` | Zoom out / close submenu (or Exit when at root) |
| `Z` / `X` / `V` | Orbit / Reset 3D camera view |
| `Tab` / `M` / `C` | Open **Menu** (`Status`) & allocate Stat Points mid-battle |
| `R` (when battle finished) | Spar Again |
