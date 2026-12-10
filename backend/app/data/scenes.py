from copy import deepcopy
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.errors import AppError
from app.data.orm.home import ExecutionRow, SceneRow, ScheduledRow
from app.models.planned import Scene


class SceneRepository:
    def scenes(self):
        return [
            Scene(
                **{k: v for k, v in row.definition.items() if k in Scene.model_fields},
                id=row.id,
                version=row.version,
            )
            for row in self.db.scalars(select(SceneRow).order_by(SceneRow.id))
            if not row.definition.get("deleted")
        ]

    def scene(self, key):
        return next((s for s in self.scenes() if str(s.id) == key), None)

    def persist_scene(self, scene):
        key = str(scene.id)
        row = self.row(SceneRow, key)
        if not row:
            row = SceneRow(id=key)
            self.db.add(row)
        row.version = scene.version
        row.definition = scene.model_dump(mode="json", exclude={"id", "version"})
        self.db.flush()

    def archive_scene(self, key):
        row = self.row(SceneRow, key)
        row.definition = {**row.definition, "deleted": True}
        row.version += 1

    def execution(self, key):
        row = self.row(ExecutionRow, key)
        return deepcopy(row.snapshot) if row else None

    def execution_request(self, request_id):
        row = self.db.scalar(select(ExecutionRow).where(ExecutionRow.request_id == request_id))
        return deepcopy(row.snapshot) if row else None

    def executions(self):
        return [
            deepcopy(row.snapshot) for row in self.db.scalars(select(ExecutionRow).order_by(ExecutionRow.id))
        ]

    def persist_execution(self, snapshot):
        value = snapshot["execution"]
        row = self.row(ExecutionRow, value["id"])
        if not row:
            row = ExecutionRow(id=value["id"], request_id=value["requestId"], scene_id=value["sceneId"])
            self.db.add(row)
        row.snapshot = deepcopy(snapshot)
        self.db.flush()

    def scheduled(self, key):
        row = self.row(ScheduledRow, key)
        if not row:
            raise AppError(404, "NOT_FOUND", "持久任务不存在")
        return {
            "id": row.id,
            "executionId": row.execution_id,
            "actionId": row.action_id,
            "dueAt": row.due_at.replace(tzinfo=UTC).isoformat(),
            "status": row.status,
            "plan": deepcopy(row.plan),
        }

    def schedules(self, statuses):
        return [
            self.scheduled(row.id)
            for row in self.db.scalars(
                select(ScheduledRow)
                .where(ScheduledRow.status.in_(statuses))
                .order_by(ScheduledRow.due_at, ScheduledRow.id)
            )
        ]

    def persist_schedule(self, value):
        row = self.row(ScheduledRow, value["id"])
        if not row:
            row = ScheduledRow(id=value["id"], execution_id=value["executionId"], action_id=value["actionId"])
            self.db.add(row)
        row.due_at = datetime.fromisoformat(value["dueAt"]).astimezone(UTC).replace(tzinfo=None)
        row.status, row.plan = value["status"], deepcopy(value["plan"])
        self.db.flush()
