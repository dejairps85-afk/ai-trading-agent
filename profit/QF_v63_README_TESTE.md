# QF v63 WIN/WDO — teste Backtest → Replay

Arquivo: `QF_v63_WIN_WDO.ntsl` (M1, agressão nativa de barras fechadas).

## Antes de rodar
1. Confirmar visualmente Backtest/Replay/conta **Simulador**. Nunca conta real.
2. Gráfico M1 do contrato vigente; `Ativo=1` p/ WIN, `Ativo=2` p/ WDO.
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
