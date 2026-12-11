# QuantumFlow — checkpoint cheio/mini 2026-12-11

## Limites preservados
- Fonte privada coletor-b3-win-wdo, branch research/quantumflow-audit. Main dos dois repos preservada. Ordens reais desabilitadas.
- Desenvolvimento 14 datas 13/11–03/12, holdout 04,07,08,09,10/12 nunca acessado. Não retunar com holdout.
- Dados negócio a negócio sem agressor explícito e sem book/quotes. Intervalos de preços observados não são limites de execução. Custos por contrato ida e volta WIN R$1, WDO R$2,40, 1 tick por lado de slippage hipotético.
- Todos os dias internos já vistos em agregados; não são teste independente final.

## Histórico verificável
- RF causal run 48781843461: 4194 WIN / 2948 WDO decisões; 3879/1924 labels observáveis. WIN calibração margem0 15 tentativas, 14 conhecidas, -R$83 parcial, agregado desconhecido; ambos flat, MAE não supera zero. Run 48782359099 diagnóstico: cobertura 92,49% WIN / 65,26% WDO, WDO associado a volume e horário.
- Run 48782727945 piloto intervalos de preço 2 datas: 980 referências vs 813 antigas, 365 direção incerta. Run 48783066077 RF intervalar: WIN 2148 labels treino, WDO 1633; nenhuma entrada. Run 48783390317 Brier interno média diária WIN .61425458 vs prior .62437291; WDO .41727100 vs .42075040. Todas classes argmax sem vantagem; ganho probabilístico pequeno não operacional.
- Run 48784038173 2 dias fonte original com hash exato de linhas mini. IND 15529 registros, DOL 54157 (1 cancel). 48785373268 cross response, 48785719767 controle pareado 177 pares, resultado inconsistente. 48785637142 DOL 13/11 cancel identidade match, publicação não verificada, quarentena.
- Run 48785970193 12 dias adicionais todos correspondem aos arquivos mini; 48787270588 recuperação 5 datas, uma linha de pregão anterior por símbolo excluída; 14 IND/WIN elegíveis e 9 DOL/WDO elegíveis. DOL 13/11,24/11,27/11,03/12 cancelamentos bloqueados; 01/12 WDO cancel bloqueado embora DOL elegível. Rollover WDO/DOL para F27 desde 30/11.
- Run 48786588795 primeira ablação: 9 WIN/IND, 6 WDO/DOL, WDO insuficiente para treino (2 dias); WIN 1245 treino, 908 teste, Brier .608844 mini vs .610741 mini+cheio; nenhuma entrada. 13 mini features, 12 full features, RF 200 árvores depth4 min leaf30 seed42, threshold .5 fixo, cap 5/dia, sem aprovação.
- Run 48787613907 expansão com 5 dias recuperados, reutiliza artefatos anteriores. 14 WIN (7/3/4 dias), 9 WDO (5/2/2). Quatro extrações novas concluídas no momento deste checkpoint, última 01/12 e comparação ainda pendentes. Artefatos de features privados temporários, nenhum raw publicado.

## Decisão
Não confundir Brier melhor com vantagem direcional. Próximo diagnóstico deve separar habilidade de prever evento economicamente relevante (classe +/-1 vs classe 0) da habilidade de prever seu lado condicional, sem calibrar/selecionar thresholds no teste interno. Se não houver evidência robusta, interromper retuning nesses dias, coletar novos pregões independentes e preparar feed real de agressão/book, sempre somente simulação.