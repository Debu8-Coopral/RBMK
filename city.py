"""
Городская энергосистема: районы, фидеры, частота и распределение мощности.
Профиль города (количество районов, потребление, время удержания)
определяется функцией config.city_profile(difficulty).
"""

import config


class District:
    """Район города с собственным фидером и потреблением."""

    def __init__(self, name, demand, priority):
        self.name = name
        self.demand = demand          # МВт
        self.priority = priority      # 1 — самый важный
        self.online = False           # фидер включён
        self.powered = False          # район получает энергию
        self.voltage = 0.0            # кВ

    def reset(self):
        self.online = False
        self.powered = False
        self.voltage = 0.0


class CityGrid:
    """Энергосистема города: баланс мощности, частота, приоритеты."""

    def __init__(self, difficulty=None):
        self.difficulty = difficulty or config.CITY_DIFFICULTY_DEFAULT
        self.district_specs, self.total_demand, self.hold_time \
            = config.city_profile(self.difficulty)
        self.districts = [District(*spec) for spec in self.district_specs]
        self.reset()

    def reset(self, difficulty=None):
        """Пересоздать районы по профилю сложности."""
        if difficulty is not None and difficulty != self.difficulty:
            self.difficulty = difficulty
            self.district_specs, self.total_demand, self.hold_time \
                = config.city_profile(self.difficulty)
            self.districts = [District(*spec) for spec in self.district_specs]
        for district in self.districts:
            district.reset()
        self.frequency = config.GRID_NOMINAL_FREQ
        self.supply = 0.0              # суммарная генерация, МВт
        self.demand = 0.0              # нагрузка включённых фидеров, МВт
        self.under_freq_time = 0.0     # время работы на пониженной частоте
        self.blackout_timer = 0.0      # блокировка фидеров после аварии
        self.hold_timer = 0.0          # время удержания всех районов
        self.score = 0.0
        self.win = False
        self.warnings = []

    # ------------------------------------------------------------------
    # Управление фидерами
    # ------------------------------------------------------------------
    def toggle(self, index):
        """Включить/отключить фидер района. Возвращает True при успехе."""
        if self.blackout_timer > 0.0 or self.win:
            return False
        district = self.districts[index]
        district.online = not district.online
        if not district.online:
            district.powered = False
            district.voltage = 0.0
        return True

    def powered_count(self):
        return sum(1 for d in self.districts if d.powered)

    def all_powered(self):
        return all(d.online and d.powered for d in self.districts)

    # ------------------------------------------------------------------
    # Физика энергосистемы
    # ------------------------------------------------------------------
    def update(self, dt, reactors):
        """Пересчёт баланса мощности и частоты по состоянию блоков."""
        self.supply = sum(
            r.turbine_output for r in reactors
            if r.grid_connected and not r.turbine_tripped
        )
        self.demand = sum(d.demand for d in self.districts if d.online)

        # Распределение мощности по приоритетам: важные районы получают первыми
        budget = self.supply
        for district in sorted(self.districts, key=lambda d: d.priority):
            if district.online and budget >= district.demand - 1e-6:
                district.powered = True
                budget -= district.demand
                district.voltage = config.CITY_VOLTAGE_KV * min(
                    1.02, 0.96 + self.frequency / config.GRID_NOMINAL_FREQ * 0.06)
            else:
                district.powered = False
                district.voltage = 0.0

        # Частота зависит от баланса генерации и нагрузки
        if self.demand > 0.0:
            target = config.GRID_NOMINAL_FREQ + (
                (self.supply - self.demand) / max(1, self.total_demand)
                * 3.0
            )
            target = max(config.GRID_MIN_FREQ - 2.0,
                         min(config.GRID_MAX_FREQ, target))
        else:
            target = config.GRID_NOMINAL_FREQ
        self.frequency += (target - self.frequency) * min(1.0, dt * 1.5)

        # Подчастотная защита
        if self.demand > 0.0 and self.frequency < config.GRID_MIN_FREQ:
            self.under_freq_time += dt
            if self.under_freq_time >= config.GRID_TRIP_TIME:
                self._trip()
        else:
            self.under_freq_time = max(0.0, self.under_freq_time - dt * 2.0)

        if self.blackout_timer > 0.0:
            self.blackout_timer = max(0.0, self.blackout_timer - dt)

        # Удержание победы: все районы под нагрузкой
        if self.all_powered():
            self.hold_timer += dt
            self.score += self.powered_count() * config.CITY_SCORE_PER_SECOND * dt
        else:
            self.hold_timer = 0.0

        if self.hold_timer >= self.hold_time and not self.win:
            self.win = True

        self._build_warnings()

    def _trip(self):
        """Действие подчастотной автоматики: отключение всех фидеров."""
        for district in self.districts:
            district.online = False
            district.powered = False
            district.voltage = 0.0
        self.under_freq_time = 0.0
        self.hold_timer = 0.0
        self.blackout_timer = config.GRID_BLACKOUT_TIME
        self.frequency = config.GRID_NOMINAL_FREQ

    def _build_warnings(self):
        self.warnings = []
        if self.blackout_timer > 0.0:
            self.warnings.append(
                f"АВАРИЯ ЭНЕРГОСИСТЕМЫ: ФИДЕРЫ ЗАБЛОКИРОВАНЫ {self.blackout_timer:.0f} с")
            return
        if self.under_freq_time > 0.0:
            self.warnings.append(
                f"ЧАСТОТА СЕТИ {self.frequency:.1f} Гц — ОТКЛЮЧЕНИЕ ЧЕРЕЗ "
                f"{max(0.0, config.GRID_TRIP_TIME - self.under_freq_time):.0f} с")
        if self.demand > 0.0 and self.supply < self.demand:
            self.warnings.append(
                f"ДЕФИЦИТ МОЩНОСТИ: {self.demand - self.supply:.0f} МВт")
        if self.win:
            self.warnings.append("ЦЕЛЬ ВЫПОЛНЕНА: ГОРОД ЗАПИТАН")
