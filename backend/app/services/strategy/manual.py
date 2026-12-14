import hashlib
import json
from datetime import UTC, datetime, timedelta

from app.core.errors import AppError
from app.data.ports.home import HomeUnitOfWork
from app.models.home import FaultState


def payload_digest(device_id, request, user_id):
    value = request.value
    if type(value) is float and value.is_integer():
        value = int(value)
    encoded = json.dumps(
        {"deviceId": device_id, "capability": request.capability, "value": value, "userId": user_id},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


class ManualStrategy:
    def __init__(self, uow: HomeUnitOfWork, control, bus):
        self.uow, self.control, self.bus = uow, control, bus

    def execute(self, device_id, request, user_id):
        digest = payload_digest(device_id, request, user_id)
        request_id = str(request.requestId)
        with self.uow() as repo:
            existing = repo.command(request_id)
        if existing:
            return self._replay(existing, digest, user_id)
        try:
            return self._admit(device_id, request, user_id)
        except AppError as error:
            if error.code != "RESOURCE_IN_USE":
                raise
            # A global unique-key race can involve different device locks. Inspect
            # the winning durable record in a fresh transaction before classifying it.
            with self.uow() as repo:
                existing = repo.command(request_id)
            if existing:
                return self._replay(existing, digest, user_id)
            raise

    def _replay(self, existing, digest, user_id):
        if existing.payload_hash != digest or existing.user_id != user_id:
            raise AppError(409, "IDEMPOTENCY_CONFLICT", "同requestId对应不同用户、设备或内容")
        self.control.notify(str(existing.command.deviceId))
        return existing.command

    def _admit(self, device_id, request, user_id):
        digest = payload_digest(device_id, request, user_id)
        request_id = str(request.requestId)
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            # Device lock serializes admission order and same-device idempotency checks.
            device = repo.device(device_id, lock=True)
            existing = repo.command(request_id)
            if existing:
                if existing.payload_hash != digest or existing.user_id != user_id:
                    raise AppError(409, "IDEMPOTENCY_CONFLICT", "同requestId对应不同用户、设备或内容")
                command = existing.command
            else:
                command = self.admit_in(repo, device, request, user_id, digest)
                device = repo.device(device_id)
        self.publish(device, command)
        return command

    def admit_in(self, repo, device, request, user_id, digest, source="manual"):
        device_id = str(device.id)
        if device.archived:
            raise AppError(404, "NOT_FOUND", "设备已归档")
        if not device.online or device.stale:
            raise AppError(409, "DEVICE_OFFLINE", "设备离线，未受理命令")
        caps = repo.device_type(str(device.deviceTypeId)).capabilities
        cap = next((cap for cap in caps if cap.key == request.capability), None)
        try:
            if not cap or not cap.writable:
                raise ValueError("能力不存在或只读")
            cap.check(request.value)
        except ValueError:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "能力不可写或值的类型、范围、步长无效",
                {"fields": [{"path": "value", "message": "请按设备能力提交合法设值"}]},
            ) from None
        now = datetime.now(UTC)
        lease = repo.lease_info(device_id)
        if (
            not lease
            or lease["source"] != "manual"
            or datetime.fromisoformat(lease["expiresAt"]) <= now
        ):
            repo.invalidate_automation([device_id], "manual_override")
        seconds = repo.require_document("settings")["values"]["manualLeaseSeconds"]
        command = repo.add_command(
            device, request, user_id, digest, now, now + timedelta(seconds=seconds), source
        )
        return command

    def publish(self, device, command):
        # Publish and schedule only after the caller's entire transaction commits.
        self.bus.publish("device.updated", device)
        self.bus.publish("command.updated", command)
        self.control.notify(str(device.id))

    def inject_fault(self, device_id, request, role, demo, user_id, request_id):
        if role != "admin" or not demo:
            raise AppError(403, "FORBIDDEN", "故障注入仅允许演示环境管理员")
        now = datetime.now(UTC)
        kind = request.kind if request.durationSeconds and request.kind != "none" else "none"
        until = now + timedelta(seconds=request.durationSeconds) if kind != "none" else None
        with self.uow() as repo:
            device = repo.set_fault(device_id, kind, until, now, kind != "offline")
            repo.audit_fault(device_id, kind, user_id, request_id, now)
        self.bus.publish("device.updated", device)
        self.control.notify(device_id)
        return FaultState(kind=kind, expiresAt=until, device=device)

    def resume(self, device_id, request_id, user_id):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            previous = repo.document("resume:" + request_id)
            if previous and (previous["deviceId"] != device_id or previous["userId"] != user_id):
                raise AppError(409, "IDEMPOTENCY_CONFLICT", "恢复自动请求号内容不同")
            device = repo.device(device_id, lock=True)
            if device.archived:
                raise AppError(404, "NOT_FOUND", "设备已归档")
            if not previous:
                repo.invalidate_automation([device_id], "resume_auto")
                repo.write_lease(device_id, None, None, None)
                repo.audit_automation("device.resume_auto", user_id, datetime.now(UTC))
                repo.put_document("resume:" + request_id, {"deviceId": device_id, "userId": user_id})
            device = repo.device(device_id)
        self.bus.publish("device.updated", device)
        return {"device": device}
