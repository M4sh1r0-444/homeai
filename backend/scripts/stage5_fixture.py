"""Explicit additive synthetic fixture; never reset the home or existing device state."""

from datetime import UTC, datetime
from uuid import uuid4

from app.models.home import SpaceInput


def display_bounds(item):
    width = max(item["widthCm"], 90)
    depth = item["depthCm"] + 50
    if item.get("rotationDeg", 0):
        width = depth = max(width, depth) * 1.5
    return (
        item["xCm"] - width / 2,
        item["yCm"] - item["depthCm"] / 2,
        item["xCm"] + width / 2,
        item["yCm"] + depth - item["depthCm"] / 2,
    )


def arrange(room, objects, occupied):
    """Avoid the editor's label hit areas as well as existing furniture bodies."""
    left, top = room.xCm - room.widthCm / 2, room.yCm - room.depthCm / 2
    boxes = [display_bounds(item) for item in occupied]
    for obj in objects:
        found = False
        for row in range(max(0, int((room.depthCm - 125) // 100) + 1)):
            for column in range(max(0, int((room.widthCm - 200) // 200) + 1)):
                candidate = {**obj, "xCm": left + 100 + column * 200, "yCm": top + 60 + row * 100}
                box = display_bounds(candidate)
                if all(
                    box[2] + 5 <= b[0] or b[2] + 5 <= box[0] or box[3] + 5 <= b[1] or b[3] + 5 <= box[1]
                    for b in boxes
                ):
                    obj.update(xCm=candidate["xCm"], yCm=candidate["yCm"])
                    boxes.append(box)
                    found = True
                    break
            if found:
                break
        if not found:
            raise RuntimeError("房间没有足够的无遮挡演示位置；未保存空间，请先调整合成配置的目标房间")


def provision(uow, floorplan, user_id):
    with uow() as repo:
        current = repo.document("stage5-fixture")
        if current:
            ensure_scenes(repo)
            return current
        document = repo.floorplan()
        if not document.rooms:
            raise RuntimeError("请先建立至少一个房间，演示配置不替用户选择户型")
        room = document.rooms[0]
        templates = {item.code: item for item in repo.furniture_types() if not item.archived}
    values = document.model_dump(mode="json", exclude={"id", "version", "updatedAt"})
    codes = [
        "wall_ac",
        "curtain_panel",
        "ceiling_light",
        "temperature_probe",
        "humidity_probe",
        "illuminance_probe",
        "presence_probe",
    ]
    # Resolve the registered sensor template via its declared capability, never a display name.
    with uow() as repo:
        types = {str(t.id): t for t in repo.device_types()}
        for i, metric in enumerate(("temperature", "humidity", "illuminance", "presence"), 3):
            candidates = [
                t
                for t in templates.values()
                if t.deviceTypeId
                and any(
                    cap.key == metric and not cap.writable for cap in types[str(t.deviceTypeId)].capabilities
                )
            ]
            if not candidates:
                raise RuntimeError("缺少已注册传感器模板：" + metric)
            codes[i] = candidates[0].code
    objects = []
    for i, code in enumerate(codes):
        template = templates[code]
        obj = {
            "id": str(uuid4()),
            "typeId": str(template.id),
            "name": "第五阶段演示·" + template.name,
            "xCm": room.xCm - min(100, room.widthCm / 4) + (i % 4) * min(60, room.widthCm / 8),
            "yCm": room.yCm - min(60, room.depthCm / 4) + (i // 4) * min(80, room.depthCm / 4),
            "widthCm": min(30, room.widthCm / 10),
            "depthCm": min(30, room.depthCm / 10),
            "heightCm": 30,
            "rotationDeg": 0,
            "attributes": {},
        }
        objects.append(obj)
    arrange(room, objects, values["objects"])
    values["objects"].extend(objects)
    result = floorplan.save(document.version, SpaceInput(**values), user_id)
    device_ids = {str(item.id): str(item.deviceId) for item in result.furniture}
    ids = [device_ids[obj["id"]] for obj in objects]
    binding = {
        "roomId": str(room.id),
        "lights": [{"deviceId": ids[2], "powerKey": "power"}],
        "hvac": {
            "deviceId": ids[0],
            "powerKey": "power",
            "modeKey": "mode",
            "targetKey": "target_temp",
            "coolValue": "cool",
            "heatValue": "heat",
            "dryValue": "dry",
        },
        "curtain": {"deviceId": ids[1], "positionKey": "position"},
        "sensors": {
            metric: {"deviceId": ids[i + 3], "capability": metric}
            for i, metric in enumerate(("temperature", "humidity", "illuminance", "presence"))
        },
    }
    with uow() as repo:
        repo.document("simulator", lock=True)
        bindings = repo.require_document("bindings")
        bindings["rooms"] = [b for b in bindings["rooms"] if b["roomId"] != str(room.id)] + [binding]
        repo.put_document("bindings", bindings)
        info = {
            "roomId": str(room.id),
            "hvacId": ids[0],
            "curtainId": ids[1],
            "lightId": ids[2],
            "sensorIds": ids[3:],
            "objectIds": [obj["id"] for obj in objects],
        }
        repo.put_document("stage5-fixture", info)
        ensure_scenes(repo)
        repo.audit_automation("stage5.fixture.append", user_id, datetime.now(UTC))
    return info


def repair_layout(uow, floorplan, user_id):
    with uow() as repo:
        info = repo.require_document("stage5-fixture")
        document = repo.floorplan()
    values = document.model_dump(mode="json", exclude={"id", "version", "updatedAt"})
    own = set(info["objectIds"])
    objects = [o for o in values["objects"] if o["id"] in own]
    if len(objects) != len(own) or any(not o["name"].startswith("第五阶段演示·") for o in objects):
        raise RuntimeError("演示实例已被用户编辑或删除，拒绝自动调整")
    room = next(r for r in document.rooms if str(r.id) == info["roomId"])
    arrange(room, objects, [o for o in values["objects"] if o["id"] not in own])
    floorplan.save(document.version, SpaceInput(**values), user_id)
    return info


def ensure_scenes(repo):
    import json
    from pathlib import Path

    from app.models.planned import Scene

    definitions = json.loads(Path(__file__).with_name("stage5_scenes.json").read_text(encoding="utf-8"))
    existing = {s.mode for s in repo.scenes()}
    for definition in definitions:
        if definition["mode"] in existing:
            continue
        actions = []
        for binding in repo.require_document("bindings")["rooms"]:
            for spec in definition["actions"]:
                refs = (
                    binding["lights"]
                    if spec["role"] == "lights"
                    else [binding[spec["role"]]]
                    if binding.get(spec["role"])
                    else []
                )
                for ref in refs:
                    actions.append(
                        {k: v for k, v in spec.items() if k != "role"}
                        | {"id": "a" + str(len(actions) + 1), "deviceId": ref["deviceId"], "delaySeconds": 0}
                    )
        if actions:
            repo.persist_scene(
                Scene(
                    id=uuid4(),
                    name=definition["name"],
                    mode=definition["mode"],
                    enabled=True,
                    conditions={"all": []},
                    actions=actions,
                    leaseSeconds=definition["leaseSeconds"],
                    version=1,
                )
            )


def main():
    import argparse
    import os

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.core.config import Settings
    from app.data.database import engine_from
    from app.data.home import home_uow
    from app.data.orm.auth import User
    from app.services.catalog.floorplan import FloorplanService

    settings = Settings.from_env()
    parser = argparse.ArgumentParser()
    parser.add_argument("--repair-layout", action="store_true", help="仅重新布放明确合成实例，保留ID和状态")
    args = parser.parse_args()
    if os.environ.get("DEMO_MODE") != "true" or settings.app_env == "production":
        raise SystemExit("仅允许显式演示环境追加合成配置")
    engine = engine_from(settings)
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.role == "admin"))
        user_id = user.id
    result = provision(home_uow(engine), FloorplanService(home_uow(engine)), user_id)
    if args.repair_layout:
        result = repair_layout(home_uow(engine), FloorplanService(home_uow(engine)), user_id)
    print("Synthetic stage5 fixture ready:", result)
    engine.dispose()


if __name__ == "__main__":
    main()
