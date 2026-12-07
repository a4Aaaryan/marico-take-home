"""One explicit simulation clock shared by business operations."""
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class SimulationClock:
    at: datetime

    def __post_init__(self):
        if self.at.utcoffset() != timedelta(hours=5, minutes=30):
            raise ValueError("Simulation clock requires an explicit IST (+05:30) timestamp")

    def now(self) -> datetime:
        return self.at
