# First authorized ProfitDLL probe — local Windows only

The synthetic Win64 ABI fixture passed all three tests in run 48792072058. That fixture is not vendor software and cannot establish the vendor ABI, license or market-data availability.

Prerequisites: Windows x64, Python x64 with tzdata, legitimate DLL Feed entitlement, locally installed original ProfitDLL.dll, the exact matching SDK manual, and a human review of the native function/callback signatures, trade types, state codes, feed number, time convention and completion semantics. Confirm all dependencies locally. Do not copy credentials to chat, GitHub or command-line arguments. Do not use the synthetic library for actual market collection.

Example (replace the path, actual independently verified hash, symbol and date; do not use frozen holdout dates):

```powershell
Get-FileHash -Algorithm SHA256 'C:\Nelogica\ProfitDLL.dll'
python -m futures_lab.profitdll_local_probe --dll 'C:\Nelogica\ProfitDLL.dll' --sha256 YOUR_REVIEWED_SHA256 --abi-reviewed --symbol INDZ26 --session-date 2026-12-03
```

The example date is an already inspected development session, not independent validation. The CLI requires a completed past weekday, explicit reviewed hash, and interactive terminal; prompts for activation key, user and password without echo. It supervises one child process with a hard timeout, kills a stalled worker, accepts output only after clean child exit and returns only aggregate trade-type counts. It does not export raw trades, submit orders, verify source completeness or update models. No real vendor connection has yet been executed. Native code can have its own side effects; use an authorized isolated local environment, not shared CI, and review vendor logging and credentials handling. A failed or incomplete probe must not be considered a training session.
