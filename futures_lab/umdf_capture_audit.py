"""Offline Colab-compatible capture audit. dpkt is an optional dependency."""
from zipfile import ZipFile
from hashlib import sha256
from .umdf_capture_dates import audit_dates
from socket import inet_aton
from itertools import islice
from .fast_xml_registry import load_decoders
from .umdf_packet_audit import audit_packets
from .umdf_internal_dates import InternalDates
from .umdf_instrument_evidence import InstrumentEvidence
from .umdf_trade_evidence import TradeEvidence
from .umdf_selected_trades import SelectedTrades

def udp_payloads(frames, *, source, destination, port, dpkt):
    src,dst=inet_aton(source),inet_aton(destination)
    for _,raw in frames:
        eth=dpkt.ethernet.Ethernet(raw)
        ip=eth.data
        if not isinstance(ip,dpkt.ip.IP) or ip.src!=src or ip.dst!=dst:
            continue
        if ip.off & 0x3fff:
            raise ValueError("Fragmented IPv4 packet")
        udp=ip.data
        if isinstance(udp,dpkt.udp.UDP) and udp.dport==port and udp.sport==port:
            if udp.ulen!=8+len(udp.data):
                raise ValueError("Truncated UDP payload")
            yield bytes(udp.data)

def audit_capture(capture_zip, template_zip, *, source, destination, port,
                  max_frames=100000, template_member="templates-5.1.19.xml", on_decoded=None, internal_dates=False, instruments=False, trade_security_id=None, selected_trade_options=None, experimental_options=None):
    if experimental_options is not None and (selected_trade_options is None or not isinstance(experimental_options,dict)):
        raise ValueError('Experimental benchmark requires selected trade options')
    if type(max_frames) is not int or max_frames<=0 or type(port) is not int or not 0<port<=65535:
        raise ValueError("Invalid capture limits")
    if on_decoded is not None and not callable(on_decoded):
        raise TypeError("Invalid decoded observer")
    if type(internal_dates) is not bool:
        raise TypeError("Invalid internal date option")
    if type(instruments) is not bool:
        raise TypeError("Invalid instrument option")
    selected=SelectedTrades(**selected_trade_options) if selected_trade_options is not None else None
    trades=TradeEvidence(trade_security_id) if trade_security_id is not None else None
    inventory=InstrumentEvidence() if instruments else None
    evidence=InternalDates() if internal_dates else None
    def observe(sequence,template_id,message):
        if evidence is not None:
            evidence.ingest(sequence,template_id,message)
        if inventory is not None:
            inventory.ingest(sequence,template_id,message)
        if selected is not None:
            selected.ingest(sequence,template_id,message)
        if trades is not None:
            trades.ingest(sequence,template_id,message)
        if on_decoded is not None:
            on_decoded(sequence,template_id,message)
    import dpkt
    with ZipFile(template_zip) as z:
        info=z.getinfo(template_member)
        if info.file_size>8*1024*1024:
            raise ValueError("XML too large")
        xml=z.read(info)
    decoders={}
    compile_errors={}
    for tid in (81,142,144,156,158):
        try:
            decoders.update(load_decoders(xml,[tid]))
        except (ValueError,KeyError,TypeError,SyntaxError) as exc:
            compile_errors[tid]=str(exc)
    with ZipFile(capture_zip) as z:
        members=[i for i in z.infolist() if i.filename.lower().endswith(".pcap")]
        if len(members)!=1:
            raise ValueError("Expected one PCAP member")
        with z.open(members[0]) as stream:
            reader=dpkt.pcap.Reader(stream)
            if reader.datalink()!=1:
                raise ValueError("Expected Ethernet capture")
            timestamps=[]
            def observed_frames():
                for stamp, raw in islice(reader,max_frames):
                    timestamps.append(stamp)
                    yield stamp, raw
            report=audit_packets(udp_payloads(observed_frames(),source=source,destination=destination,port=port,dpkt=dpkt),decoders,max_packets=max_frames,on_decoded=observe if evidence is not None or inventory is not None or trades is not None or selected is not None or on_decoded is not None else None)
    try:
        dates=audit_dates(members[0].filename,timestamps)
    except (ValueError,OverflowError,OSError) as exc:
        dates={"date_consistent":False,"error":str(exc)}
    report.update(template_sha256=sha256(xml).hexdigest(),pcap_member=members[0].filename,
                  frames_observed=len(timestamps),date_audit=dates,
                  template_compile_errors=compile_errors,frame_limit=max_frames,
                  capture_fully_verified=False,training_approved=False)
    if evidence is not None:
        report["internal_dates"]=evidence.report()
    if inventory is not None:
        report["instruments"]=inventory.report()
    if trades is not None:
        report["trade_evidence"]=trades.report()
    if selected is not None:
        if report['failures'] or compile_errors:
            raise ValueError('Incomplete selected trade capture')
        report['selected_trades']=selected.report()
        if experimental_options is not None:
            report['experimental_benchmark']=selected.experimental_benchmark(**experimental_options)
    return report
