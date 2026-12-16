# Playbook — Robôs Profit a partir dos canais Clube do Robô Trader e Trade e Ações

Data: 2026-12-16. Fontes públicas indicadas por Dejair:
- Clube do Robô Trader (@clubedorobo, Danilo Leandro): https://youtube.com/@clubedorobo
- Trade e Ações (@tradeeacoes, Edgard Matos): https://youtube.com/@tradeeacoes
- Notas prévias: `CANAIS_YOUTUBE_ESTRATEGIAS.md`

> Regra de uso: aprender conceitos e montar hipóteses próprias. Não copiar código protegido/pago, packs, nem indicadores autorais fechados (039, Reverse Market, VolaX etc.). Resultado mostrado em vídeo não é evidência de lucro. Tudo aqui é pesquisa/simulação; conta real só após validação robusta e decisão do Dejair.

## 1. O que cada canal ensina (síntese)

### Clube do Robô Trader — Danilo Leandro
Foco: construir robô no Profit/Vector/BlackArrow em NTSL, passo a passo.
Temas identificados: Estocástico Lento, Stop ATR + otimização, Fimathe (Marcelo Ferreira), Trap Stormer com OCO, RSI+EMA+HiLo, MACD, HiLo Activator, Setup 9.1 Larry Williams/Palex, Pássaro Mágico (SAR Parabólico, exemplo M5).
Lição aproveitável: transformar setup visual em regra objetiva — condição de entrada, momento de verificar (fechamento da barra), saída, stop, horário e parâmetros — antes de codar.

### Trade e Ações — Edgard Matos
Foco: robôs no Profit com IA, backtest, gestão diária e acompanhamento de vários robôs.
Temas: série “1 Trader VS 9 Robôs”, scalper por medidor de pressão, robô com Bandas de Bollinger, alvos/stops diários, média deslocada otimizada, risco-retorno 3:1.
Lição aproveitável: gestão dura (meta/perda diária, máximo de trades, horário, pausa) e medir acerto/drawdown por robô, sem misturar estratégias.

## 2. Como montar um robô NTSL (estrutura padrão QuantumFlow)

Estrutura que já compilou no Profit instalado (L3/L6):
1. `input` — parâmetros: `HabilitarSimulador(False)` (trava), `AtivoQF` 1=WIN/2=WDO (nunca `Ativo`, nome reservado), contratos, máximo de operações/dia, perda máxima diária, horizonte, tick/gain/stop/folga por ativo, parâmetros do setup, `InicioQF/FimEntradas/Zerar`.
2. `var` — séries e estado: sinal, trades do dia, resultado estimado do dia, última barra de ordem, posição anterior.
3. `begin` — ler barras fechadas `[1]`, `[2]` (causal, sem olhar a barra atual para sinal), calcular indicadores, definir `sinal` 1/-1/0, plotar diagnóstico.
4. Gestão — reset diário, detectar abertura/fechamento de posição, perda diária estimada.
5. Execução só se `HabilitarSimulador`: zerar fora do horário/perda, saída por tempo, alvo `SellToCoverLimit/BuyToCoverLimit`, stop `SellToCoverStop/BuyToCoverStop` com folga, entrada `BuyAtMarket/SellShortAtMarket` uma vez por barra, sem posição e sem ordens pendentes.

Cuidados aprendidos na prática:
- Sinal em barra fechada; entrada na barra seguinte. OHLC pode dar fill além do limite — Replay/tick é a verdade de execução (lição L6/L3).
- Parâmetro dessincronizado contamina resultado: conferir rótulo da instância antes de registrar número.
- Histórico carregado incompleto muda o resultado: esperar carregar e conferir “Evaluated Interval”.
- Custo no Profit: `Cost per contract` cobra por lado; para WIN R$1/trade usar 0,50. WDO R$2,40/trade usar 1,20.
- Tick by Tick pode estar bloqueado no plano; OHLC é aproximação.

## 3. Gestão de risco padrão (todas as candidatas)
- 1 contrato, uma posição por vez, máximo 3 operações/dia.
- Perda máxima diária estimada R$250; flat 14:00 (horário SP no código atual 915/1345/1400 — conferir fuso do gráfico).
- Horizonte máximo 60 min (M5 = 12 barras).
- Gain/stop pré-registrados por ativo; grade curta→longa sem otimizar no período de validação.
- Pausa após perda diária; sem martingale, sem aumentar contrato para recuperar.

## 4. Backtest e otimização sem autoengano
- M5 principal (M1 pega muita operação falsa — Dejair, 2026-12-16); Renko descartado por ele.
- Mínimo 6 meses; preferir pré-setembro para seleção, pós-setembro regime separado; meses separados + holdout cronológico intocado.
- WIN e WDO separados; contratos/vencimentos registrados, sem emendar sem anotar roll.
- Custos WIN R$1/trade, WDO R$2,40/trade; slippage 1 tick/perna, sensibilidade 0/2.
- Métricas: líquido após custos, PF, trades, acerto, DD intra-day e trade-to-trade, maior perda, meses positivos, dependência de poucos trades.
- Otimizador do Profit (Ultra/Premium) só com grade pequena pré-registrada; vencedor por lucro máximo em milhares de cenários é overfit até prova em holdout.
- Replay/simulação só para candidata que sobreviver a custos + slip2 + subperíodos; comparar trade a trade.

## 5. Candidatas criadas (youtube/)
### Y1 — Setup 9.1 EMA9 M5
Arquivo: `youtube/QF_Y1_Setup91_EMA9_M5_WIN_WDO.ntsl`
Regra genérica: EMA9 vinha caindo e virou para cima no candle de sinal `[2]`; confirmação `[1]` fechou acima da máxima do candle de sinal; filtro opcional preço acima EMA50. Venda espelhada.
Diferença da versão clássica: clássico deixa ordem pendente no rompimento da máxima e stop na mínima do sinal, saída na virada da média. Aqui, para causalidade OHLC, confirmação por fechamento e gain/stop fixos parametrizados. Testar também variante stop na mínima do sinal depois.
Parâmetros: PeriodoEMA 9, PeriodoTendencia 50, gain/stop WIN 300/150, WDO 15/7,5.
Alerta: teste público longo do 9.1 no WIN foi negativo sem custos; tratar como hipótese fraca até prova própria.

### Y2 — Estocástico Lento + EMA50 M5
Arquivo: `youtube/QF_Y2_EstocasticoLento_EMA50_M5_WIN_WDO.ntsl`
Regra: compra só acima da EMA50 quando SlowK sai de sobrevenda (cruza 20 para cima) e está acima do SlowD; venda espelhada abaixo da EMA50 saindo de sobrecompra (80).
Cálculo manual %K 14 suavizado 3/3, sem depender de assinatura de função da versão instalada.
Parâmetros: PeriodoEstocastico 14, Suavizacao 3 (fixa no cálculo), EMA50, níveis 20/80.

### Y3 — Fimathe simplificado M5
Arquivo: `youtube/QF_Y3_FimatheSimplificado_M5_WIN_WDO.ntsl`
Regra simplificada própria: canal de abertura = máxima/mínima das primeiras 4 barras M5 a partir de 09:15; um único rompimento por dia confirmado por fechamento fora do canal; alvo = 1× altura do canal, stop = 0,5× altura; canal válido entre 20 e 120 ticks.
Não é a Fimathe completa (ciclos, zona neutra, subciclo, H1/M15); é hipótese de rompimento de canal de abertura para testar.

## 6. Ordem de teste sugerida
1. Y1, Y2, Y3 em M5 WIN, ≥6 meses, slip1, custos, meses separados.
2. Sobreviventes: slip0/2, WDO, holdout, Replay dia com trade.
3. Só depois: Stop ATR como gestão alternativa e Bollinger continuação/reversão separadas.
4. Pressão/agressão por último, com validação Replay obrigatória.

## 7. Fontes públicas consultadas
- https://blog.autotraders.com.br/autor/danilo-leandro
- https://blog.autotraders.com.br/artigo/robo-fimathe-no-profit-e-blackarrow-medias-moveis-e-cuidados-0j7kuxokijk
- https://blog.autotraders.com.br/artigo/como-transformar-o-estocastico-lento-em-regras-para-um-robo-trader-an1pngsjjeq
- https://www.capitalizeinvest.com.br/blog/setup-9-1-funciona-mini-indice/
- https://ajuda.nelogica.com.br/hc/pt-br/articles/8865257831195-Como-utilizar-a-Automa%C3%A7%C3%A3o-de-Estrat%C3%A9gias
- https://ajuda.nelogica.com.br/hc/pt-br/articles/16581853076507-Otimiza%C3%A7%C3%A3o-de-Par%C3%A2metros
- https://ajuda.nelogica.com.br/hc/pt-br/articles/12742147789851-Backtest-OHLC

## 8. Catálogo completo de estratégias identificadas nos canais

### Clube do Robô Trader (@clubedorobo, Danilo Leandro)
Método do canal: pegar setup conhecido, escrever regras objetivas, codar NTSL passo a passo no Profit/Vector/BlackArrow, configurar automação, backtest e otimização. Blog associado {autotraders} lista 68 artigos do autor sobre NTSL, backtest, risco e setups (https://blog.autotraders.com.br/autor/danilo-leandro).
- **Estocástico Lento** — sobrevenda/sobrecompra com regra de cruzamento; virou Y2 com filtro EMA50.
- **Stop ATR + otimização** — gestão por volatilidade, não entrada; testar como variante de saída pré-registrada.
- **Fimathe (Marcelo Ferreira)** — canal de abertura/ciclos; virou Y3 simplificado, não a técnica completa.
- **Trap Stormer + OCO** — falso rompimento com ordem OCO (alvo+stop irmãos); hipótese futura: rompimento que volta ao range em 1–2 barras, entrada contra, stop além do extremo.
- **RSI + EMA + HiLo** — direção por EMA/HiLo, gatilho RSI cruzando 50 a favor.
- **MACD** — cruzamento só a favor de EMA longa, histograma confirmando.
- **HiLo Activator** — seguidor de tendência; risco de whipsaw em lateral, exige filtro ADX.
- **Setup 9.1 Larry Williams/Palex** — virou Y1.
- **Pássaro Mágico** — baseado em SAR Parabólico, exemplo M5; entrada na virada do SAR com filtro EMA/ADX.
- **CCI + média** (Clube do Robô #1) — níveis de gatilho CCI parametrizáveis + média móvel, alvo/stop configuráveis.
- Temas de processo: filtro de horário em NTSL, cruzamento de médias, IFR/RSI em NTSL, OCO em NTSL, grid (lógica e riscos — evitar sem prova, grade pode acumular posição contra tendência), tendência vs reversão à média, avaliar robô em conta real vs backtest, erros comuns de iniciantes.

### Trade e Ações (@tradeeacoes, Edgard Matos)
Método do canal: criar robôs no Profit (inclusive com IA gerando NTSL), acompanhar vários robôs, gestão diária dura, backtests de setups WIN/WDO.
- **1 Trader VS 9 Robôs** — acompanhar acerto, drawdown, ajustes e limites por robô, sem misturar estratégias.
- **Scalper por medidor de pressão** — pressão compradora/vendedora em vez de candle; exige Replay/tick.
- **Bollinger** — rompimento/continuação e reversão são hipóteses separadas, nunca misturar.
- **Alvos e stops diários** — meta e perda máxima do dia como trava dura.
- **Média deslocada otimizada** — suporte/resistência dinâmica, pullback com rejeição.
- **Risco-retorno 3:1** — alvo 3× stop estrutural; precisa acerto >25% após custos. Vídeo público: https://www.youtube.com/watch?v=xbFvH_i3rmY
- **IA gerando NTSL** — descrever regra em português e gerar código; código gerado por IA precisa compilar, ser lido e testado igual a código manual. Nunca confiar sem backtest/Replay.
- Indicadores autorais fechados (039, Reverse Market, VolaX) e robôs promovidos: não copiar, não tratar resultado de vídeo/campeonato como evidência.

## 9. Configuração do Profit para robô (checklist da equipe)
1. Confirmar versão/plano: automação, otimizador e Tick by Tick dependem de plano (Tick by Tick bloqueado no plano atual do Dejair; otimizador é recurso Ultra/Premium).
2. Estratégia de Execução no Editor, compilar sem erro, salvar com nome versionado, nunca sobrescrever original.
3. Automação: conta **Trade (Simulation)** conferida visualmente, ativo/contrato, periodicidade, quantidade, posição máxima, atualização de contrato (atenção: contrato pode auto-atualizar, ex. WINZ26→WINZ27 — conferir antes de Replay).
4. Feed Replay é ativo `[R]` separado; automação nascida em BMF não troca para Replay — criar automação no `[R]`.
5. OCO da automação pode sobrescrever saídas do código; para preservar gain/stop do código, não usar OCO externo sem registrar.
6. Horário, zeragem, perda diária e máximo de operações configurados e conferidos no rótulo da instância.
7. Keep me connected marcado; não reiniciar Profit sem necessidade (sessão pode cair e pedir login).

## 10. Otimização sem overfit
- Otimizador testa milhares de cenários: vencedor por lucro máximo é suspeito até prova em holdout intocado.
- Grade pequena e pré-registrada, parâmetros redondos, vizinhança estável (resultado razoável numa faixa, não pico estreito).
- Registrar número de tentativas; quanto mais testes nos mesmos dados, maior a chance de sorte parecer habilidade (data snooping).
- Seleção em período de treino, validação em holdout cronológico, meses separados, pós-setembro como regime separado.
- Uma hipótese por vez; não adicionar filtro para salvar backtest visto.

## 11. Erros comuns (canais + prática QuantumFlow)
- Backtest curto (semanas) tratado como validação; mínimo da equipe: 6 meses.
- M1 com operação falsa demais; M5 é o padrão atual, Renko descartado pelo Dejair.
- Sinal na barra atual (lookahead) em vez de barra fechada.
- Fill OHLC além do limite inflando alvo; Replay/tick decide execução.
- Parâmetro dessincronizado ou histórico incompleto contaminando número registrado.
- Custo esquecido ou cobrado por lado sem perceber; slippage zero.
- Otimizar gain/stop no mesmo período e declarar robusto.
- Aumentar contrato/martingale para recuperar; grid acumulando contra tendência.
- Misturar continuação e reversão na mesma regra; misturar WIN e WDO no mesmo resultado.
- Copiar código/indicador fechado ou confiar em código de IA sem compilar/testar.
- Ativar conta real sem Replay, sem holdout e sem decisão do Dejair.

## 12. Fila de testes da equipe
1. Compilar Y1/Y2/Y3 no Editor; backtest M5 WIN ≥6 meses, slip1, custos, meses separados.
2. Sobreviventes: slip0/2, WDO separado, holdout, Replay dia com trade comparando trade a trade.
3. Variantes pré-registradas: Stop ATR, Bollinger continuação vs reversão, Trap/falso rompimento, SAR, RSI+EMA+HiLo, MACD+EMA.
4. Pressão/agressão só com validação Replay.
5. Publicar código/resultados em branch de trabalho, nunca main; simulação apenas.
