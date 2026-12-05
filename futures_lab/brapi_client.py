"""Bounded read-only HTTP retrieval for BRAPI research."""
import json
from decimal import Decimal
from hashlib import sha256
from datetime import datetime, timezone
from urllib.request import Request, build_opener, HTTPRedirectHandler
from .brapi_history import history_url, parse_history

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def fetch_history(symbol, *, opener=None):
    url=history_url(symbol)
    request=Request(url,headers={"Accept":"application/json","User-Agent":"paper-research/1"},method="GET")
    transport=opener if opener is not None else build_opener(NoRedirect())
    with transport.open(request,timeout=15) as response:
        if response.status!=200 or response.geturl()!=url:
            raise ValueError("Unexpected HTTP response")
        if response.headers.get_content_type()!="application/json":
            raise ValueError("Expected JSON")
        raw=response.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:
            raise ValueError("Response too large")
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key]=value
        return result
    payload=json.loads(raw,parse_float=Decimal,object_pairs_hook=unique)
    report=parse_history(payload,symbol=symbol)
    return dict(report=report,retrieved_at=datetime.now(timezone.utc).isoformat(),
                response_sha256=sha256(raw).hexdigest(),response_bytes=len(raw),
                mode="PAPER_ONLY",training_approved=False)
