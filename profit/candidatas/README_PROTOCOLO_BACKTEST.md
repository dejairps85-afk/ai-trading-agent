# Candidatas NTSL WIN/WDO — protocolo backtest anti-overfit

Status: código local **não compilado no ProfitChart** nesta entrega. Nemotron **não consultado** nesta etapa. Somente Backtest/Replay/Conta de Simulação; nunca conta real.

## Arquivos
1. `QF_C1_Agressao_VWAP_Tendencia_WIN_WDO.ntsl` — M1; agressão persistente de barras fechadas + lado da VWAP + EMA9/21 + distância máxima da VWAP. Confirmar no Editor o significado de `VWAP(TipoVWAP)`/`TipoVWAP=0` na versão instalada.
2. `QF_C2_Rompimento_Pullback_ADX_ATR_WIN_WDO.ntsl` — M1; rompimento Highest/Lowest 20 arma setup, entrada no pullback à EMA9 com ADX>=20 e ATR em faixa.
3. `QF_C3_Renko_Tendencia_Gestao_WIN_WDO.ntsl` — Renko nativo; EMA6/21/62 + ADX + 2 tijolos fechados; breakeven/trailing. Pré-fixar tamanho Renko por ativo antes do ensaio (ex.: WIN 10R ou 20R; WDO 5R ou 10R), sem trocar após ver resultado no mesmo período.

## Parâmetros comuns pré-fixados
- `AtivoQF=1` WIN, `AtivoQF=2` WDO, casando com gráfico/contrato vigente.
- Janela 09:15–14:00 America/Sao_Paulo, última entrada 13:45, flat 14:00.
- 1 contrato, uma posição, perda diária estimada máxima R$250.
- WIN tick 5, ganho 150, stop 75, folga 10. WDO tick 0,5, ganho 15, stop 7,5, folga 1.
- Máx. operações/dia: C1=5, C2=4, C3=6. Horizonte: C1=10min, C2=20min, C3=30min avaliado por barra/tijolo.
- Travas `HabilitarSimulador`/`AceitarAgressaoNativa` começam False; ligar só após confirmar visualmente simulação/backtest/replay.

## Ordem de teste
1. Criar cada uma como **Estratégia de Execução** no Editor, compilar e registrar erros/avisos. Importação oficial é `.psf` exportado pelo Editor; não presumir importação direta de `.ntsl`.
2. Validar plots/sinais sem executar: C1 sinal/desequilíbrio/VWAP/EMAs; C2 sinal/ADX/ATR/canal; C3 sinal/EMAs/ADX.
3. Backtest OHLC primeiro, WIN e WDO separados, mesmo intervalo para as 3 candidatas e baseline v63. Custos WIN R$1,00 e WDO R$2,40 ida+volta; slippage principal 1 tick/perna, sensibilidades 0 e 2 ticks totais.
4. Registrar período, trades, líquido, PF, acerto, média/trade, drawdown, maior sequência, dias positivos/negativos/sem trade, saídas alvo/stop/tempo/flat.
5. Só avançar para Replay em simulação se líquido após custos+slippage 1 tick for positivo e não depender de poucos trades/dias.

## Anti-overfit
- Não otimizar grade ampla no período inteiro. Qualquer ajuste: uma hipótese por vez, pré-registrada, com motivo econômico/operacional.
- Separar desenvolvimento e validação cronológica; parâmetro escolhido no desenvolvimento não pode ser reescolhido olhando a validação. Manter trecho final intocado até congelar candidata.
- Comparar subperíodos e sensibilidade de slippage/custos. Resultado positivo só sem slippage = reprovado.
- Tick a Tick tem janela curta documentada na issue #3 (WIN cerca de 5 dias, WDO cerca de 2 meses); usar como conferência de agressão/execução, não como prova ampla.
- Agressão zero/ausente = dado indisponível; não reconstruir de volume. Compilar não prova semântica correta de `AgressionVolBuy/Sell`, VWAP, ADX ou ATR.
- Perda diária interna é estimativa pelo Close da barra de detecção, não PnL da corretora. Saída temporal pode atrasar até fechar barra/tijolo.
- Consistência exige múltiplas sessões, líquido positivo após custos/slippage, drawdown tolerável e confirmação em Replay; nenhum desses critérios foi atingido ainda.
