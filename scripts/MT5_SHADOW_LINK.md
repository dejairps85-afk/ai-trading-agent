# Ligação coletor MT5 → ShadowPipeline QF008 (Chat 7735864327)

Somente leitura. Sem superfície de ordem, sem fit, sem fabricar insumos.
A ligação coleta o par mini/cheio, valida linha a linha, inventaria
entradas válidas × ausentes/não validadas, compara agressor/relógio com
referência Profit da mesma janela (quando fornecida) e registra
heartbeat/abstenções por estágio no `ShadowPipeline`.

## Comando para o Galego (Azure, terminal Clear Demo já logado)

```bash
cd scripts
python3 qf_mt5_shadow_link.py --self-test
python3 qf_mt5_shadow_link.py --collect \
  --mini WDOF27 --full DOLF27 \
  --from-epoch <epoch_inicio> --to-epoch <epoch_fim> \
  --query-clock-basis <base_declarada_da_janela_sem_correcao> \
  --session-date <AAAA-MM-DD> \
  --book-snapshots 1 \
  --output mt5-shadow-link-report.json
```

Publicar: comando, SHA do commit, contadores reais por ativo
(`counters_by_symbol`), `blockers`, `exact_reason_not_inferring`,
estágios/heartbeat em `shadow.stages` e abstenções em
`shadow.counters`. Não publicar ticks brutos nem credenciais.

## Entradas válidas × ausentes (estado conhecido)

Válidas quando coletadas: símbolos mini/cheio mesmo vencimento; campos
`time/time_msc/bid/ask/last/volume/volume_real/flags`; indicação
BUY/SELL do provedor; relógio de chegada monotônico/UTC da VM;
snapshots de book por preço (MBP).

Ausentes/não validadas até evidência externa pinada: agressor validado
contra Profit negócio a negócio; relógio `time_msc` reconciliado contra
Profit; completude da janela; bins 10s cheio/mini sincronizados;
candidato/features QF008; modelo WDO pinado; corte aprovado; gestão de
risco aprovada. Book MBO/OFI por ordem não é exigido pelo tape QF008
(exigido pelo forest WIN, trilha separada).

Sem evidência pinada de agressor+relógio+completude, o resultado
esperado é abstenção de janela com motivo exato (ex.:
`agressor_nao_validado_contra_profit`) e estágios
features/inferência/decisão/risco/execução `nao_executada` — isso é o
bloqueio a montante, não falta de oportunidade nem contagem zero.

## Comparação Profit e evidência

`--profit-reference-json`: agregados Profit da mesma janela por símbolo
(`trades`, `buy_volume`, `sell_volume`, `unknown_volume`, `first_msc`,
`last_msc`, com `source`/`sha256`/`window`). Compatibilidade de
agregados **não** valida agressor/relógio negócio a negócio.

`--evidence-json` + `--expected-evidence-sha256` (pin externo de quem
auditou): objetos `aggressor`/`clock`/`completeness` vinculados a
símbolos e janela; `clock.timestamp_basis` é `epoch_ms_utc` ou
`server_label_ms_as_sao_paulo_wall`. Só com os três válidos a ligação
constrói bins/candidatos/features originais; mesmo assim abstém sem
modelo pinado/corte aprovado. Formatos completos no docstring de
`qf_mt5_shadow_link.py`.
