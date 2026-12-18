# QuantumFlow MT5 — decomposição da espera pareada, 18/12/2026

Análise **retrospectiva e somente leitura** da janela Clear Demo 11:19–11:49 BRT. Não altera coletor, modelo, horizonte, corte de 53% ou executor. Não houve envio. Foram comparadas 102 previsões `paired_original` cujo corte de features é posterior ao começo da coleta, excluindo a recuperação inicial. Para cada corte, em cada símbolo, buscamos a primeira resposta registrada do SDK que continha um tick de negócio com horário corrigido maior ou igual ao corte (+3h, hipótese da sessão). Subtraímos do horário real de recebimento o corte de features. Depois medimos o tempo entre a chegada do mais tardio dos dois e o fim da inferência. Percentil 95 empírico por ordem, sem interpolação.

| Trecho observado | n | Mediana | p95 |
|---|---:|---:|---:|
| Corte → primeira resposta com negócio WDO no/apos corte | 102 | 0,538 s | 3,028 s |
| Corte → primeira resposta com negócio DOL no/apos corte | 102 | 4,422 s | 18,909 s |
| Corte → ambas as respostas disponíveis | 102 | 4,422 s | 18,909 s |
| Ambas disponíveis → fim da inferência | 102 | 0,074 s | 0,129 s |

A espera maior ocorreu **antes dos cálculos**, do lado do DOL. A primeira resposta com negócio depois do corte não é garantia de completude; o tempo inclui tanto a espera por ocorrer um negócio quanto o transporte e a consulta do SDK, que ainda não foram isolados. Não promove feed alternativo nem autoriza usar relógio, cotação ou retorno parcial como prova. A [referência de CopyTicksRange](https://www.mql5.com/pt/docs/series/copyticksrange) documenta a possibilidade de retorno parcial quando a sincronização expira; [a API Python](https://www.mql5.com/pt/docs/python_metatrader5/mt5copyticksrange_py) não expõe um certificado de cobertura na estrutura retornada.

**Handoff da integração:** o coletor em uso na janela seguinte chama diretamente `Mt5ShadowRunner` e não importa `qf_feed_supervisor` ou `qf_dol_watermark`. Os 23 testes do supervisor/coverage e 25 do executor/dispatch passaram, mas em cópia offline. Na comparação por blob normalizado, o executor local coincide com `dad0150`; o supervisor local diverge. O commit `dad0150` corrige o tratamento de cobertura incompleta, mas não conecta o produtor. Para conectar, manter evidência separada por símbolo (recepção, cobertura comprovada, horário do último negócio) e falha fechada com prova ausente. Validar o teste ponta a ponta sem ordens antes de autorizar executor único na Clear Demo. Se não houver sinal pareado causal ≥53%, reportar a prontidão separadamente de zero ordens.
