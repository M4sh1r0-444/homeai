"""Validated semantic configuration, independent of device type names."""

from datetime import UTC, datetime

from app.core.errors import AppError
from app.models.planned import Bindings, StrategySettings
from app.services.strategy.environment import binding_valid, version_check


def reject(message):
    raise AppError(422, "VALIDATION_ERROR", message)


class ConfigurationStrategy:
    def __init__(self, uow, bus):
        self.uow, self.bus = uow, bus

    def settings(self):
        with self.uow() as repo:
            return StrategySettings(**repo.require_document("settings"))

    def save_settings(self, body, user_id):
        values = body.values.model_dump()
        for low, high in [
            ("outdoorWinter", "outdoorSummer"),
            ("transitionLow", "transitionHigh"),
            ("lightOnLux", "lightOffLux"),
            ("dehumidifyOff", "dehumidifyOn"),
        ]:
            if values[low] >= values[high]:
                reject(low + " 必须小于 " + high)
        summer, winter = values["summerMonths"], values["winterMonths"]
        if len(set(summer)) != len(summer) or len(set(winter)) != len(winter) or set(summer) & set(winter):
            reject("季节月份不可重复或交叠")
        if values["hysteresisC"] * 2 != int(values["hysteresisC"] * 2):
            reject("滞回必须为0.5℃步长")
        if any(not value.is_integer() for k, value in values.items() if k.endswith("Seconds")):
            reject("接管时长、最短启停和无人时长必须为整秒")
        priorities = values["rulePriorities"]
        if (
            not priorities["safety"]
            > priorities["comfort"]
            > priorities["energy"]
            > priorities["convenience"]
        ):
            reject("环境规则优先级须严格递减")
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            current = repo.document("settings", lock=True)
            version_check(current, body.expectedVersion)
            saved = repo.put_document(
                "settings", {"values": values, "updatedAt": datetime.now(UTC).isoformat()}
            )
            repo.audit_automation("settings.strategy", user_id, datetime.now(UTC))
        self.bus.publish("settings.updated", {"version": saved["version"]})
        return StrategySettings(**saved)

    def bindings(self):
        with self.uow() as repo:
            value = repo.require_document("bindings")
            issues = [
                {"roomId": b["roomId"], "reason": "binding_invalid_reconfirm"}
                for b in value["rooms"]
                if not binding_valid(repo, b)
            ]
            return Bindings(**value, issues=issues)

    def save_bindings(self, body, user_id):
        rooms = [b.model_dump(mode="json") for b in body.rooms]
        with self.uow() as repo:
            sim = repo.document("simulator", lock=True)
            current = repo.document("bindings", lock=True)
            version_check(current, body.expectedVersion)
            room_ids = {str(r.id) for r in repo.floorplan().rooms}
            if len({b["roomId"] for b in rooms}) != len(rooms):
                reject("房间绑定不可重复")
            controlled = set()
            for b in rooms:
                if b["roomId"] not in room_ids:
                    reject("绑定房间不存在")

                def cap(ref, key, kind, writable, unit=None):
                    try:
                        device = repo.device(ref["deviceId"], lock=True)
                    except AppError:
                        reject("绑定设备不存在")
                    if device.archived or str(device.roomId) != b["roomId"]:
                        reject("设备必须未归档且属于所选房间")
                    capability = next(
                        (
                            c
                            for c in repo.device_type(str(device.deviceTypeId)).capabilities
                            if c.key == ref[key]
                        ),
                        None,
                    )
                    if (
                        not capability
                        or capability.dataType != kind
                        or capability.writable != writable
                        or (unit and capability.unit != unit)
                    ):
                        reject("语义能力的类型、可写性或单位不匹配")
                    return capability

                for ref in [*b["lights"], *[b[k] for k in ("hvac", "curtain") if b[k]]]:
                    if ref["deviceId"] in controlled:
                        reject("同受控设备不可重复绑定")
                    controlled.add(ref["deviceId"])
                for ref in b["lights"]:
                    cap(ref, "powerKey", "boolean", True)
                if b["hvac"]:
                    h = b["hvac"]
                    cap(h, "powerKey", "boolean", True)
                    mode = cap(h, "modeKey", "enum", True)
                    cap(h, "targetKey", "number", True, "℃")
                    modes = [h[k] for k in ("coolValue", "heatValue", "dryValue")]
                    if len(set(modes)) != 3 or not set(modes) <= set(mode.options):
                        reject("制冷、制热、除湿枚举值须不同且受设备支持")
                if b["curtain"]:
                    c = cap(b["curtain"], "positionKey", "number", True, "%")
                    if c.min > 0 or c.max < 100:
                        reject("窗帘能力须覆盖0～100%")
                for metric, ref in b["sensors"].items():
                    if ref:
                        cap(
                            ref,
                            "capability",
                            "boolean" if metric == "presence" else "number",
                            False,
                            {"temperature": "℃", "humidity": "%", "illuminance": "lx"}.get(metric),
                        )
            old = {b["roomId"]: b for b in current["rooms"]}
            new = {b["roomId"]: b for b in rooms}
            changed = {
                rid
                for rid in old.keys() | new.keys()
                if old.get(rid) != new.get(rid)
                or (repo.document("binding-invalid:" + rid) or {}).get("invalid")
            }
            affected = set()
            for b in [*current["rooms"], *rooms]:
                if b["roomId"] in changed:
                    affected.update(r["deviceId"] for r in b["lights"])
                    affected.update(b[k]["deviceId"] for k in ("hvac", "curtain") if b[k])
            targets = []
            for key in sorted(affected):
                repo.device(key, lock=True)
                lease = repo.lease_info(key)
                if lease and lease["source"] == "manual":
                    continue
                targets.append(key)
                if lease:
                    repo.write_lease(key, None, None, None)
            repo.invalidate_automation(targets, "binding_changed")
            for rid in changed:
                repo.put_document("binding-invalid:" + rid, {"invalid": False})
                repo.put_document("e1-runtime:" + rid, {"absenceSince": None, "dryDemand": False})
                # New bindings never consume the prior sensor's cached values.
                saved = repo.document("latest:" + rid)
                if saved:
                    for reading in saved["readings"].values():
                        reading.update(valid=False, reason="binding_changed_waiting_reading")
                    repo.put_document("latest:" + rid, saved)
            for rid in new:
                if rid not in sim["rooms"]:
                    sim["rooms"][rid] = {
                        "temperature": 25,
                        "humidity": 60,
                        "illuminance": 0,
                        "indoorIlluminance": 0,
                        "presence": True,
                    }
            sim["rooms"] = {k: v for k, v in sim["rooms"].items() if k in new}
            sim["injections"] = {k: v for k, v in sim["injections"].items() if k.split(":")[0] not in changed}
            sim["userId"] = user_id
            repo.put_document("simulator", sim, bump=False)
            saved = repo.put_document("bindings", {"rooms": rooms})
            repo.audit_automation("automation.bindings", user_id, datetime.now(UTC))
            devices = [repo.device(key) for key in affected]
        for device in devices:
            self.bus.publish("device.updated", device)
        return Bindings(**saved)
