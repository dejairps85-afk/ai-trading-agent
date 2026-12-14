"""Synthetic protocol bridge for the unchanged QF016 feature engine.

Do not connect broker data to this path: flag, volume and identity parity are
unverified. No frozen model, prediction, orders or feature definitions here.
"""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from qf016_feature_adapter import START, END, TICK, extract_features
from qf_mt5_probe import trade_side


def _bins(rows, session, step, lot, buy_flag, sell_flag):
    bins = defaultdict(lambda: [0, 0, 0, 0])
    zone = ZoneInfo("America/Sao_Paulo")
    previous = 0
    for tick in rows:
        stamp = tick["time_msc"]
        if type(stamp) is not int or stamp <= 0 or stamp < previous:
            raise ValueError("invalid tick timestamp or backwards input")
        previous = stamp
        t = datetime.fromtimestamp(stamp // 1000, timezone.utc).astimezone(zone)
        if t.date().isoformat() != session:
            raise ValueError("tick outside declared session")
        flags = tick["flags"]
        if type(flags) is not int or flags < 0:
            raise ValueError("invalid flags")
        side = trade_side(flags, buy_flag, sell_flag)
        price, qty = (Decimal(str(tick[key])) for key in ("last", "volume_real"))
        if (not side or not price.is_finite() or price <= 0 or price % step or
                not qty.is_finite() or qty <= 0 or qty != int(qty)):
            raise ValueError("unclassified trade, invalid price or unknown contract units")
        clock = t.hour * 3600 + t.minute * 60 + t.second
        if START <= clock < END:
            bucket = bins[clock - clock % 10]
            col = int(side < 0)
            bucket[col] += int(qty)
            if qty >= lot:
                bucket[col + 2] += int(qty)
    return dict(bins)


def synthetic_features(full, mini, *, synthetic, asset, session, contract_full,
                       contract_mini, buy_flag=32, sell_flag=64):
    if synthetic is not True:
        raise ValueError("broker data disabled pending independent market-data audit")
    if asset not in TICK:
        raise ValueError("unknown asset")
    if (type(buy_flag) is not int or type(sell_flag) is not int or buy_flag <= 0 or
        sell_flag <= 0 or buy_flag & sell_flag or buy_flag & (buy_flag - 1) or
        sell_flag & (sell_flag - 1)):
        raise ValueError("bad flag mapping")
    return extract_features(
        _bins(full, session, TICK[asset], 100, buy_flag, sell_flag),
        _bins(mini, session, TICK[asset], 250, buy_flag, sell_flag),
        asset=asset, session=session, contract_full=contract_full, contract_mini=contract_mini,
    )
