"""
Симуляция энергетических реакторов: РБМК, ВВЭР, БН.
Физическая модель учитывает паровой коэффициент выбранного типа.
"""

import config


class Reactor:
    """Физическая модель энергетического реактора."""

    def __init__(self, block_id=1, type_id=config.DEFAULT_REACTOR_TYPE):
        self.block_id = block_id
        self.type_id = type_id if type_id in config.REACTOR_TYPES \
            else config.DEFAULT_REACTOR_TYPE
        self.type_info = config.REACTOR_TYPES[self.type_id]
        self.type_name = self.type_info["name"]
        self.reset()

    def reset(self):
        """Сброс к начальному состоянию (запуск реактора)."""
        self.rods = config.MAX_CONTROL_RODS * 0.6  # стержней вставлено
        self.power = 30.0                           # % мощности
        self.temperature = 250.0                    # °C
        self.coolant = 80.0                         # % уровня теплоносителя
        self.pump_speed = 50.0                      # % скорости насосов
        self.scram_active = False                   # АЗ-5 активна
        self.scram_cooldown = 0                     # перезарядка АЗ-5 (сек)
        self.difficulty = 1.0                       # нарастающая сложность
        self.heat_mult = 1.0                        # множитель нагрева (сложность игры)
        self.survival_time = 0.0                    # выжито секунд
        self.score = 0                              # очки
        self.pressure = 6.0                         # МПа — давление в контуре
        self.energy_output = 0.0                    # выработано электроэнергии, МВт·ч
        self.explosion = False                      # взорван?
        self.meltdown = False                       # расплавление?
        self.warnings = []                          # список предупреждений

        # Турбогенератор и связь с энергосистемой
        self.thermal_mw = 0.0                       # тепловая мощность, МВт
        self.turbine_output = 0.0                   # электрическая мощность, МВт
        self.turbine_ready = False                  # параметры пара в норме
        self.turbine_tripped = False                # турбина остановлена защитой
        self.turbine_trip_timer = 0.0               # время восстановления
        self.grid_connected = False                 # генератор подключён к сети

        # Внимание оператора — у каждого блока своё
        self.attention = 100.0
        self.ignore_timeout = config.IGNORE_TIMEOUT
        self.attention_rate = 100.0 / max(1, self.ignore_timeout)
        self.unattended_time = 0.0

    def _reactivity(self):
        """Расчет реактивности: 0 = выключен, 1 = полный выход на мощность."""
        withdrawn = 1.0 - (self.rods / config.MAX_CONTROL_RODS)
        return max(0.0, min(1.0, withdrawn))

    def _void_coefficient(self):
        """
        Паровой коэффициент выбранного типа.
        У РБМК он положительный: мало воды — реактивность растёт.
        У ВВЭР отрицательный: потеря теплоносителя глушит реактор.
        У БН нейтральный.
        """
        strength = self.type_info["void_strength"]
        if self.coolant < 40.0:
            return (1.0 - self.coolant / 40.0) * strength
        return 0.0

    def update(self, dt):
        """
        Обновление физики реактора.
        dt — дельта в секундах.
        """
        if self.explosion:
            return

        # --- Нарастание сложности ---
        self.survival_time += dt
        self.difficulty = 1.0 + self.survival_time * 0.005  # +0.5% в секунду
        self.score = int(self.survival_time * config.SCORE_PER_SECOND)

        # --- Внимание оператора ---
        # Пульт один: пока оператор занят другим блоком, этот остаётся без присмотра.
        if self.attention > 0.0:
            self.attention = max(0.0, self.attention - self.attention_rate * dt)
        else:
            self.unattended_time += dt
            # Стержни самопроизвольно извлекаются, теплоноситель уходит.
            self.rods = max(0.0, self.rods - (4.0 + self.unattended_time) * dt)
            self.coolant = max(0.0, self.coolant - 1.2 * dt)
            self.temperature += self.unattended_time * 2.0 * dt

        # --- АЗ-5: стержни входят в активную зону с конечной скоростью ---
        if self.scram_active:
            self.rods = min(config.MAX_CONTROL_RODS,
                            self.rods + self.type_info["scram_speed"] * dt)
            self.scram_cooldown -= dt
            if self.scram_cooldown <= 0:
                self.scram_cooldown = 0.0
                self.scram_active = False

        # --- Реактивность ---
        base_reactivity = self._reactivity()
        void = self._void_coefficient()
        total_reactivity = max(0.0, min(base_reactivity + void, 1.2))

        # --- Целевая мощность ---
        target_power = total_reactivity * config.MAX_POWER * self.difficulty
        target_power = min(target_power, 200.0)  # предел (переход на сверхмощность)

        # --- Мощность (инерция ~1 сек) ---
        response = 1.0
        self.power += (target_power - self.power) * response * dt
        self.power = max(0.0, self.power)

        # --- Нагрев ---
        heat_gen = (self.power * self.type_info["heat_generation"]
                    * self.difficulty * self.heat_mult)

        # --- Охлаждение ---
        coolant_ratio = self.coolant / config.MAX_COOLANT
        flow_mult = config.COOLANT_FLOW_CRITICAL if self.coolant < config.MIN_COOLANT_CRITICAL else config.COOLANT_FLOW_NORMAL
        cooling = (self.pump_speed / 100.0 * self.type_info["cooling_rate"]
                   * coolant_ratio * flow_mult * max(1.0, self.temperature - 20))

        # --- Температура ---
        self.temperature += (heat_gen - cooling) * dt
        self.temperature = max(20.0, self.temperature)  # не ниже комнатной

        # --- Давление ---
        self.pressure = 6.0 + (self.temperature - 250) * 0.008
        if self.coolant < 20.0:
            self.pressure += (20.0 - self.coolant) * 0.1

        # --- Расход теплоносителя ---
        consumption = (self.pump_speed / 100.0) * 0.8 \
            * self.difficulty * self.type_info["coolant_use"]
        self.coolant -= consumption * dt
        self.coolant = max(0.0, min(config.MAX_COOLANT, self.coolant))

        # --- Турбогенератор ---
        self.thermal_mw = self.power / 100.0 * self.type_info["thermal_power"]
        self.turbine_ready = (
            config.TURBINE_MIN_PRESSURE <= self.pressure <= config.TURBINE_MAX_PRESSURE
            and config.TURBINE_MIN_TEMP <= self.temperature <= config.TURBINE_MAX_TEMP
            and self.coolant >= config.TURBINE_MIN_COOLANT
        )
        if self.turbine_tripped:
            if self.turbine_ready:
                self.turbine_trip_timer += dt
                if self.turbine_trip_timer >= config.TURBINE_RESTART_TIME:
                    self.turbine_tripped = False
                    self.turbine_trip_timer = 0.0
            else:
                self.turbine_trip_timer = 0.0
        elif not self.turbine_ready and self.turbine_output > 1.0:
            # Аварийный останов турбины: параметры пара вне допустимых пределов
            self.turbine_tripped = True
            self.turbine_trip_timer = 0.0
            self.grid_connected = False

        target_mw = 0.0
        if self.turbine_ready and not self.turbine_tripped:
            target_mw = self.thermal_mw * self.type_info["efficiency"]
        self.turbine_output += (target_mw - self.turbine_output) * min(
            1.0, dt / max(0.1, config.TURBINE_LAG))
        self.turbine_output = max(0.0, self.turbine_output)
        self.energy_output += self.turbine_output * dt / 3600.0

        # --- Предупреждения ---
        self.warnings = []
        if self.temperature > config.SAFE_TEMPERATURE:
            self.warnings.append("ПОВЫШЕННАЯ ТЕМПЕРАТУРА")
        if self.temperature > 800:
            self.warnings.append("КРИТИЧЕСКАЯ ТЕМПЕРАТУРА")
        if self.coolant < config.MIN_COOLANT_CRITICAL:
            self.warnings.append("КРИТИЧЕСКИЙ УРОВЕНЬ ТЕПЛОНОСИТЕЛЯ")
        if self.power > 90:
            self.warnings.append("ПЕРЕГРУЗКА ПО МОЩНОСТИ")
        if self.pressure > 15:
            self.warnings.append("КРИТИЧЕСКОЕ ДАВЛЕНИЕ")
        if self.turbine_tripped:
            self.warnings.append("ТУРБИНА ОСТАНОВЛЕНА ЗАЩИТОЙ")
        if self.attention <= 0.0:
            self.warnings.append("ОПЕРАТОР НЕ СЛЕДИТ ЗА БЛОКОМ")

        # --- Положительная обратная связь (расслаивание теплоносителя) ---
        if self.type_info["void_strength"] > 0 and self.temperature > 700 \
                and self.coolant < 25:
            # Ускоренный разогрев — позитивный коэффициент пустотности выходит из-под контроля
            self.temperature += (self.temperature - 700) * 0.02 * dt

        # --- Проверка взрыва ---
        if self.temperature >= config.MAX_TEMPERATURE:
            self.explosion = True

        # --- Проверка расплавления ---
        if self.coolant <= 0 and self.temperature > 900:
            self.meltdown = True
            self.explosion = True

    def insert_rods(self, dt):
        """Вставить стержни СЗ (уменьшить мощность)."""
        if self.scram_active:
            return
        self.rods = min(config.MAX_CONTROL_RODS,
                        self.rods + self.type_info["rod_speed"] * dt)

    def withdraw_rods(self, dt):
        """Извлечь стержни СЗ (увеличить мощность)."""
        if self.scram_active:
            return
        self.rods = max(0.0, self.rods - self.type_info["rod_speed"] * dt)

    def set_pump_speed(self, speed):
        """Установить скорость насосов (0-100%)."""
        self.pump_speed = max(0.0, min(100.0, speed))

    def refill_coolant(self):
        """Аварийная подпитка теплоносителем (ограничено)."""
        self.coolant = min(config.MAX_COOLANT, self.coolant + 25.0)

    def scram(self):
        """АЗ-5 — аварийная защита. Стержни входят в зону с конечной скоростью."""
        if self.scram_active or self.scram_cooldown > 0 or self.explosion:
            return False
        self.scram_active = True
        self.scram_cooldown = 30.0  # перезарядка 30 секунд
        self.power *= 0.5           # резкое падение мощности
        return True

    def touch(self):
        """Оператор обратил внимание на блок."""
        self.attention = 100.0
        self.unattended_time = 0.0

    def toggle_grid(self):
        """Подключить/отключить генератор блока к энергосистеме."""
        if self.explosion or self.turbine_tripped:
            return False
        self.grid_connected = not self.grid_connected
        return True

    def get_status(self):
        """Текущее состояние реактора."""
        return {
            "block_id": self.block_id,
            "type_id": self.type_id,
            "type_name": self.type_name,
            "rods": self.rods,
            "rods_percent": (self.rods / config.MAX_CONTROL_RODS) * 100,
            "power": self.power,
            "temperature": self.temperature,
            "coolant": self.coolant,
            "pump_speed": self.pump_speed,
            "pressure": self.pressure,
            "scram_active": self.scram_active,
            "scram_cooldown": max(0, self.scram_cooldown),
            "difficulty": self.difficulty,
            "warnings": list(self.warnings),
            "explosion": self.explosion,
            "meltdown": self.meltdown,
            "survival_time": self.survival_time,
            "score": self.score,
            "energy_output": self.energy_output,
            "attention": self.attention,
            "unattended_time": self.unattended_time,
            "thermal_mw": self.thermal_mw,
            "turbine_output": self.turbine_output,
            "turbine_tripped": self.turbine_tripped,
            "turbine_ready": self.turbine_ready,
            "grid_connected": self.grid_connected,
        }
