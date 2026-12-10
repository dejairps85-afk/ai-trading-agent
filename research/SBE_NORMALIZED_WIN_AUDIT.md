# SBE normalized WIN events — audit record

Verified run: https://github.com/dejairps85-afk/ai-trading-agent/actions/runs/48455957156
Raw wire audit: https://github.com/dejairps85-afk/ai-trading-agent/actions/runs/48455321123

The normalized audit accepted all 500,000 sampled packets and all 659,445 extracted target events, with no reported normalization errors. WIN tick size assumed 5 points, exact integer-grid validation. This is the same capture prefix as the expanded audit, not a new independent session.

| Contract | Add | Change | Delete | Trade messages | Execution summaries |
|---|---:|---:|---:|---:|---:|
| WINJ25 | 202121 | 19869 | 188728 | 99652 | 37789 |
| WINM25 | 52289 | 176 | 51932 | 478 | 240 |
| WINQ25 | 3089 | 0 | 3082 | 0 | 0 |

| Contract | Buy summary quantity | Sell summary quantity | Delta | Trade message quantity |
|---|---:|---:|---:|---:|
| WINJ25 | 101328 | 122703 | -21375 | 230539 |
| WINM25 | 1513 | 317 | 1196 | 1876 |
| Total | 102841 | 123020 | -20179 | 232415 |

Execution-summary quantity and trade-message quantity must never be added together; they are different message views and have not been reconciled or deduplicated. No directional edge, absorption signal or backtest is established.

The wire XML defines price as signed int64 mantissa with exponent -4; optional int64 null observed as raw 9223372036854775808. Order side is ASCII 48/49; update actions 0/1 are add/change; aggressor codes 1/2 are buy/sell. No unsupported observed enums in the extracted target sample.

Trade price ranges: WINJ25 126745–127445; WINM25 129310–129800 points. These are sample observations, not current quotations.

Session quarantine remains active: filename 2025-04-08 conflicts with recorded 2026-10-14 dates and 2025 contract codes. Sequence/snapshot reconciliation, order lifecycle verification and independent production provenance remain outstanding. Next engineering step: reconstruct order state only with validated snapshot and continuity, then compare book metrics to independent recovery evidence. No training or real orders authorized.

PAPER_ONLY; training_approved=false; live_approved=false.
