# Clube do Robô Trader — aprofundamento além de Y1–Y3 (2026-12-18)

Canal: https://youtube.com/@clubedorobo — Danilo Leandro, engenheiro/trader/programador de robôs Profit/Vector/BlackArrow.
Pedido do Dejair em 2026-12-18: estudar o canal também (já estudado em 2026-12-16, Y1 Setup 9.1, Y2 Estocástico Lento+EMA50, Y3 Fimathe simplificado). Este aprofundamento cobre o que ficou fora das Y1–Y3. Conceitos genéricos próprios; nenhum código protegido/pago copiado; resultado de vídeo não é evidência de lucro.

## Temas aprofundados
- **Canal de Keltner sem programação (Block Builder)**: EMA20, desvio 1, preço anda entre bandas em consolidação; tocou banda inferior compra, banda superior vende/sai; alerta do próprio canal: em aceleração o preço sai do canal e fica fora — exige ordem OCO de proteção. Variações citadas: fecha dentro/fora, filtro de cruzamento de médias. → virou Y4 (reversão com fechamento de volta dentro + filtro EMA50), distinta da L6 (squeeze/rompimento).
- **CCI + média móvel (Clube do Robô #1)**: CCI com período editável, quatro gatilhos (compra, stop compra, venda, stop venda), média móvel com período/tipo editáveis, take profit/stop a partir dos gatilhos. → virou Y5 (CCI14 manual, gatilhos ±100, filtro EMA50).
- **Trap Stormer + ordem OCO**: falso rompimento que volta para dentro do range; entrada contra, proteção OCO. → virou Y6 (canal 20, rompimento e fechamento de volta dentro na mesma barra).
- **Stop ATR + otimizador Profit Ultra**: Stop ATR desvio 2, média 21 aritmética; buscar pernadas, saída no box contrário (exemplo em Renko — descartado pelo Dejair). Lição aproveitável: stop/alvo por ATR como gestão, e otimizador só com grade pequena pré-registrada + holdout, nunca otimizar no período de validação. Não virou candidata nova: gestão ATR já é hipótese registrada para L3/L6/Y1–Y6 como variante separada.
- **Pássaro Mágico ≈ SAR Parabólico**: o próprio canal compara com SAR público em M5 e automatiza a virada. Não virou candidata agora: SAR sem filtro gera whipsaw em lateral; fica como hipótese futura com filtro EMA/ADX, atrás de Y4–Y6 na fila.
- **RSI+EMA+HiLo, MACD, HiLo Activator**: já mapeados em 2026-12-16; HiLo em lateral gera whipsaw. Ficam na fila, sem candidata nova nesta rodada para não dispersar o backtest.
- **Processo/configuração**: código básico como esqueleto, parâmetros editáveis, Cross Order (sinal no ativo histórico, execução no mini), Block Builder para prototipar sem código, versão do Profit e módulo de automação como pré-requisitos. Para a equipe: esqueleto único Y/N com limites duros já cumpre esse papel; Cross Order não usar sem provar paridade de feed (lição L6 Replay).
- **SmartGrid / grid / mentoria**: produto pago do canal; grid acumula exposição contra tendência. Rejeitado como candidata inicial, igual ao gradiente linear do No Risk No Gain — só com teto duro e simulador, se um dia entrar.

## Candidatas novas (M5, 1 contrato, máx. 3/dia, perda R$250, flat 14:00, HabilitarSimulador(False))
- `QF_Y4_KeltnerReversao_M5_WIN_WDO.ntsl` — EMA20 ± 1×ATR14; compra se mínima tocou banda inferior, fechou de volta dentro e abaixo da EMA20, sem estar mais de 1 ATR abaixo da EMA50; espelho na venda.
- `QF_Y5_CCI_EMA50_M5_WIN_WDO.ntsl` — CCI14 manual (TP, desvio médio); compra na saída do CCI de ≤-100 para >-100 com preço acima da EMA50; espelho em +100/EMA50.
- `QF_Y6_TrapFalsoRompimento_M5_WIN_WDO.ntsl` — canal 20 de barras anteriores; venda se máxima rompeu o topo e fechou de volta dentro; compra espelhada no fundo.

## Validação exigida (igual Y1–Y3/N1–N2)
Compilar no Editor (reportar erro exato se houver), backtest M5 ≥6 meses declarando meses carregados, meses separados, custos WIN R$1/WDO R$2,40, slip1 sensibilidade 0/2, holdout inédito, Replay só após sobreviver a custos+slip2+subperíodos. Simulação apenas; conta real só após validação robusta e decisão do Dejair. Não misturar com a coleta MT5/executor demo.
