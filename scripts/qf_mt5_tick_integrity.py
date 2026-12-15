"""Offline audit of one MT5 symbol CSV; no terminal connection or orders.
Required fields: time_msc,bid,ask,last,volume_real,flags.
Retain original row order. Exact repeats are diagnostic, never removed.
"""
import argparse
import csv
import json
import io
import math
from collections import Counter


def audit(rows):
    counts = Counter()
    previous_time = None
    previous_row = None
    first = last_time = None
    for row in rows:
        counts['rows'] += 1
        try:
            ts = int(row['time_msc'])
            bid, ask, last, volume = (float(row[k]) for k in ('bid', 'ask', 'last', 'volume_real'))
            flags = int(row['flags'])
            if ts <= 0 or flags < 0 or not all(math.isfinite(x) and x >= 0 for x in (bid, ask, last, volume)):
                raise ValueError('invalid tick')
        except (ValueError, KeyError, TypeError, OverflowError):
            counts['invalid_rows'] += 1
            continue
        first = ts if first is None else min(first, ts)
        last_time = ts if last_time is None else max(last_time, ts)
        if previous_time is not None and ts < previous_time:
            counts['out_of_order'] += 1
        if previous_time == ts:
            counts['same_timestamp'] += 1
        current = (ts, bid, ask, last, volume, flags)
        if current == previous_row:
            counts['consecutive_identical'] += 1
        previous_time, previous_row = ts, current
        if bid > 0 and ask > 0:
            counts['two_sided_quotes'] += 1
            if bid > ask:
                counts['crossed_quotes'] += 1
        else:
            counts['missing_quote_side'] += 1
        if last > 0 and volume > 0:
            counts['positive_last_and_volume'] += 1
        counts['flags_' + str(flags)] += 1
    critical = ('invalid_rows', 'out_of_order', 'crossed_quotes')
    blocked = not counts['rows'] or any(counts[k] for k in critical)
    return {'status': 'BLOCKED' if blocked else 'STRUCTURAL_CHECK_ONLY',
            'first_time_msc': first, 'last_time_msc': last_time,
            'counts': dict(sorted(counts.items())),
            'limitations': ['Does not prove completeness, aggression, book fidelity, clock alignment or profitability.',
                            'Positive last and volume may persist across quote updates; not a trade count.',
                            'Missing quote sides and repeat rows require contextual review.']}


REQUIRED_FIELDS = {'time_msc', 'bid', 'ask', 'last', 'volume_real', 'flags'}


def csv_rows(stream):
    reader = csv.reader(stream, strict=True)
    header = next(reader, None)
    if not header or any(not name.strip() or name != name.strip() for name in header):
        raise ValueError('missing or invalid header')
    if len(set(header)) != len(header):
        raise ValueError('duplicate header')
    if not REQUIRED_FIELDS.issubset(header):
        raise ValueError('required fields missing')
    for values in reader:
        if len(values) != len(header):
            raise ValueError('invalid row width at line ' + str(reader.line_num))
        yield dict(zip(header, values))


def audit_csv(stream):
    try:
        return audit(csv_rows(stream))
    except (ValueError, csv.Error, UnicodeError) as exc:
        return {'status': 'BLOCKED', 'error': str(exc),
                'counts': {}, 'partial_results_discarded': True}


def self_test():
    def tick(ts=1, bid=100, ask=101):
        return dict(time_msc=ts, bid=bid, ask=ask, last=100, volume_real=1, flags=0)
    assert audit([])['status'] == 'BLOCKED'
    assert audit([tick()])['status'] == 'STRUCTURAL_CHECK_ONLY'
    assert audit([tick(bid=102)])['counts']['crossed_quotes'] == 1
    assert audit([tick(2), tick(1)])['counts']['out_of_order'] == 1
    assert audit([tick(), tick()])['counts']['consecutive_identical'] == 1
    assert audit([tick(bid=float('nan'))])['counts']['invalid_rows'] == 1
    assert audit([tick(ask=0)])['counts']['missing_quote_side'] == 1
    header = 'time_msc,bid,ask,last,volume_real,flags\n'
    valid = '1,100,101,100,1,0\n'
    assert audit_csv(io.StringIO(header + valid))['status'] == 'STRUCTURAL_CHECK_ONLY'
    assert audit_csv(io.StringIO('time_msc,bid,bid,ask,last,volume_real,flags\n1,102,100,101,100,1,0\n'))['status'] == 'BLOCKED'
    assert audit_csv(io.StringIO(header + valid.rstrip() + ',extra\n'))['status'] == 'BLOCKED'
    assert audit_csv(io.StringIO(header + '1,100,101,100,1\n'))['status'] == 'BLOCKED'
    assert audit_csv(io.StringIO(header + valid + '"unterminated\n'))['status'] == 'BLOCKED'
    assert audit_csv(io.StringIO('time_msc,bid,ask,last,flags\n'))['status'] == 'BLOCKED'
    print('13 synthetic checks passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv_path', nargs='?')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.csv_path:
        with open(args.csv_path, encoding='utf-8-sig', newline='') as stream:
            result = audit_csv(stream)
        print(json.dumps(result, indent=2))
        raise SystemExit(2 if result['status'] == 'BLOCKED' else 0)
    else:
        parser.error('provide CSV or --self-test')
