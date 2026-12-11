"""Candidate channel replay, not certified wire semantics."""
from decimal import Decimal
from dataclasses import asdict
from .umdf_order_book import OrderBook, Order
from .umdf_ofi import ranked_ofi
from .research_liquidity_map import LiquidityMap
from .umdf_book_metrics import measure_book
from .fast_decimal import price_ticks
from .umdf_mbo_candidate import normalize_offer

def replay_book_checkpointed(book, sid, symbol, boundary, packets, expected_date, state):
    """Packets are (channel sequence, decoded message or None).
    Include every channel packet, even those without target updates.
    """
    liquidity=state.get("liquidity",LiquidityMap(20))
    prior_trades=state.get("prior_trades",[])
    seen_liquidity_trades=state.get("seen_liquidity_trades",set())
    previous=state.get("previous",boundary)
    previous_time=state.get("previous_time")
    ofi=state.get("ofi",[0]*5)
    ofi_counts=state.get("ofi_counts",[0]*5)
    def levels():
        return (book.levels('buy')[:5],book.levels('sell')[:5])
    flow={side:dict(added=0,removed=0,increased=0,decreased=0,repriced_out=0,repriced_in=0) for side in ('buy','sell')}
    flow=state.get("flow",flow)
    tick=Decimal("5" if symbol.startswith("WIN") else "0.5")
    for sequence,message in packets:
        try:
            if type(sequence) is not int or sequence!=(previous+1)%2**32:
                raise ValueError("Channel sequence discontinuity")
            updates=[]
            trades=[]
            if message is not None:
                stamp=str(message.get("SendingTime"))
                if len(stamp)!=17 or not stamp.isdigit() or stamp[:8]!=expected_date:
                    raise ValueError("Incremental date or timestamp mismatch")
                if previous_time is not None and stamp<previous_time:
                    raise ValueError("Incremental timestamp regression")
                previous_time=stamp
                for entry in message.get("MDEntries",()):
                    if entry.get("SecurityID")!=sid: continue
                    kind=entry.get("MDEntryType")
                    if kind in ("0","1"):
                        updates.append(normalize_offer(entry,tick_size=tick,
                            side_codes={"0":"buy","1":"sell"},
                            action_codes={0:"add",1:"change",2:"delete"}))
                    elif kind=="J":
                        raise ValueError("Book clear requires explicit recovery semantics")
                    elif kind=="2":
                        trades.append(entry)
            pretrade=[]
            if trades:
                try:
                    metrics=measure_book(book)
                except ValueError:
                    metrics=None
                if metrics is not None:
                    bids,asks=levels()
                    liquidity.observe(sequence,bids,asks,prior_trades)
                    prior_trades=[]
                    walls=liquidity.levels(100) if len(liquidity.history)==20 else []
                    wall_features=[]
                    wall_executed=[]
                    for side in ('support','resistance'):
                        nearest=next((w for w in walls if w['side']==side),None)
                        wall_features.extend([nearest['quantity'],nearest['distance_ticks']] if nearest else [0,-1])
                        wall_executed.append(nearest['executed_volume'] if nearest else 0)
                    for entry in trades:
                        if entry.get('MDUpdateAction')!=0 or not entry.get('TradeID'): continue
                        try:
                            price=price_ticks(entry['MDEntryPx'],tick)
                            qty=entry['MDEntrySize']
                            if type(qty) is not int or qty<=0: continue
                        except (ValueError,KeyError,TypeError): continue
                        pretrade.append(dict(sending_time=stamp,trade_id=str(entry['TradeID']),price_ticks=price,quantity=qty,spread=metrics.spread_ticks,imbalance=float(metrics.imbalance),bid_quantity=metrics.bid_quantity,ask_quantity=metrics.ask_quantity,microprice_offset=float(metrics.microprice_ticks-price),bid_ticks=metrics.bid_ticks,ask_ticks=metrics.ask_ticks,inferred_side=('buy' if price==metrics.ask_ticks else 'sell' if price==metrics.bid_ticks else 'unknown'),prior_flow={side:dict(values) for side,values in flow.items()},liquidity_features=wall_features,liquidity_executed_volume=wall_executed,prior_ofi=list(ofi),prior_ofi_counts=list(ofi_counts),quote_scope='previous_packet',aggressor_verified=False))
            # Only expose trades from completed packets to later observations.
            for entry in trades:
                if entry.get('MDUpdateAction')!=0 or not entry.get('TradeID'): continue
                trade_id=str(entry['TradeID'])
                if trade_id in seen_liquidity_trades: continue
                try:
                    p=price_ticks(entry['MDEntryPx'],tick)
                    q=entry['MDEntrySize']
                    if type(q) is not int or q<=0: continue
                except (ValueError,KeyError,TypeError): continue
                seen_liquidity_trades.add(trade_id)
                prior_trades.append((p,q))
            if updates:
                before=levels()
                changes=book.apply(updates)['changes']
                after=levels()
                for i,value in enumerate(ranked_ofi(before,after)):
                    if value is not None:
                        ofi[i]+=value
                        ofi_counts[i]+=1
                for side,values in changes.items():
                    for key,value in values.items(): flow[side][key]+=value
            previous=sequence
        except Exception:
            book.valid=False
            raise
        state.update(liquidity=liquidity,prior_trades=prior_trades,seen_liquidity_trades=seen_liquidity_trades,previous=previous,previous_time=previous_time,ofi=ofi,ofi_counts=ofi_counts,flow=flow)
        yield dict(sequence=sequence,updates=len(updates),trades=len(trades),pretrade=pretrade,
                   wire_sequence_verified=False,training_approved=False,live_approved=False)

def dump_state(book,state):
    if not book.valid or not state:
        raise ValueError("Checkpoint requires valid completed packet")
    liq=state["liquidity"]
    return dict(version=1,max_orders=book.max_orders,
                orders=[asdict(o) for o in book._orders.values()],
                previous=state["previous"],previous_time=state["previous_time"],
                prior_trades=state["prior_trades"],
                seen_liquidity_trades=sorted(state["seen_liquidity_trades"]),
                ofi=state["ofi"],ofi_counts=state["ofi_counts"],flow=state["flow"],
                liquidity=dict(last_sequence=liq.last_sequence,
                    history=[[[list(side.items()) for side in sides],list(volume.items())] for sides,volume in liq.history]))

def restore_state(record):
    if record["version"]!=1 or type(record["previous"]) is not int or not 0<=record["previous"]<2**32:
        raise ValueError("Invalid checkpoint version or sequence")
    book=OrderBook(max_orders=record["max_orders"])
    book.initialize(Order(**o) for o in record["orders"])
    liq=LiquidityMap(20)
    h=record["liquidity"]["history"]
    last=record["liquidity"]["last_sequence"]
    if len(h)>20 or (bool(h)!=(last is not None)) or (last is not None and last>record["previous"]):
        raise ValueError("Invalid liquidity history")
    for sides,volume in h:
        if len(sides)!=2: raise ValueError("Invalid liquidity sides")
        # Preserve level insertion order and integer price keys, not JSON object keys.
        liq.history.append(([dict(s) for s in sides],dict(volume)))
    liq.last_sequence=last
    state={k:record[k] for k in ("previous","previous_time","prior_trades","ofi","ofi_counts","flow")}
    state["prior_trades"]=[tuple(x) for x in state["prior_trades"]]
    state["seen_liquidity_trades"]=set(record["seen_liquidity_trades"])
    state["liquidity"]=liq
    if len(state["ofi"])!=5 or len(state["ofi_counts"])!=5:
        raise ValueError("Invalid OFI dimensions")
    return book,state
