# QuantumFlow × MetaTrader 5: instalação e diagnóstico, 14/12/2026

**Resultado:** terminal e biblioteca oficial instalados na QuantumFlow-01. A integração de dados da B3 parou na autenticação: as duas contas demonstrativas existentes tentadas retornaram `Invalid account`. Os testes sintéticos do adaptador passaram; não houve sessão de demonstração autenticada nem teste do mercado em tempo real. Nenhuma ordem ou nova contratação.

| Etapa | Evidência e limite |
|---|---|
| 1. Terminal MT5 | Instalador oficial MetaQuotes e binário final com Authenticode **Valid**. O instalador registrou saída 1, mas o `terminal64.exe` assinado estava presente, com versão de arquivo **5.0.0.6411**, e abriu em modo portátil no desktop. |
| 2. Preservação | Instalação isolada em `C:\QuantumFlow\mt5-lab`. O checkout existente manteve o HEAD `cd9ab64b7f31165386a8b6b60f92a825729c4a1b` antes e depois. Profit Pro permaneceu aberto em simulação; não foi alterado nem reiniciado. Não foi feito inventário por hash de toda a instalação do Profit. |
| 3. Python | Python **3.13.17** e ambiente virtual próprio. Pacote oficial **MetaTrader5 5.0.6231** importado no Windows; NumPy instalado nesse ambiente: **2.5.5**. |
| 4. Conta demo | Servidores `XPMT5-DEMO` e `Rico-DEMO` encontrados. Com as contas demo existentes, o Journal de cada servidor registrou `Invalid account`. O terminal não ofereceu abertura direta nesses grupos. Os tipos de conta exibidos na configuração padrão MetaQuotes-Demo eram Forex; não foi aberta uma conta Forex para substituir uma demo B3. Não foi feito login em produção. |
| 5. WIN/WDO/IND/DOL | Não verificados sem autenticação na demo B3. Plano: localizar cada contrato datado e confirmar corretora/bolsa, vencimento pareado, tick size, tipo de instrumento e unidade antes de usar. |
| 6. Ticks, volume, agressão, book e histórico | Coleta preparada, não executada contra o feed. O probe distingue cotações de negócios, mede unidade/positividade de volume, flags exclusivas buy/sell, duplicidade temporal e inversões; sonda snapshots de book com subscribe/release. Timestamp repetido não implica duplicata; ausência de flag não é venda nem compra. |
| 7. Frequência e latência | No Windows, `initialize()` retornou `False`, `last_error=-6` (falha de autorização), nenhuma amostra. Não se usou o tempo da chamada malsucedida como latência. Após conectar, o probe separa duração da chamada IPC de idade do último tick em UTC; nenhuma dessas medidas prova latência de bolsa ou de execução. |
| 8. Motor original | **9/9 testes** no ambiente de desenvolvimento com fontes originais do commit `121f376a25260f3b9f2c48615853fc81151ae52e`. Fixtures em formato de tick reproduziram os vetores causais originais de 14/27 features para WIN e WDO, rejeitaram entradas inválidas e abstiveram com perna cheia ausente. Sem inferência congelada, modelo treinado, PnL, ou paridade de dados de corretora; o adaptador recusa fluxo não sintético. |
| 9. Pré-validação de execução | Algo Trading permaneceu desligado. O probe contém somente pré-validação opcional por `order_check` após confirmar conta demo, sem método que envie ordens. A chamada não foi feita porque não havia sessão autenticada. Um eventual retorno de sucesso não comprova fill. |
| 10. GitHub | Código, testes e protocolo em `research/qf-mt5-demo`, filha do checkpoint QF016. Nenhuma alteração na main, nenhum dado bruto ou credencial publicado. |

Hashes SHA-256 observados na VM:
- Instalador: `a879492dd9d7b168d0538edd1c0dc5604ca43dc0951825b3501818e8b18f4c93`.
- Terminal inicial: `65d58a355635dfa38779b0f6fab9ec7e522007b47bddeb1df30a45b0c331c6c8`.

## Como repetir

Na raiz da branch, no ambiente Linux/macOS de testes com base IANA disponível:
```sh
PYTHONPATH=scripts python -m unittest discover -s tests -p 'test_qf_mt5_*.py' -v
```

No Windows, primeiro autenticar **apenas** uma demo B3 habilitada e manter Algo Trading desativado. No mesmo usuário interativo, usar o terminal portátil instalado e a venv isolada. Anotar versão e fuso da VM. Exemplo de janela histórica, em UTC (09h20 Brasília):
```powershell
& 'C:\QuantumFlow\mt5-lab\venv\Scripts\python.exe' scripts\qf_mt5_probe.py --terminal 'C:\QuantumFlow\mt5-lab\terminal\terminal64.exe' --utc-start 2026-12-11T12:20:00Z --minutes 5 --symbols WINZ26 INDZ26 WDOF27 DOLF27 --poll-seconds 30
```

Para frequência e idade ao vivo, repetir em pregão, registrando o desvio do relógio da VM e janelas de mercado ativo. Só depois, se a demo estiver confirmada, adicionar `--check-only` para diagnóstico sem envio. A chamada de pré-validação pode retornar limitações do símbolo, da corretora ou do modo de preenchimento. O probe não modifica configurações de negociação. Não confundir `copy_ticks_range(COPY_TICKS_TRADE)` com histórico de ordens da conta.

## Compatibilidade com o QuantumFlow completo

MT5 é candidato a fornecedor de dados; não é substituto do motor. A ponte sintética prova apenas o caminho de normalização para as features QF016 já existentes. Uma avaliação em produção simulada exige reconciliar unidades por negócio, agressão e agregações por perna com uma referência autorizada, sem imputar ausências. Snapshots de profundidade sem sequência de mensagens, identificador de ordem ou timestamp de book não equivalem a um fluxo completo para reconstrução/OFI. Pollear o último tick perde intermediários e não demonstra cobertura. Exigir, adicionalmente, janela pareada cheia/mini, teste de reconexão, detecção de atraso/gaps, taxonomia RLP/leilões/cross quando necessária, e aprovação independente da inferência congelada. Enquanto isso, preservar Profit e não alimentar o motor com o feed do MT5.

Referências oficiais: [instalação automática](https://www.metatrader5.com/pt/terminal/help/start_advanced/installation), [biblioteca MetaQuotes no PyPI](https://pypi.org/project/MetaTrader5/5.0.6231/), [ticks UTC e flags](https://www.mql5.com/pt/docs/python_metatrader5/mt5copyticksrange_py), [snapshots de book](https://www.mql5.com/pt/docs/python_metatrader5/mt5marketbookget_py), [código de erro -6](https://www.mql5.com/pt/docs/python_metatrader5/mt5lasterror_py), [pré-validação order_check](https://www.mql5.com/en/docs/python_metatrader5/mt5ordercheck_py).
