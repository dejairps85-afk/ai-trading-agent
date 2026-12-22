# QF-Y7 — Super Scalp Keltner Protegido

Estratégia independente para **WIN no gráfico de 1 minuto**, inspirada apenas nas regras públicas apresentadas no vídeo “Parece até ilegal: esse robô acertou 87% das operações”. Não utiliza nem reproduz código do autor.

## Estratégia apresentada no vídeo

- Keltner período 7, desvio 1.
- Venda quando o candle fecha acima da banda; compra quando fecha abaixo.
- Alvo de 40 pontos.
- Sem stop por operação; saída alternativa na banda oposta.
- Janela 11h–14h30.
- Meta diária de R$120 e perda diária de R$350 por contrato.
- Resultado anunciado: 87% de acerto, fator de lucro 1,47 e 3.695 operações em aproximadamente um ano.

Taxa de acerto alta não elimina risco: com alvo de R$8 por contrato e perda diária muito maior, poucos dias extremos podem consumir muitos ganhos. O vídeo também relata perda forte durante notícia.

## O que a Y7 muda

1. Entrada somente após o preço voltar para dentro do Keltner; não repete vendas/compras enquanto permanece esticado.
2. Filtro de lateralidade pela inclinação da EMA50, distância da tendência, ATR e tamanho da vela.
3. Stop obrigatório por operação, breakeven e limite temporal.
4. Cooldown e máximo de operações.
5. Perda diária inicial de R$240, inferior aos R$350 do vídeo.
6. Travas desligadas por padrão e uso exclusivo no simulador.

Essas mudanças buscam reduzir o risco de cauda e o excesso de operações correlacionadas. Elas podem diminuir a taxa de acerto; o objetivo é melhorar resultado líquido, drawdown e estabilidade, não maximizar o percentual de trades vencedores.

## Comparação obrigatória

Rodar as duas versões nos mesmos dados:

| Variante | Entrada | Alvo | Stop por operação | Limite diário |
|---|---|---:|---:|---:|
| A — baseline do vídeo | fechamento fora | 40 pts | nenhum | +120/−350 |
| B — Y7 protegida | retorno confirmado | 40 pts | 120 pts + BE | +120/−240 |
| C — ablação | retorno confirmado, sem filtro EMA50 | 40 pts | 120 pts + BE | +120/−240 |

Protocolo:

1. Seleção em 20 pregões e validação intocada nos 10 pregões seguintes.
2. Replay em velocidade 1x para finalistas; 2x apenas como diagnóstico secundário.
3. Incluir custo informado de R$0,51 por operação e slippage de 1 tick.
4. Usar uma ordem/posição por vez e conferir fila/execução no simulador.
5. Registrar lucro líquido, fator de lucro, drawdown máximo, payoff, taxa de acerto, operações/dia, pior dia e sequência de perdas.
6. Reprovar se o resultado depender de um único mês, se piorar muito fora da amostra ou se a trava diária não coincidir com o relatório do Profit.

## Configuração inicial

- WIN, gráfico M1.
- Quantidade por ordem e quantidade máxima iguais a 1.
- Envio no fechamento do candle.
- Automação do Profit com meta +R$120 e perda −R$240 como trava externa.
- `HabilitarSimulador(False)` no arquivo; ativar somente na cópia de teste.

A Y7 somente poderá ser chamada de melhor que o baseline depois de vencer no conjunto de validação e no replay, com menor drawdown e sem erro de execução.
