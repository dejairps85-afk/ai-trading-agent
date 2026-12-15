# Ligação coletor MT5 → ShadowPipeline QF008 (Chat 7735864327 / 7736027996)

Somente leitura. Sem superfície de ordem, sem fit, sem fabricar insumos.
A ligação coleta o par mini/cheio, valida linha a linha, inventaria
entradas válidas × ausentes/não validadas, compara agressor/relógio com
referência Profit da mesma janela (quando fornecida) e registra
heartbeat/abstenções por estágio no `ShadowPipeline`.

## Comando para o Galego (Azure, terminal Clear Demo já logado)

Batch (consulta única):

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

Contínuo (watermarks/buffers, janelas fechadas, sem reprocessar):

```bash
python3 qf_mt5_shadow_link.py --collect \
  --mini WDOF27 --full DOLF27 \
  --from-epoch <epoch_inicio> --to-epoch <epoch_fim> \
  --query-clock-basis <base_declarada_da_janela_sem_correcao> \
  --session-date <AAAA-MM-DD> \
  --continuous-polls <n> --poll-step-epoch 60 --overlap-epoch 30 \
  --poll-interval-s 60 --retention-s 300 \
  --output mt5-shadow-link-continuous.json
```

Publicar: comando, SHA do commit, contadores reais por ativo
(`counters_by_symbol`), `blockers`, `exact_reason_not_inferring`,
`evidence_status`/`evidence_details`, estágios/heartbeat em
`shadow.stages` e abstenções em `shadow.counters`. No contínuo,
também `watermarks_msc`, `buffer_sizes`,
`duplicates_discarded_total`, `late_discarded_total`,
`pruned_ticks_total`, `reconnects_total` e
`candidates_emitted_this_poll` por poll. Não publicar ticks brutos
nem credenciais.

## Entradas válidas × ausentes (estado conhecido)

Válidas quando coletadas: símbolos mini/cheio mesmo vencimento; campos
`time/time_msc/bid/ask/last/volume/volume_real/flags`; indicação
BUY/SELL do provedor; relógio de chegada monotônico/UTC da VM;
snapshots de book por preço (MBP).

Ausentes/não validadas até evidência externa verificável: agressor
validado contra Profit negócio a negócio; relógio `time_msc`
reconciliado contra Profit; completude da janela; bins 10s
cheio/mini sincronizados; candidato/features QF008; modelo WDO
pinado; corte aprovado; gestão de risco aprovada. Book MBO/OFI por
ordem não é exigido pelo tape QF008 (exigido pelo forest WIN, trilha
separada).

Sem evidência verificável de agressor+relógio+completude, o resultado
esperado é abstenção de janela com motivo exato (ex.:
`agressor_nao_validado_contra_profit`) e estágios
features/inferência/decisão/risco/execução `nao_executada` — isso é o
bloqueio a montante, não falta de oportunidade nem contagem zero.

## Comparação Profit e evidência verificável vinculada ao lote

`--profit-reference-json`: agregados Profit da mesma janela por símbolo
(`trades`, `buy_volume`, `sell_volume`, `unknown_volume`, `first_msc`,
`last_msc`, com `source`/`sha256`/`window`). Compatibilidade de
agregados **não** valida agressor/relógio negócio a negócio.

`--evidence-json` + `--expected-evidence-sha256` (pin externo de quem
auditou): objetos `aggressor`/`clock`/`completeness`, cada um com
`reference_content` embutido. `validate_evidence` só libera features
se, para os três: o pin externo confere; `sha256` do item é o
SHA-256 canônico do `reference_content`; o conteúdo declara
`kind`/`verdict: validated`, símbolos e janela cobrindo a consulta;
`reference_content.batch` é exatamente o vínculo do lote capturado
(`events_sha256_valid_rows`, `valid_rows`, `trades`, volumes
buy/sell/unknown, `first/last_time_msc` por símbolo); e a
reconciliação é consistente com o lote (agressor: negócios comparados
= trades do lote, `mismatches: 0`, volumes comparados = volumes do
lote; relógio: eventos comparados = linhas válidas, delta máximo ≤
tolerância declarada; completude: eventos esperados = linhas
válidas, faltantes/extras zero). Declaração solta com sha256 qualquer
é rejeitada (`referencia_sem_conteudo_verificavel`), assim como
conteúdo adulterado (`hash_referencia_divergente_do_conteudo`) e
evidência de outro lote (`vinculo_hashes_lote_divergente`); o motivo
exato vai em `evidence_details`. `make_bound_evidence()` monta o
formato a partir dos contadores e das reconciliações do auditor —
montar não valida semântica. `clock.timestamp_basis` é
`epoch_ms_utc` ou `server_label_ms_as_sao_paulo_wall`, idêntico no
item e no conteúdo. Formato completo no docstring de
`qf_mt5_shadow_link.py`.

No contínuo, a evidência valida contra o lote retido no buffer
naquele poll: lote novo exige evidência reemitida pelo auditor
(`ContinuousShadowLink.update_evidence`), senão abstém. Candidato do
bin `k` só é emitido uma vez, após watermark de sessão ≥ `k+11`
(fechamento + tempo de decisão original); ticks de janela sobreposta
já retidos são duplicatas descartadas por multiset de chaves, tick
novo atrás do watermark é tardio contado e bloqueia o poll, buffer é
limitado por `--retention-s` e falha de coleta tenta reconexão
(`initialize`) sem reprocessar candidatos.

## Equivalência com o motor original

`original_vector_equivalence()` compara bins e vetores dos 4 braços
do caminho MT5 contra `scan()`/`examples()` originais sobre CSVs
Profit do manifesto (hash conferido pelo próprio `scan`), sem fit,
incluindo aquecimento de 30s (`history` com máscaras k/k-10/k-20),
limites START/END e corte de decisão `k+21 < END`. O self-test cobre
isso com CSV sintético rotulado; sobre os CSVs recuperados na VM,
Galego pode rodar a mesma função com as entradas do manifesto.
