# WDO sem aguardar o DOL: auditoria contrafactual (17/12/2026)

Experimento **offline, somente leitura**, no Azure QuantumFlow-01, com os lotes originalmente registrados durante a observação Clear Demo de ~60 s iniciada às 12:23:18 BRT. O script `qf_mini_replay_audit.py` usa o horário gravado de chegada, preserva a multiplicidade nas consultas sobrepostas, exclui cotações e carimbos futuros e usa exclusivamente o modelo mini original, com pin idêntico ao diário nativo. O modelo, o corte de 53%, as features e a fronteira do alvo não foram alterados. O commit do código é `7cb75ff6bac41d97b6a3c0846f92008e0e0814a2`.

| Métrica | Resultado |
|---|---:|
| Consultas WDOF27 | 140 |
| Janelas fechadas na reconstrução | 14 |
| Previsões / abstenções | 11 / 3 |
| Entradas de dados no prazo, entre as 11 previsões | 3 |
| Acks no prazo nas mesmas 11 previsões do processo antigo, que esperava o DOL | 0 |
| Probabilidade máxima, reconstrução e diário antigo | 47,6289% |
| Previsões >= 53% | 0 |
| Ordens | 0 |

Os 3 casos medem a chegada dos dados necessários; não verificam o tempo de inferência ou persistência num produtor ao vivo. Entre os 11 candidatos, a chegada variou de 0,649 s antes a 77,379 s depois do início do alvo (inclui janelas recuperadas no aquecimento). Os 54 testes offline passaram, 5 deles novos. Sem aprovação para substituir o pareado. O próximo teste precisa de nova observação mini isolada sem ordens e carimbo de persistência medido, além de evidência independente para cobertura a tempo do DOL no pareado. Nem consulta vazia, nem cotação, nem clock local comprovam essa cobertura. O acesso gráfico do Bastion retornou `ERROR_CLIENT_PORTAL`; a reexecução via Run Command funcionou. Sem alterações na `main`, no emissor ou nos modelos; sem publicação de ticks brutos.
