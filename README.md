# Untitled RPG

A top-down, turn-based RPG (work in progress). See [GUIDEBOOK.md](GUIDEBOOK.md) for a full breakdown of all stats, 5-star scaling, battle board rules, and progression mechanics.

## Run

    pip install -r requirements.txt
    python main.py

## Controls

| Key | Action |
|---|---|
| Arrow keys or WASD | Walk (or move on Battle board / navigate Status window) |
| Shift (held) | Run |
| E / Enter / Space | Spar with Training Dummy, Fight Monster, or Rest at Door |
| F2 | Switch test character (Mage / Warrior / Rogue / Ranger) |
| Tab or C | Open / close Avatar Status window |
| 1 / 2 / 3 | Switch Status window tabs (or battle actions in combat) |
| F3 | Show debug info |
| Esc | Close Status window / Exit battle / Quit |

## Test

    pytest

## Project layout

    main.py                  starts the game
    rpg/settings.py          tile size, window size, walking speed
    rpg/tilemap.py           the map and walking rules (no drawing)
    rpg/player.py            grid walking and animation state (no drawing)
    rpg/camera.py            camera that follows the player
    rpg/tiles.py             tile artwork (drawn with code for now)
    rpg/sprites.py           player artwork (male/female & class outfits)
    rpg/status.py            avatar class, 5-star stats, random role rolls, affinities, skills
    rpg/status_ui.py         modal status window overlay
    rpg/battle.py            board turn-based battle engine (no drawing)
    rpg/render3d.py          software 3D camera, lighting, and 3D chess-piece meshes
    rpg/battle_ui.py         3D chess-arena battle screen and strategy placement UI
    rpg/menus.py             main menu, avatar gender selection, and class selection (disabled during testing)
    rpg/render.py            drawing the map, player and text
    rpg/game.py              window, input and the main loop
    data/maps/               maps as JSON; edit these to change the world
    data/classes.json        character classes and starting stats
    data/affinities.json     base and fusion elemental affinities
    data/skills.json         skills and star-percent costs
    tests/                   automated tests

## Editing a map

Open `data/maps/starting_town.json`. `rows` is the map, one text row per line,
and `legend` says what each letter means (G = grass, T = tree, and so on).
Every row must have the same length. `spawn` is the starting tile `[x, y]`.
To add a new tile type, add a letter to the legend and draw it in `rpg/tiles.py`.
