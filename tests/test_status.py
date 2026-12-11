import random

import pygame
import pytest

from rpg.game import Game
from rpg.menus import AvatarSelectMenu, ClassSelectMenu, MainMenu
from rpg.player import Player
from rpg.sprites import PlayerSprites
from rpg.status import (
    MAX_LEVEL,
    MAX_STAT_VALUE,
    RANKS,
    STAT_POINTS_PER_LEVEL,
    CharacterSheet,
    format_rank,
    list_classes,
    rank_index,
)
from rpg.status_ui import StatusWindow


def test_ranks_apply_to_skills_and_affinities_only():
    assert RANKS == ("F", "E", "D", "C", "B", "A", "S")
    assert rank_index("F") == 0
    assert rank_index("C") == 3
    assert rank_index("S") == 6
    assert format_rank("F", 0.0) == "F Rank (0%)"
    assert format_rank("C", 40.0) == "C Rank (40%)"
    assert format_rank("S", 100.0) == "S Rank (MAX)"

    with pytest.raises(ValueError):
        rank_index("Z")

    sheet = CharacterSheet.create_default("mage")
    assert sheet.get_affinity("Fire").rank == "F"
    assert sheet.get_affinity("Air").rank == "D"
    horiz = next(sk for sk in sheet.skills if sk.id == "horizontal_slash")
    assert horiz.rank == "C"

    # Stars are completely removed from stats, affinities, and skills
    for st in sheet.visible_stats():
        assert not hasattr(st, "star")
        assert 0 <= st.value <= MAX_STAT_VALUE


def test_default_mage_status_structure():
    sheet = CharacterSheet.create_default()
    assert sheet.class_name == "Mage"
    assert sheet.primary_affinity == "Air"

    stat_ids = [s.id for s in sheet.visible_stats()]
    assert stat_ids == [
        "hp", "might", "agility", "defence", "luck", "mana",
    ]
    assert sheet.get_stat("mp") is None
    assert sheet.get_stat("stamina") is None
    assert sheet.get_stat("sense") is None
    assert sheet.crit_chance == pytest.approx(18.0)

    aff_names = [a.name for a in sheet.visible_affinities()]
    assert aff_names == ["Fire", "Water", "Earth", "Air", "Light", "Dark"]


def test_all_classes_load_cleanly():
    expected = {
        "mage": "Mana",
        "warrior": "Rage",
        "rogue": "Stealth",
        "ranger": "Focus",
        "assassin": "Stealth",
        "tank": "Aura",
    }
    assert [c.id for c in list_classes()] == list(expected.keys())
    for cid, class_stat in expected.items():
        sheet = CharacterSheet.create_default(class_id=cid, gender="female")
        assert sheet.gender == "female"
        assert class_stat in [s.name for s in sheet.class_stats]


def test_random_role_distribution_respects_role_bias():
    rng = random.Random(42)
    tank = CharacterSheet.roll_for_class("tank", gender="female", rng=rng)
    mage = CharacterSheet.roll_for_class("mage", gender="male", rng=rng)
    assassin = CharacterSheet.roll_for_class("assassin", gender="female", rng=rng)
    warrior = CharacterSheet.roll_for_class("warrior", gender="male", rng=rng)

    assert tank.get_stat("hp").value > mage.get_stat("hp").value
    assert tank.get_stat("defence").value > mage.get_stat("defence").value
    assert warrior.get_stat("might").value > mage.get_stat("might").value
    assert assassin.get_stat("agility").value > tank.get_stat("agility").value
    assert assassin.get_stat("luck").value > tank.get_stat("luck").value

    rolls = [
        CharacterSheet.roll_for_class("mage", rng=random.Random(i)).get_stat("mana").value
        for i in range(10)
    ]
    assert len(set(rolls)) > 1
    assert any(a.is_primary and a.is_trained for a in mage.affinities)


def test_level_up_grants_3_stat_points_caps_at_100_and_ranks_promote():
    sheet = CharacterSheet.create_default("warrior")
    might = sheet.get_stat("might")
    luck = sheet.get_stat("luck")
    start_might = might.value
    start_luck = luck.value

    # Partial XP below threshold does not level up or grant stat points
    assert sheet.gain_xp(50) == []
    assert sheet.level == 1
    assert sheet.stat_points == 0
    assert might.value == start_might

    # Leveling up grants +3 Stat Points (stats stay unchanged until player allocates them)
    level_ups = sheet.gain_xp(50)
    assert len(level_ups) == 1
    assert level_ups[0].new_level == 2
    assert level_ups[0].points_gained == STAT_POINTS_PER_LEVEL
    assert sheet.level == 2
    assert sheet.stat_points == 3
    assert might.value == start_might

    # Spending stat points increments values within 0..100
    assert sheet.allocate_stat_point("might", 2) is True
    assert sheet.allocate_stat_point("luck", 1) is True
    assert might.value == start_might + 2
    assert luck.value == start_luck + 1
    assert sheet.crit_chance == pytest.approx(float(luck.value))
    assert sheet.stat_points == 0
    assert sheet.allocate_stat_point("might", 1) is False

    # Cap stat at 100 without wasting leftover points
    sheet.stat_points = 500
    expected_spent = 100 - luck.value
    assert sheet.allocate_stat_point("luck", 200) is True
    assert luck.value == 100
    assert sheet.stat_points == 500 - expected_spent
    assert sheet.allocate_stat_point("luck", 1) is False

    # Level caps strictly at MAX_LEVEL = 100
    sheet.stat_points = 0
    sheet.gain_xp(10_000_000)
    assert sheet.level == MAX_LEVEL
    assert sheet.xp == 0
    assert sheet.xp_to_next_level == 0
    assert sheet.gain_xp(500) == []
    assert sheet.level == MAX_LEVEL

    # Skill & Affinity Rank progression (F -> E -> D -> C -> B -> A -> S, max S 100%)
    fire = sheet.get_affinity("Fire")
    start_rank = fire.rank
    _, promoted = fire.gain_proficiency(120.0)
    assert promoted is True
    assert rank_index(fire.rank) == rank_index(start_rank) + 1
    fire.gain_proficiency(1000.0)
    assert fire.rank == "S"
    assert fire.proficiency == 100.0


def test_gender_rejects_invalid_value():
    with pytest.raises(ValueError):
        CharacterSheet.roll_for_class("mage", gender="other")


def test_hidden_stats_and_fusions_stay_hidden_until_unlocked():
    sheet = CharacterSheet.create_default("mage")
    assert "arcana" not in [s.id for s in sheet.visible_stats()]
    assert sheet.get_stat("arcana") is None
    assert "Ice" not in [a.name for a in sheet.visible_affinities()]

    assert sheet.unlock_hidden_stat("arcana") is True
    assert sheet.unlock_hidden_stat("arcana") is False
    assert "arcana" in [s.id for s in sheet.visible_stats()]
    assert sheet.get_stat("arcana").value >= 1

    assert sheet.unlock_fusion("Ice") is True
    assert "Ice" in [a.name for a in sheet.visible_affinities()]
    assert sheet.get_affinity("Ice").rank == "F"


def test_stat_gating_and_pool_spending():
    sheet = CharacterSheet.create_default("mage")
    mana = sheet.get_stat("mana")
    assert mana is not None
    assert mana.rank_scaled is True
    assert mana.rank == "D"
    assert mana.proficiency == pytest.approx(20.0)
    assert mana.capacity_units == pytest.approx(320.0)

    spark = next(sk for sk in sheet.skills if sk.id == "spark_bolt")
    quick = next(sk for sk in sheet.skills if sk.id == "quick_step")
    tempest = next(sk for sk in sheet.skills if sk.id == "tempest_surge")

    quick_avail = sheet.skill_status(quick)
    assert not quick_avail.gated
    assert quick_avail.casts_possible == 32
    assert quick_avail.stat_name == "Mana"

    spark_avail = sheet.skill_status(spark)
    assert not spark_avail.gated
    assert spark_avail.affordable
    assert spark_avail.casts_possible == 32

    # Tempest Surge requires C Rank in Mana (Mage starts at D Rank)
    tempest_avail = sheet.skill_status(tempest)
    assert tempest_avail.min_rank == "C"
    assert tempest_avail.gated
    assert not tempest_avail.affordable

    assert sheet.spend_skill_cost(spark)
    assert sheet.skill_status(spark).casts_possible == 31
    mana.restore()
    assert sheet.skill_status(spark).casts_possible == 32

    # Unique class stats scale strictly like Affinities (not Stat Points)
    sheet.gain_xp(1000)
    assert sheet.allocate_stat_point("mana", 1) is False
    mana.gain_proficiency(90.0)
    assert mana.rank == "C"
    assert not sheet.skill_status(tempest).gated


def test_status_window_renders_all_tabs_and_allocates_points(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        surface = pygame.Surface((640, 480))
        sprites = PlayerSprites()
        player = Player(4, 4)
        player.status.gain_xp(100)
        assert player.status.stat_points == 3
        hp_before = player.status.get_stat("hp").value

        player.status.get_stat("mana").spend(20.0)
        player.status.unlock_hidden_stat("arcana")
        player.status.unlock_fusion("Ice")

        win = StatusWindow()
        assert not win.is_open
        win.open()
        assert win.is_open
        assert win.view_mode == "menu"

        # Render Party Menu view with roster, then enter Status (all 3 tabs inside)
        roster = [
            player.status,
            CharacterSheet.create_default("warrior"),
            CharacterSheet.create_default("rogue"),
            CharacterSheet.create_default("ranger"),
        ]
        win.draw(surface, player, sprites, "Starting Town", roster=roster, play_time=206.0)
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), player.status, roster=roster)
        assert win.view_mode == "detail"

        for tab in range(3):
            win.set_tab(tab)
            win.draw(surface, player, sprites, "Starting Town", roster=roster)

        # Esc inside Status returns to the parent Menu, and Enter re-opens Status
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), player.status, roster=roster)
        assert win.is_open
        assert win.view_mode == "menu"
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), player.status, roster=roster)
        assert win.view_mode == "detail"

        # Cycle party hero with E / Q
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e), player.status, roster=roster)
        assert win.hero_index == 1
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q), player.status, roster=roster)
        assert win.hero_index == 0

        # Spend 1 stat point on row 0 (HP) via Enter
        win.set_tab(0)
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), player.status)
        assert player.status.get_stat("hp").value == hp_before + 1
        assert player.status.stat_points == 2

        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), player.status)
        assert win.selected_index == 1
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT), player.status)
        assert win.active_tab == 1
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3), player.status)
        assert win.active_tab == 2
        win.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB), player.status)
        assert not win.is_open
    finally:
        pygame.quit()


def test_menus_flow_and_rendering(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        surface = pygame.Surface((640, 480))
        main = MainMenu()
        main.draw(surface)
        assert main.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN)) == "new_game"

        avatar = AvatarSelectMenu()
        avatar.draw(surface, 0.5)
        avatar.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
        assert avatar.chosen_gender == "female"
        assert avatar.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN)) == "next"

        cls_menu = ClassSelectMenu(gender=avatar.chosen_gender)
        cls_menu.draw(surface)
        before = [s.value for s in cls_menu.current_sheet.visible_stats()]
        cls_menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
        assert cls_menu.current_sheet.class_id == "warrior"
        assert cls_menu.current_sheet.gender == "female"
        cls_menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
        assert cls_menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN)) == "start"
        assert len(before) == 6

        game = Game()
        assert not hasattr(game, "main_menu")
        assert not game.status_window.is_open
        game.draw()

        # Verify pressing M or Tab in Game.handle_events() opens Menu -> Status cleanly
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m))
        game.handle_events()
        assert game.status_window.is_open
        assert game.status_window.view_mode == "menu"
        game.draw()
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        game.handle_events()
        assert game.status_window.view_mode == "detail"
        game.draw()
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        game.handle_events()
        assert game.status_window.is_open
        assert game.status_window.view_mode == "menu"
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        game.handle_events()
        assert not game.status_window.is_open

        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
        game.handle_events()
        assert game.status_window.is_open
        assert game.status_window.view_mode == "menu"
        game.draw()
    finally:
        pygame.quit()
