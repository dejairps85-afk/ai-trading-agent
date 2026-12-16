# Y1–Y3 — primeira rodada no Profit

Fontes originais do [commit do Céu](https://github.com/dejairps85-afk/ai-trading-agent/tree/b11a609aa13c535d9989c8ff34afbf9cd9bd3d63/profit/youtube). Profit Pro 5.0.4.45, Editor/Backtest OHLC em M5, 1 contrato e máximo 1; execução nos limites ligada, slippage do painel em 1 tick, tarifas do painel zeradas. Para estimar líquido, descontamos R$ 1,00 no WIN ou R$ 2,40 no WDO por operação fechada, sem descontar slippage novamente. Nenhuma ordem real.

## Triagem

Intervalo solicitado no painel: 16/06–16/12/2026. A sessão de 16/12 ainda estava em andamento. O WDOFUT M5 mostrou aviso de início da base após o começo da janela solicitada: **não há seis meses completos comprovados no WDO**. No WINFUT M5, a Y2 exportou trades de 19/06 a 16/12, o que não é prova de ausência de lacunas entre as datas. Não misturamos os dois ativos.

| Estratégia | Ativo | Operações | Acerto | PF sem tarifa | Antes da tarifa | Após tarifa de referência |
|---|---|---:|---:|---:|---:|---:|
| Y1 EMA9 | WINFUT | 227 | 29,07% | 0,80 | −R$ 978,00 | −R$ 1.205,00 |
| Y1 EMA9 | WDOFUT | 158 | 37,34% | 0,81 | −R$ 1.305,00 | −R$ 1.684,20 |
| Y2 Estocástico + EMA50 | WINFUT | 107 | 42,99% | 1,41 | +R$ 782,00 | +R$ 675,00 |
| Y2 Estocástico + EMA50 | WDOFUT | 80 | 25,00% | 0,39 | −R$ 2.170,00 | −R$ 2.362,00 |
| Y3 canal, original | WINFUT | 0 | — | — | — | — |
| Y3 canal, original | WDOFUT | 0 | — | — | — | — |
| Y3 [R2](QF_Y3_FimatheSimplificado_M5_WIN_WDO_R2.ntsl) | WINFUT | 50 | 28,00% | 0,73 | −R$ 471,00 | −R$ 521,00 |
| Y3 R2 | WDOFUT | 68 | 30,88% | 0,56 | −R$ 1.865,00 | −R$ 2.028,20 |

Todos os originais compilaram (`QFY1EMA9`, `QFY2STOCH`, `QFY3CANAL`). A Y3 compilava, mas reutilizava como máximo/mínimo os valores anteriores do **estado travado**, zerado no início do dia. R2 (`QFY3CANALR2`) separa as séries rolantes do estado do canal e trava os valores das barras fechadas na abertura planejada, com verificação das fronteiras da janela. Compilou e voltou a produzir entradas nos dois ativos sem ajuste de faixa, custos ou parâmetros para procurar lucro. Zero no original é indício de defeito, não rentabilidade zero demonstrada.

## Y2 WINFUT — sensibilidade

| Slippage no painel (ticks) | Operações | Acerto | PF sem taxa | Antes da taxa | Após R$ 1/operação |
|---:|---:|---:|---:|---:|---:|
| 0 | 107 | 42,99% | 1,46 | +R$ 846,00 | +R$ 739,00 |
| 1 | 107 | 42,99% | 1,41 | +R$ 782,00 | +R$ 675,00 |
| 2 | 107 | 42,06% | 1,32 | +R$ 631,00 | +R$ 524,00 |

Cenário de 1 tick: 107 operações reconciliadas com o CSV do Profit (tarifas 0, PnL bruto R$ 782,00), **drawdown sobre operações fechadas e após tarifa: R$ 253,00**, não drawdown intraposição. O CSV fica no ambiente de pesquisa, não no repositório.

| Mês da saída (2026) | Operações | Líquido de referência |
|---|---:|---:|
| Junho (parcial) | 7 | +R$ 140,00 |
| Julho | 15 | −R$ 25,00 |
| Agosto | 16 | +R$ 216,00 |
| Setembro | 19 | +R$ 251,00 |
| Outubro | 21 | +R$ 57,00 |
| Novembro | 14 | +R$ 7,00 |
| Dezembro (parcial) | 15 | +R$ 29,00 |

Recortes cronológicos, sem recalibrar: antes de setembro, 38 operações e +R$ 331,00; de setembro até 15/12 inclusive, 68 operações e +R$ 376,00. O recorte posterior é parte do agregado que já examinamos, **não validação independente inédita**. A última operação do dia parcial de 16/12 contribuiu −R$ 32,00 após taxa. Não há sensibilidade mensal em 0/2 ticks nem drawdown verificado para as demais linhas.

**Decisão de pesquisa:** preservar Y2 WIN M5 sem alterações e validar primeiro num período sem inspeção prévia, com cobertura verificada por pregão. Critério para seguir ao Replay dessa candidata: resultado líquido positivo no período novo também com 2 ticks no painel, sem depender de um único pregão; revisar distribuição mensal, custos e maior perda. Não promover Y1, Y2 WDO ou Y3R2 com esta amostra. O Replay do **scalper de 15s/4R/5R** é outro experimento e não valida Y2. Sem ordem real.

## Protocolo do reteste Y2 WIN, fixado antes de rodar

- **Janela candidata:** 01/01–31/05/2026. Confirmar que não foi usada para selecionar parâmetros desta Y2 e verificar cobertura por sessão e rolagem antes de qualificá-la como teste independente. Se insuficiente, registrar lacunas e usar uma janela prospectiva fechada, sem escolher datas por resultado.
- **Fonte congelada:** [Y2 original no commit do Céu](https://github.com/dejairps85-afk/ai-trading-agent/blob/b11a609aa13c535d9989c8ff34afbf9cd9bd3d63/profit/youtube/QF_Y2_EstocasticoLento_EMA50_M5_WIN_WDO.ntsl), blob Git `945b0470412624b1f8ab026f28e063044ff2695a`, conferido idêntico em `research/qf-paper-gate`. WINFUT, M5/OHLC, conta Simulador/Editor, 1/1, alvo/stop 300/150 pontos, máximo três entradas por dia, janela 09:15–13:45 e zeragem 14:00; mesmos inputs da base. Qualquer ajuste fica numa variante posterior.
- **Medição:** replicar cenários 0, 1 e 2 ticks do painel, sem assumir custo por perna. Comparar bruto/líquido com custos alternativos de R$0,51 e R$1 por ida e volta; lucro por sessão/mês, fator de lucro líquido, concentração e drawdown fechado, intraposição apenas se mensurável. Para passar ao Replay, exigir líquido positivo também a 2 ticks no cenário R$1 e resultado ainda positivo retirando o melhor dia. Uma janela incompleta ou já usada não aprova a Y2.
- **Status:** ver execução e decisão abaixo. Preservar o Replay separado da 20R e não alterar o MT5.

## Reteste executado: janeiro a setembro de 2026

A pedido de Dejair, a janela principal foi ampliada para **01/01–30/09/2026**, mantendo Y2 original, WINFUT (BMF, não Replay), M5/OHLC, 1 contrato/máximo 1, execução nos limites ligada. O Editor e o Resumo confirmaram a janela e os três valores de slippage no painel. Conta Simulador; nenhuma ativação da Y2 em Automação. O Profit exibiu custo zero; foi descontado dos CSVs **R$0,51 por contrato ida e volta**, sem duplicar a derrapagem. Primeira/última saída exportada: 05/01 e 30/09, com operações nos nove meses. Isso não certifica cada sessão, a rolagem ou a sequência intrabar. Os CSVs ficaram no servidor.

| Ticks no painel | Operações | Bruto | Líquido a R$0,51 | PF líquido | DD de operações fechadas | Jan–mai, 96 operações | Jun–set, 61 operações |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 157 | R$505,00 | +R$424,93 | 1,1451 | R$722,50 | −R$94,96 | +R$519,89 |
| 1 | 157 | R$279,00 | +R$198,93 | 1,0645 | R$795,50 | −R$284,96 | +R$483,89 |
| 2 | 157 | R$179,00 | +R$98,93 | 1,0311 | R$834,50 | −R$350,96 | +R$449,89 |

A 1 tick, acerto bruto 37,58%. Líquido mensal a R$0,51: janeiro −R$0,16; fevereiro +R$136,37; março −R$114,71; abril −R$237,22; maio −R$69,24; junho +R$17,39; julho −R$17,65; agosto +R$223,84; setembro +R$260,31. Junho–setembro inclui meses da rodada anterior, não é confirmação independente. Jan–mai, o trecho que não entrou na rodada original, ficou negativo nos três cenários, inclusive antes da tarifa (−R$46 a 0 ticks). No cenário de estresse de R$1, a rodada inteira fecha +R$348 / +R$122 / +R$22; a 2 ticks fica negativa sem o melhor dia. **Não aprovar a Y2 para Replay com este resultado.** Manter como hipótese de pesquisa sem reajustar no trecho já examinado. A 20R continuou seu Replay separado.

SHA-256 dos CSVs: 0 ticks `8eb88f50398ff8c7099125faaa0a8ca7bb43cc816fbf77bb6e87ffbb7ad05e22`; 1 tick `6a7ca84c1c63619d2735678d96810f019d0226e129221ed03c43dbb0d0b8faeb`; 2 ticks `6afc1872b396f0b8bb9da17d5f1c4700b5cd243114dfe6f0e8665c54bc51d9ac`.

## Y2 em Renko nativo: 10R, 16R e 20R

WINFUT série contínua (BMF, sem prefixo Replay), Profit Pro 5.0.4.45, OHLC, 1 contrato/máximo 1, 1 tick de slippage no painel, execução nos limites ligada, Y2 original intacta, alvo 300 e stop 150 pontos. Custos do painel em zero, então o líquido abaixo desconta R$0,51 uma vez por contrato e operação completa. Sem ativar a Y2 no Simulador em tempo real. A Pressão do Book 20R é outra estratégia e seu Replay permaneceu rodando.

**Tentativa na janela de 01/01–30/09/2026:** o Profit manteve aviso de início de base nos três gráficos, mesmo após ampliar o zoom e percorrer a barra do gráfico até datas anteriores. Os pontos abaixo são os mais antigos visualizados, não certificação da primeira barra da série. Os resultados parciais não são comparáveis entre si:

| Renko | Barras antigas visualizadas | Operações mostradas | Bruto | Líquido após R$0,51 |
|---|---|---:|---:|---:|
| 10R | 22/10, posterior ao fim pedido | 0 | — | **Sem cobertura útil da janela; não é resultado zero** |
| 16R | 26/06 | 88 | −R$544,00 | −R$588,88 |
| 20R | 20/02 | 279 | −R$96,00 | −R$238,29 |

**Controle na janela comum de 16/11–16/12/2026:** o painel não exibiu aviso de início tardio, mas 16/12 ainda era parcial. Não é validação de cobertura pregão a pregão nem comparação com a janela M5 de janeiro a setembro.

| Renko | Operações (painel) | Acerto bruto | PF bruto | Bruto | Líquido após R$0,51 |
|---|---:|---:|---:|---:|---:|
| 10R | 66 | 36,36% | 1,11 | +R$142,00 | **+R$108,34** |
| 16R | 61 | 32,79% | 0,95 | −R$69,00 | **−R$100,11** |
| 20R | 51 | 23,53% | 0,60 | −R$489,00 | **−R$515,01** |

A [Nelogica documenta os limites de histórico](https://ajuda.nelogica.com.br/hc/pt-br/articles/360060298951-Limite-de-visualiza%C3%A7%C3%A3o-de-candles) e a influência da volatilidade e do tipo de gráfico. Não foi contratado nenhum recurso. A leitura do estocástico e da EMA passa a usar tijolos, não minutos; OHLC não valida sequência intrabar. Só 10R ficou positivo no controle recente, sem base para aprovação ou extrapolação a janeiro–setembro.
