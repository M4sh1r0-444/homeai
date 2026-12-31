import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from app.models.automation import ReadingInjection, SimulationProfile
from app.models.planned import BindingsWrite, SimulatorWrite
from app.services.strategy.environment import EnvironmentStrategy, quantize_sensor, should_report_sensor
from scripts.stage5_fixture import provision


class FixedClock:
    def __init__(self):
        self.value = datetime.now(UTC)

    def now(self):
        return self.value


@pytest.fixture
def environment_context(full_context):
    ctx = full_context
    info = provision(ctx.uow, ctx.runtime.floorplan, ctx.session["user"]["id"])
    env = ctx.runtime.environment
    ctx.client.portal.call(env.stop)
    ctx.client.portal.call(ctx.runtime.scenes.stop)
    with ctx.uow() as repo:
        original = {key: repo.require_document(key) for key in ("simulator", "bindings", "settings")}
        s = repo.require_document("simulator")
        s["paused"] = True
        repo.put_document("simulator", s)
        for device_id in (info["hvacId"], info["lightId"], info["curtainId"]):
            repo.device(device_id, lock=True)
            repo.write_lease(device_id, None, None, None)
        repo.put_document("thermal-runtime:" + info["hvacId"], {"lastSwitchSimSeconds":None,"automatic":False})
    ctx.runtime.configuration.save_bindings(BindingsWrite(expectedVersion=original["bindings"]["version"],
        rooms=original["bindings"]["rooms"]), ctx.session["user"]["id"])
    env.profile(SimulationProfile(expectedVersion=env.simulator().version, profile="hot_humid", seed=42,
                                simulationTime="2026-07-01T06:00:00Z"), ctx.session["user"]["id"])
    env.clock = FixedClock()
    # A persistent test DB may already have this synthetic HVAC on at the desired
    # target. Establish the off baseline through a real ACK before testing startup order.
    from uuid import uuid4

    from test_control import completed
    ctx.client.post('/api/simulator/devices/'+info['hvacId']+'/fault',json={'kind':'none','durationSeconds':0})
    request_id=str(uuid4())
    accepted=ctx.client.post('/api/devices/'+info['hvacId']+'/commands',json={'requestId':request_id,'capability':'power','value':False})
    assert accepted.status_code==202 and completed(ctx.client,request_id)['status']=='success'
    with ctx.uow() as repo:
        repo.device(info['hvacId'],lock=True)
        repo.write_lease(info['hvacId'],None,None,None)
        repo.put_document('thermal-runtime:'+info['hvacId'],{'lastSwitchSimSeconds':None,'automatic':False,'confirmedPower':False,'confirmedMode':repo.device(info['hvacId']).state['mode']})
    ctx.info, ctx.env = info, env
    with ctx.uow() as repo:
        ctx.group_baseline = {key for key, _ in repo.documents("group:")}
    yield ctx
    with ctx.uow() as repo:
        for key, saved in original.items():
            if key == "simulator":
                saved["paused"] = True
            repo.put_document(key, saved)


def wait_group(ctx):
    limit = time.monotonic() + 5
    while time.monotonic() < limit:
        with ctx.uow() as repo:
            groups = [g for key,g in repo.documents("group:") if key not in ctx.group_baseline and g["deviceId"] == ctx.info["hvacId"]]
        if groups and all(g["status"] in {"success","failed","timeout","skipped","cancelled"} for g in groups):
            return max(groups,key=lambda g:g["createdAt"])
        time.sleep(.04)
    pytest.fail("温控动作组没有终结")


def test_validity_pause_stale_offline_recovery_and_clock(environment_context):
    ctx=environment_context
    env,room=ctx.env,ctx.info["roomId"]
    env.tick(advance=False)
    assert all(getattr(env.latest().rooms[0],m).valid for m in ("temperature","humidity","illuminance","presence","outdoorTemperature"))
    before=env.simulator().simulationTime
    env.tick()
    assert env.simulator().simulationTime == before
    env.clock.value += timedelta(seconds=11)
    assert env.latest().rooms[0].temperature.reason == "stale"
    env.inject(room,ReadingInjection(metric="humidity",value=75,valid=False,durationSeconds=30),ctx.session["user"]["id"])
    assert env.latest().rooms[0].humidity.valid is False
    env.inject(room,ReadingInjection(metric="humidity",value=75,valid=True,durationSeconds=0),ctx.session["user"]["id"])
    assert env.latest().rooms[0].humidity.valid
    sensor=ctx.info["sensorIds"][0]
    with ctx.uow() as repo:
        repo.set_fault(sensor,"offline",env.clock.now()+timedelta(seconds=60),env.clock.now(),False)
    assert env.latest().rooms[0].temperature.reason == "sensor_offline"
    with ctx.uow() as repo:
        repo.set_fault(sensor,"none",None,env.clock.now(),True)
    env.tick(advance=False)
    assert env.latest().rooms[0].temperature.valid
    cfg=env.simulator()
    env.configure(SimulatorWrite(expectedVersion=cfg.version,paused=False,speed=60,seed=cfg.seed),ctx.session["user"]["id"])
    env.tick()
    assert (env.simulator().simulationTime-before).total_seconds() == 60


def test_thermal_real_commands_ack_runtime_and_reconstruction(environment_context):
    ctx=environment_context
    env=ctx.env
    # Establish distinct prerequisite values, so this checks real mode -> target -> power ACK order.
    from uuid import uuid4

    from test_control import completed
    for capability, value in [("mode", "heat"), ("target_temp", 18)]:
        request_id = str(uuid4())
        assert ctx.client.post('/api/devices/'+ctx.info['hvacId']+'/commands',
            json={'requestId':request_id,'capability':capability,'value':value}).status_code == 202
        assert completed(ctx.client, request_id)['status'] == 'success'
    with ctx.uow() as repo:
        repo.write_lease(ctx.info['hvacId'], None, None, None)
    s=env.simulator()
    env.configure(SimulatorWrite(expectedVersion=s.version,paused=False,speed=60,seed=s.seed),ctx.session["user"]["id"])
    env.tick(advance=False)
    env.evaluate_all()
    group=wait_group(ctx)
    assert group["status"] == "success"
    with ctx.uow() as repo:
        device=repo.device(ctx.info["hvacId"])
        runtime=repo.require_document("thermal-runtime:"+str(device.id))
        commands=[repo.command(step["requestId"]).command for step in group["steps"]]
        saved=deepcopy(repo.require_document("simulator"))
    assert device.state["power"] is True and runtime["automatic"] is True
    assert [c.capability for c in commands] == ["mode","target_temp","power"]
    assert all(c.status == "success" for c in commands)
    rebuilt=EnvironmentStrategy(ctx.uow,ctx.runtime.control,ctx.runtime.bus,env.integrator,env.clock)
    assert rebuilt.simulator().simulationTime == env.simulator().simulationTime
    rebuilt.tick()
    with ctx.uow() as repo:
        assert repo.require_document("thermal-runtime:"+str(device.id)) == runtime
        assert repo.require_document("simulator")["randomState"] != saved["randomState"]
    env.inject(ctx.info["roomId"],ReadingInjection(metric="humidity",value=None,valid=False,durationSeconds=60),ctx.session["user"]["id"])
    env.evaluate_all()
    with ctx.uow() as repo:
        assert repo.require_document("decision-last:"+ctx.info["hvacId"])["explanation"]["reason"] == "invalid_readings"
    # Finish the synthetic device off through the existing manual strategy/real gateway.
    response=ctx.client.post('/api/devices/'+ctx.info["hvacId"]+'/commands',json={"requestId":str(uuid4()),"capability":"power","value":False})
    assert completed(ctx.client,response.json()["requestId"])["status"] == "success"


def test_environment_api_validation_permissions_and_history(environment_context):
    ctx=environment_context
    c=ctx.client
    env=ctx.env
    env.tick(advance=False)
    info=c.get('/api/env/latest').json()
    assert info["rooms"][0]["temperature"]["value"] == 32
    params={"roomId":ctx.info["roomId"],"metric":"temperature","pageSize":1}
    history=c.get('/api/env/readings',params=params)
    assert history.status_code == 200 and len(history.json()["items"]) == 1
    assert c.get('/api/env/readings',params={**params,"from":"2026-07-01T00:00:00"}).status_code == 422
    simulator=c.get('/api/simulator').json()
    assert c.put('/api/simulator',json={"expectedVersion":simulator["version"],"paused":True,"speed":60,"seed":999}).status_code == 409
    assert c.post('/api/simulator/rooms/'+ctx.info["roomId"]+'/reading',json={"metric":"presence","value":3,"valid":True,"durationSeconds":60}).status_code == 422
    login=c.post('/api/auth/login',json={"username":ctx.username+'m',"password":ctx.password}).json()
    c.headers['X-CSRF-Token']=login['csrfToken']
    assert c.get('/api/env/latest').status_code == 200
    assert c.put('/api/simulator',json={"expectedVersion":simulator['version'],"paused":False,"speed":1,"seed":42}).status_code == 403


def test_complete_warming_cooling_curve_with_real_ack(environment_context):
    import json
    from pathlib import Path

    ctx=environment_context
    env=ctx.env
    # Fixed-clock synthetic night/day experiment. Every state transition still uses real gateway ACK/MySQL.
    with ctx.uow() as repo:
        s=repo.document("simulator",lock=True)
        s.update(paused=False,speed=60,simulationTime="2026-07-01T10:00:00+00:00",randomState=None)
        s["rooms"][ctx.info["roomId"]].update(temperature=24,humidity=60)
        repo.put_document("simulator",s)
    samples=[]
    last=False
    changes=[]
    for i in range(1100):
        env.clock.value += timedelta(seconds=1)
        env.tick()
        env.evaluate_all()
        with ctx.uow() as repo:
            active=any(g["deviceId"]==ctx.info["hvacId"] and g["status"] in {"pending","sent"} for _,g in repo.documents("group:"))
        if active:
            wait_group(ctx)
        latest=env.latest().rooms[0]
        with ctx.uow() as repo:
            device=repo.device(ctx.info["hvacId"])
        on=device.state["power"]
        samples.append({"simulationAt":latest.temperature.simulationAt.isoformat(),"Tin":latest.temperature.value,
                        "Tout":latest.outdoorTemperature.value,"power":on,"Tset":device.state["target_temp"]})
        if on != last:
            changes.append({"index":i,"power":on})
            last=on
        if len(changes)>=2 and changes[-1]["power"] is False:
            break
    assert [v["power"] for v in changes[:2]] == [True,False]
    assert samples[changes[0]["index"]]["Tin"] > samples[0]["Tin"]
    assert samples[-1]["Tin"] < samples[changes[0]["index"]]["Tin"]
    path=Path('/evidence/t11-curve.json')
    if path.parent.exists():
        path.write_text(json.dumps({"kind":"fixed_clock_real_gateway_mysql","seed":42,"speed":60,"transitions":changes,"samples":samples},indent=2),encoding='utf-8')


def test_sensor_quantization_and_deadband():
    assert quantize_sensor("temperature", 29.350481) == 29.4
    assert quantize_sensor("humidity", 65.14) == 65.1
    assert quantize_sensor("illuminance", 597.6) == 598
    assert quantize_sensor("presence", True) is True
    assert should_report_sensor("temperature", None, 25.0, sample_due=False, injected=False) is True
    assert should_report_sensor("temperature", 25.0, 25.0, sample_due=True, injected=False) is False
    assert should_report_sensor("temperature", 25.0, 25.1, sample_due=False, injected=False) is False
    assert should_report_sensor("temperature", 25.0, 25.1, sample_due=True, injected=False) is True
    assert should_report_sensor("temperature", 25.0, 25.1, sample_due=False, injected=True) is True
    assert should_report_sensor("humidity", 60.0, 60.4, sample_due=True, injected=False) is False
    assert should_report_sensor("humidity", 60.0, 60.5, sample_due=True, injected=False) is True
    assert should_report_sensor("illuminance", 100, 104, sample_due=True, injected=False) is False
    assert should_report_sensor("illuminance", 100, 105, sample_due=True, injected=False) is True
    assert should_report_sensor("presence", False, False, sample_due=True, injected=False) is False
    assert should_report_sensor("presence", False, True, sample_due=False, injected=False) is True

