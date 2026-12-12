"""
RBMK Mod Creator — редактор модов .rm для игры РБМК.

Однофайловое приложение на Tkinter. Позволяет:
  * создавать и редактировать манифесты модов (реакторы, сложности,
    пункты меню, Python-скрипты с готовыми шаблонами);
  * сохранять/открывать бинарные .rm (тот же формат, что читает игра);
  * экспортировать открытый мод в Mods/<имя>/Config.json;
  * запускать игру с модом: RBMK.exe --Mod mod.rm.

Формат .rm (версия 1):
    magic   8 байт  b"RBMKMOD1"
    version 1 байт  = 1
    comp    1 байт  = 1 (zlib)
    len     4 байта uint32 LE
    payload <len>   zlib-сжатый JSON-манифест (utf-8)
"""

import json
import os
import re
import struct
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import zlib

MAGIC = b"RBMKMOD1"
VERSION = 1

# ----------------------------------------------------------------------
# Формат .rm (копия формата из mods.py — редактор автономен)
# ----------------------------------------------------------------------
def pack_manifest(manifest):
    payload = zlib.compress(
        json.dumps(manifest, ensure_ascii=False).encode("utf-8"), 9)
    return MAGIC + bytes([VERSION, 1]) + struct.pack("<I", len(payload)) + payload


def unpack_blob(blob):
    if len(blob) < 14 or blob[:8] != MAGIC:
        raise ValueError("Нет сигнатуры RBMKMOD1 — это не файл .rm")
    version = blob[8]
    compression = blob[9]
    if version != VERSION:
        raise ValueError(f"Неподдерживаемая версия .rm: {version}")
    (payload_len,) = struct.unpack_from("<I", blob, 10)
    payload = blob[14:14 + payload_len]
    if len(payload) != payload_len:
        raise ValueError("Файл .rm обрезан")
    if compression == 1:
        payload = zlib.decompress(payload)
    elif compression != 0:
        raise ValueError(f"Неизвестный метод сжатия: {compression}")
    manifest = json.loads(payload.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Манифест .rm должен быть JSON-объектом")
    return manifest


# ----------------------------------------------------------------------
# Спецификации полей
# ----------------------------------------------------------------------
REACTOR_FIELDS = [
    ("name", "Название", "str", "Экспериментальный реактор"),
    ("thermal_power", "Тепловая мощность, МВт", "float", 2000.0),
    ("efficiency", "КПД турбины", "float", 0.30),
    ("heat_generation", "Тепловыделение", "float", 0.14),
    ("cooling_rate", "Охлаждение", "float", 0.27),
    ("void_strength", "Паровой эффект (+/-)", "float", 0.0),
    ("rod_speed", "Скорость стержней", "float", 2.2),
    ("coolant_use", "Расход теплоносителя", "float", 1.0),
    ("scram_speed", "Скорость АЗ", "float", 16.0),
    ("price", "Цена, кредитов", "int", 5000),
    ("desc", "Описание", "str", "Реактор из мода."),
]

DIFF_FIELDS = [
    ("ignore_timeout", "Таймаут невнимания, с", "int", 25),
    ("heat_mult", "Множитель нагрева", "float", 1.0),
    ("districts", "Районов города", "int", 6),
    ("demand_mult", "Множитель нагрузки", "float", 1.0),
    ("hold_time", "Удержание цели, с", "float", 45.0),
]

REACTOR_ID_RE = re.compile(r"^[a-z0-9_][a-z0-9_\-]{1,31}$")

# ----------------------------------------------------------------------
# Шаблоны скриптов для вставки в редактор кода
# ----------------------------------------------------------------------
TPL_EMPTY = '''\
# Пустой экран мода: кнопка в меню + своя страница в игре
import pygame


class MyScreen(mods.ModScreen):

    def build(self):
        self.buttons = [menus.Button("НАЗАД", 40, config.SCREEN_HEIGHT - 60, 220, 46, self.back)]

    def handle_event(self, event):
        for b in self.buttons:
            if b.handle_event(event):
                return

    def update(self, dt, pos):
        for b in self.buttons:
            b.update_hover(pos)

    def draw(self, surface, fonts):
        surface.fill((16, 22, 40))
        title = fonts["heading"].render("ЭКРАН МОДА", True, (255, 230, 120))
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 110)))
        for b in self.buttons:
            b.draw(surface, fonts["body"])


mod.add_menu_item("МОЙ ЭКРАН", "myscreen")
mod.register_screen("myscreen", MyScreen)
'''

TPL_SHOP = '''\
# Магазин: отдельный экран покупки реакторов за кредиты
import pygame


class ShopScreen(mods.ModScreen):

    ROW_Y = 150
    ROW_STEP = 68

    def build(self):
        self.types = list(config.REACTOR_TYPES)
        self.buttons = [menus.Button("НАЗАД", 40, config.SCREEN_HEIGHT - 60, 220, 46, self.back)]
        for i, tid in enumerate(self.types):
            y = self.ROW_Y + i * self.ROW_STEP
            self.buttons.append(menus.Button(
                "КУПИТЬ", config.SCREEN_WIDTH - 300, y + 8, 150, 44,
                lambda t=tid: self._buy(t), normal=(30, 110, 50)))

    def _buy(self, type_id):
        self.game.buy_type(type_id)
        self.game.play(self.game.snd_click)

    def handle_event(self, event):
        for b in self.buttons:
            if b.handle_event(event):
                return

    def update(self, dt, pos):
        for b in self.buttons:
            b.update_hover(pos)

    def draw(self, surface, fonts):
        surface.fill((22, 16, 36))
        cx = config.SCREEN_WIDTH // 2
        title = fonts["heading"].render("ТЁМНЫЙ МАГАЗИН", True, (200, 160, 255))
        surface.blit(title, title.get_rect(center=(cx, 60)))
        credits = fonts["body"].render(
            f"КРЕДИТЫ: {self.game.settings.get('credits', 0)}",
            True, (120, 220, 255))
        surface.blit(credits, credits.get_rect(center=(cx, 100)))
        for i, tid in enumerate(self.types):
            info = config.REACTOR_TYPES[tid]
            y = self.ROW_Y + i * self.ROW_STEP
            pygame.draw.rect(surface, (34, 26, 56),
                             (50, y - 6, config.SCREEN_WIDTH - 420, 60),
                             border_radius=8)
            owned = tid in self.game.settings.get("unlocked_types", [])
            name_col = (150, 255, 170) if owned else (235, 235, 235)
            surface.blit(fonts["body"].render(info["name"], True, name_col),
                         (66, y))
            stats = (f"{info['thermal_power']:.0f} МВт · "
                     f"КПД {info['efficiency'] * 100:.0f}% · "
                     f"цена {info['price']}")
            surface.blit(fonts["tiny"].render(stats, True, (180, 180, 200)),
                         (66, y + 28))
            surface.blit(fonts["tiny"].render(
                "КУПЛЕНО" if owned else "", True, (150, 255, 170)),
                (config.SCREEN_WIDTH - 460, y + 16))
        for b in self.buttons:
            b.draw(surface, fonts["body"])


mod.add_menu_item("МАГАЗИН", "modshop")
mod.register_screen("modshop", ShopScreen)
'''

TPL_STATS = '''\
# Сводка смены: экран со статистикой реакторов и города
import pygame


class StatsScreen(mods.ModScreen):

    def build(self):
        self.buttons = [menus.Button("НАЗАД", 40, config.SCREEN_HEIGHT - 60, 220, 46, self.back)]

    def handle_event(self, event):
        for b in self.buttons:
            if b.handle_event(event):
                return

    def update(self, dt, pos):
        for b in self.buttons:
            b.update_hover(pos)

    def draw(self, surface, fonts):
        surface.fill((10, 24, 20))
        title = fonts["heading"].render("СВОДКА СТАНЦИИ", True, (160, 255, 200))
        surface.blit(title, title.get_rect(center=(config.SCREEN_WIDTH // 2, 70)))
        y = 140
        for r in self.game.reactors:
            line = (f"Р-{r.block_id} {r.type_name}: {r.power:.0f}% · "
                    f"{r.temperature:.0f} C · {r.turbine_output:.0f} МВт")
            surface.blit(fonts["body"].render(line, True, (230, 230, 230)),
                         (120, y))
            y += 36
        city = self.game.city
        line = (f"Сеть: {city.frequency:.2f} Гц · районов запитано: "
                f"{city.powered_count()}/{len(city.districts)}")
        surface.blit(fonts["body"].render(line, True, (160, 220, 255)),
                     (120, y + 20))
        for b in self.buttons:
            b.draw(surface, fonts["body"])


mod.add_menu_item("СВОДКА", "modstats")
mod.register_screen("modstats", StatsScreen)
'''

TPL_DATA = '''\
# Мод только с данными: новый реактор и новая сложность
mod.add_reactor_type(
    "epr1600",
    name="EPR-1600",
    thermal_power=4500.0,
    efficiency=0.36,
    heat_generation=0.15,
    cooling_rate=0.30,
    void_strength=-0.15,
    rod_speed=2.4,
    coolant_use=0.9,
    scram_speed=20.0,
    price=40000,
    desc="Европейский водо-водяной реактор нового поколения.",
)

mod.add_difficulty(
    "EXTREME",
    ignore_timeout=8,
    heat_mult=2.0,
    districts=8,
    demand_mult=1.8,
    hold_time=60,
)
'''

TPL_DISTRICTS = '''\
# Что угодно без экранов: новые районы города и любые параметры config
mod.add_district("КОСМОДРОМ", demand=950, priority=11)
mod.add_district("ПОРТ", demand=420, priority=12)

mod.set_config(
    GRID_NOMINAL_FREQ=60.0,      # сеть 60 Гц вместо 50
    WIN_CREDITS_BONUS=2500,      # больше кредитов за победу
    GRID_TRIP_TIME=5.0,          # подчастотная защита срабатывает быстрее
)
'''

TPL_FULL = '''\
# Полный PWAD: реактор + сложность + район + config + свой экран
import pygame


class HubScreen(mods.ModScreen):

    def build(self):
        self.buttons = [menus.Button("НАЗАД", 40, config.SCREEN_HEIGHT - 60, 220, 46, self.back)]

    def handle_event(self, event):
        for b in self.buttons:
            if b.handle_event(event):
                return

    def update(self, dt, pos):
        for b in self.buttons:
            b.update_hover(pos)

    def draw(self, surface, fonts):
        surface.fill((24, 18, 10))
        cx = config.SCREEN_WIDTH // 2
        title = fonts["heading"].render("ПУЛЬТ PWAD", True, (255, 180, 90))
        surface.blit(title, title.get_rect(center=(cx, 110)))
        info = fonts["body"].render(
            f"Реакторов в каталоге: {len(config.REACTOR_TYPES)}  ·  "
            f"Районов в пуле: {len(config.DISTRICTS)}  ·  "
            f"Сеть: {config.GRID_NOMINAL_FREQ} Гц",
            True, (230, 220, 200))
        surface.blit(info, info.get_rect(center=(cx, 180)))
        for b in self.buttons:
            b.draw(surface, fonts["body"])


mod.add_reactor_type("pwadr", name="PWAD-РЕАКТОР", thermal_power=5000.0,
                     efficiency=0.40, void_strength=-0.3, price=99999,
                     desc="Реактор из закрытого мода.")
mod.add_difficulty("PWAD", ignore_timeout=12, heat_mult=1.6,
                   districts=9, demand_mult=1.5, hold_time=40)
mod.add_district("СЕКТОР-7", demand=640, priority=20)
mod.set_config(SCORE_PER_SECOND=2)
mod.add_menu_item("PWAD ПУЛЬТ", "pwadhub")
mod.register_screen("pwadhub", HubScreen)
'''

TEMPLATES = [
    ("Пустой экран + кнопка в меню", TPL_EMPTY),
    ("Экран-магазин реакторов", TPL_SHOP),
    ("Экран сводки смены", TPL_STATS),
    ("Только данные (реактор + сложность)", TPL_DATA),
    ("Районы города + любые параметры config", TPL_DISTRICTS),
    ("Полный PWAD: всё сразу", TPL_FULL),
]

# Цвета тёмной темы
BG = "#171c2c"
BG2 = "#1f2740"
FG = "#e8e8e8"
ACCENT = "#4a6fb5"
FIELD_BG = "#232a44"


def default_manifest():
    return {
        "name": "Новый мод",
        "author": "",
        "version": "1.0",
        "description": "",
        "reactor_types": {},
        "difficulties": {},
        "districts": [],
        "config": {},
        "menu_items": [],
        "scripts": [],
    }


def app_config_path():
    """
    Файл настроек редактора (путь к игре и т.п.).

    В Nuitka onefile sys.frozen == False, а sys.executable указывает на
    временную папку распаковки — ориентируемся на sys.argv[0] (путь к exe).
    """
    base = None
    if sys.argv and sys.argv[0]:
        exe = os.path.abspath(sys.argv[0])
        if os.path.isfile(exe):
            base = os.path.dirname(exe)
    if base is None:
        if getattr(sys, "frozen", False):
            base = os.path.dirname(os.path.abspath(sys.executable))
        else:
            base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "ModCreator.json")


class App(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("RBMK Mod Creator — редактор модов .rm")
        self.geometry("1120x740")
        self.minsize(980, 640)
        self.configure(bg=BG)

        self.manifest = default_manifest()
        self.path = None          # текущий .rm
        self.dirty = False

        self.cfg = self._load_cfg()
        self._setup_style()
        self._build_menu()
        self._build_notebook()
        self._build_status()

        self._reload_all()
        self._update_title()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------
    # Стили и каркас
    # ------------------------------------------------------------------
    def _setup_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG,
                        fieldbackground=FIELD_BG, bordercolor=BG2,
                        font=("Segoe UI", 10))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(16, 8), background=BG2,
                        foreground=FG)
        style.map("TNotebook.Tab",
                  background=[("selected", ACCENT)],
                  foreground=[("selected", "#ffffff")])
        style.configure("Treeview", background=FIELD_BG, fieldbackground=FIELD_BG,
                        foreground=FG, rowheight=26, borderwidth=0)
        style.configure("Treeview.Heading", background=BG2, foreground=FG,
                        font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("TButton", background=BG2, foreground=FG,
                        bordercolor=ACCENT, focuscolor=BG2)
        style.map("TButton", background=[("active", ACCENT)])
        style.configure("TFrame", background=BG)
        style.configure("TLabelFrame", background=BG, foreground=FG)
        style.configure("TLabelFrame.Label", background=BG, foreground="#b9c6e8")
        style.configure("TCheckbutton", background=BG, foreground=FG)

    def _build_menu(self):
        bar = tk.Menu(self, bg=BG2, fg=FG, activebackground=ACCENT,
                      activeforeground="#ffffff", tearoff=0)
        file_menu = tk.Menu(bar, tearoff=0, bg=BG2, fg=FG,
                            activebackground=ACCENT)
        file_menu.add_command(label="Новый мод", accelerator="Ctrl+N",
                              command=self.new_mod)
        file_menu.add_command(label="Открыть .rm…", accelerator="Ctrl+O",
                              command=self.open_rm)
        file_menu.add_command(label="Сохранить", accelerator="Ctrl+S",
                              command=self.save_rm)
        file_menu.add_command(label="Сохранить как…", accelerator="Ctrl+Shift+S",
                              command=self.save_rm_as)
        file_menu.add_separator()
        file_menu.add_command(label="Экспорт открытого мода (Config.json)…",
                              command=self.export_open_mod)
        file_menu.add_command(label="Экспорт манифеста (.json)…",
                              command=self.export_json)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.on_close)
        bar.add_cascade(label="Файл", menu=file_menu)

        mod_menu = tk.Menu(bar, tearoff=0, bg=BG2, fg=FG,
                           activebackground=ACCENT)
        mod_menu.add_command(label="Проверить манифест",
                             command=lambda: self.validate(show_ok=True))
        mod_menu.add_command(label="Задать путь к игре…",
                             command=self.pick_game_path)
        mod_menu.add_command(label="Запустить игру с этим модом",
                             accelerator="F5", command=self.run_with_mod)
        bar.add_cascade(label="Мод", menu=mod_menu)

        help_menu = tk.Menu(bar, tearoff=0, bg=BG2, fg=FG,
                            activebackground=ACCENT)
        help_menu.add_command(label="О программе и формате .rm",
                              command=self.about)
        bar.add_cascade(label="Справка", menu=help_menu)
        self.config(menu=bar)

        self.bind("<Control-n>", lambda e: self.new_mod())
        self.bind("<Control-o>", lambda e: self.open_rm())
        self.bind("<Control-s>", lambda e: self.save_rm())
        self.bind("<Control-S>", lambda e: self.save_rm_as())
        self.bind("<F5>", lambda e: self.run_with_mod())

    def _build_notebook(self):
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))

        self.tab_meta = ttk.Frame(self.nb)
        self.tab_reactors = ttk.Frame(self.nb)
        self.tab_diffs = ttk.Frame(self.nb)
        self.tab_city = ttk.Frame(self.nb)
        self.tab_menu = ttk.Frame(self.nb)
        self.tab_scripts = ttk.Frame(self.nb)
        self.tab_json = ttk.Frame(self.nb)
        self.nb.add(self.tab_meta, text=" Мод ")
        self.nb.add(self.tab_reactors, text=" Реакторы ")
        self.nb.add(self.tab_diffs, text=" Сложности ")
        self.nb.add(self.tab_city, text=" Город и config ")
        self.nb.add(self.tab_menu, text=" Пункты меню ")
        self.nb.add(self.tab_scripts, text=" Скрипты ")
        self.nb.add(self.tab_json, text=" JSON ")

        self._build_meta_tab()
        self._build_reactors_tab()
        self._build_diffs_tab()
        self._build_city_tab()
        self._build_menu_tab()
        self._build_scripts_tab()
        self._build_json_tab()

    def _build_status(self):
        self.status = tk.Label(self, text="Готов. Файл → Новый мод, чтобы начать.",
                               anchor="w", bg="#10141f", fg="#9fb0d8",
                               font=("Segoe UI", 9), padx=10, pady=4)
        self.status.pack(fill="x", side="bottom")

    def set_status(self, text, error=False):
        self.status.config(text=text, fg="#ff8080" if error else "#9fb0d8")

    def _update_title(self):
        name = os.path.basename(self.path) if self.path else \
            self.manifest.get("name", "") or "без имени"
        mark = " *" if self.dirty else ""
        self.title(f"{name}{mark} — RBMK Mod Creator")

    def touch(self):
        if getattr(self, "_loading", False):
            return
        self.dirty = True
        self._update_title()

    def _reload_all(self):
        """Перечитать модель в UI без пометки «не сохранено»."""
        self._loading = True
        try:
            self.reload_meta()
            self.reload_reactors()
            self.reload_diffs()
            self.reload_districts()
            self.reload_config_values()
            self.reload_menu_items()
            self.reload_scripts()
            self.reload_json()
        finally:
            self._loading = False

    # ------------------------------------------------------------------
    # Настройки редактора
    # ------------------------------------------------------------------
    def _load_cfg(self):
        try:
            with open(app_config_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_cfg(self):
        try:
            with open(app_config_path(), "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def pick_game_path(self):
        path = filedialog.askopenfilename(
            title="Выберите RBMK.exe или main.py",
            filetypes=[("Игра", "RBMK.exe main.py"), ("exe", "*.exe"),
                       ("Python", "*.py"), ("Все файлы", "*.*")])
        if path:
            self.cfg["game_path"] = path
            self._save_cfg()
            self.set_status(f"Путь к игре: {path}")

    # ------------------------------------------------------------------
    # Вкладка «Мод» (метаданные)
    # ------------------------------------------------------------------
    def _build_meta_tab(self):
        frame = ttk.LabelFrame(self.tab_meta, text="Информация о моде")
        frame.pack(fill="x", padx=16, pady=16)
        self.meta_entries = {}
        fields = [("name", "Название мода"), ("author", "Автор"),
                  ("version", "Версия")]
        for row, (key, label) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w",
                                              padx=(12, 8), pady=6)
            var = tk.StringVar()
            entry = ttk.Entry(frame, textvariable=var, width=60)
            entry.grid(row=row, column=1, sticky="we", padx=(0, 12), pady=6)
            var.trace_add("write", lambda *a: (self._commit_meta(), self.touch()))
            self.meta_entries[key] = var
        ttk.Label(frame, text="Описание").grid(row=3, column=0, sticky="nw",
                                               padx=(12, 8), pady=6)
        self.meta_desc = ScrolledText(frame, height=5, width=70, bg=FIELD_BG,
                                      fg=FG, insertbackground=FG,
                                      font=("Segoe UI", 10), wrap="word")
        self.meta_desc.grid(row=3, column=1, sticky="we", padx=(0, 12), pady=6)
        frame.columnconfigure(1, weight=1)

        about = ttk.LabelFrame(self.tab_meta, text="Как это работает")
        about.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        help_text = (
            "Закрытый мод (.rm) — как PWAD к DOOM: игра это «IWAD», а .rm\n"
            "подмешивает в неё своё содержимое при запуске:\n"
            "    RBMK.exe --Mod мод.rm      (можно несколько --Mod)\n"
            "    python main.py --Mod мод.rm\n"
            "Можно менять что угодно: реакторы, сложности, районы города,\n"
            "любые параметры config (частота сети, экономика…), пункты меню\n"
            "и Python-скрипты со своими экранами.\n\n"
            "Открытый мод: папка Mods/<имя>/Config.json рядом с игрой —\n"
            "загружается автоматически, без запуска с ключом.\n"
            "Скрипты в открытом моде НЕ выполняются (только данные).\n\n"
            "API скрипта: mod.add_reactor_type / add_difficulty / add_district /\n"
            "set_config / add_menu_item / register_screen; в коде доступны\n"
            "config, menus, mods, mod.data. Шаблоны кода — на «Скриптах»,\n"
            "правку манифеста целиком даёт вкладка «JSON».")
        txt = tk.Text(about, bg=BG, fg="#b9c6e8", relief="flat", height=10,
                      font=("Consolas", 10), wrap="word")
        txt.insert("1.0", help_text)
        txt.config(state="disabled")
        txt.pack(fill="both", expand=True, padx=12, pady=8)

    def reload_meta(self):
        for key, var in self.meta_entries.items():
            var.set(str(self.manifest.get(key, "")))
        self.meta_desc.delete("1.0", "end")
        self.meta_desc.insert("1.0", str(self.manifest.get("description", "")))

    def _commit_meta(self):
        for key, var in self.meta_entries.items():
            self.manifest[key] = var.get().strip()
        self.manifest["description"] = self.meta_desc.get("1.0", "end").strip()

    # ------------------------------------------------------------------
    # Универсальная «таблица + форма»
    # ------------------------------------------------------------------
    def _make_table_form(self, parent, columns, fields, on_select,
                         widths=None):
        """Общий каркас: слева Treeview с кнопками, справа форма полей."""
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)

        left = ttk.Frame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(12, 6), pady=12)
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)

        tree = ttk.Treeview(left, columns=columns, show="headings",
                            selectmode="browse")
        for i, col in enumerate(columns):
            tree.heading(col, text=col.capitalize())
            tree.column(col, width=(widths or {}).get(col, 120), anchor="w")
        tree.grid(row=0, column=0, sticky="nsew")
        vsb = ttk.Scrollbar(left, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.grid(row=0, column=1, sticky="ns")

        form = ttk.Frame(parent)
        form.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)
        form.columnconfigure(1, weight=1)

        entries = {}
        for row, (key, label, kind, default) in enumerate(fields):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w",
                                             padx=(0, 8), pady=4)
            var = tk.StringVar(value=str(default))
            ttk.Entry(form, textvariable=var, width=32).grid(
                row=row, column=1, sticky="we", pady=4)
            entries[key] = var

        btns = ttk.Frame(form)
        btns.grid(row=len(fields), column=0, columnspan=2, pady=14, sticky="w")
        tree.bind("<<TreeviewSelect>>", lambda e: on_select())
        return tree, form, entries, btns

    def _form_to_vars(self, entries, fields, values):
        for key, _, _, default in fields:
            value = (values or {}).get(key, default)
            entries[key].set("" if value is None else str(value))

    def _vars_to_form(self, entries, fields):
        """Собрать dict из формы; бросает ValueError при неверных числах."""
        out = {}
        for key, label, kind, default in fields:
            raw = entries[key].get().strip()
            if kind == "float":
                out[key] = float(raw) if raw else float(default)
            elif kind == "int":
                out[key] = int(float(raw)) if raw else int(default)
            else:
                out[key] = raw
        return out

    # ------------------------------------------------------------------
    # Вкладка «Реакторы»
    # ------------------------------------------------------------------
    def _build_reactors_tab(self):
        self.reactor_tree, _, self.reactor_entries, btns = \
            self._make_table_form(
                self.tab_reactors,
                ("id", "name", "mw", "price"),
                REACTOR_FIELDS, self._reactor_selected,
                widths={"id": 140, "name": 220, "mw": 80, "price": 80})
        ttk.Button(btns, text="Создать", command=self.add_reactor).pack(
            side="left", padx=(0, 6))
        ttk.Button(btns, text="Применить", command=self.apply_reactor).pack(
            side="left", padx=6)
        ttk.Button(btns, text="Удалить", command=self.del_reactor).pack(
            side="left", padx=6)
        ttk.Button(btns, text="Дублировать", command=self.dup_reactor).pack(
            side="left", padx=6)
        self.reactor_entries_id = tk.StringVar()
        id_row = ttk.Frame(self.tab_reactors)
        id_row.grid(row=1, column=0, columnspan=2, sticky="w", padx=16)
        ttk.Label(id_row, text="ID реактора:").pack(side="left")
        ttk.Entry(id_row, textvariable=self.reactor_entries_id,
                  width=24).pack(side="left", padx=6)
        self._reactor_current = None

    def reload_reactors(self):
        tree = self.reactor_tree
        tree.delete(*tree.get_children())
        for tid, info in self.manifest["reactor_types"].items():
            tree.insert("", "end", iid=tid, values=(
                tid, info.get("name", ""), info.get("thermal_power", ""),
                info.get("price", "")))

    def _reactor_selected(self):
        sel = self.reactor_tree.selection()
        if not sel:
            return
        tid = sel[0]
        self._reactor_current = tid
        self.reactor_entries_id.set(tid)
        self._form_to_vars(self.reactor_entries, REACTOR_FIELDS,
                           self.manifest["reactor_types"].get(tid))

    def add_reactor(self):
        self._reactor_current = None
        self.reactor_tree.selection_remove(self.reactor_tree.selection())
        self.reactor_entries_id.set("")
        self._form_to_vars(self.reactor_entries, REACTOR_FIELDS, None)

    def apply_reactor(self):
        tid = self.reactor_entries_id.get().strip().lower()
        if not REACTOR_ID_RE.match(tid):
            messagebox.showerror("Ошибка",
                                 "ID реактора: латиница, цифры, _ или -, 2..32 символов "
                                 "(например epr1600)")
            return
        try:
            params = self._vars_to_form(self.reactor_entries, REACTOR_FIELDS)
        except ValueError:
            messagebox.showerror("Ошибка", "Числовые поля должны быть числами")
            return
        if tid != self._reactor_current and tid in self.manifest["reactor_types"]:
            messagebox.showerror("Ошибка", f"Реактор '{tid}' уже есть в моде")
            return
        if self._reactor_current and self._reactor_current != tid:
            self.manifest["reactor_types"].pop(self._reactor_current, None)
        self.manifest["reactor_types"][tid] = params
        self._reactor_current = tid
        self.reload_reactors()
        self.reactor_tree.selection_set(tid)
        self.touch()
        self.set_status(f"Реактор '{tid}' сохранён в манифест")

    def del_reactor(self):
        sel = self.reactor_tree.selection()
        if not sel:
            return
        tid = sel[0]
        del self.manifest["reactor_types"][tid]
        # Пункты меню на удалённый экран не трогаем — они про экраны, не реакторы
        self.reload_reactors()
        self.add_reactor()
        self.touch()

    def dup_reactor(self):
        sel = self.reactor_tree.selection()
        if not sel:
            return
        tid = sel[0]
        copy = dict(self.manifest["reactor_types"][tid])
        new_id = tid + "_2"
        n = 2
        while new_id in self.manifest["reactor_types"]:
            n += 1
            new_id = f"{tid}_{n}"
        copy["name"] = copy.get("name", tid) + " v2"
        self.manifest["reactor_types"][new_id] = copy
        self.reload_reactors()
        self.touch()

    # ------------------------------------------------------------------
    # Вкладка «Сложности»
    # ------------------------------------------------------------------
    def _build_diffs_tab(self):
        self.diff_tree, _, self.diff_entries, btns = self._make_table_form(
            self.tab_diffs,
            ("name", "ignore", "heat", "dist", "mult", "hold"),
            DIFF_FIELDS, self._diff_selected,
            widths={"name": 180, "ignore": 70, "heat": 70, "dist": 60,
                    "mult": 70, "hold": 70})
        ttk.Button(btns, text="Создать", command=self.add_diff).pack(
            side="left", padx=(0, 6))
        ttk.Button(btns, text="Применить", command=self.apply_diff).pack(
            side="left", padx=6)
        ttk.Button(btns, text="Удалить", command=self.del_diff).pack(
            side="left", padx=6)
        self.diff_id_var = tk.StringVar()
        row = ttk.Frame(self.tab_diffs)
        row.grid(row=1, column=0, columnspan=2, sticky="w", padx=16)
        ttk.Label(row, text="Имя сложности:").pack(side="left")
        ttk.Entry(row, textvariable=self.diff_id_var, width=24).pack(
            side="left", padx=6)
        self._diff_current = None

    def reload_diffs(self):
        tree = self.diff_tree
        tree.delete(*tree.get_children())
        for name, p in self.manifest["difficulties"].items():
            tree.insert("", "end", iid=name, values=(
                name, p.get("ignore_timeout", ""), p.get("heat_mult", ""),
                p.get("districts", ""), p.get("demand_mult", ""),
                p.get("hold_time", "")))

    def _diff_selected(self):
        sel = self.diff_tree.selection()
        if not sel:
            return
        name = sel[0]
        self._diff_current = name
        self.diff_id_var.set(name)
        self._form_to_vars(self.diff_entries, DIFF_FIELDS,
                           self.manifest["difficulties"].get(name))

    def add_diff(self):
        self._diff_current = None
        self.diff_tree.selection_remove(self.diff_tree.selection())
        self.diff_id_var.set("")
        self._form_to_vars(self.diff_entries, DIFF_FIELDS, None)

    def apply_diff(self):
        name = self.diff_id_var.get().strip()
        if not name:
            messagebox.showerror("Ошибка", "Имя сложности не может быть пустым")
            return
        try:
            params = self._vars_to_form(self.diff_entries, DIFF_FIELDS)
        except ValueError:
            messagebox.showerror("Ошибка", "Числовые поля должны быть числами")
            return
        if name != self._diff_current and name in self.manifest["difficulties"]:
            messagebox.showerror("Ошибка", f"Сложность '{name}' уже есть в моде")
            return
        if self._diff_current and self._diff_current != name:
            self.manifest["difficulties"].pop(self._diff_current, None)
        self.manifest["difficulties"][name] = params
        self._diff_current = name
        self.reload_diffs()
        self.diff_tree.selection_set(name)
        self.touch()
        self.set_status(f"Сложность '{name}' сохранена в манифест")

    def del_diff(self):
        sel = self.diff_tree.selection()
        if not sel:
            return
        del self.manifest["difficulties"][sel[0]]
        self.reload_diffs()
        self.add_diff()
        self.touch()

    # ------------------------------------------------------------------
    # Вкладка «Город и config»
    # ------------------------------------------------------------------
    DISTRICT_FIELDS = [
        ("demand", "Потребление, МВт", "int", 100),
        ("priority", "Приоритет (1 — важный)", "int", 10),
    ]

    def _build_city_tab(self):
        # --- Левая половина: районы города ---
        left = ttk.LabelFrame(self.tab_city, text="Новые районы города")
        left.pack(side="left", fill="both", expand=True, padx=(12, 6), pady=12)
        self.district_tree = ttk.Treeview(
            left, columns=("name", "demand", "priority"), show="headings")
        for col, head, w in (("name", "Название", 200),
                             ("demand", "МВт", 80),
                             ("priority", "Приоритет", 80)):
            self.district_tree.heading(col, text=head)
            self.district_tree.column(col, width=w)
        self.district_tree.pack(fill="both", expand=True, padx=8, pady=8)
        self.district_tree.bind("<<TreeviewSelect>>",
                                lambda e: self._district_selected())
        dform = ttk.Frame(left)
        dform.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(dform, text="Название:").grid(row=0, column=0, sticky="w")
        self.district_name_var = tk.StringVar()
        ttk.Entry(dform, textvariable=self.district_name_var,
                  width=22).grid(row=0, column=1, sticky="we", padx=6)
        ttk.Label(dform, text="МВт:").grid(row=1, column=0, sticky="w", pady=4)
        self.district_demand_var = tk.StringVar(value="100")
        ttk.Entry(dform, textvariable=self.district_demand_var,
                  width=22).grid(row=1, column=1, sticky="we", padx=6)
        ttk.Label(dform, text="Приоритет:").grid(row=2, column=0, sticky="w")
        self.district_priority_var = tk.StringVar(value="10")
        ttk.Entry(dform, textvariable=self.district_priority_var,
                  width=22).grid(row=2, column=1, sticky="we", padx=6)
        dbtns = ttk.Frame(left)
        dbtns.pack(anchor="w", padx=8, pady=(0, 10))
        ttk.Button(dbtns, text="Создать", command=self.add_district).pack(
            side="left", padx=(0, 6))
        ttk.Button(dbtns, text="Применить", command=self.apply_district).pack(
            side="left", padx=6)
        ttk.Button(dbtns, text="Удалить", command=self.del_district).pack(
            side="left", padx=6)
        self._district_current = None

        # --- Правая половина: любые параметры config ---
        right = ttk.LabelFrame(self.tab_city,
                               text="Параметры config (значения игры)")
        right.pack(side="left", fill="both", expand=True, padx=(6, 12), pady=12)
        self.config_tree = ttk.Treeview(
            right, columns=("key", "value"), show="headings")
        self.config_tree.heading("key", text="Ключ config")
        self.config_tree.heading("value", text="Значение (JSON)")
        self.config_tree.column("key", width=220)
        self.config_tree.column("value", width=220)
        self.config_tree.pack(fill="both", expand=True, padx=8, pady=8)
        self.config_tree.bind("<<TreeviewSelect>>",
                              lambda e: self._config_selected())
        cform = ttk.Frame(right)
        cform.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(cform, text="Ключ:").grid(row=0, column=0, sticky="w")
        self.config_key_var = tk.StringVar()
        ttk.Entry(cform, textvariable=self.config_key_var,
                  width=26).grid(row=0, column=1, sticky="we", padx=6)
        ttk.Label(cform, text="Значение:").grid(row=1, column=0, sticky="w",
                                                pady=4)
        self.config_value_var = tk.StringVar()
        ttk.Entry(cform, textvariable=self.config_value_var,
                  width=26).grid(row=1, column=1, sticky="we", padx=6)
        ttk.Label(right, foreground="#8a97b8", justify="left", text=(
            "Примеры ключей: GRID_NOMINAL_FREQ, GRID_MIN_FREQ,\n"
            "WIN_CREDITS_BONUS, CREDITS_PER_SCORE, SCORE_PER_SECOND,\n"
            "IGNORE_TIMEOUT, CITY_SCORE_PER_SECOND, GRID_TRIP_TIME.\n"
            "Значение — JSON: 60.0, true, \"текст\", [1, 2].\n"
            "Экраны и каталоги (REACTOR_TYPES, DISTRICTS) тут закрыты.")).pack(
            anchor="w", padx=8)
        cbtns = ttk.Frame(right)
        cbtns.pack(anchor="w", padx=8, pady=(0, 10))
        ttk.Button(cbtns, text="Применить", command=self.apply_config_value).pack(
            side="left", padx=(0, 6))
        ttk.Button(cbtns, text="Удалить", command=self.del_config_value).pack(
            side="left", padx=6)

    def reload_districts(self):
        tree = self.district_tree
        tree.delete(*tree.get_children())
        for spec in self.manifest["districts"]:
            tree.insert("", "end", iid=str(spec.get("name", "")), values=(
                spec.get("name", ""), spec.get("demand", ""),
                spec.get("priority", "")))

    def _district_selected(self):
        sel = self.district_tree.selection()
        if not sel:
            return
        name = sel[0]
        self._district_current = name
        spec = next((d for d in self.manifest["districts"]
                     if d.get("name") == name), {})
        self.district_name_var.set(name)
        self.district_demand_var.set(str(spec.get("demand", 100)))
        self.district_priority_var.set(str(spec.get("priority", 10)))

    def add_district(self):
        self._district_current = None
        self.district_tree.selection_remove(self.district_tree.selection())
        self.district_name_var.set("")
        self.district_demand_var.set("100")
        self.district_priority_var.set("10")

    def apply_district(self):
        name = self.district_name_var.get().strip()
        if not name:
            messagebox.showerror("Ошибка", "Название района пустое")
            return
        try:
            demand = int(float(self.district_demand_var.get()))
            priority = int(float(self.district_priority_var.get()))
        except ValueError:
            messagebox.showerror("Ошибка", "МВт и приоритет — целые числа")
            return
        spec = {"name": name, "demand": demand, "priority": priority}
        items = self.manifest["districts"]
        if self._district_current:
            for i, d in enumerate(items):
                if d.get("name") == self._district_current:
                    items[i] = spec
                    break
            else:
                items.append(spec)
        else:
            if any(d.get("name") == name for d in items):
                messagebox.showerror("Ошибка", f"Район '{name}' уже добавлен")
                return
            items.append(spec)
        self._district_current = name
        self.reload_districts()
        self.district_tree.selection_set(name)
        self.touch()

    def del_district(self):
        sel = self.district_tree.selection()
        if not sel:
            return
        name = sel[0]
        self.manifest["districts"] = [d for d in self.manifest["districts"]
                                      if d.get("name") != name]
        self.reload_districts()
        self.add_district()
        self.touch()

    def reload_config_values(self):
        tree = self.config_tree
        tree.delete(*tree.get_children())
        for key, value in self.manifest["config"].items():
            tree.insert("", "end", iid=key,
                        values=(key, json.dumps(value, ensure_ascii=False)))

    def _config_selected(self):
        sel = self.config_tree.selection()
        if not sel:
            return
        key = sel[0]
        self.config_key_var.set(key)
        self.config_value_var.set(
            json.dumps(self.manifest["config"][key], ensure_ascii=False))

    def apply_config_value(self):
        key = self.config_key_var.get().strip()
        if not key or key.startswith("_"):
            messagebox.showerror("Ошибка", "Некорректный ключ")
            return
        raw = self.config_value_var.get().strip()
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw  # строка без кавычек
        self.manifest["config"][key] = value
        self.reload_config_values()
        self.config_tree.selection_set(key)
        self.touch()

    def del_config_value(self):
        sel = self.config_tree.selection()
        if not sel:
            return
        self.manifest["config"].pop(sel[0], None)
        self.reload_config_values()
        self.config_key_var.set("")
        self.config_value_var.set("")
        self.touch()

    # ------------------------------------------------------------------
    # Вкладка «Пункты меню»
    # ------------------------------------------------------------------
    def _build_menu_tab(self):
        frame = ttk.Frame(self.tab_menu)
        frame.pack(fill="both", expand=True)
        self.menu_tree = ttk.Treeview(
            frame, columns=("text", "screen_id"), show="headings", height=12)
        self.menu_tree.heading("text", text="Текст кнопки")
        self.menu_tree.heading("screen_id", text="ID экрана")
        self.menu_tree.column("text", width=260)
        self.menu_tree.column("screen_id", width=200)
        self.menu_tree.pack(side="left", fill="both", expand=True,
                            padx=(12, 6), pady=12)
        right = ttk.Frame(frame)
        right.pack(side="left", fill="y", padx=(6, 12), pady=12)
        ttk.Label(right, text="Текст кнопки:").pack(anchor="w")
        self.mi_text_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.mi_text_var, width=28).pack(
            anchor="w", pady=(0, 8))
        ttk.Label(right, text="ID экрана (из скрипта):").pack(anchor="w")
        self.mi_id_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.mi_id_var, width=28).pack(
            anchor="w", pady=(0, 12))
        ttk.Button(right, text="Добавить", command=self.add_menu_item).pack(
            anchor="w", pady=4)
        ttk.Button(right, text="Удалить", command=self.del_menu_item).pack(
            anchor="w", pady=4)
        ttk.Label(right, foreground="#8a97b8", justify="left", text=(
            "Кнопка появится в главном\n"
            "меню игры, если скрипт мода\n"
            "зарегистрировал экран с этим\n"
            "ID (mod.register_screen).\n\n"
            "Скрипт может вызывать\n"
            "mod.add_menu_item сам —\n"
            "этот список альтернатива\n"
            "без кода.")).pack(anchor="w", pady=(16, 0))

    def reload_menu_items(self):
        self.menu_tree.delete(*self.menu_tree.get_children())
        for i, item in enumerate(self.manifest["menu_items"]):
            self.menu_tree.insert("", "end", iid=str(i), values=(
                item.get("text", ""), item.get("screen_id", "")))

    def add_menu_item(self):
        text = self.mi_text_var.get().strip()
        sid = self.mi_id_var.get().strip()
        if not text or not sid:
            messagebox.showerror("Ошибка", "Заполните текст и ID экрана")
            return
        if any(m.get("text") == text for m in self.manifest["menu_items"]):
            messagebox.showerror("Ошибка", "Такая кнопка уже есть")
            return
        self.manifest["menu_items"].append({"text": text, "screen_id": sid})
        self.reload_menu_items()
        self.touch()

    def del_menu_item(self):
        sel = self.menu_tree.selection()
        if not sel:
            return
        index = int(sel[0])
        del self.manifest["menu_items"][index]
        self.reload_menu_items()
        self.touch()

    # ------------------------------------------------------------------
    # Вкладка «Скрипты»
    # ------------------------------------------------------------------
    def _build_scripts_tab(self):
        left = ttk.Frame(self.tab_scripts)
        left.pack(side="left", fill="y", padx=(12, 6), pady=12)
        ttk.Label(left, text="Скрипты мода:").pack(anchor="w")
        self.script_list = tk.Listbox(
            left, bg=FIELD_BG, fg=FG, selectbackground=ACCENT,
            activestyle="none", width=26, height=18, relief="flat",
            highlightthickness=1, highlightbackground=BG2)
        self.script_list.pack(fill="y", expand=True)
        self.script_list.bind("<<ListboxSelect>>", lambda e: self._script_selected())

        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="Новый", command=self.add_script).pack(
            side="left", padx=(0, 4))
        ttk.Button(btns, text="Удалить", command=self.del_script).pack(
            side="left")

        right = ttk.Frame(self.tab_scripts)
        right.pack(side="left", fill="both", expand=True, padx=(6, 12), pady=12)
        top = ttk.Frame(right)
        top.pack(fill="x")
        ttk.Label(top, text="Имя:").pack(side="left")
        self.script_name_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.script_name_var, width=30).pack(
            side="left", padx=6)
        ttk.Label(top, text="Шаблон:").pack(side="left", padx=(18, 4))
        self.template_var = tk.StringVar()
        combo = ttk.Combobox(top, textvariable=self.template_var, state="readonly",
                             values=[name for name, _ in TEMPLATES], width=32)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda e: self._insert_template(combo))
        ttk.Button(top, text="Вставить", command=lambda: self._insert_template(combo)).pack(
            side="left", padx=6)

        self.code = ScrolledText(right, bg="#12162a", fg="#d8e8d8",
                                 insertbackground="#d8e8d8",
                                 font=("Consolas", 11), wrap="none",
                                 undo=True, relief="flat",
                                 highlightthickness=1,
                                 highlightbackground=BG2)
        self.code.pack(fill="both", expand=True, pady=(8, 0))
        self._script_current = None

    # ------------------------------------------------------------------
    # Вкладка «JSON» — манифест целиком, как есть
    # ------------------------------------------------------------------
    def _build_json_tab(self):
        bar = ttk.Frame(self.tab_json)
        bar.pack(fill="x", padx=12, pady=(12, 0))
        ttk.Button(bar, text="Загрузить из модели", command=self.reload_json).pack(
            side="left", padx=(0, 6))
        ttk.Button(bar, text="Применить в модель", command=self.apply_json).pack(
            side="left")
        ttk.Label(self.tab_json, foreground="#8a97b8", text=(
            "Правь JSON-манифест напрямую: добавляй любые ключи. "
            "«Применить в модель» перенесёт их на все вкладки.")).pack(
            anchor="w", padx=12, pady=4)
        self.json_text = ScrolledText(self.tab_json, bg="#12162a",
                                      fg="#d8e0f0", insertbackground="#d8e0f0",
                                      font=("Consolas", 11), wrap="none",
                                      undo=True, relief="flat",
                                      highlightthickness=1,
                                      highlightbackground=BG2)
        self.json_text.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def reload_json(self):
        self._commit_meta()
        self._commit_editor()
        self.json_text.delete("1.0", "end")
        self.json_text.insert("1.0", json.dumps(self.manifest,
                                                ensure_ascii=False, indent=2))

    def apply_json(self):
        try:
            data = json.loads(self.json_text.get("1.0", "end-1c"))
        except ValueError as exc:
            messagebox.showerror("JSON не корректен", str(exc))
            return
        if not isinstance(data, dict):
            messagebox.showerror("Ошибка", "Манифест — JSON-объект {…}")
            return
        merged = default_manifest()
        merged.update(data)
        for key in ("reactor_types", "difficulties", "config"):
            if not isinstance(merged.get(key), dict):
                merged[key] = {}
        for key in ("districts", "menu_items", "scripts"):
            if not isinstance(merged.get(key), list):
                merged[key] = []
        self.manifest = merged
        self._reload_all()
        self.touch()
        self.set_status("Манифест из JSON применён")

    def reload_scripts(self):
        self.script_list.delete(0, "end")
        for script in self.manifest["scripts"]:
            self.script_list.insert("end", script.get("name", "script"))

    def _script_selected(self):
        sel = self.script_list.curselection()
        if not sel:
            return
        self._commit_editor()
        index = sel[0]
        self._script_current = index
        script = self.manifest["scripts"][index]
        self.script_name_var.set(script.get("name", ""))
        self.code.delete("1.0", "end")
        self.code.insert("1.0", script.get("code", ""))

    def _commit_editor(self):
        """Сохранить содержимое редактора в текущий скрипт модели."""
        if self._script_current is None:
            return
        if not (0 <= self._script_current < len(self.manifest["scripts"])):
            return
        script = self.manifest["scripts"][self._script_current]
        script["code"] = self.code.get("1.0", "end-1c")
        new_name = self.script_name_var.get().strip() or "script"
        if new_name != script.get("name"):
            script["name"] = new_name
            self.reload_scripts()
            self.script_list.selection_set(self._script_current)

    def add_script(self):
        self._commit_editor()
        name = f"script_{len(self.manifest['scripts']) + 1}"
        self.manifest["scripts"].append({"name": name, "code": ""})
        self.reload_scripts()
        self.script_list.selection_clear(0, "end")
        self.script_list.selection_set(len(self.manifest["scripts"]) - 1)
        self._script_selected()
        self.touch()

    def del_script(self):
        sel = self.script_list.curselection()
        if not sel:
            return
        del self.manifest["scripts"][sel[0]]
        self._script_current = None
        self.code.delete("1.0", "end")
        self.script_name_var.set("")
        self.reload_scripts()
        self.touch()

    def _insert_template(self, _combo=None):
        name = self.template_var.get()
        choice = next((i for i, (n, _) in enumerate(TEMPLATES) if n == name), -1)
        if choice < 0:
            return
        code = TEMPLATES[choice][1]
        if self._script_current is None:
            self.add_script()
        elif self.code.get("1.0", "end-1c").strip():
            if not messagebox.askyesno(
                    "Вставить шаблон",
                    "Заменить текущий код скрипта шаблоном?"):
                return
        self.code.delete("1.0", "end")
        self.code.insert("1.0", code)
        self._commit_editor()
        self.touch()

    # ------------------------------------------------------------------
    # Проверка манифеста
    # ------------------------------------------------------------------
    def validate(self, show_ok=False):
        self._commit_meta()
        self._commit_editor()
        errors, warnings = [], []
        if not self.manifest.get("name", "").strip():
            errors.append("Пустое название мода (вкладка «Мод»)")
        for tid, info in self.manifest["reactor_types"].items():
            if not REACTOR_ID_RE.match(tid):
                errors.append(f"Некорректный ID реактора: {tid}")
            eff = float(info.get("efficiency", 0))
            if not 0.01 < eff < 0.9:
                warnings.append(f"{tid}: КПД {eff} выглядит странно (0.01..0.9)")
            if float(info.get("thermal_power", 0)) <= 0:
                errors.append(f"{tid}: тепловая мощность должна быть > 0")
        for name, p in self.manifest["difficulties"].items():
            if not name.strip():
                errors.append("Пустое имя сложности")
            if int(p.get("districts", 0)) < 1:
                errors.append(f"Сложность {name}: районов должно быть >= 1")
        for spec in self.manifest["districts"]:
            if not str(spec.get("name", "")).strip():
                errors.append("Район города без названия")
            if int(spec.get("demand", 0)) < 10:
                errors.append(
                    f"Район '{spec.get('name')}': потребление >= 10 МВт")
        for key in self.manifest["config"]:
            if not str(key).strip() or str(key).startswith("_"):
                errors.append(f"Некорректный ключ config: {key!r}")
        declared_screens = set()
        for script in self.manifest["scripts"]:
            code = script.get("code", "")
            if not code.strip():
                warnings.append(f"Скрипт '{script.get('name')}' пустой")
                continue
            try:
                compile(code, script.get("name", "script"), "exec")
            except SyntaxError as exc:
                errors.append("Скрипт '{}':{}: {}".format(
                    script.get("name", "script"), exc.lineno, exc.msg))
            for match in re.finditer(
                    r"""register_screen\(\s*['"]([^'"]+)['"]""", code):
                declared_screens.add(match.group(1))
            for match in re.finditer(
                    r"""add_menu_item\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]+)['"]""",
                    code):
                declared_screens.add(match.group(2))
        for item in self.manifest["menu_items"]:
            sid = item.get("screen_id", "")
            if sid not in declared_screens:
                warnings.append(
                    f"Кнопка '{item.get('text')}': скрипты не регистрируют "
                    f"экран '{sid}' — кнопка не появится")
        if errors:
            self.set_status("Ошибки: " + "; ".join(errors[:3]), error=True)
            if show_ok:
                messagebox.showerror("Проверка манифеста",
                                     "Ошибки:\n- " + "\n- ".join(errors) +
                                     ("\n\nПредупреждения:\n- " +
                                      "\n- ".join(warnings) if warnings else ""))
            return False
        if show_ok:
            msg = "Манифест в порядке."
            if warnings:
                msg += "\n\nПредупреждения:\n- " + "\n- ".join(warnings)
            messagebox.showinfo("Проверка манифеста", msg)
        self.set_status("Манифест корректен" +
                        (f" (предупреждений: {len(warnings)})" if warnings else ""))
        return True

    # ------------------------------------------------------------------
    # Файловые операции
    # ------------------------------------------------------------------
    def _confirm_discard(self):
        if not self.dirty:
            return True
        answer = messagebox.askyesno(
            "Несохранённые изменения",
            "Есть несохранённые изменения. Выйти без сохранения?")
        return bool(answer)

    def new_mod(self):
        if not self._confirm_discard():
            return
        self.manifest = default_manifest()
        self.path = None
        self.dirty = False
        self._reactor_current = None
        self._diff_current = None
        self._script_current = None
        self.code.delete("1.0", "end")
        self.script_name_var.set("")
        self._reload_all()
        self.add_reactor()
        self.add_diff()
        self._update_title()
        self.set_status("Новый мод создан. Заполни «Мод», добавь содержимое, "
                        "сохрани как .rm (Ctrl+S).")

    def open_rm(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="Открыть мод .rm",
            filetypes=[("Моды РБМК", "*.rm"), ("Все файлы", "*.*")])
        if not path:
            return
        self.load_from_file(path)

    def load_from_file(self, path):
        try:
            if path.lower().endswith(".json"):
                with open(path, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
            else:
                with open(path, "rb") as f:
                    manifest = unpack_blob(f.read())
        except Exception as exc:
            messagebox.showerror("Ошибка открытия", str(exc))
            return
        merged = default_manifest()
        merged.update(manifest)
        merged.setdefault("menu_items", [])
        merged.setdefault("scripts", [])
        self.manifest = merged
        self.path = path if path.lower().endswith(".rm") else None
        self.dirty = False
        self._reactor_current = None
        self._diff_current = None
        self._script_current = None
        self._reload_all()
        self._update_title()
        self.set_status(f"Загружено: {os.path.basename(path)}")

    def save_rm(self):
        if not self.path:
            return self.save_rm_as()
        return self._write_rm(self.path)

    def save_rm_as(self):
        suggested = re.sub(r"[^\w\-]+", "_",
                           self.manifest.get("name", "mod").strip()) + ".rm"
        path = filedialog.asksaveasfilename(
            title="Сохранить мод", defaultextension=".rm",
            initialfile=suggested or "mod.rm",
            filetypes=[("Моды РБМК", "*.rm"), ("Все файлы", "*.*")])
        if not path:
            return False
        self.path = path
        return self._write_rm(path)

    def _write_rm(self, path):
        if not self.validate():
            return False
        try:
            with open(path, "wb") as f:
                f.write(pack_manifest(self.manifest))
        except OSError as exc:
            messagebox.showerror("Ошибка записи", str(exc))
            return False
        self.dirty = False
        self._update_title()
        size_kb = os.path.getsize(path) / 1024
        self.set_status(f"Сохранено: {os.path.basename(path)} "
                        f"({size_kb:.1f} КБ)")
        return True

    def export_json(self):
        path = filedialog.asksaveasfilename(
            title="Экспорт манифеста", defaultextension=".json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        self._commit_meta()
        self._commit_editor()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.manifest, f, ensure_ascii=False, indent=2)
        self.set_status(f"Манифест экспортирован: {path}")

    def export_open_mod(self):
        """Сохранить как открытый мод Mods/<имя>/Config.json (без скриптов)."""
        if not self.validate():
            return
        if self.manifest["scripts"]:
            if not messagebox.askyesno(
                    "Открытый мод",
                    "В открытом моде скрипты не выполняются — они будут\n"
                    "исключены из Config.json. Продолжить?"):
                return
        base = filedialog.askdirectory(title="Куда положить папку Mods")
        if not base:
            return
        safe = re.sub(r"[^\w\-]+", "_", self.manifest.get("name", "mod").strip())
        target = os.path.join(base, "Mods", safe)
        data = {k: v for k, v in self.manifest.items() if k != "scripts"}
        try:
            os.makedirs(target, exist_ok=True)
            with open(os.path.join(target, "Config.json"), "w",
                      encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as exc:
            messagebox.showerror("Ошибка экспорта", str(exc))
            return
        self.set_status(f"Открытый мод: {target} (загрузится автоматически)")

    # ------------------------------------------------------------------
    # Запуск игры с модом
    # ------------------------------------------------------------------
    def run_with_mod(self):
        if not self.validate():
            return
        game = self.cfg.get("game_path", "")
        if not game or not os.path.exists(game):
            self.pick_game_path()
            game = self.cfg.get("game_path", "")
        if not game or not os.path.exists(game):
            self.set_status("Не найден RBMK.exe или main.py — задай путь "
                            "в меню «Мод».", error=True)
            return
        # Сохраняем .rm, чтобы игре отдать файл на диске
        if self.dirty or not self.path:
            if not self.path:
                self.path = os.path.join(
                    os.path.dirname(os.path.abspath(game)),
                    "_modcreator_test.rm")
            if not self._write_rm(self.path):
                return
        if game.lower().endswith(".py"):
            cmd = [sys.executable, game, "--Mod", self.path]
        else:
            cmd = [game, "--Mod", self.path]
        try:
            subprocess.Popen(cmd, cwd=os.path.dirname(os.path.abspath(game)))
        except OSError as exc:
            messagebox.showerror("Запуск не удался", str(exc))
            return
        self.set_status(f"Игра запущена с модом {os.path.basename(self.path)}")

    # ------------------------------------------------------------------
    def about(self):
        messagebox.showinfo(
            "RBMK Mod Creator",
            "Редактор модов игры РБМК.\n\n"
            "Закрытый мод (.rm) — бинарный файл: реакторы, сложности,\n"
            "пункты меню и Python-скрипты (свои экраны).\n"
            "Запуск: RBMK.exe --Mod мод.rm  (или python main.py --Mod мод.rm)\n\n"
            "Открытый мод — Mods/<имя>/Config.json рядом с игрой,\n"
            "загружается сам (только данные, без скриптов).\n\n"
            "Файл формата .rm версии 1 (magic RBMKMOD1, zlib-JSON).")

    def on_close(self):
        if self._confirm_discard():
            self._save_cfg()
            self.destroy()


def main():
    app = App()
    # Открыть файл из командной строки: ModCreator.py mod.rm
    if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        app.load_from_file(sys.argv[1])
    else:
        app.new_mod()
    app.mainloop()


if __name__ == "__main__":
    main()
