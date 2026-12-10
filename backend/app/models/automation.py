"""Persisted simulator inputs and thermal evaluation results."""
from typing import Literal

from pydantic import AwareDatetime, Field, StrictBool, StrictInt

from app.models.home import DTO, Number
from app.models.planned import Version


class SimulationProfile(Version):
    profile: Literal["hot_humid", "sleep_conflict"]
    seed: StrictInt
    simulationTime: AwareDatetime


class ReadingInjection(DTO):
    metric: Literal["temperature", "humidity", "illuminance", "presence", "outdoorTemperature"]
    value: StrictBool | Number | None
    valid: StrictBool
    durationSeconds: int = Field(ge=0, le=3600)


DEFAULT_VALUES = {
    "summerMonths": [6, 7, 8, 9], "winterMonths": [11, 12, 1, 2, 3],
    "outdoorSummer": 26, "outdoorWinter": 10, "transitionLow": 18, "transitionHigh": 26,
    "summerBase": 26, "winterBase": 20, "summerOutdoorRef": 30, "summerIndoorRef": 28,
    "winterOutdoorRef": 5, "winterIndoorRef": 20, "humidityRef": 60,
    "humidityCoefficient": .5, "outdoorCoefficient": .1, "indoorCoefficient": .05,
    "hysteresisC": 1, "minimumCycleSimSeconds": 180, "manualLeaseSeconds": 1800,
    "sceneLeaseSeconds": 1800, "sleepLeaseSeconds": 28800, "lightOnLux": 150,
    "lightOffLux": 250, "dehumidifyOn": 70, "dehumidifyOff": 65, "absenceSimSeconds": 300,
    "rulePriorities": {"safety": 100, "comfort": 60, "energy": 40, "convenience": 20},
}
