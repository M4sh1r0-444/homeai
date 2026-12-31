"""Storage operations only; thermal and scene policy lives in strategy."""

import json
from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from app.core.errors import AppError
from app.data.orm.auth import AuditLog
from app.data.orm.automation import AutomationDocumentRow, EnvironmentRow
from app.data.orm.home import CommandRow, DecisionRow, DeviceRow, FenceRow, LeaseRow
from app.models.planned import Reading


class AutomationRepository:
    def invalidate_automation(self, device_ids, reason):
        """Persist caller-selected invalidation; this operation makes no policy decisions."""
        for device_id in sorted(set(device_ids)):
            device = self.device(device_id, lock=True)
            self.advance_fences(device_id, [c.key for c in self.device_type(str(device.deviceTypeId)).capabilities if c.writable])
        for key, controller in self.documents("controller:"):
            if controller["deviceId"] in device_ids and controller["status"] == "active":
                controller.update(status="stopped", reason=reason)
                self.put_document(key, controller)

    def document(self, key, lock=False):
        row = self.row(AutomationDocumentRow, key, lock)
        return {**deepcopy(row.data), "version": row.version} if row else None

    def documents(self, prefix):
        return [
            (row.key, {**deepcopy(row.data), "version": row.version})
            for row in self.db.scalars(
                select(AutomationDocumentRow)
                .where(AutomationDocumentRow.key.startswith(prefix))
                .order_by(AutomationDocumentRow.key)
            )
        ]

    def put_document(self, key, data, bump=True):
        row = self.row(AutomationDocumentRow, key)
        clean = {k: v for k, v in data.items() if k != "version"}
        if row:
            row.data, row.version = clean, row.version + (1 if bump else 0)
        else:
            row = AutomationDocumentRow(key=key, data=clean, version=1)
            self.db.add(row)
        self.db.flush()
        return {**deepcopy(clean), "version": row.version}

    def delete_document(self, key):
        row = self.row(AutomationDocumentRow, key, lock=True)
        if not row:
            return False
        self.db.delete(row)
        self.db.flush()
        return True

    def append_reading(self, room_id, metric, reading):
        self.db.add(
            EnvironmentRow(
                id=str(uuid4()),
                room_id=room_id,
                metric=metric,
                observed_at=reading.observedAt.astimezone(UTC).replace(tzinfo=None),
                reading=reading.model_dump(mode="json"),
            )
        )

    def readings(self, room_id, metric, start, end):
        stmt = select(EnvironmentRow).where(
            EnvironmentRow.room_id == room_id, EnvironmentRow.metric == metric
        )
        if start:
            stmt = stmt.where(EnvironmentRow.observed_at >= start.astimezone(UTC).replace(tzinfo=None))
        if end:
            stmt = stmt.where(EnvironmentRow.observed_at <= end.astimezone(UTC).replace(tzinfo=None))
        return [
            Reading(**row.reading)
            for row in self.db.scalars(stmt.order_by(EnvironmentRow.observed_at, EnvironmentRow.id))
        ]

    def lease_info(self, device_id):
        row = self.row(LeaseRow, device_id)
        return (
            {
                "source": row.source,
                "ownerId": row.owner_id,
                "expiresAt": row.expires_at.replace(tzinfo=UTC).isoformat(),
            }
            if row
            else None
        )

    def write_lease(self, device_id, source, owner_id, expires_at):
        # The device is already locked. Use the current lease, not a pre-lock snapshot.
        row = self.db.get(LeaseRow, device_id, with_for_update=True, populate_existing=True)
        if source is None:
            if row:
                self.db.delete(row)
        else:
            if not row:
                row = LeaseRow(device_id=device_id)
                self.db.add(row)
            row.source, row.owner_id = source, owner_id
            row.expires_at = expires_at.astimezone(UTC).replace(tzinfo=None)
        self.row(DeviceRow, device_id).state_version += 1
        self.db.flush()

    def advance_fences(self, device_id, capabilities):
        values = {}
        for key in capabilities:
            row = self.row(FenceRow, (device_id, key))
            if row is None:
                row = FenceRow(device_id=device_id, capability=key, value=0)
                self.db.add(row)
            row.value += 1
            values[key] = row.value
        self.db.flush()
        return values

    def add_planned_command(self, device_id, request, user_id, source, fence, now):
        existing = self.command(str(request.requestId))
        if existing:
            return existing.command
        self.db.add(
            CommandRow(
                request_id=str(request.requestId),
                device_id=device_id,
                user_id=user_id,
                payload_hash=str(request.requestId),
                capability=request.capability,
                value={"value": request.value},
                source=source,
                status="pending",
                attempts=0,
                version=1,
                fence=fence,
                created_at=now.astimezone(UTC).replace(tzinfo=None),
            )
        )
        self.db.flush()
        self.event(str(request.requestId), "accepted", now)
        return self.command(str(request.requestId)).command

    def record_decision(self, device_id, explanation):
        key = "decision-last:" + device_id
        signature_key = "decision-signature:" + device_id + ":" + (explanation.get("ownerId") or "auto")
        previous = self.document(signature_key)
        signature = json.loads(
            json.dumps(
                {
                    k: explanation.get(k)
                    for k in ("reason", "Tset", "season", "actions", "configVersion", "ownerId",
                              "matchedRules", "candidates", "admitted", "suppressed", "inputValidity", "lease",
                              "bindingVersion", "groupId")
                }
            )
        )
        if previous and previous.get("signature") == signature:
            return
        self.put_document(key, {"signature": signature, "explanation": explanation})
        self.put_document(signature_key, {"signature": signature})
        self.db.add(
            DecisionRow(
                id=str(uuid4()),
                request_id=explanation.get("requestId") or str(uuid4()),
                explanation=json.dumps({**explanation, "deviceId": device_id}, ensure_ascii=False),
            )
        )

    def decisions(self, device_id=None, start=None, end=None):
        values = []
        for row in self.db.scalars(select(DecisionRow).order_by(DecisionRow.id)):
            try:
                data = json.loads(row.explanation)
            except ValueError:
                continue
            if not isinstance(data, dict) or "realTime" not in data:
                continue
            if device_id and data.get("deviceId") != device_id:
                continue
            instant = datetime.fromisoformat(data["realTime"])
            if start and instant < start:
                continue
            if end and instant > end:
                continue
            values.append({"decisionId": row.id, **data})
        return sorted(values, key=lambda item: (item["realTime"], item["decisionId"]))

    def audit_automation(self, action, user_id, now):
        self.db.add(
            AuditLog(
                id=str(uuid4()), action=action, user_id=user_id, at=now.astimezone(UTC).replace(tzinfo=None)
            )
        )

    def require_document(self, key):
        value = self.document(key)
        if value is None:
            raise AppError(404, "NOT_FOUND", "配置不存在")
        return value
