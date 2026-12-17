# Latência pareada — amostra de 17/12/2026

Análise somente leitura da rodada 3c013cd documentada em [7810868475](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7810868475). O emissor não foi habilitado. Foram cruzados os heartbeats, os lotes registrados pelo SDK e os carimbos de inferência e persistência. Comparação relativa ao início do alvo pré-definido; negativo significa antes do alvo. Os três primeiros bins vieram do lote inicial e são apresentados separadamente como aquecimento, sem inferir desempenho ao vivo a partir deles.

| Bin (BRT) | WDO: lote que cruzou o cutoff (s) | DOL: lote que cruzou o cutoff (s) | Timestamp mais recente observado no lote DOL (s) | Após as duas pernas, até fim da inferência (ms) | Fim da inferência até primeira persistência (ms) |
|---|---:|---:|---:|---:|---:|
| 12:23:10 | −0,649 | +6,140 | +5,907 | 54,5 | 3,1 |
| 12:23:40 | +0,058 | +6,032 | +5,694 | 61,3 | 3,1 |
| 12:23:50 | −0,478 | +4,711 | +4,306 | 57,1 | 3,1 |
| 12:24:00 | −0,550 | +4,180 | +3,959 | 59,7 | 3,0 |

Nos quatro bins posteriores ao lote inicial, o DOL fez a marca mínima cruzar o cutoff por último. A confirmação da previsão chegou de 4,242 a 6,198 s após o início do alvo. O timestamp mais recente do lote DOL já estava após o início do alvo; ele chegou à coleta local com idade observada de 220,7 a 404,6 ms. Isso **não** demonstra a latência de rede nem exclui lacuna de cobertura; demonstra que o lote observado que fez o DOL cruzar a marca chegou fora do prazo. Após a chegada das duas pernas, o caminho local até a primeira persistência consumiu cerca de 58–65 ms. A confirmação adicional tem seu próprio fsync, não medido por bin no diário atual. Não há leitura do emissor porque ele estava desligado.

Lote inicial: os três primeiros acks chegaram +27,607 a +57,507 s; mesma consulta já continha dados acumulados. Estatísticas da rodada inteira: construção de features p95 12,83 ms; append incluindo fsync p95 5,42 ms; ciclo local de consulta p95 43,19 ms. Medição posterior da VM às 15:30 UTC: offset externo de +0,23 a +0,30 ms em três amostras (não medido simultaneamente às quatro janelas).

**Próximo teste:** validar se ausência de novos ticks no DOL pode ser distinguida de atraso/lacuna usando evidência independente de completude da consulta por janela. Não avançar a marca por relógio nem preencher dados do DOL sem prova; manter estratégia atual, prazo, frescor e corte. Se a fonte não puder garantir a cobertura a tempo, uma variante de janela ou modelo deve ser avaliada separadamente, sem substituir o atual por aproximação não validada.
