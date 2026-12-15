# QuantumFlow × MetaTrader 5: validação da nova demo Clear
           
**Resultado: autenticação recusada; integração com dados de mercado ainda não validada.** Teste realizado em 14/12/2026 à noite em Rondônia (15/12/2026 UTC).
           
## Evidências
           
- O Azure confirmou o reinício da `QuantumFlow-01`. O Windows informou boot às `00:49:12Z`; o MT5 portátil foi reaberto no ambiente isolado às `00:54:55Z`, build 6411.
- A Clear confirmou a contratação do **MT5 Demo** às `00:37:33Z`, depois de um aviso de cancelamento anterior. A tentativa das `00:59:00Z` usou o identificador de login do e-mail mais recente, conferido sem publicá-lo. O Jornal registrou `authorization on ClearInvestimentos-DEMO failed (Invalid account)`. Isso não identifica se a causa é a senha ou o provisionamento no servidor.
- Às `01:00:31Z`, o processo Python rodou na sessão Windows do terminal já aberto. O teste usou o código do [diagnóstico](../scripts/qf_mt5_probe.py) fixado em `57cf78d39b109b63288a272ed41b34c398867260` (blob Git `07a4406da6e9f247f86e47d4bb21cb15843bc3e5`). O resultado foi `ipc=false`, erro `-6` (falha de autenticação; [referência MetaQuotes](https://www.mql5.com/pt/docs/python_metatrader5/mt5lasterror_py)) e `orders_sent=0`. A coleta só continuaria após confirmar a conta Clear em modo demo.
           
## O que permanece em aberto
           
- WIN, WDO, IND e DOL: catálogo **não validado**; não é evidência de ausência dos ativos.
- Histórico de negócios, ticks, frequência, volume, flags de agressão, snapshots e profundidade do book, qualidade e latência: **não medidos**.
- Ponte com o motor original: os nove testes sintéticos do [relatório inicial](QUANTUMFLOW_MT5_DEMO_2026-12-14.md) não substituem a comparação com dados da corretora. Não há aprovação de compatibilidade com o motor completo.
- A interface de execução não foi exercitada. Nenhuma ordem simulada ou real, nenhum depósito ou serviço pago. Sem alterações no Profit, no motor original ou na `main`.
           
## Próximo passo verificável
           
Confirmar com a Clear se o acesso recém-emitido está habilitado no servidor de demonstração. Quando a sessão estiver autenticada, conferir via API se é Clear em modo demo antes de ler o catálogo; executar amostra histórica por vencimento e uma amostra no pregão para book e atualidade dos ticks. Tempo de chamada Python–terminal não é latência do feed. Só depois avaliar execução exclusivamente na demo.
