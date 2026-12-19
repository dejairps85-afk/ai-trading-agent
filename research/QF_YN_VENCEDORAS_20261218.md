# QF Y/N vencedoras - Profit simulador 2026-12-18

Branch de trabalho criada a partir de research/qf-paper-gate. Somente estrategias validadas em backtest + Replay. Nao e main, nao e conta real.

## Configuracao
- VM Azure QuantumFlow-01 via Bastion, ProfitPRO Trade (Simulation).
- Carteira nova separada: QF_YN_20261218 (Broker Simulado). Automacoes Replay usaram carteiras automaticas novas QF_Y2_Estoc1 e QF_Y5_CCI; a carteira manual nao apareceu no seletor de automacao.
- Custos: WIN R$0,52/trade = 0,26/ordem; WDO R$2,50/trade = 1,25/ordem. Slippage principal 1 tick, sensibilidade 0/2.
- Padrao: ganho WIN 300, stop 150, max 3 ops/dia, HabilitarSimulador ligado.

## Vencedoras (WIN M5)
### Y2 QF_Y2_Estoc (Estocastico Lento + EMA50)
- Backtest WINFUT M5 18/06/2026-18/12/2026: +R$785,84, PF 1,45, 108 trades, win 43,52%, DD ~R$228.
- Slip0 +R$849,84 PF1,50; slip2 +R$634 PF1,35. Meses: jun parcial +, jul ~0, ago +, set +, out +, nov ~0, dez/holdout +.
- Gain/stop: stop100 +R$784,84 PF1,58 DD R$168 (variante candidata); ganho200 pior, ganho400 +R$692, stop200 +R$707.
- Outros tempos WIN: M1 -164, M2 -1024, Renko10 -131, Renko15 -423, Renko20 -1027. So M5 passa.
- Replay 17/12/2026 09:00-17:57 [R]WINFUT M5 10x: +R$59,49, 297,45 pts, 1 operacao, 1 gain, 0 loss.

### Y5 QF_Y5_CCI (CCI + EMA50)
- Backtest WINFUT M5 18/06/2026-18/12/2026: +R$692,28, PF 1,23, 186 trades, DD ~R$277.
- Slip0 +R$1.025,80 PF1,34; slip2 +R$337 PF1,12. Holdout dez positivo mas instavel.
- Gain/stop: stop200 +R$972 PF1,27 DD R$410; ganho400 +R$728 DD maior; ganho200/stop100 piores.
- Outros tempos WIN: M1 +382 (1 mes), M2 -870, Renko15 -478, Renko20 -796. Renko10 resultado identico ao Y2, suspeita de cache, nao usado.
- Replay 17/12/2026 09:00-17:57 [R]WINFUT M5 10x: +R$59,49, 297,45 pts, 1 operacao, 1 gain, 0 loss.

## Nao promovidas
- WIN M5: Y1 -1187 PF0,78; Y3 0 trades; Y4 -1360 PF0,81; Y6 -1486 PF0,84; N1 +194 PF1,06 mas slip2 -257 PF0,98 (reprova sensibilidade); N2 -1821 PF0,77.
- WDO M5 06/08/2026-18/12/2026: todas negativas (Y1 -1750, Y2 -2328, Y3 0, Y4 -1970, Y5 -3148, Y6 -1183, N1 -3605, N2 -3268).
- N1 WIN outros: M1 +102, M2 +157, Renko negativos; marginal, nao promovida.

## Limites
- Dados carregaveis menores em M1/M2/Renko e WDO M5 (~4,4 meses). Matriz completa de todas em todos tempos/ativos nao foi executada; triagem M5 completa WIN/WDO + promissoras em M1/M2/Renko WIN.
- Replay de 1 dia e prova fraca; nao prova consistencia sozinho. Consistencia vem de meses/holdout/sensibilidade do backtest M5.
