# Perfil de dados MT5 — `qf-mt5-data-profile-v1` (Chat 7738729120)

Branch MT5 separada; Profit congelado em `QF_PROFIT_CHECKPOINT.md`.
Implementação: `scripts/qf_mt5_data_profile.py` (somente leitura).

## Critérios documentados
- **Flags brutas preservadas**: `known=raw&0x7E`, `unknown=raw&~0x7E`.
  Bit `0x400` (Clear Demo) é **desconhecido**: contado em qualidade/
  histograma, nunca removido/mascarado silenciosamente.
- **BUY+SELL simultâneo = ambíguo**: sem lado atribuído, fora dos bins
  com lado, contado à parte. Negócio sem BUY/SELL idem.
- **Cotações não são negócios**: BID/ASK sem LAST/VOLUME fora dos bins.
- **Negócio**: bit LAST ou VOLUME, `last>0`, quantidade `volume_real>0`
  (divergência `volume`×`volume_real` contada).
- **Relógio por evidência declarada**: segundo de sessão =
  `(epoch_bruto + shift_declarado) % 86400`; shift é parâmetro
  obrigatório com rótulo de hipótese. Nenhum deslocamento assumido;
  melhor hipótese comparativa não valida relógio nem agressor.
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
#            shift_seconds=<declarado>, hypothesis="<rotulo>")
# compare_feature_level(mt5_mini_bins, mt5_full_bins,
#                       profit_mini_bins_scan, profit_full_bins_scan)
```
Publicar por sessão/ativo/hipótese: qualidade, distribuições,
viés/MAE/sinal/candidatos e hashes das entradas. Sem fit sem
autorização específica confirmada, sem ordem real, `main` intacta.
