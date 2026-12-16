# QuantumFlow — literatura de estratégias e candidatas NTSL WIN/WDO

**Escopo:** pesquisa e simulação. Nenhuma candidata promete lucro nem está aprovada para conta real. Só avançar após backtest ≥6 meses, meses separados, holdout, custos/slippage, Replay/Simulador e revisão humana. Travas `HabilitarSimulador`/`AceitarAgressaoNativa` começam `False`.

## Síntese honesta: evidência, mito e aplicabilidade

| Família | O que a literatura sustenta | Mito/limite | Adaptação WIN/WDO |
|---|---|---|---|
| Donchian/Turtle/trend following | Regras simples de rompimento tiveram evidência em futuros diversificados e horizontes longos; baixa taxa de acerto, poucos trades grandes. | Resultado dos Turtles nos anos 1980 não prova edge intraday em um único contrato; evidência posterior é mista e dependente de diversificação/custos. | L1: canal 55 M1 + EMA21 + ADX, poucos trades, alvo/stop 2:1. |
| ORB/Crabel | Abertura concentra volume/informação; estudos em futuros/ações são conflitantes por contrato/período/definição. | “Rompeu o range, vai continuar” é falso em muitos dias; ambos os lados rompem com frequência. | L2: range 09:00–09:14, 1 trade/dia, fechamento fora + VWAP. |
| Raschke Holy Grail | Setup clássico: ADX14 >30 e subindo, pullback à EMA20, gatilho acima da máxima anterior, stop no swing. | Nasceu em gráfico diário; intraday é hipótese nova, sem garantia. ADX mede força, não direção. | L3: ADX≥30, EMA20/62, pullback e retomada. |
| Connors RSI2 | Reversão curta após queda em tendência tem sinal em alguns testes; taxa de acerto alta pode coexistir com PF≈1 e drawdown grande. | Acerto alto não é lucro; custos/slippage e “pegar faca” destroem a borda. | L4: RSI2 manual extremo + EMA200 M1, stop/horizonte curtos. |
| VWAP institucional | VWAP nasceu como benchmark de execução institucional; preço esticado pode reverter, mas cruzamento simples tem evidência fraca. | VWAP não é “preço justo” nem ímã garantido; âncora muda tudo. | L5: distância extrema + rejeição + agressão contrária ao esticamento. |
| Bollinger/Keltner squeeze | Compressão de volatilidade pode preceder expansão; bandas medem esticamento relativo. | Squeeze não diz direção; toque na banda não é sinal de reversão por si só. | L6: ATR comprimido + rompimento canal20 + ADX; banda EMA±2ATR é proxy Keltner, não Bollinger clássico. |
| Larry Williams volatility breakout | Rompimento por fração do range anterior é ideia antiga e testável. | Testes recentes independentes encontram versões sem edge após custos ou indistinguíveis de entradas aleatórias em alguns mercados. Não virou candidata separada por sobrepor ORB/Donchian. | Usar como hipótese futura na triagem em massa, não como verdade. |
| Alexander Elder Triple Screen | Framework útil: tendência maior, pullback, gatilho; gestão 2%/6% é disciplina de risco. | Teste amplo em ações não validou todas as telas; complexidade não cria edge. | Conceito incorporado em L3/L4; gestão vira trava de perda diária/max trades. |
| Mark Douglas | Contribuição é psicologia/gestão: pensar em probabilidades, aceitar risco, executar plano. | Não é estratégia de entrada nem prova de edge. | Protocolo: regras pré-registradas, sem martingale, sem aumentar lote para recuperar. |
| Tape reading/agressão BR | Times & Trades mostra agressor executado; absorção é agressão forte sem deslocamento. WIN/WDO são habitat natural no Brasil. | Book é intenção cancelável; agressão isolada sem contexto vira ruído. Backtest OHLC pode não reproduzir agressão tick a tick. | L5 usa agressão só com VWAP/rejeição; validar Tick by Tick/Replay. |
| Renko | Remove tempo e filtra ruído visual. | Grade/origem do tijolo altera resultado; backtest Renko pode divergir da execução; evidência independente é fraca/mista. | Não criar nova candidata Renko nesta rodada; C3 anterior já foi negativa/inconclusiva. |

## Candidatas implementadas

1. `QF_L1_Donchian_Turtle_Intraday_WIN_WDO.ntsl` — M1, canal 55, EMA21, ADX≥20, max 3/dia, horizonte 60min, WIN ganho300/stop150, WDO ganho30/stop15.
2. `QF_L2_ORB_Crabel_15min_WIN_WDO.ntsl` — range 09:00–09:14, VWAP, max 1/dia, horizonte 90min, WIN 250/125, WDO 25/12,5.
3. `QF_L3_Raschke_HolyGrail_ADX_EMA20_WIN_WDO.ntsl` — ADX≥30, pullback EMA20, EMA62, max 3/dia, horizonte45, WIN200/100, WDO20/10.
4. `QF_L4_Connors_RSI2_Reversao_WIN_WDO.ntsl` — RSI2 manual ≤10/≥90, EMA200, max4/dia, horizonte20, WIN100/75, WDO10/7,5.
5. `QF_L5_VWAP_Reversao_Agressao_WIN_WDO.ntsl` — distância VWAP ≥25 ticks, rejeição + agressão, max4/dia, horizonte20, WIN125/75, WDO12,5/7,5.
6. `QF_L6_Bollinger_Keltner_Squeeze_WIN_WDO.ntsl` — ATR comprimido, canal20, ADX≥20, max3/dia, horizonte45, WIN200/100, WDO20/10.

Comum: `AtivoQF=1` WIN / `2` WDO, 1 contrato, uma posição, janela de entradas até 13:45, flat 14:00, perda diária estimada R$250, sinal causal de barras fechadas, plots de sinal/indicador/trades/resultado estimado. Confirmar no Editor assinaturas `VWAP(TipoVWAP)`, `ADX(periodo,periodoMedia)`, `AvgTrueRange(periodo,tipoMedia)`, `Highest/Lowest`, `MediaExp`. Não compiladas neste ambiente.

## Protocolo de validação obrigatório

1. **Dados:** WIN e WDO separados, contrato/série e timezone America/Sao_Paulo registrados; pelo menos **6 meses**, preferencialmente **antes de setembro**; pós-setembro/eleições como regime separado.
2. **Seleção vs holdout:** escolher parâmetros só no bloco de seleção; holdout cronológico intocado; meses separados e walk-forward. Não otimizar no holdout.
3. **Custos:** WIN R$1,00/trade e WDO R$2,40/trade ida+volta; slippage principal 1 tick/perna, sensibilidade 0 e 2 ticks/perna.
4. **Métricas:** líquido, PF, trades, acerto, média/trade, drawdown, dias positivos/negativos, maior sequência, resultado por mês/contrato. Acerto sozinho não aprova.
5. **Critério mínimo para Replay:** positivo após custos+slippage1 no agregado e no holdout, PF>1,10, não depender de um único mês/trade, drawdown compatível com perda diária.
6. **Replay/Simulador:** só depois do backtest; comparar sinais/trades com backtest; divergência é achado, não erro para esconder.
7. **Conta real:** fora do escopo desta entrega. Qualquer decisão futura exige validação prospectiva em simulador e decisão explícita do Dejair.

## Fontes consultadas

- Turtle/Donchian: https://wickii.app/guides/turtle-trading ; https://tapescript.io/blog/channel-breakout-donchian ; https://daniox.com/academy/commodities/commodity-trend-following
- RSI2: https://quant4free.com/analysis/rsi2-mean-reversion/ ; https://algostrategylab.github.io/rsi2-mean-reversion/ ; https://edgelabtrading.com/blog/connors-rsi2-still-work-nasdaq/
- ORB/Crabel: https://tradingstats.net/orb-breakout-strategy-guide/ ; https://lumenfutures.com/blog/opening-range-breakout ; https://wickii.app/guides/opening-range-breakout
- VWAP: https://www.alonjfx.live/research/vwap-deep-dive ; https://www.telonicstrading.com/research-vwap.html ; https://www.tradingview.com/chart/ES1!/tVJcD92K-Everyone-Uses-VWAP-Wrong/
- Bollinger: https://www.tradingview.com/chart/ES1!/FwfqO55g-Buy-the-Panic-What-20-Million-Bollinger-Tests-Found/ ; https://completetradersedge.com/bollinger-bands-trading-strategy/ ; https://passive-fx.com/blog/bollinger-bands-forex
- Larry Williams: https://backtestd.com/en/the-larry-williams-breakout-tested/ ; https://trackedsignals.com/tested/youtube-larry-williams-breakout
- Raschke: https://maxmarkets.app/strategies/raschke/ ; https://investingpaths.com/raschke-holy-grail-setup ; https://therighttrader.com/learn/trading-strategies/holy-grail-setup
- Elder: https://quanterlab.com/research/elder-s-triple-screen-taken-apart-twenty-years-on-the-s-p-500-as-it-stood ; https://therighttrader.com/learn/trend-analysis/triple-screen-trading-system ; https://maxmarkets.app/strategies/elder/
- Tape reading BR: https://safe.tradearena.com.br/aprenda/e/times-and-trades ; https://snow-b2.tradearena.com.br/aprenda/e/tape-reading ; https://www.tradearena.com.br/blog/o-que-e-tape-reading
- Renko: https://formiq.jp/blog/renko-chart-settings ; http://tickfloor.com/research/claims/renko-chart-strategy ; https://wicko.ai/strategies/renko-reversal/
