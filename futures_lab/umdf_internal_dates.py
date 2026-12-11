"""Collect raw temporal evidence without assuming timestamp units."""
from collections import Counter

class InternalDates:
    def __init__(self):
        self.trade_dates=Counter()
        self.entry_dates=Counter()
        self.sending_ranges={}
        self.missing=Counter()

    def ingest(self,sequence,template_id,message):
        if template_id not in (81,158):
            return
        stamp=message["SendingTime"]
        if type(stamp) is not int or stamp<0:
            raise ValueError("Invalid SendingTime")
        lo,hi=self.sending_ranges.get(template_id,(stamp,stamp))
        self.sending_ranges[template_id]=(min(lo,stamp),max(hi,stamp))
        if template_id==158:
            self._count(self.trade_dates,message.get("TradeDate"),"TradeDate")
            for entry in message["MDEntries"]:
                self._count(self.entry_dates,entry.get("MDEntryDate"),"MDEntryDate")

    def _count(self,counter,value,name):
        if value is None:
            self.missing[name]+=1
            return
        if type(value) is not int or not 0<=value<=0xffffffff:
            raise ValueError("Invalid raw date")
        if value not in counter and len(counter)>=366:
            raise ValueError("Too many distinct raw dates")
        counter[value]+=1

    def report(self):
        return dict(trade_dates=dict(self.trade_dates),entry_dates=dict(self.entry_dates),
                    sending_ranges=dict(self.sending_ranges),missing=dict(self.missing),
                    provenance_verified=False,training_approved=False)
