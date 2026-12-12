"""
Система модов РБМК.

Два типа модов:

1. Открытый мод — папка Mods/<имя>/Config.json рядом с exe (или с исходниками).
   Только данные: новые реакторы и сложности.

2. Закрытый мод — бинарный файл .rm, загружается при запуске:
       RBMK.exe --Mod путь/мод.rm
       python main.py --Mod mod.rm
   Может добавлять не только данные, но и код: новые пункты меню и экраны.

Формат .rm (версия 1):
    magic   8 байт  b"RBMKMOD1"
    version 1 байт  = 1
    comp    1 байт  = 1 (zlib)
    len     4 байта uint32 LE — длина полезной нагрузки
    payload <len>   zlib-сжатый JSON-манифест (utf-8)

Манифест:
{
  "name": str, "author": str, "version": str, "description": str,
  "reactor_types": { "<id>": {параметры типа} },
  "difficulties": { "<ИМЯ>": {"ignore_timeout", "heat_mult",
                              "districts", "demand_mult", "hold_time"} },
  "districts": [ {"name": str, "demand": МВт, "priority": int} ],
  "config": { "<КЛЮЧ_config>": значение },   # любая константа config.py
  "menu_items": [ {"text": str, "screen_id": str} ],
  "scripts": [ {"name": str, "code": str} ]   # только для закрытых модов
}

Скрипты выполняются в момент загрузки и получают объект `mod` (ModApi):
    mod.add_reactor_type(type_id, **params)
    mod.add_difficulty(name, **params)
    mod.add_district(name, demand, priority)
    mod.set_config(**values)
    mod.add_menu_item(text, screen_id)
    mod.register_screen(screen_id, factory)   # factory(game) -> экран
    mod.data                                  # хранилище состояния скрипта

Пространство имён скрипта содержит: mod, config, menus, mods.

Интерфейс модового экрана — объект, который возвращает factory(game):
    build()                 — необязательный, вызывается при открытии
    handle_event(event)     — события pygame (можно пропускать)
    update(dt, pos)         — каждый кадр, dt — секунды, pos — курсор
    draw(surface, fonts)    — отрисовка кадра
Ошибка в любом методе не роняет игру (пишется в консоль).
ESC на модовом экране возвращает в главное меню.
"""

import json
import os
import struct
import sys
import zlib

import config

MAGIC = b"RBMKMOD1"
VERSION = 1

# Реестры, которые читает игра
MENU_ITEMS = []   # [(text, screen_id)] — доп. кнопки главного меню
SCREENS = {}      # screen_id -> factory(game)
LOADED = []       # [{"name", "kind", "path"}] — список загруженных модов


def base_dir():
    """
    Каталог программы: рядом с exe (Nuitka/PyInstaller) или с исходниками.

    Важно: в Nuitka onefile sys.frozen == False, а sys.executable указывает
    на временную папку распаковки (удаляется при выходе). Настоящий путь exe
    лежит в sys.argv[0].
    """
    if sys.argv and sys.argv[0]:
        exe = os.path.abspath(sys.argv[0])
        if os.path.isfile(exe):
            return os.path.dirname(exe)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def mods_dir():
    return os.path.join(base_dir(), "Mods")


# ----------------------------------------------------------------------
# Реестры
# ----------------------------------------------------------------------
def add_menu_item(text, screen_id):
    text = str(text).strip()
    screen_id = str(screen_id).strip()
    if not text or not screen_id:
        return False
    if any(t == text for t, _ in MENU_ITEMS):
        return False
    MENU_ITEMS.append((text, screen_id))
    return True


def register_screen(screen_id, factory):
    if not screen_id or not callable(factory):
        return False
    SCREENS[screen_id] = factory
    return True


# ----------------------------------------------------------------------
# Применение контента манифеста
# ----------------------------------------------------------------------
def _apply_reactor_type(type_id, params):
    """Добавить тип реактора в config.REACTOR_TYPES. Первый победил."""
    type_id = str(type_id).strip()
    if not type_id or type_id in config.REACTOR_TYPES:
        return False
    p = params if isinstance(params, dict) else {}
    try:
        info = {
            "name": str(p.get("name", type_id)),
            "thermal_power": float(p.get("thermal_power", 2000.0)),
            "efficiency": float(p.get("efficiency", 0.30)),
            "heat_generation": float(p.get("heat_generation", 0.14)),
            "cooling_rate": float(p.get("cooling_rate", 0.27)),
            "void_strength": float(p.get("void_strength", 0.0)),
            "rod_speed": float(p.get("rod_speed", 2.2)),
            "coolant_use": float(p.get("coolant_use", 1.0)),
            "scram_speed": float(p.get("scram_speed", 16.0)),
            "price": int(p.get("price", 5000)),
            "desc": str(p.get("desc", "Реактор из мода.")),
        }
    except (TypeError, ValueError):
        return False
    config.REACTOR_TYPES[type_id] = info
    return True


def _apply_difficulty(name, params):
    """Добавить сложность: параметры оператора (menus) и город (config)."""
    import menus  # поздний импорт — избегаем циклической зависимости
    name = str(name).strip()
    if not name:
        return False
    p = params if isinstance(params, dict) else {}
    base = menus.DIFFICULTY_PARAMS["НОРМАЛЬНАЯ"]
    try:
        menus.DIFFICULTY_PARAMS[name] = {
            "ignore_timeout": int(p.get("ignore_timeout", base["ignore_timeout"])),
            "heat_mult": float(p.get("heat_mult", base["heat_mult"])),
        }
        config.CITY_DIFFICULTY[name] = {
            "districts": int(p.get("districts", 6)),
            "demand_mult": float(p.get("demand_mult", 1.0)),
            "hold_time": float(p.get("hold_time", 45)),
        }
    except (TypeError, ValueError):
        return False
    if name not in menus.DIFFICULTIES:
        menus.DIFFICULTIES.append(name)
    return True


def _apply_district(spec):
    """Добавить район города в пул config.DISTRICTS (name, demand, priority)."""
    if not isinstance(spec, dict):
        return False
    name = str(spec.get("name", "")).strip()
    if not name:
        return False
    if any(d[0] == name for d in config.DISTRICTS):
        return False
    try:
        demand = int(float(spec.get("demand", 100)))
        priority = int(float(spec.get("priority", len(config.DISTRICTS) + 1)))
    except (TypeError, ValueError):
        return False
    config.DISTRICTS.append((name, max(10, demand), priority))
    return True


# Конфиг можно менять не весь: защита от поломки окна и рекурсии
CONFIG_DENY = {"DISTRICTS", "REACTOR_TYPES", "CITY_DIFFICULTY",
               "CITY_DIFFICULTY_DEFAULT", "SCREEN_WIDTH", "SCREEN_HEIGHT"}


def _apply_config_overrides(values):
    """Переопределить константы config (частота сети, экономика и т.п.)."""
    if not isinstance(values, dict):
        return
    for key, value in values.items():
        key = str(key)
        if not key or key.startswith("_") or key in CONFIG_DENY:
            continue
        current = getattr(config, key, None)
        try:
            if isinstance(current, bool):
                value = bool(value)
            elif isinstance(current, int):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
        except (TypeError, ValueError):
            continue
        setattr(config, key, value)


def apply_manifest(manifest):
    """Применить данные манифеста (реакторы, сложности, районы, config, меню)."""
    if not isinstance(manifest, dict):
        return
    for tid, params in (manifest.get("reactor_types") or {}).items():
        _apply_reactor_type(tid, params)
    for name, params in (manifest.get("difficulties") or {}).items():
        _apply_difficulty(name, params)
    for spec in manifest.get("districts") or []:
        _apply_district(spec)
    _apply_config_overrides(manifest.get("config"))
    for item in manifest.get("menu_items") or []:
        if isinstance(item, dict):
            add_menu_item(item.get("text", ""), item.get("screen_id", ""))


# ----------------------------------------------------------------------
# API для скриптов закрытых модов
# ----------------------------------------------------------------------
class ModApi:
    """Объект `mod`, доступный скриптам внутри .rm."""

    def __init__(self, manifest):
        self.manifest = manifest
        self.data = {}  # свободное хранилище для скриптов

    def add_reactor_type(self, type_id, **params):
        return _apply_reactor_type(type_id, params)

    def add_difficulty(self, name, **params):
        return _apply_difficulty(name, params)

    def add_district(self, name, demand=100, priority=None):
        spec = {"name": name, "demand": demand}
        if priority is not None:
            spec["priority"] = priority
        return _apply_district(spec)

    def set_config(self, values=None, **kwargs):
        merged = dict(values or {})
        merged.update(kwargs)
        _apply_config_overrides(merged)
        return True

    def add_menu_item(self, text, screen_id):
        return add_menu_item(text, screen_id)

    def register_screen(self, screen_id, factory):
        return register_screen(screen_id, factory)


class ModScreen:
    """
    Базовый класс экрана мода. Наследуйтесь и переопределяйте методы:
        build(), handle_event(event), update(dt, pos), draw(surface, fonts)
    self.game — объект игры (screen, settings, reactors, city, fonts ...).
    """

    def __init__(self, game):
        self.game = game

    def build(self):
        pass

    def handle_event(self, event):
        pass

    def update(self, dt, pos):
        pass

    def draw(self, surface, fonts):
        pass

    def back(self):
        """Вернуться в главное меню."""
        self.game.close_mod_screen()


def run_scripts(manifest, source_path):
    """Выполнить Python-скрипты из манифеста закрытого мода."""
    api = ModApi(manifest)
    for script in manifest.get("scripts") or []:
        if not isinstance(script, dict):
            continue
        name = str(script.get("name", "script"))
        code = str(script.get("code", ""))
        if not code.strip():
            continue
        namespace = {
            "mod": api,
            "mods": sys.modules[__name__],  # доступ к mods.ModScreen и реестрам
            "config": config,
            "__name__": "rbmk_mod_script",
            "__file__": source_path,
        }
        try:
            import menus  # поздний импорт — кнопки, настройки, сложности
            namespace["menus"] = menus
        except ImportError:
            pass
        try:
            compiled = compile(code, f"{os.path.basename(source_path)}:{name}", "exec")
            exec(compiled, namespace)
        except Exception as exc:  # мод не должен ронять игру
            print(f"[RBMK] Скрипт '{name}' мода {source_path}: ошибка: {exc}")


# ----------------------------------------------------------------------
# Формат .rm: упаковка и распаковка
# ----------------------------------------------------------------------
def pack(manifest):
    """Собрать бинарный .rm из манифеста."""
    payload = zlib.compress(
        json.dumps(manifest, ensure_ascii=False).encode("utf-8"), 9)
    return MAGIC + bytes([VERSION, 1]) + struct.pack("<I", len(payload)) + payload


def unpack(blob):
    """Разобрать бинарный .rm, вернуть манифест (dict)."""
    if len(blob) < 14 or blob[:8] != MAGIC:
        raise ValueError("неверный файл .rm (нет сигнатуры RBMKMOD1)")
    version = blob[8]
    compression = blob[9]
    if version != VERSION:
        raise ValueError(f"неподдерживаемая версия .rm: {version}")
    (payload_len,) = struct.unpack_from("<I", blob, 10)
    payload = blob[14:14 + payload_len]
    if len(payload) != payload_len:
        raise ValueError("файл .rm обрезан")
    if compression == 1:
        payload = zlib.decompress(payload)
    elif compression != 0:
        raise ValueError(f"неизвестный метод сжатия: {compression}")
    manifest = json.loads(payload.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("манифест .rm должен быть JSON-объектом")
    return manifest


def load_rm(path):
    with open(path, "rb") as f:
        return unpack(f.read())


# ----------------------------------------------------------------------
# Загрузка всех модов
# ----------------------------------------------------------------------
def load_mods(cli_rm_paths=None):
    """
    Загрузить открытые моды из Mods/ и закрытые из переданных путей.
    Возвращает список LOADED.
    """
    MENU_ITEMS.clear()
    SCREENS.clear()
    LOADED.clear()

    # --- Открытые моды: Mods/<имя>/Config.json ---
    folder = mods_dir()
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            cfg = os.path.join(folder, name, "Config.json")
            if not os.path.isfile(cfg):
                continue
            try:
                with open(cfg, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
                apply_manifest(manifest)
                LOADED.append({
                    "name": str(manifest.get("name", name)),
                    "kind": "open",
                    "path": cfg,
                })
                print(f"[RBMK] Открытый мод загружен: {name}")
            except (ValueError, OSError) as exc:
                print(f"[RBMK] Мод {cfg} не загружен: {exc}")

    # --- Закрытые моды: --Mod file.rm (можно несколько) ---
    for path in cli_rm_paths or []:
        try:
            manifest = load_rm(path)
            apply_manifest(manifest)
            run_scripts(manifest, path)
            LOADED.append({
                "name": str(manifest.get("name", os.path.basename(path))),
                "kind": "rm",
                "path": path,
            })
            print(f"[RBMK] Закрытый мод загружен: {path}")
        except Exception as exc:
            print(f"[RBMK] Мод {path} не загружен: {exc}")

    return LOADED
