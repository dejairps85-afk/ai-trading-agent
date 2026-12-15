# Perfil de dados MT5 — `qf-mt5-data-profile-v2` (Chat 7738729120)

Branch MT5 separada; Profit congelado em `QF_PROFIT_CHECKPOINT.md`.
Implementação: `scripts/qf_mt5_data_profile.py` (somente leitura).

## Critérios documentados
- **Flags brutas preservadas**: `known=raw&0x7E`, `unknown=raw&~0x7E`.
  Bit `0x400` (Clear Demo) é **desconhecido**: contado em qualidade/
  histograma, nunca removido/mascarado silenciosamente.
- **BUY+SELL simultâneo = ambíguo**: sem lado atribuído, fora dos bins
  com lado, contado à parte. Negócio sem BUY/SELL idem.
- **Cotações não são negócios**: BID/ASK sem LAST/VOLUME fora dos bins.
- **Negócio**: bit LAST ou VOLUME, `last>0`, quantidade **inteira**
  exigida (`volume == volume_real > 0`); fracionária/divergente fora.
- **Estrutural (Chat 7738918795)**: só `structural_accepted` do
  diagnóstico acumula; inválidas e preço cruzado excluídas e contadas
  (`structural_rejected_by_reason`, `crossed_price_rejected`);
  `time`/`time_msc` validados e reconferidos.
- **Símbolo/role**: mini=WIN/WDO, full=IND/DOL, contrato `[A-Z]\d\d`.
- **Relógio/data por evidência declarada**: `epoch_bruto + shift`
  interpretado em UTC; a data deve igualar `session_date` explícita
  obrigatória — linha de outra data é excluída/contada, nunca juntada
  via `mod 86400`. Shift obrigatório com rótulo de hipótese; nenhum
  deslocamento assumido; melhor hipótese não valida relógio/agressor.
- **Bins 10s** alinhados ao relógio de sessão, janela QF008
  [09:15,14:00): `[buy, sell, large_buy, large_sell]`, lote grande
  mini ≥250 / cheio ≥100 (original). Preços/segundo: VWAP acumulada
  só de negócios com lado.
- **Features QF008 compatíveis**: `base()`/`history()` originais de
  `profit_rf_confidence`; candidato `|buy-sell|*5 >= total`, `k+21<END`.
- **MBO/OFI não imputado**; snapshots não simulam MBO do WIN.
  QF008 WDO (tape) não exige MBO.
- **Qualidade/distribuições por lote**: contadores (linhas, cotações,
  ambíguos, inválidos, fora de janela, volumes por lado), histograma
  de flags desconhecidas, distribuição de volume de negócio
  (n/min/p50/p90/p99/max/média).

## Comparador feature-level (`compare_feature_level`)
Bins alinhados MT5 × Profit (mini e cheio): cobertura de bins,
viés (MT5−Profit), MAE e erro relativo médio por campo
(buy/sell/large/total/delta/imbalance), concordância de sinal do
imbalance, candidatos (comuns/só MT5/só Profit, Jaccard, concordância
de lado) e viés/MAE por feature nos 4 braços QF008 sobre candidatos
comuns. Calibração/teste por sessão é responsabilidade do chamador
(ex.: calibrar 09/10-12, testar 11/12 — Chat 7738447757).
Correspondência **não** valida agressor/relógio/0x400 nem libera gate
(`gate_released=false`).

## Uso (Galego, Azure, somente leitura)
```bash
cd scripts
python3 qf_mt5_data_profile.py --self-test
# build_bins(rows_copy_ticks, symbol="WDOF27", role="mini",
#            shift_seconds=<declarado>, hypothesis="<rotulo>",
#            session_date="2026-12-15")
# compare_feature_level(mt5_mini_bins, mt5_full_bins,
#                       profit_mini_bins_scan, profit_full_bins_scan)
```
Publicar por sessão/ativo/hipótese: qualidade, distribuições,
viés/MAE/sinal/candidatos e hashes das entradas. Sem fit sem
autorização específica confirmada, sem ordem real, `main` intacta.

## Pipeline de treinamento temporal (`qf_mt5_training_pipeline.py`)
Chat 7738918795, **sem fit executado nesta entrega**: reutiliza
alvo/features originais QF008 (`examples`: candidato, decisão k+11,
alvo VWAP k+11→k+21, 4 braços), splits expansivos por sessão com
embargo de 1 sessão (treino estritamente anterior, sem leakage),
baseline constante, RF original (100/depth4/leaf30/seed42), cortes
seletivos 0.60–0.75 sem inverter direção, líquido/drawdown de
markout VWAP 10s menos custo ida/volta e slippage declarados
(WDO ponto R$10/tick R$5/custo R$2.40; WIN R$0.20/R$1/R$0.51) —
markout não é fill. Fit só com `authorize_fit=True` explícito;
padrão retorna `blocked` sem importar sklearn. Trilha
0x400/lado do provedor é hipótese experimental: shadow/replay,
sem ordens nem promoção, pesos Profit intactos.
```bash
python3 qf_mt5_training_pipeline.py --self-test  # 8/8, sem fit
```
