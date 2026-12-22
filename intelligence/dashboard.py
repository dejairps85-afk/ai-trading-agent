"""QuantumFlow Intelligence: local, read-only observer of the native shadow journal."""
import argparse
from collections import Counter
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
from pathlib import Path
import re
import time
from performance import read_performance
from market import sample

ROOT = Path(__file__).resolve().parent
SERVER = "ClearInvestimentos-DEMO"
MODEL = "paired_original"
TARGET = "candidate_side_correct_vwap_k11_k21"
CUT = .53
MAX_BYTES = 256 * 1024 * 1024
MAX_LINE = 1024 * 1024
MAX_DECISIONS = 20000
STALE_SECONDS = 20
STAGES = ("ticks_recebidos", "ticks_aceitos", "bins_emitidos",
          "features_construidas", "predict_calls", "journal_acks")


def digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def count(v):
    return v if type(v) is int and v >= 0 else None


def label(v):
    # Only short machine identifiers, never raw exceptions, paths or secrets.
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.:+|/-]{1,100}", v) else None


def empty(status, detail):
    return {"status": status, "detail": detail, "source": "shadow.jsonl",
            "read_only": True, "financial": None, "session": None,
            "totals": None, "decisions": [], "feed": [], "funnel": [],
            "reasons": [], "heartbeat": None}


def demo(row):
    return row.get("account_mode") == "demo" and row.get("account_server") == SERVER


def read_snapshot(path, now=None):
    """Read complete newline-terminated records only. Never open for writing."""
    now = time.time() if now is None else now
    if path is None:
        return empty("waiting", "Configure o caminho do journal.")
    try:
        with Path(path).open("rb") as stream:
            header = hb = None
            prev = None
            seq = 0
            decisions, acks = {}, {}
            outcomes = 0
            partial = False
            consumed = 0
            while True:
                line = stream.readline(MAX_LINE + 1)
                if not line:
                    break
                consumed += len(line)
                if consumed > MAX_BYTES or len(line) > MAX_LINE:
                    return empty("invalid", "Journal excede o limite de leitura.")
                if not line.endswith(b"\n"):
                    partial = True
                    break
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("row")
                body = dict(row)
                h = body.pop("entry_hash", None)
                if type(row.get("seq")) is not int or row["seq"] != seq or row.get("prev_hash") != prev or digest(body) != h:
                    raise ValueError("chain")
                prev = h
                seq += 1
                kind = row.get("type")
                if seq == 1:
                    if (kind != "header" or not demo(row) or row.get("execution_surface") != "none_read_only"
                            or row.get("prospective") is not True
                            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.get("session_date")))
                            or not isinstance(row.get("model_pins"), dict)):
                        return empty("blocked", "Origem diferente de Clear Demo shadow prospectivo.")
                    header = row
                    continue
                if kind == "header":
                    raise ValueError("duplicate header")
                if kind == "connection_provenance":
                    if not demo(row.get("current") or {}):
                        return empty("blocked", "Mudança de identidade: origem não é Clear Demo.")
                if kind == "heartbeat":
                    if not demo(row):
                        return empty("blocked", "Heartbeat fora da Clear Demo.")
                    hb = row
                elif kind in ("prediction", "abstention"):
                    if (row.get("model_pin") != header["model_pins"].get(row.get("model"))
                            or not row.get("model_pin") or row.get("prospective") is not True
                            or row.get("source") != "MT5" or row.get("session") != header["session_date"]
                            or row.get("mini") != header.get("mini") or row.get("full") != header.get("full")):
                        raise ValueError("decision provenance")
                    if len(decisions) >= MAX_DECISIONS:
                        return empty("invalid", "Limite de decisões excedido.")
                    decisions[row["seq"]] = row
                elif kind == "prediction_persisted":
                    ref = row.get("ref_seq")
                    target = decisions.get(ref)
                    if (type(ref) is not int or target is None or ref in acks or
                        row.get("ref_type") != target.get("type") or row.get("key") != target.get("key")
                        or row.get("model") != target.get("model")):
                        raise ValueError("ack")
                    acks[ref] = row
                elif kind == "outcome":
                    outcomes += 1
            if header is None:
                return empty("waiting", "Aguardando cabeçalho completo.")
    except FileNotFoundError:
        return empty("waiting", "Journal ainda não disponível.")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return empty("invalid", "Falha de leitura ou de integridade. Dados ocultados.")
    return summarize(header, hb, decisions, acks, outcomes, seq, partial, now)


def summarize(header, hb, decisions, acks, outcomes, seq, partial, now):
    totals = dict(predictions=0, abstentions=0, eligible=0, candidates=0,
                  late=0, unconfirmed=0, acks=len(acks), outcomes=outcomes, entries=seq)
    recent, reasons = [], Counter()
    try:
        for ref, row in decisions.items():
            ack = acks.get(ref, {})
            p = row.get("probability")
            prediction = row["type"] == "prediction"
            if prediction and not (number(p) and 0 <= p <= 1):
                raise ValueError("probability")
            ts = ack.get("persisted_at_epoch")
            cutoff, target = row.get("feature_cutoff_epoch"), row.get("target_start_epoch")
            inf = row.get("inference_completed_at_epoch")
            eligible = (prediction and ack.get("eligible") is True
                        and ack.get("logged_before_outcome") is True
                        and all(number(v) for v in (cutoff, inf, ts, target))
                        and cutoff <= inf <= ts <= target)
            gate = ((row.get("quality") or {}).get("feed_gate") or {}).get(row.get("model")) or {}
            candidate = (eligible and row.get("model") == MODEL and row.get("target") == TARGET
                         and row.get("candidate_side") in (-1, 1) and p >= CUT
                         and gate.get("allowed") is True)
            reason = label(gate.get("reason")) or label(row.get("reason"))
            if prediction:
                totals["predictions"] += 1
                if eligible:
                    totals["eligible"] += 1
                elif ack.get("eligible") is False:
                    totals["late"] += 1
                else:
                    totals["unconfirmed"] += 1
                if candidate:
                    totals["candidates"] += 1
            else:
                totals["abstentions"] += 1
                reasons[reason or "motivo_nao_disponivel"] += 1
            recent.append({"seq": ref, "kind": row["type"], "model": label(row.get("model")),
                           "contract": label(row.get("contract")),
                           "timestamp": ts if number(ts) else None,
                           "probability": p if prediction else None,
                           "side": row.get("candidate_side") if row.get("candidate_side") in (-1,1) else None,
                           "reason": reason, "eligible": eligible, "candidate": candidate,
                           "ack": ref in acks, "gate": gate.get("allowed") if type(gate.get("allowed")) is bool else None})
        htime = hb.get("at_epoch") if hb else None
        age = now - htime if number(htime) else None
        if age is not None and age < -2:
            status, detail = "invalid", "Heartbeat futuro: relógio divergente."
        elif age is None:
            status, detail = "waiting", "Sem heartbeat registrado."
        elif age > STALE_SECONDS:
            status, detail = "stale", "Registro histórico ou produtor sem heartbeat recente."
        else:
            status, detail = "observed", "Heartbeat recente no arquivo; cobertura não certificada."
        if status == "invalid":
            return empty(status, detail)
        funnel = (hb or {}).get("funnel") or {}
        stage_counts = ((hb or {}).get("funnel_diagnosis") or {}).get("counts") or {}
        feeds = []
        for symbol in (header.get("mini"), header.get("full")):
            ft = (funnel.get("ticks") or {}).get(symbol) or {}
            feeds.append({"symbol": label(symbol), **{k: count(ft.get(k)) for k in ("received","accepted","buffered")},
                          "rejected": sum(x for x in (ft.get("rejected") or {}).values() if count(x) is not None) if isinstance(ft.get("rejected"), dict) else None})
        return {"status": status, "detail": detail, "source": "shadow.jsonl", "read_only": True,
                "financial": None, "partial_tail": partial, "session": header["session_date"],
                "contracts": [label(header.get("mini")), label(header.get("full"))],
                "version": label(header.get("version")), "totals": totals,
                "heartbeat": {"timestamp": htime, "age": max(0, age) if age is not None else None,
                              "poll": count((hb or {}).get("poll"))},
                "decisions": recent[-500:], "feed": feeds,
                "funnel": [{"stage": s, "count": count(stage_counts.get(s))} for s in STAGES],
                "reasons": [{"reason": k, "count": n} for k,n in reasons.most_common(20)]}
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return empty("invalid", "Estrutura do journal incompatível. Dados ocultados.")


class AppendSnapshot:
    """Read-only incremental chain scan. Validates complete appended records.
    Each refresh checks the original header and prior boundary; the historical
    prefix is not fully rescanned. A replaced/truncated file or bad chain fails closed.
    """
    def __init__(self, path, budget=16*1024*1024):
        self.path = Path(path) if path else None
        self.budget = budget
        self.offset = self.seq = self.outcomes = 0
        self.header = self.hb = self.prev = self.identity = None
        self.decisions, self.acks = {}, {}
        self.first_hash = self.last_hash = None
        self.last_at = 0
        self.last_size = self.last_mtime = None
        self.failure = None

    def _scan(self, now):
        if self.path is None:
            return empty("waiting", "Configure o caminho do journal.")
        header,hb,prev,seq=self.header,self.hb,self.prev,self.seq
        decisions,acks,outcomes=self.decisions,self.acks,self.outcomes
        partial=False
        consumed=0
        try:
            with self.path.open("rb") as stream:
                import os
                stat=os.fstat(stream.fileno())
                identity=(stat.st_dev,stat.st_ino)
                if self.identity is not None and (identity != self.identity or stat.st_size < self.offset):
                    return empty("invalid","Journal substituído ou truncado. Leitura bloqueada.")
                if self.offset:
                    line=stream.readline(MAX_LINE+1)
                    if hashlib.sha256(line).digest()!=self.first_hash:
                        return empty("invalid","Cabeçalho do journal alterado.")
                    stream.seek(self.last_at)
                    if hashlib.sha256(stream.readline(MAX_LINE+1)).digest()!=self.last_hash:
                        return empty("invalid","Limite anterior do journal alterado.")
                    if self.last_size==stat.st_size and self.last_mtime!=stat.st_mtime_ns:
                        return empty("invalid","Journal alterado sem acréscimo.")
                self.identity=identity
                stream.seek(self.offset)
                began=time.monotonic()
                while stream.tell()<stat.st_size and consumed<self.budget and time.monotonic()-began<.8:
                    pos=stream.tell()
                    line=stream.readline(min(MAX_LINE+1,stat.st_size-pos))
                    if not line:
                        break
                    if len(line)>MAX_LINE:
                        return empty("invalid","Linha excede o limite de leitura.")
                    if not line.endswith(b"\n"):
                        partial=True
                        stream.seek(pos)
                        break
                    consumed+=len(line)
                    line_hash=hashlib.sha256(line).digest()
                    if not seq: self.first_hash=line_hash
                    self.last_hash,self.last_at=line_hash,pos
                    self.offset=stream.tell()
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("row")
                    body = dict(row)
                    h = body.pop("entry_hash", None)
                    if type(row.get("seq")) is not int or row["seq"] != seq or row.get("prev_hash") != prev or digest(body) != h:
                        raise ValueError("chain")
                    prev = h
                    seq += 1
                    kind = row.get("type")
                    if seq == 1:
                        if (kind != "header" or not demo(row) or row.get("execution_surface") != "none_read_only"
                                or row.get("prospective") is not True
                                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.get("session_date")))
                                or not isinstance(row.get("model_pins"), dict)):
                            return empty("blocked", "Origem diferente de Clear Demo shadow prospectivo.")
                        header = row
                        continue
                    if kind == "header":
                        raise ValueError("duplicate header")
                    if kind == "connection_provenance":
                        if not demo(row.get("current") or {}):
                            return empty("blocked", "Mudança de identidade: origem não é Clear Demo.")
                    if kind == "heartbeat":
                        if not demo(row):
                            return empty("blocked", "Heartbeat fora da Clear Demo.")
                        hb = row
                    elif kind in ("prediction", "abstention"):
                        if (row.get("model_pin") != header["model_pins"].get(row.get("model"))
                                or not row.get("model_pin") or row.get("prospective") is not True
                                or row.get("source") != "MT5" or row.get("session") != header["session_date"]
                                or row.get("mini") != header.get("mini") or row.get("full") != header.get("full")):
                            raise ValueError("decision provenance")
                        if len(decisions) >= MAX_DECISIONS:
                            return empty("invalid", "Limite de decisões excedido.")
                        decisions[row["seq"]] = row
                    elif kind == "prediction_persisted":
                        ref = row.get("ref_seq")
                        target = decisions.get(ref)
                        if (type(ref) is not int or target is None or ref in acks or
                            row.get("ref_type") != target.get("type") or row.get("key") != target.get("key")
                            or row.get("model") != target.get("model")):
                            raise ValueError("ack")
                        acks[ref] = row
                    elif kind == "outcome":
                        outcomes += 1

                self.header,self.hb,self.prev,self.seq=header,hb,prev,seq
                self.outcomes=outcomes
                self.last_size,self.last_mtime=stat.st_size,stat.st_mtime_ns
                if header is None:
                    return empty("waiting","Aguardando cabeçalho completo.")
                result=summarize(header,hb,decisions,acks,outcomes,seq,partial,now)
                result["scan"]={"bytes_read":self.offset,"bytes_available":stat.st_size,
                                "incremental":True,"catching_up":not partial and self.offset<stat.st_size}
                if result["scan"]["catching_up"] and result["status"] not in ("invalid","blocked"):
                    result["status"]="catching_up"
                    result["detail"]="Validando registros acumulados; dados exibidos são prefixo verificado, não estado ao vivo."
                return result
        except FileNotFoundError:
            return empty("invalid" if self.offset else "waiting","Journal não está disponível.")
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            return empty("invalid","Falha de leitura ou integridade. Dados ocultados.")

    def update(self, now=None):
        if self.failure is not None: return self.failure
        r=self._scan(time.time() if now is None else now)
        if r["status"] in ("invalid","blocked"): self.failure=r
        return r


def observation_progress(path, witness_root):
    # No private file contents or path are returned; only known startup stages and counts.
    stages={"starting":"Preparação iniciada","pin_ok":"Modelo verificado",
            "demo_flat_symbols_verified":"Clear Demo verificada e zerada",
            "starting_observation_no_dispatch":"Observação iniciada, executor desarmado",
            "complete":"Observação encerrada"}
    out={"stage":None,"timestamp":None,"witness":{}}
    try:
        if path is not None:
            with Path(path).open("rb") as f:
                for raw in f:
                    if len(raw)>4096 or not raw.endswith(b"\n"): break
                    r=json.loads(raw); event=r.get("event"); ts=r.get("utc")
                    if event in stages and number(ts): out.update(stage=stages[event],timestamp=ts)
                    elif isinstance(event,str) and event.startswith(("ValueError:","RuntimeError","TypeError","OSError","AssertionError")):
                        out.update(stage="Falha do observador (consulte o relatório técnico)",timestamp=ts if number(ts) else None)
    except (OSError,ValueError,TypeError): pass
    if witness_root:
        for symbol in ("WDOF27","DOLF27"):
            try:
                files=[f for f in (Path(witness_root)/symbol).glob("*.json") if f.stem.isdigit()][:10000]
                out["witness"][symbol]={"files":len(files),"last_end_epoch":max((int(f.stem) for f in files),default=0)/1000 or None}
            except OSError: pass
    return out


def handler_for(path, port, performance_path=None, ranges_path=None, private_host=None, incremental=False, audit_path=None, witness_root=None):
    reader=AppendSnapshot(path) if incremental else None
    hosts={f"127.0.0.1:{port}",f"localhost:{port}"}
    if private_host:
        hosts.update((private_host,private_host+":443"))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            # Loopback and strict Host: no public listener or DNS-rebinding access.
            if self.headers.get("Host") not in hosts:
                self.send_error(403)
                return
            if self.path == "/api/snapshot":
                snapshot = reader.update() if reader else read_snapshot(path)
                snapshot["observation"]=observation_progress(audit_path,witness_root)
                snapshot["financial"] = read_performance(performance_path)
                snapshot["market"] = sample(ranges_path, snapshot.get("contracts")) if snapshot["status"] in ("observed", "stale") else None
                data = json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode()
                mime = "application/json; charset=utf-8"
            elif self.path in ("/", "/app.js", "/style.css"):
                filename, mime = {"/":("index.html","text/html"), "/app.js":("app.js","text/javascript"),
                                  "/style.css":("style.css","text/css")}[self.path]
                data = (ROOT / filename).read_bytes()
                mime += "; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--performance", type=Path, help="private reconciled Demo snapshot")
    parser.add_argument("--ranges", action="store_true", help="read sibling ranges.jsonl as an uncertified chart sample")
    parser.add_argument("--private-host", help="exact existing private tailnet hostname; listener stays loopback")
    parser.add_argument("--audit-status", type=Path)
    parser.add_argument("--witness-session", type=Path)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("porta fora do intervalo")
    if args.private_host and not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net",args.private_host):
        parser.error("hostname Tailscale inválido")
    with HTTPServer(("127.0.0.1", args.port), handler_for(args.journal, args.port, args.performance, args.journal.with_name("ranges.jsonl") if args.ranges and args.journal else None, args.private_host, True, args.audit_status, args.witness_session)) as server:
        print(f"QuantumFlow Intelligence | http://127.0.0.1:{args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
