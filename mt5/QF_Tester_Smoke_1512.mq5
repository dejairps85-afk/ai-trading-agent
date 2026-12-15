#property strict
#include <Trade/Trade.mqh>
CTrade trade;
int steps=0;
datetime lastbar=0;
bool opened=false, closed=false;
int OnInit(){
 if(!MQLInfoInteger(MQL_TESTER)||_Symbol!="WINZ26") return INIT_FAILED;
 trade.SetExpertMagicNumber(15126411);
 trade.SetTypeFillingBySymbol(_Symbol);
 trade.SetDeviationInPoints(50);
 PrintFormat("QF_SMOKE_INIT tester=1 visual=%d",(int)MQLInfoInteger(MQL_VISUAL_MODE));
 return INIT_SUCCEEDED;
}
void OnTick(){
 if(!MQLInfoInteger(MQL_TESTER)||closed) return;
 datetime bar=iTime(_Symbol,PERIOD_M1,0);
 if(bar<=0||bar==lastbar) return;
 lastbar=bar; steps++;
 if(steps==2){
  double volume=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
  if(volume!=1.0||PositionSelect(_Symbol)) {Print("QF_SMOKE_BLOCKED");return;}
  bool sent=trade.Buy(1.0,_Symbol);
  uint rc=trade.ResultRetcode();
  opened=sent && rc==TRADE_RETCODE_DONE && PositionSelect(_Symbol);
  PrintFormat("QF_SMOKE_OPEN retcode=%u opened=%d",rc,(int)opened);
 }
 if(steps>=5 && opened && PositionSelect(_Symbol)){
  bool sent=trade.PositionClose(_Symbol);
  uint rc=trade.ResultRetcode(); closed=sent && rc==TRADE_RETCODE_DONE && !PositionSelect(_Symbol);
  PrintFormat("QF_SMOKE_CLOSE retcode=%u flat=%d",rc,(int)closed);
 }
}
void OnDeinit(const int reason){
 if(MQLInfoInteger(MQL_TESTER)) PrintFormat("QF_SMOKE_END bars=%d opened=%d flat_after_close=%d",steps,(int)opened,(int)closed);
}
