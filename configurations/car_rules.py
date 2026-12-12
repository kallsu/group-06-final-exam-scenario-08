"""Shared, side-effect-free racing decisions for simulator and backend."""


def requires_engine_cooling(temperature):
    """Cooling is required strictly above 105 degrees Celsius."""
    return temperature > 105


def requires_tyre_warning(temperature):
    """Tyres warn strictly outside the inclusive 80–110 degree operating band."""
    return not 80 <= temperature <= 110


def evaluate_overtake(values):
    """Evaluate numeric guards only; this neither authorises nor activates a command."""
    guards = (
        ("speed", lambda value: 100 <= value <= 300, "Speed must be 100–300 km/h inclusive."),
        ("throttle", lambda value: value >= 70, "Throttle must be at least 70%."),
        ("brake_pressure", lambda value: value < 5, "Brake pressure must be below 5 bar."),
        ("battery_charge", lambda value: value >= 20, "Battery charge must be at least 20%."),
    )
    checks, reasons, missing = {}, [], []
    for field, predicate, reason in guards:
        if field not in values:
            checks[field] = None
            missing.append(field)
            reasons.append(f"Missing reading: {field}.")
        else:
            checks[field] = predicate(values[field])
            if not checks[field]:
                reasons.append(reason)
    return dict(eligible=not reasons, checks=checks, reasons=reasons, missing_readings=missing)
