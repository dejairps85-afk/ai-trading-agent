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
