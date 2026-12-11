import random

import pygame
import pytest

from rpg.battle import (
    BattleState,
    Combatant,
    load_monster_sheet,
    make_training_dummy_sheet,
)
from rpg.battle_ui import _build_chess_piece_surface, jump_height
from rpg.game import Game
from rpg.settings import MAPS_DIR
from rpg.status import CharacterSheet, rank_index
from rpg.tilemap import TileMap


def test_agility_determines_first_turn():
    fast = Combatant("p", "Player", CharacterSheet.create_default("assassin"), 2, 5, is_player=True)
    slow = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([slow, fast])
    assert battle.active_combatant is fast

    # Give the second unit higher Agility and verify it moves first
    slow.sheet.get_stat("agility").value = 90
    battle2 = BattleState([fast, slow])
    assert battle2.active_combatant is slow


def test_class_tile_movement_counters_and_no_auto_stat_growth():
    mage_sheet = CharacterSheet.create_default("mage")
    warrior_sheet = CharacterSheet.create_default("warrior")
    rogue_sheet = CharacterSheet.create_default("rogue")
    ranger_sheet = CharacterSheet.create_default("ranger")
    assert mage_sheet.get_stat("stamina") is None
    assert mage_sheet.get_stat("sense") is None
    assert mage_sheet.get_stat("luck") is not None
    assert (mage_sheet.move_range, warrior_sheet.move_range, rogue_sheet.move_range, ranger_sheet.move_range) == (2, 3, 4, 3)

    player = Combatant("p", "Mage", mage_sheet, 2, 5, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([player, dummy])

    assert player.moves_left == 2
    assert dummy.move_range == 0
    agi_before = mage_sheet.get_stat("agility").value

    # Move inward twice using the tile move counter (then blocked until next turn)
    assert battle.move_step(player, 0, -1) is True
    assert player.moves_left == 1
    assert battle.move_step(player, 0, -1) is True
    assert player.moves_left == 0
    assert battle.move_step(player, 0, -1) is False
    # Agility does NOT change automatically; XP is gained toward level up
    assert mage_sheet.get_stat("agility").value == agi_before
    assert mage_sheet.xp > 0

    # Ending round resets movement allowance
    battle.end_turn()
    battle.run_enemy_turn()
    assert battle.active_combatant is player
    assert player.moves_left == 2


def test_luck_crit_percent_and_level_up_stat_points():
    player = Combatant("p", "Avatar", CharacterSheet.create_default("warrior"), 2, 4, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([player, dummy])

    # Out of range at distance 3
    assert battle.basic_attack(player, dummy) is False

    # Move twice inward into melee range (2, 2)
    assert battle.move_step(player, 0, -1) is True
    assert battle.move_step(player, 0, -1) is True
    assert battle.in_range(player, dummy, 1)

    # Compare Luck 0 (0% crit) vs Luck 100 (100% crit)
    player.sheet.get_stat("luck").value = 0
    hp_before = dummy.sheet.get_stat("hp").current_units
    assert battle.basic_attack(player, dummy) is True
    non_crit_dmg = hp_before - dummy.sheet.get_stat("hp").current_units
    assert "CRIT!" not in battle.log[-1]

    player.sheet.get_stat("luck").value = 100
    hp_before2 = dummy.sheet.get_stat("hp").current_units
    assert battle.basic_attack(player, dummy) is True
    crit_dmg = hp_before2 - dummy.sheet.get_stat("hp").current_units
    assert crit_dmg > non_crit_dmg
    assert any("CRIT!" in entry for entry in battle.log[-3:])

    # Keep attacking until Dummy is defeated -> Level up grants +3 Stat Points (no auto stat bump)
    might_before = player.sheet.get_stat("might").value
    while not battle.finished:
        battle.basic_attack(player, dummy)
    assert player.sheet.level >= 2
    assert player.sheet.stat_points >= 3
    assert player.sheet.get_stat("might").value == might_before
    assert player.sheet.allocate_stat_point("might", 1) is True
    assert player.sheet.get_stat("might").value == might_before + 1


def test_analyze_guard_and_skill_affinity_rank_promotion():
    player = Combatant("p", "Avatar", CharacterSheet.create_default("mage"), 2, 3, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([player, dummy])

    luck_before = player.sheet.get_stat("luck").value
    battle.analyze(player, dummy)
    assert dummy.analyzed is True
    assert battle.crit_chance(player, dummy) == pytest.approx(luck_before + 15.0)

    # Cast Spark Bolt (Air affinity, E Rank) repeatedly to promote Skill, Affinity, and Mana ranks
    spark = next(sk for sk in player.sheet.skills if sk.id == "spark_bolt")
    air = player.sheet.get_affinity("Air")
    mana = player.sheet.get_stat("mana")
    assert air.rank == "D"
    start_sk_idx = rank_index(spark.rank)
    start_mana_score = rank_index(mana.rank) * 100.0 + mana.proficiency
    for _ in range(7):
        dummy.sheet.get_stat("hp").restore()
        player.gain_sp(spark.sp_cost)
        assert battle.use_skill(player, spark, dummy) is True
    assert rank_index(spark.rank) > start_sk_idx
    assert (rank_index(mana.rank) * 100.0 + mana.proficiency) > start_mana_score

    # Rest / Guard sets guarding and grants +2 additional SP (max 24)
    player.reset_sp(3)
    battle.guard(player)
    assert player.guarding is True
    assert player.sp == 5


def test_training_dummy_in_town_and_battle_screen_renders(monkeypatch):
    world = TileMap.load(MAPS_DIR / "starting_town.json")
    assert world.tile_at(18, 11) == "dummy"
    assert not world.is_walkable(18, 11)

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        game = Game()
        # Walk up next to the dummy and start sparring
        game.player.tile_x, game.player.tile_y = 17, 11
        game.player.facing = "right"
        assert game._interaction_target() == "dummy"
        game.start_dummy_battle()
        assert game.battle_screen is not None
        assert game.battle_screen.battle.width == 10
        assert game.battle_screen.battle.height == 10
        assert game.battle_screen.battle.phase == "placement"
        assert len(game.battle_screen.battle.player_units) == 4
        game.draw()

        # Verify jump animation and 3D tile hit-testing across all 8x8 cells (default + orbited)
        game.battle_screen.update(0.95)
        assert game.battle_screen.anim_time == pytest.approx(0.95)
        assert jump_height(0.0) == pytest.approx(0.0)
        assert jump_height(0.95) > 0.15

        for yaw in (0.0, -0.45, 0.45):
            game.battle_screen.camera.set_orbit(yaw=yaw)
            for gy in range(game.battle_screen.battle.height):
                for gx in range(game.battle_screen.battle.width):
                    z = game.battle_screen.battle.elevation_at(gx, gy) + 0.03
                    cx, cy = game.battle_screen._board_point(gx + 0.5, gy + 0.5, z)
                    assert game.battle_screen._screen_to_tile((round(cx), round(cy))) == (gx, gy)
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v))
        assert game.battle_screen.camera.yaw == pytest.approx(0.0)

        for cid in ("mage", "warrior", "rogue", "ranger", "assassin", "tank"):
            assert _build_chess_piece_surface(cid, gender="female").get_size() == (64, 78)
        assert _build_chess_piece_surface("tank", is_dummy=True).get_size() == (64, 78)
        assert _build_chess_piece_surface("monster", is_monster=True).get_size() == (64, 78)

        # Confirm placement phase -> start combat -> move & act via 4-button UI
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        assert game.battle_screen.battle.phase == "combat"
        active_unit = game.battle_screen.battle.active_combatant
        assert active_unit is not None
        start_pos = (active_unit.x, active_unit.y)
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP))
        assert game.battle_screen.is_animating()
        game.battle_screen.update(0.14)
        vx, vy, vz = game.battle_screen.get_visual_pos(active_unit)
        assert vz > 0.1
        assert (vx, vy) != (float(start_pos[0]), float(start_pos[1])) or (active_unit.x, active_unit.y) != start_pos
        game.battle_screen.update(0.25)
        assert not game.battle_screen.is_animating()

        # Fight menu -> Basic Atk -> back -> Item menu -> Rest -> Run Away
        assert game.battle_screen.menu_mode == "root"
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1))
        assert game.battle_screen.menu_mode == "fight"
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        assert game.battle_screen.menu_mode == "root"
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
        assert game.battle_screen.menu_mode == "item"
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3))
        game.draw()

        # Adjustable board size test (7x9)
        game.start_dummy_battle(board_w=7, board_h=9)
        assert (game.battle_screen.battle.width, game.battle_screen.battle.height) == (7, 9)
        for gy in range(9):
            for gx in range(7):
                z = game.battle_screen.battle.elevation_at(gx, gy) + 0.03
                cx, cy = game.battle_screen._board_point(gx + 0.5, gy + 0.5, z)
                assert game.battle_screen._screen_to_tile((round(cx), round(cy))) == (gx, gy)
        game.draw()
    finally:
        pygame.quit()


def test_horizontal_and_vertical_slash_patterns_and_adjustable_board():
    player = Combatant("p", "Avatar", CharacterSheet.create_default("mage"), 2, 4, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 3, 2, is_dummy=True)
    battle = BattleState([player, dummy], width=6, height=8)

    h_slash = next(sk for sk in player.sheet.skills if sk.id == "horizontal_slash")
    v_slash = next(sk for sk in player.sheet.skills if sk.id == "vertical_slash")

    # Horizontal Slash covers 3 tiles wide x 2 rows ahead: (1..3, 3) and (1..3, 2)
    h_tiles = set(battle.skill_target_tiles(player, h_slash, dummy))
    assert h_tiles == {(1, 3), (2, 3), (3, 3), (1, 2), (2, 2), (3, 2)}
    # Dummy at (3, 2) is inside Horizontal Slash but outside Vertical Slash
    assert battle.use_skill(player, v_slash, dummy) is False
    hp_before = dummy.sheet.get_stat("hp").current_units
    assert battle.use_skill(player, h_slash, dummy) is True
    assert dummy.sheet.get_stat("hp").current_units < hp_before

    # Vertical Slash covers 3 blocks straight ahead: (2, 3), (2, 2), (2, 1)
    dummy.x, dummy.y = 2, 1
    v_tiles = set(battle.skill_target_tiles(player, v_slash, dummy))
    assert v_tiles == {(2, 3), (2, 2), (2, 1)}
    player.gain_sp(v_slash.sp_cost)
    hp_before = dummy.sheet.get_stat("hp").current_units
    assert battle.use_skill(player, v_slash, dummy) is True
    assert dummy.sheet.get_stat("hp").current_units < hp_before


def test_warrior_rogue_ranger_kits_and_character_switching(monkeypatch):
    warrior = CharacterSheet.create_default("warrior")
    rogue = CharacterSheet.create_default("rogue")
    ranger = CharacterSheet.create_default("ranger")

    assert {"heavy_strike", "crimson_cleave", "war_cry"} <= {s.id for s in warrior.skills}
    assert {"twin_slash", "backstab", "dagger_toss", "smoke_step"} <= {s.id for s in rogue.skills}
    assert {"aimed_shot", "volley_shot", "piercing_arrow"} <= {s.id for s in ranger.skills}

    # Ranger shoots 4 blocks ahead across the board
    ranger_c = Combatant("p", "Ranger", ranger, 2, 5, is_player=True)
    dummy_c = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([ranger_c, dummy_c])
    aimed = next(s for s in ranger.skills if s.id == "aimed_shot")
    piercing = next(s for s in ranger.skills if s.id == "piercing_arrow")
    assert battle.skill_range(aimed) == 4
    assert (2, 1) in battle.skill_target_tiles(ranger_c, piercing, dummy_c)
    assert battle.use_skill(ranger_c, aimed, dummy_c) is True

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        game = Game()
        seen = [game.player.status.class_id]
        for _ in range(3):
            game.handle_event_test = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F2)
            pygame.event.post(game.handle_event_test)
            game.handle_events()
            seen.append(game.player.status.class_id)
        assert seen == ["mage", "warrior", "rogue", "ranger"]
    finally:
        pygame.quit()


def test_real_monster_spawns_and_chooses_random_attacks(monkeypatch):
    world = TileMap.load(MAPS_DIR / "starting_town.json")
    assert world.tile_at(12, 11) == "monster"
    assert not world.is_walkable(12, 11)

    chosen_logs: list[str] = []
    for seed in range(12):
        player = Combatant("p", "Avatar", CharacterSheet.create_default("warrior"), 2, 3, is_player=True)
        m_sheet, xp_reward = load_monster_sheet("goblin_raider")
        assert xp_reward == 85
        monster = Combatant("m", m_sheet.name, m_sheet, 2, 1, is_dummy=False)
        battle = BattleState([player, monster], victory_xp_bonus=xp_reward, rng=random.Random(seed))
        if battle.active_combatant.is_player:
            battle.end_turn()  # Ensure Goblin Raider is active
        before_len = len(battle.log)
        battle.run_enemy_turn()
        chosen_logs.extend(battle.log[before_len:])

    # Across seeds, Goblin Raider uses multiple different actions/attacks randomly
    actions_used = {
        name for name in ("Claw Swipe", "Rock Toss", "Feral Lunge", "Savage Guard", "hit Avatar", "guarded")
        if any(name in entry for entry in chosen_logs)
    }
    assert len(actions_used) >= 2

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        game = Game()
        game.player.tile_x, game.player.tile_y = 13, 11
        game.player.facing = "left"
        assert game._interaction_target() == "monster"
        game.start_monster_battle()
        assert game.battle_screen is not None
        assert game.battle_screen.battle.phase == "placement"
        assert len(game.battle_screen.battle.player_units) == 4
        assert len(game.battle_screen.battle.enemy_units) == 3
        assert "Goblin Raider" in {e.name for e in game.battle_screen.battle.enemy_units}
        game.draw()
    finally:
        pygame.quit()


def test_strategy_placement_phase_and_multi_unit_party_aoe():
    mage = Combatant("m", "Mage", CharacterSheet.create_default("mage"), 2, 6, is_player=True)
    warrior = Combatant("w", "Warrior", CharacterSheet.create_default("warrior"), 4, 4, is_player=True)
    g1_sheet, _ = load_monster_sheet("goblin_raider")
    g2_sheet, _ = load_monster_sheet("goblin_slinger")
    g1 = Combatant("g1", "Goblin A", g1_sheet, 3, 2)
    g2 = Combatant("g2", "Goblin B", g2_sheet, 4, 3)

    battle = BattleState([mage, warrior, g1, g2], width=8, height=8, start_in_placement=True)
    assert battle.phase == "placement"

    # Cannot place unit into the enemy's top half (y < 4)
    assert battle.place_unit(warrior, 4, 2) is False
    # Can place Warrior at (3, 4) directly facing both Goblins (3,2) & (4,3)
    assert battle.place_unit(warrior, 3, 4) is True
    assert (warrior.x, warrior.y) == (3, 4)
    # Placing Mage onto Warrior's tile swaps them cleanly
    assert battle.place_unit(mage, 3, 4) is True
    assert (mage.x, mage.y) == (3, 4)
    assert (warrior.x, warrior.y) == (2, 6)
    # Swap Warrior back to (3, 4) and start battle
    assert battle.place_unit(warrior, 3, 4) is True
    battle.begin_combat()
    assert battle.phase == "combat"

    # Horizontal Slash from Warrior at (3,4) hits BOTH Goblin A (3,2) and Goblin B (4,3)
    h_slash = next(s for s in warrior.sheet.skills if s.id == "horizontal_slash")
    hp1_before = g1.sheet.get_stat("hp").current_units
    hp2_before = g2.sheet.get_stat("hp").current_units
    assert battle.use_skill(warrior, h_slash, g1) is True
    assert g1.sheet.get_stat("hp").current_units < hp1_before
    assert g2.sheet.get_stat("hp").current_units < hp2_before


def test_flat_board_default_and_optional_elevation_bonus():
    flat_default = BattleState(
        [Combatant("p1", "FlatP", CharacterSheet.create_default("warrior"), 1, 3, is_player=True)],
        width=10,
        height=10,
    )
    for gy in range(flat_default.height):
        for gx in range(flat_default.width):
            assert flat_default.elevation_at(gx, gy) == 0.0

    high = Combatant("p1", "High", CharacterSheet.create_default("warrior"), 1, 3, is_player=True)
    low = Combatant("e1", "Low", make_training_dummy_sheet(), 2, 3, is_dummy=True)
    flat = Combatant("p2", "Flat", CharacterSheet.create_default("warrior"), 3, 3, is_player=True)
    high.sheet.get_stat("luck").value = 0
    flat.sheet.get_stat("luck").value = 0
    battle = BattleState([high, flat, low], width=10, height=10, tile_heights={(1, 3): 0.26})
    assert battle.elevation_at(1, 3) > battle.elevation_at(2, 3)

    hp_before_high = low.sheet.get_stat("hp").current_units
    battle.basic_attack(high, low)
    dmg_high = hp_before_high - low.sheet.get_stat("hp").current_units

    hp_before_flat = low.sheet.get_stat("hp").current_units
    battle.basic_attack(flat, low)
    dmg_flat = hp_before_flat - low.sheet.get_stat("hp").current_units
    assert dmg_high > dmg_flat


def test_four_button_battle_actions_and_chess_move_animation(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        from rpg.game import Game

        game = Game()
        game.start_dummy_battle()
        screen = game.battle_screen
        assert screen is not None
        assert screen.menu_mode == "root"

        # Confirm placement
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        actor = screen.battle.active_combatant
        assert actor is not None

        # Damage and drain class pool on actor so Item and Rest effects are observable
        hp_stat = actor.sheet.get_stat("hp")
        cls_stat = actor.sheet.class_stats[0]
        hp_stat.current_units = max(1.0, hp_stat.current_units - 80.0)
        cls_stat.current_units = max(0.0, cls_stat.current_units - 60.0)
        hp_low = hp_stat.current_units

        # Item menu -> Healing Potion ([1]) and Swift Tonic ([2] +2 Move tiles)
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
        assert screen.menu_mode == "item"
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1))
        assert hp_stat.current_units > hp_low
        assert screen.menu_mode == "root"

        moves_before = actor.moves_left
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
        assert actor.moves_left == moves_before + 2

        # Fight zoom camera animation & 6-part Skill Rectangle + center Basic Attack Circle
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1))
        assert screen.menu_mode == "fight"
        assert len(screen._skill_grid_rects) == 6
        assert screen.fight_blend == pytest.approx(0.0)
        screen.update(0.40)
        assert screen.fight_blend == pytest.approx(1.0)
        # Character is positioned on the left half of screen (target in left half)
        actor_sx, _, _ = screen.camera.project(screen.camera.target)
        assert actor_sx < 260
        # 6 skill cells sit on the right half while Basic Attack circle sits in the middle
        assert all(r.left >= 330 for r in screen._skill_grid_rects)
        assert screen._basic_circle_center[0] > 420
        game.draw()

        # Click back out of Fight -> camera smoothly zooms back out to overview
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        assert screen.menu_mode == "root"
        screen.update(0.40)
        assert screen.fight_blend == pytest.approx(0.0)

        # Attack lunge, slash FX, action banner, and damage popup render cleanly
        target = screen.battle.enemy_units[0]
        actor.x, actor.y = target.x, target.y + 1
        assert screen.battle.basic_attack(actor, target) is True
        screen._sync_attack_animations()
        assert actor.id in screen._lunge_anims
        assert len(screen._slash_fx) >= 1
        assert len(screen._popups) >= 1
        assert screen._attack_banner
        screen.update(0.08)
        game.draw()

        # Next alive unit -> Rest ([3]) grants +2 additional SP and sets guarding
        actor2 = screen.battle.active_combatant
        while actor2 is not None and not actor2.is_player and not screen.battle.finished:
            if screen.battle.pending_clash is not None:
                screen.battle.resolve_clash(True, 3, 3)
            else:
                screen.battle.run_enemy_turn()
            actor2 = screen.battle.active_combatant
        if actor2 is not None and actor2.is_player:
            sp_before = actor2.sp
            screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3))
            assert actor2.sp == min(24, sp_before + 2)

        # Run Away ([4]) exits battle
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4))
        assert screen.exit_requested is True
    finally:
        pygame.quit()


def test_projectile_only_directional_clash_camera_and_shove_followup(monkeypatch):
    from rpg.battle_ui import BattleScreen
    from rpg.sprites import PlayerSprites

    # 1. Verify Clash ONLY triggers on Projectile skills (never Strike / Buff / Area Burst)
    mage = Combatant("m", "Mage", CharacterSheet.create_default("mage"), 4, 6, is_player=True)
    warrior = Combatant("w", "Warrior", CharacterSheet.create_default("warrior"), 5, 2, is_player=True)
    goblin_sheet, _ = load_monster_sheet("goblin_raider")
    goblin = Combatant("g", "Goblin Raider", goblin_sheet, 4, 3)

    battle = BattleState([mage, warrior, goblin], width=10, height=10, rng=random.Random(42))
    battle.defer_projectile_clash = True
    # Move Warrior adjacent to Goblin and cast non-projectile Heavy Strike -> no Clash
    warrior_prev = (warrior.x, warrior.y)
    warrior.x, warrior.y = 4, 4
    heavy = next(s for s in warrior.sheet.skills if s.id == "heavy_strike")
    assert battle.use_skill(warrior, heavy, goblin) is True
    assert battle.pending_clash is None
    warrior.x, warrior.y = warrior_prev

    # 2. Enemy fires Rock Toss (Projectile) -> Clash triggers & shifts camera behind player character
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        surface = pygame.Surface((640, 480))
        screen = BattleScreen(battle, PlayerSprites())
        assert screen.camera.pitch == pytest.approx(0.60)
        assert screen.camera.distance > 11.0

        rock_toss = next(s for s in goblin.sheet.skills if s.id == "rock_toss")
        assert battle.use_skill(goblin, rock_toss, mage) is True
        clash = battle.pending_clash
        assert clash is not None
        assert clash.is_defending is True
        assert 3 <= len(clash.prompts) <= 5
        assert 1.2 <= clash.prompt_window * len(clash.prompts) <= 3.8

        # Camera shifts low behind the player character from above the board
        screen.update(0.30)
        assert screen.clash_blend == pytest.approx(1.0)
        assert screen.camera.pitch < 0.25
        assert screen.camera.distance < 3.5

        screen.draw(surface)
        assert set(screen._clash_quad_rects.keys()) == {"N", "E", "S", "W"}

        # Match the directional sparks with W/A/S/D keys to win the Clash
        key_for_dir = {
            "N": pygame.K_w,
            "E": pygame.K_d,
            "S": pygame.K_s,
            "W": pygame.K_a,
        }
        goblin_hp_before = goblin.sheet.get_stat("hp").current_units
        mage_hp_before = mage.sheet.get_stat("hp").current_units
        for dkey in clash.prompts:
            if screen._clash_mode == "shove":
                break
            screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key_for_dir[dkey]))

        assert screen._clash_mode == "shove"
        screen.draw(surface)
        assert set(screen._shove_btn_rects.keys()) == {"N", "E", "S", "W"}

        # Shove East (K_d): pushes Goblin from (4,3) -> (5,3) (or 6,3), adjacent to Warrior at (5,2) -> Follow-Up!
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key_for_dir["E"]))
        assert battle.pending_clash is None
        assert goblin.x > 4
        assert mage.sheet.get_stat("hp").current_units == mage_hp_before
        assert goblin.sheet.get_stat("hp").current_units < goblin_hp_before
        assert any("FOLLOW-UP" in entry for entry in battle.log)

        # Camera smoothly shifts back above the board after Clash resolves
        screen.update(0.40)
        assert screen.clash_blend == pytest.approx(0.0)
        assert screen.camera.pitch == pytest.approx(0.60)
    finally:
        pygame.quit()


def test_sp_economy_and_class_mastery_speed():
    from rpg.status import MAX_SP, START_SP

    mage = Combatant("m", "Mage", CharacterSheet.create_default("mage"), 2, 4, is_player=True)
    warrior = Combatant("w", "Warrior", CharacterSheet.create_default("warrior"), 4, 4, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 3, is_dummy=True)
    battle = BattleState([mage, warrior, dummy], width=8, height=8, start_in_placement=True)
    battle.begin_combat()

    # Everyone starts battle at 3 SP (max 24 SP)
    assert START_SP == 3
    assert MAX_SP == 24
    assert mage.sp == 3
    assert warrior.sp == 3

    spark = next(s for s in mage.sheet.skills if s.id == "spark_bolt")     # 2 SP
    gale = next(s for s in mage.sheet.skills if s.id == "gale_burst")      # 3 SP
    tempest = next(s for s in mage.sheet.skills if s.id == "tempest_surge") # 4 SP
    assert tempest.sp_cost > gale.sp_cost > spark.sp_cost

    # Spending 2 SP leaves 1 SP -> insufficient for 2-SP skill
    assert battle.use_skill(mage, spark, dummy) is True
    assert mage.sp == 1
    assert battle.use_skill(mage, spark, dummy) is False

    # Basic Attack grants +1 SP; Rest grants +2 SP; End Turn grants +1 SP on next turn
    assert battle.basic_attack(mage, dummy) is True
    assert mage.sp == 2
    battle.rest(mage)
    assert mage.sp == 4
    battle.end_turn()  # Warrior gets turn (+1 SP -> 4)
    assert battle.active_combatant is warrior
    assert warrior.sp == 4

    # Cap strictly at 24 SP
    mage.reset_sp(22)
    assert battle.basic_attack(mage, dummy) is True
    assert mage.sp == 23
    battle.rest(mage)
    assert mage.sp == 24

    # Higher Mana/Aura rank makes skills gain proficiency faster
    slow_mage = CharacterSheet.create_default("mage")
    fast_mage = CharacterSheet.create_default("mage")
    slow_mage.get_stat("mana").rank = "F"
    slow_mage.get_stat("mana").proficiency = 0.0
    fast_mage.get_stat("mana").rank = "S"
    fast_mage.get_stat("mana").proficiency = 0.0
    s_slow = next(s for s in slow_mage.skills if s.id == "spark_bolt")
    s_fast = next(s for s in fast_mage.skills if s.id == "spark_bolt")
    p0_slow = s_slow.proficiency
    p0_fast = s_fast.proficiency
    slow_mage.record_skill_mastery(s_slow)
    fast_mage.record_skill_mastery(s_fast)
    assert (s_fast.proficiency - p0_fast) > (s_slow.proficiency - p0_slow)


def test_blade_lock_and_elemental_seal_clashes(monkeypatch):
    from rpg.battle import AFFINITY_ELEMENTS, AFFINITY_OPPOSING
    from rpg.battle_ui import BattleScreen
    from rpg.sprites import PlayerSprites

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        surface = pygame.Surface((640, 480))
        warrior = Combatant("w", "Warrior", CharacterSheet.create_default("warrior"), 4, 4, is_player=True)
        mage = Combatant("m", "Mage", CharacterSheet.create_default("mage"), 4, 6, is_player=True)
        warrior.sheet.get_stat("might").value = 34
        goblin_sheet, _ = load_monster_sheet("goblin_raider")
        goblin = Combatant("g", "Goblin Raider", goblin_sheet, 4, 3)

        battle = BattleState([warrior, mage, goblin], width=10, height=10, rng=random.Random(7))
        screen = BattleScreen(battle, PlayerSprites())

        # B. Blade-Lock with Red Feints (on Strike)
        heavy = next(s for s in warrior.sheet.skills if s.id == "heavy_strike")
        assert battle.use_skill(warrior, heavy, goblin) is True
        c_blade = battle.pending_clash
        assert c_blade is not None
        assert c_blade.clash_kind == "blade_lock"
        # Starting gauge biased in Warrior's favor (Might 34 vs Goblin 16)
        assert c_blade.initial_gauge > 0.55

        # Safe Space taps push gauge forward; pressing during 0.35s Red Eye snaps poise back!
        start_g = screen._blade_gauge
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        assert screen._blade_gauge > start_g

        feint_start, feint_end = c_blade.feint_windows[0]
        assert feint_end - feint_start == pytest.approx(0.35)
        screen._blade_elapsed = (feint_start + feint_end) * 0.5
        assert screen._in_red_feint() is True
        screen.draw(surface)
        before_break = screen._blade_gauge
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        assert screen._blade_gauge < before_break

        # Advance out of Red Eye and tap cleanly to win Blade-Lock -> enters Shove!
        screen._blade_elapsed = feint_end + 0.05
        for _ in range(10):
            if screen._clash_mode == "shove":
                break
            screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        assert screen._clash_mode == "shove"
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_w))
        assert battle.pending_clash is None

        # C. Elemental Seal Clash (on Area Burst)
        mage.gain_sp(4)
        goblin.x, goblin.y = 4, 4
        goblin.sheet.get_stat("hp").restore()
        # Verify S-Rank Affinity gives a wider catch timing band than F-Rank
        mage.sheet.get_affinity("Earth").rank = "S"
        mage.sheet.get_affinity("Water").rank = "F"
        gale = next(s for s in mage.sheet.skills if s.id == "gale_burst")
        assert battle.use_skill(mage, gale, goblin) is True
        c_elem = battle.pending_clash
        assert c_elem is not None
        assert c_elem.clash_kind == "elemental_seal"
        assert len(c_elem.element_prompts) >= 3

        # Press opposing counter element hotkey inside catch timing zone -> Elemental Shatter!
        hotkey_map = {el: getattr(pygame, f"K_{idx + 1}") for idx, el in enumerate(AFFINITY_ELEMENTS)}
        for idx, incoming in enumerate(c_elem.element_prompts):
            if screen._clash_mode == "shove":
                break
            counter = AFFINITY_OPPOSING[incoming]
            # Place timing cleanly inside center catch ring (u = 0.78 -> timer = 0.22 * duration)
            screen._elem_timer = c_elem.duration * 0.22
            screen.draw(surface)
            screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=hotkey_map[counter]))

        assert screen._clash_mode == "shove"
        screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        assert battle.pending_clash is None
        assert any("ELEMENTAL SHATTER!" in e.get("banner", "") or "CLASH WON" in log for e in [{}] for log in battle.log)
    finally:
        pygame.quit()
