# QuantumFlow MT5 — leitura retrospectiva dos cortes 50–53%

18/12/2026, 11:19–11:49 BRT, WDOF27/DOLF27 Clear Demo. Uma única janela, mesmos modelos, mesma fita e mesmos registros; leitura somente do diário shadow já encerrado. Não é uma nova coleta prospectiva, teste de estratégia lucrativa, nem autorização de ordens. Nenhum ajuste no produtor, executor ou limiar operacional.

| Modelo | Previsões | ≥50% | ≥51% | ≥52% | ≥53% |
|---|---:|---:|---:|---:|---:|
| Pareado original | 104 | 28 / **2** | 13 / **2** | 2 / **0** | 0 / **0** |
| Pareado estendido | 104 | 13 / **2** | 4 / **0** | 0 / **0** | 0 / **0** |
| Mini original | 150 | 19 / **3** | 6 / **0** | 4 / **0** | 1 / **0** |
| Mini estendido | 150 | 8 / **3** | 0 / **0** | 0 / **0** | 0 / **0** |
| Observável (sem lado) | 188 | 25 / **0** | 16 / **0** | 9 / **0** | 4 / **0** |

Cada célula é **previsões acima ou iguais ao corte / previsões com lado ±1 e confirmação de persistência marcada elegível pelo produtor**. O cruzamento usa o número sequencial da previsão e da confirmação. Cortes são cumulativos, não somar colunas. Este critério **não** valida autorização do braço, conta/posição, frescor no executor ou execução. O modelo observável não oferece lado. O mini original acima de 53% foi persistido 3,559 s depois do início do alvo. Nenhuma ordem foi enviada pelo produtor, nenhum estado de ordem/posição foi criado no ledger consultado naquela rodada, e não há desfechos no diário: acerto, PnL, custos, PF e drawdown são **não medidos**, não zero.

Base: 696 previsões, 244 abstenções, 940 confirmações. SHA-256 do diário analisado: `58daab6ee2f5f77c175fd9e15b064d33668cfd69f6b4b02286c4732a6c540500`. O [diagnóstico da rodada](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7844004268) e a [decomposição preliminar](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7844014949) têm os limites da coleta.

O pareado original teve as mesmas duas ocorrências com lado e persistência elegível a 50% e a 51%; nenhuma a 52% ou 53%. Isso não é evidência para reduzir o corte. Próximo teste: produtor numa cópia rastreável com a correção causal, atraso separado por etapa, quatro contadores paralelos sem envio, janelas novas em dias distintos e desfechos definidos antes de ver resultados. Não entregar o diário antigo ao executor.
