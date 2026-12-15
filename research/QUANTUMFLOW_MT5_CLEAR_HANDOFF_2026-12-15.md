# QuantumFlow × MT5 Clear Demo — passagem para Chat e Céu

**Veredito:** API de dados da Clear e funcionamento básico do Strategy Tester validados. Ainda não foi validada execução de ordens no servidor demo em pregão, nem a paridade do motor QuantumFlow com dados Clear.

## Estado do ambiente
- Azure QuantumFlow-01, [instalador DEMO indicado pela Clear](QUANTUMFLOW_MT5_CLEAR_DEMO_INSTALL_2026-12-14.md), build 6411.  O executável principal coincide com o genérico, mas o pacote da corretora abriu com identidade e configuração próprias. Só a Clear ficou em execução; a cópia genérica teve o executável desativado de forma reversível. Python, dados e checkout foram preservados. Senha inicial foi substituída e o acesso foi salvo apenas no MT5. Sem credenciais, arquivos de conta ou dados brutos neste relatório.
- API oficial MetaTrader5 5.0.6231: IPC conectado e conta `ClearInvestimentos-DEMO` verificada como demo. [Métricas e detalhes da amostra](QUANTUMFLOW_MT5_CLEAR_DEMO_CONNECTED_2026-12-14.md).
- Janela 14/12 09:20–09:25 de Brasília: WINZ26 **15.308** negócios; WDOF27 **960**; INDZ26 **44**; DOLF27 **29**. Volume real positivo e inteiro nos quatro. Validação `order_check` de WIN/WDO: código 0, `Done`. Isso não é envio nem execução. Zero ordens enviadas ao servidor. Book anunciado com profundidade 32, mas zero snapshots não vazios fora do pregão. RTT local da chamada Python não é latência do feed.

## Strategy Tester e teste visual
- [EA de diagnóstico](../mt5/QF_Tester_Smoke_1512.mq5), compilado no MetaEditor sem erros nem avisos; só inicializa em `MQL_TESTER` e no símbolo `WINZ26`. Compra um contrato de teste na 2ª barra observada e fecha a partir da 5ª. Não é o QuantumFlow e não foi autorizado a operar a conta.
- WINZ26 M1, pregão de **14/12**, intervalo [14/12, 15/12): OHLC M1 não visual e ticks reais no modo visual devolveram **0 ticks e 0 barras**. O Diário confirmou que o agente do Tester sincronizou barras de 12/05 até **11/12**. Isso é diferença de cobertura entre API e Tester nessa configuração; não prova limitação permanente nem ausência dos dados de 14/12 na API.
- WINZ26 M1, pregão de **11/12**, intervalo [11/12, 12/12), modo baseado em ticks reais: tanto o **backtest não visual** quanto o **Teste Visual** processaram **1.592.194 ticks e 564 barras**. Cada execução abriu 1 contrato às **09:02:30** (preço de teste 149.165) e fechou às **09:05:00** (166.795), com retcode `10009` na entrada e saída, e posição final zerada no simulador interno. Horários como exibidos pelo Tester; não se validou o relógio de cada tick nessa etapa.
- **Não aceitar P&L ou preço de execução como evidência de resultado econômico.** No fill de abertura o Diário mostrou bid/ask/last **182.305 / 149.165 / 166.400**, com bid acima do ask; também alertou que havia intervalos com ticks reais e barras M1 ausentes. O saldo final ficou igual ao inicial apesar da divergência de preço. O teste confirma o mecanismo do Tester e seu modo visual, não a fidelidade do preenchimento.
- O Teste Visual reproduz a estratégia histórica, com controles para avançar. Não é o Replay manual do Profit. Os fills acima ocorreram **apenas no ambiente interno do Tester**, não na conta de demonstração conectada à corretora.

## Próxima auditoria
1. No pregão, checar book não vazio, atualização dos ticks e execução real do **simulador** com 1 contrato no máximo, encerrando e verificando posição/ordens zeradas. Sem conta real.
2. Comparar, por ativo e janela, os ticks do SDK, ticks do Tester e uma referência independente (B3/Profit): identidade, horários, volume, flags de agressão, barras ausentes e bid/ask cruzados. Não equiparar snapshots a fluxo incremental.
3. Só depois usar a entrada da Clear no adaptador experimental para confrontar o motor original congelado; não reescrever, retreinar ou promover estratégia com estas evidências. Os 9 testes sintéticos iniciais não comprovam paridade do feed.

Sem mudança na `main`, no motor original ou no Profit. Sem ordens reais ou serviço adicional.
