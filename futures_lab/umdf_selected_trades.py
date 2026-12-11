"""Offline diagnostic extraction for an explicitly selected instrument."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace
from .umdf_trade_candidate import extract_candidates
from .research_exploratory import describe_candidates

class SelectedTrades:
    def __init__(self, security_id, symbol, *, tick_size, max_trades=100000):
        if type(security_id) is not int or security_id<=0:
            raise ValueError("Invalid security ID")
        if not isinstance(symbol,str) or symbol[:3] not in ("WIN","WDO"):
            raise ValueError("Invalid symbol")
        if not isinstance(tick_size,Decimal) or not tick_size.is_finite() or tick_size<=0:
            raise ValueError("Invalid tick size")
        if type(max_trades) is not int or not 0<max_trades<=100000:
            raise ValueError("Invalid trade limit")
        self.security_id=security_id
        self.symbol=symbol
        self.tick_size=tick_size
        self.max_trades=max_trades
        self.trades={}
        self.trade_field_presence=Counter()
        self.side_field_values={}
        self.side_field_overflow=Counter()
        self.book_actions=Counter()
        self.book_field_presence={}
        self.book_action_fields={}
        self.definition_seen=False
        self.valid=True

    def ingest(self, sequence, template_id, message):
        if not self.valid:
            raise ValueError("Invalid extraction state")
        try:
            self._ingest(sequence,template_id,message)
        except Exception:
            self.valid=False
            raise

    def _ingest(self, sequence, template_id, message):
        if template_id==156:
            for e in message["RelatedSym"]:
                if e["SecurityID"]==self.security_id:
                    if e["Symbol"]!=self.symbol:
                        raise ValueError("Conflicting symbol")
                    self.definition_seen=True
        if template_id!=158:
            return
        rows=[]
        for e in message["MDEntries"]:
            if e.get("SecurityID")==self.security_id and e.get("MDEntryType") in ("0","1"):
                kind=e["MDEntryType"]
                action=e.get("MDUpdateAction")
                code=str(action) if type(action) is int and 0<=action<=255 else "unknown"
                self.book_actions[(kind,code)]+=1
                self.book_action_fields.setdefault((kind,code),Counter()).update(k for k,v in e.items() if v is not None)
                self.book_field_presence.setdefault(kind,Counter()).update(k for k,v in e.items() if v is not None)
            if e.get("SecurityID")!=self.security_id or e.get("MDEntryType")!="2":
                continue
            if e.get("MDUpdateAction")!=0:
                raise ValueError("Unsupported trade update")
            rows.append(SimpleNamespace(fields=e,security_id=self.security_id,symbol=self.symbol))
        batch=extract_candidates(rows,trade_type="2",new_action=0,tick_sizes={self.symbol[:3]:self.tick_size})
        if len(self.trades)+len(batch)>self.max_trades:
            raise ValueError("Trade capacity exceeded")
        if any(t.trade_id in self.trades for t in batch):
            raise ValueError("Repeated trade ID")
        self.trades.update((t.trade_id,t) for t in batch)
        for row in rows:
            self.trade_field_presence.update(k for k,v in row.fields.items() if v is not None)
            # Observe categorical values without assigning buy/sell semantics.
            for key in ("AggressorSide","OrderSide","Side","TradeSide","TickDirection","TradeCondition"):
                value=row.fields.get(key)
                if type(value) not in (str,int) or len(str(value))>32:
                    continue
                counts=self.side_field_values.setdefault(key,Counter())
                token=f"{type(value).__name__}:{value}"
                if token in counts or len(counts)<32:
                    counts[token]+=1
                else:
                    self.side_field_overflow[key]+=1

    def experimental_benchmark(self, **options):
        from .research_event_benchmark import compare_events
        self.report()
        return compare_events(self.trades.values(), **options)

    def report(self):
        if not self.valid:
            raise ValueError("Invalid extraction state")
        if not self.definition_seen:
            raise ValueError("Selected instrument definition absent")
        quantity=sum(t.quantity for t in self.trades.values())
        weighted=sum(t.ticks*t.quantity for t in self.trades.values())
        vwap=Fraction(weighted,quantity)*Fraction(self.tick_size) if quantity else None
        return dict(book_evidence=dict(actions={kind:{code:n for (k,code),n in sorted(self.book_actions.items()) if k==kind} for kind in ('0','1')},
                        field_presence={k:dict(sorted(v.items())) for k,v in sorted(self.book_field_presence.items())},
                        fields_by_action={kind:{code:dict(sorted(fields.items())) for (k,code),fields in sorted(self.book_action_fields.items()) if k==kind} for kind in ('0','1')},
                        book_reconstructed=False,semantics_verified=False),
                    trade_field_presence=dict(sorted(self.trade_field_presence.items())),
                    side_field_values={k:dict(v) for k,v in sorted(self.side_field_values.items())},
                    side_field_overflow=dict(self.side_field_overflow),
                    side_mapping_verified=False,
                    exploratory=describe_candidates(self.trades.values()) if quantity else None,
                    vwap_points=str(vwap) if vwap is not None else None,symbol=self.symbol,security_id=self.security_id,
                    candidates=len(self.trades),quantity=quantity,
                    min_ticks=min((t.ticks for t in self.trades.values()),default=None),
                    max_ticks=max((t.ticks for t in self.trades.values()),default=None),
                    tick_size=str(self.tick_size),
                    price_quantity_ticks=weighted,
                    mode="PAPER_ONLY",training_approved=False)
