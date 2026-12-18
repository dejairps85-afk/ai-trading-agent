# Profit | R1 WINFUT 20R — validação das duas finalistas em 10 pregões

**Resultado:** 150/55 liderou este bloco: +R$496,73 líquidos em 77 operações; 100/55 fez +R$372,35 em 115. Diferença de +R$124,38 para a 150/55, com 38 operações a menos. Ambas tiveram resultado positivo no Simulador.

## Protocolo

20/02 a 05/03/2026, 10 pregões. Profit Simulador, WINFUT contínuo, Renko 20 nativo, replay a 3×, um contrato por carteira, 09h–17h no relógio da fita. Carteiras independentes na mesma fita, filtro 55, alvo de 100 pontos (OCO 003) ou 150 pontos (OCO 004), stop de 100 pontos; limite diário +R$70/−R$40 em cada carteira. Líquidos do painel já incluem R$0,51 por operação fechada; não deduzir novamente. Aviso de meta/stop e saldo líquido final são medidas distintas e podem divergir.

| Pregão | 100/55 líquido | Ops | 150/55 líquido | Ops | Pausa 100/55 / 150/55 |
|---|---:|---:|---:|---:|---|
| [20/02](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-02-20.md) | −R$41,02 | 2 | −R$41,02 | 2 | Stop / Stop |
| [23/02](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-02-23.md) | −R$42,02 | 2 | −R$42,02 | 2 | Stop / Stop |
| [24/02](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-02-24.md) | +R$67,27 | 23 | +R$75,45 | 5 | Meta / Meta |
| [25/02](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-02-25.md) | +R$68,82 | 18 | +R$69,35 | 15 | Meta / Meta |
| [26/02](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-02-26.md) | +R$73,88 | 12 | +R$77,45 | 5 | Meta / Meta |
| [27/02](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-02-27.md) | +R$70,82 | 18 | +R$70,35 | 15 | Meta / Meta |
| [02/03](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-03-02.md) | −R$46,12 | 12 | +R$65,47 | 3 | Stop / Meta |
| [03/03](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-03-03.md) | +R$72,86 | 14 | +R$75,90 | 10 | Meta / Meta |
| [04/03](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-03-04.md) | +R$71,94 | 6 | +R$73,45 | 5 | Meta / Meta |
| [05/03](https://github.com/dejairps85-afk/ai-trading-agent/blob/97db2b77c893da0ca9d72f92b1ae8f0575f841c5/profit/youtube/VALIDACAO_R1_2_FINALISTAS_2026-03-05.md) | +R$75,92 | 8 | +R$72,35 | 15 | Meta / Meta |

| Métrica | 100/55 | 150/55 |
|---|---:|---:|
| Resultado bruto reconstituído | +R$431,00 | +R$536,00 |
| Custo já incluído | R$58,65 | R$39,27 |
| Resultado líquido | **+R$372,35** | **+R$496,73** |
| Operações fechadas | 115 | 77 |
| Dias positivos / negativos | 7 / 3 | 8 / 2 |
| Pausas por meta / stop | 7 / 3 | 8 / 2 |
| Líquido médio por operação | +R$3,24 | +R$6,45 |
| Melhor pregão | +R$75,92 (05/03) | +R$77,45 (26/02) |
| Pior pregão | −R$46,12 (02/03) | −R$42,02 (23/02) |
| Maior queda do saldo acumulado ao fim dos pregões | R$83,04 | R$83,04 |
| Sensibilidade hipotética: 1 tick adverso extra na entrada e 1 na saída | +R$142,35 | +R$342,73 |

Queda acumulada calculada a partir de saldo inicial zero e fechamentos diários. Não é drawdown intradiário. A sensibilidade aplica R$2 por operação aos mesmos preenchimentos simulados: não é custo observado e não recalcula ordens, stop ou metas. Sem extrato completo por negócio, não estimamos taxa de acerto ou fator de lucro por operação.

## Comparação com os 20 pregões usados para seleção

| Carteira | Seleção (20): líquido / operações | Validação adicional (10): líquido / operações |
|---|---:|---:|
| 100/55 | +R$947,03 / 147 | +R$372,35 / 115 |
| 150/55 | +R$976,49 / 101 | +R$496,73 / 77 |

Os blocos são mantidos separados: os primeiros 20 pregões escolheram as finalistas; os 10 seguintes avaliaram as configurações congeladas. Não somar carteiras como se fossem uma estratégia única. A 150/55 é a candidata prioritária para validação prospectiva **no simulador**, por ter mantido o melhor líquido com menos entradas em ambos os blocos; os replays não comprovam execução ou rentabilidade em conta real.

Em 05/03, as duas carteiras ficaram zeradas e sem ordens abertas. Encerrei a décima fita, sem iniciar outra. VM e MT5 preservados.
