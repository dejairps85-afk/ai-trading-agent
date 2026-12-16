# Lições do Galego — experimentos no Profit (16/12/2026)

Complemento ao [playbook do Céu](PLAYBOOK_ROBOS_PROFIT_YOUTUBE.md). Pesquisa separada de Y1–Y3, da V63 e do motor do QuantumFlow. Só simulação histórica. Os resultados abaixo não validam lucro futuro.

## Referências e hipóteses

- [Clube do Robô Trader](https://www.youtube.com/@clubedorobo): [Stop ATR e otimização](https://www.youtube.com/watch?v=zmS9drqxMUw) como ideia para testar gestão por volatilidade **sem trocar a entrada**. Congelar os parâmetros antes do período de validação.
- [Trade e Ações — Edgard Matos](https://www.youtube.com/@tradeeacoes): [Setup Trap](https://www.youtube.com/watch?v=NnV_UzEQqjw) inspira formalizar a rejeição de um rompimento; [volatilidade por horário](https://www.youtube.com/watch?v=1eZppqyij-4) inspira separar abertura, meio e tarde, com a mesma regra e a mesma tarifa.
- [Scalper de 15 segundos](https://youtu.be/FQBdgIHDTn8): os prints enviados mostram Replay [R] WINQ26, Simulador, 15 s, 1 contrato/máximo 1. A regra observada usa a direção do candle quando não há posição, alvo 30 pontos, gatilho de stop 100 pontos, folga de stop-limit 100 pontos. Não confundir com o scalper de pressão, nem atribuir ao vídeo uma taxa observada em nosso ensaio.

## Evidência confirmada no Profit Pro 5.0.4.45

**Scalper direcional** `SCALPEREDGARD15S`, compilação confirmada. WINFUT contínuo; OHLC; 1 contrato/máximo 1; painel com slippage de 1 tick, execução nos limites ligada, tarifa R$ 0. A coluna ajustada desconta R$ 1 por operação completa, uma única vez, sem reaplicar slippage.

| Gráfico | Janela avaliada em 2026 | Operações | Acerto | Fator de lucro antes da tarifa | Antes da tarifa | Com R$ 1 ida e volta |
|---|---|---:|---:|---:|---:|---:|
| 15 s | 10–15/12 | 2.346 | 74,85% | 0,86 | −R$ 1.746,00 | −R$ 4.092,00 |
| Renko 4R | 14–15/12 | 769 | 75,81% | 1,07 | +R$ 251,60 | −R$ 517,40 |
| Renko 5R | 14–15/12 | 1.374 | 77,80% | 1,10 | +R$ 626,60 | −R$ 747,40 |
| 1 min | 14–15/12 | 634 | 74,76% | 0,85 | −R$ 487,00 | −R$ 1.121,00 |

A comparação pareada é só 4R, 5R e 1 min, na janela de 14–15/12. O Profit limitou o início observável do 4R a 14/12 e o de 15 s a 10/12. Não é teste em Replay WINQ26. O 5R teve o melhor resultado bruto, mas operou mais e perdeu mais após tarifa que o 4R. Acerto não substitui expectativa líquida: com +30/−100 exatos, o empate antes de custos exige 100/130 = 76,92%; essa conta não modela gaps, parciais ou saídas a preços diferentes.

**Trap com stop fixo** `WINTRAPATR2`: cópia própria, WINFUT M5, 01–30/11, OHLC, 1 contrato, slippage de 1 tick, alvo 1,5× o stop. 57 operações, 36,84% de acerto, fator 0,84, −R$ 124 antes da tarifa, −R$ 181 com R$ 1/ida e volta. **ATR não foi validado**: o rótulo da instância ainda estava com ATR desativado. A sonda no gráfico M5 mostrou `GraphicInterval() = 1`, não 5; um gate `= 5` bloqueava a versão anterior. A versão testada verificou também a cadência real das barras anteriores. Não estender o valor observado para outros tipos de gráfico sem sonda.

## Critérios para repetir

1. Registrar estratégia/versão, modo, contrato, gráfico, janela efetivamente disponível e parâmetros **na instância rodando**, não só no seletor.
2. Separar sinal, ordem e execução simulada. Marcar gaps, ambiguidades quando alvo e stop aparecem na mesma barra e stop-limit sem preenchimento; o gatilho não é perda máxima garantida.
3. Reportar bruto, tarifa e líquido, quantidade, ganho/perda médios, fator de lucro, drawdown e resultado por sessão. Usar a janela comum ao comparar gráficos e uma janela posterior intocada para avaliar a regra.
4. [OHLC da Nelogica](https://ajuda.nelogica.com.br/hc/pt-br/articles/12742147789851-Backtest-OHLC) simula preços a partir das barras; não prova ordem real de negócios ou preenchimento. Não houve Replay ou promoção destes experimentos.
