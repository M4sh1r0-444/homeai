"""T13: independent MySQL, real virtual Gateway ACK, controllable clocks."""

import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from test_control import completed
from test_environment import environment_context  # noqa: F401
from test_scenes import all_scenes, create, drain, inject, literal, release, scene_context, trigger  # noqa: F401

from app.models.home import SpaceInput
from app.models.planned import BindingsWrite
from app.services.strategy.environment import EnvironmentStrategy


@pytest.fixture
def arbitration_context(request):
    ctx = request.getfixturevalue("scene_context")
    with ctx.uow() as repo:
        old = repo.require_document("bindings")
    ctx.runtime.configuration.save_bindings(
        BindingsWrite(expectedVersion=old["version"], rooms=old["rooms"]), ctx.user_id
    )
    for key in ("lightId", "hvacId"):
        release(ctx, ctx.info[key])
        manual(ctx, ctx.info[key], "power", False)
        release(ctx, ctx.info[key])
    with ctx.uow() as repo:
        repo.put_document("e1-runtime:" + ctx.info["roomId"], {"absenceSince": None, "dryDemand": False})
        repo.put_document(
            "thermal-runtime:" + ctx.info["hvacId"], {"lastSwitchSimSeconds": None, "automatic": False}
        )
    inject(ctx, "temperature", 26)
    inject(ctx, "outdoorTemperature", 30)
    inject(ctx, "humidity", 60)
    inject(ctx, "illuminance", 200)
    inject(ctx, "presence", True)
    yield ctx


def manual(ctx, device, key, value):
    rid = str(uuid4())
    result = ctx.client.post(
        "/api/devices/" + device + "/commands", json={"requestId": rid, "capability": key, "value": value}
    )
    assert result.status_code == 202, result.text
    return completed(ctx.client, rid)


def settle(ctx):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with ctx.uow() as repo:
            groups = [
                g
                for _, g in repo.documents("group:")
                if g["deviceId"] in {ctx.info["lightId"], ctx.info["hvacId"]}
            ]
        if all(g["status"] not in {"pending", "sent"} for g in groups):
            return
        time.sleep(0.04)
    pytest.fail("自动动作组未终结")


def decision(ctx, device):
    with ctx.uow() as repo:
        return repo.require_document("decision-last:" + device)["explanation"]


def state(ctx, device):
    return ctx.client.get("/api/devices/" + device).json()["state"]


def test_sleep_manual_resume_priority_and_explanations(arbitration_context):
    ctx = arbitration_context
    light, hvac = ctx.info["lightId"], ctx.info["hvacId"]
    inject(ctx, "illuminance", 0)
    sleep = next(s for s in all_scenes(ctx) if s["mode"] == "sleep")
    result = drain(ctx, trigger(ctx, sleep)["id"])
    assert result["summary"]["success"] > 0
    ctx.env.evaluate_all()
    assert not state(ctx, light)["power"]
    d = decision(ctx, light)
    assert "automatic_lighting" in d["matchedRules"] and d["reason"] == "scene_override"
    assert d["suppressed"][0]["reason"] == "scene_override" and d["inputs"]["illuminance"]["valid"]
    manual(ctx, hvac, "power", False)
    inject(ctx, "humidity", 80)
    ctx.env.evaluate_all()
    assert decision(ctx, hvac)["reason"] == "manual_override" and not state(ctx, hvac)["power"]
    release(ctx, light)
    release(ctx, hvac)
    ctx.env.evaluate_all()
    settle(ctx)
    assert state(ctx, light)["power"] and state(ctx, hvac)["power"] and state(ctx, hvac)["mode"] == "dry"
    stamp = ctx.env.clock.now().isoformat()
    logs = ctx.client.get(
        "/api/decision-logs", params={"deviceId": hvac, "pageSize": 100, "from": stamp, "to": stamp}
    ).json()
    assert any("high_humidity" in d["matchedRules"] for d in logs["items"][-10:])


def test_humidity_hysteresis_end_conflict_and_minimum_interval(arbitration_context):
    ctx = arbitration_context
    hvac = ctx.info["hvacId"]
    inject(ctx, "humidity", 70)
    ctx.env.evaluate_all()
    settle(ctx)
    assert state(ctx, hvac)["mode"] == "dry" and state(ctx, hvac)["power"]
    inject(ctx, "humidity", 68)
    ctx.env.evaluate_all()
    assert decision(ctx, hvac)["dryDemand"] and state(ctx, hvac)["power"]
    inject(ctx, "humidity", 65)
    ctx.env.evaluate_all()
    assert decision(ctx, hvac)["reason"] == "minimum_interval"
    with ctx.uow() as repo:
        s = repo.require_document("simulator")
        s["simulationTime"] = (
            datetime.fromisoformat(s["simulationTime"]) + timedelta(seconds=181)
        ).isoformat()
        repo.put_document("simulator", s, bump=False)
    ctx.env.tick(advance=False)
    ctx.env.evaluate_all()
    settle(ctx)
    assert not state(ctx, hvac)["power"]
    inject(ctx, "humidity", 80)
    inject(ctx, "temperature", 32)
    with ctx.uow() as repo:
        repo.put_document("thermal-runtime:" + hvac, {"lastSwitchSimSeconds": None, "automatic": True})
    ctx.env.evaluate_all()
    settle(ctx)
    assert state(ctx, hvac)["mode"] == "cool" and state(ctx, hvac)["power"]
    assert any(s["reason"] == "temperature_outside_comfort" for s in decision(ctx, hvac)["suppressed"])


def test_light_thresholds_absence_reset_and_comfort_exception(arbitration_context):
    ctx = arbitration_context
    light, hvac = ctx.info["lightId"], ctx.info["hvacId"]
    inject(ctx, "illuminance", 149)
    ctx.env.evaluate_all()
    settle(ctx)
    assert state(ctx, light)["power"]
    inject(ctx, "illuminance", 200)
    ctx.env.evaluate_all()
    assert state(ctx, light)["power"]
    inject(ctx, "illuminance", 251)
    ctx.env.evaluate_all()
    settle(ctx)
    assert not state(ctx, light)["power"]
    inject(ctx, "humidity", 80)
    inject(ctx, "temperature", 32)
    inject(ctx, "presence", False)
    ctx.env.evaluate_all()
    settle(ctx)
    assert state(ctx, hvac)["power"]

    def jump(seconds):
        with ctx.uow() as repo:
            s = repo.require_document("simulator")
            s["simulationTime"] = (
                datetime.fromisoformat(s["simulationTime"]) + timedelta(seconds=seconds)
            ).isoformat()
            repo.put_document("simulator", s, bump=False)
        ctx.env.tick(advance=False)
        ctx.env.evaluate_all()

    jump(299)
    inject(ctx, "presence", None, valid=False)
    ctx.env.evaluate_all()
    with ctx.uow() as repo:
        assert repo.require_document("e1-runtime:" + ctx.info["roomId"])["absenceSince"] is None
    inject(ctx, "presence", False)
    ctx.env.evaluate_all()
    jump(299)
    assert state(ctx, hvac)["power"]
    inject(ctx, "presence", True)
    ctx.env.evaluate_all()
    inject(ctx, "presence", False)
    ctx.env.evaluate_all()
    jump(299)
    assert state(ctx, hvac)["power"]
    jump(1)
    settle(ctx)
    assert not state(ctx, hvac)["power"]
    assert any(s["reason"] == "absence_cancels_comfort" for s in decision(ctx, hvac)["suppressed"])
    inject(ctx, "presence", True)
    ctx.env.evaluate_all()
    assert decision(ctx, hvac)["absenceSimSeconds"] == 0


def test_invalid_inputs_stable_commands_and_no_automatic_leases(arbitration_context):
    ctx = arbitration_context
    hvac = ctx.info["hvacId"]
    inject(ctx, "humidity", None, valid=False)
    inject(ctx, "illuminance", None, valid=False)
    ctx.env.evaluate_all()
    assert decision(ctx, hvac)["reason"] == "invalid_readings"
    assert not state(ctx, hvac)["power"] and not state(ctx, ctx.info["lightId"])["power"]
    inject(ctx, "humidity", 80)
    ctx.env.evaluate_all()
    settle(ctx)
    ctx.env.evaluate_all()  # settle the conclusion after ACK
    with ctx.uow() as repo:
        before = (len(repo.documents("group:")), len(repo.decisions(hvac)))
        assert repo.lease_info(hvac) is None
    for _ in range(8):
        ctx.env.evaluate_all()
    with ctx.uow() as repo:
        assert (len(repo.documents("group:")), len(repo.decisions(hvac))) == before
        assert repo.lease_info(hvac) is None


def test_persistent_fence_new_manual_resume_and_reconstruction(arbitration_context):
    ctx = arbitration_context
    light = ctx.info["lightId"]
    scene = create(ctx, [literal(light, "power", True, delay=3)])
    old = trigger(ctx, scene)
    with ctx.uow() as repo:
        fence = repo.current_fence(light, "power")
    manual(ctx, light, "brightness", 35)
    with ctx.uow() as repo:
        assert repo.current_fence(light, "power") > fence
    ctx.env.clock.value += timedelta(seconds=3)
    assert drain(ctx, old["id"])["actions"][0]["reason"] == "superseded"
    assert not state(ctx, light)["power"]
    # A new service instance uses the same durable state and current environment.
    rebuilt = EnvironmentStrategy(
        ctx.uow, ctx.runtime.control, ctx.runtime.bus, ctx.env.integrator, ctx.env.clock
    )
    inject(ctx, "illuminance", 0)
    release(ctx, light)
    rebuilt.evaluate_all()
    settle(ctx)
    assert state(ctx, light)["power"]


def test_configuration_validation_version_permissions_and_lease_expiry(arbitration_context):
    ctx = arbitration_context
    client = ctx.client
    settings = client.get("/api/settings/strategy").json()
    original = settings["values"]
    for changes in (
        {"lightOnLux": original["lightOffLux"]},
        {"dehumidifyOff": 100},
        {"summerMonths": [6, 6]},
        {"winterMonths": [6]},
        {"hysteresisC": 0.7},
        {"rulePriorities": {"safety": 40, "comfort": 60, "energy": 20, "convenience": 10}},
        {"apiKey": "not-a-secret"},
    ):
        result = client.put(
            "/api/settings/strategy",
            json={"expectedVersion": settings["version"], "values": {**original, **changes}},
        )
        assert result.status_code == 422, result.text
    valid = client.put(
        "/api/settings/strategy",
        json={"expectedVersion": settings["version"], "values": {**original, "manualLeaseSeconds": 10}},
    )
    assert valid.status_code == 200
    assert (
        client.put(
            "/api/settings/strategy", json={"expectedVersion": settings["version"], "values": original}
        ).status_code
        == 409
    )
    hvac = ctx.info["hvacId"]
    inject(ctx, "humidity", 80)
    manual(ctx, hvac, "power", False)
    with ctx.uow() as repo:
        lease = repo.lease_info(hvac)
        assert 8 <= (datetime.fromisoformat(lease["expiresAt"]) - datetime.now(UTC)).total_seconds() <= 10
    ctx.env.clock.value = datetime.fromisoformat(lease["expiresAt"]) + timedelta(seconds=1)
    with ctx.uow() as repo:
        repo.expire_leases(ctx.env.clock.now())
        assert repo.lease_info(hvac) is None
    ctx.env.tick(advance=False)
    ctx.env.evaluate_all()
    settle(ctx)
    assert state(ctx, hvac)["power"]
    restored = client.put(
        "/api/settings/strategy", json={"expectedVersion": valid.json()["version"], "values": original}
    )
    assert restored.status_code == 200
    login = client.post(
        "/api/auth/login", json={"username": ctx.username + "m", "password": ctx.password}
    ).json()
    client.headers["X-CSRF-Token"] = login["csrfToken"]
    assert client.get("/api/automation-bindings").status_code == 200
    assert client.put("/api/automation-bindings", json={"expectedVersion": 1, "rooms": []}).status_code == 403
    assert (
        client.put("/api/settings/strategy", json={"expectedVersion": 1, "values": original}).status_code
        == 403
    )


def test_rebinding_and_move_back_require_reconfirmation(arbitration_context):
    ctx = arbitration_context
    client, light = ctx.client, ctx.info["lightId"]
    original = client.get("/api/automation-bindings").json()
    bad = deepcopy(original["rooms"])
    bad[0]["sensors"]["humidity"] = bad[0]["sensors"]["temperature"]
    assert (
        client.put(
            "/api/automation-bindings", json={"expectedVersion": original["version"], "rooms": bad}
        ).status_code
        == 422
    )
    bad = deepcopy(original["rooms"])
    bad[0]["lights"] *= 2
    assert (
        client.put(
            "/api/automation-bindings", json={"expectedVersion": original["version"], "rooms": bad}
        ).status_code
        == 422
    )
    scene = create(ctx, [literal(light, "power", True, delay=3)])
    old = trigger(ctx, scene)
    doc = client.get("/api/floorplans/home").json()
    values = {k: v for k, v in doc.items() if k not in {"id", "version", "updatedAt"}}
    # Move one real synthetic light into a second room through the sole space boundary.
    changed = deepcopy(values)
    changed["widthCm"] += 400
    changed["rooms"].append(
        {
            "id": str(uuid4()),
            "name": "T13合成移动目标房间",
            "xCm": values["widthCm"] + 200,
            "yCm": 200,
            "widthCm": 400,
            "depthCm": 400,
        }
    )
    target = next(o for o in changed["objects"] if o["id"] == ctx.info["objectIds"][2])
    target.update(xCm=values["widthCm"] + 200, yCm=200)
    saved = ctx.runtime.floorplan.save(doc["version"], SpaceInput(**changed), ctx.user_id)
    assert client.get("/api/automation-bindings").json()["issues"]
    assert client.get("/api/devices/" + light).json()["roomId"] == changed["rooms"][-1]["id"]
    ctx.runtime.floorplan.save(saved.document.version, SpaceInput(**values), ctx.user_id)
    ctx.env.tick(advance=False)
    assert not ctx.env.latest().rooms[0].temperature.valid
    ctx.env.clock.value += timedelta(seconds=3)
    assert drain(ctx, old["id"])["actions"][0]["reason"] == "superseded"
    rebound = client.put(
        "/api/automation-bindings", json={"expectedVersion": original["version"], "rooms": original["rooms"]}
    )
    assert rebound.status_code == 200 and not rebound.json()["issues"]
    assert not ctx.env.latest().rooms[0].temperature.valid
    ctx.env.tick(advance=False)
    assert ctx.env.latest().rooms[0].temperature.valid
    release(ctx, light)
    old = trigger(ctx, scene)
    changed = deepcopy(original["rooms"])
    changed[0]["sensors"]["illuminance"] = None
    latest = client.get("/api/automation-bindings").json()
    assert (
        client.put(
            "/api/automation-bindings", json={"expectedVersion": latest["version"], "rooms": changed}
        ).status_code
        == 200
    )
    ctx.env.clock.value += timedelta(seconds=3)
    assert drain(ctx, old["id"])["actions"][0]["reason"] == "superseded"
    latest = client.get("/api/automation-bindings").json()
    assert (
        client.put(
            "/api/automation-bindings",
            json={"expectedVersion": latest["version"], "rooms": original["rooms"]},
        ).status_code
        == 200
    )


def test_scene_own_thermal_survives_external_rules_then_stops(arbitration_context):
    ctx = arbitration_context
    hvac = ctx.info["hvacId"]
    inject(ctx, "temperature", 32)
    inject(ctx, "humidity", 80)
    scene = create(
        ctx,
        [{"id": "thermal", "deviceId": hvac, "strategyRef": "thermal_comfort", "delaySeconds": 0}],
        lease=30,
    )
    execution = drain(ctx, trigger(ctx, scene)["id"])
    assert execution["status"] == "success"
    with ctx.uow() as repo:
        key, controller = next(
            (k, c) for k, c in repo.documents("controller:") if c["executionId"] == execution["id"]
        )
        expires = repo.lease_info(hvac)["expiresAt"]
    inject(ctx, "temperature", 26)
    ctx.env.evaluate_all()
    assert decision(ctx, hvac)["reason"] == "scene_override"
    inject(ctx, "temperature", 32)
    inject(ctx, "outdoorTemperature", 40)
    ctx.scenes.controllers()
    settle(ctx)
    assert state(ctx, hvac)["target_temp"] >= 26
    for _ in range(5):
        ctx.scenes.controllers()
    with ctx.uow() as repo:
        assert repo.lease_info(hvac)["expiresAt"] == expires
    manual(ctx, hvac, "power", False)
    ctx.scenes.controllers()
    with ctx.uow() as repo:
        stopped = repo.require_document(key)
        assert stopped["status"] == "stopped" and stopped["reason"] == "manual_override"
    assert not state(ctx, hvac)["power"]


def test_binding_write_failure_is_atomic_and_same_version_can_retry(arbitration_context, monkeypatch):
    from app.core.errors import DependencyError
    from app.data.home import SqlHomeRepository

    ctx = arbitration_context
    original = ctx.client.get("/api/automation-bindings").json()
    hvac = ctx.info["hvacId"]
    with ctx.uow() as repo:
        before_fence = repo.current_fence(hvac, "power")
        before_runtime = repo.document("e1-runtime:" + ctx.info["roomId"])
    method = SqlHomeRepository.put_document

    def fail_after_write(self, key, value, bump=True):
        result = method(self, key, value, bump)
        if key == "bindings":
            raise DependencyError("synthetic binding transaction failure")
        return result

    monkeypatch.setattr(SqlHomeRepository, "put_document", fail_after_write)
    body = {"expectedVersion": original["version"], "rooms": deepcopy(original["rooms"])}
    body["rooms"][0]["sensors"]["humidity"] = None
    assert ctx.client.put("/api/automation-bindings", json=body).status_code == 503
    with ctx.uow() as repo:
        assert repo.current_fence(hvac, "power") == before_fence
        assert repo.document("e1-runtime:" + ctx.info["roomId"]) == before_runtime
    assert ctx.client.get("/api/automation-bindings").json() == original
    monkeypatch.setattr(SqlHomeRepository, "put_document", method)
    assert ctx.client.put("/api/automation-bindings", json=body).status_code == 200
    with ctx.uow() as repo:
        assert repo.current_fence(hvac, "power") > before_fence
