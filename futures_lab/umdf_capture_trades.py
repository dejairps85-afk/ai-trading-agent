"""Bounded offline integration; never approves training or execution."""
from .umdf_capture_audit import audit_capture
from .umdf_trade_pipeline import TradePipeline

def capture_trades(capture_zip, template_zip, *, trade_type, new_action,
                   tick_sizes, max_trades=100000, **capture_options):
    if type(max_trades) is not int or not 0<max_trades<=100000:
        raise ValueError("Invalid trade limit")
    pipeline=TradePipeline(trade_type=trade_type,new_action=new_action,tick_sizes=tick_sizes)
    trades=[]
    def observe(sequence, template_id, message):
        batch=pipeline.ingest(sequence,template_id,message)
        if len(trades)+len(batch)>max_trades:
            raise ValueError("Trade limit exceeded")
        trades.extend(batch)
    report=audit_capture(capture_zip,template_zip,on_decoded=observe,**capture_options)
    if report["failures"] or report["template_compile_errors"] or not pipeline.valid or not pipeline.builder.complete:
        raise ValueError("Capture or catalog incomplete")
    return dict(trades=tuple(trades),audit=report,mode="PAPER_ONLY",training_approved=False)
