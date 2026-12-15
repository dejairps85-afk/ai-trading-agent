// QuantumFlow native read-only probe. Run as a SCRIPT in MetaEditor/MT5 Demo.
// No trading functions, no account or terminal settings changes.
#property strict
#property script_show_inputs
input string ProbeSymbol = "WDOF27";
input ulong FromMsc = 1797329659000;
input ulong ToMsc = 1797329718999;
input uint TickMode = COPY_TICKS_ALL;
void OnStart()
{
   if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   {
      Print("QF blocked: account is not Demo");
      return;
   }
   if(FromMsc == 0 || ToMsc < FromMsc || ToMsc-FromMsc > 300000)
   {
      Print("QF blocked: declare a window of at most five minutes");
      return;
   }
   if(TickMode != COPY_TICKS_ALL && TickMode != COPY_TICKS_INFO && TickMode != COPY_TICKS_TRADE)
   {
      Print("QF blocked: invalid tick mode");
      return;
   }
   if(!SymbolSelect(ProbeSymbol,true))
   {
      Print("QF SymbolSelect failed: ",GetLastError());
      return;
   }
   MqlTick ticks[];
   ResetLastError();
   int n=CopyTicksRange(ProbeSymbol,ticks,TickMode,FromMsc,ToMsc);
   int copy_error=GetLastError();
   PrintFormat("QF native symbol=%s mode=%u from=%I64u to=%I64u rows=%d error=%d build=%d",
               ProbeSymbol,TickMode,FromMsc,ToMsc,n,copy_error,(int)TerminalInfoInteger(TERMINAL_BUILD));
   PrintFormat("QF clock server=%I64d current=%I64d gmt=%I64d local=%I64d",
               (long)TimeTradeServer(),(long)TimeCurrent(),(long)TimeGMT(),(long)TimeLocal());
   if(n<0) return;
   string filename=StringFormat("qf_native_%s_%u_%I64u_%I64u_%I64d.csv",
                                ProbeSymbol,TickMode,FromMsc,ToMsc,(long)TimeLocal());
   if(FileIsExist(filename))
   {
      Print("QF blocked: output already exists");
      return;
   }
   int handle=FileOpen(filename,FILE_WRITE|FILE_CSV|FILE_ANSI,';');
   if(handle==INVALID_HANDLE)
   {
      Print("QF FileOpen error: ",GetLastError());
      return;
   }
   FileWrite(handle,"time","time_msc","bid","ask","last","volume","volume_real","flags");
   for(int i=0;i<n;i++)
   {
      FileWrite(handle,IntegerToString((long)ticks[i].time),
         IntegerToString(ticks[i].time_msc),
         DoubleToString(ticks[i].bid,16),DoubleToString(ticks[i].ask,16),
         DoubleToString(ticks[i].last,16),
         StringFormat("%I64u",ticks[i].volume),
         DoubleToString(ticks[i].volume_real,16),
         IntegerToString((long)ticks[i].flags));
   }
   FileFlush(handle);
   FileClose(handle);
   Print("QF native export (local terminal Files only): ",filename);
}
