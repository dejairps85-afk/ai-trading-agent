"""Read-only Parquet inventory; never grants training or live approval."""
import argparse
import hashlib
import json
from pathlib import Path


class QualityAudit:
    """Raw observations only; trade identity and clock semantics need verification."""
    fields = ("symbol", "security_id", "trade_id", "timestamp", "entry_time",
              "sequence", "rpt_seq", "price", "quantity")

    def __init__(self):
        from collections import Counter, defaultdict
        self.counts = defaultdict(Counter)
        self.last = {}
        self.seen = set()

    def observe(self, row):
        import math
        symbol, security, trade, ts, entry, seq, rpt, price, qty = row
        key = (symbol, security)
        c = self.counts[str(symbol)]
        c["rows"] += 1
        for name, value in (("price", price), ("quantity", qty)):
            if value is None or not math.isfinite(value) or value <= 0:
                c["invalid_" + name] += 1
        if trade is None or trade == "":
            c["missing_trade_id"] += 1
        else:
            identity = (key, trade)
            if identity in self.seen:
                c["repeated_trade_id"] += 1
            self.seen.add(identity)
        previous = self.last.get(key, {})
        for name, value in (("timestamp", ts), ("entry_time", entry),
                            ("sequence", seq), ("rpt_seq", rpt)):
            if value is None or not math.isfinite(value) or value < 0:
                c["invalid_" + name] += 1
                continue
            if name in previous:
                if value < previous[name]:
                    c[name + "_regressions"] += 1
                elif value == previous[name]:
                    c[name + "_ties"] += 1
            previous[name] = value
        self.last[key] = previous


def audit(path):
    import pyarrow.parquet as pq
    import pyarrow.compute as pc
    from collections import Counter
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    parquet = pq.ParquetFile(path)
    schema = parquet.schema_arrow
    nulls = Counter()
    symbols = Counter()
    rows = 0
    symbol = next((n for n in ("symbol", "Symbol", "contract") if n in schema.names), None)
    quality = QualityAudit()
    missing = sorted(set(quality.fields) - set(schema.names))
    for batch in parquet.iter_batches(batch_size=65536):
        rows += batch.num_rows
        if not missing:
            columns = [batch.column(schema.get_field_index(n)).to_pylist()
                       for n in quality.fields]
            for row in zip(*columns):
                quality.observe(row)
        for name, col in zip(schema.names, batch.columns):
            nulls[name] += col.null_count
        if symbol:
            for item in pc.value_counts(batch.column(schema.get_field_index(symbol))).to_pylist():
                symbols[str(item["values"])] += item["counts"]
    if rows != parquet.metadata.num_rows:
        raise ValueError("Parquet row count mismatch")
    return {"sha256": digest.hexdigest(), "bytes": Path(path).stat().st_size,
            "rows": rows, "row_groups": parquet.num_row_groups,
            "schema": str(schema), "null_counts": dict(nulls),
            "symbol_column": symbol, "symbol_counts": dict(symbols),
            "quality_missing_columns": missing,
            "quality_observations": {k: dict(v) for k, v in quality.counts.items()},
            "quality_scope": "Raw stored order; repeated IDs are not certified duplicates; clocks and sequence scope unverified",
            "chronology_verified": False, "provenance_verified": False,
            "training_approved": False, "live_approved": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(audit(args.parquet), indent=2))
