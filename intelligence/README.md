# QuantumFlow Intelligence — v0.1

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

- Fonte única: journal JSONL produzido por `scripts/qf_mt5_calibration_shadow.py` e `research/mt5-demo-53-offline/qf21/session21.py`, revisão base `36558d95c2018eb66d977b9af62ffed939489bdb`. Leitura binária sem possibilidade de truncamento ou escrita. Sequência, hashes encadeados e proveniência demo conferidas; rejeita mudança para conta que não seja Clear Demo e registros incompatíveis. Uma última linha sem newline é ignorada até ser concluída. Hashes não são assinatura externa e não provam autenticidade ou cobertura causal.
- Captura exibe heartbeat, idade, poll, contadores nativos do feed, funil, motivos de abstenção e últimas 500 decisões, com filtro. Previsão só conta no prazo se ACK compatível, causalidade e flag nativa confirmarem. Candidata é classificação observacional, não ordem: modelo/target pareado, lado ±1, p >= 53%, gate registrado como permitido e ACK no prazo. Não modifica corte, modelo ou lógica do motor; não certifica o gate nem a cobertura independentemente. Taxa de acerto preditiva e financeira são distintas.
- Previsão no gráfico é a probabilidade do lado candidato (não necessariamente probabilidade de compra). Marca 53% como referência do candidato pareado. Abstenções não viram previsões. Todos os horários exibidos em Brasília; idade calculada em epoch UTC, sem inferir horário de sessão pela VM.
- Dados de desempenho financeiro (lucro, taxa de acerto, fator de lucro e drawdown) **indisponíveis**: o shadow não é histórico de negócios. Não se calcula P&L a partir de previsões/markouts nem se mistura histórico de outras estratégias.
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
3. Integrar eventualmente histórico reconciliado exclusivo do robô Demo, depois de verificar identidade e custos, e acesso remoto autenticado. Não liberar ordens, nem sincronizar segredos.
