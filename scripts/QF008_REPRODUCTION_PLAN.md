# QF-008 WDO — plano de reprodução exata (preparado, NÃO executado)

Chat 7734702099. Nenhum fit foi executado nesta preparação. A execução do
fit de reprodução exige autorização específica do Dejair, manifesto/lote
originais recuperados e hashes conferidos. Reprodução de treino não é
aprovação de estratégia: o QF008 WDO não demonstrou vantagem e os cortes
≥0,65 historicamente aceitam zero.

## Cobertura real do manifesto original

Derivada de `profit_rf_multiday.CALENDAR`/`contracts()` (blobs abaixo):

| Item | Valor |
|---|---|
| Datas fixas do manifesto | 22 (NOV 13 + DEC 9) |
| WDO pareado DOL+WDO | **22 datas** (2026-11-11..2026-12-11) = 44 arquivos |
| WIN pareado IND+WIN | 9 datas (só dezembro) = 18 arquivos |
| INDZ26 nas datas de novembro | 13 arquivos |
| Total de CSVs | **75** |
| Avaliações walk-forward WDO | 17 sessões (1ª 2026-11-18, treino 5 datas; última 2026-12-11, treino 21) |
| Avaliações walk-forward WIN | 4 sessões (2026-12-08..2026-12-11) |
| Contratos WDO | DOLZ26/WDOZ26 antes de 2026-11-30; DOLF27/WDOF27 a partir de 2026-11-30 |

Correção de contagem: "22 datas" é o total do manifesto **e** o número de
datas WDO pareadas; WIN não tem 22 datas. Os 75 arquivos não são 75 datas
nem 75 pares.

Blobs originais (SHA `ae82409e`, conferidos pelo Chat):
`profit_rf_pilot.py` `ce45ff4024771919d525f15ccb06ac04a2690093`;
`profit_rf_multiday.py` `afd8721d35e6812520ec31f41419d406e1f4a350`;
`profit_rf_confidence.py` `05b11179849bfbc58647f47ab35745acdb915dc9`.

## Pré-registro (fixado antes de observar qualquer resultado novo)

- Walk-forward expansivo original: treino só com datas anteriores à
  avaliação, mínimo de 5 sessões, sem treino no mesmo dia.
- Braços: `mini_original` (4), `paired_original` (7), `mini_extended`
  (14), `paired_extended` (27) — nomes/ordem em
  `qf008_reproduction_prep.ARM_FEATURES`, idênticos à construção de
  `profit_rf_confidence.examples()`.
- Hiperparâmetros originais exatos: RF 100 árvores, `max_depth=4`,
  `min_samples_leaf=30`, `random_state=42`, `n_jobs=2` (demais defaults
  registrados via `get_params()` na exportação).
- Cortes seletivos 0,60/0,65/0,70/0,75 reportados **todos**; nenhum limiar
  selecionado retrospectivamente; `cut_selected=None` — sem corte
  aprovado, a decisão é ABSTAIN.
- Nenhum braço selecionado para operação.
- Tolerâncias: métricas por sessão 1e-9; agregado accuracy 1e-4 / Brier
  1e-6 (arredondamento do histórico reportado); paridade
  `predict_proba` 1e-12.
- Modelo exportável (etapa separada, autorização separada): treino até o
  corte 2026-12-11 (22 dias WDO) somente após walk-forward conferido;
  validação temporal apenas em pregões posteriores ao corte.

## Comparação de métricas

- Por sessão: `compare_session_metrics(reproduced_daily,
  historical_daily)` compara status, `training_dates`, accuracy/Brier/
  log-loss e aceitos/acertos por corte, por sessão e braço. **Bloqueado**:
  as métricas diárias históricas do QF008 não foram localizadas; não
  inventar referência.
- Agregado: referência reportada na issue #3 (7734673996) — constante
  acc 53,89% Brier 0,2485896; mini_original 53,65% 0,2491891;
  paired_original 53,74% 0,2489841; mini_extended 53,93% 0,2487795;
  paired_extended 53,91% 0,2487311; seletivo WDO ≥0,65 zero aceitos,
  0,60 só mini_original 1 aceito/0 acerto. O método de agregação
  histórico não foi declarado, logo a comparação agregada é diagnóstica,
  não conclusiva (`conclusive=False` no código).

## Exportação durável e paridade

Schema próprio `qf008-rf-classifier-v1` (não reusar o schema QF016B de
regressor): braço, nomes das features na ordem, classes [0,1],
hiperparâmetros completos, sessões de treino, SHA do manifesto de dados,
blobs de código, versão sklearn, árvores (feature/threshold/filhos/
contagens de classe por folha), `cut_selected=None`,
`probability_calibrated=False`, `promotion_approved=False`,
`order_permission=False`, SHA-256 canônico do manifesto.
`load_classifier_manifest` exige pin externo igual ao SHA e rejeita
fixture sem `allow_fixture=True`, feature divergente, classe inválida e
manifesto "promovido". `predict_proba` replica a semântica sklearn
(feature em float32 vs threshold float64; folha normaliza contagens;
floresta = média das árvores) — probabilidade **não calibrada**.
`export_forest` só lê um estimador já treinado; nunca treina.

## Integração gestão/decisão/ledger (fixtures sintéticas)

`run_fixture_integration()`: manifesto fixture com árvores construídas à
mão (sem fit) → `predict_proba` (0,625 calculado à mão) → `decide`
(corte fixture rotulado 0,60; sem corte aprovado = ABSTAIN; abaixo do
corte abstém, nunca inverte) → `TradePlan` WDO → `PaperGate`
evaluate/consume → saída automática fixture (stop/alvo/tempo) →
`close_position` → ledger de experiência com cadeia de hashes
(decision, hash de features, SHA do modelo, probabilidade, gate,
fingerprint, fills, PnL). Parâmetros de gestão da fixture (stop 10
ticks, alvo 20, hold 5, custo R$2,40, slippage 1 tick/perna) **não são
do QF008 original**, que não tem stop/alvo/saída — são só teste de
integração, não estratégia aprovada.

## Comandos (somente após autorização específica)

```bash
cd scripts
python3 qf008_reproduction_prep.py            # self-test, sem fit
python3 qf008_reproduction_prep.py --plan     # plano/bloqueios em JSON
python3 qf008_reproduction_prep.py --validate-manifest <manifesto.json> --check-files
python3 profit_rf_confidence.py <manifesto.json> > qf008-reproduction.json
```

Ambiente a confirmar na VM antes do fit: Python 3.13.17 e
scikit-learn 1.8.0 (pin do CI original) reportados; o ambiente desta
preparação não tem sklearn e nenhum fit local foi feito.

## Bloqueios objetivos

1. Autorização específica do Dejair para o fit de reprodução: pendente.
2. `manifesto_QF007.json` não encontrado na VM e pasta canônica de CSVs
   ausente (Galego 7734858050): recuperar lote original + manifesto/pins
   sem substituir dados.
3. Métricas diárias históricas não localizadas; método de agregação do
   histórico não declarado.
4. Nenhum corte/braço aprovado; gestão stop/alvo inexistente no original.
5. MT5 sem agressor Buyer/Seller validado nem sincronização cheio/mini:
   inferência live permanece ABSTAIN.

Sem ordens reais, sem alteração da main, sem promoção.
