# QuantumFlow — guia de reprodução e auditoria do Galego

Este guia é para a equipe continuar os experimentos sem recomeçar a investigação nem tratar resultado preliminar como validação. Atualizado em 16/12/2026. O trabalho descrito aqui é exclusivamente de pesquisa e simulação.

## Onde está cada coisa

- [Referências dos canais e catálogo de hipóteses](CANAIS_YOUTUBE_ESTRATEGIAS.md), [playbook NTSL do Céu](PLAYBOOK_ROBOS_PROFIT_YOUTUBE.md) e [lições com resultados medidos do Galego](GALEGO_LICOES_BACKTEST_2026-12-16.md).
- [Protocolo Y1–Y3 e commit de referência](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7778068613). Deixar as estratégias originais preservadas; versionar qualquer correção separadamente.
- [Coleta MetaTrader](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7772076032) e [auditoria da V63](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7775131591) são trilhas separadas. O scalper e Y1–Y3 não substituem nem o motor QuantumFlow nem a V63.

## Editor do Profit: um teste reproduzível

1. Abra Estratégia de Execução nova no Editor, importe o fonte fixado pelo commit, compile e salve sem sobrescrever a estratégia anterior. Deixe o botão de opt-in desligado no fonte. No painel do **Backtest**, verifique estratégia, ativo, periodicidade e os parâmetros efetivamente aplicados (o rótulo do gráfico pode divergir do botão e a troca de aba pode usar os inputs da aba anterior).
2. Para Y1–Y3, gráficos M5, WIN e WDO separados, `AtivoQF=1` para WIN e `2` para WDO, 1 contrato/máximo 1, sem misturar série contínua com vencimentos ou omitir rolagem. Verifique os avisos de cobertura, primeiras/últimas barras, pregões sem barras e pregões sem operações. O intervalo que o painel exibe não prova que todos os pregões daquela janela estão carregados. Não conte 16/12 como sessão completa em uma coleta intradiária.
3. Fixe a configuração e use janela comum nos comparativos. Reporte por mês, preserve um período posterior intocado e não retune no holdout. Documente a unidade efetiva da derrapagem: painel de 1 tick não deve ser automaticamente rotulado como 1 tick **por perna** sem verificação. Sensibilidade a 0/1/2 ticks deve alterar apenas esse parâmetro e registrar sua unidade. Se o painel cobrar zero, aplique uma vez o cenário de R$ 1,00 WIN ou R$ 2,40 WDO por operação completa. Se já houver custo no painel, não desconte a mesma tarifa novamente.
4. Reporte data/ativo/gráfico/commit, modo, número de operações, acerto, fator de lucro, resultado antes/depois de taxa, drawdown e saídas não resolvidas. Guarde evidência da compilação, painel e trades. [OHLC, documentação da plataforma](https://ajuda.nelogica.com.br/hc/pt-br/articles/12742147789851-Backtest-OHLC): não demonstra a ordem real dos eventos dentro da barra. Para dúvidas de sintaxe, testar uma sonda mínima antes de reescrever estratégia. Exemplo: `GraphicInterval()` retornou 1 no M5 observado; a condição `=5` deixou uma variante Trap sem entradas.

### Estado verificado das candidatas

Commit de origem `b11a609aa13c535d9989c8ff34afbf9cd9bd3d63`; três arquivos recuperados. Y1 compilou no Profit Pro 5.0.4.45 como `QFY1EMA9`. Rodada inicial com série contínua, M5/OHLC, 1 contrato, slippage configurado em 1 no painel, execução nos limites ligada e custos do painel zerados:

| Ativo | Operações | Acerto | PF | Antes da taxa | Após taxa de referência |
|---|---:|---:|---:|---:|---:|
| WINFUT | 227 | 29,07% | 0,80 | −R$ 978,00 | −R$ 1.205,00 |
| WDOFUT | 158 | 37,34% | 0,81 | −R$ 1.305,00 | −R$ 1.684,20 |

O painel indicava **16/06–16/12/2026**, com a última sessão ainda em andamento; no WDO M5 apareceu alerta de início da base. Esses são resultados preliminares do trecho carregado, **não seis meses íntegros confirmados**. Não foram medidos nesta rodada a distribuição mensal, drawdown ou sensibilidade. Y2 (estocástico + EMA50) e Y3 (canal Fimathe simplificado) não têm resultado confirmado neste registro.

## Replay intrabar: repetir o scalper sem confundir com OHLC

- Referência: [tutorial de Edgard Matos](https://youtu.be/FQBdgIHDTn8) e os prints de configuração. Instância usa direção do candle quando sem posição, alvo 30, gatilho de stop 100 e folga stop-limit 100 pontos. Folga não garante execução. Um ganho pequeno por trade torna o resultado muito sensível a custo, rejeição ou atraso.
- Abra o ícone **Requisitar Replay** na configuração de Automação e selecione a data. Se a barra geral disser “Invalid date”, isso não encerra o diagnóstico: foi possível requisitar **15/12/2026** pelo ícone dentro da automação. Confirme `[R]` no ativo **e** conta **Simulador** antes de armar. O que carregou foi **[R] WINFUT**, não o WINQ26 do vídeo. Não substitua por mercado ao vivo.
- Em Geral: mesma estratégia, 1 contrato por ordem/máximo 1, atualização somente após vencimento, periodicidades 15 s, Renko 4R e 5R em carteiras de Replay separadas. Confirme os inputs da automação, não do Editor. Em Entrada: compra/venda, enviar ao satisfazer condição, **não** esperar fechamento para a primeira execução, permitir múltiplos envios e alterações na mesma barra, intervalo 09:05–17:00, sem zeragem automática. Em Saída: regras do código, sem OCO externo que as substitua. [Documentação da Nelogica](https://ajuda.nelogica.com.br/hc/pt-br/articles/8865257831195-Como-utilizar-a-Automa%C3%A7%C3%A3o-de-Estrat%C3%A9gias).
- Armar só o grupo de Replay e iniciar a fita uma vez, com os três relógios sincronizados. Registre velocidade, horário efetivo, posições abertas e relação sinal → ordem → execução/rejeição em cada carteira. Não confunda preço executado no Simulador com preço executável em conta real. Em 16/12, as três carteiras foram verificadas em execução na fita histórica e **cada uma apresentou confirmação de ordem simulada** após 09:05. A sessão de teste ainda estava aberta; P&L final e comparação por gráfico ficaram pendentes.
- Não mexa em outras automações nem no MT5 durante a captura. Ao fechar a comparação, separe P&L realizado e posições abertas. Uma posição não zerada às 17:00 deve ser relatada como tal, não marcada como operação vencedora fechada.

## Evidência que muda uma decisão da equipe

- **Não promover por acerto bruto.** Renko 5R fez mais antes da taxa no ensaio OHLC, mas o número de operações consumiu a vantagem. Mesmo 4R, o menos negativo descontando tarifa, não ficou positivo. Compare janelas, custos e condições de fill antes de escolher um gráfico.
- **Não chamar uma aproximação de paridade.** Na V63, a sequência de negócios usada para o delta original não é recuperável de OHLCV sozinho; agressão nativa é outra entrada. Repetir ordens congeladas prova que o Editor registra aquelas ordens, não que a estratégia gera novos sinais. Audite a primeira divergência antes de comparar desempenho.
- **No MT5, separar feed, relógio, modelo e execução.** A paridade de inferência com os mesmos vetores não valida o feed nem ordens. Reconcilie timestamps/semântica dos flags por fonte, preserve conflitos para auditoria e só compare a janela efetivamente coberta. Dados brutos, credenciais e modelos privados não entram em reporte público.
- **Não otimizar para resgatar um resultado negativo visto.** Use o scalper simples como referência de execução, depois teste hipóteses separadas: horários; stop ATR versus stop fixo com mesma entrada; rompimento versus reversão. Se o experimento falhou, preserve o negativo e a configuração que o gerou.

## Resultado auditado: scalper no Replay do WINFUT de 15/12/2026

Profit Pro 5.0.4.45, somente **Simulador**, três carteiras independentes em paralelo na mesma fita [R] WINFUT, um contrato por ordem e por posição. Fita iniciada às 08:55; configuração de execução 09:05–17:00, ao satisfazer a condição, múltiplos envios na barra, sem esperar fechamento inicial e sem zeragem automática. Alvo 30 pontos, gatilho de stop 100 pontos, folga stop-limit 100 pontos. Velocidade observada após configuração: 4×. Relógio pausado às **17:15:06** da fita, sem forçar encerramentos. Não é o WINQ26 do vídeo.

| Gráfico | Operações fechadas | Vencedoras | P&L antes do custo | Custo no simulador | P&L líquido |
|---|---:|---:|---:|---:|---:|
| 15 segundos | 502 | 79,88% | +R$427,00 | R$502,00 | **−R$75,00** |
| Renko 4 | 490 | 77,35% | +R$94,00 | R$490,00 | **−R$396,00** |
| Renko 5 | 458 | 75,11% | −R$182,00 | R$458,00 | **−R$640,00** |
| Total aritmético (mesma fita) | 1.450 | — | +R$339,00 | R$1.450,00 | **−R$1.111,00** |

Fontes observadas no Profit: Performance Profile → Operations, Summary individual e Order List → Rejected (filtro de 14 a 16/12). O Profile já aplicou **R$1 por operação fechada**, com R$0 na coluna separada de comissões; não descontar novamente. No instante da captura, as três carteiras tinham zero posições e zero ordens abertas. O agregado inclui saídas após o corte, sem novas entradas pós-corte verificadas em detalhe: no 4R, a última saída registrada ocorreu às 17:00:09. Portanto o agregado acima é realizado até a pausa, não um balanço pontual exatamente às 17:00.

Nenhuma rejeição apareceu no filtro consultado das três carteiras. O 5R exibiu 458 cancelamentos no filtro específico; no 4R os eventos finais mostram cancelamento do stop após execução do alvo. Não foi apurado o total de alterações, o volume por minuto, cancelamentos das outras duas carteiras nem eventual limite compartilhado. A ausência de rejeições listadas não comprova ausência de throttling. Ver [limites de ordens](https://ajuda.nelogica.com.br/hc/pt-br/articles/4415261192987) e [fila de execução no simulador](https://ajuda.nelogica.com.br/hc/pt-br/articles/49763577970203).

**Decisão:** nenhuma variante merece promoção com base neste teste. Os 15 s perderam menos neste único pregão, mas os R$502 de custo consumiram o ganho bruto. O resultado não estabelece superioridade de um gráfico nem equivalência de execução com conta real. Sem ordens reais, sem mudança na main e sem tocar na coleta MT5.

### Sensibilidade com a referência de custo da B3 (16/12/2026)

**R$1,00 por contrato ida e volta foi o custo configurado no simulador, não uma tarifa da B3.** A [B3 Educação](https://edu.b3.com.br/day-trade) publica **R$0,51** como referência de custo máximo de emolumentos e tarifas da bolsa para 1 WIN no day trade, somando entrada e saída. A [tabela de futuros](https://b3.com.br/pt_br/produtos-e-servicos/tarifas/listados-a-vista-e-derivativos/renda-variavel/tarifas-de-ibovespa-e-indice-brasil-50/futuros-e-estruturadas/) varia por volume; os R$0,17 da [Clear](https://atendimento.clear.com.br/artigo/4227-quais-sao-os-tipos-e-valores-das-taxas-de-registro-cobrados-pela-bolsa) referem-se ao registro médio, não ao custo total.

Sem rodar de novo nem mudar os fills, substituindo o custo do simulador por R$0,51 ida e volta (sem somar os dois), o Replay de 15/12 teria: **15 s +R$170,98; 4R −R$155,90; 5R −R$415,58**. Os 15 s mudam de sinal nesta hipótese. Com as 502 operações do replay, a margem estimada é de cerca de R$0,34 por operação após tarifa da bolsa e antes de fricções adicionais. Um único pregão, execução simulada e forte sensibilidade a custos não sustentam promoção. Manter R$1 como cenário de estresse e validar o custo efetivo em nota de corretagem, sem confundir com derrapagem.

Na rodada já auditada do Y2 WINFUT M5 (107 operações), a mesma substituição resulta em **+R$727,43 com 1 tick** e **+R$576,43 com 2 ticks** no painel, sem substituir os resultados originais e sem representar uma janela nova.
