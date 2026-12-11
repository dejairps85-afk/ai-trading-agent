/* Synthetic Win64 ABI fixture. NOT Nelogica software or a real market feed.
 * Intentionally implements only the five read-only exports under test.
 * No network, credential persistence or order routing.
 */
#include <windows.h>
#include <wchar.h>
#include <stdint.h>
typedef struct {
    const wchar_t *ticker;
    const wchar_t *bolsa;
    int feed;
} AssetID;
typedef void (WINAPI *State)(int,int);
typedef void (WINAPI *Trade)(AssetID,const wchar_t *,unsigned int,double,double,int,int,int,int);
typedef void (WINAPI *Progress)(AssetID,int);
static State state_cb;
static Trade trade_cb;
static Progress progress_cb;
static int active;
__declspec(dllexport) int WINAPI DLLInitializeMarketLogin(
    const wchar_t *key,const wchar_t *user,const wchar_t *password,
    State state,void *a,void *b,void *c,void *d,void *e,void *f,void *g) {
    if(active || !state || !key || !user || !password ||
       wcscmp(key,L"synthetic") || wcscmp(user,L"synthetic") ||
       wcscmp(password,L"synthetic") || a || b || c || d || e || f || g) return -1;
    active=1; state_cb=state;trade_cb=0;progress_cb=0;
    state(0,0);state(2,4);state(3,0);
    return 0;
}
__declspec(dllexport) int WINAPI SetHistoryTradeCallback(Trade cb) {
    if(!active || !cb)return -1;
    trade_cb=cb;return 0;
}
__declspec(dllexport) int WINAPI SetSerieProgressCallback(Progress cb) {
    if(!active || !cb)return -1;
    progress_cb=cb;return 0;
}
__declspec(dllexport) int WINAPI GetHistoryTrades(
    const wchar_t *ticker,const wchar_t *exchange,const wchar_t *start,const wchar_t *end) {
    AssetID asset;
    int q;
    if(!active || !trade_cb || !progress_cb || !ticker || !exchange || !start || !end ||
       wcscmp(exchange,L"F") || wcscmp(start,L"11/12/2026 09:15:00") ||
       wcscmp(end,L"11/12/2026 16:30:00")) return -1;
    if(!wcscmp(ticker,L"INDZ26"))q=50;
    else if(!wcscmp(ticker,L"WINZ26"))q=250;
    else return -1;
    asset.ticker=ticker;asset.bolsa=exchange;asset.feed=0;
    trade_cb(asset,L"11/12/2026 09:15:01.000",1,100.0,100.0*q,q,1,2,2);
    progress_cb(asset,40);
    trade_cb(asset,L"11/12/2026 09:15:06.000",2,105.0,105.0,1,1,2,32);
    trade_cb(asset,L"11/12/2026 09:15:11.000",3,110.0,110.0,1,1,2,3);
    trade_cb(asset,L"11/12/2026 09:15:12.000",4,110.0,110.0,1,1,2,32);
    progress_cb(asset,100);
    return 0;
}
__declspec(dllexport) int WINAPI DLLFinalize(void) {
    if(!active)return -1;
    state_cb(2,0);
    active=0;state_cb=0;trade_cb=0;progress_cb=0;
    return 0;
}
