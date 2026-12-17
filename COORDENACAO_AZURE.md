# Coordenação da equipe na QuantumFlow-01

**Canal:** [issue #3](https://github.com/dejairps85-afk/ai-trading-agent/issues/3). A divisão autorizada em 17/12/2026 é: **Céu** acompanha QuantumFlow/MT5 em shadow; **Galego** acompanha o robô no Profit em simulação. O acesso direto do Galego à VM foi verificado por leitura, sem assumir a tela do Bastion.

## Revezamento
1. Antes de usar tela, teclado ou Bastion, registrar na issue: `INÍCIO — responsável — app — previsão de término`.
2. Apenas um agente controla a tela por vez. O outro pode revisar artefatos, ler dados autorizados ou documentar sem interromper sessão, aplicativos, processos ou arquivos em uso. Acesso direto não é autorização para tomar a tela ocupada.
3. Ao liberar a tela, registrar `LIBERADO — hora BRT — estado final — referência do relatório`. Sem liberação verificável, não entrar à força nem reiniciar.
4. A [primeira escala proposta, em 18/12/2026](https://github.com/dejairps85-afk/ai-trading-agent/issues/3#issuecomment-7815222016), depende da confirmação do Céu e da liberação da sessão.

## Passagem de trabalho
Cada rodada deixa na branch `research/qf-paper-gate` um relatório com data e fuso, revisão/configuração, objetivo, o que foi de fato executado, evidências, limitações e próximo responsável. A issue recebe um resumo com link para o commit. Se o Céu não conseguir salvar, Galego registra o relatório recebido e distingue o que foi relatado do que conseguiu verificar.

- **QuantumFlow:** separar shadow sem envio de teste mecânico em demo e de execução autônoma, que não é inferida. Registrar duração, heartbeat e lacunas quando mensuráveis, cobertura, previsões no prazo, limiar e ordens enviadas.
- **Profit:** Replay só no Simulador. Registrar fita, carteira simulada, configurações, ordens/posições ao terminar, operações, custos, resultado e o que não foi verificado.
- **Limites comuns:** nenhuma conta real; preservar `main`; não publicar credenciais, identificadores de conta, ordens ou dados brutos. Não confundir ausência de erro, sinal ou posição aberta com aprovação de estratégia.
