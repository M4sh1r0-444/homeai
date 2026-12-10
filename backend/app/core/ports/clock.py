from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class UtcClock:
    def now(self):
        return datetime.now(UTC)
