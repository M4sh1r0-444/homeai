"""Deterministic virtual environment. Inputs are capabilities, never users or ORM."""
import math
import random
from datetime import datetime, timedelta, timezone


def tuple_tree(value):
    return tuple(tuple_tree(item) for item in value) if isinstance(value, (list, tuple)) else value


def integrate(snapshot, controls, seconds):
    rng = random.Random(snapshot["seed"])
    if snapshot.get("randomState"):
        rng.setstate(tuple_tree(snapshot["randomState"]))
    stamp = datetime.fromisoformat(snapshot["simulationTime"])
    for _ in range(seconds):
        stamp += timedelta(seconds=1)
        hour = stamp.astimezone(timezone(timedelta(hours=8))).hour + stamp.minute / 60 + stamp.second / 3600
        outside = 28 + 5 * math.sin(2 * math.pi * (hour - 8) / 24) + rng.uniform(-.2, .2)
        for key in sorted(snapshot["rooms"]):
            room, state = snapshot["rooms"][key], controls.get(key, {})
            hvac = state.get("hvac", {})
            powered = hvac.get("power", False)
            mode = hvac.get("mode")
            term = (hvac.get("target", 26) - room["temperature"]) / 900 if powered and mode in {"cool", "heat"} else 0
            room["temperature"] = max(-50, min(80, room["temperature"] + (outside - room["temperature"]) / 7200 + term))
            drying = .002 if powered and mode == "cool" else .01 if powered and mode == "dry" else 0
            room["humidity"] = max(0, min(100, room["humidity"] + (65 - room["humidity"]) / 14400 - drying))
            ambient = max(0, 1000 * math.sin(math.pi * (hour - 6) / 12)) if 6 <= hour <= 18 else 0
            room["illuminance"] = ambient * max(0, min(1, state.get("curtain", 1)))
            room["indoorIlluminance"] = room["illuminance"] + (200 if state.get("light") else 0)
            room["presence"] = hour < 8.5 or hour >= 18.5
        snapshot["outdoorTemperature"] = outside
    snapshot["simulationTime"] = stamp.isoformat()
    snapshot["randomState"] = rng.getstate()
    return snapshot
