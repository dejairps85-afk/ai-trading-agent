# Trava de execução simulada QuantumFlow: cenário 53%

Somente bancada: módulo não importa MT5, não usa rede e não envia ordens. O executor de teste apenas grava o lado e a quantidade. Esta trava ainda não é um robô operacional nem reconcilia o estado real do servidor de negociação.

**Dados de 17/12/2026:** 536 previsões em 30 minutos. No model `paired_original`, com alvo direcional `candidate_side_correct_vwap_k11_k21`, houve uma compra candidata em 53%, nenhuma venda candidata e nenhum candidato em 54% a 60%. O braço observável superou 53% três vezes, mas não registrou lado candidato. Contagem usa o campo `probability`, não o ausente `confidence`. Nenhum candidato foi elegível no diário shadow. O corte original de 60% e os pesos não foram alterados.

O deslocamento bruto de aproximadamente três horas entre os ticks e a recepção UTC não foi validado com uma fonte independente. O contrato documentado do [SDK do MT5](https://www.mql5.com/pt/docs/python_metatrader5/mt5copyticksrange_py) é UTC. Ainda falta confirmar o timestamp da cotação no instante da ordem e validar em conta Clear Demo as proteções e a reconciliação. Não converter o sinal histórico em uma ordem nova.

Rodar testes: `python -m unittest -q` (14 testes locais passaram, inclusive compra e venda falsas, repetição de sinal, conta, relógio, reconciliação, proteção e limite diário). A execução no MT5 não foi habilitada. A trilha de tentativa no SQLite usa chave única; estado incerto bloqueia repetição da mesma chave. Nenhuma alteração na main.