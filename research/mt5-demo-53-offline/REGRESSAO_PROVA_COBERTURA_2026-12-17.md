# QuantumFlow: prova de cobertura incompleta no supervisor

Validação de 17/12/2026 na VM QuantumFlow-01, offline e sem abrir MT5. Sobre a base `098b015`, dois novos testes reproduziram dois comportamentos incorretos: (1) o pareado permanecia ativo com cobertura declarada, mas sem horário final; (2) um horário sem prova podia avançar o watermark e atrasar a retomada com cobertura de verdade. Com a mudança, a falta de horário bloqueia apenas o dependente, e horário sem prova não avança o watermark. WDO/mini independente preservado; três janelas válidas consecutivas recuperam o pareado no teste.

Antes: 14 de 16 passaram; depois: 16 de 16 passaram. Sem deploy, mudanças de mercado/conta/posição, nova coleta ou ordens. Corte de 53% preservado.
