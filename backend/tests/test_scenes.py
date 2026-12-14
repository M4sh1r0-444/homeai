import time
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from test_control import completed
from test_environment import environment_context  # noqa: F401 -- shared isolated synthetic fixture

from app.data.home import SqlHomeRepository
from app.models.automation import ReadingInjection
from app.models.planned import SimulatorWrite
from app.services.strategy.scenes import SceneStrategy


@pytest.fixture
def scene_context(request):
    ctx = request.getfixturevalue("environment_context")
    ctx.scenes = ctx.runtime.scenes
    ctx.client.portal.call(ctx.scenes.stop)
    ctx.scenes.clock = ctx.env.clock
    ctx.user_id = ctx.session["user"]["id"]
    s = ctx.env.simulator()
    ctx.env.configure(
        SimulatorWrite(expectedVersion=s.version, paused=False, speed=60, seed=s.seed), ctx.user_id
    )
    ctx.env.tick(advance=False)
    yield ctx


def inject(ctx, metric, value, valid=True):
    ctx.env.inject(
        ctx.info["roomId"],
        ReadingInjection(metric=metric, value=value, valid=valid, durationSeconds=60),
        ctx.user_id,
    )


def create(ctx, actions, conditions=None, lease=1800):
    body = {
        "name": "合成观影_" + uuid4().hex[:6],
        "mode": "custom",
        "enabled": True,
        "conditions": conditions or {"all": []},
        "actions": actions,
        "leaseSeconds": lease,
    }
    result = ctx.client.post("/api/scenes", json=body)
    assert result.status_code == 201, result.text
    return result.json()


def literal(device, key, value, delay=0, aid="a1"):
    return {"id": aid, "deviceId": device, "capability": key, "value": value, "delaySeconds": delay}


def trigger(ctx, scene, request_id=None):
    response = ctx.client.post(
        "/api/scenes/" + scene["id"] + "/executions", json={"requestId": request_id or str(uuid4())}
    )
    assert response.status_code == 202, response.text
    return response.json()


def drain(ctx, execution_id, budget=6):
    limit = time.monotonic() + budget
    while time.monotonic() < limit:
        with ctx.uow() as repo:
            due = [s["id"] for s in repo.schedules(["pending"]) if s["executionId"] == execution_id]
        for key in due:
            ctx.scenes.handle_due(key)
        ctx.scenes.reconcile()
        result = ctx.client.get("/api/scene-executions/" + execution_id).json()
        if result["status"] not in {"running", "pending"}:
            return result
        time.sleep(0.04)
    pytest.fail("场景未在测试预算内终结")


def release(ctx, device_id):
    r = ctx.client.post("/api/devices/" + device_id + "/resume-auto", json={"requestId": str(uuid4())})
    assert r.status_code == 200, r.text


def all_scenes(ctx):
    page = 1
    while True:
        data = ctx.client.get("/api/scenes", params={"page":page,"pageSize":100}).json()
        yield from data["items"]
        if page * 100 >= data["total"]:
            break
        page += 1


def test_three_persisted_modes_and_away_hard_guards(scene_context):
    ctx = scene_context
    builtins = {
        s["mode"]: s
        for s in all_scenes(ctx)
        if s["mode"] != "custom"
    }
    assert set(builtins) == {"home", "away", "sleep"}
    inject(ctx, "presence", True)
    blocked = ctx.client.post(
        "/api/scenes/" + builtins["away"]["id"] + "/executions", json={"requestId": str(uuid4())}
    )
    assert blocked.status_code == 409 and "away_someone_home" in blocked.text
    inject(ctx, "presence", False, False)
    assert (
        ctx.client.post(
            "/api/scenes/" + builtins["away"]["id"] + "/executions", json={"requestId": str(uuid4())}
        ).status_code
        == 409
    )
    inject(ctx, "presence", False)
    outcomes = {}
    for mode in ("home", "sleep", "away"):
        execution = trigger(ctx, builtins[mode])
        result = drain(ctx, execution["id"])
        assert result["status"] == "success", result
        outcomes[mode] = result
    with ctx.uow() as repo:
        assert repo.device(ctx.info["lightId"]).state["power"] is False
        assert repo.device(ctx.info["hvacId"]).state["power"] is False
    assert (
        ctx.client.delete(
            "/api/scenes/" + builtins["home"]["id"], params={"expectedVersion": builtins["home"]["version"]}
        ).status_code
        == 409
    )


def test_edit_snapshot_and_real_delay_not_simulation_speed(scene_context):
    ctx = scene_context
    scene = create(ctx, [literal(ctx.info["lightId"], "brightness", 20, delay=2)])
    execution = trigger(ctx, scene)
    before = ctx.client.get("/api/devices/" + ctx.info["lightId"]).json()["state"]["brightness"]
    edit = {k: v for k, v in scene.items() if k not in {"id", "version"}}
    edit["actions"][0]["value"] = 80
    assert (
        ctx.client.put(
            "/api/scenes/" + scene["id"], json={**edit, "expectedVersion": scene["version"]}
        ).status_code
        == 200
    )
    with ctx.uow() as repo:
        s = repo.require_document("simulator")
        s["paused"] = True
        repo.put_document("simulator", s)
        saved = repo.execution(execution["id"])
        assert saved["scene"]["actions"][0]["value"] == 20
        pending = next(s for s in repo.schedules(["pending"]) if s["executionId"] == execution["id"])
    ctx.scenes.handle_due(pending["id"])
    assert ctx.client.get("/api/devices/" + ctx.info["lightId"]).json()["state"]["brightness"] == before
    ctx.env.clock.value += timedelta(seconds=2)
    result = drain(ctx, execution["id"])
    assert result["status"] == "success"
    assert ctx.client.get("/api/devices/" + ctx.info["lightId"]).json()["state"]["brightness"] == 20
    assert (
        ctx.client.put(
            "/api/scenes/" + scene["id"], json={**edit, "expectedVersion": scene["version"]}
        ).status_code
        == 409
    )


def test_partial_failure_timeout_and_dependency_prevents_power(scene_context):
    ctx = scene_context
    scene = create(
        ctx,
        [
            literal(ctx.info["lightId"], "brightness", 30),
            literal(ctx.info["curtainId"], "position", 20, aid="a2"),
        ],
    )
    ctx.client.post(
        "/api/simulator/devices/" + ctx.info["lightId"] + "/fault",
        json={"kind": "fail", "durationSeconds": 60},
    )
    result = drain(ctx, trigger(ctx, scene)["id"])
    assert (
        result["status"] == "partial"
        and result["summary"]["success"] == 1
        and result["summary"]["failed"] == 1
    )
    ctx.client.post(
        "/api/simulator/devices/" + ctx.info["lightId"] + "/fault",
        json={"kind": "slow", "durationSeconds": 60},
    )
    result = drain(ctx, trigger(ctx, scene)["id"])
    assert result["status"] == "partial" and result["summary"]["timeout"] == 1
    ctx.client.post(
        "/api/simulator/devices/" + ctx.info["lightId"] + "/fault",
        json={"kind": "none", "durationSeconds": 0},
    )
    # Fail mode before target/power; the dependency group must not continue opening HVAC.
    ctx.client.post(
        "/api/simulator/devices/" + ctx.info["hvacId"] + "/fault",
        json={"kind": "fail", "durationSeconds": 60},
    )
    inject(ctx, "temperature", 32)
    inject(ctx, "outdoorTemperature", 34)
    with ctx.uow() as repo:
        repo.put_document(
            "thermal-runtime:" + ctx.info["hvacId"], {"lastSwitchSimSeconds": None, "automatic": False}
        )
    thermal = create(
        ctx,
        [{"id": "t", "deviceId": ctx.info["hvacId"], "strategyRef": "thermal_comfort", "delaySeconds": 0}],
    )
    result = drain(ctx, trigger(ctx, thermal)["id"])
    assert result["status"] == "failed" and len(result["actions"][0]["commandRequestIds"]) == 1
    with ctx.uow() as repo:
        assert repo.command(result["actions"][0]["commandRequestIds"][0]).command.capability == "mode"
    ctx.client.post(
        "/api/simulator/devices/" + ctx.info["hvacId"] + "/fault", json={"kind": "none", "durationSeconds": 0}
    )


def test_cancel_pending_preserves_sent_result_and_idempotency(scene_context):
    ctx = scene_context
    scene = create(
        ctx,
        [
            literal(ctx.info["lightId"], "brightness", 40),
            literal(ctx.info["curtainId"], "position", 50, delay=30, aid="a2"),
        ],
    )
    request_id = str(uuid4())
    execution = trigger(ctx, scene, request_id)
    assert trigger(ctx, scene, request_id)["id"] == execution["id"]
    with ctx.uow() as repo:
        action = next(
            s
            for s in repo.schedules(["pending"])
            if s["executionId"] == execution["id"] and s["actionId"] == "a1"
        )
    ctx.scenes.handle_due(action["id"])
    # Let at least one real command reach sent; then cancellation cannot undo that transport.
    limit = time.monotonic() + 2
    while time.monotonic() < limit:
        with ctx.uow() as repo:
            g = repo.require_document("group:" + repo.scheduled(action["id"])["plan"]["groupId"])
            stored = repo.command(g["steps"][0]["requestId"])
        if stored and stored.command.status in {"sent", "success"}:
            break
        time.sleep(0.01)
    cancel_id = str(uuid4())
    assert (
        ctx.client.post(
            "/api/scene-executions/" + execution["id"] + "/cancel", json={"requestId": cancel_id}
        ).status_code
        == 200
    )
    result = drain(ctx, execution["id"])
    assert (
        result["status"] == "cancelled"
        and result["summary"]["cancelled"] == 1
        and result["summary"]["success"] == 1
    )
    replay = ctx.client.post(
        "/api/scene-executions/" + execution["id"] + "/cancel", json={"requestId": cancel_id}
    ).json()
    assert replay["summary"] == result["summary"]


def test_recovered_due_expired_superseded_and_away_recheck(scene_context):
    ctx = scene_context
    scene = create(ctx, [literal(ctx.info["lightId"], "brightness", 45, delay=2)])
    execution = trigger(ctx, scene)
    # Reconstruct strategy against the same durable task; duplicate due notification is harmless.
    rebuilt = SceneStrategy(ctx.uow, ctx.runtime.control, ctx.env, ctx.runtime.bus, ctx.env.clock)
    ctx.scenes = rebuilt
    ctx.env.clock.value += timedelta(seconds=2)
    assert drain(ctx, execution["id"])["status"] == "success"
    with ctx.uow() as repo:
        schedule = next(s for s in repo.schedules(["success"]) if s["executionId"] == execution["id"])
    rebuilt.handle_due(schedule["id"])
    assert (
        len(
            ctx.client.get("/api/scene-executions/" + execution["id"]).json()["actions"][0][
                "commandRequestIds"
            ]
        )
        == 1
    )
    expired = trigger(ctx, scene)
    ctx.env.clock.value += timedelta(seconds=63)
    result = drain(ctx, expired["id"])
    assert result["actions"][0]["reason"] == "expired"
    inject(ctx, "presence", False)
    stale = trigger(ctx, scene)
    request_id = str(uuid4())
    manual = ctx.client.post(
        "/api/devices/" + ctx.info["lightId"] + "/commands",
        json={"requestId": request_id, "capability": "brightness", "value": 70},
    )
    assert manual.status_code == 202 and completed(ctx.client, request_id)["status"] == "success"
    ctx.env.clock.value += timedelta(seconds=2)
    assert drain(ctx, stale["id"])["actions"][0]["reason"] == "superseded"
    release(ctx, ctx.info["lightId"])
    away = next(s for s in all_scenes(ctx) if s["mode"] == "away")
    edited = {k: v for k, v in away.items() if k not in {"id", "version"}}
    edited["actions"] = [literal(ctx.info["lightId"], "power", False, delay=2)]
    response = ctx.client.put(
        "/api/scenes/" + away["id"], json={**edited, "expectedVersion": away["version"]}
    )
    assert response.status_code == 200
    execution = trigger(ctx, response.json())
    inject(ctx, "presence", True)
    ctx.env.clock.value += timedelta(seconds=2)
    assert drain(ctx, execution["id"])["actions"][0]["reason"] == "away_someone_home"
    # Restore the persistent builtin definition after this synthetic condition experiment.
    ctx.client.put(
        "/api/scenes/" + away["id"],
        json={
            **{k: v for k, v in away.items() if k not in {"id", "version"}},
            "expectedVersion": response.json()["version"],
        },
    )


def test_continuous_thermal_lifecycle_no_lease_extension(scene_context):
    ctx = scene_context
    release(ctx, ctx.info["hvacId"])
    inject(ctx, "temperature", 32)
    inject(ctx, "outdoorTemperature", 34)
    inject(ctx, "humidity", 75)
    with ctx.uow() as repo:
        repo.put_document(
            "thermal-runtime:" + ctx.info["hvacId"], {"lastSwitchSimSeconds": None, "automatic": False}
        )
    scene = create(
        ctx,
        [{"id": "t", "deviceId": ctx.info["hvacId"], "strategyRef": "thermal_comfort", "delaySeconds": 0}],
        lease=30,
    )
    result = drain(ctx, trigger(ctx, scene)["id"])
    assert result["status"] == "success"
    with ctx.uow() as repo:
        key, controller = next(
            (k, c) for k, c in repo.documents("controller:") if c["executionId"] == result["id"]
        )
        expires = controller["expiresAt"]
        runtime = repo.require_document("thermal-runtime:" + ctx.info["hvacId"])
        before = {k for k, g in repo.documents("group:") if g["deviceId"] == ctx.info["hvacId"]}
    inject(ctx, "humidity", 60)
    inject(ctx, "outdoorTemperature", 40)
    ctx.scenes.controllers()
    limit = time.monotonic() + 4
    while time.monotonic() < limit:
        with ctx.uow() as repo:
            groups = [
                g
                for k, g in repo.documents("group:")
                if k not in before and g["deviceId"] == ctx.info["hvacId"]
            ]
        if groups and all(
            g["status"] in {"success", "failed", "timeout", "skipped", "cancelled"} for g in groups
        ):
            break
        time.sleep(0.03)
    assert groups and groups[0]["status"] == "success"
    with ctx.uow() as repo:
        assert repo.device(ctx.info["hvacId"]).state["target_temp"] == 27
        assert repo.require_document(key)["expiresAt"] == expires
        assert (
            repo.require_document("thermal-runtime:" + ctx.info["hvacId"])["lastSwitchSimSeconds"]
            == runtime["lastSwitchSimSeconds"]
        )
        count = len(repo.documents("group:"))
    inject(ctx, "temperature", None, False)
    ctx.scenes.controllers()
    with ctx.uow() as repo:
        assert len(repo.documents("group:")) == count
    request_id = str(uuid4())
    ctx.client.post(
        "/api/devices/" + ctx.info["hvacId"] + "/commands",
        json={"requestId": request_id, "capability": "power", "value": False},
    )
    assert completed(ctx.client, request_id)["status"] == "success"
    ctx.scenes.controllers()
    with ctx.uow() as repo:
        assert repo.require_document(key)["status"] == "stopped"
    release(ctx, ctx.info["hvacId"])
    inject(ctx, "temperature", 32)
    result = drain(ctx, trigger(ctx, scene)["id"])
    ctx.env.clock.value += timedelta(seconds=31)
    ctx.scenes.controllers()
    with ctx.uow() as repo:
        current = next(c for _, c in repo.documents("controller:") if c["executionId"] == result["id"])
        assert current["status"] == "stopped" and current["reason"] == "lease_expired"


def test_scene_validation_permissions_and_manual_lease_skip(scene_context):
    ctx = scene_context
    scene = create(ctx, [literal(ctx.info["lightId"], "brightness", 20)])
    bad = deepcopy({k: v for k, v in scene.items() if k not in {"id", "version"}})
    bad["actions"].append(deepcopy(bad["actions"][0]))
    assert ctx.client.post("/api/scenes", json=bad).status_code == 422
    request_id = str(uuid4())
    ctx.client.post(
        "/api/devices/" + ctx.info["lightId"] + "/commands",
        json={"requestId": request_id, "capability": "brightness", "value": 65},
    )
    assert completed(ctx.client, request_id)["status"] == "success"
    result = trigger(ctx, scene)
    assert result["status"] == "failed" and result["actions"][0]["reason"] == "manual_override"
    login = ctx.client.post(
        "/api/auth/login", json={"username": ctx.username + "m", "password": ctx.password}
    ).json()
    ctx.client.headers["X-CSRF-Token"] = login["csrfToken"]
    assert ctx.client.post("/api/scenes", json=bad).status_code == 403
    assert ctx.client.get("/api/scenes").status_code == 200
    assert (
        ctx.client.post(
            "/api/scene-executions/" + result["id"] + "/cancel", json={"requestId": str(uuid4())}
        ).status_code
        == 403
    )


@pytest.mark.parametrize("cause", ["new_scene", "resume", "archive"])
def test_controller_stops_on_each_authority_lifecycle(scene_context, cause):
    ctx = scene_context
    device_id = ctx.info["hvacId"]
    obj = None
    if cause == "archive":
        from test_catalog import instantiate

        templates = ctx.client.get("/api/furniture-types?pageSize=100").json()["items"]
        device_id, obj = instantiate(ctx.client, next(t for t in templates if t["code"] == "wall_ac"))
        with ctx.uow() as repo:
            bindings = repo.require_document("bindings")
            for binding in bindings["rooms"]:
                if binding["roomId"] == ctx.info["roomId"]:
                    binding["hvac"]["deviceId"] = device_id
            repo.put_document("bindings", bindings)
    release(ctx, device_id)
    scene = create(
        ctx, [{"id": "t", "deviceId": device_id, "strategyRef": "thermal_comfort", "delaySeconds": 0}]
    )
    execution = drain(ctx, trigger(ctx, scene)["id"])
    assert execution["status"] == "success"
    with ctx.uow() as repo:
        key = next(k for k, c in repo.documents("controller:") if c["executionId"] == execution["id"])
    if cause == "new_scene":
        newer = create(ctx, [literal(device_id, "power", False)])
        assert drain(ctx, trigger(ctx, newer)["id"])["status"] == "success"
    elif cause == "resume":
        release(ctx, device_id)
    else:
        delayed = create(ctx, [literal(device_id, "power", False, delay=30)])
        pending = trigger(ctx, delayed)
        doc = ctx.client.get("/api/floorplans/home").json()
        assert (
            ctx.client.delete(
                "/api/furniture/" + obj["id"], params={"floorplanVersion": doc["version"]}
            ).status_code
            == 200
        )
        ctx.scenes.reconcile()
        archived_execution = ctx.client.get("/api/scene-executions/" + pending["id"]).json()
        assert archived_execution["actions"][0]["status"] == "cancelled"
        assert archived_execution["actions"][0]["reason"] == "device_archived"
    ctx.scenes.controllers()
    with ctx.uow() as repo:
        controller = repo.require_document(key)
        assert controller["status"] == "stopped"
        assert controller["reason"] == ("spatial_changed" if cause == "archive" else "resume_auto" if cause == "resume" else "superseded")


def test_scene_admission_rollback_and_same_request_retry(scene_context, monkeypatch):
    ctx = scene_context
    scene = create(ctx, [literal(ctx.info["lightId"], "brightness", 33)])
    request_id = str(uuid4())
    with ctx.uow() as repo:
        count = len(repo.executions())
        before_fence = repo.current_fence(ctx.info["lightId"], "brightness")
        before_lease = repo.lease_info(ctx.info["lightId"])
    original = SqlHomeRepository.persist_schedule

    def crash_after_write(repo, value):
        original(repo, value)
        raise RuntimeError("synthetic transaction crash")

    with monkeypatch.context() as patch:
        patch.setattr(SqlHomeRepository, "persist_schedule", crash_after_write)
        response = ctx.client.post(
            "/api/scenes/" + scene["id"] + "/executions", json={"requestId": request_id}
        )
        assert response.status_code == 500
    with ctx.uow() as repo:
        assert len(repo.executions()) == count
        assert repo.execution_request(request_id) is None
        assert repo.current_fence(ctx.info["lightId"], "brightness") == before_fence
        assert repo.lease_info(ctx.info["lightId"]) == before_lease
    assert drain(ctx, trigger(ctx, scene, request_id)["id"])["status"] == "success"


def test_conditions_and_invalid_inputs_no_side_effects(scene_context):
    ctx = scene_context
    conditions = {
        "all": [
            {"kind": "presence", "roomId": ctx.info["roomId"], "equals": False},
            {"kind": "env", "roomId": ctx.info["roomId"], "metric": "humidity", "op": "gte", "value": 70},
        ]
    }
    scene = create(ctx, [literal(ctx.info["lightId"], "brightness", 31)], conditions=conditions)
    inject(ctx, "presence", False)
    inject(ctx, "humidity", 69)
    response = ctx.client.post("/api/scenes/" + scene["id"] + "/executions", json={"requestId": str(uuid4())})
    assert response.status_code == 409
    inject(ctx, "humidity", 75, False)
    assert (
        ctx.client.post(
            "/api/scenes/" + scene["id"] + "/executions", json={"requestId": str(uuid4())}
        ).status_code
        == 409
    )
    inject(ctx, "humidity", 75)
    assert drain(ctx, trigger(ctx, scene)["id"])["status"] == "success"


def test_scene_events_are_published_after_commit(scene_context, monkeypatch):
    ctx = scene_context
    scene = create(ctx, [literal(ctx.info["lightId"], "brightness", 29)])
    observed = []
    original = ctx.runtime.bus.publish

    def checked(kind, data):
        if kind == "scene.updated":
            with ctx.uow() as repo:
                saved = repo.execution(str(data.id))
            assert saved is not None and saved["execution"]["version"] == data.version
            observed.append(data.version)
        original(kind, data)

    monkeypatch.setattr(ctx.runtime.bus, "publish", checked)
    assert drain(ctx, trigger(ctx, scene)["id"])["status"] == "success"
    assert len(observed) >= 2
