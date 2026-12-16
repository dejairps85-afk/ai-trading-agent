# Profit: candidatas, evidências e próximos testes

**Alinhamento da equipe | 16/12/2026 | somente pesquisa e Simulador.** A prioridade de execução é a **Pressão do Book 20R**. A **Y2 WIN M5** foi positiva no backtest inicial, mas não passou no recorte janeiro–maio, e o **Scalper 15s** é a referência de execução rápida, mas depende muito de custos. Os métodos e as amostras são diferentes: a tabela abaixo não é um ranking de rentabilidade. Nenhuma foi aprovada para conta real.

## Comparativo de evidência

| Candidata | Teste observado | Operações fechadas | Resultado e decisão |
|---|---|---:|---|
| [Pressão do Book 20R + saídas no código](./RESULTADO_PRESSAO_WIN_20R_2026-12-16.md) | [R] WINFUT, 15/12, só 17:15:06–18:25:19, a 3× | 4 | +R$80 bruto; **+R$76 líquido** a R$1 por ida e volta; +R$77,96 no cenário de R$0,51. Uma venda e duas proteções permaneceram abertas; +R$7,50 em aberto, fora do realizado. Alvo e cancelamento do stop observados. Não houve compra de abertura nessa amostra. |
| [Y2 Estocástico + EMA50](./RESULTADOS_Y1_Y3_2026-12-16.md) | WINFUT M5/OHLC, operações de 19/06 a 16/12, último dia parcial | 107 | **+R$675 a 1 tick / +R$524 a 2 ticks**, ambos após R$1 por operação; R$727,43 / R$576,43 a R$0,51. DD de fechamentos R$253 a 1 tick e R$1. Reteste abaixo: janeiro–maio negativo; não seguir ao Replay. Y2 WDO foi negativa. |
| [Scalper 15s](./RELATORIO_SCALPER_REPLAY_WINFUT_2026-12-15.md) | [R] WINFUT, entrada 09:05–17:00 de 15/12, fita a 4× até 17:15:06 | 502 | +R$427 bruto; **−R$75** no simulador a R$1; **+R$170,98** recalculados a R$0,51, cerca de R$0,34 por operação. Candidato para reteste, sem margem demonstrada para derrapagem adicional. |
| Scalper 4R / 5R | Mesma fita e janela do 15s, carteiras separadas | 490 / 458 | −R$396 / −R$640 no simulador; −R$155,90 / −R$415,58 a R$0,51. Não priorizar. |
| Y1 / Y3 R2 | WIN/WDO M5/OHLC | Ver relatório Y1–Y3 | Negativas no teste. Y3 original não operava por problema no estado do canal; R2 corrigiu a geração de entradas, não o desempenho. |

## Como repetir sem perder o aprendizado

1. **Congelar versão, parâmetros e janela antes de rodar.** Usar o [guia de reprodução](./GUIA_EQUIPE_GALEGO.md), [referências dos canais](./CANAIS_YOUTUBE_ESTRATEGIAS.md), [playbook NTSL](./PLAYBOOK_ROBOS_PROFIT_YOUTUBE.md) e [lições de backtest](./GALEGO_LICOES_BACKTEST_2026-12-16.md). Registrar commit, versão do Profit, série contínua ou vencimento, horário efetivo, gráfico, modo e custos; preservar fontes originais.
2. **20R:** usar [esta versão específica](./QF_PRESSAO_BOOK_WIN_RENKO20_OCO.ntsl), `[1;53;300;100;30]`, [R] WINFUT, 20R, 1/1, envio na condição, múltiplos envios por barra ligados, OCO do painel vazia. As quantidades de compra e venda no livro formam a pressão dominante; não são agressão executada. O alvo é 300 pontos, stop 100 e folga stop-limit 30 ticks. Folga não limita a perda nem garante execução. OHLC mostrou zero operações com pressão histórica zerada mesmo após carregar candles; isso não prova ausência de sinais nem rentabilidade. Não substituir livro por candles silenciosamente.
3. **Datas novas da 20R:** testar 10 e 11/12 se o Replay fornecer histórico do book, ou documentar a substituição antes de ver resultados. Começar antes da abertura, rodar um pregão de cada vez e até 3× sem ajustes. No teste atual a fita ficou pausada com uma venda e duas ordens abertas; não houve troca ou zeragem forçada. Preservar a evidência e resolver essa posição simulada antes de mudar a fita. Medir compra e venda, execução de alvo e stop, cancelamento da proteção irmã, recusas e posição remanescente. Se for necessário estudar zeragem no fim do dia, rodá-la como variante separada, não alterar a base sem registrar.
4. **Y2:** repetir o código original numa janela anterior não analisada (jan–mai, se coberta), com 1 e 2 ticks e o mesmo custo. Verificar cobertura por pregão, meses e dependência de dias fora da curva; não usar o intervalo já examinado como teste novo.
5. **Scalper 15s:** repetir configuração congelada em mais pregões; medir o líquido em cenários alternativos de custo, frequência de ordens, recusas e desvios de fills. O [cenário de R$0,51 da B3](https://edu.b3.com.br/day-trade) é referência de tarifas de bolsa, não garantia de custo total. R$1 é o cenário do simulador/estresse, não tarifa B3. Não somar os dois nem duplicar o slippage já aplicado.
6. **Padrão de relatório:** por pregão e carteira, contar só linhas com saída como realizadas. Separar bruto, custos, líquido, posição/ordens abertas e drawdown entre fechamentos versus intraposição. Guardar compilação, Perfil de Desempenho, Lista de Ordens e eventos. Exportar e verificar o backup antes de encerrar uma fita. Guardar detalhes brutos fora do repositório quando contiverem dados de conta ou de mercado não destinados à publicação.

O **motor QuantumFlow**, o **MT5** e a **V63 original** continuam em trilhas próprias. Não usar os resultados das candidatas Profit como validação desses componentes. Este relatório é o ponto de partida da equipe; as datas novas ainda não têm resultados.

### Continuação registrada em 16/12 (Rondônia)

Após aprovação do operador, o Replay de 15/12 foi encerrado sem contabilizar a posição aberta como saída. Foram preservados na VM, fora do GitHub, os quatro CSVs de operações (20R, 15s, 4R, 5R) e a lista de ordens da 20R. O CSV da 20R foi reaberto: quatro linhas com fechamento e uma sem fechamento. A fita de 10/12 foi carregada às 08:55 simuladas; apenas a 20R foi armada antes da abertura. A execução a 3× foi verificada às 08:55:48 simuladas. Resultado de 10/12 pendente; 11/12 ainda não iniciado.

### Atualização Y2: reteste de janeiro a setembro

[Backtest executado e reconciliado](./RESULTADOS_Y1_Y3_2026-12-16.md#reteste-executado-janeiro-a-setembro-de-2026): 157 operações no WINFUT M5; líquidos a R$0,51 de +R$424,93 / +R$198,93 / +R$98,93 a 0/1/2 ticks. Janeiro–maio perdeu nos três cenários (−R$284,96 a 1 tick; −R$350,96 a 2 ticks). A parte positiva de junho–setembro inclui meses já vistos. **Y2 não passou ao Replay.** O Replay da 20R continua separado.

### Triagem com meta e limite diário: Pressão do Book 20R

Comparar duas regras sobre a mesma sequência de operações da estratégia original: **meta +R$70** ou **meta +R$80**, ambas com **parada em −R$40**. Usar acumulado diário de operações fechadas, descontando o cenário de custo uma única vez. A parada é no primeiro fechamento que atingir ou ultrapassar um dos limites; registrar o acumulado efetivo, não arredondar para o limite. Não considerar a posição em aberto como dinheiro realizado. Os dias que não baterem alvo permanecem no comparativo. −R$40 é gatilho, não perda máxima garantida.

Na amostra curta de 15/12, a sequência bruta +60, −20, +60, −20 cruzaria as duas metas na terceira saída: **+R$98,47 líquido** a R$0,51 ou **+R$97,00** no custo de R$1 do simulador. É só uma verificação retrospectiva, não um novo Replay nem evidência de meta diária sustentada. O pregão de 10/12 que já está rodando permanece inteiro como controle; seus registros permitem simular os dois limites sem rodar a fita de novo. Não alterar o código-base ou a configuração de um teste em andamento.


### Atualização: fechamento do teste 20R de 10/12

Encerrado às 12:57:13 na fita, a pedido, sem iniciar outra sessão. 62 fechadas, 189 ordens na lista e −R$31,00 realizado ao custo de R$1 ida e volta. [Relatório, comparação de custos e filtro R1](RESULTADO_PRESSAO_WIN_20R_2026-12-16.md). O R1 não foi ativado no Profit.
