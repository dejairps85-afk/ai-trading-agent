# QuantumFlow Clear Demo — integração sinal → ordem → fechamento

Arquivos: `qf_demo_integrated.py`, `demo_dispatch.py`, `gate.py`,
`test_qf_demo_integrated.py`, `test_demo_dispatch.py`, `test_gate.py`.

Correções 7809558635/7809599322: fechamento explícito SQLite
(Windows WinError 32), `--terminal-executable` separado de
`--terminal-data-path` (`terminal_info.path`), leitor do diário
nativo hash-chain `header` prospectivo + `type=prediction` +
`type=prediction_persisted` (`ref_seq`/key/model, `eligible`,
`logged_before_outcome`), ordem causal
cutoff ≤ inferência ≤ persistência ≤ target_start, lado real
`candidate_side`, diagnóstico/não-prospectivo recusado, loop
contínuo com shutdown seguro (Ctrl+C), supervisor vinculado ao
ticket da posição e `closed_reconciled_flat` só com deal de saída
(`entry` 1/2/3, magic/símbolo/volume, `position_id`=ticket) no
histórico. Cutoff pareado é o timestamp provado dos inputs
mini+full; relógio verificado é asserção explícita do operador
(`--clock-verified`), nunca inferido. Duplicidade/restart nunca
reenvia; incerto/desconexão bloqueia novas entradas.

Testes fixture: `python -m unittest -q test_gate test_demo_dispatch test_qf_demo_integrated`
— 39 testes OK (diário nativo, diagnóstico recusado, loop múltiplos
eventos, restart/duplicidade, conta real, stale causal, abaixo de
53%, retorno incerto, flat sem deal de saída não reconcilia,
SQLite fechado/renomeável).

Comando VM (Galego, após smoke/gates; paths/login reais da VM):

```powershell
python qf_demo_integrated.py --signal-journal C:\QuantumFlow\diario\shadow.jsonl --ledger C:\QuantumFlow\estado\qf_demo_integrated.sqlite --terminal-executable "C:\QuantumFlow\mt5-clear-demo\terminal64.exe" --terminal-data-path "C:\QuantumFlow\mt5-clear-demo" --login <LOGIN_DEMO> --clock-verified --armed-demo
```

Sem `--armed-demo` é shadow. Não repetir ciclo mecânico; reportar
PID/modo/primeira decisão elegível, retcode/fill/proteção/deal de
saída/reconciliação ou bloqueio exato. Somente Clear Demo.
