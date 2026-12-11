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
