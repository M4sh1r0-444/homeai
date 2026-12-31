import asyncio
import logging
import math
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from app.core.errors import AppError, DependencyError
from app.core.ports.clock import UtcClock
from app.data.ports.home import HomeUnitOfWork
from app.models.planned import Environment, Reading, Simulator
from app.services.strategy.thermal import evaluate

METRICS = ("temperature", "humidity", "illuminance", "presence", "outdoorTemperature")
RANGES = {
    "temperature": (-50, 80),
    "outdoorTemperature": (-50, 80),
    "humidity": (0, 100),
    "illuminance": (0, 200000),
}
SENSOR_PRECISION = {
    "temperature": 1,
    "humidity": 1,
    "illuminance": 0,
}
SENSOR_DEADBAND = {
    "temperature": 0.1,
    "humidity": 0.5,
    "illuminance": 5.0,
}


def quantize_sensor(metric, value):
    if metric == "presence" or type(value) not in (int, float) or not math.isfinite(value):
        return value
    digits = SENSOR_PRECISION.get(metric)
    if digits is None:
        return value
    rounded = round(float(value), digits)
    return int(rounded) if digits == 0 else rounded


def should_report_sensor(metric, current, reported, sample_due, injected):
    if metric == "presence":
        return current != reported
    if type(current) not in (int, float) or not math.isfinite(current):
        return True
    if injected:
        return current != reported
    if not sample_due:
        return False
    return abs(reported - current) >= SENSOR_DEADBAND.get(metric, 0.0)


def version_check(current, expected):
    if current["version"] != expected:
        raise AppError(409, "VERSION_CONFLICT", "配置已变化，请重新读取")


def reading_valid(metric, value):
    return (
        type(value) is bool
        if metric == "presence"
        else (
            type(value) in (int, float)
            and math.isfinite(value)
            and RANGES[metric][0] <= value <= RANGES[metric][1]
        )
    )


def binding_valid(repo, binding):
    room_id = binding["roomId"]
    if (repo.document("binding-invalid:" + room_id) or {}).get("invalid"):
        return False
    if room_id not in {str(room.id) for room in repo.floorplan().rooms}:
        return False
    references = [*binding["lights"], *[s for s in binding["sensors"].values() if s]]
    references += [item for item in (binding.get("hvac"), binding.get("curtain")) if item]
    try:
        return all(
            not (d := repo.device(ref["deviceId"])).archived and str(d.roomId) == room_id
            for ref in references
        )
    except AppError:
        return False


class EnvironmentStrategy:
    def __init__(self, uow: HomeUnitOfWork, control, bus, integrator, clock=None):
        self.uow, self.control, self.bus, self.integrator = uow, control, bus, integrator
        self.clock = clock or UtcClock()
        self.task = None
        self.running = False

    async def start(self):
        self.running = True
        self.task = asyncio.create_task(self._loop())

    async def stop(self):
        self.running = False
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _loop(self):
        while self.running:
            try:
                reports = await asyncio.to_thread(self.tick)
                for device_id, values in reports:
                    await self.control.report_sensor(device_id, values)
                await asyncio.to_thread(self.evaluate_all)
            except (DependencyError, AppError):
                logging.getLogger("homeai").warning(
                    "environment evaluation waiting for valid configuration/database"
                )
            await asyncio.sleep(1)

    def simulator(self):
        with self.uow() as repo:
            s = repo.require_document("simulator")
            return Simulator(**{k: s[k] for k in ("version", "paused", "speed", "seed", "simulationTime")})

    def configure(self, request, user_id):
        with self.uow() as repo:
            s = repo.document("simulator", lock=True)
            version_check(s, request.expectedVersion)
            if request.seed != s["seed"]:
                raise AppError(409, "CONDITION_BLOCKED", "seed仅允许显式演示配置重置")
            s.update(paused=request.paused, speed=request.speed)
            repo.put_document("simulator", s)
            repo.audit_automation("simulator.configure", user_id, self.clock.now())
        return self.simulator()

    def profile(self, request, user_id):
        with self.uow() as repo:
            s = repo.document("simulator", lock=True)
            version_check(s, request.expectedVersion)
            if not s["paused"]:
                raise AppError(409, "CONDITION_BLOCKED", "请先暂停，再显式重置仿真配置")
            bindings = repo.require_document("bindings")["rooms"]
            s.update(
                seed=request.seed,
                randomState=None,
                simulationTime=request.simulationTime.isoformat(),
                rooms={},
                injections={},
                userId=user_id,
                profile=request.profile,
            )
            hot = request.profile == "hot_humid"
            for b in bindings:
                repo.put_document("e1-runtime:" + b["roomId"], {"absenceSince": None, "dryDemand": False})
                s["rooms"][b["roomId"]] = {
                    "temperature": 32 if hot else 25,
                    "humidity": 75 if hot else 60,
                    "illuminance": 0,
                    "indoorIlluminance": 0,
                    "presence": True,
                }
            s["outdoorTemperature"] = 34 if hot else 22
            repo.put_document("simulator", s)
            # Existing confirmed switch times remain meaningful across explicit time reset.
            old_time = datetime.fromisoformat(repo.require_document("simulator")["simulationTime"])
            for key, runtime in repo.documents("thermal-runtime:"):
                if runtime.get("lastSwitchSimSeconds") is not None:
                    runtime["lastSwitchSimSeconds"] = old_time.timestamp()
                repo.put_document(key, runtime)
            repo.audit_automation("simulator.profile." + request.profile, user_id, self.clock.now())
        return self.simulator()

    def inject(self, room_id, request, user_id):
        if request.valid and not reading_valid(request.metric, request.value):
            raise AppError(422, "VALIDATION_ERROR", "读数类型、单位或合理范围无效")
        with self.uow() as repo:
            s = repo.document("simulator", lock=True)
            if room_id not in s["rooms"]:
                raise AppError(404, "NOT_FOUND", "房间未配置环境仿真")
            key = room_id + ":" + request.metric
            if request.durationSeconds:
                s["injections"][key] = {
                    "value": request.value,
                    "valid": request.valid,
                    "expiresAt": (self.clock.now() + timedelta(seconds=request.durationSeconds)).isoformat(),
                }
            else:
                s["injections"].pop(key, None)
            repo.put_document("simulator", s)
            repo.audit_automation("simulator.reading." + request.metric, user_id, self.clock.now())
        self.tick(advance=False)
        return self.latest()

    def tick(self, advance=True):
        now, reports = self.clock.now(), []
        with self.uow() as repo:
            s = repo.document("simulator", lock=True)
            bindings = repo.require_document("bindings")["rooms"]
            if s["paused"] and advance:
                return reports
            controls = {}
            for b in bindings:
                if not binding_valid(repo, b):
                    continue
                values = {}
                h = b.get("hvac")
                if h:
                    state = repo.device(h["deviceId"]).state
                    values["hvac"] = {
                        "power": state.get(h["powerKey"], False),
                        "target": state.get(h["targetKey"], 26),
                        "mode": {h["coolValue"]: "cool", h["heatValue"]: "heat", h["dryValue"]: "dry"}.get(state.get(h["modeKey"])),
                    }
                if b.get("curtain"):
                    ref = b["curtain"]
                    values["curtain"] = repo.device(ref["deviceId"]).state.get(ref["positionKey"], 100) / 100
                values["light"] = any(
                    repo.device(ref["deviceId"]).state.get(ref["powerKey"]) for ref in b["lights"]
                )
                controls[b["roomId"]] = values
            if advance and s["rooms"]:
                s = self.integrator(s, controls, s["speed"])
            for b in bindings:
                room_id = b["roomId"]
                if room_id not in s["rooms"]:
                    continue
                readings = {}
                valid_binding = binding_valid(repo, b)
                previous = repo.document("latest:" + room_id)
                sample_due = (
                    not previous
                    or "sampledAt" not in previous
                    or (now - datetime.fromisoformat(previous["sampledAt"])).total_seconds() >= 5
                )
                for metric in METRICS:
                    value = (
                        s["outdoorTemperature"]
                        if metric == "outdoorTemperature"
                        else s["rooms"][room_id][metric]
                    )
                    valid, reason = valid_binding, None
                    injection = s["injections"].get(room_id + ":" + metric)
                    active_injection = bool(injection and datetime.fromisoformat(injection["expiresAt"]) > now)
                    if active_injection:
                        value, valid = injection["value"], injection["valid"] and valid
                        reason = None if valid else "injected_invalid"
                    ref = b["sensors"].get(metric)
                    if metric != "outdoorTemperature":
                        if not ref:
                            valid, reason = False, "binding_missing"
                        else:
                            sensor = repo.device(ref["deviceId"])
                            if not sensor.online or sensor.stale or sensor.archived:
                                valid, reason = False, "sensor_offline"
                            if valid and reading_valid(metric, value):
                                reported = quantize_sensor(metric, value)
                                current_val = sensor.state.get(ref["capability"])
                                if should_report_sensor(metric, current_val, reported, sample_due, active_injection):
                                    reports.append((ref["deviceId"], {ref["capability"]: reported}))
                    valid = valid and reading_valid(metric, value)
                    if not valid and not reason:
                        reason = "invalid_binding_or_value"
                    # JSON cannot represent NaN; invalid injection stores null or a finite last value.
                    if type(value) is float and not math.isfinite(value):
                        value = None
                    reading = Reading(
                        value=value,
                        observedAt=now,
                        simulationAt=s["simulationTime"],
                        valid=valid,
                        reason=reason,
                    )
                    readings[metric] = reading.model_dump(mode="json")
                    old_reading = previous["readings"].get(metric) if previous else None
                    if sample_due or (
                        old_reading and (old_reading["valid"], old_reading["reason"]) != (valid, reason)
                    ):
                        repo.append_reading(room_id, metric, reading)
                repo.put_document(
                    "latest:" + room_id,
                    {
                        "readings": readings,
                        "sampledAt": now.isoformat() if sample_due else previous["sampledAt"],
                    },
                )
                gap = previous and (now - datetime.fromisoformat(previous["readings"]["presence"]["observedAt"])).total_seconds() > 10
                if gap or not readings["presence"]["valid"] or readings["presence"]["value"]:
                    key = "e1-runtime:" + room_id
                    runtime = repo.document(key)
                    if runtime and runtime.get("absenceSince") is not None:
                        runtime["absenceSince"] = None
                        repo.put_document(key, runtime)
            repo.put_document("simulator", s, bump=False)
        self.bus.publish("env.updated", self.latest())
        return reports

    def latest_in(self, repo):
        now, rooms = self.clock.now(), []
        sim = repo.require_document("simulator")
        bindings = repo.require_document("bindings")["rooms"]
        for b in bindings:
            saved = repo.document("latest:" + b["roomId"])
            readings = (
                deepcopy(saved["readings"])
                if saved
                else {
                    m: Reading(
                        value=None,
                        observedAt=now,
                        simulationAt=sim["simulationTime"],
                        valid=False,
                        reason="missing",
                    ).model_dump(mode="json")
                    for m in METRICS
                }
            )
            valid_binding = binding_valid(repo, b)
            for metric, reading in readings.items():
                if (now - datetime.fromisoformat(reading["observedAt"])).total_seconds() > 10:
                    reading.update(valid=False, reason="stale")
                if not valid_binding:
                    reading.update(valid=False, reason="binding_invalid")
                ref = b["sensors"].get(metric)
                if ref:
                    d = repo.device(ref["deviceId"])
                    if not d.online or d.stale:
                        reading.update(valid=False, reason="sensor_offline")
            rooms.append({"roomId": b["roomId"], **readings})
        return Environment(simulationTime=sim["simulationTime"], rooms=rooms)

    def latest(self):
        with self.uow() as repo:
            return self.latest_in(repo)

    def thermal_in(self, repo, binding, owner_id=None, check_lease=True, readings=None):
        s = repo.require_document("simulator")
        cfg = repo.require_document("settings")
        h = binding["hvac"]
        device = repo.device(h["deviceId"], lock=True)
        info = {
            "realTime": self.clock.now().isoformat(),
            "simulationTime": s["simulationTime"],
            "configVersion": cfg["version"],
            "ownerId": owner_id,
            "actions": [],
        }
        if s["paused"]:
            return {**info, "reason": "simulation_paused", "valid": False}
        readings = readings or next((r for r in self.latest_in(repo).rooms if str(r.roomId) == binding["roomId"]), None)
        if readings:
            info.update(roomId=binding["roomId"], inputs=readings.model_dump(mode="json", exclude={"roomId"}),
                        bindingVersion=repo.require_document("bindings")["version"])
        if not readings or not all(
            getattr(readings, m).valid for m in ("temperature", "humidity", "outdoorTemperature")
        ):
            return {**info, "reason": "invalid_readings", "valid": False}
        if not device.online or device.stale or device.archived:
            return {**info, "reason": "device_offline"}
        lease = repo.lease_info(str(device.id))
        if (
            check_lease and lease
            and datetime.fromisoformat(lease["expiresAt"]) > self.clock.now()
            and lease["ownerId"] != owner_id
        ):
            return {**info, "reason": "manual_override" if lease["source"] == "manual" else "scene_override"}
        cap = next(
            (c for c in repo.device_type(str(device.deviceTypeId)).capabilities if c.key == h["targetKey"]),
            None,
        )
        if cap is None:
            return {**info, "reason": "binding_invalid"}
        sim_at = datetime.fromisoformat(s["simulationTime"])
        runtime = repo.document("thermal-runtime:" + str(device.id)) or {}
        result = evaluate(
            readings.temperature.value,
            readings.outdoorTemperature.value,
            readings.humidity.value,
            sim_at.astimezone(timezone(timedelta(hours=8))).month,
            device.state,
            runtime,
            sim_at.timestamp(),
            cfg["values"],
            cap,
            h,
        )
        for key, value in result["actions"]:
            capability = next(
                (c for c in repo.device_type(str(device.deviceTypeId)).capabilities if c.key == key), None
            )
            try:
                if not capability or not capability.writable:
                    raise ValueError("unsupported")
                capability.check(value)
            except ValueError:
                result.update(actions=[], reason="incompatible_capability")
                break
        return {**info, **result, "valid": result["reason"] not in {"incompatible_target_range","incompatible_capability"}}

    def evaluate_all(self):
        from app.services.strategy.rules import evaluate_room

        with self.uow() as repo:
            s = repo.document("simulator", lock=True)
            if s["paused"] or not s.get("userId"):
                return
            rooms = {str(r.roomId): r for r in self.latest_in(repo).rooms}
            for b in repo.require_document("bindings")["rooms"]:
                evaluate_room(self, repo, b, s, rooms[b["roomId"]])
