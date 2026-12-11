# Profit Desktop Trade CSV → Parquet (pesquisa offline)

Este conversor aceita **somente** o CSV Trade observado no Profit Desktop: oito colunas, sem cabeçalho, delimitadas por ponto e vírgula, data de origem `MM/DD/AAAA` e horário no formato `HH:MM:SS`, em ordem decrescente de horário. Contratos exatos IND, DOL, WIN e WDO, um contrato e uma data por arquivo. O conversor não chama Profit, DLL ou corretora e não possui treino, ordens ou serviço em segundo plano.

## Ensaio reproduzível

Com Python e PyArrow disponíveis no ambiente, use exclusivamente um arquivo de teste gerado artificialmente:

```text
python -m futures_lab.profit_trade_parquet amostra-sintetica.csv saida-sintetica --symbol WINZ26 --session-date 2026-12-11 --expected-sha256 SHA256_DA_AMOSTRA --synthetic
python -m unittest discover -s tests -p test_profit_trade_parquet.py -v
```

O modo real recusa execução sem `--rights-reference` (referência não sensível à evidência revisada de autorização) e `--verified-timezone` (zona IANA confirmada para o arquivo de origem). Essas opções são um requisito, não uma verificação automática de direitos. Não misture catálogos sintético e real. Ao validar a zona no Windows, Python pode precisar de uma base IANA (`tzdata`). Cobertura completa, horários da sessão, precisão, autorização de armazenamento e autorização de pesquisa interna devem ser revisados separadamente. Nenhum manifesto aprova treino.

## Saídas e garantias

- O CSV original permanece intocado. O SHA-256 informado é verificado antes da conversão e novamente antes de publicar. A pasta atômica por símbolo e sessão contém as cinco saídas com seus hashes no manifesto. O conversor recusa hashes de saída inconsistentes, exportações diferentes do mesmo contrato/dia e mistura de configurações dentro da mesma pasta de saída. Uma cópia byte a byte, mesmo renomeada, retorna `already_imported`.
- `trades.parquet` preserva as oito colunas, inclusive participantes, preço decimal exato e o rótulo original. A posição de uma linha dentro do mesmo segundo **não** é sequência da bolsa; não há ID de negócio. Linhas idênticas são mantidas porque podem representar negócios legítimos diferentes. Não combinar arquivos sobrepostos nem deduplicar por timestamp, preço ou quantidade.
- `buckets_1s.parquet`, `buckets_5s.parquet`, `buckets_10s.parquet` e `buckets_30s.parquet` registram contagem de negócios e quantidade por rótulo: **Buyer, Seller, RLP, Auction e Cross Trade**. Não remapeie os três últimos para compra/venda. Cada janela tem início inclusivo e fim exclusivo (`available_from_local`); esse fim é um limite temporal mínimo, não horário provado de publicação ou recebimento. Preços e quantidades de outras janelas não entram neste resumo. Nenhum OHLC, first/last ou ordem intrassegundo é inferido.
- Não interpretar uma janela não exportada como zero de mercado. Início e fim da fonte podem ser parciais e lacunas podem representar perda de cobertura. O relógio fica na hora local da fonte; não há conversão para UTC nem imputação de milissegundos.
- O usuário deve preservar originais e relatórios fora do Git. A conversão usa buffers limitados, mas precisa de espaço em disco para arquivos temporários. Um bloqueio que sobreviver à interrupção precisa de revisão operacional antes de retirada manual.
