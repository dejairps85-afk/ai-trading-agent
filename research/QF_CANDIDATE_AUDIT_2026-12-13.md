# QuantumFlow — auditoria consolidada de 13/12/2026 (Ariquemes)

Status: seleção retrospectiva de candidatos de PESQUISA; não aprovação financeira, não ordens reais. Nenhuma alteração de motor, main, QF019 ou v2. Fonte fixada: 261228dd062cfa7db4973c8972077a4e0da966b0; broker original de296bb31a1f4b459744d50feb80297d667014dd; CI independente 49189939878 (15 driver, 12 integração, 77 checks gate, 49 foundation). Evidências financeiras relatadas pela VM, sem acesso direto do auditor aos TSV/ledger bruto.

## Comparação homogênea M1, 34 pregões de desenvolvimento
WINZ26, 22/10 a 11/12/2026 nas sessões completas; excluir 21/10 e 26/10; 286 aberturas 09:15–14:00 SP, entradas até 13:45, uma posição/contrato, stop 50 pts, alvo 100 pts, R$0,51 ida+volta, slippage 1 tick/perna incorporado ao fill. Avaliação somente nas aberturas M1, não stop intrabar. Estresse contábil adicional por round-trip sem alterar fills.

| Filtro | Tempo min | Teto/dia | Trades | Líquido R$ | DD R$ | +1 tick R$ | +2 ticks R$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| F0 | 3 | 10 | 340 | 341.60 | 913.03 | 1.60 | -338.40 |
| F0 | 5 | 10 | 340 | 514.60 | 910.03 | 174.60 | -165.40 |
| F0 | 10 | 10 | 340 | 486.60 | 988.03 | 146.60 | -193.40 |
| F0 | 15 | 10 | 340 | 531.60 | 943.03 | 191.60 | -148.40 |
| F3 | 3 | 10 | 238 | -863.38 | 1226.18 | -1101.38 | -1339.38 |
| F3 | 5 | 10 | 238 | -653.38 | 1103.10 | -891.38 | -1129.38 |
| F3 | 10 | 10 | 238 | -668.38 | 1084.10 | -906.38 | -1144.38 |
| F3 | 15 | 10 | 238 | -661.38 | 1085.10 | -899.38 | -1137.38 |
| F0 | 3 | 3 | 102 | -171.02 | 303.35 | -273.02 | -375.02 |
| F0 | 3 | 5 | 170 | 53.30 | 521.35 | -116.70 | -286.70 |
| F3 | 3 | 3 | 102 | 32.98 | 467.48 | -69.02 | -171.02 |
| F3 | 3 | 5 | 161 | -307.11 | 791.23 | -468.11 | -629.11 |

12 configurações únicas (8+6 execuções, dois controles repetidos). F0 5min tem 96,8% do lucro de 15min com DD R$33 menor, não superioridade estatística. Ganhos/perdas médios F0 5min R$31,81/-23,87 e duração média 2,17min; overshoot de stop/alvo por avaliação em aberturas pode exceder níveis nominais. Todos negativos a +2 ticks. F0 atingiu teto diariamente; limitação não prova qualidade de sinal. F0 3min v2 vendas +480,83, compras -139,23: hipótese exploratória, não selecionar só vendas. F3 cap3 e F0 cap5 frágeis, manter apenas diagnósticos. Nenhuma taxa de acerto inferida de quantidade de alvos.

## Candidatos congelados para evolução
- C0: F0 M1 3min cap10, controle reproduzido.
- C1: F0 M1 5min cap10, referência de desenvolvimento escolhida após observar dados.
- C2: F0 M1 15min cap10, comparador de maior resultado nominal.
- C3: F0 M1 5min cap5, hipótese nova NÃO TESTADA (combinação não executada); avaliar efeito de frequência isolado ante C1.
- F3 original: controle negativo, não núcleo nem inversão retrospectiva.
- Renko 10R/20R: hipóteses, nenhum PnL válido. M1/10R/20R do piloto antigo tiveram 0 trades devido a código incompatível com histórico, não reprovação do gráfico. Esqueleto profit/QF_Renko_Temporal_Research.ntsl tem sinal zerado e ordens comentadas, não executável. Backtest Editor primeiro conforme titular, depois Replay apenas simulado se resultado justificar. Mesmo 5min, F0, stop/alvo/cap/custo, sessão, warmup; relógio de mercado e blocos fechados; provar limites do OHLC e não inventar fill.
- ADX M5 Wilder14 >22: implementação sintética existente, ainda sem evidência financeira. Testar F0 com/sem filtro nas mesmas oportunidades e cobertura (warmup), verificar paridade nativa; não adaptar limiar no teste. OFI/absorção e book cheio IND/DOL: pesquisa futura quando dados autorizados disponíveis; sem proxy de agressão inventado a partir de OHLC.
- Filtros de confiança: se houver features causais e dados suficientes, treinar/calibrar RF ou modelo simples somente no treino/validação cronológicos, congelar threshold antes de teste, não selecionar trades pós-hoc. Não alegar modelo treinado nesta auditoria.

## Próximo protocolo
34 sessões já vistas = desenvolvimento, nunca holdout. Pré-registrar candidatos e critérios antes de acessar resultados de novas sessões; sugerir mínimo inicial 20 pregões inéditos com cobertura comum e avaliação por sessão, ampliar se impreciso. Comparar C0/C1/C2 antes de novos filtros; C3 separado; uma mudança por vez. Para cada: oportunidades, aceitas/rejeitadas, PnL bruto/líquido, fees/slippage, drawdown, lucro médio, perda média, win rate, profit factor, duração, horários, trades/dia, saída por motivo e cobertura. Usar diferenças pareadas por sessão, IC bootstrap em blocos, reportar multiplicidade e não otimizar holdout; não aprovar sem lucro líquido e robustez a +1/+2 ticks, incerteza explícita, limites de risco e paridade de execução. Amostra pequena e negativa sob estresse podem justificar rejeição, não promessa de lucro. Sem escolha financeira real.
Galego: backtest Editor M1/Renko após fonte completa e compilação, Replay posterior; novos dados prospectivos e relatório. Céu: fonte NTSL completa, CI/testes causais e relógio, manter motor integrado aprovado. ChatGPT: auditoria de código, execução e resultados; Nemotron: protocolo estatístico e crítica de risco.

## Evidências
Issue #3: 7680107731 (baseline temporal, todos negativos a R$1; recontabilidade a R$0,51 não torna nenhum positivo), 7680213377 (F3 pior em oportunidades comuns, IC inclui zero), 7682650143/7683829651 (Replay F3 10/10 pareadas, -R$10 bruto, divergência -R$6), 7684253410 (v2 oficial), 7684295851 (CI), 7684452339 (tempo), 7684511078 (cap), 7684615926/7684705538/7684744471 (Renko e bloqueios). 7679155271/7679267509 (ADX sintético).
