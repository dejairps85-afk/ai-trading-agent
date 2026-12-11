# Prospective paired flow protocol v1

Frozen exploratory comparison, date floor 2026-12-11. No archived development or final holdout dates may enter. The first date is a software cutoff, not evidence that sessions are independently collected. Actual source provenance, publication timing, licensing and completeness remain unverified.

Four predeclared descriptive comparisons: WIN buy/sell and WDO buy/sell. For each mini side, compare the group with same-side full flow to all other full-flow groups (including unknown/unobserved). Use the fixed 5s observation, 1s gap, 5s reference horizon and 15s grid; minimum conservative signed flow 50 full, 250 mini contracts. These are research hypotheses, not a proven conversion or entry rule. Every outcome, including uncertain and missing, remains in the group denominator. Daily difference is the fraction of certain direction responses in the confirmed group minus that in the comparison group. Equal weight across days containing both groups. At least ten comparable dates and 100 windows per group across comparable dates is only a descriptive sample gate; not statistical significance, causality, PnL or approval. No threshold changes based on these data.

Run locally using a JSON inventory of explicit symbol, session_date, path objects:
`python -m futures_lab.paired_flow_prospective inventory.json`
The runner requires complete valid pairs, verifies digests at replay, rejects repeated root/day and archive digest, and does not pool maturities across a date. No automatic model fitting, no live operations. If the catalogue is empty, result metrics are null rather than zero. No actual licensed feed data are available at this checkpoint. Synthetic tests verify mechanics only.
