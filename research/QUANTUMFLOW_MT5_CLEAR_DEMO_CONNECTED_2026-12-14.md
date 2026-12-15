# QuantumFlow × MT5: primeira conexão e teste Clear Demo

**Status:** conexão e catálogo confirmados no Azure; execução de ordem ainda não testada. Teste da noite de 14/12/2026 em Rondônia, com início do diagnóstico às 02:35:58 UTC de 15/12.

## Ambiente e segurança

- `QuantumFlow-01`, instalação oficial [Clear Demo](QUANTUMFLOW_MT5_CLEAR_DEMO_INSTALL_2026-12-14.md), terminal build 6411, Python MetaTrader5 5.0.6231.
- A instalação oficial aceitou a senha inicial e exigiu nova senha. A troca foi concluída e o acesso rápido foi marcado e confirmado no próprio terminal para a Clear Demo. Não houve teste de persistência por reinício. Nenhuma credencial publicada.
- A integração Python confirmou IPC, terminal conectado, servidor `ClearInvestimentos-DEMO` e modo de conta `ACCOUNT_TRADE_MODE_DEMO`. Algo Trading estava **desligado**, conta autorizava negociação, restrição explícita da API externa estava desativada. Zero posições, zero ordens pendentes e zero ordens enviadas no teste.
- Só o terminal Clear ficou ativo. O executável genérico foi desativado de forma reversível, com sua pasta de dados e o ambiente Python preservados. Profit, motor original e `main` não foram alterados.

## Dados verificados

Janela histórica de 09:20–09:25 de Brasília em 14/12 (`12:20–12:25 UTC`). Todos os quatro vencimentos apareceram no catálogo de 41.481 símbolos da conta. A amostra mede o retorno da Clear, sem auditoria de completude ou reconciliação negócio a negócio com B3/Profit.

| Símbolo exato | Updates (COPY_TICKS_ALL) | Negócios (COPY_TICKS_TRADE) | BUY / SELL / sem flag exclusiva | Registros extras no mesmo ms | Inversões de timestamp |
|---|---:|---:|---|---:|---:|
| WINZ26 | 16.067 | 15.308 | 7.095 / 7.868 / 345 | 1.625 | 0 |
| WDOF27 | 1.073 | 960 | 572 / 388 / 0 | 42 | 0 |
| INDZ26 | 827 | 44 | 17 / 20 / 7 | 4 | 0 |
| DOLF27 | 150 | 29 | 14 / 11 / 4 | 2 | 0 |

Todos os negócios retornaram `volume_real` positivo e inteiro. Isto não prova equivalência de unidades nem que as flags tenham a mesma semântica dos rótulos do Profit. Taxas no intervalo ocupado pelos registros: 51,029 / 3,208 / 0,1779 / 0,1041 negócios por segundo, respectivamente. Colisões de timestamp não foram tratadas como duplicatas ou ordem temporal conhecida.

O terminal anunciou profundidade 32 e aceitou assinatura do book para os quatro ativos, mas **nenhum snapshot não vazio** apareceu em 60 leituras por ativo fora do pregão. Só um último tick distinto por ativo apareceu durante a coleta. Os p95 da chamada local Python–terminal foram 0,034 / 0,022 / 0,021 / 0,020 ms; não são latência da B3 nem do feed. Não se mediu book ao vivo, latência da origem ou fluxo incremental.

## Validação de ordens e motor

- `order_check` com volume mínimo, no servidor demo: WINZ26 e WDOF27 retornaram **retcode 0 / Done**. Isso é aceitação da validação, não envio, aceite de execução, fill ou P&L. Nenhuma chamada de envio foi feita e Algo Trading continuou desligado.
- A versão auditada de [qf_mt5_probe.py](../scripts/qf_mt5_probe.py) veio do commit `57cf78d39b109b63288a272ed41b34c398867260`, blob `07a4406da6e9f247f86e47d4bb21cb15843bc3e5`. O resultado agregado foi salvo no servidor, sem identificadores pessoais ou ticks brutos no GitHub. A leitura pelo SDK é real; a paridade de sinais com o motor congelado e a equivalência das entradas de tape reading ainda **não** estão comprovadas. Os nove testes sintéticos anteriores permanecem evidência separada.
- Próximo teste: medir book durante o pregão; reconciliar ticks, volume, flags, relógio e contratos com referência; só então testar o adaptador com dados autorizados. Separar qualquer teste de envio e execução, exclusivamente em demo.
