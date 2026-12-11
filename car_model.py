from dataclasses import dataclass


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
        if self.engine_temperature_deg_c <= 105:
            return False

        self.cooling = "high"
        self.engine_temperature_deg_c -= 3
        return True

    overtake_enabled: bool = False
    tyre_warning: bool = False

    def overtake_eligible(self) -> bool:
        return (
            100 <= self.speed_kmh <= 300
            and self.throttle_pct >= 70
            and self.brake_bar < 5
            and self.battery_pct >= 20
        )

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
        if not self.overtake_eligible():
            self.overtake_enabled = False
        return 0.5

    def show_tyre_warning(self) -> bool:
        self.tyre_warning = not 80 <= self.tyre_temperature_deg_c <= 110
        return self.tyre_warning
