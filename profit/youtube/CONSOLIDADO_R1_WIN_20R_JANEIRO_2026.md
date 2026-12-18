# Consolidado de janeiro de 2026 — R1 WINFUT 20R
Oito sessões da configuração de quatro carteiras no Simulador. Comparação com os saldos originais do painel, antes da correção de custo em 30/01. Os 13 pregões anteriores com outros protocolos não entram na soma.

| Pregão | 100/55 | 150/55 | 150/57 | 300/55 | Operações totais | Soma |
|---|---:|---:|---:|---:|---:|---:|
| [21/01](./REPLAY_R1_WIN_20R_2026-01-21.md) | 38 | 58 | 58 | 59 | 7 | 213 |
| [22/01](./REPLAY_R1_WIN_20R_2026-01-22.md) | 76 | 76 | 11 | 77 | 18 | 240 |
| [23/01](./REPLAY_R1_WIN_20R_2026-01-23.md) | 72 | 84 | 76 | −44 | 17 | 188 |
| [26/01](./REPLAY_R1_WIN_20R_2026-01-26.md) | 72 | 62 | −34 | −42 | 23 | 58 |
| [27/01](./REPLAY_R1_WIN_20R_2026-01-27.md) | −48 | −42 | −28 | −42 | 19 | −160 |
| [28/01](./REPLAY_R1_WIN_20R_2026-01-28.md) | −40 | 58 | 87 | −42 | 21 | 63 |
| [29/01](./REPLAY_R1_WIN_20R_2026-01-29.md) | 82 | 71 | −42 | −42 | 9 | 69 |
| [30/01](./REPLAY_R1_WIN_20R_2026-01-30.md) | 55 | 95 | 74 | 69 | 14 | 293 |
| Total em R$ | **307** | **462** | **202** | **−7** | **128** | **964** |
| Operações por variante | 46 | 26 | 40 | 16 | | |
| Sessões positivas | 6/8 | 7/8 | 5/8 | 3/8 | | |
| Total excluindo 21 e 22 (R$) | 193 | 328 | 133 | −143 | 103 | 511 |

21 e 22/01 tiveram corte manual. Em 26/01 a fita foi encerrada manualmente depois da parada por risco de todas as carteiras, sem zeragem manual. Demais dias da tabela tiveram as quatro carteiras encerradas pelo risco, sem posição ou ordem pendente. 150/55 lidera com e sem os recortes. São alternativas na mesma fita, não retorno de uma estratégia única. Amostra curta; novos testes devem verificar robustez sem escolher parâmetros só pelo resultado de janeiro.

No final de 30/01, o custo do Simulador para WIN passou de R$0,50 para R$0,255 por lado. O Profit recalculou aquele dia para R$299,86, mas os gatilhos já haviam disparado sob a configuração anterior. Não misturar esse recálculo com a série de painel original nem tratar ajuste de custo como uma nova execução.
