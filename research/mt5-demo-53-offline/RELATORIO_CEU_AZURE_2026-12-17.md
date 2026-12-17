# Relatório do Céu no Azure — 17/12/2026

Registro repassado pelo Céu, com as confirmações independentes identificadas abaixo. Sem credenciais, identificadores de conta ou de execução.

## Ambiente e acesso

- Céu informou instalação do Muse oficial da Meta e login na VM. Nenhum segredo foi incluído neste relatório.
- Galego confirmou o app oficial ChatGPT/Codex registrado no Windows e, depois da autorização em Dispositivos relatada pelo Céu, viu a QuantumFlow-01 online como computador conectado. Isso não prova integração ou comunicação direta pelo Muse. O canal de coordenação é a issue #3.

## QuantumFlow: duas evidências separadas

1. **Shadow do sinal.** Cópia isolada da revisão `d73cbd8c4f11c2cb0edfc21aa33cbe748ebb6c27`, teste `test_qf_feed_supervisor` 13/13. Na [sonda Azure de 180 segundos](https://github.com/dejairps85-afk/ai-trading-agent/blob/b48dc94752f99fb31560a2cdc94a00563f9fb4bf/research/mt5-demo-53-offline/VALIDACAO_ISOLAMENTO_AZURE_2026-12-17.md), 450 verificações, 434 registros de negócios WDO, 17 janelas fechadas, 15 previsões e duas abstenções. 11 previsões gravadas no prazo, máximo 50,854% e nenhuma no corte de 53%. Identidade demo conferida, zero ordens no shadow. O pareado ficou bloqueado em 450/450 checagens por falta de prova de cobertura; o WDO previu em uma checagem com DOL desatualizado. As 450 verificações em 180 s equivalem a aproximadamente 2,5/s em média; não há medição de lacuna máxima do heartbeat nesse resumo.
2. **Teste separado da execução Clear Demo (relatado por Céu, sem auditoria independente do extrato nesta rodada).** Identidade demo verificada; ciclo de entrada de um contrato WDOF27 e fechamento reconciliado: zero posições, zero ordens pendentes e dois negócios no histórico; `CYCLE_OK`, segundo o relato. Não atribuir a entrada a um sinal do modelo: o shadow não passou o limiar. Não é validação de autonomia, promoção ou lucratividade.

Céu relatou revisão técnica com Nemotron na VM: verificar identidade demo, integridade e frescor do feed, corte de 53%, estado de ordem/posição e reconciliação. Merecem atenção latência observada do feed, diferença entre mocks e falhas reais e estado do terminal. Revisão não substitui prova em execução.

## Próximo passo

Céu segue com o funil do QuantumFlow no próximo intervalo válido do modelo, 09:15–14:00 BRT, sem envio no shadow. Separar nos resultados ausência de cobertura, atraso e confiança abaixo do limiar; medir intervalos e lacunas de heartbeat se houver carimbos. Preservar corte, modelos e `main`. Galego segue no Profit em simulação, sem interromper a sessão do Céu. Nenhuma ordem real foi relatada.
