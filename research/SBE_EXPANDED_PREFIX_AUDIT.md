# SBE expanded prefix audit — verified execution

Sources: [catalog audit 48444485990](https://github.com/dejairps85-afk/ai-trading-agent/actions/runs/48444485990) and [optimized incremental audit 48454657305](https://github.com/dejairps85-afk/ai-trading-agent/actions/runs/48454657305). Related audit-review and safety/regression checks passed.

## Observed evidence
- 500,000 packets sampled, 500,000 accepted by the packet parser, zero packet/field errors reported.
- 24,169,454 range bytes transferred, 25 HTTP requests. Only a prefix of the 2,044,775,405-byte archive was inspected; the entire capture is not verified.
- All capture and sending dates in the sample: 2026-10-14, Sao Paulo timezone.
- Trade_53: 107,284 messages, all raw LocalMktDate 20740, which decodes to 2026-10-14. ExecutionStatistics_56: 43,499 messages, same raw date.
- All audited transaction dates for templates 50, 51, 53, 55 were 2026-10-14.
- Matched trade messages: WINJ25 99,652; WINM25 478; unmatched 7,154. These are messages, not independent trades.
- Matched order template counts: WINJ25 50=221,990 and 51=188,728; WINM25 50=52,465 and 51=51,932; WINQ25 50=3,089 and 51=3,082.
- Sequence deltas: +1=499,722; same=267; backward=5; larger forward=5. No inference of uninterrupted book continuity.
- Filename: 20250408_MBO_072_DRV_Incremental_FeedA.pcap. Its date (2025-04-08) conflicts with the observed clocks and trade date. In addition, the two identified WIN contracts have 2025 month/year codes and are not contemporaneous with the observed October 2026 date.
- Source archive may be replayed or transformed; original production exchange session is not established.

## Decision
Quarantine for independent training or validation. No new verified session. Use only for exploratory decoder and book-reconstruction engineering. Do not treat message counts as independent samples or infer profitability. Require verified original production session, contract validity, complete sequence/snapshot reconciliation and separate out-of-sample evaluation before any further eligibility review.

Mode: PAPER_ONLY. Training approved: false. Live approved: false.
