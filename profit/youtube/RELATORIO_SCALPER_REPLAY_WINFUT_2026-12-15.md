# Scalper no Profit: Replay do WINFUT de 15/12/2026

**Resultado principal:** no gráfico de **15 segundos**, o Profit registrou **502 operações fechadas e +R$ 427,00 antes das taxas**. O painel mostrou **−R$ 75,00** com o custo configurado de R$ 1,00 por operação. Ao reprecificar os mesmos fills pela referência B3 de **R$ 0,51 por contrato, entrada e saída somadas**, o resultado fica **+R$ 170,98**. A diferença vem exclusivamente do custo adotado, não de um novo Replay.

## Configuração reproduzida

- Profit Pro 5.0.4.45, conta **Simulador**, mesma fita histórica **[R] WINFUT**, diferente do WINQ26 mostrado no [vídeo de Edgard Matos](https://youtu.be/FQBdgIHDTn8).
- Três carteiras separadas: SCALPR15S (15 s), SCALPR4R (4R) e SCALPEREDGARD15S (5R). Um contrato por ordem e no máximo um em posição em cada carteira.
- Sem posição, candle de alta sinaliza compra; candle de baixa sinaliza venda. Alvo 30 pontos, gatilho de stop 100 pontos e folga do stop-limit de 100 pontos. A folga não garante o preço de saída.
- Envio quando a condição é satisfeita, sem aguardar o primeiro fechamento; múltiplos envios e alterações na mesma barra habilitados. Janela 09:05–17:00 no relógio do Replay, sem zeragem automática. Fita iniciada às 08:55, rodada a 4× e pausada às 17:15:06, sem encerrar o Replay nem forçar saídas.

## Resultados por carteira

| Gráfico | Operações | Vencedoras | Antes das taxas | Custo do Profit | Líquido no Profit | Custo ref. B3 | Líquido recalculado |
|---|---:|---:|---:|---:|---:|---:|---:|
| 15 s | 502 | 79,88% | +R$ 427,00 | R$ 502,00 | −R$ 75,00 | R$ 256,02 | **+R$ 170,98** |
| Renko 4 | 490 | 77,35% | +R$ 94,00 | R$ 490,00 | −R$ 396,00 | R$ 249,90 | **−R$ 155,90** |
| Renko 5 | 458 | 75,11% | −R$ 182,00 | R$ 458,00 | −R$ 640,00 | R$ 233,58 | **−R$ 415,58** |

O [material da B3](https://edu.b3.com.br/day-trade) publica R$ 0,51 como referência máxima de tarifas e emolumentos para um WIN no day trade, ida e volta. A tarifa efetiva depende do volume; os R$ 0,17 mencionados pela [Clear](https://atendimento.clear.com.br/artigo/4227-quais-sao-os-tipos-e-valores-das-taxas-de-registro-cobrados-pela-bolsa) se referem ao registro médio, não ao custo total. Os dois cenários de custo são alternativos, não cumulativos. O recálculo não inclui derrapagem adicional ou outras despesas.

## Evidências e limites

- O Perfil de Desempenho confirmou preços executados, número de operações e custo do Simulador. O resumo individual mostrava zero posições e zero ordens abertas às 17:15:06. O 4R registrou a última saída às 17:00:09; portanto os totais vão até a pausa, não equivalem a um balanço exato às 17:00.
- Nenhuma rejeição apareceu no filtro de 14 a 16/12 das três carteiras. O 5R exibiu 458 cancelamentos no filtro correspondente; no 4R, os eventos finais mostram cancelamento do stop após execução do alvo. Não foram aferidos todos os cancelamentos, alterações, picos por minuto ou eventual limite compartilhado.
- [O Replay tem regras próprias de fila](https://ajuda.nelogica.com.br/hc/pt-br/articles/49763577970203-Como-funciona-a-fila-de-execu%C3%A7%C3%A3o-de-ordens-no-simulador). Os fills simulados não demonstram que a mesma execução ocorreria em mercado. Não houve ordens reais.

## Decisão

Manter o **15 s** como candidato para novos testes em simulação. As 502 operações transformaram uma margem média de **R$ 0,34 por operação** em R$ 170,98 naquele dia, mas 171 operações sofrendo um tick adicional de custo cada já consumiriam todo o lucro. O próximo teste deve repetir a configuração em pregões não usados nesta avaliação, sem ajustar parâmetros, e registrar resultado líquido por dia, drawdown e sensibilidade a custo e derrapagem.

Relatório exclusivo do scalper. A Y2 e as demais estratégias têm documentação própria.
