"""
Константы и настройки игры РБМК-1000
"""

# === Окно ===
SCREEN_WIDTH = 1600
SCREEN_HEIGHT = 900
FPS = 60
TITLE = "РБМК-1000 — Управление реактором"

# === Цвета ===
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GRAY = (80, 80, 80)
DARK_GRAY = (40, 40, 40)
LIGHT_GRAY = (180, 180, 180)
RED = (220, 40, 40)
GREEN = (40, 180, 40)
YELLOW = (220, 220, 40)
BLUE = (40, 80, 220)
ORANGE = (220, 140, 40)
CYAN = (40, 200, 200)
DARK_BLUE = (10, 20, 60)
BROWN = (120, 80, 40)
LIGHT_GREEN = (100, 220, 100)

# === Шрифты ===
FONT_NAME = None
FONT_TITLE = 60
FONT_HEADING = 36
FONT_BODY = 24
FONT_SMALL = 18
FONT_TINY = 14
FONT_LARGE = 48

# === Звуки ===
SOUND_ENABLED = True
VOLUME_MASTER = 0.7
VOLUME_MUSIC = 0.5

# === Реактор ===
MAX_TEMPERATURE = 1000
SAFE_TEMPERATURE = 600
OPTIMAL_TEMPERATURE = 300
MIN_TEMPERATURE = 50

MAX_POWER = 100
OPTIMAL_POWER = 70

MAX_CONTROL_RODS = 168
ROD_SPEED = 2.0

MAX_COOLANT = 100
MIN_COOLANT_CRITICAL = 15

COOLANT_FLOW_NORMAL = 1.0
COOLANT_FLOW_CRITICAL = 0.3

HEAT_GENERATION_BASE = 0.15
COOLING_RATE = 0.25

# === Энергоблок и турбогенератор ===
THERMAL_POWER_MAX = 3200.0     # МВт тепловой мощности при 100 %
TURBINE_EFFICIENCY = 0.31      # КПД турбогенератора
TURBINE_LAG = 4.0              # инерция раскрутки турбины, сек
TURBINE_MIN_PRESSURE = 4.0     # МПа — минимальное давление пара
TURBINE_MIN_TEMP = 50.0        # °C — минимальная температура пара
TURBINE_MIN_COOLANT = 5.0      # % — минимальный уровень теплоносителя
TURBINE_MAX_TEMP = 950.0       # °C — аварийный останов турбины
TURBINE_MAX_PRESSURE = 16.0    # МПа — аварийный останов турбины
TURBINE_RESTART_TIME = 10.0    # сек восстановления после останова
SCRAM_ROD_SPEED = 12.0         # стержней в секунду при АЗ-5
MAX_REACTORS = 4               # максимум энергоблоков на площадке

# === Типы реакторов ===
# thermal_power — тепловая мощность при 100 %, МВт
# efficiency — КПД турбогенератора
# heat_generation / cooling_rate — интенсивность нагрева и охлаждения
# void_strength — паровой коэффициент: >0 разгон при потере теплоносителя,
#                 <0 самозащита (ВВЭР), 0 — нейтральный (БН)
# rod_speed — скорость стержней СУЗ, coolant_use — расход теплоносителя
# scram_speed — скорость ввода стержней при АЗ-5
# price — стоимость разблокировки в кредитах (0 — доступен сразу)
DEFAULT_REACTOR_TYPE = "rbmk1000"

REACTOR_TYPES = {
    "rbmk1000": {
        "name": "РБМК-1000",
        "thermal_power": 3200.0,
        "efficiency": 0.31,
        "heat_generation": 0.15,
        "cooling_rate": 0.25,
        "void_strength": 0.35,
        "rod_speed": 2.0,
        "coolant_use": 1.0,
        "scram_speed": 12.0,
        "price": 0,
        "desc": "Канальный. Положительный паровой коэффициент.",
    },
    "rbmk1500": {
        "name": "РБМК-1500",
        "thermal_power": 4800.0,
        "efficiency": 0.31,
        "heat_generation": 0.19,
        "cooling_rate": 0.30,
        "void_strength": 0.45,
        "rod_speed": 2.2,
        "coolant_use": 1.25,
        "scram_speed": 12.0,
        "price": 2500,
        "desc": "Мощный канальный. Очень опасен при потере воды.",
    },
    "rbmk1000m": {
        "name": "РБМК-1000М",
        "thermal_power": 3400.0,
        "efficiency": 0.32,
        "heat_generation": 0.15,
        "cooling_rate": 0.28,
        "void_strength": 0.12,
        "rod_speed": 2.4,
        "coolant_use": 1.0,
        "scram_speed": 18.0,
        "price": 3000,
        "desc": "Модернизированный. Снижен паровой коэффициент.",
    },
    "vver440": {
        "name": "ВВЭР-440",
        "thermal_power": 2400.0,
        "efficiency": 0.33,
        "heat_generation": 0.12,
        "cooling_rate": 0.28,
        "void_strength": -0.10,
        "rod_speed": 2.5,
        "coolant_use": 0.8,
        "scram_speed": 18.0,
        "price": 1500,
        "desc": "Корпусной. Отрицательный паровой коэффициент.",
    },
    "bn600": {
        "name": "БН-600",
        "thermal_power": 2200.0,
        "efficiency": 0.39,
        "heat_generation": 0.10,
        "cooling_rate": 0.24,
        "void_strength": 0.0,
        "rod_speed": 3.0,
        "coolant_use": 0.7,
        "scram_speed": 25.0,
        "price": 4000,
        "desc": "Быстрый натриевый. Высокий КПД, стабилен.",
    },
    "vver1000": {
        "name": "ВВЭР-1000",
        "thermal_power": 3200.0,
        "efficiency": 0.33,
        "heat_generation": 0.14,
        "cooling_rate": 0.30,
        "void_strength": -0.12,
        "rod_speed": 2.5,
        "coolant_use": 1.0,
        "scram_speed": 20.0,
        "price": 6000,
        "desc": "Корпусной повышенной мощности. Безопасный.",
    },
    "DNR-5000": {
        "name": "Debu's Nuclear Reactor 5000",
        "thermal_power": 5400,
        "efficiency": 0.45,
        "heat_generation": 0.25,
        "cooling_rate": 0.45,
        "void_strength": 1.05,
        "rod_speed": 5.9,
        "coolant_use": 2.0,
        "scram_speed": 35.0,
        "price": 10000,
        "desc": "Атомная квантовая машина",
    },
        "DNR-10000": {
        "name": "Debu's Nuclear Reactor 10.000",
        "thermal_power": 7000,
        "efficiency": 0.75,
        "heat_generation": 0.35,
        "cooling_rate": 0.75,
        "void_strength": 2.55,
        "rod_speed": 10.0,
        "coolant_use": 5.0,
        "scram_speed": 50.0,
        "price": 30000,
        "desc": "РЯКС - Реактор Ядерный Канальный Сильный 9000",
    },
        "DNR-99999": {
        "name": "Debu's Nuclear Reactor 99.999",
        "thermal_power": 9999,
        "efficiency": 1.80,
        "heat_generation": 0.57,
        "cooling_rate": 2.08,
        "void_strength": 7.55,
        "rod_speed": 40.0,
        "coolant_use": 10.0,
        "scram_speed": 140.0,
        "price": 50000,
        "desc": "АТОМНАЯ УНИЧТОЖИТЕЛЬНАЯ ЭНЕРГИЧНАЯ КАНАЛЬНАЯ МАШИНА",
    },

}

# === Город и энергосистема ===
# Базовый пул районов: (название, базовое потребление МВт, приоритет 1 — самый важный)
# Сложность выбирает количество районов и масштабирует их потребление.
DISTRICTS = [
    ("ЦЕНТР", 169, 5),
    ("ПРОМЗОНА", 180, 6),
    ("ЖИЛОЙ МАССИВ", 250, 3),
    ("БОЛЬНИЦА", 240, 1),
    ("ВОКЗАЛ", 70, 4),
    ("ЗАВОД", 500, 7),
    ("ВОДОЗАБОР", 700, 2),
    ("ТЕПЛОСЕТЬ", 700, 8),
    ("АТОМНАЯ ПРОМЫШЛЕННОСТЬ", 1200, 9),
    ("ЛАБОРАТОРИЯ DEBU8", 8000, 10),
]

# Профиль города по сложности:
# districts — сколько районов запитывать, demand_mult — множитель потребления,
# hold_time — конкретное время удержания всех районов в секундах.
CITY_DIFFICULTY = {
    "IS-SO-EASY": {"districts": 8, "demand_mult": 0.25, "hold_time": 10},
    "ЛЁГКАЯ":     {"districts": 4, "demand_mult": 0.70, "hold_time": 10},
    "НОРМАЛЬНАЯ": {"districts": 6, "demand_mult": 1.00, "hold_time": 35},
    "СЛОЖНАЯ":    {"districts": 8, "demand_mult": 1.30, "hold_time": 50},
    "UNREAL":     {"districts": 9, "demand_mult": 2.00, "hold_time": 75},
    "CASCADE":    {"districts": 10, "demand_mult": 2.50, "hold_time": 128}
}
CITY_DIFFICULTY_DEFAULT = "НОРМАЛЬНАЯ"

CITY_VOLTAGE_KV = 400
CITY_SCORE_PER_SECOND = 2.0    # очков за каждый запитанный район в секунду
CITY_TOTAL_DEMAND = sum(d[1] for d in DISTRICTS)   # справочно: весь пул


def city_profile(difficulty=None):
    """
    Профиль городской нагрузки для сложности.
    Возвращает (specs, total_demand, hold_time), где specs — список
    (название, потребление МВт, приоритет) для выбранных районов.
    """
    params = CITY_DIFFICULTY.get(
        difficulty, CITY_DIFFICULTY[CITY_DIFFICULTY_DEFAULT])
    count = max(1, min(len(DISTRICTS), int(params["districts"])))
    mult = float(params["demand_mult"])
    hold_time = float(params["hold_time"])

    # Берём самые важные районы (по приоритету), порядок пула сохраняем
    chosen = sorted(DISTRICTS, key=lambda d: d[2])[:count]
    specs = []
    for name, demand, priority in chosen:
        scaled = max(10, int(round(demand * mult / 10.0)) * 10)
        specs.append((name, scaled, priority))
    total = sum(s[1] for s in specs)
    return specs, total, hold_time

GRID_NOMINAL_FREQ = 50.0       # Гц
GRID_MIN_FREQ = 48.0           # Гц — порог подчастотной защиты
GRID_MAX_FREQ = 52.0           # Гц
GRID_TRIP_TIME = 10.0          # сек под частотой ниже нормы до отключения
GRID_BLACKOUT_TIME = 15.0      # сек блокировки фидеров после аварии

# === Таймер бездействия ===
IGNORE_TIMEOUT = 25
WARNING_TIME = 5

# === Игровой процесс ===
SCORE_PER_SECOND = 1
SURVIVAL_TIME_BONUS = 10

# === Экономика ===
CREDITS_PER_SCORE = 1          # кредитов за одно очко смены
WIN_CREDITS_BONUS = 500        # бонус за успешное энергоснабжение города

# === Меню ===
MENU_BUTTON_HEIGHT = 50
MENU_BUTTON_WIDTH = 300
MENU_BUTTON_MARGIN = 15
MENU_BUTTON_Y_START = 120
