# Replay de 15/01/2026 • Pressão WINFUT 20R

Executado em 17/12/2026 no Profit Pro, [R] WINFUT, Renko 20, 3×, conta Simulador. As quatro carteiras foram ativadas antes de 09:00. Um contrato por ordem e posição máxima de um. R1 meta diária R$70, A1 R$60; ambas com stop diário R$40 e sem corte às 09:30. No controle durante a fita, em torno de 10:47 de replay, as quatro estavam em Paused/Risk e a coluna posição aparecia sem posição. A1 com filtro exibiu campo de ordens abertas sem valor; contagem de pendências não foi conferida individualmente nas demais. A fita não foi parada nem trocada na conferência.

| Carteira | Operações | Bruto | Custos painel | Líquido painel | Líquido a R$0,51 ida e volta |
|---|---:|---:|---:|---:|---:|
| R1 original (QFR1Meta70Stop40) | 2 | +R$73,00 | R$2,00 | +R$71,00 | +R$71,98 |
| R1 com filtro pós-saída (qfr1possaida) | 2 | +R$73,00 | R$2,00 | +R$71,00 | +R$71,98 |
| A1 original (QFA1Meta60Stop40) | 2 | −R$40,00 | R$2,00 | −R$42,00 | −R$41,02 |
| A1 com filtro pós-saída (qfa1possaida) | 2 | −R$40,00 | R$2,00 | −R$42,00 | −R$41,02 |

O líquido recalculado substitui o custo do painel, não soma as duas taxas. Cada linha abaixo ocorreu em ambas as versões da respectiva estratégia. A tela truncava o horário de abertura; não se inferiram segundos de entrada. Os fechamentos abaixo têm precisão de minuto na tela.

| Estratégia | Lado | Entrada (pts) | Saída (pts) | Fechamento | Bruto |
|---|---|---:|---:|---|---:|
| R1 | Compra | 166.890 | 167.190 | 09:06 | +R$60 |
| R1 | Compra | 167.295 | 167.360 | 09:07 | +R$13 |
| A1 | Compra | 166.970 | 166.870 | 09:05 | −R$20 |
| A1 | Compra | 167.295 | 167.195 | 09:11 | −R$20 |

Alertas do Profit: meta atingida nas duas R1 e limite de perda atingido nas duas A1. A marca do stop é um gatilho, não um teto garantido; agregados observados acima. O filtro pós-saída não alterou quantidade, preços nem resultado nesta amostra. A duração da segunda perda A1 diferiu por 1 segundo na tela (3min27s original vs 3min26s variante). Drawdown apenas de operações fechadas no painel, desde equity inicial zero: R1 R$0, A1 R$42; pior perda intraposição não medida. Um pregão não comprova vantagem ou lucratividade continuada. Sem ordens reais, alteração de main ou promoção.
