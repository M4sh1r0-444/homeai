from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import DependencyError
from app.data.orm.home import ReceiptRow, VirtualDeviceRow
from app.models.runtime import GatewayResult


class SqlGatewayJournal:
    """Injected storage for virtual hardware, isolated from confirmed application state."""
    def __init__(self, engine):
        self.engine = engine

    def receipt(self, request_id):
        try:
            with Session(self.engine) as db:
                row = db.get(ReceiptRow, request_id)
                return GatewayResult(**row.result) if row else None
        except SQLAlchemyError:
            raise DependencyError("虚拟设备日志暂不可用") from None

    def apply(self, command, reject):
        try:
            with Session(self.engine) as db, db.begin():
                device_id, request_id = str(command.deviceId), str(command.requestId)
                physical = db.get(VirtualDeviceRow, device_id, with_for_update=True)
                receipt = db.scalar(select(ReceiptRow).where(ReceiptRow.request_id == request_id).with_for_update())
                if receipt:
                    return GatewayResult(**receipt.result)
                if not physical:
                    raise DependencyError("虚拟设备不存在")
                if reject:
                    result = GatewayResult(request_id, device_id, "failed", physical.state,
                                           physical.revision, "DEVICE_REJECTED")
                else:
                    physical.state = {**physical.state, command.capability: command.value}
                    physical.revision += 1
                    result = GatewayResult(request_id, device_id, "success", physical.state, physical.revision)
                db.add(ReceiptRow(request_id=request_id, device_id=device_id, result=asdict(result)))
                return result
        except SQLAlchemyError:
            raise DependencyError("虚拟设备执行日志暂不可用") from None

    def states(self):
        try:
            with Session(self.engine) as db:
                return [(row.device_id, row.state, row.revision) for row in db.scalars(select(VirtualDeviceRow))]
        except SQLAlchemyError:
            raise DependencyError("虚拟设备状态暂不可用") from None

    def observe(self, device_id, values):
        try:
            with Session(self.engine) as db, db.begin():
                row = db.get(VirtualDeviceRow, device_id, with_for_update=True)
                if not row:
                    raise DependencyError("虚拟传感器不存在")
                row.state = {**row.state, **values}
                row.revision += 1
                return row.state, row.revision
        except SQLAlchemyError:
            raise DependencyError("虚拟传感器上报暂不可用") from None
