import asyncio
import logging
from datetime import UTC, datetime

from app.core.errors import AppError, DependencyError
from app.core.ports.gateway import DeviceGateway
from app.data.ports.home import HomeUnitOfWork
from app.models.runtime import Update
from app.services.control.groups import advance_groups, enqueue

TERMINAL = {"success", "failed", "timeout", "skipped", "cancelled"}


class CommandController:
    def __init__(self, uow: HomeUnitOfWork, gateway: DeviceGateway, bus):
        self.uow, self.gateway, self.bus = uow, gateway, bus
        self.loop = None
        self.running = False
        self.ready = False
        self.workers = {}
        self.transport_tasks = set()
        self.supervisor = None

    def transact(self, method, *args):
        with self.uow() as repo:
            return getattr(repo, method)(*args)

    enqueue_group = staticmethod(enqueue)

    def _groups(self):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            return advance_groups(repo, datetime.now(UTC))

    def _due(self):
        with self.uow() as repo:
            return [item["id"] for item in repo.schedules(["pending"])
                    if datetime.fromisoformat(item["dueAt"]) <= datetime.now(UTC)]

    async def report_sensor(self, device_id, values):
        state, revision = await asyncio.to_thread(self.gateway.observe, device_id, values)
        device = await asyncio.to_thread(self.transact, "align", device_id, state, revision, datetime.now(UTC))
        self.bus.publish("device.updated", device)

    async def start(self):
        self.loop = asyncio.get_running_loop()
        self.running = True
        with self.uow() as repo:
            active = repo.devices()
            for device in active:
                kind, until = repo.fault_info(str(device.id))
                repo.set_fault(str(device.id), kind, until, datetime.now(UTC), False)
        for device_id, state, revision in await asyncio.to_thread(self.gateway.states):
            if device_id not in {str(item.id) for item in active}:
                continue
            kind = await asyncio.to_thread(self.transact, "fault", device_id, datetime.now(UTC))
            if kind != "offline":
                await asyncio.to_thread(self.transact, "align", device_id, state, revision, datetime.now(UTC))
        self.ready = True
        self.supervisor = asyncio.create_task(self._supervise())

    async def stop(self):
        self.running = self.ready = False
        tasks = [*self.workers.values(), *self.transport_tasks]
        if self.supervisor:
            tasks.append(self.supervisor)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.workers.clear()
        self.transport_tasks.clear()

    def notify(self, device_id):
        if self.loop and self.running:
            self.loop.call_soon_threadsafe(self._ensure_worker, device_id)

    def _ensure_worker(self, device_id):
        previous = self.workers.get(device_id)
        if self.running and (previous is None or previous.done()):
            self.workers[device_id] = asyncio.create_task(self._drain(device_id))

    def publish(self, update):
        if update.device:
            self.bus.publish("device.updated", update.device)
        if update.command:
            self.bus.publish("command.updated", update.command)

    async def _supervise(self):
        last_heartbeat = 0
        while self.running:
            try:
                for action_id in await asyncio.to_thread(self._due):
                    self.bus.publish_internal("action.due", action_id)
                for command in await asyncio.to_thread(self._groups):
                    self.bus.publish("command.updated", command)
                    self._ensure_worker(str(command.deviceId))
                pending = await asyncio.to_thread(self.transact, "unfinished")
                for stored in pending:
                    self._ensure_worker(str(stored.command.deviceId))
                for device in await asyncio.to_thread(self.transact, "expire_leases", datetime.now(UTC)):
                    self.bus.publish("device.updated", device)
                if self.loop.time() - last_heartbeat >= 2:
                    await self._heartbeat({str(item.command.deviceId) for item in pending})
                    last_heartbeat = self.loop.time()
                self.ready = True
            except DependencyError:
                self.ready = False
                logging.getLogger("homeai").warning("control recovery waiting for database")
            await asyncio.sleep(.2)

    async def _heartbeat(self, busy):
        now = datetime.now(UTC)
        reports = await asyncio.to_thread(self.gateway.states)
        active_ids = {str(item.id) for item in await asyncio.to_thread(self.transact, "devices")}
        reports = [item for item in reports if item[0] in active_ids]
        reported = {item[0] for item in reports}
        for device_id, state, revision in reports:
            def observe():
                with self.uow() as repo:
                    before = repo.device(device_id, lock=True)
                    kind, until = repo.fault_info(device_id)
                    if until is None or until <= now:
                        kind, until = "none", None
                    device = repo.set_fault(device_id, kind, until, now, kind != "offline")
                    # Idle physical reports repair a lost ACK/commit gap; never infer command success.
                    if kind != "offline" and device_id not in busy:
                        device = repo.align(device_id, state, revision, now)
                    return device if device.stateVersion != before.stateVersion else None
            device = await asyncio.to_thread(observe)
            if device:
                self.bus.publish("device.updated", device)
        def missing_heartbeats():
            changed = []
            with self.uow() as repo:
                for device in repo.devices():
                    if (str(device.id) not in reported and device.online and
                            (device.lastSeenAt is None or (now - device.lastSeenAt).total_seconds() > 6)):
                        kind, until = repo.fault_info(str(device.id))
                        changed.append(repo.set_fault(str(device.id), kind, until, now, False))
            return changed
        for device in await asyncio.to_thread(missing_heartbeats):
            self.bus.publish("device.updated", device)

    async def _drain(self, device_id):
        try:
            while self.running:
                pending = await asyncio.to_thread(self.transact, "unfinished")
                stored = next((item for item in pending if str(item.command.deviceId) == device_id), None)
                if stored is None:
                    return
                await self._execute(stored)
        except DependencyError:
            self.ready = False
        except AppError:
            logging.getLogger("homeai").error("control invariant failure deviceId=%s", device_id)

    async def _ack(self, result):
        if result is not None and self.running:
            update = await asyncio.to_thread(self._apply_ack, result)
            self.publish(update)

    def _apply_ack(self, result):
        now = datetime.now(UTC)
        with self.uow() as repo:
            before = repo.device(result.device_id, lock=True)
            stored = repo.command(result.request_id, lock=True)
            if not stored or str(stored.command.deviceId) != result.device_id:
                raise AppError(404, "NOT_FOUND", "设备回执没有对应命令")
            device = repo.align(result.device_id, result.state, result.revision, now) if result.status == "success" else None
            if device:
                self._thermal_runtime(repo, before, device, stored.command.source)
            if stored.command.status in TERMINAL:
                if stored.command.status == "timeout":
                    repo.event_once(result.request_id, "late_ack", now)
                command = stored.command
            else:
                command = repo.finish(result.request_id, result.status, result.error_code, now)
            return Update(device=device, command=command)

    @staticmethod
    def _thermal_runtime(repo, before, device, source):
        bindings = repo.document("bindings")
        binding = next((b["hvac"] for b in (bindings or {}).get("rooms", [])
                        if b.get("hvac") and b["hvac"]["deviceId"] == str(device.id)), None)
        if not binding:
            return
        key = "thermal-runtime:" + str(device.id)
        runtime = repo.document(key) or {"lastSwitchSimSeconds": None, "automatic": False}
        power_key, mode_key = binding["powerKey"], binding["modeKey"]
        prior_power=runtime.get("confirmedPower",before.state.get(power_key))
        prior_mode=runtime.get("confirmedMode",before.state.get(mode_key))
        if prior_power != device.state.get(power_key) or (
                device.state.get(power_key) and prior_mode != device.state.get(mode_key)):
            runtime["lastSwitchSimSeconds"] = datetime.fromisoformat(repo.require_document("simulator")["simulationTime"]).timestamp()
            runtime["automatic"] = source in {"auto", "scene"}
        runtime.update(confirmedPower=device.state.get(power_key), confirmedMode=device.state.get(mode_key))
        if source in {"manual", "nl"} or not device.state.get(power_key) or device.state.get(mode_key) != binding["dryValue"]:
            runtime["dehumidifyStarted"] = False
        elif source == "auto":
            runtime["dehumidifyStarted"] = True
        repo.put_document(key, runtime)

    async def _late(self, task):
        try:
            await self._ack(await task)
        except DependencyError:
            # Durable receipt is retained; a later startup/full alignment repairs state.
            self.ready = False
        except asyncio.CancelledError:
            pass

    async def _execute(self, stored):
        command = stored.command
        request_id = str(command.requestId)
        if command.status == "sent":
            receipt = await asyncio.to_thread(self.gateway.receipt, request_id)
            if receipt:
                await self._ack(receipt)
                return
        tasks = set()
        while self.running:
            update = await asyncio.to_thread(self._prepare, request_id)
            command = update.command
            self.publish(update)
            if command.status in TERMINAL:
                self._watch(tasks)
                return
            fault = await asyncio.to_thread(self.transact, "fault", str(command.deviceId), datetime.now(UTC))
            # Each attempt really dispatches with the same idempotency key, not just a log increment.
            task = asyncio.create_task(self.gateway.execute(command, fault))
            self.transport_tasks.add(task)
            task.add_done_callback(self.transport_tasks.discard)
            tasks.add(task)
            done, tasks = await asyncio.wait(tasks, timeout=.3, return_when=asyncio.FIRST_COMPLETED)
            for completed in done:
                result = completed.result()
                if result:
                    await self._ack(result)
                    self._watch(tasks)
                    return
            if command.attempts >= 3:
                terminal = await asyncio.to_thread(self.transact, "finish", request_id, "timeout", "ACK_TIMEOUT", datetime.now(UTC))
                self.bus.publish("command.updated", terminal)
                self._watch(tasks)
                return

    def _watch(self, tasks):
        for task in tasks:
            late = asyncio.create_task(self._late(task))
            self.transport_tasks.add(late)
            late.add_done_callback(self.transport_tasks.discard)

    def _prepare(self, request_id):
        with self.uow() as repo:
            stored = repo.command(request_id)
            device = repo.device(str(stored.command.deviceId), lock=True)
            stored = repo.command(request_id, lock=True)
            now = datetime.now(UTC)
            if stored.command.status in TERMINAL:
                return Update(command=stored.command)
            if stored.command.status=="pending":
                authority=repo.document("command-authority:"+request_id)
                if authority:
                    lease=repo.lease_info(str(device.id))
                    if (not lease or lease["ownerId"]!=authority["ownerId"] or
                            (authority["expiresAt"] and datetime.fromisoformat(authority["expiresAt"])<=now)):
                        return Update(command=repo.finish(request_id,"skipped","SUPERSEDED",now))
            if (stored.command.status == "pending" and
                    repo.current_fence(str(device.id), stored.command.capability) != stored.fence):
                return Update(command=repo.finish(request_id, "skipped", "SUPERSEDED", now))
            if device.archived or not device.online or device.stale:
                return Update(command=repo.finish(request_id, "failed", "DEVICE_OFFLINE", now))
            if stored.command.attempts >= 3:
                return Update(command=repo.finish(request_id, "timeout", "ACK_TIMEOUT", now))
            cap = next((item for item in repo.device_type(str(device.deviceTypeId)).capabilities
                        if item.key == stored.command.capability), None)
            try:
                if cap is None or not cap.writable:
                    raise ValueError("能力不可写")
                cap.check(stored.command.value)
            except ValueError:
                return Update(command=repo.finish(request_id, "failed", "VALIDATION_ERROR", datetime.now(UTC)))
            return Update(command=repo.start_attempt(request_id, now))
