# QuantumFlow 21/12/2026 · Clear Demo WDOF27 + DOLF27

Base 6187ddd. Rodar em checkout isolado da branch research/qf-20261221-demo.
O módulo local qf_mt5_shadow_link fornece apenas o validador original de pares
do blob indicado no arquivo, sem importar o pipeline legado ausente.
O produtor é o de scripts desta revisão. Comparar com o da VM antes de usar.
Não transportar logs, ledger, configurações ou modelos de teste.

## Validação no Windows

PowerShell na raiz da cópia isolada, Python 3.13 com tzdata. Usar um processo
PowerShell dedicado para não alterar o ambiente da instalação existente.

```powershell
$off = Join-Path $PWD 'research/mt5-demo-53-offline'
$launch = Join-Path $off 'qf21'
$env:PYTHONPATH = "$launch;$off;$(Join-Path $PWD 'scripts')"
Set-Location $launch
python -m unittest test_gate test_demo_dispatch test_qf_demo_integrated test_qf_hardening test_qf_producer_feed_gate test_qf_feed_supervisor test_qf_dol_watermark test_session21
if ($LASTEXITCODE -ne 0) {throw 'Testes falharam'}
```

## Observação

Confirmar VM ligada, ausência de coletores/executores concorrentes, terminal
dedicado já conectado à Clear Demo em BRL, ambos os contratos visíveis,
relógio UTC independente e deslocamento do feed de +10800 s conferido
no pregão. Nunca deduzir o deslocamento pelo fuso do Windows.
Verificar a procedência e o hash do manifesto original com referência externa.
O arquivo de configuração precisa de models.paired_original com manifest ou
manifest_path absoluto e pin. Manter caminhos e identidade no privado.
Definir localmente as variáveis abaixo, sem publicar valores. Terminal é a pasta
de terminal64.exe, correspondente a terminal_info().path. Raiz já deve existir.

```powershell
python session21.py --models "$Modelos" --pin "$PinOriginal" --root "$Raiz" --terminal "$Terminal" --login "$LoginDemo"
```

Aceita partida das 08h30 às 13h59 BRT e coleta das 09h15 às 14h exclusivas.
Cria QF-2026-12-21 uma vez por raiz. Não apagar nem trocar de raiz para
contornar a trava. Em falha, preservar evidência e conferir processos e estado.
ranges.jsonl registra respostas brutas com sobreposição e horário de recebimento.
shadow.jsonl registra cadeia de eventos, motivos e heartbeat. Não treinar com esses dados.
Sem evidência de cobertura há abstenção ou espera por dados, não previsão elegível.

## Limite de execução

O comando de observação não importa bridge21 nem oferece parâmetro de envio.
Pilot em bridge21 é uma integração programática testada com corretora simulada.
Exige produtor novo, fonte independente de CoverageSnapshot na mesma sessão e
validação externa de relógio, calendário e prontidão. A fonte precisa comprovar
que todos os eventos até o corte foram incorporados pelo produtor para cada
contrato. Nunca preencher por suposição, cotação recente ou consulta vazia.
Não existe adaptador certificado nesta entrega. Não alimentar o executor
diretamente com shadow.jsonl. Não iniciar ONE-CYCLE ou outro executor em paralelo.
Antes de uma habilitação demo, validar no Windows com prova real de cobertura,
modelo original e confirmação antes do alvo, reconciliação, limite diário,
proteção e saída temporal. O piloto mantém um único slot persistente, 1 WDO,
53%, sem novas entradas a partir das 13h55 BRT. Não há habilitação para conta real.
