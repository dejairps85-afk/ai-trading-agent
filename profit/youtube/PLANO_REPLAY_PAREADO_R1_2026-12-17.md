# Profit — próximo Replay pareado da R1 WINFUT 20R

O acumulado de [9 pregões completos até 20/01/2026](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/RESULTADO_PRESSAO_WIN_20R_2026-12-16.md) é de −R$145,71 (21 operações) para R1 original e −R$27,36 (36 operações) para R1 com OCO nativa 40/20, recalculados a R$0,51 por contrato fechado. No Profit, −R$156 e −R$45. A fita de 16/01 foi excluída do acumulado porque não se confirmou o encerramento da nativa. A diferença não isola o 40/20: o motor de saída também mudou. A fita independente de [15/01, quatro carteiras com e sem filtro pós-saída](https://github.com/dejairps85-afk/ai-trading-agent/blob/research/qf-paper-gate/profit/youtube/REPLAY_PRESSAO_WIN_20R_2026-01-15.md) é outro experimento e não entra neste acumulado.

## Próximo teste

- Usar 21/01/2026 se ainda não houver registro completo para as novas variantes; rodar um pregão por vez em [R] WINFUT, 20R nativo, Simulador, 3× e posição máxima de 1. Começar antes da abertura com carteiras zeradas, sem pendências. Sem conta real.
- Comparar duas carteiras R1 com o **mesmo código de entradas e mesma OCO nativa** (alvo e stop iniciais idênticos). A única diferença deve ser Auto Breakeven desligado vs. ativado em +R$40, com stop deslocado para +R$20. Manter meta diária +R$70 e stop diário −R$40 em ambas, sem corte às 09:30. Não ativar a saída NTSL junto com OCO nativa. Verificar configurações e não migrar estratégias existentes.
- Se o Profit não permitir a mesma OCO nas duas carteiras sem outra alteração, não chamar o resultado de teste isolado de 40/20. Registrar a diferença de configuração.
- Exportar eventos e operações por carteira antes de descarregar a fita. Conferir lado, horários, preços, motivo da saída, ajuste de stop, quantidade, reentradas, estado final e pendências. Comparar líquido Profit e cenário R$0,51 separadamente, sem somar custos. Reportar também dias que terminarem sem meta nem stop.
- R$20 é um nível de stop, não lucro garantido. Não promover com um pregão positivo ou com encerramento não verificado.

Planejamento verificado contra os relatórios existentes. **Neste registro não houve novo Replay, alteração de código ou ordem.**

## Conferência dos arquivos antes de montar as carteiras

O [arquivo genérico de OCO externa](./QF_PRESSAO_BOOK_WIN_RENKO20.ntsl) não é a R1: usa limiar 53 e não tem o rearme 55/53. Já a [R1 com filtro](./QF_PRESSAO_BOOK_WIN_RENKO20_FILTRO_R1.ntsl) e a [variante NTSL 40/20](./QF_PRESSAO_BOOK_WIN_RENKO20_R1_PROTECAO40_20.ntsl) enviam alvo/stop no código. Nenhum desses três arquivos deve ser usado, sem adaptação e conferência, como R1 de entrada pura com OCO nativa. No Profit, conferir se já existe a cópia R1 de entrada pura usada no comparativo anterior. Se não existir, preparar cópia isolada, preservar integralmente entradas/rearme e validar no Editor antes de iniciar as duas carteiras. Usar essa **mesma** cópia nas duas. Esta revisão foi estática; não implica que o Profit tenha compilado ou executado a variante.
