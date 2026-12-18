# QuantumFlow | Shadow T2, 18/12/2026

**Resultado:** sete previsões do pareado original atingiram 53%; duas tinham direção e ACK registrado antes do início da janela-alvo. Nenhuma ordem foi enviada. Este resultado não prova cobertura/frescor integrados nem valida o motor completo.

## Janela e funil
12:16:53,760–12:46:54,032 BRT; 1.800,3 s; 4.132 polls. Novas linhas: WDO 9.156, DOL 480. O journal teve 722 previsões, 218 abstenções e 940 ACKs de registro. A tabela exclui previsões cujo corte de features antecedia a coleta (692 previsões na amostra final). Sessão verificada como demo. Coleta encerrada sem erro; executor integrado não rodou nesta janela e não houve entradas no ledger de execução. Não foi feita leitura de posições da conta neste fechamento.

## Comparação dos cortes
Cada célula: previsões no corte / previsões com direção e ACK no prazo (antes da janela-alvo). ACK de registro não é retorno de uma ordem nem prova de elegibilidade completa.

| Braço | Previsões | Máx. | 50% | 51% | 52% | 53% |
|---|---:|---:|---:|---:|---:|---:|
| Pareado original | 108 | 54,55% | 24 / 4 | 12 / 3 | 10 / 3 | 7 / 2 |
| Pareado estendido | 108 | 52,44% | 11 / 4 | 5 / 2 | 1 / 0 | 0 / 0 |
| Mini original | 148 | 53,40% | 26 / 3 | 13 / 3 | 2 / 1 | 1 / 0 |
| Mini estendido | 148 | 50,97% | 3 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Observável sem direção | 180 | 54,27% | 21 / 0 | 9 / 0 | 3 / 0 | 1 / 0 |

A 53%, os dois ACKs no prazo do pareado original antecederam a janela-alvo em 0,424 s (venda) e 0,294 s (compra). Os outros cinco chegaram tarde. A amostra não registra desfechos: não mede acerto, P&L, fator de lucro, drawdown ou efeito de slippage.

## Pendência de integração
O produtor efetivamente usado nesta coleta não chama `qf_feed_supervisor` / `qf_dol_watermark`. Os testes isolados não substituem a prova de cobertura no caminho vivo. O próximo passo é ligar e verificar a cobertura causal até o executor, em ambiente demo, com sinais novos e corte de 53% preservado. Não usar esta janela para armar o executor nem reaproveitar sinais históricos.

SHA-256 do journal: `04d02957acb18b8d1de3ca55b441446f39359e4c635ce7a24d67514a60181116`.
