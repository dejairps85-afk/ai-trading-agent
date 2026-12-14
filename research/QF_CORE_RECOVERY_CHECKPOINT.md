# QuantumFlow — checkpoint de recuperação
Base integral preservada: a24e926197eb9a7e00de227ac514a291b345871a (research/replay-fill-audit). Diretriz issue #3 / 7686435304. Não substituir main, modelos ou broker, somente pesquisa/simulação.
## Inventário confirmado por leitura de blobs
| Caminho | Git blob | Evidência / limite |
|---|---|---|
| PROJECT_MEMORY.md | eb72a4d4e0952068473968b527b2e45428255f4a | 606 linhas; histórico original, resultados relatados e verificados diferenciados |
| futures_lab/research_order_book.py | 865a969eedefc225da089c5002d7b2d665d557c8 | núcleo sintético, não certificado B3 |
| futures_lab/umdf_ofi.py | 744e2e1cc1a40e1f3c0254553b01d869b0b5d4b9 | OFI por fronteira de pacote, não OFI evento a evento certificado |
| futures_lab/research_forest.py | cbc15f0de9c48ce81c00d2c1ea75641d921cc3a5 | RF experimental sem dependências |
| futures_lab/research_ensemble.py | ff001d80ef1d66a6552f0a9ffbce6cc6889ffb69 | consenso de modelos, não probabilidade calibrada |
| futures_lab/walk_forward.py | 7c0a0c172296bf5f602a39d61f3e2d0eefbf3288 | replay cronológico de motor fixo, não ajusta modelo |
| futures_lab/profit_flow_bridge.py | 9e0d5a782ab11efd9fb83012ca89a7b236e4a919 | ponte causal sintética cheio/mini |
| futures_lab/profit_flow_response.py | 0f18501b1f0a5e130a67c788e0724eb21abbb3f4 | resposta futura VWAP sintética |
| scripts/profit_rf_pilot.py | ce45ff4024771919d525f15ccb06ac04a2690093 | QF005 piloto real relatado |
| scripts/profit_rf_multiday.py | afd8721d35e6812520ec31f41419d406e1f4a350 | QF007 treino cronológico real relatado |
| scripts/profit_rf_confidence.py | 05b11179849bfbc58647f47ab35745acdb915dc9 | QF008 84 fits relatados, sem vantagem consistente |
| scripts/qf016_cost_aware_rf.py | 4b9ae74580d1e2c782f28c0195d2e7b0022e30f9 | markout líquido proxy, não execução |
## Retomada
QF007/QF008 não devem ser repetidos para fingir novidade. Memória registra 75 entradas, 62 CSV pareados, 9 datas WIN/22 WDO, 84 fits QF008; acurácia próxima ao baseline e pouquíssimas previsões acima de 0,60, nenhuma >=0,65. Dados privados VM, confirmar disponibilidade/autorização e datas realmente não examinadas. Não alegar aprendizado operacional ou rentabilidade.
1. Validar regressão módulos existentes e localizar QF016B/QF018/últimos relatórios, comparar linhagem e interfaces; sem novo filtro.
2. Priorizar dados negócio a negócio cheio/mini já coletados e avaliação de features causais. Reusar scan, agregação, splits e custo do caminho QF016 validado. Não inferir book/OFI de trades. Profundidade histórica exige fonte MBO/MBP verificada.
3. Especificar adaptador de decisões/modelo para gate/broker, separando labels futuras de features e preços executáveis de markout. Nenhuma integração por mera cópia de arquivos ou treinamento em capturas não verificadas.
4. Selecionar hipótese pré-fixada somente após inventário de dados e evidência anterior; validação cronológica com custos e abstenção, sem retuning em dias já vistos. C1/Quality como benchmarks separados.
Testes não reexecutados nesta recuperação. Nenhum PnL novo. Main intacta.
