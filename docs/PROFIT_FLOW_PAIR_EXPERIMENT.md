# Pareamento experimental de fluxo Profit Trade

O módulo `futures_lab.profit_flow_pair` consome somente pares de artefatos sintéticos produzidos pelo importador; valida os manifestos, hashes e contagens. Não abre conexão, não autoriza treinamento e não envia ordens.

```python
from futures_lab.profit_flow_pair import analyze_synthetic_pair

dados = analyze_synthetic_pair(
    "artefatos/INDZ26_2026-12-10",
    "artefatos/WINZ26_2026-12-10",
    seconds=5,
)
```

- Aceita IND/WIN ou DOL/WDO do mesmo vencimento explícito, mesma data e janelas de 1, 5, 10 ou 30 segundos. Não troca contratos automaticamente na rolagem. Janela ausente fica nula; não é preenchida com zero nem com o último valor.
- Delta = volume Buyer menos Seller. Desequilíbrio = delta dividido pelo volume Buyer + Seller, nulo se o denominador for zero. RLP, Auction e Cross Trade permanecem separados. Persistência é a sequência assinada de janelas direcionais contíguas da mesma direção, interrompida por lacuna, neutralidade ou inversão.
- Divergência = diferença de desequilíbrio normalizado entre cheio e mini e indicador de sinais opostos. Não subtrai volumes brutos de contratos diferentes. Não é uma estimativa de causalidade ou previsão.
- Grandes lotes: cruza limites inclusivos de 50 e 100 contratos por negócio no cheio, 250 no mini. Registra contagens e volumes por rótulo. Os grupos 50/100 são aninhados, não aditivos; são hipóteses, não parâmetros de produção.
- Não pressupõe ordem dentro do mesmo segundo. A janela só fica disponível, no mínimo, no fim do intervalo, sem assumir latência efetiva. Em ativos esparsos, quantificar janelas pareadas com agressão dos dois lados do par antes de aceitar o indicador.
- Antes do uso real, confirmar o fuso por referência externa, validar cobertura/qualidade e revisar a licença de armazenamento e pesquisa. Este módulo permanece restrito a dados sintéticos.

`python -m unittest discover -s tests -p test_profit_flow_pair.py -v` cobre alinhamento de ambos os pares, fronteiras, limiares, conservação, ausência de antecipação no sufixo, empates temporais, nulos e rejeição de arquivo adulterado ou manifesto não sintético.
