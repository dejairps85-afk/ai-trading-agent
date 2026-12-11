# SBE scalp checkpoint — 2026-12-10

Research only. No orders, model promotion, or new training.

Development: run 48544448542 / risk 48544832928, 96 configurations per symbol, WINJ25 276201 rows and WINM25 275469 rows. WINJ25 had 13 positive uncensored configurations, two under one tick slippage per side; WINM25 had no completed trades. Earlier active WINJ25 sample contained 18051 disjoint packet observations. Counts refer to symbol-packet observations, not unique market packets or independent trades.

Frozen holdout: replay 48546148663, evaluation 48546183275, WINJ25 sequence 397695..1174006, 776312 rows, 18/18 exact order-state endpoints, 96.499927486 seconds. All 13 frozen candidates had negative observed net quote results (-30 to -285 BRL per configuration), none passed. Every candidate also had at least one censored exit. No PnL is assigned to censored exits. Configurations overlap in simulated episodes and must not be summed as a portfolio. Same capture, not independent market sessions.

Total disjoint symbol-packet observations across these active intervals: 1346033. No verified new independent session. SBE capture has conflicting filename/clock/contract evidence. Prior FAST trade extraction also remains quarantined.

Decision: reject promotion of the 13 candidates; retain evidence and parameters. Do not optimize against this holdout and label it independent validation. Investigate immediate stop triggers at entry (spread + fee + assumed slippage), exit latency and target realization descriptively. Future tests require separate reserved data, preferably independent verified sessions. Tick-only exports cannot replace depth reconstruction.

All tests for historical_source_review and trade_tick_csv_audit passed in ingestion regression runs 48545770200 and 48546715730. Real orders remain disabled.
