"""Synthetic performance benchmark; timings are machine-specific."""
from time import perf_counter
from .research_latency import Quote,QuoteIndex,select_fill

def benchmark_lookup(*,rows=100000,queries=100):
    if type(rows) is not int or type(queries) is not int or not 1<=rows<=1000000 or not 1<=queries<=1000 or rows*queries>20000000:
        raise ValueError("Benchmark budget exceeded")
    quotes=tuple(Quote("WINZ26",i*2,100,101,5,5) for i in range(rows))
    requests=tuple(dict(symbol="WINZ26",side="buy" if i%2 else "sell",decision_ns=2*((i*7919)%rows),latency_ns=1,timeout_ns=1,quantity=1) for i in range(queries))
    start=perf_counter()
    index=QuoteIndex(quotes)
    build=perf_counter()-start
    start=perf_counter()
    baseline=tuple(select_fill(quotes,**r) for r in requests)
    linear=perf_counter()-start
    start=perf_counter()
    indexed=tuple(select_fill(index,**r) for r in requests)
    binary=perf_counter()-start
    if baseline!=indexed:
        raise RuntimeError("Lookup parity failure")
    return dict(rows=rows,queries=queries,index_build_seconds=build,linear_seconds=linear,indexed_seconds=binary,parity=True,mode="PAPER_ONLY")

if __name__=="__main__":
    import json
    print(json.dumps(benchmark_lookup(),indent=2))
