"""Pack private V5 oracle fixtures for the MT5 Strategy Tester (no fit/orders).

Run on the VM, never commit the input or output. --vectors JSONL rows:
{"model":"observable","features":[...]} (same values/order as the original replay).
Output: qf_rf_parity_v1.bin under MQL5/Files, local tester agents only.
This isolates inference parity, not end-to-end tick/feature parity.
"""
import argparse
import hashlib
import io
import json
import math
import struct
from pathlib import Path

from qf_mt5_calibration_shadow import _predict, load_pinned_model

# name, dimensions, originally reported inference rows, pinned file SHA-256.
ARMS = (
    ("observable", 21, 1708, "6eb2250508d1975d3e120336574729f472c0420865f9400b6bf76e3566205406"),
    ("mini_original", 4, 1337, "8dd8136ea699322dcbc88c540f10bd21c30090730e54faf20209626f5e681561"),
    ("paired_original", 7, 1014, "8b5898289e801fc496a255846065af4260b33b94598d3107f4ab22364274092e"),
    ("mini_extended", 14, 1337, "353e4c31bde4f8b7c29e928d884cb6318acf7ef8b12f14875e5649904f7e3e48"),
    ("paired_extended", 27, 1014, "91badc3bf74875eb58e75f4e655ee5dec29ce431397ff9d587275b9be4544c92"),
)
MAGIC = 0x51465231

def build(model_paths, vector_bytes, expected_vector_sha):
    if hashlib.sha256(vector_bytes).hexdigest() != expected_vector_sha:
        raise ValueError("vector source hash mismatch")
    grouped = {name: [] for name, *_ in ARMS}
    for line in vector_bytes.splitlines():
        row = json.loads(line)
        grouped[row["model"]].append(row["features"])
    out = io.BytesIO()
    def put(fmt, *args):
        out.write(struct.pack("<" + fmt, *args))
    put("ii", MAGIC, len(ARMS))
    for idx, (path, (name, dim, count, pin)) in enumerate(zip(model_paths, ARMS)):
        source = Path(path).read_bytes()
        if hashlib.sha256(source).hexdigest() != pin:
            raise ValueError("model file hash mismatch: " + name)
        m = json.loads(source)
        load_pinned_model(m, m["manifest_sha256"])
        if (len(m["feature_names"]) != dim or m.get("asset") != "WDO"
            or (idx == 0 and m["schema"] != "qf-mt5-observable-rf-v1")
            or (idx and (m["schema"] != "qf008-rf-classifier-v1" or m.get("arm") != name))):
            raise ValueError("model identity mismatch: " + name)
        rows = grouped[name]
        if len(rows) != count:
            raise ValueError("replay row count mismatch: " + name)
        offsets = [0]
        for tree in m["trees"]:
            offsets.append(offsets[-1] + len(tree["nodes"]))
        put("iiiii", idx, dim, len(m["trees"]), offsets[-1], len(rows))
        for off in offsets:
            put("i", off)
        for t, tree in enumerate(m["trees"]):
            base, end = offsets[t:t+2]
            for n in tree["nodes"]:
                if "leaf_counts" in n:
                    c0, c1 = n["leaf_counts"]
                    if not all(math.isfinite(x) and x >= 0 for x in (c0, c1)) or not 0 < c0+c1 < math.inf:
                        raise ValueError("invalid leaf")
                    put("iiiddd", -1, 0, 0, 0, c0, c1)
                else:
                    f, l, r = n["feature"], n["left"], n["right"]
                    if not (0 <= f < dim and 0 <= l < end-base and 0 <= r < end-base
                            and math.isfinite(n["threshold"])):
                        raise ValueError("invalid node")
                    put("iiiddd", f, base+l, base+r, n["threshold"], 0, 0)
        for x in rows:
            put(f"{dim+1}d", *x, _predict(m, x))
    return out.getvalue()

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models", nargs=5, required=True, metavar="FILE",
                    help="Order: " + ", ".join(a[0] for a in ARMS))
    ap.add_argument("--vectors", type=Path, required=True)
    ap.add_argument("--vectors-sha256", required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    a = ap.parse_args()
    data = build(a.models, a.vectors.read_bytes(), a.vectors_sha256.lower())
    with (a.out_dir / "qf_rf_parity_v1.bin").open("xb") as f:
        f.write(data)
    print(f"models={len(ARMS)} vectors={sum(a[2] for a in ARMS)} "
          f"bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()}")

if __name__ == "__main__":
    main()
