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
