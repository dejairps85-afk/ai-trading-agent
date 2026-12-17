# WINFUT 20R: diagnóstico histórico do robô de pressão do livro

Em 16/12/2026 a variante **QFPressao20ROCO** compilou no Profit Pro 5.0.4.45. Executada apenas no Editor/Backtest, sem Automação, sem ordens reais e sem alterar o MT5 ou o Replay anterior.

- **Versão:** [saídas no código](./QF_PRESSAO_BOOK_WIN_RENKO20_OCO.ntsl) (`e59f0d9cc85a4b4a1d04b69fbbcbdd7e6a54e131`), separada da [versão com OCO externa](./QF_PRESSAO_BOOK_WIN_RENKO20.ntsl). Não combinar as duas modalidades.
- **Configuração:** WINFUT BMF, Renko 20 nativo, OHLC, 1 contrato/máximo 1, slippage de 1 tick no painel, execução nos limites ligada, limiar 53, alvo 300 pontos, stop 100 e offset 30 ticks (150 pontos). Os valores financeiros de referência para um WIN são R$60 e R$20, respectivamente, antes de custos. O offset é tolerância da ordem stop-limit, não garantia de saída ou do valor da perda.
- **Período:** 15/06 a 15/12/2026, datas explicitamente confirmadas no Editor. A base de barras inicialmente começou em 26/10; recarregar histórico pelo gráfico expandiu a série para antes de junho e removeu o alerta de cobertura de candles no período escolhido.
- **Resultado:** zero operações no semestre fechado; totais em R$0. A pressão ficou em zero nas barras históricas observadas. Ao incluir o pregão corrente, a pressão variou no último tijolo (por exemplo, 57), gerando um registro de entrada marcado em aberto, com saldo oscilante. O registro aberto não é uma operação histórica fechada nem evidência de resultado da OCO. O modo Tick by Tick exibiu restrição de plano nesta instalação; não foi contratado.
- **Limite:** carregar candles não valida a disponibilidade histórica de `TotalBuyQtd` e `TotalSellQtd` nem a sequência do livro. Não usar o zero como medida de rentabilidade ou trocar o livro por OHLCV sem rotular uma estratégia diferente. Um teste de Replay em carteira isolada deve verificar primeiro se a leitura varia na fita e só então validar entrada, alvo, stop e cancelamento da proteção oposta.

## Replay de 15/12/2026 — recorte final, não pregão completo

- **Fita e configuração:** [R] WINFUT, 20R nativo, Simulador, carteira isolada QFPressao20ROCO, 1 contrato/máximo 1; parâmetros `[1;53;300;100;30]`; ambos os lados habilitados; avaliação ao satisfazer condição, sem aguardar primeiro fechamento, múltiplos envios e alterações por barra habilitados. OCO externa e zeragem automática desligadas. Janela efetiva de teste no relógio do Replay: 17:15:06–18:25:19, a 3×. Outras carteiras pausadas.
- **Primeira execução:** venda a 163.150 às 17:15:08; recompra alvo 162.850 e stop gatilho 163.250/limite 163.400. O Perfil de Desempenho confirma a primeira recompra a 162.850. Às 18:03:02, outro alvo preenchido (recompra 162.675) teve evento de cancelamento do stop correspondente, sem OCO no painel. Às 18:10:06 observou-se recompra com perda de R$ 20 e cancelamento da ordem limite; o evento de fill foi rotulado “Buy Limit Filled” pelo Profit, então esse rótulo isolado não prova o subtipo de ordem executado.
- **Apenas operações fechadas:** 4 vendas encerradas, 2 vencedoras e 2 perdedoras; resultados brutos em ordem cronológica +R$60, −R$20, +R$60 e −R$20 (**+R$80 bruto, +R$76 líquido** a R$1 por ida e volta). Reprecificação com R$0,51 por ida e volta: **+R$77,96**, sem derrapagem adicional. Maior queda entre fechamentos nessa sequência: R$21 no cenário do simulador, sem medir risco intraposição. Não houve entradas compradas nessa amostra.
- **Não realizado, separado:** às 18:25:19 o Profit mostrava **1 contrato vendido a 162.775**, duas ordens de recompra abertas (alvo 162.475; gatilho de stop 162.875 e limite 163.025) e **+R$7,50 em aberto no painel**, que agregava **+R$83,50**. O perfil inclui essa posição como uma quinta linha sem horário de fechamento; ela não entra na contagem, no acerto ou no lucro fechado. A fita foi pausada nesse ponto, sem zeragem forçada, cancelamento manual ou comando End Replay.
- **Decisão:** o encadeamento entrada vendida → proteções → saída/cancelamento foi observado em simulação; quatro operações de um trecho tardio não validam rentabilidade nem o lado comprado. Naquele momento, 10 e 11/12 ainda estavam planejados. Os registros de 15/12 foram preservados antes da troca; o teste de 10/12 está abaixo.

## Replay de 10/12/2026: teste encerrado a pedido, não é pregão completo

- **Controle original:** [R] WINFUT 20R, Simulador, 1 contrato, pressão no livro acima de +53 ou abaixo de −53, alvo 300 pontos, stop-gatilho 100 pontos e offset de 30 ticks. Fita a 3× e encerrada após pausa às **12:57:13 no relógio da fita**. A automação ficou pausada; nenhuma nova fita foi iniciada.
- **Operações reconciliadas pelo CSV:** 63 linhas: **62 operações fechadas (51 vendas, 11 compras)** e uma venda em aberto na pausa, excluída do realizado. **R$31 bruto realizado, −R$31 líquido a R$1 de custo por ida e volta; −R$0,62 no cenário alternativo de R$0,51 por ida e volta.** Custos alternativos, não cumulativos. O painel mostrava −R$30,50 incluindo R$0,50 não realizado. Não houve zeragem manual.
- **Ordens não são operações:** a Lista mostrou **189 ordens, 125 contratos executados e 2 ordens ainda ativas** na pausa. A quantidade executada é consistente com 62 entradas e saídas de um contrato mais a entrada em aberto. CSV de operações salvo e lido; a exportação separada da Lista de Ordens não foi confirmada. O total de ordens vem da tela, não de conciliação por ID.
- **Reentradas:** entre 61 pares consecutivos de operações fechadas, **38** abriram até 30 segundos depois da saída anterior, **5** em até 5 segundos, no relógio da fita. O código original volta a aceitar a mesma pressão assim que fica sem posição e sem ordens pendentes; não exige um novo sinal. Os intervalos medidos não provam que a pressão ficou do mesmo lado em cada par.
- **Cortes diários retrospectivos:** +R$70 e +R$80, ambos com gatilho de perda −R$40, teriam atingido primeiro a perda no 2º fechamento, às 09:03:30: **−R$51,00** com custo de R$1 ou **−R$50,02** com R$0,51. O limite é um gatilho sobre o resultado fechado, não uma garantia de limitar a perda. Não houve acionamento real de trava nessa fita.

### Correção candidata: rearmar antes de procurar nova entrada

A grandeza é a participação do lado dominante na quantidade **ofertada** no book, com sinal positivo para compra e negativo para venda. Não mede agressão executada. O novo [R1 NTSL](QF_PRESSAO_BOOK_WIN_RENKO20_FILTRO_R1.ntsl) bloqueia novas ordens enquanto houver posição ou pendências e exige book válido em faixa neutra (|pressão| ≤53), seguido de nova pressão em tijolo posterior. Book indisponível não conta como neutro. O primeiro degrau proposto é **acima de 55%**; testar o mesmo filtro com limiar de rearme 52 e limiares de entrada 53, 55 e, só se necessário, 57 em uma matriz separada, para isolar efeito do limiar. Alvo/stop/offset preservados; envio desligado por padrão. OCO do Profit, compilação, a semântica de estado intrabar e o comportamento da nova candidata **ainda não validados no Profit**.

Validar: pressão contínua após saída não reentra, perda do book não rearma, sinal novo válido pode entrar nos dois lados, e OCO protege sem duplicar. Comparar mesmas fitas, quantidade e custos: entradas em até 5/30 s, operações/dia, resultado líquido, drawdown, estabilidade por dia e observações de execução. Fixar configuração antes de avaliar dias reservados; não escolher só o melhor resultado. Para QuantumFlow, levar a hipótese de persistência e disponibilidade dos dados como variável de pesquisa, sem substituir agressão por pressão ofertada nem reescrever o motor original.

## R1 55/53 no mesmo 10/12: primeira janela de 30 minutos

- Profit Pro 5.0.4.45 compilou a R1. Simulador isolado, [R] WINFUT 20R, 1/1, entrada ao satisfazer condição, múltiplas alterações por barra, OCO pelo código, janela de execução 09:00:00–09:30:00 sem zeragem forçada. A pane do Bastion atrasou a pausa do relógio até 09:44:38; **CSV confirma que nenhuma nova entrada ocorreu após 09:30**. Fita e automação ficaram pausadas, sem posição/ordens pendentes; nenhuma fita nova.
- Comparação na janela estrita [09:00,09:30), ordenada pelos fechamentos e com posições ainda abertas separadas: original **12 entradas, 11 fechadas, 9 reentradas até 30 s**, R$11 bruto, **R$5,39 líquido** a R$0,51 (R$0 a R$1); R1 **6 entradas, 5 fechadas, 0 reentrada até 30 s**, R$60 bruto, **R$57,45 líquido** a R$0,51 (R$55 a R$1). Uma posição aberta no corte em cada versão. Menor intervalo entre saída e próxima entrada R1: **42 s**. Redução de entradas em 50% neste trecho, não estimativa para o mês inteiro.
- R1: seis vendas; nenhuma compra observada. A sexta abriu às 09:28:45 e fechou pelo alvo às 09:30:20; excluída da comparação de realizados até 09:30. Total da fita na pausa: 3 ganhos, 3 perdas, R$120 bruto, **R$114 líquido** no custo do simulador (R$116,94 no cenário alternativo R$0,51). Sem prova de robustez, aprendizagem causal ou contribuição separada de cada mudança do filtro. Preservado CSV de operações; ordens brutas não reconciliadas nesta rodada.

### Ferramentas do Profit para o próximo teste

1. Primeiro usar [Times & Trades](https://ajuda.nelogica.com.br/hc/pt-br/articles/360054569632-Times-Trades) para conferir se o lado dominante no book também agrediu nos negócios de fato. O [manual NTSL](https://downloadserver-cdn.nelogica.com.br/content/profit/manual_ntsl/ManualNTSL.pdf#page=6) documenta `AgressionVolBuy`, `AgressionVolSell` e `AgressionVolBalance`; verificar se o dado NTSL aparece de fato no ativo/Replay, não confundir ausência com saldo zero.
2. Primeiro repetir a R1 sem ajuste em outro pregão. Em seguida, comparar R1 sozinho com R1 mais confirmação pelo sinal do saldo de agressão no mesmo trecho, mesma quantidade, custos, janela e limiares 55/53; sem comprar plugin. Lado comprador precisa de saldo comprador, lado vendedor precisa de saldo vendedor; testar separadamente critérios de volume mínimo caso um único negócio pequeno confirme demais.
3. [Volume At Price](https://ajuda.nelogica.com.br/hc/pt-br/articles/360047070932-Volume-At-Price) e VWAP são contexto para verificar onde houve execução e se o preço acompanhou, não requisitos a acrescentar na primeira comparação. Medir rejeitadas por falta de dado/contradição, frequência e intervalo entre operações, P&L após custos e queda máxima. Sem escolher parâmetros só pelo resultado deste dia.

## Repetição R1 no Replay de 02/01/2026

- WINFUT [R] 20R, Simulador 1/1, 55/53 e saídas 300/100/30 intactos; 3×. Fita pausada às **09:25:02**, sem posição ou ordens em aberto. R1 desarmada; CSV de operações exportado e relido. Lista de Ordens: 9 registros, 6 executados e 3 cancelados.
- Na janela estrita, contabilizando apenas entradas a partir de 09:00: compra 09:01:28–09:05:32 (+R$60 bruto) e venda 09:08:37–09:24:01 (−R$20 bruto). **2 fechadas, R$40 bruto, R$38,98 líquido a R$0,51 ou R$38 a R$1 por ida e volta.** Nenhuma reentrada em até 5 ou 30 segundos. Em todo o trecho os intervalos entre saída e próxima entrada foram 39 s e 185 s, calculados diretamente dos timestamps do CSV.
- **Atenção ao horário:** a terceira operação do painel, analisada à parte, entrou às **08:57:59** e fechou às 09:00:49 com +R$60 bruto, apesar de o intervalo da automação estar configurado para iniciar às 09:00. Por isso o painel mostrou 3 fechadas e +R$97 líquido ao custo do simulador, e não esse valor a partir de entradas dentro da janela. O CSV não determina por que ocorreu. Nas próximas rodadas deixar a carteira desarmada até o relógio da própria fita passar de 09:00 e registrar a hora de ativação. Não mudar o 55/53 para corrigir um problema operacional. Não comparar essa fita de 25 minutos com outra de 30 como se fossem idênticas. O teste de janeiro ainda não tem braço do robô original no mesmo trecho.

## Repetição R1 no Replay de 05/01/2026

- Profit Pro 5.0.4.45, Simulador, [R] WINFUT 20R, 1 contrato por entrada e 1 máximo; 55/53 e saídas 300/100/30 preservados. Nova janela 09:01–09:30, sem zeragem forçada. R1 armada só após 09:01 na fita. Pausa confirmada às 09:27:18 em 3×, sem posição e sem ordens pendentes; R1 pausada antes de encerrar esta fita.
- Evidência: CSV de operações do Profit `QF20R-R1-20260105.csv`, 828 bytes, preservado e relido na VM. Quatro entradas e quatro saídas, todas dentro da janela observada; três vendas e uma compra, um ganho e três perdas. Bruto R$0,00; líquido **−R$2,04** a R$0,51 ou **−R$4,00** a R$1 por ida e volta. Sem operação após 09:30 porque a fita foi pausada antes, não um teste da barreira de saída.

| Lado | Entrada | Saída | Bruto |
|---|---:|---:|---:|
| Venda | 09:03:46 | 09:05:12 | −R$20 |
| Venda | 09:07:37 | 09:11:50 | +R$60 |
| Venda | 09:16:44 | 09:17:27 | −R$20 |
| Compra | 09:20:24 | 09:23:45 | −R$20 |

- Intervalos reais da saída à próxima entrada: 145, 294 e 177 segundos; nenhuma reentrada em até 30 segundos. O filtro conteve reentradas rápidas no trecho, mas não sobrou margem após custos neste pregão. Janela pausada antes de 09:30; não extrapolar para o dia inteiro. Próxima fita na sequência: 06/01/2026, mesma configuração.

## Repetição R1 no Replay de 06/01/2026

- Mesmo Profit Pro, Simulador [R] WINFUT 20R, 1/1, 55/53, saídas 300/100/30, janela habilitada 09:01–09:30 sem zeragem. R1 acionada às 09:02:46 (confirmação às 09:02:56); não foi testado o trecho entre 09:01 e o acionamento. Fita pausada às **09:24:37**, em 3×, zerada e sem ordens pendentes. R1 desarmada antes de encerrar o Replay.
- CSV `QF20R-R1-20260106.csv`, 525 bytes, preservado e relido na VM: **2 operações fechadas**, ambas compras (09:03:07–09:05:24, +R$60 bruto; 09:06:13–09:06:24, −R$20 bruto). Nenhuma operação aberta e nenhuma entrada fora do trecho observado. **R$40 bruto, R$38,98 líquido a R$0,51 ou R$38,00 a R$1** por ida e volta. Intervalo da primeira saída à nova compra: **49 s**, sem reentrada em até 30 s. Não é resultado de pregão inteiro.
- Balanço exploratório estrito de 02, 05 e 06/01: oito operações fechadas, sem reentradas em até 30 s; R$80 bruto, **R$75,92** a R$0,51 ou **R$72,00** a R$1, excluída a entrada antes do horário do dia 02. As janelas efetivamente observadas foram diferentes; este agregado não é um backtest mensal e não valida rentabilidade.

## Repetição R1 no Replay de 07/01/2026

- Simulador [R] WINFUT 20R, 1/1, 55/53 e saídas 300/100/30, configuração 09:01–09:30 sem zeragem. R1 acionada às 09:01:17, confirmação às 09:01:28. Fita a 3× pausada às **09:24:01**, sem posição nem ordem pendente; R1 pausada antes de trocar a fita.
- CSV `QF20R-R1-20260107.csv`, 384 bytes, exportado e relido. **Uma venda, 09:04:12–09:20:19, −R$20,00 bruto, −R$20,51 líquido a R$0,51 ou −R$21,00 a R$1.** Não houve segunda entrada; intervalo entre operações não se aplica. Encerramento observado no trecho, não teste da barreira às 09:30.
- Janeiros 02, 05, 06 e 07, janelas estritas efetivamente observadas: 9 fechadas, 3 ganhos, 6 perdas, R$60 bruto, **R$55,41 líquido a R$0,51** ou R$51,00 a R$1. Nenhuma reentrada em até 30 s observada. Fora da janela em 02/01 excluída; os cortes diferem e a amostra não comprova resultado mensal.

## Repetição R1 no Replay de 08/01/2026

- Simulador [R] WINFUT 20R, 1/1, filtro 55/53, saídas 300/100/30, janela 09:01–09:30 sem zeragem forçada. R1 acionada às 09:01:11 e confirmada às 09:01:22. Fita pausada às **09:24:37**, em 3×, sem posição nem ordens pendentes. R1 pausada antes da troca.
- CSV `QF20R-R1-20260108.csv`, 535 bytes, salvo e relido: venda 09:12:59–09:15:06 (−R$20); compra 09:16:22–09:21:41 (−R$20). **2 perdas, −R$40 bruto, −R$41,02 a R$0,51 ou −R$42,00 a R$1 por ida e volta.** Sem posição aberta. Intervalo saída→próxima entrada: 76 s. Nenhuma entrada em até 30 s. A condição exploratória de perda líquida de R$40 foi atingida no segundo fechamento; não era um limite nativo ativo e o relógio seguiu sem outras operações até a pausa.
- Consolidado dos trechos estritos 02, 05, 06, 07, 08/01: **11 fechadas (3 ganhos e 8 perdas), R$20 bruto, R$14,39 líquido a R$0,51 ou R$9,00 a R$1**. Nenhuma reentrada em até 30 s observada. A amostra inclui 2 dias positivos e 3 negativos líquidos, janelas com cortes distintos, e exclui a entrada antes do horário em 02/01. Não confundir controle de frequência com validação de lucro.

## Repetição R1 no Replay de 09/01/2026

- Simulador [R] WINFUT 20R, 1/1, filtro 55/53, saídas 300/100/30, janela 09:01–09:30 sem zeragem. R1 acionada às 09:01:15 e confirmada às 09:01:30. Fita a 3× pausada às **09:24:41**, zerada sem ordens pendentes; R1 pausada antes de trocar a fita.
- CSV `QF20R-R1-20260109.csv`, 531 bytes, salvo e relido: duas vendas, 09:01:52–09:01:58 e 09:04:02–09:05:35; −R$20 bruto cada. **−R$40 bruto, −R$41,02 a R$0,51 ou −R$42,00 a R$1 por ida e volta.** Próxima entrada 124 s após a primeira saída; nenhuma reentrada em até 30 s. O segundo fechamento cruzou o limite exploratório de −R$40 líquido, ainda não ativo no Profit; após ele não houve outra entrada observada.
- Consolidado de seis trechos (02, 05–09/01): **13 fechadas, 3 ganhos, 10 perdas; −R$20 bruto, −R$26,63 a R$0,51 ou −R$33 a R$1.** Nenhuma reentrada em até 30 s observada; filtro de frequência não assegura lucratividade. Excluída entrada pré-horário de 02/01; os cortes foram distintos e nenhum representa o pregão inteiro.

## Repetição R1 no Replay de 12/01/2026

- Simulador [R] WINFUT 20R, 1/1 e 55/53, acionado às 09:01:30 e confirmado 09:01:43. Fita a 3× pausada às **09:24:44**. Uma compra ainda aberta, duas ordens de saída preservadas. Não foi zerada, não se pausou a automação nem se trocou a fita; o relógio está pausado.
- CSV `QF20R-R1-20260112.csv` (503 bytes), salvo e conferido. Compra fechada 09:02:59–09:03:02, bruto −R$20; **−R$20,51** a R$0,51 ou **−R$21** a R$1. Nova compra às 09:11:37, **515 s** após a saída, sem fechamento no CSV; +R$8 bruto em aberto ao corte, excluído do realizado. O total da interface misturava aberto com realizado e não foi utilizado como saldo fechado.
- Consolidado em sete trechos de janeiro: **14 fechadas, 3 ganhos e 11 perdas, −R$40 bruto, −R$47,14 líquido a R$0,51 ou −R$54 a R$1**. Uma posição aberta no dia 12, não incluída. Sem reentrada em até 30 s nos trechos; este não é um backtest mensal. Retrospectiva de +R$70/−R$40 sobre realizados líquidos: meta nunca atingida; stop cruzado nos dias 8 e 9, na segunda operação de cada, sem entrada posterior observada. Nenhum efeito no saldo realizado desses trechos; não representa limite garantido de perda, nem teste da trava do Profit.

### Próximo A/B: agressão confirmando o lado

- Controle R1 intacto. Variante [A1](QF_PRESSAO_BOOK_WIN_RENKO20_AGRESSAO_A1.ntsl) em arquivo separado, envio desabilitado por padrão; mesmo book, rearme 55/53, stops e alvos. Ao sinal original, exigir volume agressor maior no mesmo lado; empate, ausência ou sinal contrário vetam a ordem e consomem o rearme, sem entrada tardia. Conferência estática e espelho da lógica: 16/16; não substitui compilação da estratégia nem Replay.
- Indicador [sem ordens](QF_DIAG_AGRESSAO_WIN_RENKO20.ntsl) compilado e salvo como `QFDiagAgressao20R` no Profit Pro 5.0.4.45. [Manual oficial NTSL](https://downloadserver-cdn.nelogica.com.br/content/profit/manual_ntsl/ManualNTSL.pdf#page=6) e [Times & Trades](https://ajuda.nelogica.com.br/hc/pt-br/articles/360054569632-Times-Trades). Falta confirmar leitura intratijolo e conciliar o lado com negócios na fita. Evitar usar OHLC com zero do indicador como evidência de ausência de sinal.
- A/B a seguir: mesma data, fita, intervalo de aquecimento e corte fixo, custos e lote (1). Guardar quantidade de sinais a favor/contra/empate e amostras auditáveis, trades, stop até 30 s, resultado líquido, reentradas e posição no corte. Primeira comparação sem trava diária; testar +R$70/−R$40 numa rodada separada, verificando base do cálculo e o bloqueio efetivo de novas entradas. Nenhuma ordem real. A fita atual não foi desmontada com posição aberta.


### Continuação: dia 12 recarregado e A1 pronta no simulador

- O recorte original R1 foi preservado em `QF20R-R1-20260112.csv` antes de reiniciar a fita por solicitação do usuário. A posição em aberto no corte não é lucro realizado e não deve ser incluída no total.
- O indicador diagnóstico e a A1 foram compilados no Profit Pro. Nova carteira isolada `QFA1Replay12`, no Simulador e em `[R] WINFUT`, 20R, 1 contrato/máximo 1, pressão/rearme 55/53, alvo 300 pontos, stop 100 pontos e offset 30 ticks. Intrabar, múltiplas atualizações habilitadas, janela 09:01–09:30. R1 preservada e pausada. A trava +R$70/−R$40 fica fora desta comparação e será avaliada separadamente.
- A [revisão do Chat](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7789498051) confirma o recorte anterior e pede validar a agressão no Times & Trades e conciliar ordens OCO. A lista de operações da A1, a disponibilidade da agressão e seu P&L neste corte continuam sem validação nesta revisão.

- A sessão 12/01/2026 foi iniciada às 08:55 (relógio da fita). A1 apareceu como `Running` às 09:00:26 de mercado em 3×, antes da janela autorizada de entradas às 09:01; R1 continuou pausada. Registrar essa diferença de ativação frente ao recorte da R1 ao interpretar a comparação.
- [Revisão adicional do Céu](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7789589013) lida após a ativação. Reforça que reduzir reentradas é hipótese distinta de lucro; manter Y2, MT5 e a trava diária fora desta rodada. Sem promoção com este teste.

### Resultado A1 — Replay 12/01/2026, WINFUT 20R

- Bastion precisou de reconexão, sem reinício. Corte efetivo **09:33:26** no relógio do Replay, fita pausada a 3×. A janela configurada era 09:01–09:30. O corte passou de 09:24:44 e do teto pretendido de 09:30; não tratar o saldo final como comparação de janelas iguais. R1 permaneceu pausada e não se encerrou nem se reiniciou a fita.
- Carteira de simulação `QFA1Replay12`: **1 compra fechada, 0 posição aberta**, 1 contrato, 09:11:37 → 09:30:00 (18m23s), 165.575 → 165.475, −100 pts, **−R$20,00 bruto; −R$20,51 líquido recalculado a R$0,51 ida e volta; −R$21,00 no Profit com R$1,00 de custo**. Nenhuma reentrada observada; uma única operação não valida a regra de rearme.
- Lista de ordens da carteira: compra executada (ClOrdID final 1263); venda executada a 165.475 (final 1265); venda-alvo a 165.875 cancelada sem preenchimento (final 1266). Isso comprova os estados dessas três ordens e é compatível com a saída protetiva cancelando a irmã. O log detalhado de vínculo/causa não foi obtido; não atribuir automaticamente a saída ao horário nem declarar OCO nativa validada integralmente.
- Comparação no corte comum 09:24:44: A1 tinha 1 entrada ainda aberta e zero fechadas. R1 tinha 2 entradas, uma fechada em −R$20 bruto e outra aberta desde 09:11:37. A entrada anterior da R1 (09:02:59) não apareceu na A1. A ativação não foi no mesmo instante; sem log de vetos e conciliação da agressão com Times & Trades, não atribuir a diferença ao filtro nem usar o resultado como evidência de vantagem ou rentabilidade.
- Evidência no servidor: `QF20R-A1-20260112.csv`, 385 bytes, SHA-256 `228924ddfbc2401d529dd5b3eea01adec982572bbb7edfec400143848f94ef92`. CSV original R1 preservado. Não mexi no MT5, no robô original nem na main. Trava +R$70/−R$40 ainda separada.

### R1 com trava financeira diária (experimento separado)

- Cópia `QFR1Meta70Stop40` salva no Simulador, `[R] WINFUT`, 20 Renko, 1/1, estratégia `Pressao20RFiltroR1` e parâmetros originais. Resumo do Profit confirmou objetivo R$70,00 e limite R$40,00. Configurado **pausar e zerar** em ambos; original e A1 pausadas. Limites próprios da carteira, não da conta. [Documentação da Nelogica](https://ajuda.nelogica.com.br/hc/pt-br/articles/8865257831195-Como-utilizar-a-Automa%C3%A7%C3%A3o-de-Estrat%C3%A9gias).
- Próximo pregão cronológico: 13/01/2026. Teste nativo deve anotar gatilho, horários, saldo bruto, custo do Profit, simulação com custo R$0,51 ida e volta, posição e ordens após gatilho. Gatilho de perda não garante fechamento exatamente em −R$40; não presumir a base (financeiro em aberto/realizado/custos) sem evidência.

- **13/01/2026 (Replay a 3×):** fita pausada às 09:30:27; 1 compra, 1 contrato, 165.465 → 165.365, stop da operação (gatilho 165.365, limite 165.215, alvo 165.765 cancelado). Evento de saída 09:04:30, entrada em torno de 09:03. −R$20 bruto; −R$21 líquido no Profit; −R$20,51 a R$0,51 por contrato. Sem posição e sem ordens no corte. Não atingiu +R$70 nem −R$40 e não houve pausa financeira: esta fita não valida disparo da trava. Exportação `QF20R-R1-RISCO-20260113.csv` confirmada pelo Profit. Original e A1 pausadas.

### Novo protocolo: janeiro em ordem, sem recorte às 09h30

O resultado de 13/01 acima é um recorte separado. Por solicitação do usuário, a nova sequência voltou a 02/01 (primeiro pregão testado no mês), mantendo início às 09:01 e estendendo a janela até o fim da fita (23:59 no painel), sem pausa às 09:30. Duas carteiras Sim do `[R] WINFUT` 20R, 1/1, em 3×: `QFR1Meta70Stop40` (+R$70/−R$40) e `QFA1Meta60Stop40` (+R$60/−R$40), com a opção de zerar e pausar nos dois limites por carteira. Ambas confirmadas em execução antes das 09:01 da fita de 02/01. Originais mantidas pausadas. A fita só troca depois de ambas concluídas e com evidência preservada; metas diferentes impedem atribuir o resultado somente à diferença de sinal. Resultados ainda pendentes.

### 02/01/2026 — as duas metas dispararam no Profit

Fita pausada às 09:22:57, após as duas pausas de risco anteriores. Ambas ficaram sem posição; eventos registraram o cancelamento das ordens de proteção que sobraram.

| Carteira | Operações fechadas | Compra: entrada → saída | Venda: entrada → saída | Bruto | Líquido Profit | Líquido a R$0,51/op. |
|---|---:|---|---|---:|---:|---:|
| R1 | 2, ambas positivas no bruto | 164.435 → 164.735 (+R$60) | 164.415 → 164.360 (+R$11) | R$71,00 | R$69,00 | R$69,98 |
| A1 | 2, ambas positivas no bruto | 164.435 → 164.735 (+R$60) | 164.255 → 164.250 (+R$1) | R$61,00 | R$59,00 | R$59,98 |

R1: evento `Gain objective reached` e zeragem 09:09:31. A1: evento 09:11:47, zeragem 09:11:48. Cada operação foi de 1 contrato; custo exibido pelo Profit R$2,00 por carteira para as duas operações. Após esses custos, a segunda operação da A1 fica no zero, não é um segundo ganho líquido pelo custo do painel. Total bruto R$132,00 e líquido de R$128,00 no painel ou R$129,96 ao custo de R$0,51. Dois CSVs exportados com confirmação: `QF20R-R1-RISCO-FITA-20260102.csv` e `QF20R-A1-RISCO-FITA-20260102.csv`. O gatilho de meta e o resultado final são coisas distintas. Nenhum teste do stop diário neste dia. Não é evidência de rentabilidade nem A/B isolado.

- Conferência dos CSVs: a compra foi das 09:01:28 às 09:05:32 nas duas carteiras. Venda da R1 das 09:08:36 às 09:09:31. Venda da A1 das 09:11:35 às 09:11:48. SHA-256 R1 `a97ce67641a98d4738840809dbff6ac25e69397fc7a16c2559ae0bfab0c394a6`; A1 `f072c933b04df098a742fe67487a9f8b86e133cb3311a91ed211f2caea91af12`.
- **05/01:** próxima fita carregada às 08:55; ambas as carteiras de risco em execução e saldos zerados antes de 09:01 de mercado. 3× confirmado. Sem corte 09:30; resultados pendentes.

### 05/01/2026 — stop diário nas duas carteiras

Profit Pro Simulador, Replay [R] WINFUT 20R a 3×, um contrato, sem corte 09:30. Os dois CSVs registraram os mesmos lados, horários exportados e preços (uma diferença de 1 s na coluna de duração da terceira operação).

| Lado | Entrada (CSV) | Saída (CSV) | Preço entrada → saída | Bruto por carteira |
|---|---|---|---|---:|
| Venda | 09:03:47 | 09:05:11 | 163.255 → 163.355 | −R$20,00 |
| Venda | 09:07:37 | 09:11:50 | 163.295 → 162.995 | +R$60,00 |
| Venda | 09:16:44 | 09:17:20 | 162.805 → 162.905 | −R$20,00 |
| Compra | 09:20:40 | 09:23:12 | 163.285 → 163.185 | −R$20,00 |
| Compra | 09:34:08 | 09:41:14 | 163.550 → 163.450 | −R$20,00 |
| Venda | 09:42:33 | 09:43:06 | 163.290 → 163.375 | −R$17,00 |

- **Por carteira:** 6 operações (4 vendas / 2 compras), 1 ganho, 5 perdas, nenhum empate (16,67% de acerto). Ganhos R$60, perdas R$97, bruto −R$37; custos do Profit R$6, líquido −R$43. Recalculado a R$0,51 por contrato ida e volta: −R$40,06.
- As duas atingiram a trava de perda às 09:43:06 pelo log; a atualização de posição, o preenchimento de saída e o cancelamento das ordens de proteção apareceram às 09:43:07. O CSV marca a saída final às 09:43:06. Nenhuma posição remanescente. A trava é um gatilho, não garantia de perda final exata. A fita foi pausada às 09:49:44, depois das duas travas.
- Na A1, o log mostrou aviso de stop acima do mercado às 09:23:13 da fita; houve saída registrada em 163.185. Não se conclui só pelo aviso que uma posição ficou desprotegida.
- SHA-256 dos arquivos: R1 `C5C7D775D224BC27CA0DAB93196D23C5F63787804ABB94B225F820712179EF7D`; A1 `D14CE951C410CA2AA237FF30A2F97A38D16128028409AB1950DA183A4F3F581F`.
- **06/01:** as duas carteiras foram armadas antes de 09:01 da fita, saldos zerados e 3× confirmado. Resultado pendente. Sem ordens reais; duas metas diferentes não constituem A/B isolado.

### 06/01/2026 — A1 na meta; R1 encerrada manualmente

Replay do WINFUT 20R no Simulador, a 3×, um contrato por operação, sem corte às 09:30. O replay foi pausado às 10:42:40 da fita a pedido do usuário. A R1 estava sem posição ou ordens abertas e não atingiu meta nem stop até esse ponto. A A1 entrou em pausa por meta às 09:06:17 (log); o preenchimento de saída está às 09:06:18. Posição zerada e proteções canceladas.

| Carteira | Lado | Entrada | Saída | Preços | Bruto |
|---|---|---|---|---|---:|
| R1 e A1 (uma em cada) | Compra | 09:03:07 | 09:05:24 | 164.575 → 164.875 | +R$60,00 por carteira |
| R1 | Compra | 09:06:13 | 09:06:24 | 164.815 → 164.715 | −R$20,00 |
| A1 | Compra | 09:06:13 | 09:06:18 | 164.815 → 164.810 | −R$1,00 |

- R1: 2 operações, 1 ganho e 1 perda; +R$40 bruto, R$2 em custos, +R$38 líquido no Profit, +R$38,98 reestimado.
- A1: 2 operações, 1 ganho e 1 perda; +R$59 bruto, R$2 em custos, +R$57 líquido no Profit, +R$57,98 reestimado.
- SHA-256 dos CSVs: R1 `11E26B38E7AA7453BCB7FBC717509865FB6EC636EDBDA15D80D57BDFBFA53973`; A1 `B015FB878255304F1397F12064F513BF4ADDC6723CF7F9EE34ED0889AFECB9F8`.

### Consolidado inicial (02/01, 05/01 e 06/01)

| Carteira | Operações | Bruto | Custo Profit | Líquido Profit | Líquido reestimado (R$0,51 ida e volta) | Encerramentos |
|---|---:|---:|---:|---:|---:|---|
| R1 | 10 | +R$74,00 | R$10,00 | +R$64,00 | +R$68,90 | 1 meta, 1 stop, 1 manual |
| A1 | 10 | +R$83,00 | R$10,00 | +R$73,00 | +R$77,90 | 2 metas, 1 stop |

No líquido do Profit: R1 4 ganhos e 6 perdas; A1 3 ganhos, 6 perdas e 1 empate. A R1 tem uma sessão truncada manualmente e as metas são diferentes; esta amostra não prova superioridade de uma carteira nem valida rentabilidade futura.


### Replay de 07/01/2026 — R1 e A1 sem proteção 40/20

[R] WINFUT 20R, Simulador 3×, 1 contrato por carteira, sem corte às 09:30. Ao tocar o limite diário de R$40 de perda, ambas pausaram e zeraram às 09:33:26 no painel de eventos; houve cancelamento da ordem remanescente. O CSV marca a última execução às 09:33:25. Não ficaram posições nem ordens pendentes.

| Carteira | Lado | Entrada (fita) | Saída (fita) | Preço entrada → saída | Bruto por carteira |
|---|---|---|---|---|---:|
| R1 e A1 | Venda | 09:04:12 | 09:20:19 | 165.950 → 166.050 | −R$20,00 |
| R1 e A1 | Compra | 09:30:12 | 09:33:25 | 165.975 → 165.875 | −R$20,00 |

Por carteira: 2 operações, 0 ganhos, 2 perdas, 0 empates; −R$40,00 bruto, R$2,00 de custos e **−R$42,00 líquido no Profit**. Com custo hipotético de R$0,51 por ida e volta, −R$41,02. O pico flutuante de aproximadamente +R$47 na primeira posição foi observado pelo usuário e não consta nos extratos; não é lucro realizado nem prova de execução alternativa.

SHA-256 dos CSVs exportados: R1 `7878A423D3375316AE901B3D779FA6CE5724BAC92EAA3E2518B7293708A52C67`; A1 `BB688F874BD7BA9EB9E693C57162BE371CF12931E7ADBBFCB519B6F0A8100504`.

**Experimento separado:** [R1 40/20](QF_PRESSAO_BOOK_WIN_RENKO20_R1_PROTECAO40_20.ntsl) e [A1 40/20](QF_PRESSAO_BOOK_WIN_RENKO20_A1_PROTECAO40_20.ntsl), originais intactos. Arquivos preparados, ainda não validados no compilador/replay. Para cada estratégia, comparar com ela própria na mesma fita e com mesmos custos/limites. A modificação precisa ser observada intratijolo, incluindo cancelamento/substituição e execução efetiva. Não inferir fills a partir do pico ou de OHLC.


### Reexecução de 07/01/2026 — R1 original × R1 com Auto Breakeven nativo

[R] WINFUT 20R no Simulador do Profit Pro, replay 3×, 1 contrato, ambas iniciadas antes de 09:01. Mesma lógica de entrada, sem corte às 09:30 e com parâmetros diários de +R$70 / −R$40. O controle manteve as saídas NTSL. A cópia usou OCO nativa do Profit (alvo 60 ticks, stop inicial 20, offset 30, 100%) e Auto Breakeven nativo (gatilho +40 ticks, reposicionamento para +20 ticks, sem trailing). A OCO nativa substitui as saídas NTSL; portanto este não é um teste isolado da proteção. Não confundir com a rodada R1/A1 acima.

| Versão | Lado | Entrada (fita) | Saída (fita) | Preço entrada → saída | Bruto |
|---|---|---|---|---|---:|
| Original | Venda | 09:04:12 | 09:20:19 | 165.945 → 166.045 | −R$20 |
| Original | Compra | 09:30:12 | 09:33:25 | 165.980 → 165.880 | −R$20 |
| OCO + Auto Breakeven | Venda | 09:04:12 | 09:07:34 | 165.945 → 165.845 | +R$20 |
| OCO + Auto Breakeven | Compra | 09:16:37 | 09:22:55 | 165.965 → 165.865 | −R$20 |
| OCO + Auto Breakeven | Venda | 09:36:01 | 09:41:16 | 165.670 → 165.770 | −R$20 |
| OCO + Auto Breakeven | Compra | 10:07:30 | 10:08:11 | 165.670 → 165.570 | −R$20 |

| Versão | Encerradas (ganhos/perdas) | Bruto | Custos Profit | Líquido Profit | Reestimado a R$0,51 por ida e volta |
|---|---:|---:|---:|---:|---:|
| Original | 2 (0/2) | −R$40 | R$2 | **−R$42,00** | −R$41,02 |
| OCO + Auto Breakeven | 4 (1/3) | −R$40 | R$4 | **−R$44,00** | −R$42,04 |

Ambas pararam no limite de perda, zeradas e sem ordens pendentes. O valor configurado não é garantia de teto líquido. O evento da cópia às 10:08:11 lista o limite de perda e aviso temporário de conexão, com reconexão registrada às 10:08:12. Na primeira venda, o log registra alvo original em 165.645 e gatilho de stop original em 166.045 às 09:04:13.406; a saída de compra foi preenchida em 165.845 às 09:07:34.958, com a outra ordem cancelada na mesma fração de segundo. O resultado é compatível com proteção em +R$20, mas o instante exato do remanejamento do stop não aparece no extrato de eventos consultado. A primeira operação melhorou na cópia, porém a carteira fez mais operações e não terminou com resultado diário melhor. Para isolar seu efeito, comparar OCO nativa idêntica com o recurso ligado e desligado em outras fitas.

CSV das operações, SHA-256: original `C0DDA4CB9B9BD866FDA3F55254D18655ACA4993139D97924DC12E5448349DE09`; OCO + proteção `8F134953DEC55D13CA763BF57B5D20F18295FA5B3B2D7078AA999A367C033E57`. Extrato final de eventos preservado na VM, SHA-256 `C78B5B4A4CD5FBE02EE11306B60DD3289AC4A168ACA61EB41012E0C54795E121`. Próximo replay: 08/01/2026, as duas carteiras confirmadas ativas e sem posição antes de 08:56 da fita, a 3×. Nenhuma ordem real.


### Replay de 08/01/2026 — R1 original × R1 com Auto Breakeven nativo

Mesma configuração de 07/01: [R] WINFUT 20R, Simulador a 3×, 1 contrato por vez e mesma lógica de entrada; sem corte às 09:30. As duas carteiras fizeram duas vendas, ambas perdedoras, e pararam por risco, sem posição nem ordens pendentes.

| Versões | Entrada/saída original (CSV, relógio da fita) | Entrada/saída com OCO (log de execução) | Preços | Bruto por carteira |
|---|---|---|---|---:|
| Ambas, venda 1 | 09:03:51 → 09:04:15 | 09:03:52.570 → 09:04:16.546 | 163.875 → 163.975 | −R$20 |
| Ambas, venda 2 | 09:13:00 → 09:15:06 | 09:13:00.224 → 09:15:06.541 | 163.980 → 164.080 | −R$20 |

Por carteira: **−R$40 bruto, R$2 de custos e −R$42 líquidos no Profit** (−R$41,02 no cenário de R$0,51 por ida e volta). Não houve evidência de mudança das saídas nesta fita: o log nativo confirma as duas execuções nos gatilhos dos stops iniciais, 163.975 e 164.080. Não inferimos que o gatilho de proteção tenha sido alcançado ou não a partir dos preenchimentos.

Evidências preservadas: painel de operações por carteira, CSV original com SHA-256 `012DAC331742770BE88A688C821DFDD12398174CC81C220BA4592063F2563008` e log nativo com SHA-256 `98171A59C2231BEB16A1F3E1C217C607A962336FB9BC41496164B9191EB4DE10`. O log nativo também contém o replay anterior e foi filtrado pela data desta sessão. Não foi isolado um CSV separado das operações da cópia; seus preenchimentos foram confirmados no painel e no log. As duas versões já iniciaram 09/01, zeradas antes de 08:56 da fita e a 3×. Nenhuma ordem real.

### 09/01/2026: R1 original × saída nativa com Auto Breakeven 40/20

Simulador Profit, [R] WINFUT 20R, 1 contrato, 3×, meta diária R$70 e perda-limite R$40, sem corte às 09:30. Ambas pausaram por risco, sem posição ou ordens pendentes.

| Versão | Lado | Entrada → saída (horário do extrato) | Preço entrada → saída | Bruto |
|---|---|---|---|---:|
| Original | Compra | 09:01:01 → 09:01:07 | 165.590 → 165.490 | −R$20 |
| Original | Venda | 09:01:52 → 09:01:56 | 165.275 → 165.375 | −R$20 |
| Nativa 40/20 | Compra | 09:00:58 → 09:01:07 | 165.590 → 165.490 | −R$20 |
| Nativa 40/20 | Venda | 09:01:52 → 09:01:56 | 165.275 → 165.375 | −R$20 |

Cada carteira: **2 operações, 0 ganhos, −R$40 bruto, R$2 de custos, −R$42 líquido no Profit** (−R$41,02 no cenário R$0,51 por contrato fechado). O log nativo confirmou saídas aos preços dos stops iniciais e bloqueio por perda às 09:01:57.079; não mostrou alteração de stop entre os eventos revisados. Os horários do log não são os mesmos campos do extrato: na compra o log de preenchimento marcou 09:01:02.104 e 09:01:07.735; na venda, 09:01:53.338 e 09:01:57.073. Não tratar a diferença como latência.

Evidências no servidor: extrato original `R1A0109.csv` SHA-256 `FDD8CD867C89B10305F3280DC8D5E2C5AAA4A9B9DBB59EDA5545EB71C8C5305B`; extrato nativo `R1B0109.csv` SHA-256 `D21A5DB9EBA3EFD0B5CB448291725428C1CE770F177B57D30D440B92046EB7C4`; eventos nativos `R1E0109.csv` SHA-256 `0F191A346CDD16E81BFF859258C02DF17528BF2D70D1687F72C250FE7C06F65F`.

Acumulado dos três pregões arquivados (07, 08 e 09/01): original 6 operações, −R$120 bruto, −R$126 líquido Profit e −R$123,06 no cenário R$0,51; nativa 8 operações, −R$120 bruto, −R$128 líquido Profit e −R$124,08 no cenário. O modo de execução da saída também muda: esses resultados não isolam o efeito do Auto Breakeven. Iniciado 12/01 com as duas versões zeradas antes de 08:56 da fita e a 3×. Nenhuma ordem real.

### 12/01/2026: R1 original × saída nativa com Auto Breakeven 40/20

Simulador, [R] WINFUT 20R, 1 contrato, 3×, meta de R$70, limite de perda de R$40, sem corte às 09:30. Ambas pausaram por risco e acabaram sem posições ou ordens.

| Versão | Operações (ganhos/perdas) | Bruto | Custos Profit | Líquido Profit | Líquido a R$0,51 | Motivo |
|---|---:|---:|---:|---:|---:|---|
| Original | 2 (0/2) | −R$40 | R$2 | −R$42 | −R$41,02 | Limite de perda |
| Nativa 40/20 | 8 (4/4) | +R$79 | R$8 | +R$71 | +R$74,92 | Meta atingida, 10:42:24.291 |

| Versão | Lado | Horário de entrada → saída (extrato) | Preço de entrada → saída | Bruto |
|---|---|---|---|---:|
| Ambas | Venda | 09:05:06 → 09:10:00 | 165.285 → 165.385 | −R$20 cada |
| Original | Compra | 09:11:37 → 09:31:58 | 165.545 → 165.445 | −R$20 |
| Nativa | Compra | 09:11:37 → 09:18:05 | 165.545 → 165.645 | +R$20 |
| Nativa | Venda | 09:30:00 → 09:33:37 | 165.465 → 165.565 | −R$20 |
| Nativa | Venda | 09:54:53 → 10:00:07 | 165.110 → 164.810 | +R$60 |
| Nativa | Venda | 10:11:35 → 10:11:56 | 164.825 → 164.925 | −R$20 |
| Nativa | Venda | 10:15:18 → 10:17:18 | 164.825 → 164.925 | −R$20 |
| Nativa | Venda | 10:21:31 → 10:27:23 | 165.135 → 164.835 | +R$60 |
| Nativa | Venda | 10:40:39 → 10:42:24 | 164.925 → 164.830 | +R$19 |

Na segunda operação, a mesma compra terminou a +R$20 bruto na versão protegida e a −R$20 na original. O log nativo registrou stop inicial 165.445, alvo inicial 165.845, execução em 165.645 e cancelamento da ordem irmã. Isso é compatível com a proteção de +20 ticks, mas o evento explícito de alteração não apareceu no trecho conferido. A última saída, +R$19, foi pela zeragem ligada à meta: o log registrou desativação às 10:42:24.291, cancelamento das duas ordens OCO e posição −1 → 0. Não contar essa saída como breakeven. A diferença de R$113 líquidos neste dia não isola a proteção; o motor de saída também muda.

Evidências na VM, SHA-256: `R1A0112.csv` `3511E18B3C73B130916D7AF324BA5C1F56E51E5FEC5B1FE6EBE39C1C5612F497`; `R1B0112.csv` `EAFB445F5894E8AEA70B0A6A8C2E683561708FB5F1AF374A994078AF86FA67CA`; `R1E0112.csv` `7BA5A0A98359337602C7FC57081B89090CE55F11CF2094C79D36586CFB9F9CFA`.

Acumulado 07, 08, 09 e 12/01: **original** 8 operações, −R$160 bruto, −R$168 líquido Profit, −R$164,08 a R$0,51; **nativa** 16 operações, −R$41 bruto, −R$57 líquido Profit, −R$49,16 a R$0,51. Ambas ainda negativas apesar da diferença favorável à nativa. O replay de 13/01 iniciou com ambas as versões em execução, zeradas às 08:55:51 de fita e a 3×. Nenhuma ordem real.

### 13/01/2026: ambas atingiram a meta no Replay

Simulador, [R] WINFUT 20R, um contrato, 3×, +R$70/−R$40, sem corte às 09:30. Original e nativa 40/20 pausaram pela meta, sem posição nem ordens pendentes. Em cada versão: **3 operações (2 ganhos, 1 perda), +R$74 bruto, R$3 de custos e +R$71 líquido Profit**. A R$0,51 por contrato fechado: +R$72,47 para cada.

| Lado | Entrada → saída (extratos) | Preço de entrada → saída | Bruto por versão |
|---|---|---|---:|
| Compra | 09:02:59 → 09:04:01 | 165.520 → 165.420 | −R$20 |
| Venda | 09:06:59 → 09:16:06 | 165.280 → 164.980 | +R$60 |
| Venda | 09:20:59 → 09:26:26 | 164.805 → 164.635 | +R$34 |

Os dois extratos coincidiram nos horários registrados, preços e P&L. No log nativo, a zeragem ocorreu às 09:26:26.524 e a desativação por meta às 09:26:27.086. Não houve diferença de resultado nesta fita; a zeragem pela meta não foi contada como saída pelo Auto Breakeven.

Evidências da VM, SHA-256: `R1A0113.csv` `2F039F366A02271EF8EC5E8926C40C502C76773751A1032DE332CDF0BE420CED`; `R1B0113.csv` `864E4A1AC9A24E6444A0BF6711C01639EBBE6A09A10D1EDA2F2F2B73385ED507`; `R1E0113.csv` `1A771B8C4AFFAB1823BA1CC51FF8A5C39BBEB7A07408A52087457AA4BD990151`.

Acumulado de cinco pregões (07, 08, 09, 12, 13/01): **original** 11 operações, −R$86 bruto, −R$97 líquido Profit, −R$91,61 a R$0,51; **nativa** 19 operações, +R$33 bruto, +R$14 líquido Profit, +R$23,31 no mesmo cenário. A amostra é curta e a diferença inclui a mudança de motor de saída, não só o Auto Breakeven. Próxima fita selecionada: 14/01. Nenhuma ordem real.

### 14/01/2026: mesma saída líquida, frequências diferentes

No Simulador, [R] WINFUT 20R, um contrato, 3×, meta +R$70 e limite −R$40, sem corte às 09:30. As duas carteiras pausaram pela meta e terminaram sem posição ou ordens.

| Versão | Operações (ganhos/perdas) | Bruto | Custos no Profit | Líquido no Profit | Cenário a R$0,51 |
|---|---:|---:|---:|---:|---:|
| Original NTSL | 4 (2/2) | +R$71 | R$4 | +R$67 | +R$68,96 |
| OCO nativa 40/20 | 11 (6/5) | +R$78 | R$11 | +R$67 | +R$72,39 |

| Versão | Lado | Entrada → saída (hora do extrato) | Preço de entrada → saída | Bruto |
|---|---|---|---|---:|
| Original | Compra | 08:58:44 → 09:06:21 | 164.050 → 164.350 | +R$60 |
| Original | Compra | 09:13:24 → 09:17:02 | 164.540 → 164.440 | −R$20 |
| Original | Compra | 09:34:10 → 09:39:49 | 164.820 → 164.720 | −R$20 |
| Original | Compra | 09:55:45 → 10:02:15 | 164.810 → 165.065 | +R$51 |
| Nativa | Compra | 09:03:06 → 09:06:21 | 164.050 → 164.350 | +R$60 |
| Nativa | Compra | 09:13:24 → 09:17:02 | 164.540 → 164.440 | −R$20 |
| Nativa | Compra | 09:34:10 → 09:39:45 | 164.845 → 164.745 | −R$20 |
| Nativa | Compra | 09:55:45 → 09:59:23 | 164.810 → 164.910 | +R$20 |
| Nativa | Compra | 10:04:13 → 10:05:46 | 164.880 → 164.780 | −R$20 |
| Nativa | Compra | 10:20:58 → 10:21:29 | 165.055 → 164.955 | −R$20 |
| Nativa | Compra | 10:23:36 → 10:33:52 | 165.095 → 165.195 | +R$20 |
| Nativa | Compra | 10:38:33 → 10:46:45 | 165.215 → 165.315 | +R$20 |
| Nativa | Compra | 10:54:52 → 10:57:13 | 165.145 → 165.045 | −R$20 |
| Nativa | Venda | 11:07:59 → 11:08:47 | 164.590 → 164.490 | +R$20 |
| Nativa | Compra | 11:30:12 → 11:33:15 | 164.925 → 165.115 | +R$38 |

Na compra de 09:55:45, a versão protegida saiu mais cedo com +R$20, contra +R$51 da original. Os quatro ganhos de R$20 da versão nativa são compatíveis com a proteção; a checagem do log não encontrou o instante de ajuste para atribuí-los isoladamente ao Auto Breakeven. O log registrou a desativação por meta às 11:33:15.099 e a última saída às 11:33:15.576. Os horários da primeira entrada diferem entre os extratos, apesar de preço e saída iguais.

SHA-256: `R1A0114.csv` `D5098AFFF13D0C1BB7FFAC1FACD779948239B942CB220AAC3C37BC171D2FF19D`; `R1B0114.csv` `551C7C9E6C3C17D03BF09906D1B85907942FE83B88E38F3AA6F50CA65BE4FA94`; `R1E0114.csv` `3FCCD868823148D09EE121CA62E2EAFFC23D97ED7C5AAA9799E49582A77DDDF3`.

Acumulado de seis pregões: **original** 15 operações (4 ganhos, 11 perdas), −R$15 bruto, −R$30 líquido Profit, −R$22,65 a R$0,51; **nativa** 30 operações (13 ganhos, 17 perdas), +R$111 bruto, +R$81 líquido Profit, +R$95,70 no mesmo cenário. Metas alcançadas em 2/6 e 3/6, respectivamente. O comparativo não isola o Auto Breakeven, e o dobro de operações da nativa pede atenção a custos e execução. A próxima fita, 15/01, iniciou nas duas carteiras zeradas antes de 08:56 e a 3×. Nenhuma ordem real.

### 15/01/2026: ambas interrompidas pelo limite de perda

No Simulador, [R] WINFUT 20R, um contrato, 3× e mesmos limites, as duas carteiras fizeram **2 compras perdedoras cada**, com preços e horários idênticos nos extratos. Ambas pausaram pelo limite, sem posição ou ordens. Por versão: **−R$40 bruto, R$2 de custos e −R$42 líquido Profit**; a R$0,51 por contrato fechado, −R$41,02.

| Entrada → saída | Preços | Bruto por versão |
|---|---|---:|
| 09:03:01 → 09:03:18 | 166.930 → 166.830 | −R$20 |
| 09:04:44 → 09:05:45 | 167.000 → 166.900 | −R$20 |

O log nativo registra o limite às 09:05:45.244. As duas saídas ocorreram no nível do stop inicial, sem diferença observada entre as versões.

SHA-256 na VM: `R1A0115.csv` `9EF5D8FA9BEB1DC8812421986D7B54E6B067AD7A413C42DF009DCC967E6A35D6`; `R1B0115.csv` `A8273DBA137251273F3BADE54DF6F086605B2E989F74ACD7077C367927C3DAED`; `R1E0115.csv` `6DA8FA8C1F6F488B78C4D96E254340D7F97E7A77A12FF96FAE307300590EB168`.

Acumulado de sete pregões: **original**, 17 operações (4 ganhos, 13 perdas), −R$55 bruto, −R$72 líquido Profit, −R$63,67 a R$0,51; **nativa**, 32 (13 ganhos, 19 perdas), +R$71 bruto, +R$39 líquido Profit, +R$54,68 no mesmo cenário. Metas em 2/7 e 3/7, respectivamente. Ainda não é um teste isolado de Auto Breakeven. A fita de 16/01 iniciou com as duas carteiras em execução, zeradas antes de 08:56 e a 3×. Nenhuma ordem real.

### 16/01/2026: meta da original confirmada; comparativo interrompido

No Simulador [R] WINFUT 20R, 1 contrato e Replay a 3×, a R1 original bateu a meta, zerou e exibiu **+R$65 líquido Profit**. A versão com OCO nativa e Auto Breakeven 40/20 ainda rodava na mesma consulta. Na reconexão seguinte, o Profit já mostrava a fita descarregada, as duas carteiras pausadas e o painel de operações zerado. Não foi possível confirmar a causa do encerramento nem meta/stop da nativa. Os eventos exportados preservaram três entradas e três saídas por versão.

| Versão | Lado | Entrada → saída (horário da fita) | Preços | Bruto |
|---|---|---|---|---:|
| Original | Compra | 09:03:57.324 → 09:15:13.371 | 167.685 → 167.985 | +R$60 |
| Original | Venda | 10:09:53.221 → 10:10:47.800 | 167.380 → 167.480 | −R$20 |
| Original | Venda | 10:55:06.580 → 10:56:41.362 | 166.950 → 166.810 | +R$28 |
| Nativa | Compra | 09:03:57.207 → 09:09:57.144 | 167.685 → 167.785 | +R$20 |
| Nativa | Venda | 10:09:53.221 → 10:10:47.800 | 167.380 → 167.480 | −R$20 |
| Nativa | Venda | 10:55:06.559 → 11:01:19.626 | 166.950 → 166.650 | +R$60 |

- Original: **3 operações (2 ganhos, 1 perda)**, +R$68 bruto, R$3 de custos no painel, +R$65 líquido Profit e +R$66,47 a R$0,51. Meta registrada às 10:56:40.873.
- Nativa: **3 operações identificadas (2 ganhos, 1 perda)**, +R$60 bruto, **+R$57 estimados** a R$1 por operação ou **+R$58,47 recalculados** a R$0,51. Não são saldos finais do painel. A primeira saída de +R$20 é compatível com a proteção; não comprova isoladamente seu efeito.
- Evidência: eventos exportados e conferidos por SHA-256: original `R1F0116.csv` `D9B4DAB138ADED9C9A3B6AD356B3D57B5C465B1641F65AF1637254E3ED117DC2`; nativa `R1E0116.csv` `CA10F3038026DC11C7C94E2FA8991D9D05203DC5E808622A808EF7E9BA59E10F`.
- A data fica **fora do acumulado pareado de pregões completos**. Nenhuma ordem real.

### 19/01/2026: ambas atingiram o limite de perda

Replay no Simulador, [R] WINFUT 20R, 1 contrato, 3×. Ambas ficaram **Paused/Risk e zeradas, sem ordens**, após **2 operações perdedoras cada**. Em cada versão: **−R$40 bruto, R$2 de custos e −R$42 líquido Profit**, ou −R$41,02 a R$0,51 por contrato fechado.

| Versão | Lado | Entrada → saída (horário da fita) | Preços | Bruto |
|---|---|---|---|---:|
| Original | Compra | 09:01:04.973 → 09:01:39.215 | 166.115 → 166.015 | −R$20 |
| Original | Venda | 09:02:24.737 → 09:02:45.974 | 165.730 → 165.830 | −R$20 |
| Nativa | Compra | 09:01:05.111 → 09:01:39.215 | 166.115 → 166.015 | −R$20 |
| Nativa | Venda | 09:02:24.905 → 09:02:45.938 | 165.730 → 165.830 | −R$20 |

Preços idênticos e saídas no stop inicial. O limite de perda foi registrado às 09:02:45.977 na original e às 09:02:45.944 na nativa. Evidência: painel da automação e CSVs de eventos, pois o Perfil de Desempenho da versão nativa não mostrou as operações nessa consulta. SHA-256: `R1F0119.csv` `468F1521EC8BD194BF5B8D0930440CD8DC42CE8A641B37B7E7F559BA633C192E`; `R1E0119.csv` `8176F0AF0B08D0E30249FC8F80CCF21C4111D1000B63D1BCC88051F9A4F68E37`.

**Acumulado de 8 pregões completos, excluindo 16/01:** original, 19 operações (4 ganhos, 15 perdas), −R$95 bruto, −R$114 líquido Profit, −R$104,69 a R$0,51; nativa, 34 (13 ganhos, 21 perdas), +R$31 bruto, −R$3 líquido Profit, +R$13,66 a R$0,51. Metas: 2/8 original e 3/8 nativa. A diferença não isola o Auto Breakeven. A fita de 20/01 começou com ambas as versões zeradas e a 3× antes da abertura. Nenhuma ordem real.

### 20/01/2026: ambas atingiram o limite de perda

Replay no Simulador, [R] WINFUT 20R, um contrato, 3×. Ambas ficaram Paused/Risk, zeradas e sem ordens pendentes, com **2 operações, ambas perdedoras** por versão: **−R$40 bruto, −R$42 líquido Profit**, ou **−R$41,02** no cenário de R$0,51 por contrato fechado.

| Versão | Lado | Entrada → saída (relógio da fita) | Preços | Bruto |
|---|---|---|---|---:|
| Original | Venda | 09:01:23.382 → 09:02:43.897 | 165.605 → 165.705 | −R$20 |
| Original | Compra | 09:03:29.623 → 09:03:58.095 | 166.005 → 165.905 | −R$20 |
| Nativa | Venda | 09:01:23.316 → 09:02:43.897 | 165.605 → 165.705 | −R$20 |
| Nativa | Compra | 09:03:29.623 → 09:03:58.095 | 166.005 → 165.905 | −R$20 |

Os dois pares de preços foram idênticos; nenhuma saída favorável atribuível à proteção neste pregão. Limite registrado às 09:03:58.005 na original e 09:03:57.981 na nativa. Evidência: painel e eventos exportados; SHA-256 da original `R1F0120.csv` `A5FB6008F9A783DEE9687E3888D5DB05D3620483522F4384BF492E71B51C41F8`; nativa `R1E0120.csv` `7F52EF272D1372B516ECE9210961677ED52821F417B4EB867D5095E3BAEB5FCF`. Nenhuma ordem real.

**Acumulado de 9 pregões completos, excluindo 16/01:** original, 21 operações (4 ganhos, 17 perdas), −R$135 bruto, −R$156 líquido Profit e −R$145,71 a R$0,51; nativa, 36 operações (13 ganhos, 23 perdas), −R$9 bruto, −R$45 líquido Profit e −R$27,36 a R$0,51. Metas: 2/9 original e 3/9 nativa. A comparação ainda não isola o Auto Breakeven.
