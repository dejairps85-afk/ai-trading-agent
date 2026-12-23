# 2MV Intelligence Governor

Supervisor inteligente separado do 2MV 8R. O robô original não é alterado.

## Pipeline

1. `dataset.py`: lê CSV cronológico e cria somente variáveis disponíveis no instante da decisão.
2. `labels.py`: usa o deslocamento posterior apenas como rótulo de treino.
3. `governor.py`: treina um baseline explicável e aplica política de risco.
4. `walkforward.py`: treina em sessões anteriores e testa na sessão seguinte.
5. `runtime.py`: roda em `SHADOW` ou `SIMULATOR`, com auditoria encadeada por SHA-256.
6. `evaluation.py`: compara os mesmos trades do 2MV original com os que o supervisor teria permitido, sem inventar operações.
7. `cli.py`: gera modelo e relatório walk-forward reproduzíveis.
8. `reduced.py`: fallback explícito de seis variáveis, exclusivamente shadow.
9. `cutoff.py`: aprende horário/valor somente no treino e avalia prospectivamente.
10. `profit_bridge.py`: ponte append-only somente leitura para eventos exportados
    por interface suportada do Profit; sempre shadow/hold.

## Estados e ações

Regimes: direcional líquido, líquido brigado, lateral lento, estressado e desconhecido.

Ações limitadas: liberar, bloquear novas entradas, proteger lucro, zerar apenas no Simulador ou aguardar. O supervisor nunca aumenta contratos nem amplia stop.

## Formato mínimo do CSV

O modo completo exige timestamps com fuso, sessão/status, OHLC, volume,
agressão, spread, PnL/pico/perdas, idade do dado e procedência independente
de volume/agressão/spread. Ausência, `NaN`, valor inválido ou procedência
reconstruída são rejeitados — nunca substituídos por zero.

Opcionais recomendadas: `high,low,aggression,pnl_reais,peak_pnl_reais,consecutive_losses,data_age_ms,session`.

Os timestamps precisam ser estritamente crescentes. Janelas e horizontes são
construídos dentro de cada sessão; sessões censuradas são excluídas.

## Segurança

- A execução aceita apenas `account_mode=SIMULATOR`.
- `SHADOW` nunca interfere: registra recomendação, mas a ação efetiva é `hold`.
- Dados atrasados, baixa confiança, trava diária ou regime desconhecido bloqueiam novas entradas.
- Conta real exige outro ciclo de engenharia, evidência fora da amostra e autorização explícita futura; não há caminho real nesta versão.

## Testes

```bash
cd projects/2mv_intelligence_governor
python -m unittest -v
```

O classificador de centróides é o baseline auditável. Modelos mais complexos só poderão substituí-lo se melhorarem a validação walk-forward sem piorar drawdown, cobertura e estabilidade.

## Comandos

```bash
python cli.py walkforward mercado.csv relatorio.json
python cli.py train mercado.csv modelo.json
```

Para a comparação financeira, o CSV de trades precisa conter `session,entry_timestamp,exit_timestamp,net_pnl`. Uma entrada bloqueada é removida da contraprova; o avaliador nunca cria um trade que o 2MV original não realizou.
