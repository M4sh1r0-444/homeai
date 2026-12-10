import asyncio
from datetime import UTC, datetime
from uuid import uuid4


class EventBus:
    def __init__(self, capacity=128):
        self.capacity = capacity
        self.loop = None
        self.subscribers = set()
        self.internal = {}

    def start(self):
        self.loop = asyncio.get_running_loop()

    def subscribe(self):
        queue = asyncio.Queue(maxsize=self.capacity)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue):
        self.subscribers.discard(queue)

    def subscribe_internal(self, kind):
        queue = asyncio.Queue(maxsize=128)
        self.internal.setdefault(kind,set()).add(queue)
        return queue

    def unsubscribe_internal(self, kind, queue):
        self.internal.get(kind,set()).discard(queue)

    def publish_internal(self, kind, data):
        def deliver():
            for queue in self.internal.get(kind,set()):
                if not queue.full():
                    queue.put_nowait(data)
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(deliver)

    def publish(self, kind, data):
        if not self.loop or self.loop.is_closed():
            return
        payload = data.model_dump(mode="json") if hasattr(data, "model_dump") else data
        event = self.envelope(kind, payload)
        self.loop.call_soon_threadsafe(self._deliver, event)

    @staticmethod
    def envelope(kind, data):
        return {"schemaVersion": 1, "eventId": str(uuid4()), "type": kind,
                "occurredAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"), "data": data}

    def _deliver(self, event):
        for queue in tuple(self.subscribers):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(self.envelope("resync.required", {"reason": "subscriber_buffer_overflow"}))
                self.unsubscribe(queue)
            else:
                queue.put_nowait(event)
