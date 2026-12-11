# QuantumFlow — paired aggression CSV intake

Offline research only. No live connection or order permission.

## Required input
Two authorized tick exports for the same date and maturity: IND/WIN or DOL/WDO. Each must contain the exact contract, original trade ID, timestamp (or date and time), price, contracts and source-reported aggressor. The files must contain only verified new trade records: the current adapter does not interpret cancellations, amendments, feed sequence or book snapshots. An unknown side is allowed only when explicitly mapped. Do not map participant identifiers or price changes to aggressor. Do not guess vendor headers or codes. B3 collector CSVs do not supply explicit aggression and are not eligible for this adapter without an independent verified source.

Mapping JSON has exactly two keys, full and mini. Each mapping declares columns, side_map, delimiter, decimal, encoding, timezone and timestamp_format (or date_format and time_format). Example below is synthetic, NOT a verified Profit export layout or vendor code table.

```json
{"columns":{"symbol":"symbol","trade_id":"trade_id","price":"price","quantity":"quantity","aggressor":"aggressor","date":"date","time":"time"},"side_map":{"C":"buy","V":"sell","?":"unknown"},"delimiter":";","decimal":",","encoding":"utf-8","timezone":"America/Sao_Paulo","date_format":"%Y-%m-%d","time_format":"%H:%M:%S"}
```

Use the actual mapping for each source under full and mini in the JSON.

```sh
python -m futures_lab.paired_aggression_csv ind.csv win.csv mapping.json --full-symbol INDZ26 --mini-symbol WINZ26 --session-date 2026-12-11
```

Reports contain structural validity, per-symbol source SHA256, paired flow groups and interval response counts. The source files remain unchanged. Frozen holdout dates 04,07,08,09,10 December 2026 are blocked before reading files. No independent-session, side-source, license, publication-time or completeness verification is implied. No executable PnL. Synthetic tests verify parser behavior, not market edge. Actual export, source documentation and entitlement still required. Do not upload private raw trades to public repositories.
