from dataclasses import dataclass
from configurations.car_rules import evaluate_overtake, requires_engine_cooling, requires_tyre_warning


@dataclass
class Car:
    device_id: str
    speed_kmh: float = 100
    throttle_pct: float = 70
    brake_bar: float = 0
    engine_temperature_deg_c: float = 90
    tyre_temperature_deg_c: float = 95
    battery_pct: float = 30
    cooling: str = "normal"

    def increase_cooling(self) -> bool:
        if not requires_engine_cooling(self.engine_temperature_deg_c):
            return False

        self.cooling = "high"
        self.engine_temperature_deg_c -= 3
        return True

    overtake_enabled: bool = False
    tyre_warning: bool = False

    def overtake_eligible(self) -> bool:
        return evaluate_overtake(dict(speed=self.speed_kmh, throttle=self.throttle_pct,
                                      brake_pressure=self.brake_bar, battery_charge=self.battery_pct))["eligible"]

    def enable_overtake(self) -> bool:
        self.overtake_enabled = self.overtake_eligible()
        return self.overtake_enabled

    def advance_overtake(self) -> float:
        if not self.overtake_enabled:
            return 0.0
        if not self.overtake_eligible():
            self.overtake_enabled = False
            return 0.0

        self.battery_pct -= 2
        return 0.5

    def show_tyre_warning(self) -> bool:
        self.tyre_warning = requires_tyre_warning(self.tyre_temperature_deg_c)
        return self.tyre_warning
