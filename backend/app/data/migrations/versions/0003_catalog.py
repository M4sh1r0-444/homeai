"""Frozen local template library, additive; never replace existing user configuration."""
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from alembic import op
from sqlalchemy import text

revision = "0003_catalog"
down_revision = "0002_home"


def upgrade():
    db = op.get_bind()
    data = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
    for category in data["categories"]:
        if not db.scalar(text("SELECT code FROM categories WHERE code=:code"), category):
            db.execute(text("INSERT INTO categories(code,name) VALUES(:code,:name)"), category)
    for item in data["deviceTypes"]:
        key = db.scalar(text("SELECT id FROM device_types WHERE code=:code"), item)
        if key:
            continue
        key = "22222222-2222-4222-8222-222222222222" if item["code"] == "light" else str(uuid5(NAMESPACE_URL, "homeai/device/" + item["code"]))
        db.execute(text("INSERT INTO device_types(id,code,name,icon_key,version,archived) VALUES(:id,:code,:name,:iconKey,1,0)"), {**item, "id": key})
        for cap in item["capabilities"]:
            db.execute(text("INSERT INTO capabilities(device_type_id,`key`,definition) VALUES(:id,:key,:definition)"), {"id": key, "key": cap["key"], "definition": json.dumps(cap, ensure_ascii=False)})
    for source in data["furnitureTypes"]:
        if db.scalar(text("SELECT id FROM furniture_types WHERE code=:code"), source):
            continue
        item = dict(source)
        code = item.pop("deviceTypeCode")
        item["deviceTypeId"] = db.scalar(text("SELECT id FROM device_types WHERE code=:code"), {"code": code}) if code else None
        db.execute(text("INSERT INTO furniture_types(id,code,category,device_type_id,definition,version,archived) VALUES(:id,:code,:category,:deviceTypeId,:definition,1,0)"), {
            **item, "id": "66666666-6666-4666-8666-666666666666" if item["code"] == "ceiling_light" else str(uuid5(NAMESPACE_URL, "homeai/template/" + item["code"])), "definition": json.dumps(item, ensure_ascii=False)})


def downgrade():
    raise RuntimeError("拒绝删除可能已被实例引用的配置")
