import random

import pygame
import pytest

from rpg.game import Game
from rpg.menus import AvatarSelectMenu, ClassSelectMenu, MainMenu
from rpg.player import Player
from rpg.sprites import PlayerSprites
from rpg.status import (
    CharacterSheet,
    format_star,
    from_base_units,
    list_classes,
    star_capacity,
    to_base_units,
)
from rpg.status_ui import StatusWindow


def test_star_scale_matches_design_worked_example():
    assert star_capacity(0) == 100.0
    assert star_capacity(1) == 1000.0
    assert star_capacity(5) == 625_000.0

    # 0★ 10% skill cost (10 units) with 1★ 0% Stamina (500 units) -> 50 casts
    stamina_pool = to_base_units(1, 0)
    skill_cost = to_base_units(0, 10)
    assert stamina_pool == pytest.approx(500.0)
    assert skill_cost == pytest.approx(10.0)
    assert int(stamina_pool // skill_cost) == 50

    assert to_base_units(2, 0) == pytest.approx(2500.0)
    assert to_base_units(5, 0) == pytest.approx(312_500.0)
    assert from_base_units(500.0) == (1, pytest.approx(0.0))
    assert from_base_units(750.0) == (1, pytest.approx(50.0))
    assert format_star(1, 0.0) == "1★ 0%"
    assert format_star(0, 10.0) == "0★ 10%"


def test_star_scale_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        star_capacity(-1)
    with pytest.raises(ValueError):
        star_capacity(6)
    with pytest.raises(ValueError):
        to_base_units(1, -5)


def test_default_mage_status_structure():
    sheet = CharacterSheet.create_default()
    assert sheet.class_name == "Mage"
    assert sheet.primary_affinity == "Air"

    stat_ids = [s.id for s in sheet.visible_stats()]
    assert stat_ids == [
        "hp", "might", "agility", "defence", "sense", "stamina", "mana",
    ]
    assert sheet.get_stat("mp") is None

    aff_names = [a.name for a in sheet.visible_affinities()]
    assert aff_names == ["Fire", "Water", "Earth", "Air", "Light", "Dark"]


def test_all_four_classes_load_cleanly():
    expected = {
        "mage": "Mana",
        "warrior": "Rage",
        "rogue": "Focus",
        "ranger": "Focus",
        "assassin": "Focus",
        "tank": "Guard",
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

    # Role biases hold cleanly on the 7-star scale
    assert tank.get_stat("hp").capacity_units > mage.get_stat("hp").capacity_units
    assert tank.get_stat("defence").capacity_units > mage.get_stat("defence").capacity_units
    assert warrior.get_stat("might").capacity_units > mage.get_stat("might").capacity_units
    assert assassin.get_stat("agility").capacity_units > tank.get_stat("agility").capacity_units
    assert mage.get_stat("sense").capacity_units > tank.get_stat("sense").capacity_units

    # Repeated rolls produce varied distributions
    rolls = [
        CharacterSheet.roll_for_class("mage", rng=random.Random(i)).get_stat("mana").capacity_units
        for i in range(10)
    ]
    assert len(set(rolls)) > 1
    assert any(a.is_primary and a.units > 0 for a in mage.affinities)


def test_usage_proficiency_and_star_cap_no_auto_jump():
    sheet = CharacterSheet.create_default("warrior")

    # Actions queue training without changing stats until level-up
    hp_before = sheet.get_stat("hp").proficiency
    def_before = sheet.get_stat("defence").proficiency
    might_before = sheet.get_stat("might").proficiency
    sta_before = sheet.get_stat("stamina").proficiency

    sheet.record_damage_taken(damage_units=10.0, mitigated_units=5.0)
    sheet.record_physical_attack(stamina_cost_units=2.0, damage_dealt_units=8.0)
    sheet.record_dodge()
    sheet.record_sense_use()
    sheet.record_class_action("rage", 2.0)

    # Stats have NOT changed yet before reaching the XP threshold
    assert sheet.get_stat("hp").proficiency == hp_before
    assert sheet.get_stat("defence").proficiency == def_before
    assert sheet.get_stat("might").proficiency == might_before
    assert sheet.get_stat("stamina").proficiency == sta_before
    assert sheet.get_stat("hp").current_units < sheet.get_stat("hp").capacity_units

    # Partial XP below threshold does not level up or change stats
    assert sheet.gain_xp(50) == []
    assert sheet.level == 1
    assert sheet.get_stat("might").proficiency == might_before

    # Hitting XP threshold triggers Level 2 and applies queued stat gains
    level_ups = sheet.gain_xp(50)
    assert len(level_ups) == 1
    assert level_ups[0].new_level == 2
    assert sheet.level == 2
    assert sheet.get_stat("hp").proficiency > hp_before
    assert sheet.get_stat("defence").proficiency > def_before
    assert sheet.get_stat("might").proficiency > might_before
    assert sheet.get_stat("stamina").proficiency > sta_before
    assert sheet.get_stat("agility").proficiency > 75.0
    assert sheet.get_stat("sense").proficiency > 60.0
    assert sheet.get_stat("rage").proficiency > 15.0

    # Cap rule: pushing a stat to 100% stops increasing and does NOT jump a star
    might_stat = sheet.get_stat("might")
    start_star = might_stat.star
    sheet.gain_stat_proficiency("might", 500.0)
    assert might_stat.star == start_star
    assert might_stat.proficiency == 100.0
    assert might_stat.remaining_to_upgrade == 0.0
    assert might_stat.is_upgrade_ready

    # Leveling up further cannot push Might past 100% until an upgrade quest runs
    sheet.record_physical_attack(stamina_cost_units=1.0, damage_dealt_units=5.0)
    sheet.gain_xp(sheet.xp_to_next_level)
    assert might_stat.star == start_star
    assert might_stat.proficiency == 100.0

    # Completing an upgrade quest promotes to next star at 0%
    assert sheet.upgrade_stat_star("might") is True
    assert might_stat.star == start_star + 1
    assert might_stat.proficiency == 0.0
    assert not might_stat.is_upgrade_ready
    sheet.record_physical_attack(stamina_cost_units=1.0, damage_dealt_units=5.0)
    sheet.gain_xp(sheet.xp_to_next_level)
    assert might_stat.proficiency > 0.0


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
    assert sheet.get_stat("arcana").star_and_percent == (1, 0.0)

    assert sheet.unlock_fusion("Ice") is True
    assert "Ice" in [a.name for a in sheet.visible_affinities()]
    assert sheet.get_affinity("Ice").star_and_percent == (1, 0.0)


def test_natural_gating_and_pool_spending():
    sheet = CharacterSheet.create_default("mage")
    mana = sheet.get_stat("mana")
    stamina = sheet.get_stat("stamina")
    assert mana is not None and stamina is not None

    spark = next(sk for sk in sheet.skills if sk.id == "spark_bolt")
    quick = next(sk for sk in sheet.skills if sk.id == "quick_step")
    tempest = next(sk for sk in sheet.skills if sk.id == "tempest_surge")

    # 1★ 0% Stamina (500 units) casts 0★ 10% skill (10 units) 50 times
    quick_avail = sheet.skill_status(quick)
    assert not quick_avail.gated
    assert quick_avail.casts_possible == 50

    spark_avail = sheet.skill_status(spark)
    assert not spark_avail.gated
    assert spark_avail.affordable
    assert spark_avail.casts_possible == 60

    tempest_avail = sheet.skill_status(tempest)
    assert tempest_avail.gated
    assert not tempest_avail.affordable
    assert tempest_avail.casts_possible == 0

    assert mana.spend(spark.cost_units)
    assert sheet.skill_status(spark).casts_possible == 59
    mana.restore()
    assert sheet.skill_status(spark).casts_possible == 60


def test_status_window_renders_all_tabs_and_handles_input(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    try:
        surface = pygame.Surface((640, 480))
        sprites = PlayerSprites()
        player = Player(4, 4)
        # Deplete Mana slightly and unlock one hidden stat + fusion to test all paths
        player.status.get_stat("mana").spend(to_base_units(0, 20))
        player.status.unlock_hidden_stat("arcana")
        player.status.unlock_fusion("Ice")

        win = StatusWindow()
        assert not win.is_open
        win.open()
        assert win.is_open

        for tab in range(3):
            win.set_tab(tab)
            win.draw(surface, player, sprites, "Starting Town")

        # Navigate down and switch tabs via keyboard events
        win.set_tab(0)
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
        before = [s.capacity_units for s in cls_menu.current_sheet.visible_stats()]
        cls_menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
        assert cls_menu.current_sheet.class_id == "warrior"
        assert cls_menu.current_sheet.gender == "female"
        cls_menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
        assert cls_menu.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN)) == "start"
        assert len(before) == 7

        # Game boots directly into the world during testing (no menus)
        game = Game()
        assert not hasattr(game, "main_menu")
        assert not game.status_window.is_open
        game.draw()
    finally:
        pygame.quit()
