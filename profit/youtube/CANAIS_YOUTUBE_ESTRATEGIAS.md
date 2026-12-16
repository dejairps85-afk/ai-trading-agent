# Canais YouTube — estratégias para testar no Profit (WIN/WDO)

Pesquisa em 2026-12-16 a partir dos links enviados por Dejair:
- Clube do Robô Trader - Profit e Vector da Nelogica: https://youtube.com/@clubedorobo?si=10fuWIbFSrsophoO
- Edgard Matos - Trade e Ações: https://youtube.com/@tradeeacoes?si=5rJaBudi46Th3mBK

> Uso: inspiração de hipóteses públicas. Não copiar código protegido/pago, não baixar pack, não reproduzir indicador autoral fechado (039, Reverse Market, VolaX etc.). Implementar regras genéricas próprias em NTSL e validar. Nenhum resultado de vídeo é evidência de lucro.

## Clube do Robô Trader (Danilo Leandro)

Vídeos/temas identificados na página do canal e buscas públicas:
- “Como Criar ROBÔ TRADER PARA PROFIT utilizando Indicador ESTOCÁSTICO LENTO” — https://www.youtube-nocookie.com/embed/aN1pNGSJjEQ
- “PROFIT ULTRA | Como criar ROBÔ TRADER com STOP ATR e Aplicar a OTIMIZAÇÃO DE PARÂMETROS”
- “ROBÔ FIMATHE GRÁTIS para PROFIT e BLACKARROW NELOGICA | Setup do MARCELO FERREIRA”
- “SETUP TRAP STORMER - FABRÍCIO LORENZ E OGRO - ROBÔ TRADER COM ORDEM OCO”
- “RSI+EMA+HILO EA TRADER for Profit and Black Arrow”
- “MACD TRADER EA for Profit and BlackArrow”
- “HiLo EA BOT Trading for BlackArrow Profit and Vector”
- “SETUP 9.1 Larry Williams e Palex (ROBÔ TRADER PASSO A PASSO)”
- “Como criar o ROBÔ TRADER PÁSSARO MÁGICO no Profit do ZERO” — transcrição pública: https://pickscribe.com/v/XDq8_9IkWWg (ideia baseada em SAR Parabólico, gráfico 5 min no exemplo)

### Hipóteses testáveis (regras genéricas próprias)
1. **Estocástico Lento + tendência** — M5 WIN/WDO: só compra se preço acima EMA50 e estocástico lento cruza para cima saindo de sobrevenda; venda espelhada abaixo EMA50. Stop ATR, alvo 1,5–2x stop, flat horário.
2. **Stop ATR / alvo ATR** — não é entrada, é gestão: aplicar às candidatas L3/L6 e às novas; stop = k×ATR14, alvo = m×ATR14, com k/m pré-registrados, sem otimizar no mesmo período de validação.
3. **Fimathe simplificado** — sequência de 4 candles forma canal C1, candle C2 de confirmação, entrada no rompimento. Testar M5, um trade por rompimento, stop no extremo oposto do canal.
4. **Trap / falso rompimento** — rompimento de máxima/mínima recente que volta para dentro do range em 1–2 candles; entrada contra o rompimento, stop além do extremo, alvo no meio/oposto do range.
5. **RSI + EMA + HiLo** — direção pelo HiLo/EMA, gatilho RSI cruzando 50 a favor, evitar RSI extremo contra. M5.
6. **MACD cruzamento + filtro EMA longa** — cruzamento MACD só a favor da EMA50/200; histograma crescente.
7. **HiLo Activator seguidor** — vira posição na troca do HiLo, com filtro ADX para lateral. Cuidado: em lateral gera whipsaw.
8. **Setup 9.1 Larry Williams** — EMA9 virando para cima após queda = compra no rompimento da máxima do candle do sinal; venda espelhada. Clássico, simples, testável M5/M15.
9. **SAR Parabólico (Pássaro Mágico)** — entrada na virada do SAR com filtro EMA/ADX; M5 como no exemplo público.

## Trade e Ações (Edgard Matos)

Temas identificados publicamente:
- Série “1 Trader VS 9 Robôs Executando em Conta Real” — construir robôs no Profit, acompanhar acerto, drawdown, ajustes, limites de perda e meta por robô.
- Robô scalper por **medidor de pressão** do Profit (pressão compradora/vendedora em vez de candle): https://youtu.be/FRzlSCjNZRs
- “COMO CRIAR um ROBÔ com BANDAS de BOLLINGER no PROFIT”: https://www.youtube.com/watch?v=1BfDRr5aYiM
- “ALVOS e STOPS Diários no PROFIT”: https://www.youtube.com/watch?v=5fBu7VBmQiI
- Setup média deslocada otimizado; melhor média móvel com otimizador Profit Ultra.
- Estratégia risco-retorno 3:1 detalhada em vídeo (entrada/stop passo a passo).
- Indicadores autorais fechados: 039, Reverse Market (Renko + correlações), VolaX Pro — **não copiar**; no máximo testar conceitos genéricos correlatos (pressão/agressão, volatilidade, correlação WIN×WDO).

### Hipóteses testáveis
1. **Pressão/agressão scalper** — desequilíbrio de agressão compradora/vendedora persistente por N barras fechadas + deslocamento de preço; entrada a favor, stop curto, alvo curto, limite de trades/dia. Exige validar no Replay/tick; OHLC pode distorcer (lição da L6/L5).
2. **Bollinger rompimento/reversão** — duas variantes separadas: (a) fechamento fora da banda + ADX = continuação; (b) toque na banda + rejeição + RSI extremo = reversão à média. Não misturar.
3. **Média deslocada** — EMA deslocada como suporte/resistência dinâmica; entrada no pullback com candle de rejeição a favor da inclinação.
4. **Gestão diária dura** — meta diária, perda máxima diária, máximo de trades, horário de início/fim, pausa após N stops seguidos. Aplicar a todas as candidatas.
5. **Risco-retorno 3:1** — alvo = 3× stop com stop estrutural (extremo do candle/range); medir se acerto >25% após custos sustenta.

## Protocolo de backtest (≥6 meses)
- Ativos separados: WIN e WDO, contratos contínuos/vencimentos separados, sem emendar sem registrar roll.
- Período mínimo 6 meses, preferir pré-setembro para seleção e pós-setembro como regime separado; meses separados + holdout cronológico intocado.
- Timeframes: M5 principal (M1 pega muita operação falsa, observação do Dejair), M15 como controle; Renko só se Dejair reabrir — ele descartou Renko em 2026-12-16.
- Custos: WIN R$1/trade, WDO R$2,40/trade; slippage 1 tick/perna principal, sensibilidade 0/2.
- Métricas: líquido após custos, PF, trades, acerto, DD intra-day e trade-to-trade, maior perda, meses positivos, dependência de poucos trades.
- Sem otimização ampla no período de validação; grade pequena pré-registrada, uma hipótese por vez.
- Replay/simulação só para candidata que sobreviver a custos+slip2+subperíodos; comparar trade a trade com backtest.
- Conta real fora de escopo até validação robusta e decisão do Dejair.

## Prioridade sugerida para a noite
1. Setup 9.1 EMA9 M5 WIN/WDO (simples, clássico, poucos parâmetros).
2. Estocástico Lento + EMA50 M5.
3. Fimathe simplificado M5.
4. Bollinger continuação vs reversão M5 (separadas).
5. Pressão/agressão só com validação Replay, por causa da divergência OHLC×feed já observada.
