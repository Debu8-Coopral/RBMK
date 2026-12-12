"""
Основной класс игры: состояния, обработка ввода, физика, 2D-рендеринг.
"""

import random
import array
import json
import math
import os
import time

import pygame

import config
import menus
import mods
from city import CityGrid
from reactor import Reactor

# Состояния игры
MENU = "menu"
PLAYING = "playing"
PAUSED = "paused"
SETTINGS = "settings"
HELP = "help"
EXPLODING = "exploding"
GAME_OVER = "game_over"
WON = "won"
REACTOR_SELECT = "reactor_select"
MOD = "mod"  # экран, зарегистрированный модом (.rm)
SAVE = "save"  # выбор слота сохранения
LOAD = "load"  # выбор слота загрузки

FONT_STACK = "calibri,segoeui,arial,tahoma,dejavusans"


def make_fonts():
    """Загрузка шрифтов с поддержкой кириллицы."""
    return {
        "title": pygame.font.SysFont(FONT_STACK, config.FONT_TITLE, bold=True),
        "heading": pygame.font.SysFont(FONT_STACK, config.FONT_HEADING, bold=True),
        "large": pygame.font.SysFont(FONT_STACK, config.FONT_LARGE, bold=True),
        "body": pygame.font.SysFont(FONT_STACK, config.FONT_BODY),
        "small": pygame.font.SysFont(FONT_STACK, config.FONT_SMALL),
        "tiny": pygame.font.SysFont(FONT_STACK, config.FONT_TINY),
        "mono": pygame.font.SysFont("consolas,couriernew", config.FONT_SMALL),
    }


def make_tone(freq, ms, volume=0.4, sample_rate=22050):
    """Генерация короткого сигнала без внешних файлов (16 бит, моно)."""
    n = int(sample_rate * ms / 1000)
    buf = array.array("h", (0 for _ in range(n)))
    for i in range(n):
        t = i / sample_rate
        fade = min(1.0, (n - i) / (sample_rate * 0.02))  # затухание в конце
        val = math.sin(2 * math.pi * freq * t) * volume * fade
        buf[i] = int(max(-1.0, min(1.0, val)) * 32767)
    try:
        return pygame.mixer.Sound(buffer=buf.tobytes())
    except pygame.error:
        return None


class Game:
    """Главный класс игры."""

    def __init__(self, screen):
        self.display = screen
        # Логический холст 1280x720: вся игра рисуется на него, а на экран
        # выводится с масштабом — окно можно тянуть за край как угодно.
        self.screen = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
        self.view_scale = 1.0
        self.view_rect = pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        self.mouse_pos = (config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2)
        self.clock = pygame.time.Clock()
        self.running = True
        self.state = MENU
        self.prev_state = MENU

        self.settings = menus.load_settings()
        self.settings.setdefault("best_score", 0)
        self.settings.setdefault("selected_reactors", [1, 2])
        self.settings.setdefault("credits", 0)
        self.settings.setdefault("unlocked_types", [config.DEFAULT_REACTOR_TYPE])
        self.settings.setdefault("block_types", {})
        self.settings.setdefault("window_size", [config.SCREEN_WIDTH,
                                                 config.SCREEN_HEIGHT])
        self._normalize_shop()
        self.fonts = make_fonts()

        # Энергоблоки (список пересоздаётся при старте смены)
        self.reactors = [Reactor(block, self._block_type(block))
                         for block in self._selected_blocks()]
        self.active_index = 0
        self.city = CityGrid(self.settings["difficulty"])

        # Операторский контроль
        self.ignore_timeout = config.IGNORE_TIMEOUT
        self.heat_mult = 1.0
        self.credits_awarded = False

        # Эффекты
        self.explosion_time = 0.0
        self.explosion_center = (220, 314)
        self.death_reason = ""
        self.final_stats = {"time": 0, "score": 0, "energy": 0,
                            "districts": 0, "reactors": 0, "credits_earned": 0}
        self.won = False
        self.flash = 0.0
        self.alarm_phase = 0.0
        self.instruction_timer = 0.0

        # Звуки
        self.snd_alarm = make_tone(880, 220, 0.3)
        self.snd_explosion = make_tone(90, 900, 0.7)
        self.snd_click = make_tone(440, 60, 0.15)
        self.snd_win = make_tone(660, 500, 0.35)
        self.apply_sound()
        self.last_beep = 0.0

        # Меню
        self.main_menu = menus.MainMenu(self)
        self.reactor_menu = menus.ReactorSelectMenu(self)
        self.settings_menu = menus.SettingsMenu(self)
        self.pause_menu = menus.PauseMenu(self)
        self.help_menu = menus.HelpMenu(self)
        self.gameover_menu = menus.GameOverMenu(self)
        self.victory_menu = menus.VictoryMenu(self)
        self.main_menu.build()
        if not self.settings["fullscreen"]:
            self.apply_video_mode()   # восстановить сохранённый размер окна
        # Экран мода (создаётся лениво по screen_id)
        self.mod_screen = None
        self.mod_screen_id = None

    @property
    def reactor(self):
        """Активный энергоблок."""
        return self.reactors[self.active_index]

    def _selected_blocks(self):
        """Корректный список выбранных энергоблоков."""
        raw = self.settings.get("selected_reactors", [1])
        blocks = []
        for value in raw:
            try:
                block = int(value)
            except (TypeError, ValueError):
                continue
            if 1 <= block <= config.MAX_REACTORS:
                blocks.append(block)
        blocks = sorted(set(blocks))
        return blocks or [1]

    # ------------------------------------------------------------------
    # Ангар: типы реакторов и кредиты
    # ------------------------------------------------------------------
    def _normalize_shop(self):
        """Привести настройки магазина к корректному виду."""
        s = self.settings
        try:
            s["credits"] = max(0, int(s.get("credits", 0)))
        except (TypeError, ValueError):
            s["credits"] = 0

        unlocked = [t for t in s.get("unlocked_types", [])
                    if t in config.REACTOR_TYPES]
        if config.DEFAULT_REACTOR_TYPE not in unlocked:
            unlocked.insert(0, config.DEFAULT_REACTOR_TYPE)
        s["unlocked_types"] = unlocked

        block_types = {}
        for block, type_id in (s.get("block_types") or {}).items():
            try:
                block = int(block)
            except (TypeError, ValueError):
                continue
            if 1 <= block <= config.MAX_REACTORS and type_id in unlocked:
                block_types[str(block)] = type_id
        for block in self._selected_blocks():
            block_types.setdefault(str(block), config.DEFAULT_REACTOR_TYPE)
        s["block_types"] = block_types

    def _block_type(self, block):
        """Тип реактора, назначенный энергоблоку."""
        type_id = self.settings.get("block_types", {}).get(
            str(block), config.DEFAULT_REACTOR_TYPE)
        if type_id not in config.REACTOR_TYPES:
            return config.DEFAULT_REACTOR_TYPE
        if type_id not in self.settings.get("unlocked_types", []):
            return config.DEFAULT_REACTOR_TYPE
        return type_id

    def unlocked_types(self):
        """Разблокированные типы в порядке каталога."""
        unlocked = set(self.settings.get("unlocked_types", []))
        return [(tid, info) for tid, info in config.REACTOR_TYPES.items()
                if tid in unlocked]

    def buy_type(self, type_id):
        """Купить тип реактора за кредиты. Возвращает True при успехе."""
        info = config.REACTOR_TYPES.get(type_id)
        if info is None or type_id in self.settings["unlocked_types"]:
            return False
        price = int(info["price"])
        if self.settings["credits"] < price:
            return False
        self.settings["credits"] -= price
        self.settings["unlocked_types"].append(type_id)
        menus.save_settings(self.settings)
        return True

    def set_block_type(self, block, type_id):
        """Назначить энергоблоку разблокированный тип реактора."""
        if type_id not in self.settings["unlocked_types"]:
            return False
        self.settings["block_types"][str(block)] = type_id
        menus.save_settings(self.settings)
        return True

    # ------------------------------------------------------------------
    # Переходы между состояниями
    # ------------------------------------------------------------------
    def start_game(self):
        """Начать новую смену на выбранных энергоблоках."""
        params = menus.DIFFICULTY_PARAMS.get(self.settings["difficulty"])
        if not params:
            params = menus.DIFFICULTY_PARAMS[menus.DIFFICULTIES[2]]
        self.ignore_timeout = params.get("ignore_timeout", config.IGNORE_TIMEOUT)
        self.heat_mult = params.get("heat_mult", 1.0)

        blocks = self._selected_blocks()
        self.settings["selected_reactors"] = blocks
        self._normalize_shop()
        self.reactors = [Reactor(block, self._block_type(block)) for block in blocks]
        for reactor in self.reactors:
            reactor.reset()
            reactor.heat_mult = self.heat_mult
            reactor.ignore_timeout = self.ignore_timeout
            reactor.attention_rate = 100.0 / max(1, self.ignore_timeout)

        self.active_index = 0
        self.city.reset(self.settings["difficulty"])
        self.won = False
        self.credits_awarded = False
        self.explosion_time = 0.0
        self.death_reason = ""
        self.final_stats = {"time": 0, "score": 0, "energy": 0,
                            "districts": 0, "reactors": len(self.reactors),
                            "credits_earned": 0}
        self.state = PLAYING
        if self.settings["show_help"]:
            self.instruction_timer = 7.0

    def open_reactor_select(self):
        self.reactor_menu.scroll = 0.0
        self.reactor_menu.build()
        self.state = REACTOR_SELECT

    def open_settings(self):
        self.prev_state = MENU
        self.settings_menu.build()
        self.state = SETTINGS

    def open_settings_from_pause(self):
        self.prev_state = PAUSED
        self.settings_menu.build()
        self.state = SETTINGS

    def back_to_main(self):
        self.main_menu.build()
        self.state = MENU

    def back_from_help(self):
        self.main_menu.build()
        self.state = MENU

    def open_help(self):
        self.help_menu.build()
        self.state = HELP

    # ------------------------------------------------------------------
    # Экраны модов
    # ------------------------------------------------------------------
    def open_mod_screen(self, screen_id):
        """Открыть экран, зарегистрированный модом (mods.SCREENS)."""
        factory = mods.SCREENS.get(screen_id)
        if factory is None:
            return
        try:
            screen_obj = factory(self)
        except Exception as exc:  # мод не должен ронять игру
            print(f"[RBMK] Модовый экран '{screen_id}': ошибка создания: {exc}")
            return
        build = getattr(screen_obj, "build", None)
        if callable(build):
            try:
                build()
            except Exception as exc:
                print(f"[RBMK] Модовый экран '{screen_id}': ошибка build: {exc}")
        self.mod_screen = screen_obj
        self.mod_screen_id = screen_id
        self.play(self.snd_click)
        self.state = MOD

    def close_mod_screen(self):
        """Закрыть модовый экран (ESC / кнопка НАЗАД)."""
        self.mod_screen = None
        self.mod_screen_id = None
        self.main_menu.build()
        self.state = MENU

    # ------------------------------------------------------------------
    # Сохранение и загрузка смены (3 слота, Saves/ рядом с игрой)
    # ------------------------------------------------------------------
    SAVE_SLOTS = 3

    def _save_path(self, slot):
        return os.path.join(mods.base_dir(), "Saves", f"slot{slot}.json")

    @staticmethod
    def save_info(slot):
        """Краткая сводка слота для меню. None, если слот пуст."""
        path = os.path.join(mods.base_dir(), "Saves", f"slot{slot}.json")
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            return {
                "date": str(data.get("date", "?")),
                "difficulty": str(data.get("difficulty", "?")),
                "time": float(data.get("time", 0)),
                "score": int(data.get("score", 0)),
                "won": bool(data.get("won", False)),
            }
        except (ValueError, OSError):
            return {"date": "повреждён", "difficulty": "?", "time": 0,
                    "score": 0, "won": False}

    def has_saves(self):
        return any(self.save_info(i) for i in range(1, self.SAVE_SLOTS + 1))

    def save_shift(self, slot):
        """Записать текущую смену в слот. True при успехе."""
        if not self.reactors:
            return False
        data = {
            "version": 1,
            "date": time.strftime("%d.%m.%Y %H:%M"),
            "difficulty": self.settings.get("difficulty", ""),
            "time": max((r.survival_time for r in self.reactors), default=0.0),
            "score": int(sum(r.score for r in self.reactors) + self.city.score),
            "won": self.won,
            "credits_awarded": self.credits_awarded,
            "active_index": self.active_index,
            "reactors": [self._reactor_snapshot(r) for r in self.reactors],
            "city": self._city_snapshot(),
        }
        path = self._save_path(slot)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError:
            return False
        return True

    @staticmethod
    def _reactor_snapshot(r):
        return {
            "block_id": r.block_id,
            "type_id": r.type_id,
            "rods": r.rods,
            "power": r.power,
            "temperature": r.temperature,
            "coolant": r.coolant,
            "pump_speed": r.pump_speed,
            "pressure": r.pressure,
            "scram_active": r.scram_active,
            "scram_cooldown": r.scram_cooldown,
            "difficulty": r.difficulty,
            "survival_time": r.survival_time,
            "score": r.score,
            "energy_output": r.energy_output,
            "thermal_mw": r.thermal_mw,
            "turbine_output": r.turbine_output,
            "turbine_tripped": r.turbine_tripped,
            "turbine_trip_timer": r.turbine_trip_timer,
            "grid_connected": r.grid_connected,
            "attention": r.attention,
            "unattended_time": r.unattended_time,
        }

    def _city_snapshot(self):
        return {
            "difficulty": self.city.difficulty,
            "frequency": self.city.frequency,
            "under_freq_time": self.city.under_freq_time,
            "blackout_timer": self.city.blackout_timer,
            "hold_timer": self.city.hold_timer,
            "score": self.city.score,
            "win": self.city.win,
            "districts": [{"name": d.name, "online": d.online}
                          for d in self.city.districts],
        }

    def load_shift(self, slot):
        """
        Восстановить смену из слота и продолжить игру.
        True при успехе; при битом файле или недоступной сложности — False.
        """
        path = self._save_path(slot)
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            reactors_data = data["reactors"]
            city_data = data["city"]
        except (ValueError, OSError, KeyError):
            return False
        if not isinstance(reactors_data, list) or not reactors_data:
            return False

        difficulty = data.get("difficulty", self.settings["difficulty"])
        if difficulty not in menus.DIFFICULTY_PARAMS:
            return False
        self.settings["difficulty"] = difficulty
        params = menus.DIFFICULTY_PARAMS[difficulty]
        self.ignore_timeout = params.get("ignore_timeout", config.IGNORE_TIMEOUT)
        self.heat_mult = params.get("heat_mult", 1.0)

        reactors = []
        for rd in reactors_data:
            try:
                block = int(rd["block_id"])
            except (KeyError, TypeError, ValueError):
                continue
            if not 1 <= block <= config.MAX_REACTORS:
                continue
            reactor = Reactor(block, str(rd.get("type_id", "")))
            reactor.reset()
            for key, value in rd.items():
                if key in ("block_id", "type_id"):
                    continue
                if hasattr(reactor, key):
                    setattr(reactor, key, value)
            # Мёртвый блок в сохранении не оживляем, но и игру не ломаем
            reactor.explosion = False
            reactor.meltdown = False
            reactor.warnings = []
            reactor.heat_mult = self.heat_mult
            reactor.ignore_timeout = self.ignore_timeout
            reactor.attention_rate = 100.0 / max(1, self.ignore_timeout)
            reactors.append(reactor)
        if not reactors:
            return False
        self.reactors = reactors
        self.active_index = max(0, min(int(data.get("active_index", 0)),
                                       len(reactors) - 1))

        self.city.reset(city_data.get("difficulty", difficulty))
        online = {str(item.get("name")): bool(item.get("online"))
                  for item in city_data.get("districts", [])}
        for district in self.city.districts:
            if district.name in online:
                district.online = online[district.name]
        for key in ("frequency", "under_freq_time", "blackout_timer",
                    "hold_timer", "score"):
            try:
                setattr(self.city, key, float(city_data.get(key,
                                                            getattr(self.city, key))))
            except (TypeError, ValueError):
                pass
        self.city.win = bool(city_data.get("win", False))

        self.won = bool(data.get("won", False))
        # Кредиты за уже завершённую цель не начислять повторно
        self.credits_awarded = bool(data.get("credits_awarded", False))
        self.death_reason = ""
        self.explosion_time = 0.0
        self.flash = 0.0
        self.alarm_phase = 0.0
        self.instruction_timer = 0.0
        self.state = PLAYING
        return True

    # ------------------------------------------------------------------
    # Меню слотов
    # ------------------------------------------------------------------
    def open_save_menu(self):
        if self.state not in (PLAYING, PAUSED):
            return
        self.prev_state = PAUSED if self.state == PAUSED else PLAYING
        self.save_menu = menus.SlotMenu(self, "save")
        self.save_menu.build()
        self.state = SAVE

    def open_load_menu(self, from_state=None):
        self.prev_state = from_state or MENU
        self.load_menu = menus.SlotMenu(self, "load")
        self.load_menu.build()
        self.state = LOAD

    def pause(self):
        if self.state == PLAYING:
            self.pause_menu.build()
            self.state = PAUSED

    def resume(self):
        if self.prev_state == PAUSED or self.state == PAUSED:
            self.state = PLAYING
        elif self.state == SETTINGS:
            self.state = self.prev_state if self.prev_state == PAUSED else MENU
            if self.state == PAUSED:
                self.pause_menu.build()

    def resume_from_victory(self):
        """Продолжить смену после выполнения цели."""
        self.state = PLAYING
        self.instruction_timer = 0.0

    def game_over_menu_from_pause(self):
        """Прервать смену и вернуться в меню, сохранив заработанное."""
        if self.state == PAUSED and self.reactors and not self.credits_awarded:
            self._award_credits()
        self.main_menu.build()
        self.state = MENU

    def quit(self):
        self.running = False

    # ------------------------------------------------------------------
    # Настройки
    # ------------------------------------------------------------------
    def apply_video_mode(self):
        """Переключить полноэкранный/оконный режим. Окно — любого размера."""
        if self.settings["fullscreen"]:
            flags = pygame.FULLSCREEN
            size = (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        else:
            flags = pygame.RESIZABLE
            w, h = self.settings.get("window_size", [config.SCREEN_WIDTH,
                                                     config.SCREEN_HEIGHT])
            size = (max(640, int(w)), max(360, int(h)))
        self.display = pygame.display.set_mode(size, flags)
        self._update_view()
        self.fonts = make_fonts()

    # ------------------------------------------------------------------
    # Масштабируемое окно: холст 1280x720 -> любой размер окна
    # ------------------------------------------------------------------
    def _update_view(self):
        """Пересчитать масштаб и позицию холста под текущий размер окна."""
        dw, dh = self.display.get_size()
        scale = min(dw / config.SCREEN_WIDTH, dh / config.SCREEN_HEIGHT)
        self.view_scale = max(scale, 0.05)
        w = max(1, int(config.SCREEN_WIDTH * self.view_scale))
        h = max(1, int(config.SCREEN_HEIGHT * self.view_scale))
        self.view_rect = pygame.Rect((dw - w) // 2, (dh - h) // 2, w, h)

    def present(self):
        """Вывести логический холст на экран с сохранением пропорций."""
        if self.view_rect.size == self.screen.get_size():
            scaled = self.screen
        else:
            scaled = pygame.transform.scale(self.screen, self.view_rect.size)
        self.display.fill((0, 0, 0))
        self.display.blit(scaled, self.view_rect)

    def to_logical(self, pos):
        """Экранные координаты мыши -> координаты холста 1280x720."""
        x = (pos[0] - self.view_rect.x) / self.view_scale
        y = (pos[1] - self.view_rect.y) / self.view_scale
        return (int(max(0, min(config.SCREEN_WIDTH - 1, x))),
                int(max(0, min(config.SCREEN_HEIGHT - 1, y))))

    def apply_sound(self):
        vol = self.settings["volume"] if self.settings["sound"] else 0.0
        if pygame.mixer.get_init():
            pygame.mixer.set_num_channels(8)
            for snd in (self.snd_alarm, self.snd_explosion, self.snd_click, self.snd_win):
                if snd is not None:
                    snd.set_volume(vol)

    def play(self, sound):
        if self.settings["sound"] and sound is not None and pygame.mixer.get_init():
            sound.play()

    # ------------------------------------------------------------------
    # Основной цикл
    # ------------------------------------------------------------------
    def run(self):
        while self.running:
            dt = min(self.clock.tick(config.FPS) / 1000.0, 0.05)
            self.handle_events()
            self.update(dt)
            self.draw()
            self.present()
            pygame.display.flip()
        if not self.settings["fullscreen"]:
            self.settings["window_size"] = list(self.display.get_size())
        menus.save_settings(self.settings)

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                continue

            if event.type in (pygame.VIDEORESIZE, pygame.VIDEOEXPOSE):
                self._update_view()
                continue

            # Мышь: окно может быть любого размера — переводим в координаты холста
            if event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN,
                              pygame.MOUSEBUTTONUP):
                event.pos = self.to_logical(event.pos)
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEWHEEL and hasattr(event, "pos"):
                event.pos = self.to_logical(event.pos)
                self.mouse_pos = event.pos

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if self.state == PLAYING:
                        self.pause()
                        continue
                    if self.state == PAUSED:
                        self.resume()
                        continue
                    if self.state == WON:
                        self.resume_from_victory()
                        continue
                    if self.state in (SETTINGS, HELP, REACTOR_SELECT, MOD,
                                      SAVE, LOAD):
                        self.play(self.snd_click)
                        if self.state == SETTINGS and self.prev_state == PAUSED:
                            self.pause_menu.build()
                            self.state = PAUSED
                        elif self.state == MOD:
                            self.close_mod_screen()
                        elif self.state == SAVE:
                            if self.prev_state == PAUSED:
                                self.pause_menu.build()
                                self.state = PAUSED
                            else:
                                self.state = PLAYING
                        elif self.state == LOAD:
                            if self.prev_state == PAUSED:
                                self.pause_menu.build()
                                self.state = PAUSED
                            else:
                                self.main_menu.build()
                                self.state = MENU
                        else:
                            self.main_menu.build()
                            self.state = MENU
                        continue
                if event.key == pygame.K_p and self.state in (PLAYING, PAUSED):
                    if self.state == PLAYING:
                        self.pause()
                    else:
                        self.resume()
                    continue
                if self.state == PLAYING and event.key == pygame.K_F1:
                    self.instruction_timer = 7.0
                if self.state == PLAYING and pygame.K_1 <= event.key <= pygame.K_4:
                    index = event.key - pygame.K_1
                    if index < len(self.reactors):
                        self.active_index = index
                        self.reactor.touch()
                        self.play(self.snd_click)
                    continue
                if self.state == PLAYING and event.key == pygame.K_TAB:
                    if self.reactors:
                        self.active_index = (self.active_index + 1) % len(self.reactors)
                        self.reactor.touch()
                        self.play(self.snd_click)
                    continue
                # Подпитка теплоносителем — Z
                if self.state == PLAYING and event.key == pygame.K_z:
                    self.reactor.refill_coolant()
                    self.reactor.touch()
                    self.flash = 0.4
                    continue
                # Аварийная защита — E
                if self.state == PLAYING and event.key == pygame.K_e:
                    if self.reactor.scram():
                        self.reactor.touch()
                        self.play(self.snd_click)
                    continue
                # Подключение генератора к энергосистеме — B
                if self.state == PLAYING and event.key == pygame.K_b:
                    if self.reactor.toggle_grid():
                        self.reactor.touch()
                        self.play(self.snd_click)
                    continue

            if self.state == PLAYING and event.type == pygame.MOUSEBUTTONDOWN \
                    and event.button == 1:
                if self._handle_playing_click(event.pos):
                    continue

            if self.state in (MENU, SETTINGS, PAUSED, HELP, GAME_OVER, WON,
                              REACTOR_SELECT, MOD, SAVE, LOAD):
                if self.state == PAUSED:
                    self.pause_menu.handle_event(event)
                elif self.state == SETTINGS:
                    self.settings_menu.handle_event(event)
                elif self.state == HELP:
                    self.help_menu.handle_event(event)
                elif self.state == GAME_OVER:
                    self.gameover_menu.handle_event(event)
                elif self.state == WON:
                    self.victory_menu.handle_event(event)
                elif self.state == REACTOR_SELECT:
                    self.reactor_menu.handle_event(event)
                elif self.state == MOD:
                    self._mod_call("handle_event", event)
                elif self.state == SAVE:
                    self.save_menu.handle_event(event)
                elif self.state == LOAD:
                    self.load_menu.handle_event(event)
                else:
                    self.main_menu.handle_event(event)

    def _mod_call(self, method, *args):
        """Безопасный вызов метода модового экрана: ошибки мода не роняют игру."""
        if self.mod_screen is None:
            return None
        func = getattr(self.mod_screen, method, None)
        if not callable(func):
            return None
        try:
            return func(*args)
        except Exception as exc:
            print(f"[RBMK] Модовый экран '{self.mod_screen_id}': "
                  f"ошибка {method}: {exc}")
            return None

    # ------------------------------------------------------------------
    # Мышь в игре
    # ------------------------------------------------------------------
    def _handle_playing_click(self, pos):
        """Клик по вкладке блока, панели или району города."""
        for index in range(len(self.reactors)):
            if self._tab_rect(index).collidepoint(pos):
                self.active_index = index
                self.reactor.touch()
                self.play(self.snd_click)
                return True

        if self._breaker_rect().collidepoint(pos):
            if self.reactor.toggle_grid():
                self.reactor.touch()
                self.play(self.snd_click)
            return True

        if self._scram_rect().collidepoint(pos):
            if self.reactor.scram():
                self.reactor.touch()
                self.play(self.snd_click)
            return True

        for index in range(len(self.city.districts)):
            if self._city_tile_rect(index).collidepoint(pos):
                if self.city.toggle(index):
                    self.play(self.snd_click)
                return True
        return False

    def update(self, dt):
        pos = self.mouse_pos

        if self.state in (MENU, SETTINGS, PAUSED, HELP, GAME_OVER, WON,
                          REACTOR_SELECT, MOD, SAVE, LOAD):
            if self.state == MENU:
                self.main_menu.update(pos)
            elif self.state == SETTINGS:
                self.settings_menu.update(pos)
            elif self.state == PAUSED:
                self.pause_menu.update(pos)
            elif self.state == HELP:
                self.help_menu.update(pos)
            elif self.state == GAME_OVER:
                self.gameover_menu.update(pos)
            elif self.state == WON:
                self.victory_menu.update(pos)
            elif self.state == MOD:
                self._mod_call("update", dt, pos)
            elif self.state == SAVE:
                self.save_menu.update(pos)
            elif self.state == LOAD:
                self.load_menu.update(pos)
            else:
                self.reactor_menu.update(pos)
            return

        if self.state == EXPLODING:
            self.explosion_time += dt
            if self.explosion_time > 2.5:
                self._finish_game()
            return

        if self.state != PLAYING:
            return

        # --- Ввод (удерживаемые клавиши) ---
        keys = pygame.key.get_pressed()
        acted = False
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            before = self.reactor.rods
            self.reactor.insert_rods(dt)
            acted = abs(self.reactor.rods - before) > 1e-6
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            before = self.reactor.rods
            self.reactor.withdraw_rods(dt)
            acted = acted or abs(self.reactor.rods - before) > 1e-6
        if keys[pygame.K_a]:
            self.reactor.set_pump_speed(self.reactor.pump_speed - 30 * dt)
            acted = True
        if keys[pygame.K_d]:
            self.reactor.set_pump_speed(self.reactor.pump_speed + 30 * dt)
            acted = True
        if acted:
            self.reactor.touch()

        # --- Физика всех блоков ---
        for reactor in self.reactors:
            reactor.update(dt)

        # --- Энергосистема города ---
        self.city.update(dt, self.reactors)

        if self.instruction_timer > 0:
            self.instruction_timer -= dt

        # --- Аварийная сигнализация ---
        has_warnings = any(r.warnings for r in self.reactors) or bool(self.city.warnings)
        if has_warnings:
            self.alarm_phase += dt
            if self.alarm_phase > 1.0:
                self.alarm_phase = 0.0
                self.play(self.snd_alarm)
        else:
            self.alarm_phase = 0.0

        if self.flash > 0:
            self.flash -= dt * 2

        # --- Конец игры: авария любого блока ---
        for reactor in self.reactors:
            if reactor.explosion:
                self.death_reason = (
                    f"БЛОК Р-{reactor.block_id}: "
                    + ("РАСПЛАВЛЕНИЕ АКТИВНОЙ ЗОНЫ"
                       if reactor.meltdown else "ПАРОВОЙ ВЗРЫВ И РАЗРУШЕНИЕ РЕАКТОРА"))
                self.state = EXPLODING
                self.explosion_time = 0.0
                self.flash = 1.0
                self.play(self.snd_explosion)
                break

        # --- Победа: все районы города запитаны и удержаны ---
        if self.state == PLAYING and self.city.win and not self.won:
            self.won = True
            self._collect_stats()
            self._award_credits()
            if self.final_stats["score"] > self.settings.get("best_score", 0):
                self.settings["best_score"] = self.final_stats["score"]
            menus.save_settings(self.settings)
            self.victory_menu.build()
            self.state = WON
            self.play(self.snd_win)

    def _collect_stats(self):
        """Собрать итоговую статистику смены."""
        self.final_stats = {
            "time": max((r.survival_time for r in self.reactors), default=0.0),
            "score": int(sum(r.score for r in self.reactors) + self.city.score),
            "energy": sum(r.energy_output for r in self.reactors),
            "districts": self.city.powered_count(),
            "reactors": len(self.reactors),
            "win": self.won,
            "credits_earned": self.final_stats.get("credits_earned", 0),
        }
        return self.final_stats

    def _award_credits(self):
        """Начислить кредиты за смену (один раз за смену)."""
        if self.credits_awarded:
            return 0
        stats = self._collect_stats()
        earned = int(stats["score"] * config.CREDITS_PER_SCORE)
        if self.won:
            earned += config.WIN_CREDITS_BONUS
        self.settings["credits"] = self.settings.get("credits", 0) + earned
        self.final_stats["credits_earned"] = earned
        self.credits_awarded = True
        menus.save_settings(self.settings)
        return earned

    def _finish_game(self):
        st = self._collect_stats()
        self._award_credits()
        if st["score"] > self.settings.get("best_score", 0):
            self.settings["best_score"] = st["score"]
            menus.save_settings(self.settings)
        self.gameover_menu.build()
        self.state = GAME_OVER

    # ------------------------------------------------------------------
    # Отрисовка
    # ------------------------------------------------------------------
    def draw(self):
        if self.state == MENU:
            self.main_menu.draw(self.screen, self.fonts)
        elif self.state == SETTINGS:
            self.settings_menu.draw(self.screen, self.fonts)
        elif self.state == HELP:
            self.help_menu.draw(self.screen, self.fonts)
        elif self.state == GAME_OVER:
            self.gameover_menu.draw(self.screen, self.fonts)
        elif self.state == WON:
            self.victory_menu.draw(self.screen, self.fonts)
        elif self.state == REACTOR_SELECT:
            self.reactor_menu.draw(self.screen, self.fonts)
        elif self.state == SAVE:
            self.save_menu.draw(self.screen, self.fonts)
        elif self.state == LOAD:
            self.load_menu.draw(self.screen, self.fonts)
        elif self.state == MOD:
            if self.mod_screen is None:
                self.main_menu.draw(self.screen, self.fonts)
            else:
                self._mod_call("draw", self.screen, self.fonts)
        else:
            self.draw_scene()
            if self.state == PAUSED:
                self.pause_menu.draw(self.screen, self.fonts)
            elif self.state == EXPLODING:
                self.draw_explosion()

    # --- Геометрия интерфейса ---
    def _tab_rect(self, index):
        return pygame.Rect(30 + index * 134, 58, 128, 42)

    def _city_tile_rect(self, index):
        col = index % 2
        row = index // 2
        return pygame.Rect(730 + col * 212, 186 + row * 110, 200, 104)

    def _breaker_rect(self):
        return pygame.Rect(440, 104 + 636 - 160, 240, 40)

    def _scram_rect(self):
        return pygame.Rect(440, 104 + 636 - 112, 240, 40)

    def draw_scene(self):
        self.screen.fill(config.DARK_BLUE)
        pygame.draw.rect(self.screen, (15, 15, 25), (0, 0, config.SCREEN_WIDTH, 56))
        self.draw_header()
        self.draw_reactor_tabs()
        self.draw_core(30, 104, 380, 420)
        self.draw_rod_bank(30, 534, 380, 206)
        self.draw_panel(420, 104, 280, 636)
        self.draw_city(710, 104, 460, 636)
        self.draw_footer()

        if any(r.warnings for r in self.reactors) or self.city.warnings:
            self.draw_warning_banner()
        if self.instruction_timer > 0 and self.state == PLAYING:
            self.draw_instruction()
        if self.state == EXPLODING:
            self.draw_explosion()

    # --- Шапка ---
    def draw_header(self):
        f = self.fonts
        st = self.reactor.get_status()
        score = int(sum(r.score for r in self.reactors) + self.city.score)
        energy = sum(r.energy_output for r in self.reactors)
        freq_col = config.LIGHT_GREEN
        if abs(self.city.frequency - config.GRID_NOMINAL_FREQ) > 0.5:
            freq_col = config.ORANGE
        if self.city.frequency < config.GRID_MIN_FREQ:
            freq_col = config.RED
        parts = [
            (f"СМЕНА: {st['survival_time']:.0f} с", config.WHITE),
            (f"ОЧКИ: {score}", config.CYAN),
            (f"ЭНЕРГИЯ: {energy:.0f} МВт·ч", config.LIGHT_GREEN),
            (f"СЕТЬ: {self.city.frequency:.1f} Гц", freq_col),
        ]
        x = 20
        for text, color in parts:
            self.screen.blit(f["body"].render(text, True, color), (x, 15))
            x += 280
        rec = f["small"].render(f"РЕКОРД: {self.settings.get('best_score', 0)}", True, config.YELLOW)
        self.screen.blit(rec, rec.get_rect(topright=(config.SCREEN_WIDTH - 20, 20)))

    # --- Вкладки энергоблоков ---
    def draw_reactor_tabs(self):
        f = self.fonts
        for index, reactor in enumerate(self.reactors):
            rect = self._tab_rect(index)
            active = index == self.active_index
            if reactor.explosion:
                color = (90, 20, 20)
            elif reactor.attention <= 0:
                color = (110, 40, 30)
            elif active:
                color = (35, 70, 140)
            else:
                color = (30, 30, 45)
            pygame.draw.rect(self.screen, color, rect, border_radius=6)
            border = config.WHITE if active else config.GRAY
            if reactor.attention <= 0:
                border = config.RED
            pygame.draw.rect(self.screen, border, rect, 2, border_radius=6)
            text = f"Р-{reactor.block_id}  {reactor.power:.0f}%"
            self.screen.blit(f["small"].render(text, True, config.WHITE),
                             (rect.x + 8, rect.y + 4))
            self.screen.blit(f["tiny"].render(reactor.type_name, True, config.LIGHT_GRAY),
                             (rect.x + 8, rect.y + 24))
            # Индикатор связи с сетью
            dot_col = config.LIGHT_GREEN if reactor.grid_connected else config.GRAY
            pygame.draw.circle(self.screen, dot_col, (rect.right - 10, rect.y + 12), 4)
            # Полоса внимания оператора
            att_w = int((rect.width - 16) * reactor.attention / 100.0)
            pygame.draw.rect(self.screen, (20, 20, 25),
                             (rect.x + 8, rect.bottom - 6, rect.width - 16, 3))
            if att_w > 0:
                att_col = config.RED if reactor.attention < 30 else config.LIGHT_GREEN
                pygame.draw.rect(self.screen, att_col,
                                 (rect.x + 8, rect.bottom - 6, att_w, 3))
        info = f["small"].render(
            f"БЛОКОВ: {len(self.reactors)}/{config.MAX_REACTORS}   "
            f"1-4 / TAB — выбор блока   B — связь с сетью",
            True, config.LIGHT_GRAY)
        self.screen.blit(info, (30 + config.MAX_REACTORS * 134 + 20, 69))

    # --- Активная зона (вид сверху) ---
    def draw_core(self, x, y, w, h):
        f = self.fonts
        pygame.draw.rect(self.screen, config.DARK_GRAY, (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, config.LIGHT_GRAY, (x, y, w, h), 2, border_radius=10)
        title = f["small"].render(
            f"АКТИВНАЯ ЗОНА · Р-{self.reactor.block_id} · {self.reactor.type_name}",
            True, config.WHITE)
        self.screen.blit(title, (x + 12, y + 8))

        cx, cy = x + w // 2, y + h // 2 + 15
        radius = min(w, h) // 2 - 40
        t = self.reactor.temperature
        heat = max(0.0, min(1.0, (t - 100) / (config.MAX_TEMPERATURE - 100)))

        # Биологическая защита
        pygame.draw.circle(self.screen, (60, 60, 70), (cx, cy), radius + 22)
        pygame.draw.circle(self.screen, (25, 25, 35), (cx, cy), radius + 18)

        # Графитовая кладка + каналы
        step = 26
        for gx in range(-radius, radius + 1, step):
            for gy in range(-radius, radius + 1, step):
                if gx * gx + gy * gy > radius * radius:
                    continue
                px, py = cx + gx, cy + gy
                rod = ((gx // step + gy // step) % 3 == 0)
                base = (90, 70, 50) if not rod else (70, 70, 90)
                glow = int(heat * 120)
                col = (min(255, base[0] + glow), max(0, base[1] - glow // 3), max(0, base[2] - glow // 2))
                pygame.draw.rect(self.screen, col, (px - 10, py - 10, 20, 20))
                pygame.draw.circle(self.screen, (200, 200 - int(heat * 150), 60), (px, py), 4)

        # Индикатор мощности в центре
        pr = 12 + int(self.reactor.power * 0.35)
        pygame.draw.circle(self.screen, (255, int(200 - heat * 180), 40), (cx, cy), pr)
        pygame.draw.circle(self.screen, config.WHITE, (cx, cy), pr, 2)

        # Подписи
        info = f["small"].render(
            f"T = {t:.0f} °C   N = {self.reactor.power:.0f} %   "
            f"Q = {self.reactor.thermal_mw:.0f} МВт", True,
            config.RED if t > config.SAFE_TEMPERATURE else config.CYAN)
        self.screen.blit(info, (x + 12, y + h - 28))

    # --- Банк стержней (вид сбоку) ---
    def draw_rod_bank(self, x, y, w, h):
        f = self.fonts
        pygame.draw.rect(self.screen, config.DARK_GRAY, (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, config.LIGHT_GRAY, (x, y, w, h), 2, border_radius=10)
        title = f["small"].render(
            f"СТЕРЖНИ СУЗ · Р-{self.reactor.block_id}", True, config.WHITE)
        self.screen.blit(title, (x + 12, y + 8))

        zone = pygame.Rect(x + 20, y + 36, w - 40, h - 100)
        pygame.draw.rect(self.screen, (30, 30, 45), zone)
        pygame.draw.rect(self.screen, config.GRAY, zone, 1)

        pct = self.reactor.rods / config.MAX_CONTROL_RODS
        depth = int(zone.height * pct)
        cols = 10
        rows = 6
        gap = 4
        cw = (zone.width - gap * (cols + 1)) / cols
        ch = (zone.height - gap * (rows + 1)) / rows
        for i in range(cols):
            for j in range(rows):
                rx = zone.x + gap + i * (cw + gap)
                ry = zone.y + gap + j * (ch + gap)
                # глубина insertion по рядам
                inserted = depth > (ry - zone.y)
                col = (150, 150, 170) if inserted else (60, 90, 60)
                pygame.draw.rect(self.screen, col, (rx, ry, cw, ch))
        # линия текущей глубины
        pygame.draw.line(self.screen, config.YELLOW, (zone.x, zone.y + depth),
                         (zone.right, zone.y + depth), 2)

        val = f["body"].render(f"ВСТАВЛЕНО: {pct*100:.0f}%", True, config.WHITE)
        self.screen.blit(val, (x + 20, y + h - 54))
        tip = f["small"].render("W/↑ — вставить  S/↓ — извлечь", True, config.LIGHT_GRAY)
        self.screen.blit(tip, (x + 12, y + h - 26))

    # --- Приборная панель ---
    def draw_panel(self, x, y, w, h):
        f = self.fonts
        pygame.draw.rect(self.screen, config.DARK_GRAY, (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, config.LIGHT_GRAY, (x, y, w, h), 2, border_radius=10)
        title = f["small"].render(
            f"ПАНЕЛЬ ОПЕРАТОРА · Р-{self.reactor.block_id}", True, config.WHITE)
        self.screen.blit(title, (x + 12, y + 8))
        self.screen.blit(
            f["tiny"].render(self.reactor.type_name, True, config.CYAN),
            (x + 12, y + 26))

        att_col = config.RED if self.reactor.attention < 30 else config.LIGHT_GREEN
        bars = [
            ("ТЕМПЕРАТУРА", self.reactor.temperature, config.MAX_TEMPERATURE,
             config.RED, f"{self.reactor.temperature:.0f} °C", True),
            ("МОЩНОСТЬ", self.reactor.power, config.MAX_POWER,
             config.ORANGE, f"{self.reactor.power:.0f} %", True),
            ("ТЕПЛОНОСИТЕЛЬ", self.reactor.coolant, config.MAX_COOLANT,
             config.CYAN, f"{self.reactor.coolant:.0f} %", False),
            ("НАСОСЫ", self.reactor.pump_speed, 100,
             config.BLUE, f"{self.reactor.pump_speed:.0f} %", False),
            ("ДАВЛЕНИЕ", self.reactor.pressure, 20,
             config.YELLOW, f"{self.reactor.pressure:.1f} МПа", True),
            ("ГЕНЕРАТОР", self.reactor.turbine_output, 1000,
             config.LIGHT_GREEN, f"{self.reactor.turbine_output:.0f} МВт", False),
            ("ВНИМАНИЕ", self.reactor.attention, 100,
             att_col, f"{self.reactor.attention:.0f} %", False),
        ]
        by = y + 45
        for label, value, vmax, color, text, danger_high in bars:
            self._draw_bar(x + 20, by, w - 40, 24, label, value, vmax, color,
                           text, danger_high)
            by += 60

        # Кнопка подключения к энергосистеме
        grid_on = self.reactor.grid_connected
        if self.reactor.turbine_tripped:
            grid_txt = "ТУРБИНА ОСТАНОВЛЕНА"
            grid_col = config.GRAY
        else:
            grid_txt = "СЕТЬ: ВКЛ (B)" if grid_on else "СЕТЬ: ВЫКЛ (B)"
            grid_col = (30, 110, 50) if grid_on else (70, 70, 80)
        grid_btn = self._breaker_rect()
        pygame.draw.rect(self.screen, grid_col, grid_btn, border_radius=6)
        pygame.draw.rect(self.screen, config.WHITE, grid_btn, 2, border_radius=6)
        grid_label = f["small"].render(grid_txt, True, config.WHITE)
        self.screen.blit(grid_label, grid_label.get_rect(center=grid_btn.center))

        # Кнопка АЗ-5
        scram_txt = "АЗ-5 ГОТОВА (E)" if not self.reactor.scram_active else \
            f"АЗ-5 ПЕРЕЗАРЯДКА {self.reactor.scram_cooldown:.0f} с"
        col = config.RED if not self.reactor.scram_active else config.GRAY
        btn = self._scram_rect()
        pygame.draw.rect(self.screen, col, btn, border_radius=6)
        pygame.draw.rect(self.screen, config.WHITE, btn, 2, border_radius=6)
        txt = f["small"].render(scram_txt, True, config.WHITE)
        self.screen.blit(txt, txt.get_rect(center=btn.center))

        sub = f["small"].render("Z — подпитка   E — АЗ-5", True, config.LIGHT_GRAY)
        self.screen.blit(sub, (x + 20, y + h - 62))
        sub2 = f["small"].render("ЛКМ по району — фидер города", True, config.LIGHT_GRAY)
        self.screen.blit(sub2, (x + 20, y + h - 38))

    def _draw_bar(self, x, y, w, h, label, value, vmax, color, text,
                  danger_high=False):
        f = self.fonts
        self.screen.blit(f["small"].render(label, True, config.LIGHT_GRAY), (x, y - 2))
        pygame.draw.rect(self.screen, (25, 25, 35), (x, y + 18, w, h), border_radius=4)
        frac = max(0.0, min(1.0, value / vmax)) if vmax else 0
        fill_col = config.RED if (danger_high and frac >= 0.85) else color
        pygame.draw.rect(self.screen, fill_col, (x, y + 18, int(w * frac), h), border_radius=4)
        pygame.draw.rect(self.screen, config.LIGHT_GRAY, (x, y + 18, w, h), 1, border_radius=4)
        t = f["small"].render(text, True, config.WHITE)
        self.screen.blit(t, (x + w - t.get_width() - 6, y + 20))

    # --- Городская энергосистема ---
    def draw_city(self, x, y, w, h):
        f = self.fonts
        city = self.city
        pygame.draw.rect(self.screen, config.DARK_GRAY, (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, config.LIGHT_GRAY, (x, y, w, h), 2, border_radius=10)
        title = f["small"].render("ГОРОДСКАЯ ЭНЕРГОСИСТЕМА", True, config.WHITE)
        self.screen.blit(title, (x + 12, y + 6))

        # Частота сети
        if city.frequency < config.GRID_MIN_FREQ:
            freq_col = config.RED
        elif abs(city.frequency - config.GRID_NOMINAL_FREQ) > 0.5:
            freq_col = config.ORANGE
        else:
            freq_col = config.LIGHT_GREEN
        freq = f["heading"].render(f"{city.frequency:.1f} Гц", True, freq_col)
        self.screen.blit(freq, (x + 12, y + 26))
        balance = f["small"].render(
            f"ГЕНЕРАЦИЯ {city.supply:.0f} / НАГРУЗКА {city.demand:.0f} МВт",
            True, config.LIGHT_GRAY)
        self.screen.blit(balance, (x + 12, y + 64))

        # Плитки районов
        for index, district in enumerate(city.districts):
            rect = self._city_tile_rect(index)
            if not district.online:
                bg, border = (28, 28, 42), config.GRAY
            elif district.powered:
                bg, border = (18, 70, 38), config.LIGHT_GREEN
            else:
                bg, border = (75, 25, 25), config.RED
            pygame.draw.rect(self.screen, bg, rect, border_radius=8)
            pygame.draw.rect(self.screen, border, rect, 2, border_radius=8)

            name = f["small"].render(district.name, True, config.WHITE)
            self.screen.blit(name, (rect.x + 8, rect.y + 7))
            prio = f["small"].render(f"P{district.priority}", True, config.GRAY)
            self.screen.blit(prio, (rect.right - prio.get_width() - 8, rect.y + 7))
            load = f["small"].render(f"{district.demand} МВт", True, config.LIGHT_GRAY)
            self.screen.blit(load, (rect.x + 8, rect.y + 30))

            if district.powered:
                status, col = "ЗАПИТАН", config.LIGHT_GREEN
            elif district.online:
                status, col = "ОБЕСТОЧЕН", config.RED
            else:
                status, col = "ФИДЕР ОТКЛ.", config.GRAY
            self.screen.blit(f["body"].render(status, True, col),
                             (rect.x + 8, rect.y + 52))
            if district.powered:
                volt = f["small"].render(f"{district.voltage:.0f} кВ", True, config.CYAN)
                self.screen.blit(volt, (rect.x + 8, rect.y + 82))

        # Итог и удержание
        total = len(city.districts)
        powered = city.powered_count()
        summary = f["body"].render(f"ЗАПИТАНО: {powered} / {total}", True,
                                   config.LIGHT_GREEN if powered == total else config.WHITE)
        self.screen.blit(summary, (x + 20, y + h - 110))

        if city.win:
            hold_txt = "ЦЕЛЬ ВЫПОЛНЕНА"
            hold_col = config.LIGHT_GREEN
            frac = 1.0
        elif city.blackout_timer > 0:
            hold_txt = f"ЗАЩИТА СЕТИ: {city.blackout_timer:.0f} с"
            hold_col = config.RED
            frac = 0.0
        else:
            hold_txt = f"УДЕРЖАНИЕ: {city.hold_timer:.0f} / {city.hold_time:.0f} с"
            hold_col = config.YELLOW
            frac = min(1.0, city.hold_timer / max(1.0, city.hold_time))
        bar = pygame.Rect(x + 20, y + h - 50, w - 40, 16)
        pygame.draw.rect(self.screen, (25, 25, 35), bar, border_radius=4)
        if frac > 0:
            pygame.draw.rect(self.screen, hold_col,
                             (bar.x, bar.y, int(bar.width * frac), bar.height),
                             border_radius=4)
        pygame.draw.rect(self.screen, config.LIGHT_GRAY, bar, 1, border_radius=4)
        txt = f["small"].render(hold_txt, True, config.WHITE)
        self.screen.blit(txt, (bar.x, bar.y - 22))
        hint = f["small"].render("ЛКМ по району — включить/отключить фидер", True,
                                 config.LIGHT_GRAY)
        self.screen.blit(hint, (x + 20, y + h - 28))

    # --- Нижняя строка подсказок ---
    def draw_footer(self):
        f = self.fonts
        pygame.draw.rect(self.screen, (15, 15, 25),
                         (0, config.SCREEN_HEIGHT - 40, config.SCREEN_WIDTH, 40))
        hints = ("1-4 — блок   W/S — стержни   A/D — насосы   Z — подпитка   "
                 "E — АЗ-5   B — сеть   ЛКМ — район   ESC — пауза")
        self.screen.blit(f["small"].render(hints, True, config.LIGHT_GRAY),
                         (20, config.SCREEN_HEIGHT - 30))

    # --- Предупреждения ---
    def draw_warning_banner(self):
        f = self.fonts
        msgs = []
        for reactor in self.reactors:
            for warning in reactor.warnings:
                msgs.append(f"Р-{reactor.block_id}: {warning}")
        msgs.extend(self.city.warnings)
        if not msgs:
            return

        def severity(msg):
            if any(word in msg for word in ("АВАРИЯ", "КРИТИЧЕСК", "НЕ СЛЕДИТ")):
                return 0
            if any(word in msg for word in ("ДЕФИЦИТ", "ЧАСТОТА", "ТУРБИНА",
                                            "ПЕРЕГРУЗКА")):
                return 1
            return 2

        msgs.sort(key=severity)
        text = msgs[0]
        if len(msgs) > 1:
            text += f"   (+{len(msgs) - 1})"
        blink = int(self.reactor.survival_time * 2) % 2 == 0
        if not blink and severity(msgs[0]) > 0:
            return
        txt = f["body"].render(text, True, config.WHITE)
        bg = pygame.Rect(0, 100, config.SCREEN_WIDTH, 30)
        pygame.draw.rect(self.screen, (140, 0, 0), bg)
        self.screen.blit(txt, txt.get_rect(center=bg.center))

    # --- Инструкция ---
    def draw_instruction(self):
        f = self.fonts
        alpha = max(0, min(1, self.instruction_timer))
        overlay = pygame.Surface((640, 300), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, int(210 * alpha)))
        rect = overlay.get_rect(center=(config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2))
        self.screen.blit(overlay, rect)
        lines = [
            "ИНСТРУКЦИЯ ОПЕРАТОРА ЭНЕРГОБЛОКОВ",
            "1. Держи мощность 50-80%, температуру ниже 600 °C.",
            "2. Стержни: W — вставить, S — извлечь. Насосы: A/D.",
            "3. 1-4 или TAB — переключение между блоками.",
            "4. B — подключить генератор блока к энергосистеме.",
            f"5. Город: {len(self.city.districts)} районов, "
            f"{self.city.total_demand} МВт. ЛКМ — фидер.",
            f"6. Запитай все районы и удержи {self.city.hold_time:.0f} с.",
            "7. Без оператора блок уходит в разгон. F1 — повтор.",
        ]
        y = rect.y + 18
        for i, line in enumerate(lines):
            color = config.YELLOW if i == 0 else (
                config.ORANGE if i >= 6 else config.WHITE)
            self.screen.blit(f["small" if i else "body"].render(line, True, color),
                             (rect.x + 20, y))
            y += 34

    # --- Взрыв ---
    def draw_explosion(self):
        t = self.explosion_time
        cx, cy = self.explosion_center
        self.screen.fill((0, 0, 0))
        if t < 0.25:
            self.screen.fill((255, 255, 255))
            return
        # огненный шар
        max_r = 500
        r = int(max_r * min(1.0, t / 1.2))
        for i in range(8, 0, -1):
            rr = int(r * i / 8)
            shade = (255, int(220 - i * 25), 0)
            pygame.draw.circle(self.screen, shade, (cx, cy), rr)
        # гриб
        if t > 0.6:
            stem_h = int((t - 0.6) * 400)
            pygame.draw.rect(self.screen, (120, 60, 20), (cx - 60, cy - stem_h, 120, stem_h))
            pygame.draw.circle(self.screen, (150, 80, 30), (cx, cy - stem_h), 120)
        # обломки
        import random
        rnd = random.Random(7)
        for _ in range(40):
            ang = rnd.uniform(0, 2 * math.pi)
            dist = int(rnd.uniform(0.4, 1.0) * r * 2)
            px = cx + int(math.cos(ang) * dist)
            py = cy + int(math.sin(ang) * dist) - int(t * 80)
            pygame.draw.rect(self.screen, (200, 120, 40), (px, py, 6, 6))
        f = self.fonts
        if t > 1.2:
            txt = f["heading"].render("АВАРИЯ", True, config.WHITE)
            self.screen.blit(txt, txt.get_rect(center=(config.SCREEN_WIDTH // 2, 120)))
