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

## Alvos menores e filtro mais rigoroso — triagem de 17/12

O pedido é reduzir o **alvo por operação**, não a meta diária. Em todas as configurações abaixo: WINFUT [R] 20R nativo, 1 contrato, stop inicial 100 pontos (20 ticks, R$20 brutos), mesmo offset, mesma OCO nativa, +R$70/−R$40 por dia, rearme 53, sem corte 09h30. Proteção 40/20 desligada nesta rodada: a variante de 150 pontos sairia antes de +R$40, e a de 200 concorre com esse mesmo gatilho.

| Alvo por operação | Bruto | Acerto para empatar com taxa R$0,51 | Com 1 tick extra por operação | Fechamentos históricos nesse lucro ou acima, original / nativa |
|---:|---:|---:|---:|---:|
| 300 pts (60 ticks) | R$60 | 25,64% | 26,89% | 2/21 e 4/36 |
| 250 pts (50 ticks) | R$50 | 29,30% | 30,73% | 3/21 e 4/36 |
| 200 pts (40 ticks) | R$40 | 34,18% | 35,85% | 3/21 e 4/36 |
| 150 pts (30 ticks) | R$30 | 41,02% | 43,02% | 4/21 e 6/36 |

A taxa de empate supõe ganhos sempre no alvo e perdas sempre no stop; não é previsão de acerto. Os fechamentos vêm dos nove pregões arquivados: original 4 ganhos (60, 34, 60, 51) e 17 perdas de R$20; nativa 13 ganhos (20, 20, 60, 60, 19, 60, 34, 60, 20, 20, 20, 20, 38) e 23 perdas de R$20, reconciliados aos brutos −R$135 e −R$9. Encerramento acima do alvo apenas prova o nível de saída realizado; não prova o momento nem o preenchimento de uma hipotética ordem menor. Os extratos não contêm o caminho intraposição nem a pressão do livro; não estimam quais perdedoras teriam virado ganhadoras ou quais entradas o filtro suprimiria.

### Ordem das configurações no Replay

| Prioridade | Alvo (pontos) | Limiar de pressão / rearme | O que compara |
|---|---:|---:|---|
| 1 — controle | 300 | 55/53 | Âncora |
| 2 — filtro isolado | 300 | 57/53 | Quanto o filtro reduz operações e entradas seguidas |
| 3 — alvo isolado | 200 | 55/53 | Efeito de encurtar o alvo sem alterar entradas |
| 4 — combinação pedida | 200 | 57/53 | Efeito combinado; comparar com 2 e 3 |
| 5–6 — sensibilidade | 250 e 150, separadamente | 57/53 | Ver se somente um valor funciona, sem escolher pela melhor fita |

Começar com as primeiras quatro, uma execução por vez na mesma fita, sem mudar carteira original. Repetir em fitas previamente escolhidas, incluindo dias de perda e ganho, e reservar fitas não usadas para confirmação. Só subir a 60 se 57 continuar com entradas demais, numa rodada separada. Medir operações, reentradas ≤30s, líquido por sessão, perdas entre fechamentos e dias sem operações; distinguir zero sinal de livro indisponível. Esta foi uma **triagem offline**, não um resultado de novos replays.

## Prioridade atualizada: alvo curto no braço mais ativo, carteiras em paralelo

Pedido posterior de Dejair: usar **o braço R1 com OCO nativa** que teve 36 operações versus 21, e rodar carteiras de teste separadas em **uma mesma fita**, desde a abertura, simultaneamente; não são vários replays. Grupo inicial: controle **300/55**, curto **150/55**, curtíssimo **100/55** e curto com filtro rigoroso **150/57** (alvo em pontos / limiar de entrada). Rearme 53, stop 100 pts, 1 contrato, mesmas regras de OCO e travas, modo Simulador. Sem 40/20 neste grupo, igualmente para todas as carteiras: nos alvos curtos a saída ocorre antes do gatilho. Assim o controle é da mesma família, não uma cópia exata do resultado histórico protegido. Com 100 pts de alvo, stop de 100 pts e custo de R$0,51, o empate teórico exige 51,28% de acerto (53,78% com 1 tick extra por ciclo). Quantidade só compensa se o resultado líquido por operação não for negativo.

Às 16h14 BRT de 17/12, conferência do Profit no Azure: Replay WINFUT de 15/01/2026 **já estava rodando a 3×**, relógio da fita em 18:06. A carteira exibida no painel tinha 2 operações e +R$71 líquidos; é o resultado anterior do experimento pós-saída, não da carteira de alvo curto. Não misturar carteiras novas no fim da fita nem interromper o replay ativo. Conferir fim, posições e ordens antes de preparar uma nova fita. No MT5, último shadow legível ainda constava concluído e sem ordens no arquivo consultado. Nenhuma carteira nova foi ativada nesta checagem.

## Regra final de horário, confirmada por Dejair às 16h19 BRT

Todas as carteiras novas: **09:00:00–17:00:00 no relógio do Replay**, com **zeragem às 17:00** no Simulador. Às 17:00 ou na primeira atualização elegível do replay, conferir que não há nova entrada, que a posição foi encerrada e que a OCO/ordens pendentes foram canceladas. Se a fita não reproduzir o instante exato, registrar o horário efetivo e não assumir zeragem sem evidência. Metas e stops diários continuam anteriores a esse limite quando atingidos; não usar corte às 09:30. Não mudar as carteiras antigas. Às 16h19 BRT, a fita anterior de 15/01 foi pausada no relógio do Replay às **18:22:44**. Não encerrei a fita nem confirmei a zeragem de todas as carteiras nesta pausa. Este registro fixa a configuração de teste; não significa que as carteiras novas estejam montadas ou ativas.
