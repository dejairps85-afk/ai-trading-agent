![QuantumFlow AI: WIN e WDO, pesquisa e simulação](assets/quantumflow-ai-cover.webp)

# QuantumFlow AI | Laboratório de WIN e WDO

**Do negócio individual ao teste fora da amostra.** Este projeto pesquisa estratégias para os contratos futuros de mini-índice (WIN) e mini-dólar (WDO) da B3, com foco em leitura de fluxo, aprendizado de máquina e controle de risco.

- **Leitura de fluxo:** análise de negócios tick a tick. O projeto diferencia agressão informada da inferida e só usa sinais do livro de ofertas quando a fonte fornece os dados necessários.
- **Pesquisa e validação:** experimentos com Random Forest e avaliação em janelas sucessivas (*walk-forward*), mantendo treino e teste separados e considerando os custos da simulação.
- **Ambiente de testes:** dados sintéticos ajudam a testar o motor e cenários de risco. A avaliação das estratégias exige pregões reais reservados para teste.

**Somente pesquisa e simulação.** O projeto não envia ordens reais. Resultados simulados não demonstram rentabilidade em produção.

O [código experimental de futuros](https://github.com/dejairps85-afk/ai-trading-agent/tree/feature/win-wdo-trustworthy-ingestion/futures_lab) fica em uma branch de desenvolvimento.
