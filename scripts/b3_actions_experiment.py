import dpkt, struct, json, re, socket
from zipfile import ZipFile
from collections import Counter, defaultdict
from decimal import Decimal
from futures_lab.fast_xml_registry import load_decoders
from futures_lab.fast_cursor import Cursor
from futures_lab.umdf_trade_candidate import extract_candidates
from futures_lab.research_event_benchmark import compare_events
from types import SimpleNamespace
from pathlib import Path
import os
import hashlib
import gzip
from dataclasses import asdict
root=Path(os.environ.get('B3_DATA_DIR','b3-data'))
templates=root/'templates.zip'
with ZipFile(templates) as z:
    xml=z.read('templates-5.1.19.xml')
decoders={i:load_decoders(xml,[i])[i] for i in (156,158)}
pcap=root/'capture.pcap'
assert pcap.exists(), 'PCAP ausente'
max_frames=int(os.environ.get('B3_MAX_FRAMES','2000000'))
max_trades=int(os.environ.get('B3_MAX_TRADES','100000'))
if not 1 <= max_frames <= 20000000 or not 400 <= max_trades <= 1000000:
    raise ValueError('Invalid research limits')
symbols={}
trades=defaultdict(list)
counts=Counter()
errors=Counter()
sequence_audit=Counter()
udp_destinations=Counter()
last_sequence=None
last_capture_time=None
aggressor_fields=Counter()
trade_field_presence=defaultdict(Counter)
quote_field_presence=defaultdict(Counter)
entry_type_actions=defaultdict(Counter)
trade_entries=Counter()
chronology=defaultdict(Counter)
last_trade_key={}
trade_ranges={}
entry_types=defaultdict(Counter)
entry_actions=defaultdict(Counter)
unmapped_entries=0
cap_skips=Counter()
seen=defaultdict(set)
capture_digest=hashlib.sha256()
with pcap.open('rb') as source:
    for chunk in iter(lambda: source.read(8*1024*1024), b''):
        capture_digest.update(chunk)
capture_sha256=capture_digest.hexdigest()
def checkpoint(frame):
    target=root/'B3_extraction_progress.json'
    tmp=target.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(schema_version=1,capture_sha256=capture_sha256,frames=frame,frame_limit=max_frames,trade_limit=max_trades,trade_counts={k:len(v) for k,v in trades.items()},errors=dict(errors),templates=dict(counts),mode='EXPLORATORY_ONLY',training_approved=False,live_approved=False)))
    os.replace(tmp,target)
    # Atomic aggregate checkpoint; not a resumable candidate snapshot.
    snapshot=root/'B3_candidate_counts.json.gz'
    pending=snapshot.with_suffix('.tmp')
    with gzip.open(pending,'wt',encoding='utf-8') as stream:
        json.dump(dict(schema_version=1,capture_sha256=capture_sha256,frame_limit=max_frames,trade_limit=max_trades,frames=frame,template_sha256=hashlib.sha256(xml).hexdigest(),mode='EXPLORATORY_ONLY',training_approved=False,live_approved=False,trade_counts={k:len(v) for k,v in trades.items()}),stream,default=str)
    os.replace(pending,snapshot)

validation_only = os.environ.get(
    'B3_VALIDATION_ONLY', 'true'
).lower() == 'true'
processed=0
with pcap.open('rb') as f:
    for n,(capture_time,raw) in enumerate(dpkt.pcap.Reader(f),1):
        if n>max_frames: break
        processed=n
        if n%100000==0:
            checkpoint(n-1)
        try:
            ip=dpkt.ethernet.Ethernet(raw).data
            if not isinstance(ip,dpkt.ip.IP) or not isinstance(ip.data,dpkt.udp.UDP): continue
            udp_destinations[f'{socket.inet_ntoa(ip.dst)}:{ip.data.dport}']+=1
            if ip.dst!=bytes([239,90,110,2]) or ip.data.dport!=22001: continue
            data=bytes(ip.data.data)
            seq,a,b,size=struct.unpack('>IHHH',data[:10])
            if (a,b)!=(1,1) or size!=len(data)-10: raise ValueError('framing')
            sequence_audit['packets']+=1
            if last_sequence is not None:
                delta=(seq-last_sequence) % (2**32)
                if delta==0: sequence_audit['adjacent_duplicates']+=1
                elif delta>=2**31: sequence_audit['backward_or_reset']+=1
                elif delta>1:
                    sequence_audit['forward_gap_events']+=1
                    sequence_audit['forward_gap_slots']+=delta-1
            last_sequence=seq
            if last_capture_time is not None and capture_time<last_capture_time:
                sequence_audit['capture_timestamp_regressions']+=1
            last_capture_time=capture_time
            payload=data[10:]
            c=Cursor(payload)
            if not c.pmap()[0]: raise ValueError('implicit template')
            tid=c.integer()
            counts[tid]+=1
            if tid not in decoders: continue
            msg=decoders[tid](payload)
            if tid==156:
                for e in msg['RelatedSym']:
                    sid,sym=e['SecurityID'],e['Symbol']
                    if sid in symbols and symbols[sid]!=sym: raise RuntimeError('Conflicting definition')
                    symbols[sid]=sym
            else:
                for e in msg['MDEntries']:
                    sid=e.get('SecurityID')
                    sym=symbols.get(sid,'')
                    if not sym:
                        unmapped_entries+=1
                    if not re.fullmatch(r'(WIN[GJMQVZ]|WDO[FGHJKMNQUVXZ])[0-9]{2}',sym): continue
                    entry_types[sym][str(e.get('MDEntryType'))]+=1
                    entry_actions[sym][str(e.get('MDUpdateAction'))]+=1
                    entry_type_actions[sym][str(e.get('MDEntryType'))+':'+str(e.get('MDUpdateAction'))]+=1
                    if e.get('MDEntryType') in ('0','1'):
                        quote_field_presence[sym].update(k for k,v in e.items() if v is not None)
                    if e.get('MDEntryType')!='2' or e.get('MDUpdateAction')!=0: continue
                    trade_entries[sym]+=1
                    # Observe raw exchange fields before the selection cap.
                    date,time,rpt=(e.get(k) for k in ('MDEntryDate','MDEntryTime','RptSeq'))
                    audit=chronology[sym]
                    audit['entries']+=1
                    if any(type(v) is not int or v<0 for v in (date,time,rpt)):
                        audit['invalid_or_missing_integer']+=1
                    else:
                        key=(date,time,rpt)
                        if sym in last_trade_key:
                            pd,pt,pr=last_trade_key[sym]
                            if (date,time)<(pd,pt): audit['datetime_regressions']+=1
                            if date==pd and rpt<=pr: audit['nonincreasing_trade_rptseq']+=1
                            if date!=pd: audit['date_transitions']+=1
                        last_trade_key[sym]=key
                        bounds=trade_ranges.setdefault(sym,{'first':key,'min':key,'max':key})
                        bounds['min']=min(bounds['min'],key)
                        bounds['max']=max(bounds['max'],key)
                        bounds['last']=key
                    trade_field_presence[sym].update(k for k,v in e.items() if v is not None)
                    for field,value in e.items():
                        if 'aggress' in field.lower() and value is not None:
                            aggressor_fields[field]+=1
                    if len(trades[sym])>=max_trades:
                        cap_skips[sym]+=1
                        continue
                    row=SimpleNamespace(fields=e,security_id=sid,symbol=sym)
                    for t in extract_candidates([row],trade_type='2',new_action=0,tick_sizes={'WIN':Decimal('5'),'WDO':Decimal('0.5')}):
                        if (sid,t.trade_id) in seen[sym]:
                            errors['duplicate trade']+=1
                            continue
                        seen[sym].add((sid,t.trade_id))
                        trades[sym].append(t)
        except (ValueError,KeyError,TypeError,IndexError,struct.error,dpkt.UnpackError) as exc:
            errors[type(exc).__name__+':'+str(exc)[:100]]+=1
        if n%100000==0: print('Frames:',n,'trades:',{k:len(v) for k,v in trades.items()},flush=True)
checkpoint(processed)
report=dict(capture_sha256=capture_sha256,frames_processed=processed,template_sha256=hashlib.sha256(xml).hexdigest(),frame_limit=max_frames,trade_limit=max_trades,provenance_verified=False,mode='EXPLORATORY_ONLY',training_approved=False,live_approved=False,templates=dict(counts),symbols=symbols,errors=dict(errors),trade_counts={k:len(v) for k,v in trades.items()},models={})
report['training_requested']=not validation_only
report['validation_only']=validation_only
report['experimental_fit_allowed']=not validation_only
report['training_block_reason']='Validation-only requested' if validation_only else None
report['promotion_block_reason']='Capture not technically certified'
report['entry_types_by_contract']={k:dict(v) for k,v in entry_types.items()}
report['entry_actions_by_contract']={k:dict(v) for k,v in entry_actions.items()}
report['unmapped_entries']=unmapped_entries
report['order_book_reconstructed']=False
report['observed_udp_destinations']=dict(udp_destinations)
report['destination_inventory_scope']='IPv4 UDP packets in bounded capture prefix; destination alone does not identify instrument coverage.'
report['packet_sequence_observations']=dict(sequence_audit)
report['sequence_certified']=False
report['exchange_trade_chronology_verified']=False
report['trade_chronology_observations']={k:dict(v) for k,v in chronology.items()}
report['trade_chronology_raw_ranges']=trade_ranges
report['trade_chronology_scope']='Raw integer field observations before cap; no certified time encoding or RptSeq semantics.'
report['aggressor_field_presence']=dict(aggressor_fields)
report['trade_field_presence']={k:dict(v) for k,v in trade_field_presence.items()}
report['quote_field_presence']={k:dict(v) for k,v in quote_field_presence.items()}
report['entry_type_actions']={k:dict(v) for k,v in entry_type_actions.items()}
report['trade_entries_before_cap']=dict(trade_entries)
report['entries_skipped_due_to_cap']=dict(cap_skips)
report['audit_scope']='Selected multicast stream, bounded prefix; sequence resets and fragmentation semantics not certified; capture timestamps are not exchange timestamps.'
for sym,rows in trades.items():
    if report['validation_only'] or len(rows)<400: continue
    try:
        report['models'][sym]={}
        for window in (20,50,100):
            try:
                report['models'][sym][str(window)]=compare_events(rows,window=window,threshold_ticks=1,train_percent=70,walk_forward=True)
            except ValueError as exc:
                report['models'][sym][str(window)]={'status':'blocked','reason':str(exc)}
    except ValueError as exc:
        report['models'][sym]={'status':'blocked','reason':str(exc)}
out=root/'B3_experimental_training_report.json'
out.write_text(json.dumps(report,default=str,indent=2))
print('Contratos:',report['trade_counts'])
print('Relatório:',out)
print('AUDIT_SUMMARY:', json.dumps({k: report[k] for k in ('frames_processed','validation_only','entry_types_by_contract','entry_actions_by_contract','unmapped_entries','order_book_reconstructed','observed_udp_destinations','packet_sequence_observations','aggressor_field_presence','trade_field_presence','quote_field_presence','entry_type_actions','trade_entries_before_cap','entries_skipped_due_to_cap','trade_counts','errors','sequence_certified','exchange_trade_chronology_verified','trade_chronology_observations','trade_chronology_raw_ranges','training_approved')}, sort_keys=True), flush=True)

