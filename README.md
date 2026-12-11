# Untitled RPG

A top-down, turn-based RPG (work in progress). This is the base: a map you can walk around.

## Run

    pip install -r requirements.txt
    python main.py

## Controls

| Key | Action |
|---|---|
| Arrow keys or WASD | Walk |
| Shift (held) | Run |
| F3 | Show debug info |
| Esc | Quit |

## Test

    pytest

## Project layout

    main.py                  starts the game
    rpg/settings.py          tile size, window size, walking speed
    rpg/tilemap.py           the map and walking rules (no drawing)
    rpg/player.py            grid walking and animation state (no drawing)
    rpg/camera.py            camera that follows the player
    rpg/tiles.py             tile artwork (drawn with code for now)
    rpg/sprites.py           player artwork (drawn with code for now)
    rpg/render.py            drawing the map, player and text
    rpg/game.py              window, input and the main loop
    data/maps/               maps as JSON; edit these to change the world
    tests/                   automated tests

## Editing a map

Open `data/maps/starting_town.json`. `rows` is the map, one text row per line,
and `legend` says what each letter means (G = grass, T = tree, and so on).
Every row must have the same length. `spawn` is the starting tile `[x, y]`.
To add a new tile type, add a letter to the legend and draw it in `rpg/tiles.py`.
