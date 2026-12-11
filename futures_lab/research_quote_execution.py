"""Offline one-contract quote-crossing scenario, not verified fills."""
from bisect import bisect_left
from fractions import Fraction

def quote_crossing(quotes, decision_sequence, exit_sequence, direction, delay_packets=1, fee_ticks=0):
    """Quotes are (sequence, bid_ticks, ask_ticks), observed before packet.
    Delay is in channel packets, not milliseconds. No queue or fill guarantee.
    """
    if direction not in (-1,1) or type(delay_packets) is not int or delay_packets<1:
        raise ValueError("Invalid direction or delay")
    if exit_sequence<=decision_sequence or fee_ticks<0:
        raise ValueError("Invalid horizon or fee")
    seq=[q[0] for q in quotes]
    if any(b<=a for a,b in zip(seq,seq[1:])):
        raise ValueError("Nonmonotonic quotes")
    if any(b<=0 or a<=b for _,b,a in quotes):
        raise ValueError("Invalid quote")
    i=bisect_left(seq,decision_sequence+delay_packets)
    j=bisect_left(seq,exit_sequence+delay_packets)
    if j>=len(quotes) or i>=j or seq[i]>=exit_sequence:
        return None
    _,bid,ask=quotes[i]
    _,end_bid,end_ask=quotes[j]
    gross=end_bid-ask if direction==1 else bid-end_ask
    return dict(entry_sequence=seq[i],exit_sequence=seq[j],gross_ticks=gross,
                net_ticks=Fraction(gross)-Fraction(str(fee_ticks)),fill_verified=False)
