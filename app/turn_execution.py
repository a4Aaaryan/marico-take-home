"""Cooperative cancellation; a transaction admitted first settles before cancel."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Event, RLock
from time import perf_counter as monotonic
from uuid import uuid4

class TurnCancelled(Exception):
    pass

_current=ContextVar('turn_execution',default=None)
_reconciling=ContextVar('turn_reconciliation',default=False)

@dataclass
class TurnExecution:
    input_id: str
    generation: int
    speech_started_at: float = field(default_factory=monotonic)
    response_id: str = field(default_factory=lambda:uuid4().hex)
    cancelled: Event = field(default_factory=Event)
    gate: RLock = field(default_factory=RLock)
    on_phase: object = None
    requests: list = field(default_factory=list)
    provider_failure: dict = field(default_factory=dict)
    enforce_presentation: bool = True

    def check(self):
        if self.cancelled.is_set(): raise TurnCancelled()

    def cancel(self):
        with self.gate: self.cancelled.set()

def current_execution(): return _current.get()

def checkpoint():
    context=_current.get()
    if context and not _reconciling.get(): context.check()

@contextmanager
def execution_scope(context):
    token=_current.set(context)
    try: yield
    finally: _current.reset(token)

@contextmanager
def reconciliation():
    token=_reconciling.set(True)
    try: yield
    finally: _reconciling.reset(token)

@contextmanager
def transaction_admission():
    context=_current.get()
    if context is None or _reconciling.get(): yield
    else:
        with context.gate:
            context.check()
            yield
