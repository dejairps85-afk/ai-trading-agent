# No Risk No Gain — estudo (2026-12-18)

Canal: https://youtube.com/@norisknogainoficial — Jean, robôs Profit/MT5, programação passo a passo.

## Conceitos genéricos aprendidos
- Gradiente linear: entradas fracionadas por níveis de preço, saída no nível acima, recolocação do lote, "preço médio reativo". Risco: acumula exposição contra tendência (grid). Só testar com teto duro de contratos/perda e em simulador; não é candidata inicial.
- Cash Bands (conceito): bandas de volatilidade (True Range) para buscar oscilação natural sem prever direção, entradas a favor da tendência (média curta vs longa), alvo menor que stop com taxa de acerto alta e meta diária. Risco: payoff invertido exige acerto muito alto após custos.
- Ponto médio / "pega bobo" invertido: médias de máximas/mínimas e lógica contrária ao rompimento intuitivo, melhor em lateralidade.
- Virada de box Renko sobre média: correção até média curta em tendência, entrada na virada. Renko descartado por Dejair (2026-12-16) — não vira candidata.
- Martingale: o próprio canal diz não recomendar. Rejeitado pela equipe.
- Processo: ensinar código do zero, parâmetros editáveis (alvo/stop/média), Replay para demonstrar, atualizações contínuas do robô.

## Candidatas próprias (conceitos genéricos, sem código protegido)
- QF_N1_BandasVolatilidade_Tendencia_M5_WIN_WDO.ntsl — EMA9/EMA21 tendência + pullback e retomada, filtro de amplitude média 14. M5, 1 contrato, máx 3/dia, perda R$250, flat 14:00, HabilitarSimulador(False).
- QF_N2_PontoMedioInvertido_M5_WIN_WDO.ntsl — cruzamento invertido do ponto médio do canal 20 (compra na perda do ponto médio dentro do canal, venda no ganho). Mesmos limites.

## Validação exigida
Compilar no Editor, backtest M5 ≥6 meses, meses separados, custos WIN R$1/WDO R$2,40, slip1 sensibilidade 0/2, holdout inédito, Replay só após sobreviver. Resultado de vídeo não é evidência. Simulação apenas.
