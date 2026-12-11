# SBE SuperDOM and absorption research checkpoint — 2026-12-10

Research only. Main unchanged; prior models retained; no training or live orders authorized.

## Verified experiments

- Recovery order reconciliation: run 48457272581, 100,000 packets, 69,322 matched snapshot headers (306 nonempty), 2,281,928 repeated snapshot order entries, no count errors.
- Packet alignment: run 48457721419, 30/30 windows complete.
- Exact order state replay: run 48457892575, ten WINJ25 intervals, all final states matched; no missing, extra, or different orders.
- Initial quantitative replay: run 48458389701, zero eligible rows; locked/crossed/one-sided states excluded.
- OPEN status interval 43486–61537: run 48458761498, exact endpoint reconciliation, 18,051 feature rows, execution summaries buy 2,906 and sell 6,222; aggregate trade-message volume 9,128. No execution-level deduplication established.
- Initial absorption: run 48459365994, 141 completed 128-packet windows; 108 none, 33 insufficient evidence, zero hypotheses.
- Forward markouts: run 48460247396, 320 control observations, no absorption signals.
- Grid: run 48460304826, 108 configurations, 53 with hypotheses; by window 64/128/256/512 packets: 6/9/14/24 configurations with hypotheses.
- Quote-crossing cost audit: run 48534079214, 432 configuration/cost combinations, 684 signal/horizon groups; 12 positive-mean groups (all 128 packets), zero results reaching 50 points at tested exit. Counts overlap and are not independent. At most 6 observations per group. Cost R$1/contract round-trip, R$1/tick, latency 1/8 packets, slippage 0/1 tick per side. No actual fills or executable P&L.

## Decision

No promotion of absorption rules and no new training on this capture. The filename 2025-04-08 conflicts with capture and wire trade dates 2026-10-14 and contract expirations. Exchange session provenance and independent sessions remain unverified. The whole source remains quarantined for research; packet-boundary OFI is not certified event-level OFI.

Next: expanded snapshot inventory (250,000 packets) across the existing WIN catalog, then reconcile selected later intervals. WDO requires a separate verified instrument catalog and session provenance. More packets from the same capture do not constitute independent days.
