"""Experimental confluence gate, not an execution or profitability model."""
from datetime import datetime, timedelta
from .research_flow_regime import classify_flow
from .tradingview_alert import TechnicalAlert
import re

def confluence(inputs, *, symbol, decision_at, flow_at, alert, model_direction,
               policy, max_flow_age, max_alert_age):
    if not isinstance(symbol,str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Explicit contract required")
    for stamp in (decision_at,flow_at):
        if not isinstance(stamp,datetime) or stamp.utcoffset() is None:
            raise ValueError("Aware timestamp required")
    for age in (max_flow_age,max_alert_age):
        if not isinstance(age,timedelta) or not timedelta(0)<age<=timedelta(days=1):
            raise ValueError("Invalid age limit")
    if model_direction is not None and (type(model_direction) is not int or model_direction not in (-1,0,1)):
        raise ValueError("Invalid model direction")
    regime=classify_flow(inputs,policy=policy)
    side={"buy_pressure":1,"sell_pressure":-1}.get(regime)
    reason="agreement"
    if not timedelta(0)<=decision_at-flow_at<=max_flow_age:
        reason="invalid_flow_time"
    elif side is None:
        reason=regime
    elif model_direction!=side:
        reason="model_disagreement"
    elif not isinstance(alert,TechnicalAlert):
        reason="missing_alert"
    elif alert.symbol!=symbol:
        reason="contract_mismatch"
    elif not alert.bar_close<=alert.received_at<=decision_at or decision_at-alert.bar_close>max_alert_age:
        reason="invalid_alert_time"
    elif alert.direction!=side:
        reason="technical_disagreement"
    return dict(symbol=symbol,regime=regime,direction=side if reason=="agreement" else None,
                reason=reason,mode="PAPER_ONLY",source_authenticated=False,
                training_approved=False,live_approved=False)
