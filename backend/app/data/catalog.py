from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select

from app.data.orm.auth import AuditLog
from app.data.orm.home import (
    CapabilityRow,
    CategoryRow,
    DeviceRow,
    DeviceTypeRow,
    FurnitureRow,
    FurnitureTypeRow,
)
from app.models.home import CategoryInput


class CatalogRepository:
    def categories(self):
        return [CategoryInput(code=row.code, name=row.name) for row in self.db.scalars(select(CategoryRow).order_by(CategoryRow.code))]

    def add_category(self, value, user_id):
        self.db.add(CategoryRow(**value.model_dump()))
        self.audit_catalog("category.create", user_id)
        self.db.flush()

    def type_references(self, resource, key):
        if resource == "device-types":
            return (self.db.scalar(select(func.count()).select_from(DeviceRow).where(DeviceRow.device_type_id == key))
                    + self.db.scalar(select(func.count()).select_from(FurnitureTypeRow).where(FurnitureTypeRow.device_type_id == key)))
        return self.db.scalar(select(func.count()).select_from(FurnitureRow).where(FurnitureRow.type_id == key))

    def persist_type(self, resource, value, user_id):
        key = str(value.id)
        if resource == "device-types":
            row = self.row(DeviceTypeRow, key)
            if row is None:
                row = DeviceTypeRow(id=key, code=value.code)
                self.db.add(row)
            row.name, row.icon_key, row.version, row.archived = value.name, value.iconKey, value.version, value.archived
            self.db.flush()
            caps = {row.key: row for row in self.db.scalars(select(CapabilityRow).where(CapabilityRow.device_type_id == key))}
            for name, cap in caps.items():
                if name not in {item.key for item in value.capabilities}:
                    self.db.delete(cap)
            for cap in value.capabilities:
                current = caps.get(cap.key)
                if current is None:
                    current = CapabilityRow(device_type_id=key, key=cap.key)
                    self.db.add(current)
                current.definition = cap.model_dump(mode="json", exclude_none=True)
        else:
            row = self.row(FurnitureTypeRow, key)
            if row is None:
                row = FurnitureTypeRow(id=key, code=value.code)
                self.db.add(row)
            row.category, row.device_type_id = value.category, str(value.deviceTypeId) if value.deviceTypeId else None
            row.version, row.archived = value.version, value.archived
            row.definition = value.model_dump(mode="json", exclude={"id", "version", "archived"})
        self.audit_catalog(resource + ".save.v" + str(value.version), user_id)
        self.db.flush()

    def audit_catalog(self, action, user_id):
        self.db.add(AuditLog(id=str(uuid4()), action=action, user_id=user_id, at=datetime.now(UTC).replace(tzinfo=None)))
