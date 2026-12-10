# QuantumFlow cross-instrument tape reading — operator requirement (2026-12-10)

Operator explains: read the full-size contract's book, Times & Trades, and SuperDOM; filter larger quantities such as 50 and 100 full-size contracts; execute the mini. IND -> WIN; DOL -> WDO. This is a new research direction, not proof of price leadership or a profitable rule.

## Research design
- Identify outright IND/WIN and DOL/WDO by exact instrument definitions, expiry, tick size and verified session; never join different maturities or dates.
- Keep the full contract's individual displayed order size, aggregated price-level quantity, individual trade size and aggressor-summary quantity distinct. Test 50 and 100 contracts in original full-contract units; no conversion of thresholds to minis for signal generation.
- Compare additions, changes, cancellations, executions, persistence, liquidity replenishment, aggressor delta and large order events. A large order alone is not proof of institutional identity or direction.
- Causal as-of join: at a mini observation, use only full-contract information available by that time, never future events; audit exchange timestamps, receive ordering, staleness, gaps and synchronization; exclude uncertain ties and resets.
- Compare full-only, mini-only, combined and flat controls on chronological independent sessions. Measure lead/lag both directions, account for liquidity differences and crossing spreads, use next observable mini quote and conservative costs. No executable fills inferred.
- WIN cost R$1 and WDO cost R$2.40 per contract round trip per user. Previous research and models retained; do not promote or train on quarantined capture. No live orders.
