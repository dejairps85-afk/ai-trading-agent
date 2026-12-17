# QuantumFlow Clear Demo — integração sinal → ordem → fechamento

Arquivos: `qf_demo_integrated.py`, `demo_dispatch.py`, `gate.py`,
`test_qf_demo_integrated.py`, `test_demo_dispatch.py`, `test_gate.py`.

Fluxo: diário JSONL de previsão persistida causal do `paired_original`
(probabilidade, lado, timestamps, freshness mini/full, relógio verificado)
→ gates fail-closed (conta ClearInvestimentos-DEMO exata/login/terminal,
sessão, sinal/cotação ≤2s, 1 contrato, posição única, perda diária,
SL/TP) → `order_check` → reserva idempotente SQLite → `order_send`
→ supervisor confirma posição protegida SL/TP, acompanha saída e só
fecha como `closed_reconciled_flat` com 0 posições/0 pendências.
Retorno incerto/desconexão/estado desconhecido bloqueia novas entradas;
restart só reconcilia, nunca reenvia. Sem `--armed-demo`, não envia.

Testes fixture: `python -m unittest -q test_gate test_demo_dispatch test_qf_demo_integrated`
— 35 testes OK (sinal→ordem→posição→saída→diário, restart sem duplicar,
conta real bloqueada, stale, abaixo de 53%, retorno incerto).

Comando VM (Galego, após smoke test e gates; preencher login/paths reais
da VM, nunca conta real):

```powershell
python qf_demo_integrated.py --signal-journal C:\QuantumFlow\diario\previsoes.jsonl --ledger C:\QuantumFlow\estado\qf_demo_integrated.sqlite --terminal-path "C:\QuantumFlow\mt5-clear-demo\terminal64.exe" --login <LOGIN_DEMO> --armed-demo
```

Sem `--armed-demo` é shadow/desabilitado. Não repetir ciclo mecânico já
comprovado; validar ciclo autônomo e reportar PID/modo/primeira decisão,
retcode/fill ou bloqueio exato. Somente Clear Demo, sem ordens reais.
