"""
Точка входа в игру РБМК-1000.
Запуск: python main.py
Моды:  python main.py --Mod mod.rm   (можно несколько --Mod)
"""

import argparse
import sys

import pygame

import config
import mods
from game import Game


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="RBMK", description="Симулятор РБМК: смены и городская сеть")
    parser.add_argument(
        "--Mod", "--mod", dest="mods", action="append", metavar="FILE.rm",
        help="закрытый мод .rm (можно указать несколько раз)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    # Моды загружаются до создания игры: они расширяют каталоги реакторов
    # и сложностей, регистрируют экраны и пункты меню.
    loaded = mods.load_mods(args.mods)
    if loaded:
        print(f"[RBMK] Активно модов: {len(loaded)}")
        for mod in loaded:
            print(f"[RBMK]   {mod['name']} ({mod['kind']})")

    pygame.init()

    # Инициализация микшера (звук не критичен — играем и без него)
    try:
        pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
    except pygame.error:
        print("Звук недоступен, играем без него.")

    screen = pygame.display.set_mode((config.SCREEN_WIDTH, config.SCREEN_HEIGHT),
                                     pygame.RESIZABLE)
    pygame.display.set_caption(config.TITLE)
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    icon.fill((0, 0, 0, 0))
    pygame.draw.circle(icon, (220, 220, 40), (16, 16), 14)
    pygame.draw.circle(icon, (40, 200, 200), (16, 16), 6)
    pygame.display.set_icon(icon)

    game = Game(screen)
    game.run()
    pygame.quit()
    sys.exit(0)


if __name__ == "__main__":
    main()
