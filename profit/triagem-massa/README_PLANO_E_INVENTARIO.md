# Triagem em massa WIN/WDO — inventário, protocolo e plano executável

Data: 2026-12-15 (America/Porto_Velho)

## Conclusão do inventário local

Não foi possível executar triagem real de milhares de variantes neste ambiente porque
`~/workspace` não contém série histórica local utilizável de WIN/WDO com pelo menos
6 meses. A busca por CSV/NPZ/Parquet/JSON/ZIP encontrou principalmente saídas de
ferramentas, modelos WIN congelados e scripts; em `workspace/qf019-pareado/` há
código NTSL/MQL5/Python e artefatos de modelos, mas não os caches brutos MT5/Profit.

Dados conhecidos do projeto que estão na VM, não neste workspace:
- Profit QF008: 75 CSVs, 22 sessões WDO/DOL e 9 pares WIN/IND, aproximadamente
  2026-11-11 a 2026-12-11; insuficiente para 6 meses e pós-setembro.
- MT5 WDOF27/DOLF27 recuperado: 6 sessões em dezembro/2026; insuficiente.
- ProfitChart na VM mostrou backtest OHLC de outubro a dezembro/2026 nas rodadas
  recentes; também insuficiente e regime pós-setembro/eleições.

Portanto nenhum resultado de triagem real é afirmado aqui. O self-test usa fixture
sintética apenas para validar o script e não é resultado de mercado.

## Script pronto

`triagem_massa.py` gera grade de 34.560 variantes em famílias limitadas:
EMA cross, EMA+VWAP, rompimento, pullback, agressão e agressão+VWAP.
Parâmetros discretos/coarse: EMA, canal, ADX mínimo, imbalance, horizonte,
alvo/stop em ticks e máximo de trades/dia. Use `--limit 3000` a `--limit 8000`
para primeira triagem estratificada determinística; grade completa só com dados
e tempo de CPU validados.

Execução quando houver CSVs:

```bash
python3 triagem_massa.py --win dados/WIN_M1.csv --wdo dados/WDO_M1.csv \
  --limit 5000 --out resultados
python3 triagem_massa.py --self-test --out resultados-selftest
```

Formato CSV por ativo:
`timestamp,open,high,low,close,volume,aggression_buy,aggression_sell,contract`
As colunas de agressão/contrato são opcionais; sem agressão, famílias de agressão
são puladas, nunca reconstruídas a partir de volume.

## Protocolo anti-overfit

- Sinal causal no fechamento da barra; entrada no open da barra seguinte.
- Uma posição por vez; janela 09:15–13:45, flat 14:00 America/Sao_Paulo.
- Stop antes do alvo se ambos forem atingidos na mesma barra OHLC.
- Custos: WIN R$1,00/trade e WDO R$2,40/trade, ida+volta.
- Slippage principal: 1 tick por perna; robustez exige também líquido positivo
  no treino com 2 ticks por perna.
- Seleção preferencial: pelo menos 6 meses pré-setembro do ano mais recente
  disponível. Pós-setembro é regime separado/reportado, não escolhe parâmetro.
- Dentro da seleção: treino = primeiros 80% cronológicos; holdout = últimos 20%.
- Walk-forward simples: 3 blocos cronológicos no treino; exige pelo menos 2 positivos.
- Meses separados no CSV de saída (`monthly_train`, `monthly_holdout`).
- Mínimo de 30 trades no treino para entrar no ranking.
- Correção por múltiplos testes: p-value aproximado diário com Bonferroni e BH
  (`p_bonferroni`, `p_bh`). Isso é triagem, não prova estatística final.
- Critério `robust=true`: treino líquido >0, PF>1,10, holdout líquido >0,
  pelo menos 2/3 folds positivos e treino positivo com slippage 2 ticks/perna.
- Só variantes `robust=true`, estáveis por mês e com vizinhança de parâmetros
  não degenerada devem ser portadas para NTSL e retestadas no Profit.
- Depois do Profit backtest, Replay/Simulador apenas para as sobreviventes.

## Dados necessários para executar de verdade

Exportar da VM/Profit/MT5, sem misturar contratos indevidamente:
1. WIN e WDO M1 (ou M2/M5 consistente) por pelo menos 6 meses pré-setembro,
   idealmente jan–ago do ano analisado, com contrato identificado por barra.
2. OHLCV e, se disponível/validado, agressão compradora/vendedora por barra.
3. Manifesto com fonte, timezone America/Sao_Paulo, regra de roll/contrato,
   período, linhas e SHA-256.
4. Separar pós-setembro como regime de estresse, sem usar para escolher vencedor.

Se o Profit só fornecer outubro–dezembro, a triagem pode rodar como exploração
pós-setembro, mas não deve selecionar estratégia “consistente” nem substituir a
validação pré-setembro de 6 meses pedida.
