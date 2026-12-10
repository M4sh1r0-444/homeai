"""03 section 2. Decimal grid projection and hysteresis share the final Tset."""
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal


def d(value):
    return Decimal(str(value))


def legal_target(raw, low, high, capability):
    lower, upper = max(d(low), d(capability.min)), min(d(high), d(capability.max))
    origin, step = d(capability.min), d(capability.step)
    first = ((lower - origin) / step).to_integral_value(rounding=ROUND_CEILING)
    last = ((upper - origin) / step).to_integral_value(rounding=ROUND_FLOOR)
    if first > last:
        return None
    bounded = max(d(low), min(d(high), d(raw)))
    index = ((bounded - origin) / step).to_integral_value(rounding=ROUND_HALF_UP)
    return float(origin + max(first, min(last, index)) * step)


def evaluate(tin, tout, humidity, month, state, runtime, sim_seconds, config, target_cap, binding):
    c = config
    season, origin = ("summer", "outdoor") if tout >= c["outdoorSummer"] else (
        ("winter", "outdoor") if tout <= c["outdoorWinter"] else
        ("summer", "month") if month in c["summerMonths"] else
        ("winter", "month") if month in c["winterMonths"] else ("transition", "month"))
    effective = season
    if season == "transition":
        effective = "summer" if tin > c["transitionHigh"] else "winter" if tin < c["transitionLow"] else "ventilate"
    power_key, mode_key, target_key = binding["powerKey"], binding["modeKey"], binding["targetKey"]
    power, mode = state.get(power_key, False), state.get(mode_key)
    elapsed = sim_seconds - runtime["lastSwitchSimSeconds"] if runtime.get("lastSwitchSimSeconds") is not None else float("inf")
    remaining = max(0, c["minimumCycleSimSeconds"] - elapsed)
    result = {"Tin": tin, "Tout": tout, "H": humidity, "season": season, "seasonSource": origin,
              "effectiveSeason": effective, "raw": None, "Tset": None, "hysteresisC": c["hysteresisC"],
              "remainingSimSeconds": remaining, "actions": [], "reason": "hold"}
    if effective == "ventilate":
        result["reason"] = "natural_ventilation"
        if power and runtime.get("automatic"):
            if remaining:
                result["reason"] = "minimum_interval"
            else:
                result["actions"] = [(power_key, False)]
        return result
    if effective == "summer":
        raw = d(c["summerBase"]) + d(c["outdoorCoefficient"]) * (d(tout) - d(c["summerOutdoorRef"])) - d(c["indoorCoefficient"]) * max(d(tin) - d(c["summerIndoorRef"]), 0) - d(c["humidityCoefficient"]) * max((d(humidity) - d(c["humidityRef"])) / 10, 0)
        low, high, wanted = 24, 28, binding["coolValue"]
    else:
        raw = d(c["winterBase"]) - d(c["outdoorCoefficient"]) * (d(tout) - d(c["winterOutdoorRef"])) + d(c["indoorCoefficient"]) * (d(c["winterIndoorRef"]) - d(tin))
        low, high, wanted = 18, 22, binding["heatValue"]
    target = legal_target(raw, low, high, target_cap)
    result.update(raw=float(raw), Tset=target)
    if target is None:
        result["reason"] = "incompatible_target_range"
        return result
    start = tin >= target + c["hysteresisC"] if effective == "summer" else tin <= target - c["hysteresisC"]
    stop = tin <= target if effective == "summer" else tin >= target
    if power and stop:
        result["actions"] = [] if remaining else [(power_key, False)]
        result["reason"] = "minimum_interval" if remaining else "stop_threshold"
    elif power and mode != wanted:
        # Safe change: confirm off, then reevaluate the minimum interval before restart.
        if start:
            result["actions"] = [] if remaining else [(power_key, False)]
            result["reason"] = "minimum_interval" if remaining else "safe_mode_switch"
    elif not power and start:
        result["actions"] = [] if remaining else [(mode_key, wanted), (target_key, target), (power_key, True)]
        result["reason"] = "minimum_interval" if remaining else "start_threshold"
    elif power and state.get(target_key) != target:
        result["actions"] = [(target_key, target)]
        result["reason"] = "target_changed"
    return result
