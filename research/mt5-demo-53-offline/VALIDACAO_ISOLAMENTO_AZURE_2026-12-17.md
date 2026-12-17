# Validação ao vivo isolada do supervisor DOL · 17/12/2026

Cópia dedicada no Azure QuantumFlow-01 a partir de `d73cbd8c4f11c2cb0edfc21aa33cbe748ebb6c27`. Os 13 testes do supervisor passaram novamente no Windows. Sonda Clear Demo sem emissor, com WDOF27 mini original servindo de trilha de observação independente e supervisor avaliando a suspensão do pareado a partir da saúde observada de DOLF27. Verificação de identidade demo antes/depois de leituras. Início 13:52:50 BRT; fim 13:55:50,146 BRT; execução prevista 180 s, processo terminou com código 0 (Ready), diário com 34 linhas. Cortes e modelos inalterados.

| Métrica observada | Resultado |
|---|---:|
| Consultas WDO / verificações DOL | 450 |
| Consultas com DOL fora da tolerância de idade | 21 |
| Maior idade do último carimbo DOL corrigido | 20,264 s |
| Suspensões do pareado, sem prova independente de cobertura | 450 |
| Registros de negócios WDO (sobreposição deduplicada por multiplicidade) | 434 |
| Janelas WDO fechadas | 17 |
| Previsões / abstenções WDO | 15 / 2 |
| Previsões WDO em consultas com DOL desatualizado | 1 |
| Previsões WDO gravadas no prazo | 11 |
| Confiança máxima / previsões >=53% | 50,854% / 0 |
| Ordens simuladas ou reais | 0 |

O WDO gerou previsão durante desatualização do DOL e a sonda terminou sem reinício. O pareado permaneceu bloqueado inclusive com carimbo recente: a consulta ao MT5 não foi tratada como prova de cobertura. Idade observada não equivale a latência de rede. Os testes cobrem recuperação progressiva e rejeição de evidência repetida; não se observou retomada pareada com prova real nesta janela. Isto verifica o isolamento defensivo na sonda, não integra ainda o supervisor ao coletor completo nem valida envio de ordens. Sem alteração de main, modelos, corte, prazos ou operação existente; não foram publicados eventos brutos ou dados de conta.
