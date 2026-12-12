"""
Меню игры: главное, пауза, настройки, конец игры.
Содержит также простые UI-элементы (кнопки, ползунки).
"""

import json
import os
import sys

import pygame

import config
import mods


def _settings_dir():
    """
    Каталог для сохранений: рядом с exe (Nuitka/PyInstaller) или с исходниками.
    Та же логика, что и в mods.base_dir(): в Nuitka onefile sys.frozen == False,
    а sys.executable ведёт во временную папку распаковки, поэтому ориентир —
    sys.argv[0] (путь к реальному exe).
    """
    return mods.base_dir()


SETTINGS_FILE = os.path.join(_settings_dir(), "settings.json")

DIFFICULTIES = ["IS-SO-EASY", "ЛЁГКАЯ", "НОРМАЛЬНАЯ", "СЛОЖНАЯ", "UNREAL", "CASCADE"]
# Параметры оператора для сложности (параметры города — в config.CITY_DIFFICULTY):
# ignore_timeout — секунд до потери внимания, heat_mult — множитель нагрева.
DIFFICULTY_PARAMS = {
    "IS-SO-EASY": {"ignore_timeout": 60, "heat_mult": 0.5},
    "ЛЁГКАЯ": {"ignore_timeout": 40, "heat_mult": 0.75},
    "НОРМАЛЬНАЯ": {"ignore_timeout": 25, "heat_mult": 1.0},
    "СЛОЖНАЯ": {"ignore_timeout": 15, "heat_mult": 1.35},
    "UNREAL": {"ignore_timeout": 10, "heat_mult": 1.8},
    "CASCADE": {"ignore_timeout": 7, "heat_mult": 2.5}
}


def default_settings():
    return {
        "fullscreen": False,
        "sound": True,
        "volume": 0.7,
        "difficulty": "НОРМАЛЬНАЯ",
        "show_help": True,
        "selected_reactors": [1, 2],
        "window_size": [config.SCREEN_WIDTH, config.SCREEN_HEIGHT],
        "credits": 0,
        "unlocked_types": [config.DEFAULT_REACTOR_TYPE],
        "block_types": {},
    }


def load_settings():
    """Загрузка настроек из файла (с подстановкой значений по умолчанию)."""
    data = default_settings()
    if os.path.exists(SETTINGS_FILE):
        try:
            # utf-8-sig: переносим BOM, если файл правили Блокнотом Windows,
            # иначе прогресс молча сбросился бы к значениям по умолчанию
            with open(SETTINGS_FILE, "r", encoding="utf-8-sig") as f:
                saved = json.load(f)
            # Подставляем значения из файла, если ключ есть в saved
            for key in saved:
                if key in data:
                    data[key] = saved[key]
        except (ValueError, OSError):
            pass
    return data


def save_settings(settings):
    """Сохранение настроек в файл."""
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


class Button:
    """Кнопка с текстом, поддерживает клик и выбор с клавиатуры."""

    def __init__(self, text, x, y, width, height, callback=None,
                 normal=config.DARK_GRAY, hover=config.BLUE):
        self.text = text
        self.rect = pygame.Rect(x, y, width, height)
        self.callback = callback
        self.hovered = False
        self.enabled = True
        self.normal = normal
        self.hover = hover

    def handle_event(self, event):
        if not self.enabled:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                if self.callback:
                    self.callback()
                return True
        return False

    def draw(self, surface, font, normal=None, hover=None):
        normal = self.normal if normal is None else normal
        hover = self.hover if hover is None else hover
        color = hover if (self.hovered and self.enabled) else normal
        pygame.draw.rect(surface, color, self.rect, border_radius=6)
        pygame.draw.rect(surface, config.LIGHT_GRAY, self.rect, 2, border_radius=6)
        txt = font.render(self.text, True, config.WHITE if self.enabled else config.GRAY)
        surface.blit(txt, txt.get_rect(center=self.rect.center))

    def update_hover(self, pos):
        self.hovered = self.rect.collidepoint(pos)


class Slider:
    """Ползунок для числовых настроек (0..1)."""

    def __init__(self, label, x, y, width, value, callback=None):
        self.label = label
        self.rect = pygame.Rect(x, y, width, 20)
        self.value = value
        self.callback = callback
        self.dragging = False

    @property
    def knob_x(self):
        return self.rect.x + int(self.value * self.rect.width)

    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.inflate(20, 20).collidepoint(event.pos):
                self.dragging = True
                self._set_from_pos(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging = False
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            self._set_from_pos(event.pos)

    def _set_from_pos(self, pos):
        rel = (pos[0] - self.rect.x) / max(1, self.rect.width)
        self.value = max(0.0, min(1.0, rel))
        if self.callback:
            self.callback(self.value)

    def draw(self, surface, font):
        pygame.draw.rect(surface, config.DARK_GRAY, self.rect, border_radius=8)
        fill = pygame.Rect(self.rect.x, self.rect.y, int(self.value * self.rect.width), self.rect.height)
        pygame.draw.rect(surface, config.GREEN, fill, border_radius=8)
        pygame.draw.rect(surface, config.LIGHT_GRAY, self.rect, 2, border_radius=8)
        pygame.draw.circle(surface, config.WHITE, (self.knob_x, self.rect.centery), 10)
        txt = font.render(f"{self.label}: {int(self.value * 100)}%", True, config.WHITE)
        surface.blit(txt, (self.rect.x, self.rect.y - 28))


class Menu:
    """Базовое меню."""

    def __init__(self, game):
        self.game = game
        self.buttons = []
        self.sliders = []

    def handle_event(self, event):
        for slider in self.sliders:
            slider.handle_event(event)
        for button in self.buttons:
            if button.handle_event(event):
                return True
        return False

    def update(self, pos):
        for button in self.buttons:
            button.update_hover(pos)

    def draw(self, surface, fonts):
        surface.fill(config.DARK_BLUE)
        for button in self.buttons:
            button.draw(surface, fonts["body"])
        for slider in self.sliders:
            slider.draw(surface, fonts["body"])

    def layout(self, texts, callback_factory, x, y_start=None):
        """Создать вертикальный список кнопок."""
        y = y_start if y_start is not None else config.MENU_BUTTON_Y_START
        self.buttons = []
        for text in texts:
            cb = callback_factory(text)
            self.buttons.append(Button(text, x, y, config.MENU_BUTTON_WIDTH,
                                       config.MENU_BUTTON_HEIGHT, cb))
            y += config.MENU_BUTTON_HEIGHT + config.MENU_BUTTON_MARGIN


class MainMenu(Menu):
    """Главное меню."""

    def build(self):
        x = config.SCREEN_WIDTH // 2 - config.MENU_BUTTON_WIDTH // 2
        self.sliders = []
        texts = ["НАЧАТЬ СМЕНУ", "НАСТРОЙКИ", "УПРАВЛЕНИЕ", "ВЫХОД"]
        callbacks = {
            "НАЧАТЬ СМЕНУ": self.game.open_reactor_select,
            "НАСТРОЙКИ": self.game.open_settings,
            "УПРАВЛЕНИЕ": self.game.open_help,
            "ВЫХОД": self.game.quit,
        }
        if self.game.has_saves():
            texts.insert(1, "ЗАГРУЗИТЬ СМЕНУ")
            callbacks["ЗАГРУЗИТЬ СМЕНУ"] = lambda: self.game.open_load_menu("menu")
        self.layout(texts, lambda t: callbacks[t], x, y_start=260)
        # Пункты меню из модов: открывают экраны mods.SCREENS
        y = 260 + len(self.buttons) * (config.MENU_BUTTON_HEIGHT
                                       + config.MENU_BUTTON_MARGIN)
        for text, screen_id in mods.MENU_ITEMS:
            if screen_id not in mods.SCREENS:
                continue
            self.buttons.append(Button(
                text, x, y, config.MENU_BUTTON_WIDTH, config.MENU_BUTTON_HEIGHT,
                lambda sid=screen_id: self.game.open_mod_screen(sid),
                normal=(85, 45, 120), hover=(120, 70, 160)))
            y += config.MENU_BUTTON_HEIGHT + config.MENU_BUTTON_MARGIN

    def draw(self, surface, fonts):
        surface.fill(config.DARK_BLUE)
        _draw_reactor_silhouette(surface)
        title = fonts["title"].render("РБМК", True, config.YELLOW)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 90)))
        sub = fonts["body"].render("Симулятор реакторного зала и городской сети",
                                   True, config.LIGHT_GRAY)
        surface.blit(sub, sub.get_rect(center=(config.SCREEN_WIDTH // 2, 160))
                     )
        goal = fonts["small"].render(
            "Цель смены: запитать все районы города от реакторов",
            True, config.ORANGE)
        surface.blit(goal, goal.get_rect(center=(config.SCREEN_WIDTH // 2, 188)))
        specs, total_demand, hold = config.city_profile(
            self.game.settings.get("difficulty", "НОРМАЛЬНАЯ"))
        city_info = fonts["small"].render(
            f"Районов: {len(specs)}  ·  Нагрузка: {total_demand} МВт  ·  "
            f"Удержание: {hold:.0f} с",
            True, config.LIGHT_GREEN)
        surface.blit(city_info, city_info.get_rect(center=(config.SCREEN_WIDTH // 2, 208)))
        best = self.game.settings.get("best_score", 0)
        if best:
            rec = fonts["small"].render(f"Лучший результат: {best}", True, config.CYAN)
            surface.blit(rec, rec.get_rect(center=(config.SCREEN_WIDTH // 2, 234)))
        credits = fonts["small"].render(
            f"Кредиты: {self.game.settings.get('credits', 0)}   ·   "
            f"реакторов в ангаре: {len(self.game.settings.get('unlocked_types', []))}"
            f"/{len(config.REACTOR_TYPES)}",
            True, config.LIGHT_GREEN)
        surface.blit(credits, credits.get_rect(center=(config.SCREEN_WIDTH // 2, 242)))
        for button in self.buttons:
            button.draw(surface, fonts["body"])
        if mods.LOADED:
            names = "  ·  ".join(m["name"] for m in mods.LOADED)
            line = fonts["tiny"].render(f"МОДЫ: {names}", True, (175, 140, 220))
            surface.blit(line, line.get_rect(
                center=(config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT - 16)))


class ReactorSelectMenu(Menu):
    """Выбор энергоблоков, их типов и ангар реакторов (с прокруткой)."""

    BLOCK_ROW_Y = 196
    BLOCK_ROW_STEP = 70
    SHOP_PANEL = pygame.Rect(620, 150, 540, 512)
    SHOP_ROW_Y = 190
    SHOP_ROW_STEP = 76
    SHOP_VIEW_TOP = 196   # верх видимой области списка ангара

    def __init__(self, game):
        super().__init__(game)
        self.scroll = 0.0  # прокрутка ангара в пикселях

    # --- Помощники прокрутки ангара ---
    def _shop_content_h(self):
        return len(config.REACTOR_TYPES) * self.SHOP_ROW_STEP

    def _shop_view_h(self):
        return self.SHOP_PANEL.bottom - self.SHOP_VIEW_TOP

    def _shop_max_scroll(self):
        return max(0.0, self._shop_content_h() - self._shop_view_h())

    def _clamp_scroll(self):
        self.scroll = max(0.0, min(self._shop_max_scroll(), self.scroll))

    def _scroll_rows(self, delta):
        new_scroll = self.scroll + delta * self.SHOP_ROW_STEP
        new_scroll = max(0.0, min(self._shop_max_scroll(), new_scroll))
        if abs(new_scroll - self.scroll) > 0.5:
            self.scroll = new_scroll
            self.build()

    def _row_y(self, index):
        """Экранная строка реактора с учётом прокрутки."""
        return self.SHOP_ROW_Y + index * self.SHOP_ROW_STEP - self.scroll

    def handle_event(self, event):
        # Колесо мыши над ангаром — листать список
        # (в обычном pygame у MOUSEWHEEL нет координат — берём курсор)
        if event.type == pygame.MOUSEWHEEL:
            pos = getattr(event, "pos", None) or self.game.mouse_pos
            if self.SHOP_PANEL.inflate(90, 0).collidepoint(pos):
                self._scroll_rows(-1 if event.y > 0 else 1)
                return True
        return super().handle_event(event)

    def build(self):
        self.sliders = []
        self.buttons = []
        self._clamp_scroll()
        selected = set(self.game.settings.get("selected_reactors", [1, 2]))
        block_types = self.game.settings.get("block_types", {})

        for block in range(1, config.MAX_REACTORS + 1):
            y = self.BLOCK_ROW_Y + (block - 1) * self.BLOCK_ROW_STEP
            enabled = block in selected
            self.buttons.append(Button(
                f"Р-{block}: {'ВКЛ' if enabled else 'ВЫКЛ'}",
                60, y, 140, 54,
                lambda b=block: self._toggle_block(b),
                normal=(30, 110, 50) if enabled else config.DARK_GRAY))

            type_id = block_types.get(str(block), config.DEFAULT_REACTOR_TYPE)
            info = config.REACTOR_TYPES.get(type_id,
                                            config.REACTOR_TYPES[config.DEFAULT_REACTOR_TYPE])
            self.buttons.append(Button(
                f"{info['name']}  >",
                210, y, 360, 54,
                lambda b=block: self._cycle_type(b)))

        # Кнопки покупки только для видимых строк ангара
        for index, (type_id, info) in enumerate(config.REACTOR_TYPES.items()):
            y = self._row_y(index)
            if y + 70 < self.SHOP_VIEW_TOP or y - 4 > self.SHOP_PANEL.bottom:
                continue
            owned = type_id in self.game.settings["unlocked_types"]
            price = int(info["price"])
            affordable = self.game.settings["credits"] >= price
            if owned:
                text, enabled = "КУПЛЕНО", False
            elif affordable:
                text, enabled = f"КУПИТЬ {price}", True
            else:
                text, enabled = f"{price} КР", False
            btn = Button(text, 1000, y + 8, 140, 40,
                         lambda t=type_id: self._buy(t))
            btn.enabled = enabled
            self.buttons.append(btn)

        # Кнопки прокрутки ангара справа от панели
        ax = self.SHOP_PANEL.right + 10
        up = Button("▲", ax, self.SHOP_PANEL.y, 44, 40,
                    lambda: self._scroll_rows(-1))
        up.enabled = self.scroll > 0.5
        down = Button("▼", ax, self.SHOP_PANEL.bottom - 40, 44, 40,
                      lambda: self._scroll_rows(1))
        down.enabled = self.scroll < self._shop_max_scroll() - 0.5
        self.buttons.append(up)
        self.buttons.append(down)

        self.buttons.append(Button("НАЧАТЬ СМЕНУ", 60, 552, 510, 54,
                                   self.game.start_game,
                                   normal=(30, 110, 50)))
        self.buttons.append(Button("НАЗАД", 60, 616, 510, 46,
                                   self.game.back_to_main))

    def _toggle_block(self, block):
        selected = set(self.game.settings.get("selected_reactors", [1]))
        if block in selected:
            if len(selected) <= 1:
                return
            selected.remove(block)
        else:
            selected.add(block)
        self.game.settings["selected_reactors"] = sorted(selected)
        save_settings(self.game.settings)
        self.build()

    def _cycle_type(self, block):
        unlocked = [tid for tid, _ in self.game.unlocked_types()]
        current = self.game.settings["block_types"].get(
            str(block), config.DEFAULT_REACTOR_TYPE)
        index = unlocked.index(current) if current in unlocked else 0
        next_type = unlocked[(index + 1) % len(unlocked)]
        if self.game.set_block_type(block, next_type):
            self.game.play(self.game.snd_click)
        self.build()

    def _buy(self, type_id):
        if self.game.buy_type(type_id):
            self.game.play(self.game.snd_click)
        self.build()

    def draw(self, surface, fonts):
        surface.fill(config.DARK_BLUE)
        title = fonts["heading"].render("СМЕНА И АНГАР", True, config.YELLOW)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 42)))

        credits = fonts["body"].render(
            f"КРЕДИТЫ: {self.game.settings.get('credits', 0)}", True, config.CYAN)
        surface.blit(credits, credits.get_rect(center=(config.SCREEN_WIDTH // 2, 88)))
        specs, total_demand, hold = config.city_profile(
            self.game.settings.get("difficulty", "НОРМАЛЬНАЯ"))
        note = fonts["small"].render(
            f"Городу нужно {total_demand} МВт. "
            f"Базовый реактор — РБМК-1000, остальные покупаются за кредиты.",
            True, config.LIGHT_GRAY)
        surface.blit(note, note.get_rect(center=(config.SCREEN_WIDTH // 2, 122)))
        note2 = fonts["small"].render(
            f"Районов: {len(specs)}  ·  Удержание: {hold:.0f} с",
            True, config.LIGHT_GREEN)
        surface.blit(note2, note2.get_rect(center=(config.SCREEN_WIDTH // 2, 142)))

        # Панель энергоблоков
        left_panel = pygame.Rect(40, 150, 550, 480)
        pygame.draw.rect(surface, (18, 24, 44), left_panel, border_radius=10)
        pygame.draw.rect(surface, config.GRAY, left_panel, 2, border_radius=10)
        surface.blit(fonts["small"].render("ЭНЕРГОБЛОКИ", True, config.WHITE),
                     (60, 162))
        surface.blit(fonts["tiny"].render(
            "Клик по типу — сменить реактор", True, config.LIGHT_GRAY),
            (60, 184))

        # Панель ангара
        shop_panel = self.SHOP_PANEL
        pygame.draw.rect(surface, (18, 24, 44), shop_panel, border_radius=10)
        pygame.draw.rect(surface, config.GRAY, shop_panel, 2, border_radius=10)
        surface.blit(fonts["small"].render("АНГАР РЕАКТОРОВ", True, config.WHITE),
                     (640, 162))
        surface.blit(fonts["tiny"].render(
            "Покупка разблокирует тип навсегда", True, config.LIGHT_GRAY),
            (640, 184))

        # Строки магазина (видимая область, обрезаем по панели)
        old_clip = surface.get_clip()
        surface.set_clip(shop_panel)
        total = len(config.REACTOR_TYPES)
        first_visible = last_visible = None
        for index, (type_id, info) in enumerate(config.REACTOR_TYPES.items()):
            y = self._row_y(index)
            if y + 70 < self.SHOP_VIEW_TOP or y - 4 > shop_panel.bottom:
                continue
            if first_visible is None:
                first_visible = index
            last_visible = index
            owned = type_id in self.game.settings["unlocked_types"]
            row = pygame.Rect(632, y - 4, 516, 70)
            pygame.draw.rect(surface, (26, 34, 58) if owned else (22, 26, 40),
                             row, border_radius=6)
            name_col = config.LIGHT_GREEN if owned else config.WHITE
            surface.blit(fonts["body"].render(info["name"], True, name_col),
                         (644, y))
            electric = info["thermal_power"] * info["efficiency"]
            void = info["void_strength"]
            if void > 0:
                void_text = f"пар +{void:.2f}"
            elif void < 0:
                void_text = f"пар {void:.2f}"
            else:
                void_text = "пар 0"
            stats = (f"{info['thermal_power']:.0f} МВт тепл. · "
                     f"{electric:.0f} МВт в сеть · КПД {info['efficiency'] * 100:.0f}% · "
                     f"{void_text}")
            surface.blit(fonts["tiny"].render(stats, True, config.LIGHT_GRAY),
                         (644, y + 28))
            surface.blit(fonts["tiny"].render(info["desc"], True, config.GRAY),
                         (644, y + 46))
        surface.set_clip(old_clip)

        # Полоса прокрутки ангара
        max_scroll = self._shop_max_scroll()
        if max_scroll > 0:
            track = pygame.Rect(shop_panel.right + 60, self.SHOP_VIEW_TOP, 10,
                                shop_panel.bottom - self.SHOP_VIEW_TOP)
            pygame.draw.rect(surface, (30, 34, 52), track, border_radius=5)
            view_h = track.height * self._shop_view_h() / self._shop_content_h()
            thumb_h = max(30, int(view_h))
            frac = self.scroll / max_scroll
            thumb_y = track.y + int((track.height - thumb_h) * frac)
            pygame.draw.rect(surface, config.CYAN,
                             (track.x, thumb_y, track.width, thumb_h),
                             border_radius=5)
            if first_visible is not None:
                counter = fonts["tiny"].render(
                    f"{first_visible + 1}..{last_visible + 1} / {total}",
                    True, config.LIGHT_GRAY)
                surface.blit(counter, counter.get_rect(
                    midtop=(track.centerx, shop_panel.bottom + 6)))

        for button in self.buttons:
            button.draw(surface, fonts["body"])

        hint = fonts["small"].render(
            f"Минимум один энергоблок. Кредиты за смену. "
            f"Город: {len(specs)} районов, {total_demand} МВт, "
            f"удержание {hold:.0f} с.",
            True, config.LIGHT_GRAY)
        surface.blit(hint, hint.get_rect(center=(config.SCREEN_WIDTH // 2, 700)))


class SettingsMenu(Menu):
    """Меню настроек."""

    def build(self):
        s = self.game.settings
        cx = config.SCREEN_WIDTH // 2
        left = cx - 200
        self.buttons = [
            Button("Полный экран: " + ("ВКЛ" if s["fullscreen"] else "ВЫКЛ"),
                   left, 220, 400, 50, self._toggle_fullscreen),
            Button("Звук: " + ("ВКЛ" if s["sound"] else "ВЫКЛ"),
                   left, 290, 400, 50, self._toggle_sound),
            Button("Сложность: " + s["difficulty"],
                   left, 430, 400, 50, self._cycle_difficulty),
            Button("СПРАВОК: ВКЛ" if s["show_help"] else "СПРАВОК: ВЫКЛ",
                   left, 500, 400, 50, self._toggle_help),
            Button("НАЗАД", cx - 150, 620, 300, 50, self.game.back_to_main),
        ]
        self.sliders = [Slider("Громкость", left + 20, 380, 360, s["volume"], self._set_volume)]

    def _refresh(self):
        self.build()
        save_settings(self.game.settings)

    def _toggle_fullscreen(self):
        self.game.settings["fullscreen"] = not self.game.settings["fullscreen"]
        self.game.apply_video_mode()
        self._refresh()

    def _toggle_sound(self):
        self.game.settings["sound"] = not self.game.settings["sound"]
        self.game.apply_sound()
        self._refresh()

    def _set_volume(self, value):
        self.game.settings["volume"] = round(value, 2)
        self.game.apply_sound()

    def _cycle_difficulty(self):
        cur = self.game.settings["difficulty"]
        idx = DIFFICULTIES.index(cur) if cur in DIFFICULTIES else 1
        self.game.settings["difficulty"] = DIFFICULTIES[(idx + 1) % len(DIFFICULTIES)]
        self._refresh()

    def _toggle_help(self):
        self.game.settings["show_help"] = not self.game.settings["show_help"]
        self._refresh()

    def draw(self, surface, fonts):
        surface.fill(config.DARK_BLUE)
        title = fonts["heading"].render("НАСТРОЙКИ", True, config.YELLOW)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 100)))
        for slider in self.sliders:
            slider.draw(surface, fonts["small"])
        for button in self.buttons:
            button.draw(surface, fonts["body"])
        # Профиль города текущей сложности
        specs, total_demand, hold = config.city_profile(
            self.game.settings.get("difficulty", "НОРМАЛЬНАЯ"))
        info = fonts["small"].render(
            f"Город на сложности {self.game.settings['difficulty']}: "
            f"{len(specs)} районов  ·  {total_demand} МВт  ·  "
            f"удержание {hold:.0f} с",
            True, config.LIGHT_GREEN)
        surface.blit(info, info.get_rect(center=(config.SCREEN_WIDTH // 2, 580)))
        hint = fonts["small"].render("Изменения сохраняются автоматически", True, config.LIGHT_GRAY)
        surface.blit(hint, hint.get_rect(center=(config.SCREEN_WIDTH // 2, 700)))


class PauseMenu(Menu):
    """Меню паузы (полупрозрачный оверлей)."""

    def build(self):
        cx = config.SCREEN_WIDTH // 2
        x = cx - config.MENU_BUTTON_WIDTH // 2
        self.sliders = []
        self.layout(
            ["ПРОДОЛЖИТЬ", "СОХРАНИТЬ", "ЗАГРУЗИТЬ", "НАСТРОЙКИ", "В ГЛАВНОЕ МЕНЮ"],
            lambda t: {
                "ПРОДОЛЖИТЬ": self.game.resume,
                "СОХРАНИТЬ": self.game.open_save_menu,
                "ЗАГРУЗИТЬ": lambda: self.game.open_load_menu("paused"),
                "НАСТРОЙКИ": self.game.open_settings_from_pause,
                "В ГЛАВНОЕ МЕНЮ": self.game.game_over_menu_from_pause,
            }[t],
            x,
            y_start=240,
        )

    def draw(self, surface, fonts):
        overlay = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        surface.blit(overlay, (0, 0))
        title = fonts["heading"].render("ПАУЗА", True, config.YELLOW)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 150)))
        for button in self.buttons:
            button.draw(surface, fonts["body"])


class SlotMenu(Menu):
    """Выбор слота: сохранение или загрузка смены."""

    def __init__(self, game, mode):
        super().__init__(game)
        self.mode = mode  # "save" | "load"
        self.status = ""

    def _back(self):
        # Состояния — обычные строки (см. game.py): импорт game создал бы цикл
        if self.game.prev_state == "paused":
            self.game.pause_menu.build()
            self.game.state = "paused"
        elif self.mode == "save":
            self.game.state = "playing"
        else:
            self.game.main_menu.build()
            self.game.state = "menu"

    def _activate(self, slot):
        if self.mode == "save":
            if self.game.save_shift(slot):
                self.game.play(self.game.snd_click)
                self.status = f"Смена записана в слот {slot}"
            else:
                self.status = "Запись не удалась (диск/права?)"
            self.build()
        else:
            if self.game.load_shift(slot):
                self.game.play(self.game.snd_click)
            else:
                self.status = "Слот повреждён или недоступен"
                self.build()

    def build(self):
        self.sliders = []
        self.buttons = []
        cx = config.SCREEN_WIDTH // 2
        x = cx - 260
        y = 240
        for slot in range(1, self.game.SAVE_SLOTS + 1):
            info = self.game.save_info(slot)
            if self.mode == "save":
                text = f"СЛОТ {slot}"
                enabled = True
            else:
                text = f"СЛОТ {slot}"
                enabled = info is not None
            btn = Button(text, x, y, 520, 50,
                         lambda s=slot: self._activate(s),
                         normal=(30, 110, 50) if self.mode == "save" else config.DARK_GRAY,
                         hover=config.BLUE)
            btn.enabled = enabled
            self.buttons.append(btn)
            self.buttons.append(Button("Х", x + 540, y, 44, 50,
                                       lambda s=slot: self._delete(s),
                                       normal=(110, 40, 40)))
            self.buttons[-1].enabled = info is not None
            y += 92
        self.buttons.append(Button("НАЗАД", x, y + 16, 520, 50, self._back))

    def _delete(self, slot):
        path = os.path.join(mods.base_dir(), "Saves", f"slot{slot}.json")
        try:
            os.remove(path)
        except OSError:
            pass
        self.build()

    def draw(self, surface, fonts):
        overlay = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 200))
        surface.blit(overlay, (0, 0))
        title = "СОХРАНЕНИЕ СМЕНЫ" if self.mode == "save" else "ЗАГРУЗКА СМЕНЫ"
        txt = fonts["heading"].render(title, True, config.YELLOW)
        surface.blit(txt, txt.get_rect(center=(config.SCREEN_WIDTH // 2, 150)))
        cx = config.SCREEN_WIDTH // 2
        y = 240
        for slot in range(1, self.game.SAVE_SLOTS + 1):
            info = self.game.save_info(slot)
            if info:
                line = (f"{info['date']}   {info['difficulty']}   "
                        f"{info['time']:.0f} с   очки {info['score']}"
                        + ("   ЦЕЛЬ ВЫПОЛНЕНА" if info["won"] else ""))
            else:
                line = "пусто"
            txt = fonts["small"].render(line, True,
                                        config.LIGHT_GRAY if info else config.GRAY)
            surface.blit(txt, (cx - 260, y + 56))
            y += 92
        for button in self.buttons:
            button.draw(surface, fonts["body"])
        if self.status:
            txt = fonts["small"].render(self.status, True, config.LIGHT_GREEN)
            surface.blit(txt, txt.get_rect(center=(cx, 640)))
        hint = fonts["tiny"].render("ESC — назад", True, config.GRAY)
        surface.blit(hint, hint.get_rect(center=(cx, 670)))


class HelpMenu(Menu):
    """Справка по управлению."""

    LINES = [
        ("1 / 2 / 3 / 4", "выбрать энергоблок"),
        ("СТРЕЛКА ВВЕРХ / W", "вставить стержни СУЗ — уронить мощность"),
        ("СТРЕЛКА ВНИЗ / S", "извлечь стержни — поднять мощность"),
        ("A / D", "уровень насосов теплоносителя меньше / больше"),
        ("Z", "аварийная подпитка теплоносителем (+25%)"),
        ("B", "подключить генератор блока к энергосистеме"),
        ("E", "АЗ-5 — аварийная защита (перезарядка 30 с)"),
        ("ЛКМ по району", "включить / отключить фидер города"),
        ("ESC / P", "пауза"),
    ]

    def build(self):
        self.sliders = []
        self.layout(["НАЗАД"], lambda t: self.game.back_from_help,
                    config.SCREEN_WIDTH // 2 - 150, y_start=660)

    def draw(self, surface, fonts):
        surface.fill(config.DARK_BLUE)
        title = fonts["heading"].render("УПРАВЛЕНИЕ", True, config.YELLOW)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 80)))
        specs, total_demand, hold = config.city_profile(
            self.game.settings.get("difficulty", "НОРМАЛЬНАЯ"))
        rule = fonts["body"].render(
            f"Цель: запитать все {len(specs)} районов города "
            f"({total_demand} МВт) и удержать их {hold:.0f} секунд.",
            True, config.WHITE)
        surface.blit(rule, rule.get_rect(center=(config.SCREEN_WIDTH // 2, 145)))
        warn = fonts["small"].render(
            "Не следишь за блоком — автоматика уходит в разгон, реактор взрывается!",
            True, config.ORANGE)
        surface.blit(warn, warn.get_rect(center=(config.SCREEN_WIDTH // 2, 180)))
        y = 225
        for key, desc in self.LINES:
            k = fonts["body"].render(key, True, config.CYAN)
            d = fonts["small"].render(desc, True, config.LIGHT_GRAY)
            surface.blit(k, (170, y))
            surface.blit(d, (520, y + 4))
            y += 36
        for button in self.buttons:
            button.draw(surface, fonts["body"])


class GameOverMenu(Menu):
    """Экран взрыва реактора."""

    def build(self):
        cx = config.SCREEN_WIDTH // 2
        self.sliders = []
        self.layout(
            ["ЕЩЁ РАЗ", "В ГЛАВНОЕ МЕНЮ"],
            lambda t: {
                "ЕЩЁ РАЗ": self.game.start_game,
                "В ГЛАВНОЕ МЕНЮ": self.game.back_to_main,
            }[t],
            cx - 150,
            y_start=560,
        )

    def draw(self, surface, fonts):
        surface.fill((60, 0, 0))
        title = fonts["title"].render("РЕАКТОР РАЗРУШЕН", True, config.RED)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 130)))
        reason = fonts["heading"].render(self.game.death_reason, True, config.ORANGE)
        surface.blit(reason, reason.get_rect(center=(config.SCREEN_WIDTH // 2, 220)))

        st = self.game.final_stats
        lines = [
            f"Отработано смены: {st.get('time', 0):.0f} с",
            f"Очки: {st.get('score', 0)}",
            f"Выработано энергии: {st.get('energy', 0):.0f} МВт·ч",
            f"Запитано районов: {st.get('districts', 0)} / {len(self.game.city.districts)}",
            f"Энергоблоков в работе: {st.get('reactors', 0)}",
            f"Заработано кредитов: {st.get('credits_earned', 0)}",
            f"Баланс: {self.game.settings.get('credits', 0)} кредитов",
            f"Лучший результат: {self.game.settings.get('best_score', 0)}",
        ]
        y = 278
        for line in lines:
            txt = fonts["body"].render(line, True, config.WHITE)
            surface.blit(txt, txt.get_rect(center=(config.SCREEN_WIDTH // 2, y)))
            y += 34
        for button in self.buttons:
            button.draw(surface, fonts["body"])


class VictoryMenu(Menu):
    """Экран успешного энергоснабжения города."""

    def build(self):
        cx = config.SCREEN_WIDTH // 2
        self.sliders = []
        self.layout(
            ["ПРОДОЛЖИТЬ СМЕНУ", "В ГЛАВНОЕ МЕНЮ"],
            lambda t: {
                "ПРОДОЛЖИТЬ СМЕНУ": self.game.resume_from_victory,
                "В ГЛАВНОЕ МЕНЮ": self.game.back_to_main,
            }[t],
            cx - 170,
            y_start=540,
        )

    def draw(self, surface, fonts):
        surface.fill((5, 40, 20))
        title = fonts["title"].render("ГОРОД ЗАПИТАН", True, config.LIGHT_GREEN)
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 120)))
        total = len(self.game.city.districts)
        sub = fonts["heading"].render(
            f"Все {total} районов получают энергию", True, config.WHITE)
        surface.blit(sub, sub.get_rect(center=(config.SCREEN_WIDTH // 2, 200)))

        st = self.game.final_stats
        lines = [
            f"Смена: {st.get('time', 0):.0f} с",
            f"Очки: {st.get('score', 0)}",
            f"Выработано энергии: {st.get('energy', 0):.0f} МВт·ч",
            f"Энергоблоков: {st.get('reactors', 0)}",
            f"Заработано кредитов: {st.get('credits_earned', 0)}",
            f"Баланс: {self.game.settings.get('credits', 0)} кредитов",
            f"Рекорд: {self.game.settings.get('best_score', 0)}",
        ]
        y = 268
        for line in lines:
            txt = fonts["body"].render(line, True, config.WHITE)
            surface.blit(txt, txt.get_rect(center=(config.SCREEN_WIDTH // 2, y)))
            y += 36
        for button in self.buttons:
            button.draw(surface, fonts["body"])


def _draw_reactor_silhouette(surface):
    """Декоративный силуэт реактора в главном меню."""
    cx, cy = config.SCREEN_WIDTH // 2, 560
    pygame.draw.circle(surface, config.GRAY, (cx, cy), 150, 4)
    pygame.draw.circle(surface, config.DARK_GRAY, (cx, cy), 150)
    for i in range(-3, 4):
        for j in range(-3, 4):
            if i * i + j * j <= 10:
                x = cx + i * 32
                y = cy + j * 32
                pygame.draw.circle(surface, config.CYAN, (x, y), 6)
