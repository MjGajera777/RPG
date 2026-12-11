import random

import pygame
import pytest

from rpg.battle import (
    BASIC_ATTACK_STAMINA_COST,
    MOVE_STAMINA_COST,
    BattleState,
    Combatant,
    load_monster_sheet,
    make_training_dummy_sheet,
)
from rpg.battle_ui import _build_chess_piece_surface, jump_height
from rpg.game import Game
from rpg.settings import MAPS_DIR
from rpg.status import CharacterSheet, to_base_units
from rpg.tilemap import TileMap


def test_agility_determines_first_turn():
    fast = Combatant("p", "Player", CharacterSheet.create_default("assassin"), 2, 5, is_player=True)
    slow = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([slow, fast])
    assert battle.active_combatant is fast

    # Give the second unit higher Agility and verify it moves first
    slow.sheet.get_stat("agility").capacity_units = to_base_units(3, 0)
    battle2 = BattleState([fast, slow])
    assert battle2.active_combatant is slow


def test_board_movement_costs_stamina_and_queues_growth_until_level_up():
    sheet = CharacterSheet.create_default("mage")
    stamina = sheet.get_stat("stamina")
    assert stamina.star_and_percent == (1, 0.0)
    assert stamina.casts_available(BASIC_ATTACK_STAMINA_COST) == 50

    player = Combatant("p", "Avatar", sheet, 2, 5, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([player, dummy])

    sta_units_before = stamina.current_units
    prof_before = stamina.proficiency
    # Move inward (up toward the enemy)
    assert battle.move_step(player, 0, -1) is True
    assert (player.x, player.y) == (2, 4)
    assert stamina.current_units < sta_units_before
    # Stat proficiency stays unchanged before level-up, while XP & training queue up
    assert stamina.proficiency == prof_before
    assert sheet.xp > 0
    assert sheet.pending_training["stamina"] > 0


def test_basic_attack_range_might_damage_and_level_up_growth():
    player = Combatant("p", "Avatar", CharacterSheet.create_default("warrior"), 2, 4, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([player, dummy])

    # Out of range at distance 3
    assert battle.basic_attack(player, dummy) is False

    # Move twice inward into melee range (2, 2)
    assert battle.move_step(player, 0, -1) is True
    assert battle.move_step(player, 0, -1) is True
    assert battle.in_range(player, dummy, 1)

    might_before = player.sheet.get_stat("might").proficiency
    sta_before = player.sheet.get_stat("stamina").proficiency
    dummy_hp_before = dummy.sheet.get_stat("hp").current_units

    assert battle.basic_attack(player, dummy) is True
    assert dummy.sheet.get_stat("hp").current_units < dummy_hp_before
    assert player.sheet.get_stat("might").proficiency == might_before
    assert player.sheet.get_stat("stamina").proficiency == sta_before

    # Dummy turn while adjacent counter-taps player and queues HP + Defence
    hp_before = player.sheet.get_stat("hp").proficiency
    def_before = player.sheet.get_stat("defence").proficiency
    battle.end_turn()
    battle.run_enemy_turn()
    assert player.sheet.get_stat("hp").proficiency == hp_before
    assert player.sheet.get_stat("defence").proficiency == def_before
    assert battle.active_combatant is player

    # Keep attacking until Dummy is defeated -> Victory XP triggers Level Up
    while not battle.finished:
        battle.basic_attack(player, dummy)
    assert player.sheet.level >= 2
    assert player.sheet.get_stat("might").proficiency > might_before
    assert player.sheet.get_stat("stamina").proficiency > sta_before
    assert player.sheet.get_stat("hp").proficiency > hp_before
    assert player.sheet.get_stat("defence").proficiency > def_before


def test_analyze_guard_and_skills_apply_on_level_up():
    player = Combatant("p", "Avatar", CharacterSheet.create_default("mage"), 2, 3, is_player=True)
    dummy = Combatant("d", "Dummy", make_training_dummy_sheet(), 2, 1, is_dummy=True)
    battle = BattleState([player, dummy])

    sense_before = player.sheet.get_stat("sense").proficiency
    mana_before = player.sheet.get_stat("mana").proficiency
    def_before = player.sheet.get_stat("defence").proficiency

    battle.analyze(player, dummy)
    assert dummy.analyzed is True
    assert player.sheet.get_stat("sense").proficiency == sense_before

    # Cast Spark Bolt (range 3) at distance 2
    spark = next(sk for sk in player.sheet.skills if sk.id == "spark_bolt")
    assert battle.use_skill(player, spark, dummy) is True
    assert player.sheet.get_stat("mana").proficiency == mana_before

    # Guard restores Stamina and queues Defence
    battle.guard(player)
    assert player.guarding is True
    assert player.sheet.get_stat("defence").proficiency == def_before

    # Reaching XP threshold applies queued growth to Sense, Mana, and Defence
    player.sheet.gain_xp(player.sheet.xp_to_next_level)
    assert player.sheet.level == 2
    assert player.sheet.get_stat("sense").proficiency > sense_before
    assert player.sheet.get_stat("mana").proficiency > mana_before
    assert player.sheet.get_stat("defence").proficiency > def_before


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
        assert game.battle_screen.battle.width == 8
        assert game.battle_screen.battle.height == 8
        assert game.battle_screen.battle.phase == "placement"
        assert len(game.battle_screen.battle.player_units) == 4
        game.draw()

        # Verify jump animation and 2.5D tile hit-testing across all 8x8 cells
        game.battle_screen.update(0.95)
        assert game.battle_screen.anim_time == pytest.approx(0.95)
        assert jump_height(0.0) == pytest.approx(0.0)
        assert jump_height(0.95) > 5.0

        for gy in range(game.battle_screen.battle.height):
            for gx in range(game.battle_screen.battle.width):
                cx, cy = game.battle_screen._board_point(gx + 0.5, gy + 0.5)
                assert game.battle_screen._screen_to_tile((round(cx), round(cy))) == (gx, gy)

        for cid in ("mage", "warrior", "rogue", "ranger", "assassin", "tank"):
            assert _build_chess_piece_surface(cid, gender="female").get_size() == (64, 78)
        assert _build_chess_piece_surface("tank", is_dummy=True).get_size() == (64, 78)
        assert _build_chess_piece_surface("monster", is_monster=True).get_size() == (64, 78)

        # Confirm placement phase -> start combat -> move & act
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        assert game.battle_screen.battle.phase == "combat"
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP))
        game.battle_screen.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_5))
        game.draw()

        # Adjustable board size test (7x9)
        game.start_dummy_battle(board_w=7, board_h=9)
        assert (game.battle_screen.battle.width, game.battle_screen.battle.height) == (7, 9)
        for gy in range(9):
            for gx in range(7):
                cx, cy = game.battle_screen._board_point(gx + 0.5, gy + 0.5)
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
