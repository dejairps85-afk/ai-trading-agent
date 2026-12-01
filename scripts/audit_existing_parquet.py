"""Read-only Parquet inventory; never grants training or live approval."""
import argparse
import hashlib
import json
from pathlib import Path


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
    for batch in parquet.iter_batches(batch_size=65536):
        rows += batch.num_rows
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
            "chronology_verified": False, "provenance_verified": False,
            "training_approved": False, "live_approved": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(audit(args.parquet), indent=2))
