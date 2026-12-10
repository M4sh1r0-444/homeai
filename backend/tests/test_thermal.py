from copy import deepcopy
from decimal import Decimal

import pytest

from app.models.automation import DEFAULT_VALUES
from app.models.home import Capability
from app.services.device.environment import integrate
from app.services.strategy.thermal import evaluate, legal_target

H = {"powerKey": "power", "modeKey": "mode", "targetKey": "target_temp", "coolValue": "cool", "heatValue": "heat"}
CAP = Capability(key="target_temp", label="目标", dataType="number", writable=True, defaultValue=26, min=16, max=30, step=1, unit="℃")


def calc(tin=32, tout=34, humidity=75, month=7, state=None, runtime=None, at=1000, cap=CAP, config=None):
    return evaluate(tin, tout, humidity, month, state or {"power": False, "mode": "cool", "target_temp": 26},
                    runtime or {}, at, config or DEFAULT_VALUES, cap, H)


@pytest.mark.parametrize("tin,tout,h,raw,target", [(32,34,75,25.45,25),(32,40,60,26.8,27),(14,0,60,20.8,21)])
def test_spec_vectors(tin,tout,h,raw,target):
    result = calc(tin,tout,h)
    assert result["raw"] == raw and result["Tset"] == target


def test_indoor_outdoor_both_change_actual_target():
    assert calc(tin=28,tout=40,humidity=60)["Tset"] == 27
    assert calc(tin=40,tout=40,humidity=60)["Tset"] == 26
    assert calc(tin=32,tout=30,humidity=60)["Tset"] == 26
    assert calc(tin=32,tout=40,humidity=60)["Tset"] == 27


def test_decimal_grid_half_up_and_empty_intersection():
    assert legal_target(Decimal("24.5"),24,28,CAP) == 25
    half = CAP.model_copy(update={"min": 16.25,"step": .5,"max": 30.25})
    assert legal_target(25,24,28,half) == 25.25
    assert legal_target(99,24,28,half) == 27.75
    assert legal_target(26,24,28,CAP.model_copy(update={"min":29})) is None
    assert legal_target(26,24,28,CAP.model_copy(update={"min":16,"step":20})) is None


@pytest.mark.parametrize("tin,power,expected", [(27,False,[("mode","cool"),("target_temp",26),("power",True)]),(26,True,[("power",False)]),(26.5,True,[]),(26.5,False,[])])
def test_cooling_hysteresis_equal_boundaries(tin,power,expected):
    assert calc(tin,30,60,state={"power":power,"mode":"cool","target_temp":26})["actions"] == expected


@pytest.mark.parametrize("tin,power,expected", [(19,False,True),(20,True,False),(19.5,True,None),(19.5,False,None)])
def test_heating_hysteresis_equal_boundaries(tin,power,expected):
    c = {**DEFAULT_VALUES,"outdoorCoefficient":0,"indoorCoefficient":0}
    result = calc(tin,0,60,state={"power":power,"mode":"heat","target_temp":20},config=c)
    assert (result["actions"][-1][1] if result["actions"] else None) is expected


def test_season_priority_transition_and_interval():
    assert calc(tout=26,month=1)["seasonSource"] == "outdoor"
    assert calc(tout=10,month=7)["season"] == "winter"
    assert calc(tout=20,month=7)["seasonSource"] == "month"
    for tin in (18,26):
        r=calc(tin,20,60,month=4,state={"power":True,"mode":"cool"},runtime={"automatic":True})
        assert r["reason"] == "natural_ventilation" and r["actions"] == [("power",False)]
    assert calc(27,20,60,month=4)["effectiveSeason"] == "summer"
    assert calc(17,20,60,month=4)["effectiveSeason"] == "winter"
    assert calc(runtime={"lastSwitchSimSeconds":900})["reason"] == "minimum_interval"
    assert calc(runtime={"lastSwitchSimSeconds":820})["reason"] == "start_threshold"
    switch = calc(state={"power":True,"mode":"heat","target_temp":25})
    assert switch["actions"] == [("power",False)]
    assert calc(26.5,30,60,state={"power":True,"mode":"heat","target_temp":26})["actions"] == []


def test_seed_restore_step_stability_and_light_components():
    original = {"seed":42,"simulationTime":"2026-07-01T06:00:00+00:00","randomState":None,
                "rooms":{"r":{"temperature":32,"humidity":75,"presence":True}},"outdoorTemperature":34}
    controls={"r":{"hvac":{"power":True,"mode":"cool","target":25},"light":True,"curtain":.5}}
    fast=integrate(deepcopy(original),controls,60)
    slow=deepcopy(original)
    for _ in range(60):
        slow=integrate(slow,controls,1)
    assert fast == slow
    resumed=integrate(deepcopy(fast),controls,60)
    assert resumed == integrate(deepcopy(original),controls,120)
    assert 25 < fast["rooms"]["r"]["temperature"] < 32
    assert fast["rooms"]["r"]["humidity"] < 75
    assert fast["rooms"]["r"]["indoorIlluminance"] == fast["rooms"]["r"]["illuminance"]+200
