import asyncio

from app.core.ports.gateway import GatewayJournal


class VirtualGateway:
    """Absolute set commands only. Delayed ACKs share one durable physical receipt."""
    def __init__(self, journal: GatewayJournal):
        self.journal = journal

    async def execute(self, command, fault="none"):
        if fault == "offline":
            await asyncio.sleep(.3)
            return None
        # Persist the physical effect before delaying the transport ACK. A process crash
        # can therefore be reconciled from the same execution receipt without replaying it.
        result = await asyncio.to_thread(self.journal.apply, command, fault == "fail")
        await asyncio.sleep(1.5 if fault == "slow" else .1)
        return result

    def receipt(self, request_id):
        return self.journal.receipt(request_id)

    def states(self):
        return self.journal.states()

    def observe(self, device_id, values):
        return self.journal.observe(device_id, values)
