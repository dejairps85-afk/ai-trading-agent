# ProfitDLL market data integration (planned)

Reference: https://github.com/rlquilez/nelogica-profitdll (documentation version 4.0.0.42).

PAPER_ONLY: no order, account or routing bindings. Do not store credentials or distribute the proprietary DLL. Future Windows adapter must use DLLInitializeMarketLogin only. Keep callbacks short, copy data into a bounded queue, and invalidate data on overflow or degraded connection. Historical requests should be split by day within the documented 30-day window. Preserve native contract, timestamp, trade identifiers and source provenance. Never infer trade aggression from candles. Test adapter with synthetic callbacks on Linux before any licensed Windows integration.

License entitlement and actual market data remain unverified. This document is a design boundary, not an implemented connector. CSV research must remain independently usable.


## Historical callback consumer (implemented; native transport pending)

Official documentation: https://ajuda.nelogica.com.br/hc/pt-br/articles/11973319153563-Como-requisitar-trades-hist%C3%B3ricos-com-a-ProfitDLL
Access/licensing: https://ajuda.nelogica.com.br/hc/pt-br/articles/51583791325211-Como-obter-acesso-%C3%A0-ProfitDLL

The current official article specifies a maximum **10 days per request**, recommends daily requests, and documents the legacy THistoryTradeCallback plus SetSerieProgressCallback. This is a per-request limit, not a verified retention window; replace any earlier assumption of a 30-day entitlement. Only documented TradeType 2/3 map to buy/sell; other documented types remain unknown, with original counts retained. Reject unknown codes, duplicate identities, unexpected asset/day/time, incomplete requests, bad progress and late callbacks. Consumer is serialized outside native callbacks; it is not a Windows transport. A native integration must buffer callbacks including progress in order, latch failures on overflow/disconnect, serialize one request per asset/day, handle immediate callbacks before request return, verify login/feed/license and stop the producer before using reports. Current in-memory cap is not a guarantee of capacity on a particular machine. No native DLL or credential included. The actual licensed manual/version and a real sample must be verified before native integration. No cancellation/publication-time guarantee; no order routing, no live approvals, no final holdout access.
