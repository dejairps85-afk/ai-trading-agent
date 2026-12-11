# QuantumFlow — auditoria de execuções sintéticas do Replay (11/12/2026)

Desenvolvimento isolado da QF-001, sem acesso à VM ou aos dados reais. O módulo
`futures_lab.replay_fill_audit` audita um diário artificial de execuções
explicitamente sequenciadas. Não conecta ao Profit, não cria ordens, não gera
preços de execução e não representa o formato de exportação oficial da plataforma.

- Uma posição por vez, uma execução por perna, quantidade igual na abertura e
  fechamento; rejeita escala, parcial e posição aberta no final.
- Identificadores únicos, sequência contígua e relógio não regressivo. Nenhuma
  sequência ou milissegundo é inferido a partir do CSV Trade real.
- Aritmética decimal e grade de preços por ativo. Custos ida e volta por contrato:
  WIN R$1,00 e WDO R$2,40; pontos valem R$0,20 e R$10,00 respectivamente.
- Calcula resultado líquido e drawdown de resultados realizados apenas; não
  estima slippage, latência de ordens, exposição intraposição ou drawdown marcado
  a mercado. Os preços sintéticos são entradas do teste, não previsão.
- Não há homologação do formato de relatório do simulador nem de Replay. Antes
  de adaptar para registros do simulador, verificar esquema, origem, IDs,
  preenchimentos parciais, relógio e separação de conta simulada.

Teste: `python -m unittest discover -s tests -p test_replay_fill_audit.py -v`.
Sete casos cobrem contabilidade, venda, custos, empate, dados inválidos,
duplicidade, sequência, posição aberta e bloqueio do modo real.
Nenhum fit, mudança em modelos ou ordem. Branch principal preservada.

## Sensibilidade a custos de execução

`futures_lab.replay_fill_stress.stress_synthetic_fills` compara cenários hipotéticos de 0, 1, 2 e 3 ticks adversos **por perna** (entrada e saída), sobre um diário sintético fechado. Não altera os registros originais. Preserva taxas fixas do auditor, quantidade e relógio; não estima probabilidade de execução, impacto, atraso, spread observado nem slippage real. A grade deve ser crescente, inteira e iniciar em zero. Relata custos incrementais, resultado líquido, drawdown realizado e contagens de ganho/perda/empate. WIN: R$2 de custo incremental por contrato e tick por perna; WDO: R$10. Esses números são consequências aritméticas das especificações, não resultados de mercado. Testes: `python -m unittest discover -s tests -p test_replay_fill_stress.py -v`.

## Comparação de estratégias por sessões pareadas

`futures_lab.replay_strategy_compare.compare_synthetic_strategies` recebe um contrato mini explícito, datas sintéticas únicas em ordem cronológica e um mapa estratégia → data → execuções artificiais. Todas as estratégias devem declarar exatamente as mesmas datas; dia sem operação é um ledger vazio, nunca uma data ausente. O módulo inclui automaticamente a referência `flat`, com zero operações. Reutiliza os custos e cenários adversos do auditor e retorna resultado total, média por sessão, dias positivos/negativos/neutros, pior sessão, drawdown de **fechamento de sessões**, dias ativos e total de operações. Não confundir esse drawdown com perda intradiária ou marcada a mercado. Não gera sinais, não simula preenchimentos, não seleciona modelos, não autoriza treino. Mesmas datas declaradas não demonstram cobertura de mercado nem independência estatística. Sete testes em `tests/test_replay_strategy_compare.py`.

## Triagem de evidência por blocos de sessões sintéticas

`futures_lab.replay_evidence_screen.screen_synthetic_evidence` reutiliza o comparador e testa sinais dos resultados líquidos de blocos cronológicos não sobrepostos contra flat, com custos e estresse primário de 2 ticks por perna. Padrões prospectivos configuráveis: 5 sessões/bloco, mínimo de 12 blocos completos e não nulos (60 sessões no mínimo), alfa 0,05. Teste de sinais unilateral condicional aos blocos não nulos, com correção de Bonferroni pela família de candidatos da chamada; exige PnL total e PnL dos blocos completos positivos. Sessões finais incompletas são contadas e entram no PnL total, mas não no teste de sinais. O teste não mede magnitude do efeito nem probabilidade de acerto de um sinal individual. A independência entre blocos e a ausência de seleção prévia não são verificadas; os valores p são condicionais a essas hipóteses e a correção não abrange pesquisas anteriores. Nenhum valor p é uma probabilidade de lucro. Parâmetros são hipóteses a pré-registrar, não limites certificados de produção. O módulo aceita exclusivamente fixtures sintéticas, não treina, não seleciona automaticamente estratégias e jamais autoriza promoção. Sete testes em `tests/test_replay_evidence_screen.py`.

## Seleção adaptativa sintética por regime

`futures_lab.replay_regime_selector.select_synthetic_by_regime` compara estratégias fixas por regime artificial conhecido antes da data da decisão. A janela padrão usa até 60 sessões anteriores, mínimo de 12 observações do mesmo regime e proporção de sessões positivas de 60%, depois de custos e 2 ticks adversos por perna. Exige mediana e soma positivas; escolhe a única maior mediana, senão fica flat. O resultado da sessão corrente só entra na avaliação após a escolha. O regime é fornecido como `(data_da_observacao, nome)`, com data estritamente anterior à sessão; isso não comprova disponibilidade real nem qualidade do regime. Não é detector de tendência, classificador treinado, prova de independência ou mecanismo de promoção. O filtro de evidência estatística permanece separado; a regra adaptativa é hipótese de pesquisa e não o substitui. Relata escolhas, motivos, PnL líquido, drawdown de fechamentos e referências fixas; parâmetros devem ser pré-fixados antes de avaliação independente. Sete testes em `tests/test_replay_regime_selector.py`, inclusive perturbação do futuro sem alterar escolhas anteriores.

## Detector de regimes a partir da sessão anterior (somente sintético)

`futures_lab.replay_regime_detector.detect_synthetic_regimes` recebe preços artificialmente ordenados e volumes Buyer/Seller/outros por sessão, para um vencimento explícito. Não usa ordem inferida do CSV Trade. Para cada data alvo, usa a sessão declarada imediatamente anterior e uma referência de 10 sessões precedentes (excluindo a sessão observada). Mede amplitude observada em ticks, deslocamento, eficiência direcional (deslocamento absoluto dividido pelo comprimento do caminho), volume relativo e desequilíbrio assinado Buyer/Seller; demais volumes não são imputados como agressão. Amplitude >= 1,5× mediana anterior indica alta volatilidade; caso contrário, eficiência >= 0,6 com deslocamento positivo/negativo indica tendência de alta/baixa; demais casos, lateral. Fluxo com desequilíbrio >= 0,2 ou <= -0,2 é diagnóstico separado. Parâmetros fixos experimentais, não calibrados. Falta de dados, aquecimento ou referência de amplitude zero implica `unknown`; o seletor agora sempre se abstém nesse regime. A primeira data não recebe um timestamp anterior inventado; o consumidor deve excluir essa data da interface de seleção ou fornecer contexto sintético adicional. Classificação é uma hipótese para a próxima sessão, não identificação intradiária em tempo real, nem previsão de retorno. Não certifica cobertura, origem ou independência. Sete testes novos do detector e um teste de abstenção do seletor.

## Experimento integrado sintético

`futures_lab.replay_regime_experiment.run_synthetic_regime_experiment` integra detector, seletor, auditoria e comparador. Primeira sessão é contexto explícito; todas as datas posteriores são alvos, incluindo aquecimento e abstenções. Cada candidato fornece exatamente as mesmas datas alvo; ledgers são materializados uma vez. Seleção usa somente sessões anteriores do mesmo regime sob estresse primário de dois ticks por perna; as decisões permanecem fixas ao comparar 0/1/2/3 ticks e eventual estresse primário adicional. Reconcilia PnL diário e acumulado entre seletor e comparador. Não usa triagem retrospectiva de evidência para escolher candidatos; filtro estatístico separado. Sem geração de sinais, treinamento, preços de execução inferidos, avaliação em mercado real ou promoção. Sete testes ponta a ponta em `tests/test_replay_regime_experiment.py`.
