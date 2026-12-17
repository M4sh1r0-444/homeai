"""Offline demo switch. Only scripts/demo.py supplies the confirmed target."""
import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.data.database import engine_from
from app.data.home import home_uow
from app.data.orm.auth import User
from app.data.orm.home import FloorplanRow
from app.models.home import SpaceInput
from app.services.catalog.floorplan import FloorplanService
from scripts.stage5_fixture import ensure_scenes


def point(x, y):
    return {"xCm": x, "yCm": y}


def populate(space, templates):
    room = str(uuid4())
    space["rooms"] = [dict(id=room, name="客厅", widthCm=800, depthCm=600, **point(400, 300))]
    corners = [(8, 8), (792, 8), (792, 592), (480, 592), (320, 592), (8, 592), (8, 8)]
    space["walls"] = [dict(id=str(uuid4()), start=point(*a), end=point(*b), thicknessCm=10, heightCm=280)
                      for i, (a, b) in enumerate(zip(corners, corners[1:])) if i != 3]
    for code, name, x, y, w, d in (
        ("ceiling_light", "客厅灯", 400, 245, 42, 42),
        ("wall_ac", "客厅空调", 120, 90, 95, 34),
        ("curtain_panel", "窗帘", 660, 90, 150, 25),
        ("sofa", "沙发", 400, 400, 210, 85),
        ("temperature_sensor", "室温", 110, 270, 32, 32),
        ("humidity_sensor", "湿度", 110, 455, 32, 32),
        ("illuminance_sensor", "光照", 690, 270, 32, 32),
        ("presence_sensor", "人体", 690, 455, 32, 32),
    ):
        space["objects"].append(dict(id=str(uuid4()), typeId=templates[code].id, name=name,
                                     widthCm=w, depthCm=d, heightCm=templates[code].defaultHeightCm,
                                     rotationDeg=0, attributes={}, **point(x, y)))
    return room


def switch(engine, profile):
    uow = home_uow(engine)
    service = FloorplanService(uow)
    with Session(engine) as db:
        user = db.scalar(select(User.id).where(User.username == os.environ["BOOTSTRAP_ADMIN_USERNAME"],
                                                User.role == "admin"))
        exists = db.get(FloorplanRow, "home") is not None
    if not user:
        raise SystemExit("缺少指定的管理员")
    space = dict(schemaVersion=1, widthCm=800, heightCm=600, rooms=[], walls=[], objects=[])
    if not exists:
        service.initialize(SpaceInput(**space), user)
    defaults = Path("app/data/migrations/versions/0005_environment.json")
    config = json.loads(defaults.read_text(encoding="utf-8"))
    with uow() as repo:
        repo.document("simulator", lock=True)
        current = repo.floorplan_lock()
        if profile == "full":
            room = populate(space, {t.code: t for t in repo.furniture_types() if not t.archived})
        for scene in repo.scenes():
            repo.archive_scene(str(scene.id))
        result = service.apply(repo, current.version, SpaceInput(**space), user)
        if profile == "full":
            ids = [str(item.deviceId) for item in result.furniture]
            sensors = {key: dict(deviceId=ids[i], capability=key) for i, key in
                       enumerate(("temperature", "humidity", "illuminance", "presence"), 4)}
            config["bindings"]["rooms"] = [dict(
                roomId=room, lights=[dict(deviceId=ids[0], powerKey="power")], sensors=sensors,
                hvac=dict(deviceId=ids[1], powerKey="power", modeKey="mode", targetKey="target_temp",
                          coolValue="cool", heatValue="heat", dryValue="dry"),
                curtain=dict(deviceId=ids[2], positionKey="position"))]
            config["simulator"].update(paused=False, seed=42, userId=user, profile="hot_humid", rooms={
                room: dict(temperature=32, humidity=75, illuminance=0, indoorIlluminance=0, presence=True)})
        now = datetime.now(UTC)
        config["settings"]["updatedAt"] = now.isoformat()
        for key, data in config.items():
            repo.put_document(key, data)
        if profile == "full":
            ensure_scenes(repo)
        repo.audit_automation("demo." + profile, user, now)
        summary = dict(profile=profile, version=result.document.version, objects=len(result.furniture),
                       devices=len(result.devicesCreated), archived=len(result.devicesArchived),
                       scenes=len(repo.scenes()), templates=len(repo.furniture_types()))
    print(json.dumps(summary))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["blank", "full"])
    parser.add_argument("project")
    args = parser.parse_args()
    settings = Settings.from_env()
    if (settings.app_env != "development" or os.getenv("DEMO_MODE") != "true"
            or settings.db_host != "mysql" or not settings.db_name.endswith("_demo")
            or not args.project.endswith("-demo")
            or input() != f"{args.project}/{settings.db_name}/{args.profile}"):
        raise SystemExit("拒绝非演示目标或确认不匹配")
    engine = engine_from(settings)
    try:
        switch(engine, args.profile)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
