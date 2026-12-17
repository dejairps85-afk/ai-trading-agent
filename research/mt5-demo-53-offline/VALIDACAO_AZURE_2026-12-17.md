# QuantumFlow: validação Clear Demo no Azure — 17/12/2026

**Estado:** integração em observação; envio autônomo desabilitado. Nenhuma ordem real. A execução manual do teste mecânico isolado não constitui decisão do modelo.

## Alterações versionadas

| Commit | Mudança |
|---|---|
| [f9fac8b](https://github.com/dejairps85-afk/ai-trading-agent/commit/f9fac8b90ab14d528ab6abb77ebaf2ddf36dc97f) | Emissor experimental, desabilitado por padrão, bloqueio de conta não-demo e de tentativa repetida. |
| [6aabb9e](https://github.com/dejairps85-afk/ai-trading-agent/commit/6aabb9ea6d24dce8bbf1890f25325eb9c8604673) | Diário encadeado, confirmação de persistência, ciclo contínuo, supervisor por ticket e fechamento explícito do SQLite. 39 testes no Windows. |
| [0004ae9](https://github.com/dejairps85-afk/ai-trading-agent/commit/0004ae9d6edd8409091d66dd7c1b3ed72b85b2ac) | Filtro de sessão em America/Sao_Paulo separado do relógio UTC. Perfil 11/11 e produtor 61/61 no Windows. |
| [3c013cd](https://github.com/dejairps85-afk/ai-trading-agent/commit/3c013cdebcd290f9bd5b12d7680573f507c0d838) | Cutoff e prazos gravados em UTC real, sem subtrair 10.800 s pela segunda vez. Produtor 62/62 no Windows. |

O deslocamento de 10.800 s foi verificado apenas no feed Clear Demo, vencimentos e janela amostrados. O relógio do Windows não foi alterado. O código dos modelos, pesos, originais e a main não foram modificados.

## Evidência operacional

- [Ciclo mecânico demo](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7808030087): compra e venda de fechamento de um WDOF27; stop e alvo confirmados na posição; histórico confirmou a saída; conta zerada. O stop não disparou. Nenhum sinal autônomo foi usado.
- [Antes da correção do filtro](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7810055384): 274 consultas, ticks nos dois ativos, nenhuma previsão ou abstenção. O filtro de sessão lia UTC como se fosse Brasília.
- [Após corrigir o filtro](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7810626386): 16 bins fechados, 54 previsões, 26 abstenções. O alvo ainda chegava ao diário com horário três horas atrás.
- [Após corrigir os prazos](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7810868475): 60,3 s, 140 consultas, 14 bins, 50 previsões, 20 abstenções e 70 confirmações de persistência. Original pareado: 7 previsões, máximo 50,7036%, nenhuma ≥53%; nenhum ack elegível. Os quatro acks mais próximos ao período ao vivo chegaram entre 4,242 e 6,198 s depois do início do alvo. Estes são atrasos observados no ciclo do sinal, não latência de rede. Zero ordens na rodada.

## Próximo aceite

Correlacionar, por bin e por perna, primeira chegada registrada ao cruzar o cutoff, fechamento do bin pareado, fim da inferência e confirmação da gravação; separar aquecimento dos bins ao vivo sem excluir amostras retrospectivamente. A correção não deve estender o prazo, afrouxar frescor ou baixar o corte de 53%. Só considerar o ciclo autônomo validado quando uma previsão original no prazo passar as travas, exclusivamente na Clear Demo, e forem comprovados aceitação, proteção, saída no histórico e posição zerada.

Não publicar arquivos brutos de mercado, preços dos ticks, conta, detalhes de acesso ou segredos.
