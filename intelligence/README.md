# QuantumFlow Intelligence — v0.2

Painel local responsivo, em português, para monitorar a sessão **Clear Demo shadow** do motor original. Identidade visual própria; nenhum componente de execução. Python 3.9+ (biblioteca padrão) e navegador moderno; sem CDN, pacote pago, banco de dados novo ou dependências de interface.

## Executar no Windows/Azure

Em uma **cópia separada** da branch `research/quantumflow-intelligence`, na raiz do checkout:

```powershell
python intelligence/dashboard.py
```

Abra `http://127.0.0.1:8765` no navegador da própria VM. O painel abre vazio, sem dados fictícios. Para integrar ao observador de 21/12, forneça o arquivo existente **sem mover, copiar, criar ou editar**:

```powershell
python intelligence/dashboard.py --journal "$Raiz\QF-2026-12-21\shadow.jsonl"
```

`$Raiz` é a raiz privada já configurada para o observador. O painel não inicializa MT5 nem o observador. Não inicie um segundo coletor/executor. Não compartilhe caminho, log ou credenciais no GitHub. Para parar, Ctrl+C no processo exclusivo do painel.

Servidor HTTP somente em 127.0.0.1, sem CORS, sem rotas de escrita e sem exposição externa; Host restrito a localhost/127.0.0.1 e porta configurada. Não publicar em Internet nem abrir porta no firewall. O layout é responsivo, mas acesso remoto iPhone depende de futuro acesso privado/autenticado autorizado; não foi implantado.

## O que os dados significam

- Fonte operacional: journal JSONL produzido por `scripts/qf_mt5_calibration_shadow.py` e `research/mt5-demo-53-offline/qf21/session21.py`, revisão base `36558d95c2018eb66d977b9af62ffed939489bdb`. Leitura binária sem possibilidade de truncamento ou escrita. Sequência, hashes encadeados e proveniência demo conferidas; rejeita mudança para conta que não seja Clear Demo e registros incompatíveis. Uma última linha sem newline é ignorada até ser concluída. Hashes não são assinatura externa e não provam autenticidade ou cobertura causal.
- Captura exibe heartbeat, idade, poll, contadores nativos do feed, funil, motivos de abstenção e últimas 500 decisões, com filtro. Previsão só conta no prazo se ACK compatível, causalidade e flag nativa confirmarem. Candidata é classificação observacional, não ordem: modelo/target pareado, lado ±1, p >= 53%, gate registrado como permitido e ACK no prazo. Não modifica corte, modelo ou lógica do motor; não certifica o gate nem a cobertura independentemente. Taxa de acerto preditiva e financeira são distintas.
- Previsão no gráfico é a probabilidade do lado candidato (não necessariamente probabilidade de compra). Marca 53% como referência do candidato pareado. Abstenções não viram previsões. Todos os horários exibidos em Brasília; idade calculada em epoch UTC, sem inferir horário de sessão pela VM.
- Dados financeiros ficam indisponíveis sem snapshot Demo separado, descrito abaixo. O shadow não é histórico de negócios: nunca calcula P&L a partir de previsões/markouts.
- Releitura completa com limite de 256 MiB, 1 MiB por linha e 20 mil decisões; atualização a cada 15 s. Não representa serviço de streaming persistente. Heartbeat >20s sinaliza arquivo histórico/desatualizado, não necessariamente falha de MT5. Falha de integridade oculta dados. Confirmar uso de CPU/latência no Azure durante pregão antes de rodar simultaneamente ao observador.

## Testes offline

Na raiz do repo (PowerShell):

```powershell
$off = Join-Path $PWD 'research/mt5-demo-53-offline'
$env:PYTHONPATH = "$(Join-Path $PWD 'intelligence');$(Join-Path $off 'qf21');$off;$(Join-Path $PWD 'scripts')"
python -m unittest discover -s intelligence -v
python -m unittest test_session21 -v
```

Linux: `PYTHONPATH=intelligence:research/mt5-demo-53-offline/qf21:research/mt5-demo-53-offline:scripts python -m unittest discover -s intelligence -v`.

Os testes usam diretório temporário e API simulada já presente no repositório; não representam desempenho de mercado. O teste integrado roda a função original `observe`, obtém journal nativo e testa abstenção sem cobertura, ausência de ordem e preservação byte a byte. Outros testes cobrem cadeia adulterada, fragmento parcial, conta real, troca de conta, heartbeat futuro/stale, ACK/corte/gate e segurança HTTP.

### Próxima validação

1. Repetir testes no Windows e abrir no navegador da VM em resolução de desktop e mobile.
2. Em uma sessão observacional autorizada, executar APENAS o painel sobre journal já produzido. Comparar contadores e últimas decisões com arquivo e horário real, registrando latência/CPU e sem publicar dados privados.
3. Validar a captura de histórico Demo e confrontar com o histórico do MT5. Acesso remoto autenticado segue pendente; não liberar ordens nem sincronizar segredos.

## v0.2 — módulos inspirados na demonstração

### Histórico financeiro opcional

**Não executar durante a validação do observador sem confirmar que o acesso adicional não interfere no MT5.** O coletor é um comando manual separado, com API exclusivamente de leitura; não usa a camada de execução, não chama login/order_send/order_check, nem recebe senhas. A conta Demo deve estar aberta no terminal já autorizado. Defina localmente `QFI_DEMO_LOGIN` com a identidade esperada; não imprima nem publique esse valor. Escolha uma janela de dias **já concluídos** (início inclusive, fim exclusivo, Brasília). Confirme separadamente o deslocamento dos timestamps **de negócios** comparando negócio conhecido e histórico do MT5; não presuma o deslocamento de ticks.

```powershell
# Variáveis privadas, definidas localmente pelo operador: $Terminal64, $Inicio, $Fim,
# $DeslocamentoDealsConfirmado, $SnapshotNovo (caminho novo fora do checkout).
python intelligence/performance.py --terminal "$Terminal64" --start "$Inicio" --end "$Fim" --clock-shift-seconds $DeslocamentoDealsConfirmado --output "$SnapshotNovo"
# O nome precisa começar com qfi-demo- e terminar .json; nunca sobrescreve.
python intelligence/dashboard.py --journal "$Raiz\QF-2026-12-21\shadow.jsonl" --performance "$SnapshotNovo" --ranges
```

- Consulta `history_deals_get(data_inicio,data_fim)` e consulta toda a posição com `history_deals_get(position=...)`. Referências oficiais: https://www.mql5.com/pt/docs/python_metatrader5/mt5historydealsget_py e https://www.mql5.com/en/docs/constants/tradingconstants/dealproperties .
- Confere conta ClearInvestimentos-DEMO, login esperado e BRL antes e após consultas. Considera apenas magic 26121755 (definido no executor original), WIN/WDO com vencimento e posições completamente fechadas, integralmente atribuíveis ao mesmo magic, sem reversão e com volume conciliado. Exclui posição aberta, mista, incompleta ou não suportada. Mostra número de exclusões e negócios magic sem atribuição. Isso comprova reconciliação algébrica do histórico retornado, não a completude independente do histórico, nem que o magic identifica uma versão específica.
- Snapshot novo, local, sem login ou tickets, hash para integridade acidental, não assinatura/autenticidade. Arquivo incompleto é rejeitado. Nunca publicar snapshot, histórico, IDs, credenciais ou dados privados no GitHub. Preservar cada captura privada; uma nova captura não precisa substituir a anterior. Não são somadas capturas sobrepostas.
- Resultado líquido **registrado** = profit + comissão + swap + fee dos negócios da posição. Custos externos/ausentes no MT5 não são presumidos; confirmar custos efetivos e conciliar com histórico da corretora. Fator de lucro/payoff calculados em trades líquidos fechados; denominador zero resulta em indisponível. Drawdown de resultado realizado, agrupado por timestamp de fechamento (não intratrade nem equity de conta). Comparação WIN/WDO, não ranking de versões; filtro por ativo, curva acumulada, calendário mensal e tabela de operações. Snapshot é histórico de uma captura manual, não feed financeiro vivo. Sem negócios atribuídos, o painel não comprova resultado zero de toda a conta.

### Gráficos e indicadores da amostra

A opção `--ranges` lê exclusivamente o arquivo irmão `ranges.jsonl` da sessão com journal íntegro e Clear Demo. Lê no máximo a cauda de 16 MiB/128 respostas e 200 mil ticks; não modifica o arquivo. Somente amostra observada, não certifica integridade do arquivo irmão, completude ou ausência de lacunas. Respostas sobrepostas: preserva multiplicidade no mesmo milissegundo da resposta mais recente que contém aquele timestamp, sem somar respostas. Agressão usa indicação BUY ou SELL exclusiva em tick de negócio, com volume_real; lados desconhecidos separados, delta e VWAP apenas da amostra. Não interpreta flag parcial como fluxo integral nem usa valores no motor.

Candles de 1 minuto no relógio bruto do feed; tijolos Renko experimentais com tamanho explícito 20 pontos WIN/IND e 2 pontos WDO/DOL, ancorados no primeiro preço da amostra, não equivalentes a 20R do Profit. Amostra deslizante pode mudar a âncora e os tijolos entre atualizações. Não usar para backtest, decisão operacional ou treino. Sem livro de ofertas capturado nesta sessão: absorção, retirada/reposição e MFE/MAE intratrade ficam pendentes. ADX, comparação validada por versão, armazenamento contínuo de equity, acesso privado mobile e paridade Renko devem ser etapas independentes após comprovação da fonte. Não alterar o motor para atender ao painel.

### Evidência de teste

Testes de extensão em `test_extensions.py`: reconciliação por posição, encargos, parcial, identidade real/incorreta, histórico indisponível, exclusões, arquivo inalterado/alteração rejeitada, métrica sem denominador, sobreposição de ticks e amostra inválida. O teste native também lê os ranges gerados pela função original observacional com API simulada. Testes não são operações de mercado.


## v0.3 — mobile e monitoramento incremental

Versão exclusivamente de visualização. Layout conferido em viewport de 428 × 926.
O painel permite alternar o fuso de eventos Rondônia/Brasília, pausar a atualização automática,
selecionar 20/80/200 previsões recentes, tocar nos gráficos e filtrar decisões. O calendário
financeiro permanece agrupado por dia BRT, como a fonte histórica. Nenhuma métrica financeira
é fabricada sem snapshot reconciliado.

O servidor continua escutando apenas em 127.0.0.1 e aceita GET nas três rotas estáticas e
no endpoint de snapshot. O argumento opcional --private-host aceita um único hostname
Tailscale previamente autorizado, para um proxy privado já configurado; não abre porta
nem configura Funnel. Nunca use acesso público ou compartilhe a chave da testemunha.

--audit-status recebe opcionalmente o arquivo observe.jsonl do processo observacional.
Só expõe nomes definidos de etapas e timestamp; nunca o caminho, segredo ou exceção bruta.
--witness-session recebe a raiz do dia dos arquivos de evidência; o número de arquivos
publicados por símbolo não significa cobertura causal comprovada. A interface também
mostra a verificabilidade do journal e os dados parciais do processamento.

O leitor incremental processa registros completos encadeados em lotes limitados (16 MiB
e orçamento de tempo por leitura). Checa o cabeçalho e o último registro validado antes
de continuar. Rejeita substituição, truncamento, falha de cadeia e alteração sem acréscimo.
Não refaz a auditoria integral do prefixo histórico a cada chamada; a leitura offline
original permanece disponível. Se atrasado, a interface identifica o prefixo e não o
rotula como dados ao vivo. O limite de decisões permanece e falhas ocultam os dados.
Não fornece garantias de latência ou cobertura, nem é um certificado de feed.

Exemplo (substitua variáveis privadas localmente, sem commit de caminhos ou dados):

    python intelligence/dashboard.py --port 8765 --journal "$Journal" --ranges --audit-status "$Observe" --witness-session "$WitnessDay" --private-host "$TailnetHost"

Testes: 22 testes unitários/integração locais, incluindo equivalência incremental,
linha parcial, alteração de limite, backlog, Host exato, recusa de escrita e etapas
autorizadas. O frontend foi exercitado com o seletor de fuso, atualização automática
e janela de previsões em navegador local. Ausência de dados permanece explicitamente
marcada. Não representa validação operacional do modelo ou desempenho financeiro.
