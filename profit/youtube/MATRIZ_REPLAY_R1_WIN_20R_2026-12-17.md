# R1 WINFUT 20R — matriz de replay e teste de custo

17/12/2026. Base: [nove pregões completos até 20/01/2026](./RESULTADO_PRESSAO_WIN_20R_2026-12-16.md), excluído 16/01. Reprecificação dos mesmos fills, não novo replay. Taxa de referência R$0,51 por contrato fechado, sem somar a taxa do painel. Cada tick adicional é R$1 por contrato no WIN (cinco pontos × R$0,20). A tabela estressa ticks adicionais no ciclo inteiro, não em cada ponta.

| Derrapagem adicional por operação fechada | R1 original, 21 operações | OCO nativa 40/20, 36 operações |
|---|---:|---:|
| 0 ticks | −R$145,71 | −R$27,36 |
| 1 tick | −R$166,71 | −R$63,36 |
| 2 ticks | −R$187,71 | −R$99,36 |

Ambas ficam negativas em todos os cenários. Isso não mede a probabilidade de um fill nem o efeito da derrapagem sobre as travas diárias; não altera a sequência. A diferença histórica inclui motores de saída diferentes, portanto não isola o 40/20.

## Rodadas ordenadas, uma alteração por vez

1. **Controle vs 40/20**: mesmo [código só de entradas](./QF_PRESSAO_BOOK_WIN_RENKO20_R1_ENTRADAS.ntsl) e mesma OCO nativa (alvo 300 pontos, stop 100, offset equivalente a 30 ticks se a tela usar ticks). Uma carteira sem proteção, outra 40/20. WINFUT [R] 20R, 1 contrato, +R$70/−R$40, sem corte às 09h30. Começar pela próxima fita sem resultado comparável, 21/01/2026, e preservar cada exportação. Confirmar modo Simulador, valores, unidade da interface, alvo/stop, cancelamento da ordem oposta e zeragem final.
2. **Filtro 55/53 vs 57/53**: mesma OCO e proteção desligada para que a diferença seja só o limiar de entrada. Medir operações por sessão, reentradas após saída, líquido, distância entre pico e vale do saldo fechado, e vazios de dados. Limiares são estritos (acima de 55/57, ou abaixo do negativo).
3. Repetir no mesmo conjunto de fitas para comparação e em pregões ainda não usados para escolha. Não aprovar por um dia positivo. Não usar histórico OHLC para fingir que o livro foi reproduzido.

Verificação feita por comparação estática: trecho de entrada e rearme preservado integralmente, bloqueio por posição/pendências preservado e nenhum comando de saída no código novo. Configuração inicial desativada. **Não compilado no Editor, não iniciado no Simulador e sem ordens.** Não habilitar sem verificar OCO nativa antes. Não alterar as carteiras existentes.
