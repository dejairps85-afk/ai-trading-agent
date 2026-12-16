# QF v63 WIN/WDO — teste Backtest → Replay

Arquivo: `QF_v63_WIN_WDO.ntsl` (M1, agressão nativa de barras fechadas).

## Antes de rodar
1. Confirmar visualmente Backtest/Replay/conta **Simulador**. Nunca conta real.
2. Gráfico M1 do contrato vigente; `AtivoQF=1` p/ WIN, `AtivoQF=2` p/ WDO.
3. Só então `HabilitarSimulador=True` e `AceitarAgressaoNativa=True`.
4. Compilar no Editor; registrar erros/avisos (ainda não compilado aqui).

## Parâmetros iniciais (pré-fixados, não otimizar no mesmo teste)
- Janela 09:15–14:00 SP, última entrada 13:45, flat 14:00.
- Filtro=3, ImbalanceMin=0,20, HorizonteMin=5, Contratos=1,
  MaxOperacoesDia=10, PerdaMaxDiaReais=250.
- WIN: tick 5, ganho 100, stop 50, folga 10.
- WDO: tick 0,5, ganho 10, stop 5, folga 1.

## Backtest
- Custos: WIN R$1,00 e WDO R$2,40 por operação completa (ida+volta).
- Slippage: 1 tick por perna como cenário principal; repetir 0 e 2 ticks
  totais como sensibilidade, sem escolher o melhor no mesmo período.
- Registrar por ativo/período: operações, líquido, drawdown, taxa de
  acerto, saídas por alvo/stop/tempo/flat e dias sem operação.
- Agressão zero/ausente = dado indisponível, não reconstruir de volume.

## Replay
- Só depois do backtest compilar e rodar sem erro.
- Replay no Simulador, mesma configuração; conferir se sinal (Plot),
  desequilíbrio (Plot2) e entradas batem com o esperado barra a barra.
- Qualquer divergência backtest×replay é achado, não ajuste imediato.

## Limitações
- Perda diária interna é estimativa (saída aproximada pelo Close da
  barra de detecção), não PnL da corretora.
- Saída temporal é avaliada por barra M1, pode atrasar além do horizonte.
- Trava de simulador é manual: o código não prova o tipo de conta.
- Sem validação econômica ainda; não é recomendação nem promoção.

## Resultados Backtest OHLC — 2026-12-15

Correção de compilação: o input `Ativo` é reservado no NTSL e causava
Syntax Error; renomeado para `AtivoQF` na declaração e nos usos.
`BuyAtMarket(Contratos)` e `SellShortAtMarket(Contratos)` restaurados.

### WIN
- Principal 10/26–12/15, slippage 1: líquido **-R$638**, PF **0,76**,
  **342 trades**, acerto **29,5%**, drawdown intra **-R$658**,
  taxa manual **-R$980**.
- Sensibilidades 10/23: slippage 0 **+R$476**, slippage 1 **+R$234**,
  slippage 2 **-R$168**.

### WDO
- 10/23–12/15, slippage 1: líquido **-R$1.365**, PF **0,83**,
  **332 trades**, acerto **39,76%**, drawdown **-R$2.010**,
  taxa manual **-R$2.161,80**.
- Sensibilidades: slippage 0 **+R$875**, slippage 2 **-R$3.875**.

**Consistência não atingida. Replay não rodado.**
