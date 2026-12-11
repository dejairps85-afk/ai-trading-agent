"""Experimental Windows x64 ProfitDLL ABI adapter.

Requires local SDK/header verification and pinned DLL hash. No automatic
loading, routing APIs, credential storage or redistribution. Use isolated
worker process; callback references retained for process lifetime.
"""
import ctypes as C
import sys
from pathlib import Path
from .ingestion_rules import file_sha256

class TAssetID(C.Structure):
    _fields_=[("ticker",C.c_wchar_p),("bolsa",C.c_wchar_p),("feed",C.c_int)]

class WindowsHistoryBackend:
    def __init__(self,path,*,expected_sha256,abi_reviewed=False):
        if sys.platform!="win32" or C.sizeof(C.c_void_p)!=8:raise RuntimeError("Windows Python x64 required")
        if abi_reviewed is not True:raise ValueError("Verify exact local SDK ABI before loading")
        p=Path(path).resolve(strict=True)
        if p.name.lower()!="profitdll.dll" or file_sha256(p)!=expected_sha256:raise ValueError("DLL identity mismatch")
        self._dll=C.WinDLL(str(p))
        self._state_type=C.WINFUNCTYPE(None,C.c_int,C.c_int)
        self._trade_type=C.WINFUNCTYPE(None,TAssetID,C.c_wchar_p,C.c_uint,C.c_double,C.c_double,C.c_int,C.c_int,C.c_int,C.c_int)
        self._progress_type=C.WINFUNCTYPE(None,TAssetID,C.c_int)
        self._refs=[]
        for name,args in (
            ("DLLInitializeMarketLogin",[C.c_wchar_p]*3+[self._state_type]+[C.c_void_p]*7),
            ("SetHistoryTradeCallback",[self._trade_type]),
            ("SetSerieProgressCallback",[self._progress_type]),
            ("GetHistoryTrades",[C.c_wchar_p]*4),
            ("DLLFinalize",[])):
            fn=getattr(self._dll,name);fn.argtypes=args;fn.restype=C.c_int
    def initialize(self,sink,activation,user,password):
        if self._refs:raise RuntimeError("Backend cannot be reused")
        def state(typ,result):
            try:sink("state",int(typ),int(result))
            except BaseException:sink("fault")
        def trade(asset,stamp,num,price,vol,qty,buyer,seller,typ):
            try:sink("trade",asset.ticker,asset.bolsa,int(asset.feed),stamp,int(num),float(price),int(qty),int(typ))
            except BaseException:sink("fault")
        def progress(asset,value):
            try:sink("progress",asset.ticker,asset.bolsa,int(asset.feed),int(value))
            except BaseException:sink("fault")
        self._refs=[self._state_type(state),self._trade_type(trade),self._progress_type(progress)]
        return self._dll.DLLInitializeMarketLogin(activation,user,password,self._refs[0],None,None,None,None,None,None,None)
    def register_history(self):
        code=self._dll.SetHistoryTradeCallback(self._refs[1])
        if code!=0:return code
        return self._dll.SetSerieProgressCallback(self._refs[2])
    def request(self,*args):return self._dll.GetHistoryTrades(*args)
    def finalize(self):return self._dll.DLLFinalize()
