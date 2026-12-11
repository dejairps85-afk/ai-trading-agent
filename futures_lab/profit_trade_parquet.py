"""Validate and convert headerless Profit desktop Trade export, offline only."""
import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

SIDES = ("Buyer", "Seller", "RLP", "Auction", "Cross Trade")
WIDTHS = (1, 5, 10, 30)
FIELDS = ("symbol", "session_date", "timestamp_local", "buyer", "price",
          "quantity", "seller", "label")
FEATURES = tuple(f"{label.lower().replace(' ', '_')}_{stat}"
                 for label in SIDES for stat in ("count", "quantity"))
ARTIFACTS = ("trades.parquet", *(f"buckets_{n}s.parquet" for n in WIDTHS))
INT64_MAX = (1 << 63) - 1


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_trades(path, *, symbol, day, encoding="cp1252"):
    """Yield rows in source order. Row position is NOT an exchange sequence."""
    if not re.fullmatch(r"(IND|WIN|DOL|WDO)[FGHJKMNQUVXZ][0-9]{2}", symbol):
        raise ValueError("exact contract symbol required")
    if type(day) is not date:
        raise ValueError("explicit session date required")
    prev = None
    date_label = day.strftime("%m/%d/%Y")
    with Path(path).open(encoding=encoding, newline="") as file:
        reader = csv.reader(file, delimiter=";", strict=True)
        for row in reader:
            if len(row) != 8:
                raise ValueError(f"line {reader.line_num}: expected eight fields")
            sym, d, t, buy, p, q, sell, side = row
            if sym != symbol or d != date_label:
                raise ValueError(f"line {reader.line_num}: unexpected contract/date")
            if (not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]", t)
                    or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", p)
                    or not re.fullmatch(r"[0-9]{1,19}", q)
                    or not buy.strip() or not sell.strip() or side not in SIDES):
                raise ValueError(f"line {reader.line_num}: invalid field or label")
            clock = int(t[:2])*3600 + int(t[3:5])*60 + int(t[-2:])
            if prev is not None and clock > prev:
                raise ValueError(f"line {reader.line_num}: source not in descending time")
            prev = clock
            price, qty = Decimal(p), int(q)
            if price <= 0 or not 0 < qty <= INT64_MAX:
                raise ValueError(f"line {reader.line_num}: nonpositive or out-of-range number")
            yield clock, (sym, day, t, buy, price, qty, sell, side)


def convert(path, output, *, symbol, session_date, expected_sha256,
            encoding="cp1252", synthetic=False, rights_reference=None,
            verified_timezone=None):
    """Write one contract/day as an atomic directory; refuse any competing export."""
    if type(synthetic) is not bool or (synthetic and (rights_reference or verified_timezone)):
        raise ValueError("choose synthetic OR verified rights/timezone")
    if not synthetic and (not rights_reference or not rights_reference.strip()
                          or not verified_timezone):
        raise ValueError("real data requires verified rights reference and source timezone")
    if verified_timezone:
        ZoneInfo(verified_timezone)  # validate IANA name; do not reinterpret source timestamps
    if not re.fullmatch(r"(IND|WIN|DOL|WDO)[FGHJKMNQUVXZ][0-9]{2}", symbol):
        raise ValueError("exact contract symbol required")
    day = date.fromisoformat(session_date)
    if day.isoformat() != session_date or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
        raise ValueError("session date and expected source SHA-256 must be explicit")
    path, root = Path(path), Path(output)
    digest = sha256(path)
    if digest != expected_sha256.lower():
        raise ValueError("source SHA-256 mismatch")
    root.mkdir(parents=True, exist_ok=True)
    stem = f"{symbol}_{session_date}"
    final = root / stem
    lock = root / f".{stem}.lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("contract/day locked by another import; do not overwrite") from None
    stage = None
    try:
        if final.exists() or final.is_symlink():
            if final.is_symlink():
                raise ValueError("unexpected destination symlink")
            prior = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
            if (prior.get("source_sha256") != digest or prior.get("symbol") != symbol
                    or prior.get("session_date") != session_date
                    or prior.get("synthetic") != synthetic
                    or prior.get("verified_timezone") != verified_timezone
                    or prior.get("rights_reference") != rights_reference
                    or prior.get("encoding") != encoding):
                raise ValueError("competing export or settings for the same contract/day")
            files = prior.get("artifact_sha256", {})
            if set(files) != set(ARTIFACTS) or any(
                    (final / f).is_symlink() or sha256(final / f) != files[f] for f in ARTIFACTS):
                raise ValueError("existing outputs failed integrity check")
            return dict(prior, status="already_imported")
        stage = Path(tempfile.mkdtemp(prefix=f".{stem}-", dir=root))
        result = _write(path, stage, symbol, day, encoding)
        if sha256(path) != digest:
            raise ValueError("source changed during conversion")
        manifest = dict(result, status="imported", source_sha256=digest,
                        source_file=path.name, symbol=symbol, session_date=session_date,
                        synthetic=synthetic, verified_timezone=verified_timezone,
                        rights_reference=rights_reference, encoding=encoding,
                        complete_session_verified=False, within_second_sequence_verified=False,
                        training_approved=False, live_approved=False, order_permission=False,
                        artifact_sha256={f: sha256(stage / f) for f in ARTIFACTS})
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
        stage.rename(final)
        stage = None
        return manifest
    finally:
        if stage is not None:
            shutil.rmtree(stage)
        lock.rmdir()


def _write(path, stage, symbol, day, encoding):
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        raise RuntimeError("pyarrow is required to export Parquet") from None

    trade_schema = pa.schema(list(zip(FIELDS, [
        pa.string(), pa.date32(), pa.timestamp("s"), pa.string(),
        pa.decimal128(18, 6), pa.int64(), pa.string(), pa.string(),
    ])), metadata={"precision": "seconds", "source_order_is_exchange_sequence": "false",
                   "clock": "source wall clock; see manifest for validated zone"})
    agg_fields = ("symbol", "session_date", "start_local", "available_from_local", *FEATURES)
    agg_schema = pa.schema(list(zip(agg_fields, [
        pa.string(), pa.date32(), pa.timestamp("s"), pa.timestamp("s"),
        *([pa.int64()] * len(FEATURES)),
    ])), metadata={"window": "[start_local, available_from_local)",
                   "clock": "source wall clock; see manifest for validated zone",
                   "availability": "bucket boundary only; feed latency not known"})
    midnight = datetime.combine(day, datetime.min.time())
    queues = {f: [] for f in ARTIFACTS}
    summ = {n: [0] * len(FEATURES) for n in WIDTHS}
    current = {}
    rows = 0
    totals = [0] * len(FEATURES)
    bucket_rows = {str(n): 0 for n in WIDTHS}
    first = last = None
    from contextlib import ExitStack
    with ExitStack() as stack:
        writers = {
            f: stack.enter_context(pq.ParquetWriter(str(stage / f), trade_schema if i == 0 else agg_schema))
            for i, f in enumerate(ARTIFACTS)
        }

        def flush(f, names, schema):
            buf = queues[f]
            if buf:
                writers[f].write_table(pa.Table.from_pydict(
                    dict(zip(names, zip(*buf))), schema=schema))
                buf.clear()

        def emit(n, start):
            vals = summ[n]
            f = f"buckets_{n}s.parquet"
            queues[f].append((symbol, day, midnight+timedelta(seconds=start),
                              midnight+timedelta(seconds=start+n), *vals))
            bucket_rows[str(n)] += 1
            summ[n] = [0] * len(FEATURES)
            if len(queues[f]) >= 4096:
                flush(f, agg_fields, agg_schema)

        side_index = {s: i*2 for i, s in enumerate(SIDES)}
        prev_clock = prev_dt = None
        for clock, record in read_trades(path, symbol=symbol, day=day, encoding=encoding):
            if clock != prev_clock:
                prev_clock, prev_dt = clock, midnight + timedelta(seconds=clock)
            raw = (record[0], record[1], prev_dt, *record[3:])
            queues[ARTIFACTS[0]].append(raw)
            rows += 1
            first = first or record[2]
            last = record[2]
            i = side_index[record[-1]]
            qty = record[-3]
            totals[i] += 1
            totals[i+1] += qty
            for n in WIDTHS:
                start = clock - clock % n
                if current.get(n, start) != start:
                    emit(n, current[n])
                current[n] = start
                summ[n][i] += 1
                summ[n][i+1] += qty
            if len(queues[ARTIFACTS[0]]) >= 65536:
                flush(ARTIFACTS[0], FIELDS, trade_schema)
        if rows == 0:
            raise ValueError("empty export")
        for n in WIDTHS:
            emit(n, current[n])
            flush(f"buckets_{n}s.parquet", agg_fields, agg_schema)
        flush(ARTIFACTS[0], FIELDS, trade_schema)
    if pq.ParquetFile(stage / ARTIFACTS[0]).metadata.num_rows != rows:
        raise ValueError("trade Parquet row count mismatch")
    for n in WIDTHS:
        pf = pq.ParquetFile(stage / f"buckets_{n}s.parquet")
        if pf.metadata.num_rows != bucket_rows[str(n)]:
            raise ValueError("bucket Parquet row count mismatch")
        counts = [0] * len(totals)
        for batch in pf.iter_batches(columns=list(FEATURES)):
            counts = [a + sum(col.to_pylist()) for a, col in zip(counts, batch.columns)]
        if counts != totals:
            raise ValueError("bucket totals do not conserve source counts/quantities")
    return dict(rows=rows, bucket_rows=bucket_rows, first_source_time=first,
                last_source_time=last, source_order="descending",
                label_totals=dict(zip(FEATURES, totals)))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("csv", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--symbol", required=True)
    cli.add_argument("--session-date", required=True)
    cli.add_argument("--expected-sha256", required=True)
    cli.add_argument("--encoding", default="cp1252")
    cli.add_argument("--synthetic", action="store_true")
    cli.add_argument("--rights-reference")
    cli.add_argument("--verified-timezone")
    a = cli.parse_args()
    try:
        result = convert(a.csv, a.output, symbol=a.symbol, session_date=a.session_date,
                         expected_sha256=a.expected_sha256, encoding=a.encoding,
                         synthetic=a.synthetic, rights_reference=a.rights_reference,
                         verified_timezone=a.verified_timezone)
    except (OSError, ValueError, RuntimeError, csv.Error) as err:
        cli.exit(2, f"Profit conversion refused: {err}\n")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
