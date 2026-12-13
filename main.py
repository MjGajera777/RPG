"""Launch the RPG — defaults to the Ursina 3D Tactical Arena.

Pass `--pygame` to launch the legacy Pygame overworld client instead.
"""
import sys

if __name__ == "__main__":
    if "--pygame" in sys.argv:
        from rpg.game import Game

        Game().run()
    else:
        from rpg.board_view import launch_ursina_battle

        launch_ursina_battle()
