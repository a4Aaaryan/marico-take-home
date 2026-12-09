"""Bounded delivery facts. No guessed spoken prefixes or audio retention."""
from threading import RLock
from time import perf_counter as monotonic

class DeliveryLedger:
    def __init__(self):
        self.lock=RLock(); self.records={}

    def generated(self,response_id,generation):
        with self.lock:
            self.records[response_id]={'response_id':response_id,'generation':generation,'generated':True,
                'displayed':False,'playback_started':False,'playback_completed':False,'interrupted':False,
                'consumed_ms':0,'presented_at':None,'displayed_at':None,'completed_at':None}
            while len(self.records)>100: self.records.pop(next(iter(self.records)))

    def update(self,response_id,*,displayed=False,started=False,completed=False,interrupted=False,consumed_ms=0):
        with self.lock:
            row=self.records.get(response_id)
            if not row: return False
            row['displayed'] |= displayed
            row['playback_started'] |= started
            row['playback_completed'] |= completed
            row['interrupted'] |= interrupted
            row['consumed_ms']=max(row['consumed_ms'],consumed_ms)
            if displayed and row['displayed_at'] is None: row['displayed_at']=monotonic()
            if completed and row['completed_at'] is None: row['completed_at']=monotonic()
            if row['presented_at'] is None and (displayed or completed): row['presented_at']=monotonic()
            return True

    def get(self,response_id):
        with self.lock: return dict(self.records.get(response_id,{}))
